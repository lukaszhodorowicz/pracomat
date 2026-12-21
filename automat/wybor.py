"""Kolejka dnia z puli ofert: klucz kolejności (D-2026-07-26-35) i bramki a, b, d, e, f, h z planu.

Bramka b (kanał) odrzuca tylko na poziomie 3; poziomy 1 i 2 oznaczają ofertę etykietą.

Każda oferta z okna trafia do kolejki albo do pominiętych z dokładnie jednym powodem.
Bramki c (żywotność, sieć) i g (sita treści) to faza 2: miejsce w kodzie jest oznaczone niżej.
"""

from __future__ import annotations

import datetime
import re
from collections import Counter

from automat.kolejka_kryteria import DATA, DOMYSLNE as KRYTERIA_DOMYSLNE, DOMYSLNE_BRAMKI
from automat.kolejka_kryteria import data_publikacji, grupa, klucz_sortu, kolejnosc, ocena, w_oknie
from automat.konfiguracja import DOMYSLNE
from automat import slad, slad_etapy, stan as st, wybor_slad
from automat import polityka_duplikatow as dedup
from automat.dedup import firma_klucz, klucze_wiersza, pasuje_katalog
from automat.konfiguracja import system_dla_adresu
from automat.migracja_kanalu import powtorka_oferty
from odsiew.nieocenione import nieoceniona

KANDYDACI = ("KANDYDAT", "SZKOLENIE_AI")
PREFIKS_WORKA = "DO_POTWIERDZENIA"
DUPLIKAT_KOLEJKI = "duplikat: ta sama oferta jest już w kolejce dnia"


@slad.wezel("Wybór: bramka kanału")
def _kanal(o: dict, systemy: dict, bramki):
    """Etykiety kanału i powód pominięcia zgodnie z poziomem wybranym w ustawieniach konta."""
    adres = o["kanal_url"]
    if not adres:
        powod = "kanał: brak adresu formularza (wymaga zwiadu)"
        return slad_etapy.decyzja((powod if "brak_adresu" in bramki else None, ["wymaga zwiadu"]), powod)
    s = system_dla_adresu(systemy, adres)
    if s is None:
        powod = "kanał: nieznany system"
        return slad_etapy.decyzja((powod if "nieznany" in bramki else None, ["nieznany system"]), powod)
    etyk = [s.nazwa] + (["wymaga logowania"] if s.wymaga_logowania else [])
    if "logowanie" in bramki and s.wymaga_logowania:
        powod = f"kanał: {s.nazwa} wymaga logowania"
        return slad_etapy.decyzja((powod, etyk), powod)
    if "niezaliczony" in bramki and not s.zaliczony:
        powod = f"kanał: {s.nazwa} jeszcze niezaliczony"
        return slad_etapy.decyzja((powod, etyk), powod)
    return slad_etapy.decyzja((None, etyk), f"System {s.nazwa} spełnia aktywne bramki kanału")


def _klucze_dnia(o: dict, kon) -> set:
    """Klucze, po których druga taka sama oferta nie wejdzie do tej samej kolejki dnia."""
    klucze = klucze_wiersza(o["job_id"], o["url"], o["firma"], o["tytul"])
    return dedup.pasujace(klucze, dedup.klucze(kon.dane, "kolejka_dnia"))


def _wyslane_dzis(wyslane: list, dzis: datetime.date) -> set:
    """Firmy, do których dziś już poszło zgłoszenie (data w statusie WYSŁANE)."""
    wynik = set()
    for w in wyslane:
        m = DATA.search(w["status"])
        if m and m.group(0) == dzis.isoformat():
            wynik.add(firma_klucz(w["firma"]))
    return wynik


