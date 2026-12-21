"""Bieg LinkedIna rundami: strona 1 każdej frazy, potem 2 itd., z opisami i zapisem po każdej stronie.

Moduł wydzielony z `czujka/zrodla/linkedin.py`, żeby zachować czytelność i limit 300 linii na plik.
Okno czasu `f_TPR` liczy się od stałej chwili startu biegu (rośnie o czas, który upłynął między rundami).
Znacznik przejrzenia frazy zapisuje się dopiero po jej ostatniej stronie i udanym zapisie ofert; bezpiecznik
zepsutego parsera (`min_probka`, `prog_pustych`) działa przed zapisem na grupie fraz: oferty grupy czekają, aż jej próbka
ma `min_probka` kart i przechodzi próg; potem idą do zapisu po każdej stronie. Po ostatniej frazie grupy i na końcu biegu
mniejsza próbka zapisuje się tylko czysta (puste tytuły i opisy nie ponad `prog_pustych`); brudna nie trafia do bazy i czeka
do następnego biegu (bez znaczników, z alarmem). Wstrzymanie grupy porzuca jej oczekujące oferty i cofa znaczniki jej fraz
z tego biegu, także tych, które wcześniej przeszły próg, od razu w pliku stanu; wynik na sucho i z zapisem jest ten sam.
Błąd magazynu kończy bieg LinkedIna z `blad_magazynu`, a oferty zapisane wcześniej zostają w wyniku.
Strony i opisy bierze `zapytan_naraz` wątków z kolejki w kolejności rund (`linkedin_kolejka`, D-2026-12-17-02); reguły
jednej strony (`Bieg.przyjmij_liste`, `Bieg.zakoncz_strone`) kolejka woła pod zamkiem i zawsze w tym samym porządku stron,
więc dedup, filtry i bezpieczniki grup nie zależą od liczby wątków ani od tego, która odpowiedź przyszła pierwsza.
Podsumowanie do Dziennika podaje rundy, zapytania, odmowy, najdłuższą serię odmów oraz czas list i opisów.
"""

from __future__ import annotations

import copy
import datetime as dt

from automat.magazyn import BladMagazynu
from czujka.konfiguracja import TRYBY_LISTINGU_LINKEDIN, filtry_portalu
from czujka.oferta import Wynik
from czujka.tytuly import firmy_z_listy
from czujka.zrodla import linkedin_frazy
from czujka.zrodla.linkedin_kolejka import Kolejka, Strona


def _czas_zegara(k) -> float:
    """Bieżący czas zegara klienta HTTP (sekundy) albo 0.0 dla prostych atrap bez zegara."""
    czas_fn = getattr(k.http, "czas_s", None)
    return float(czas_fn()) if callable(czas_fn) else 0.0


def _sprawdz_bezpiecznik(
    k, w: Wynik, grupa: str, licznik: dict, bufor: dict, stan: dict, przed: dict,
    dod_n: int, dod_pt: int, dod_po: int,
) -> bool:
    """Aktualizuje liczniki grupy; przy próbce >= `min_probka` ponad progiem wstrzymuje zapis biegu.

    Oczekujące oferty porzuca, a znaczniki fraz tej grupy wracają do stanu sprzed biegu (następny bieg przeczyta je
    z szerszym oknem) od razu także w `czujka-stan.json`, pod blokadą sesji zapisu. Na sucho i z zapisem działa tak samo.
    """
    n, pt, po = licznik.get(grupa, (0, 0, 0))
    n, pt, po = n + dod_n, pt + dod_pt, po + dod_po
    licznik[grupa] = (n, pt, po)
    if n >= int(k.ust["min_probka"]) and max(pt, po) / n > k.ust["prog_pustych"]:
        w.wstrzymany = True
        w.alarmy.append(
            f"CZUJKA LINKEDIN: parser pękł? {pt}/{n} pustych tytułów, {po}/{n} pustych opisów (grupa {grupa}). Zapis wstrzymany."
        )
        bufor.clear()

        def _cofnij() -> bool:
            grupy = stan.setdefault("grupy", {})
            if grupa in (przed.get("grupy") or {}):
                grupy[grupa] = copy.deepcopy(przed["grupy"][grupa])
            else:
                grupy.pop(grupa, None)
            return True

        if k.zapisz_porcje is not None:
            k.zapisz_porcje(w, [], _cofnij)  # pod blokadą sesji, od razu na dysk: przerwanie nie zostawi znaczników grupy
        else:
            _cofnij()
        return True
    return False


