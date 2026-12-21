"""LinkedIn przez gościnny endpoint (bez logowania, bez Apify): bieg fraz rundami z oknem świeżości liczonym per fraza.

Przeniesione z `bin/linkedin-api.py` (D-2026-08-22-01), czytanie rundami od karty 231 (D-2026-12-16-08). Jeden bieg:
frazy (grupa + fraza) idą od przejrzanej najdawniej (fraza bez wpisu w stanie jest najstarsza; remis rozstrzyga
`kolejnosc` grup), najpierw strona 1 każdej frazy, potem strona 2 itd., a każda fraza ma okno `f_TPR` od stałej chwili
startu (wydłuża się o czas, który upłynął w trakcie biegu); opisy nowych ofert pobierają się po każdej stronie, a do zapisu
idą po ostatniej frazie grupy z czystą próbką (bezpiecznik grupy, `linkedin_rundy`), więc rezerwa czasu na opisy (`_pilnuj_rezerwy`) obejmuje najwyżej jedną
stronę. Znacznik przejrzenia frazy (`linkedin_frazy`) zapisuje się dopiero po jej ostatniej stronie i udanym zapisie.
Budżet czasu (`czujka.http.PrzekroczonyBudzet`, ustawia go `uruchom`) działa jak blokada: bieg portalu kończy się jako
przerwany, a niedoczytana fraza nie dostaje znacznika (zapisane oferty zostają i następny bieg nie pobiera ich opisów).
Tryb bez filtra czasu (`filtr_czasu = false`): pierwsze `stron_bez_filtra` stron bez `f_TPR` i `sortBy`, a karty starsze
niż `dni_bez_filtra` dni odpadają jako „za stare”, karty bez daty jako „bez daty”.
Zapytania (listy i opisy) idą przez pulę `czujka.pula_linkedin` (najwyżej `zapytan_naraz` naraz, bez przerwy po sukcesie,
odmowa wraca po `przerwa_po_odmowie_s`); wspólną pulę cyklu daje klient HTTP (`pula_linkedin`), poza cyklem bieg ma własną.
Bezpieczniki: `odmow_pod_rzad` odmów (429, 403, authwall) tego samego zapytania zatrzymuje pulę i bieg; więcej niż `prog_pustych` pustych tytułów
lub opisów w grupie (próbka >= `min_probka`) wstrzymuje zapis; zero nowych przez `alarm_cisza_biegi` biegów daje alarm.
"""

from __future__ import annotations

import datetime as dt
import math
import sys
import time

from czujka.http import BladHttp, Blokada
from czujka.konfiguracja import TRYBY_LISTINGU_LINKEDIN, filtry_portalu
from czujka.oferta import Wynik, oferta
from czujka.slownik import zapamietaj
from czujka.pula_linkedin import PONOWIEN_BLEDU, PulaLinkedin, Statystyki
from czujka.stawka import stawka_miesieczna, stawka_z_opisu
from czujka.tytuly import firma_zablokowana, firmy_z_listy, powod_tytulu
from czujka.zrodla import linkedin_frazy, linkedin_rundy
from czujka.zrodla.linkedin_parser import parsuj_liste, parsuj_oferte, sciana_logowania
from automat import slad
from czujka.slad_etapu import karta, strona as strona_oferty

# Jak szuka portal (słownik portali, `automat/slownik_portali.py`): jedno miejsce opisu przy module źródła.
OPIS = {
    "sposob": "stanowisko",
    "jezyk": "en, pl",
    "zdalna": False,  # bez ustawień; faktyczną wartość daje `zdalna_z_ustawien` (tryb listingu)
    "pole_podzialu": "job_function",
    "lista_podzialow": "",
    "opis": "Szuka nazwami stanowisk z grup w Ustawieniach (portale.linkedin.grupy, kolejność grup), stronami od najnowszych. Pracę zdalną zawęża sam portal tylko przy trybie listingu 2 (zdalna, parametr f_WT); tryb 1 to praca stacjonarna, 3 hybrydowa, 0 (domyślnie) wysyła zapytanie bez zawężenia, a tryb pracy rozstrzyga odsiew. Funkcja stanowiska pochodzi z opisu oferty.",
}


def zdalna_z_ustawien(ust: dict) -> bool:
    """Czy zapytanie zawęża wyniki do pracy zdalnej: tylko tryb listingu 2 (`f_WT=2`); 1 i 3 to stacjonarna i hybrydowa."""
    return str((ust or {}).get("tryb_listingu") or "0") == "2"