@slad.wezel("Wybór: bramka duplikatu")
def _dubel(o: dict, klucze_wyslane: set, katalogi: list, zajete: set, rejestr=None, *, reguly=None):
    """Bramka d: powód duplikatu (WYSŁANE w obu tabelach, kolejka dnia, rejestr dubli, teczka w wyniki/)."""
    klucze = klucze_wiersza(o["job_id"], o["url"], o["firma"], o["tytul"])
    wyslane = dedup.klucze(reguly or {}, "kolejka_wyslane")
    dzis = dedup.klucze(reguly or {}, "kolejka_dnia")
    if dedup.pasujace(klucze, wyslane) & klucze_wyslane:
        powod = "duplikat: ta oferta jest już WYSŁANA (firma plus tytuł)"
        return slad_etapy.decyzja(powod, powod, klucze=klucze)
    if dedup.pasujace(klucze, dzis) & zajete:
        return slad_etapy.decyzja(DUPLIKAT_KOLEJKI, DUPLIKAT_KOLEJKI, klucze=klucze)
    trafienie = rejestr.szukaj(o) if rejestr is not None and "rejestr" in wyslane else None  # bliźniak z CV, w toku albo wysłany (dubel.py)
    if trafienie and trafienie.rodzaj == "podobne":  # podobne CV: etykieta; automat nie omija starej kontroli katalogu niżej
        o["etykiety"].append(f"podobne CV: {trafienie.data.isoformat()}")
    elif trafienie:
        return slad_etapy.decyzja(trafienie.powod, trafienie.powod, trafienie=trafienie)
    if "teczka" in wyslane and any(pasuje_katalog(k, o["firma"], o["tytul"]) for k in katalogi):
        powod = "duplikat: teczka tej oferty już leży w wyniki/"
        return slad_etapy.decyzja(powod, powod, klucze=klucze)
    return slad_etapy.decyzja(None, "Brak duplikatu blokującego wybór", klucze=klucze, etykiety=o.get("etykiety", []))


def dzien_kolejki(
    kon, teraz: datetime.datetime | None = None, na_dzien: datetime.date | None = None
) -> datetime.date:
    """Dzień, na który układamy kolejkę: `na_dzien`, a bez niego dziś przed `przelom_dnia`, jutro od tej godziny."""
    if na_dzien is not None:
        return na_dzien
    teraz = teraz or datetime.datetime.now().astimezone()
    godz, minuty = map(int, kon.dane["przelom_dnia"].split(":"))
    dzien = teraz.date()
    if (teraz.hour, teraz.minute) >= (godz, minuty):
        dzien += datetime.timedelta(days=1)
    return dzien


def ile_dzis(
    wyslane: list, katalogi: list, stany_dzis: int, dzis: datetime.date
) -> int:
    """Zużyty limit dnia kolejki: większe z (teczki z dnia, WYSŁANE z dnia) plus oferty wzięte na stronie."""
    sufiks = "-" + dzis.isoformat()
    teczki = sum(1 for k in katalogi if k.endswith(sufiks))
    wys = sum(1 for w in wyslane if dzis.isoformat() in w["status"])
    return max(teczki, wys) + stany_dzis