def _zatwierdz_czysta(k, w: Wynik, grupa: str, licznik: dict, stan: dict, bufor: dict) -> None:
    """Zapisuje oczekujące oferty i znaczniki grupy, gdy jej próbka jest czysta; brudną małą próbkę odkłada do następnego biegu."""
    if grupa not in bufor:
        return
    n, pt, po = licznik.get(grupa, (0, 0, 0))
    if n and max(pt, po) / n > k.ust["prog_pustych"]:
        bufor.pop(grupa)
        w.alarmy.append(
            f"CZUJKA LINKEDIN: {pt}/{n} pustych tytułów, {po}/{n} pustych opisów (grupa {grupa}) w próbce mniejszej niż "
            f"{int(k.ust['min_probka'])} kart. Oferty i znaczniki grupy czekają do następnego biegu."
        )
        return
    linkedin_frazy.zatwierdz_grupe(k, w, grupa, stan, bufor)


class Bieg:
    """Stan jednego biegu LinkedIna wspólny dla wątków kolejki; metody `przyjmij_liste` i `zakoncz_strone` wołane pod zamkiem."""

    def __init__(self, li, k, w: Wynik):
        self.li, self.k, self.w = li, k, w
        stan = k.stan.setdefault("linkedin", {"grupy": {}, "cisza_biegi": 0})
        if not isinstance(stan.get("grupy"), dict):
            stan["grupy"] = {}
        self.stan, self.przed = stan, copy.deepcopy(stan)
        self.min_probka = int(k.ust["min_probka"])
        self.bez_filtra = not k.ust.get("filtr_czasu", True)
        self.max_stron = int(k.ust["stron_bez_filtra"] if self.bez_filtra else k.ust["max_stron_na_fraze"])
        self.najstarsza = (k.teraz - dt.timedelta(days=int(k.ust["dni_bez_filtra"]))).date().isoformat() if self.bez_filtra else ""
        self.filtry = k.ust.get("filtry") or filtry_portalu("linkedin")
        self.firmy = firmy_z_listy(self.filtry.get("firmy_blokowane"))
        self.kod_trybu = k.ust.get("tryb_listingu")
        self.tryb_listingu = TRYBY_LISTINGU_LINKEDIN.get(self.kod_trybu)
        self.pary = linkedin_frazy.kolejnosc_fraz(k.ust, stan)
        self.bazowe_tpr = {(g, f): li.okno_frazy((stan.get("grupy") or {}).get(g), f, k.ust, k.teraz) for g, f in self.pary}
        self.ids_frazy: dict[tuple[str, str], set] = {p: set() for p in self.pary}
        self.aktywne_w_grupie: dict[str, int] = {}
        for g, _ in self.pary:
            self.aktywne_w_grupie[g] = self.aktywne_w_grupie.get(g, 0) + 1
        self.widziane: set = set()
        self.licznik: dict = {}
        self.bufor: dict = {}
        self.strony_w_rundach: list[int] = []
        self.przeczytane_do_konca = 0
        self.start_zegara = _czas_zegara(k)

    def pobierz_liste(self, grupa: str, fraza: str, nr: int) -> str:
        """Zapytanie o stronę `nr` listy frazy (poza zamkiem); okno `f_TPR` rośnie o czas, który upłynął od startu biegu."""
        tpr = int(self.bazowe_tpr[(grupa, fraza)] + max(0.0, _czas_zegara(self.k) - self.start_zegara))
        parametry = self.li._parametry_strony(self.k, tpr, fraza, nr, self.bez_filtra, self.kod_trybu, self.tryb_listingu)
        return self.li._pobierz(self.k, self.li.BAZA_LISTING, parametry)

    def przyjmij_liste(self, strona: Strona, tresc: str, karty: list, zaleglych_opisow: int) -> None:
        """Dedup w biegu, filtry tytułów i firm, koniec frazy na pustej stronie albo stronie bez nowych numerów.

        Liczniki strony wchodzą do wyniku dopiero przy jej zapisie: strona przyjęta na zapas, która odpadnie, nic nie liczy.
        """
        nr = strona.nr
        strona.liczby = Wynik("linkedin", tabela=self.w.tabela)
        ids, ids_frazy = {x["job_id"] for x in karty}, self.ids_frazy[(strona.grupa, strona.fraza)]
        if not karty:
            strona.atrapa, strona.koniec_frazy = int(bool(tresc.strip()) and nr == 0 and len(tresc) > 5000), True
            return
        if ids <= ids_frazy:
            strona.koniec_frazy = True  # strona bez nowych numerów: endpoint przewija w kółko
            return
        ids_frazy |= ids
        karty_strony = self.li._filtruj_karty(
            self.k, strona.liczby, karty, self.widziane, self.filtry, self.firmy, self.najstarsza, self.tryb_listingu
        )
        strona.karty = [c for c in karty_strony if c["job_id"]]
        strona.koniec_frazy = nr == self.max_stron - 1
        try:
            self.li._pilnuj_rezerwy(self.k, len(karty_strony) + zaleglych_opisow)
        except self.li.RezerwaNaOpisy as e:
            strona.blad_rezerwy = str(e)

    def _dolicz(self, strona: Strona) -> None:
        """Liczniki strony (runda, pobrane, odrzucone) do wyniku biegu."""
        while len(self.strony_w_rundach) <= strona.nr:
            self.strony_w_rundach.append(0)
        self.strony_w_rundach[strona.nr] += 1
        self.w.pobrane += strona.liczby.pobrane
        self.w.widziane.extend(strona.liczby.widziane)  # karty strony przed odsiewem: słownik portali
        for powod, ile in strona.liczby.odrzucone.items():
            self.w.odrzucone[powod] = self.w.odrzucone.get(powod, 0) + ile

    def zakoncz_strone(self, kol: Kolejka, strona: Strona) -> None:
        """Strona z opisami: bezpiecznik grupy, bufor i zapis ofert, znacznik frazy, koniec biegu po rezerwie budżetu."""
        k, w, grupa = self.k, self.w, strona.grupa
        self._dolicz(strona)
        nowe = [strona.wiersze[i] for i in sorted(strona.wiersze)]
        pusty_tytul = sum(not strona.karty[i]["tytul"].strip() for i in strona.wiersze)
        pusty_opis = sum(not o["opis"].strip() for o in nowe)
        a = strona.atrapa
        if _sprawdz_bezpiecznik(
            k, w, grupa, self.licznik, self.bufor, self.stan, self.przed, len(nowe) + a, pusty_tytul + a, pusty_opis + a,
        ):
            kol.zatrzymaj()
            return
        zakonczona = strona.koniec_frazy and not strona.przerwano
        gotowe = [o for o in nowe if o["job_id"] and o["tytul"].strip()]
        if gotowe or zakonczona:
            self.bufor.setdefault(grupa, []).append((strona.fraza, gotowe, zakonczona))
        if zakonczona:
            self.aktywne_w_grupie[grupa] -= 1
            self.przeczytane_do_konca += 1
        if strona.przerwano:
            pass  # oczekujące oferty zapisze koniec biegu, z tym samym sprawdzeniem próbki
        elif self.licznik[grupa][0] >= self.min_probka:
            linkedin_frazy.zatwierdz_grupe(k, w, grupa, self.stan, self.bufor)  # próbka pełna i przeszła próg
        elif self.aktywne_w_grupie[grupa] == 0:
            _zatwierdz_czysta(k, w, grupa, self.licznik, self.stan, self.bufor)  # ostatnia fraza grupy: mała próbka tylko czysta
        if strona.blad_rezerwy and (not zakonczona or kol.cos_po(strona)):
            kol.przerwij(f"{grupa}: lista przerwana ({strona.blad_rezerwy})")