BAZA_LISTING = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
BAZA_OFERTA = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/"
NAGLOWKI = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9,pl;q=0.8"}
KART_NA_STRONE = 10
# Kolejność listy od najnowszych. Bez niej LinkedIn układa wyniki „wg trafności” od nowa przy każdym zapytaniu strony:
# karty przeskakują między stronami, więc stronicowanie gubi ich część (pomiar 6.11: dwa przeglądy tej samej frazy
# i okna miały 89 wspólnych ze 114 i 103), a następny bieg zgłasza zgubione jako nowe. Z `sortBy=DD` dwa przeglądy
# dały te same 109 kart. Stała w kodzie, nie w `wspolne`: bez niej czujka przestaje być powtarzalna.
SORTOWANIE = {"sortBy": "DD"}
ZAPAS_ZAPYTANIA_S = 3.0  # czas samego zapytania o stronę ogłoszenia przy rezerwie na opisy


class RezerwaNaOpisy(Exception):
    """Lista grupy ucięta, żeby budżet czasu starczył na opisy kart już zebranych (lekcja e3d7c28: lista zjadała cały budżet)."""


def rezerwa_s(k, kart: int) -> float:
    """Sekundy na opisy `kart` już zebranych kart: zapytanie na każdą, `zapytan_naraz` naraz.

    Karty z kolejnej strony listy mogą się już nie zmieścić: wtedy nie idą do zapisu i wracają w następnym biegu.
    """
    return math.ceil(kart / max(1, int(k.ust["zapytan_naraz"]))) * ZAPAS_ZAPYTANIA_S


def _pilnuj_rezerwy(k, kart: int) -> None:
    """Rzuca `RezerwaNaOpisy`, gdy po kolejnej stronie listy budżet nie starczyłby na opisy; bez budżetu nic nie robi."""
    zostalo = getattr(k.http, "zostalo_s", lambda: None)()
    if zostalo is not None and kart and zostalo < rezerwa_s(k, kart):
        raise RezerwaNaOpisy(f"lista ucięta: {zostalo:.0f} s budżetu zostaje na opisy {kart} kart")


def okno_zasiewu(ust: dict) -> int:
    """Sekundy `f_TPR` pierwszego biegu grupy (brak znacznika w stanie): krótkie okno zamiast sufitu, w granicach podłogi i sufitu."""
    return int(min(max(ust["okno_zasiew_s"], ust["okno_podloga_s"]), ust["okno_sufit_s"]))


def okno_grupy(stan_grupy: dict, ust: dict, teraz: dt.datetime) -> int:
    """Sekundy `f_TPR`: czas od ostatniego sukcesu tej grupy + margines, nie mniej niż podłoga i nie więcej niż sufit."""
    ostatni = stan_grupy.get("ostatni_sukces")
    if not ostatni:
        return int(ust["okno_sufit_s"])
    roznica = teraz.timestamp() - dt.datetime.fromisoformat(ostatni).timestamp()
    return int(min(max(roznica + ust["okno_margines_s"], ust["okno_podloga_s"]), ust["okno_sufit_s"]))


def okno_frazy(stan_grupy: dict, fraza: str, ust: dict, teraz: dt.datetime) -> int:
    """Sekundy `f_TPR` frazy: czas od jej własnego przejrzenia + margines, w granicach podłogi i sufitu.

    Fraza bez wpisu, a grupa ma stary znacznik `ostatni_sukces`: okno od tego znacznika (stary znacznik daje sufit, jak dawne
    `okno_grupy`, więc przerwa nie gubi ofert). Zasiew tylko wtedy, gdy ani fraza, ani grupa nie mają wpisu.
    """
    ostatni = linkedin_frazy.czas_frazy(stan_grupy, fraza)
    if ostatni is None:
        ostatni = linkedin_frazy.czas_znacznika_grupy(stan_grupy)
        if ostatni is None:
            return okno_zasiewu(ust)
    return int(min(max(teraz.timestamp() - ostatni + ust["okno_margines_s"], ust["okno_podloga_s"]), ust["okno_sufit_s"]))