@slad_etapy.kolejka
def wybierz(
    oferty: list,
    wyslane: list,
    katalogi: list,
    kon,
    stany: dict | None = None,
    dzis: datetime.date | None = None,
    zuzyte_dzis: int = 0,
    rejestr=None,
    wziete=frozenset(),
) -> dict:
    """Składa wynik biegu: kolejka dnia, pominięte z powodem, DO_POTWIERDZENIA, nieocenione i liczby kontrolne.

    `dzis` to DZIEŃ KOLEJKI (nie zawsze dzisiejszy, patrz `dzien_kolejki`): okno ofert, limit
    i reguła „firma dostała już zgłoszenie” liczą się dla niego. `rejestr` (`dubel.Rejestr`) liczy wiek CV
    od dzisiejszej daty kalendarzowej; bez niego bramka d działa jak przed fazą 4. `wziete`: numery ofert, które
    wybór przekazał do pisania w trakcie tego cyklu (`cykl_wybor.py`): zostają w kolejce i zajmują swoje miejsca.
    """
    dzis = dzis or dzien_kolejki(kon)
    stany, poziom = stany or {}, kon.poziom
    progi, okno = kon.dane["progi_kolejki"], kon.dane["okno_dni"]
    prog_masowy, limit = kon.dane["prog_masowy"], kon.dane["limit_cv_dziennie"]
    kandydaci = [o for o in oferty if o["triaz"] in KANDYDACI]
    # oferta bez werdyktu modelu (NIEOCENIONA albo stary bezpiecznik w worku) to nie „niepewna”: osobna lista
    nieoc = [o for o in oferty if nieoceniona(o["triaz"], o.get("powod_odsiewu"))]
    worek = [
        o
        for o in oferty
        if o["triaz"].startswith(PREFIKS_WORKA)
        and not nieoceniona(o["triaz"], o.get("powod_odsiewu"))
    ]
    bez_daty = kon.dane.get("kolejka", {}).get("bez_daty", KRYTERIA_DOMYSLNE["bez_daty"])
    priorytety = kon.dane.get("kolejka", {}).get("priorytety_triazu", KRYTERIA_DOMYSLNE["priorytety_triazu"])
    sortowanie = kon.dane.get("kolejka", {}).get("sortowanie", KRYTERIA_DOMYSLNE["sortowanie"])
    bez_progu = kon.dane.get("kolejka", {}).get("werdykty_bez_progu", KRYTERIA_DOMYSLNE["werdykty_bez_progu"])
    ustawione_bramki = kon.dane.get("kolejka", {}).get("reguly_kanalu", {})
    bramki_poziomow = (
        ustawione_bramki.get("poziom_1", DOMYSLNE_BRAMKI["poziom_1"]),
        ustawione_bramki.get("poziom_2", DOMYSLNE_BRAMKI["poziom_2"]),
        ustawione_bramki.get("poziom_3", DOMYSLNE_BRAMKI["poziom_3"]),
    )
    nieoc_okno = [o for o in nieoc if w_oknie(o, okno, dzis, bez_daty)]
    kand_okno = [o for o in kandydaci if (o["tab"], o["id"]) in wziete or w_oknie(o, okno, dzis, bez_daty)]
    worek_okno = [o for o in worek if w_oknie(o, okno, dzis, bez_daty)]
    liczba_firm = Counter(firma_klucz(o["firma"]) for o in kand_okno)
    klucze_wyslane = set().union(
        *(
            klucze_wiersza(w["job_id"], w["url"], w["firma"], w["tytul"])
            for w in wyslane
        )
    )
    odloz = kon.dane.get("kolejka", {}).get("odloz_po_wysylce_do_firmy", DOMYSLNE["kolejka"]["odloz_po_wysylce_do_firmy"])
    firmy_dzis = _wyslane_dzis(wyslane, dzis) if odloz else set()
    limit_masowego = kon.dane.get("kolejka", {}).get("limit_dzienny_masowego", DOMYSLNE["kolejka"]["limit_dzienny_masowego"])
    kolejka, pominiete, zajete, uzyte_masowe = [], [], set(), Counter()
    for o in (o for o in kand_okno if (o["tab"], o["id"]) in wziete):
        zajete |= _klucze_dnia(o, kon)
        uzyte_masowe[firma_klucz(o["firma"])] += liczba_firm[firma_klucz(o["firma"])] > prog_masowy
    miejsc = max(limit - zuzyte_dzis - sum((o["tab"], o["id"]) in wziete for o in kand_okno), 0)
    nowych = 0

    for o in kolejnosc(kand_okno, progi, priorytety=priorytety, bez_progu=bez_progu, sortowanie=sortowanie):
        pasmo = grupa(o, progi, bez_progu)
        ref, wzieta = powtorka_oferty(o), (o["tab"], o["id"]) in wziete
        o = {
            **o,
            "grupa": (
                "szkolenia AI" if o["triaz"] == "SZKOLENIE_AI" else "bez progu",
                "≥ %d%%" % progi[0],
                "%d–%d%%" % (progi[1], progi[0] - 1),
                "poniżej",
            )[pasmo],
            "ocena": ocena(o),
            "data": data_publikacji(o),
        }
        fk = firma_klucz(o["firma"])
        stan_o = stany.get((o["tab"], o["id"]), st.NOWA)
        powod, o["etykiety"] = None, []
        if ref:
            powod = f"powtórka oferty {ref}"
        elif stan_o not in (st.NOWA, st.POMINIETA):
            powod = f"już w toku: {stan_o}"
        elif o["status"]:
            powod = "bramka a: wiersz ma już status w Baserow"
        elif pasmo == 3:
            powod = f"ocena wstępna poniżej {progi[1]}%"
        with slad.oferta(o["tab"], o["id"], o["firma"]):
            if powod is None:
                powod, o["etykiety"] = _kanal(o, kon.systemy, bramki_poziomow[poziom - 1])
            if powod is None and not wzieta:
                powod = _dubel(o, klucze_wyslane, katalogi, zajete, rejestr, reguly=kon.dane)
            if wzieta:  # decyzja zapadła w trakcie cyklu; bramki dają już tylko etykiety
                _dubel(o, set(), [], set(), rejestr, reguly=kon.dane)
                powod = None
        if powod is None and fk in firmy_dzis and not wzieta:
            powod = f"firma dostała już zgłoszenie {dzis.isoformat()}: na następny dzień"
        if powod is None and liczba_firm[fk] > prog_masowy:
            o["etykiety"].append(f"masowy nadawca ({liczba_firm[fk]} ofert)")
            if uzyte_masowe[fk] >= limit_masowego and not wzieta:
                limit_tekst = "jedną" if limit_masowego == 1 else str(limit_masowego)
                powod = f"masowy nadawca: {o['firma']} ({liczba_firm[fk]} ofert), automat bierze {limit_tekst} dziennie"
        # faza 2: tu dojdą bramka c (żywotność, sieć) i bramka g (tanie sita treści w kodzie)
        if powod is None and nowych >= miejsc and not wzieta:
            powod = f"limit dnia: {limit} ofert (zużyte w dniu {dzis.isoformat()}: {zuzyte_dzis})"
        o["etykieta"] = ", ".join(o["etykiety"])
        if powod:
            pominiete.append({**o, "powod": powod})
            continue
        kolejka.append(o)
        if wzieta:
            continue
        nowych += 1
        zajete |= _klucze_dnia(o, kon)
        if liczba_firm[fk] > prog_masowy:
            uzyte_masowe[fk] += 1

    potw = [
        {
            **o,
            "ocena": ocena(o),
            "data": data_publikacji(o),
            "etykieta": o["triaz"].replace(PREFIKS_WORKA, "").strip("_") or "ogólny",
        }
        for o in sorted(worek_okno, key=klucz_sortu, reverse=True)
    ]
    nieocenione = [
        {**o, "ocena": ocena(o), "data": data_publikacji(o), "etykieta": "nieoceniona"}
        for o in sorted(nieoc_okno, key=klucz_sortu, reverse=True)
    ]
    masowi = [
        {
            "firma": next(
                o["firma"] for o in kand_okno if firma_klucz(o["firma"]) == f
            ),
            "liczba": n,
        }
        for f, n in liczba_firm.most_common()
        if n > prog_masowy
    ]
    inne = len(oferty) - len(kandydaci) - len(worek) - len(nieoc)
    liczby = {
        "bez_statusu": len(oferty),
        "kandydaci_w_oknie": len(kand_okno),
        "kandydaci_poza_oknem": len(kandydaci) - len(kand_okno),
        "do_potwierdzenia_w_oknie": len(potw),
        "do_potwierdzenia_poza_oknem": len(worek) - len(worek_okno),
        "nieocenione_w_oknie": len(nieocenione),
        "nieocenione_poza_oknem": len(nieoc) - len(nieoc_okno),
        "inne_triaze": inne,
        "kolejka": len(kolejka),
        "pominiete": len(pominiete),
        "powody": dict(
            Counter(re.sub(r"\(.*", "", p["powod"]).strip(" :") for p in pominiete)
        ),
    }
    wynik = {
        "data": dzis.isoformat(),
        "poziom": poziom,
        "kolejka": kolejka,
        "pominiete": pominiete,
        "do_potwierdzenia": potw,
        "nieocenione": nieocenione,
        "masowi": masowi,
        "liczby": liczby,
    }
    if slad.wlaczony():
        wybor_slad.zapisz(oferty, wynik, progi, limit, zuzyte_dzis, okno, dzis, bez_daty,
                          kandydaci=KANDYDACI, prefiks_worka=PREFIKS_WORKA)
    return wynik