def zbierz_rundami(li, k) -> Wynik:
    """Czyta stronę 1 wszystkich fraz, potem stronę 2 itd.; po każdej stronie pobiera opisy i zapisuje oferty."""
    w = Wynik("linkedin", tabela=int(k.ust.get("tabela", 625)))
    li.pula_biegu(k)
    stat = li.statystyki(k)
    try:
        _zbierz(li, k, w)
    except BladMagazynu as e:  # raport i pliki JSON muszą powstać z ofertami zapisanymi przed błędem
        w.bledy.append(f"zapis do magazynu: {e}")
        w.blad_magazynu = w.przerwany = True
    w.zatrzymany = li.pula_biegu(k).zatrzymana
    w.podsumowanie = "; ".join(filter(None, (w.podsumowanie, stat.podsumowanie())))
    return w


def _zbierz(li, k, w: Wynik) -> None:
    b = Bieg(li, k, w)
    kol = k.kolejka_linkedin = Kolejka(b, int(k.ust["zapytan_naraz"]))
    kol.uruchom(b.pary)
    kol.zamknij_otwarte()
    if not w.wstrzymany:
        for grupa in list(b.bufor):
            _zatwierdz_czysta(k, w, grupa, b.licznik, b.stan, b.bufor)
        stan = b.stan
        stan["cisza_biegi"] = 0 if w.oferty else stan.get("cisza_biegi", 0) + 1
        if stan["cisza_biegi"] == int(k.ust["alarm_cisza_biegi"]):
            w.alarmy.append(
                f"CZUJKA LINKEDIN: zero nowych ofert przez {stan['cisza_biegi']} biegi z rzędu. Może spokojny okres, "
                "może ślepota: sprawdź bin/pomiar-linkedin-guest.py."
            )
    w.podsumowanie = linkedin_frazy.podsumowanie_rund(b.strony_w_rundach, b.przeczytane_do_konca)