@slad.wezel('Czujka: wiersz oferty')
def wiersz(karta: dict, szczegoly: dict, portal: str = "linkedin", *, normalizacja=None) -> dict:
    """Oferta: karta z listy + strona ogłoszenia; stawka z opisu tylko, gdy lista nie podała widełek."""
    salary = karta["widelki"] or stawka_z_opisu(szczegoly["opis"])
    od, do = stawka_miesieczna(salary, normalizacja)
    return oferta(
        portal,
        tytul=karta["tytul"],
        firma=karta["firma"],
        lokalizacja=karta["miejsce"],
        salary=salary,
        seniority=szczegoly["seniority"],
        employment_type=szczegoly["typ_zatrudnienia"],
        work_mode="\n".join(filter(None, (szczegoly.get("work_mode"), karta.get("tryb_listingu")))),
        posted=karta["data"] or szczegoly["posted_wzgledny"],
        url=karta["job_url"],
        job_id=karta["job_id"],
        opis=szczegoly["opis"],
        applicants=szczegoly["aplikujacy"],
        job_function=szczegoly["funkcja"],
        industry=szczegoly["branza"],
        stawka_od=od,
        stawka_do=do,
    )


def pula_biegu(k) -> PulaLinkedin:
    """Pula zapytań biegu: wspólna z klienta HTTP cyklu (`pula_linkedin`) albo własna z ustawień portalu."""
    if k.pula is None:
        k.pula = getattr(k.http, "pula_linkedin", None) or PulaLinkedin(
            k.ust["zapytan_naraz"], k.ust["przerwa_po_odmowie_s"], k.ust["odmow_pod_rzad"]
        )
    return k.pula


def statystyki(k) -> Statystyki:
    """Liczniki zapytań LinkedIna tego biegu; czas liczy zegar klienta HTTP (atrapa w testach), gdy go ma."""
    if k.statystyki is None:
        k.statystyki = Statystyki(zegar=getattr(k.http, "czas_s", None) or time.monotonic)
    return k.statystyki


def _pobierz(k, url: str, parametry=None, rodzaj: str = "lista"):
    """Jedno zapytanie przez pulę: odmowę ponawia po przerwie, 5xx i błąd sieci od razu (najwyżej `PONOWIEN_BLEDU` razy)."""
    kolejka = k.kolejka_linkedin

    def zapytanie():
        return k.http.tekst(
            url, parametry=parametry, naglowki=NAGLOWKI, puste_404=True, odrzuc=sciana_logowania, odstep_s=0,
            blokada_od_razu=True,
        )  # fmt: skip

    return pula_biegu(k).wykonaj(
        zapytanie, rodzaj=rodzaj, czekaj=k.pauza, stat=statystyki(k), ponowien_bledu=PONOWIEN_BLEDU,
        koniec_biegu=None if kolejka is None else lambda: kolejka.stop,
    )


def _parametry_strony(k, tpr: int, fraza: str, strona: int, bez_filtra: bool, kod_trybu, tryb_listingu) -> dict:
    """Parametry zapytania o jedną stronę listingu LinkedIna (z `f_TPR`/`sortBy=DD` albo bez filtra czasu)."""
    if bez_filtra:
        parametry = {**k.ust["wspolne"], "keywords": fraza, "start": strona * KART_NA_STRONE}
    else:
        parametry = {**k.ust["wspolne"], **SORTOWANIE, "keywords": fraza, "f_TPR": f"r{tpr}", "start": strona * KART_NA_STRONE}
    if tryb_listingu:
        parametry["f_WT"] = kod_trybu
    return parametry


def _filtruj_karty(k, w: Wynik, karty: list, widziane: set, filtry: dict, firmy, najstarsza: str, tryb_listingu) -> list:
    """Deduplikacja w biegu, filtr tytułów/firm/daty i pominięcie znanych z magazynu; zwraca karty do pobrania opisów."""
    karty_ok: list = []
    for c in karty:
        c["tryb_listingu"] = tryb_listingu
        zapamietaj(w, c)  # słownik portali: także karta znana z magazynu albo odrzucona filtrem (świeża data wystąpienia)
        if c["job_id"] in widziane:
            continue
        widziane.add(c["job_id"])
        w.pobrane += 1
        with karta(w.tabela, c):
            powod = powod_tytulu(c["tytul"], filtry)
            if powod == "pusty tytuł":
                karty_ok.append(c)  # do bezpiecznika pustych pól
            elif powod:
                w.odrzuc(powod)
            elif (nazwa := firma_zablokowana(c["firma"], firmy)):
                w.odrzuc(f"firma zablokowana: {nazwa}")
            elif najstarsza and not (c.get("data") or "").strip():
                w.odrzuc("bez daty")
            elif najstarsza and c["data"] < najstarsza:
                w.odrzuc("za stare")
            elif c["job_id"] not in k.znane and c["job_url"] not in k.znane:
                karty_ok.append(c)
    return karty_ok


def lista_grupy(k, w: Wynik, grupa: str, tpr: int, fraze: list, widziane: set | None = None) -> tuple:
    """Karty z list wszystkich fraz grupy: (karty po filtrach, atrapy-puste do bezpiecznika, czy blokada przerwała).

    `widziane` jest wspólne dla grup jednego biegu (frazy z różnych grup nakładają się). Blokada w późniejszej frazie
    nie gubi kart zebranych wcześniej: wracają z `przerwano = True`, jak w starym kodzie.
    """
    widziane = set() if widziane is None else widziane
    karty_ok, atrapy = [], 0
    try:
        for fraza in fraze:
            atrapy += _lista_frazy(k, w, tpr, fraza, widziane, karty_ok)
    except (Blokada, BladHttp, RezerwaNaOpisy) as e:
        w.bledy.append(f"{grupa}: lista przerwana ({e})")
        return karty_ok, atrapy, True
    return karty_ok, atrapy, False


def _lista_frazy(k, w: Wynik, tpr: int, fraza: str, widziane: set, karty_ok: list) -> int:
    """Strony listy jednej frazy aż do pustej; dopisuje karty po filtrach do `karty_ok`, zwraca liczbę podejrzanych atrap."""
    ids_frazy: set = set()
    bez_filtra = not k.ust.get("filtr_czasu", True)
    stron = int(k.ust["stron_bez_filtra"] if bez_filtra else k.ust["max_stron_na_fraze"])
    najstarsza = (k.teraz - dt.timedelta(days=int(k.ust["dni_bez_filtra"]))).date().isoformat() if bez_filtra else ""
    filtry = k.ust.get("filtry") or filtry_portalu("linkedin")
    firmy = firmy_z_listy(filtry.get("firmy_blokowane"))
    kod_trybu = k.ust.get("tryb_listingu")
    tryb_listingu = TRYBY_LISTINGU_LINKEDIN.get(kod_trybu)
    for strona in range(stron):
        _pilnuj_rezerwy(k, len(karty_ok))
        parametry = _parametry_strony(k, tpr, fraza, strona, bez_filtra, kod_trybu, tryb_listingu)
        tresc = _pobierz(k, BAZA_LISTING, parametry)
        karty = parsuj_liste(tresc)
        ids = {x["job_id"] for x in karty}
        if karty and ids <= ids_frazy:
            break  # strona bez nowych numerów: endpoint przewija w kółko
        ids_frazy |= ids
        if not karty:
            return int(bool(tresc.strip()) and strona == 0 and len(tresc) > 5000)  # bez kart: podejrzenie przebudowy HTML
        karty_ok.extend(_filtruj_karty(k, w, karty, widziane, filtry, firmy, najstarsza, tryb_listingu))
    return 0


def opis_karty(k, w: Wynik, c: dict) -> dict:
    """Wiersz oferty z karty i jej strony ogłoszenia (jedno zapytanie przez pulę); `Blokada`/`BladHttp` idą do wołającego.

    Karta, której opisu nie udało się pobrać (blokada, koniec budżetu), NIE idzie do zapisu: fraza nie dostaje znacznika,
    więc karta wraca w następnym biegu.
    """
    with karta(w.tabela, c):
        szczegoly = parsuj_oferte(strona_oferty(lambda url: _pobierz(k, url, rodzaj="opis"), BAZA_OFERTA + c["job_id"]))
        return wiersz(c, szczegoly, normalizacja=k.ust.get("normalizacja_stawki"))


def kolejnosc_grup(ust: dict, stan: dict) -> list:
    """Grupy według starego znacznika `ostatni_sukces` (najstarszy pierwszy, brak = najstarszy), potem kolejność z konfiguracji."""
    grupy = stan.get("grupy") or {}
    return sorted(ust["kolejnosc"], key=lambda g: ((grupy.get(g) or {}).get("ostatni_sukces") or "", ust["kolejnosc"].index(g)))


def zbierz(k) -> Wynik:
    """Bieg LinkedIna rundami: strona 1 każdej frazy, potem 2 itd., z opisami i zapisem po każdej stronie."""
    return linkedin_rundy.zbierz_rundami(sys.modules[__name__], k)
