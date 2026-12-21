"""Reguły biegu LinkedIna z przeglądu cv-match-246: porządek rund, wynik niezależny od N, przerwa tylko po odmowie, wspólny stop, liczniki.

Atrapa sieci wstrzymuje wybrane odpowiedzi zdarzeniami, więc kolejność nadejścia odpowiedzi jest wymuszona, a nie losowa.
Limit czasu na zdarzeniach wykrywa tylko zakleszczenie.
"""

from __future__ import annotations

import itertools
import threading
import urllib.error

import pytest

from atrapy import kontekst
from czujka.http import Blokada, Http
from czujka.pula_linkedin import LinkedinZatrzymany, PulaLinkedin, Statystyki
from czujka.zrodla import linkedin, linkedin_frazy
from odsiew import opisy_linkedin
from test_czujka_http import Odp, blad
from test_czujka_linkedin_rundy import Zegar, karty_html, opis_html, ust_linkedin
from test_czujka_pula_linkedin import LIMIT_S, zapytanie_listy

PUSTY_OPIS = "<html>bez kontenera opisu</html>"


def nazwa(url: str) -> str:
    """Krótka nazwa zapytania: `A1` to strona 1 frazy A, sam numer to opis oferty."""
    if not url.startswith(linkedin.BAZA_LISTING):
        return url.rsplit("/", 1)[1]
    fraza, start = zapytanie_listy(url)
    return f"{fraza}{start // 10 + 1}"


class Siec:
    """Odpowiedzi po nazwie zapytania; `czeka_na[x] = y` wstrzymuje odpowiedź x, aż zacznie się albo skończy zapytanie y."""

    def __init__(self, odpowiedzi: dict, czeka_na: dict | None = None):
        self.odpowiedzi, self.czeka_na = odpowiedzi, czeka_na or {}
        self.cond = threading.Condition()
        self.wyslane: list[str] = []
        self.skonczone: list[str] = []

    def __call__(self, zapytanie, timeout=None):
        n = nazwa(zapytanie.full_url)
        with self.cond:
            self.wyslane.append(n)
            proba = self.wyslane.count(n)
            self.cond.notify_all()
            if n in self.czeka_na:
                assert self.cond.wait_for(lambda: self.czeka_na[n](self), LIMIT_S), f"zakleszczenie przy {n}: {self.wyslane}"
        try:
            odp = self.odpowiedzi.get(n, "" if n[0].isalpha() else opis_html(n))
            if isinstance(odp, list):
                odp = odp[min(proba, len(odp)) - 1]
            if isinstance(odp, Exception):
                raise odp
            return Odp(odp)
        finally:
            with self.cond:
                self.skonczone.append(n)
                self.cond.notify_all()


def bieg(siec, grupy, naraz, pula=None, spij=None, **zmiany):
    zegar, przerwy = Zegar(), []

    def domyslne_spij(s):
        przerwy.append(s)
        zegar.spij(s)

    http = Http(odstep_s=0, otworz=siec, spij=spij or domyslne_spij, zegar=zegar)
    k = kontekst(ust_linkedin(grupy, **{"zapytan_naraz": naraz, "odmow_pod_rzad": 20, **zmiany}), http, stan={})
    k.pula = pula
    return linkedin.zbierz(k), k, przerwy


def wynik(w, k):
    """Wszystko, co z biegu widzi użytkownik i następny bieg, bez miar czasu i liczby zapytań."""
    grupy = k.stan["linkedin"]["grupy"]
    return {
        "oferty": [(o["job_id"], o["tytul"], o["opis"]) for o in w.oferty], "pobrane": w.pobrane, "odrzucone": w.odrzucone,
        "znaczniki": {g: sorted(linkedin_frazy.wpisy_frazy(s)) for g, s in grupy.items()},
        "alarmy": w.alarmy, "wstrzymany": w.wstrzymany, "przerwany": w.przerwany, "bledy": w.bledy,
        "rundy": w.podsumowanie.split("; zapytań")[0],
    }


# --- 1. Porządek rund na każdej głębokości ---


def _strony(frazy: str, stron: int) -> dict:
    return {f"{f}{s + 1}": karty_html([1000 * (i + 1) + s]) for i, f in enumerate(frazy) for s in range(stron)}


@pytest.mark.parametrize("naraz", [1, 2, 3, 5])
@pytest.mark.parametrize("wolne", ["lista", "opis", "odmowa"])
@pytest.mark.parametrize("runda", [1, 2, 3])
def test_strona_nie_wyprzedza_wczesniejszej_rundy_innej_aktywnej_frazy(naraz, wolne, runda):
    """Wolna lista, wolny opis albo ponawiana odmowa frazy B w każdej rundzie: lista strony r+1 nie wychodzi przed stroną r."""
    odp = _strony("ABC", 4)
    cel = f"B{runda}" if wolne != "opis" else str(2000 + runda - 1)
    if wolne == "odmowa":
        odp[cel] = [blad(429), blad(429), odp[cel]]
    czeka = {}
    if wolne != "odmowa" and naraz > 1:  # B czeka, aż pozostałe wątki zrobią wszystko, co im wolno w tej rundzie
        czeka[cel] = lambda s: {f"A{runda}", f"C{runda}"} <= set(s.skonczone)
    siec = Siec(odp, czeka)
    w, k, _ = bieg(siec, {"g": ["A", "B", "C"]}, naraz)
    assert not w.przerwany, w.bledy
    rundy = [int(n[1:]) for n in siec.wyslane if n[0].isalpha()]
    assert rundy == sorted(rundy), siec.wyslane
    assert [f"{f}{nr + 1}" for f, nr in k.kolejka_linkedin.wziete] == [f"{f}{r}" for r in range(1, 6) for f in "ABC"]
    assert len(w.oferty) == 12


# --- 2. Ten sam wynik przy każdym N i każdej kolejności odpowiedzi ---

TYTUL = "AI Consultant"
WSPOLNE = {
    "puste opisy wspólnych kart dwóch grup": (
        {"gA": ["A"], "gB": ["B"]}, {"A1": karty_html([1]), "B1": karty_html([1, 2, 3]), "2": PUSTY_OPIS, "3": PUSTY_OPIS},
    ),
    "puste tytuły wspólnych kart dwóch grup": (
        {"gA": ["A"], "gB": ["B"]},
        {"A1": karty_html([1, 4, 5]), "B1": karty_html([1]) + karty_html([2, 3]).replace(f"{TYTUL} 2", "").replace(f"{TYTUL} 3", "")},
    ),
    "wersja karty odrzucana przez filtr w jednej frazie": (
        {"gA": ["A"], "gB": ["B"]}, {"A1": karty_html([1, 2], "Praktykant"), "B1": karty_html([1, 2, 3])},
    ),
    "wersja karty bez tytułu w jednej frazie": (
        {"gA": ["A"], "gB": ["B"]}, {"A1": karty_html([1, 2]).replace(f"{TYTUL} 1", ""), "B1": karty_html([1, 3])},
    ),
    "bezpiecznik pełnej próbki w rundzie 2": (
        {"gA": ["A"], "gB": ["B"]},
        {"A1": karty_html([1, 2]), "B1": karty_html([2, 3]), "A2": karty_html([4, 5, 6]), "B2": karty_html([6, 7]),
         "4": PUSTY_OPIS, "5": PUSTY_OPIS, "6": PUSTY_OPIS},
    ),
    "błąd listy w środku rundy": (
        {"gA": ["A", "C"], "gB": ["B"]}, {"A1": karty_html([1, 2]), "C1": blad(400), "B1": karty_html([1, 3])},
    ),
    "błąd opisu w środku strony": (
        {"gA": ["A", "C"], "gB": ["B"]},
        {"A1": karty_html([1, 2, 3]), "2": blad(400), "C1": karty_html([4]), "B1": karty_html([1, 5])},
    ),
}


@pytest.mark.parametrize("naraz", [2, 3, 5])
@pytest.mark.parametrize("pierwsza_szybsza", [True, False])
@pytest.mark.parametrize("przypadek", WSPOLNE)
def test_dedup_filtry_i_bezpieczniki_jak_przy_jednym_zapytaniu(przypadek, pierwsza_szybsza, naraz):
    grupy, odp = WSPOLNE[przypadek]
    ust = {"min_probka": 4, "prog_pustych": 0.5}
    jeden = Siec(odp)
    wzor = wynik(*bieg(jeden, grupy, 1, **ust)[:2])
    druga = [*itertools.chain(*grupy.values())][1] + "1"  # idzie w parze z A1 już przy dwóch zapytaniach naraz
    szybsza, wolniejsza = ("A1", druga) if pierwsza_szybsza else (druga, "A1")
    siec = Siec(odp, {wolniejsza: lambda s: szybsza in s.skonczone})
    assert wynik(*bieg(siec, grupy, naraz, **ust)[:2]) == wzor
    opisy = [n for n in siec.wyslane if n.isdigit()]
    assert len(opisy) == len(set(opisy))  # każda oferta ma jedno pobranie opisu


def test_wspolna_oferta_zostaje_przy_grupie_a_gdy_grupa_b_odpowie_szybciej():
    """Przykład z przeglądu: A ma ofertę 1, B ma 1, 2, 3, z czego 2 i 3 bez opisu. Zostaje 1, a B nie dostaje znacznika."""
    grupy, odp = WSPOLNE["puste opisy wspólnych kart dwóch grup"]
    w, k, _ = bieg(Siec(odp, {"A1": lambda s: "B1" in s.skonczone}), grupy, 2, min_probka=20, prog_pustych=0.5)
    assert [o["job_id"] for o in w.oferty] == ["1"]
    assert "gA" in k.stan["linkedin"]["grupy"] and "gB" not in k.stan["linkedin"]["grupy"]


# --- 3. Przerwa tylko po odmowie ---


@pytest.mark.parametrize("gdzie", ["A1", "1"])
@pytest.mark.parametrize("awaria", [lambda: blad(500), lambda: blad(503), lambda: urllib.error.URLError("sieć"), TimeoutError])
def test_5xx_i_blad_sieci_wracaja_bez_przerwy_i_zeruja_serie_odmow(gdzie, awaria):
    dobra = karty_html([1]) if gdzie == "A1" else opis_html("1")
    odp = {"A1": karty_html([1]), gdzie: [blad(429), awaria(), blad(429), dobra]}
    siec = Siec(odp)
    w, _, przerwy = bieg(siec, {"g": ["A"]}, 1, odmow_pod_rzad=2, przerwa_po_odmowie_s=7)
    assert not w.przerwany, w.bledy
    assert [o["job_id"] for o in w.oferty] == ["1"]
    assert przerwy == [7.0, 7.0]  # po dwóch odmowach; po awarii nic
    assert "zapytań: 6, odmów: 2, najdłuższa seria odmów: 1" in w.podsumowanie


def test_stala_awaria_5xx_konczy_bieg_po_trzech_probach_bez_przerw():
    siec = Siec({"A1": blad(503)})
    w, _, przerwy = bieg(siec, {"g": ["A"]}, 5)
    assert w.przerwany and "lista przerwana" in w.bledy[0]
    assert (siec.wyslane, przerwy) == (["A1"] * 3, [])


# --- 4. Limit odmów zatrzymuje cały bieg LinkedIna ---


def _dociagacz(siec, pula):
    return opisy_linkedin.Dociagacz(http=Http(odstep_s=0, otworz=siec), spij=lambda s: None, zamek=pula)


def _wiersz(nr: str) -> dict:
    return {"Job URL": f"https://www.linkedin.com/jobs/view/{nr}", "Job ID": nr}


@pytest.mark.parametrize("sprawca", ["A1", "1"])
def test_limit_odmow_w_czujce_blokuje_proby_innych_watkow_po_pauzie_i_dociaganie(sprawca):
    """Wątek B jest w pauzie po odmowie, gdy A dochodzi do limitu: po pauzie nic nie wysyła, a dociąganie też już nie pyta."""
    limit = threading.Event()
    b_w_pauzie = threading.Event()
    watek = threading.local()
    pula = PulaLinkedin(naraz=2, przerwa_po_odmowie_s=3, odmow_pod_rzad=3)
    oryginalne = pula.zatrzymaj

    def zatrzymaj(powod):
        oryginalne(powod)
        limit.set()

    pula.zatrzymaj = zatrzymaj
    siec = Siec({"A1": karty_html([1]), "B1": blad(429), sprawca: blad(429)})
    oryginalna_siec = siec.__call__

    def otworz(zapytanie, timeout=None):
        watek.n = nazwa(zapytanie.full_url)
        return oryginalna_siec(zapytanie, timeout)

    def spij(_s):
        if watek.n == "B1":
            b_w_pauzie.set()
            assert limit.wait(LIMIT_S)
        else:
            assert b_w_pauzie.wait(LIMIT_S)

    w, k, _ = bieg(otworz, {"g": ["A", "B"]}, 2, pula=pula, spij=spij)
    assert siec.wyslane.count(sprawca) == 3
    assert siec.wyslane.count("B1") == 1
    assert w.przerwany and len(w.bledy) == 1 and ("lista" if sprawca == "A1" else "strona ogłoszenia") in w.bledy[0]
    assert w.zatrzymany == pula.zatrzymana != ""
    przed = list(siec.wyslane)
    opis, info = _dociagacz(siec, pula).opis(_wiersz("77"))
    assert opis is None and "BŁĄD LinkedIn" in info
    assert siec.wyslane == przed


def test_limit_odmow_w_dociaganiu_zatrzymuje_czujke():
    pula = PulaLinkedin(naraz=2, odmow_pod_rzad=3)
    siec = Siec({"77": blad(429), "A1": karty_html([1])})
    assert _dociagacz(siec, pula).opis(_wiersz("77"))[0] is None
    w, _, _ = bieg(siec, {"g": ["A"]}, 2, pula=pula)
    assert siec.wyslane == ["77"] * 3
    assert w.przerwany and "lista przerwana" in w.bledy[0] and not w.oferty


def test_limit_odmow_budzi_czekajacych_na_miejsce_i_nie_wypuszcza_ich():
    pula = PulaLinkedin(naraz=1, odmow_pod_rzad=1)
    w_sieci, zwolnij, wyniki = threading.Event(), threading.Event(), []

    def odmowa():
        w_sieci.set()
        assert zwolnij.wait(LIMIT_S)
        raise Blokada("HTTP 429")

    def sprobuj(zapytanie):
        try:
            wyniki.append(pula.wykonaj(zapytanie))
        except Blokada as e:
            wyniki.append(type(e))

    czekajacy = threading.Thread(target=sprobuj, args=(lambda: "wyszło",))
    sprawca = threading.Thread(target=sprobuj, args=(odmowa,))
    sprawca.start()
    assert w_sieci.wait(LIMIT_S)
    czekajacy.start()
    zwolnij.set()
    for t in (sprawca, czekajacy):
        t.join(LIMIT_S)
    assert sorted(wyniki, key=str) == sorted([Blokada, LinkedinZatrzymany], key=str)


# --- 5. Liczniki to zapytania wysłane w sieć ---


def test_licznik_zapytan_zgadza_sie_z_siecia_przy_ponowieniach_i_braku_budzetu():
    siec = Siec({"A1": [blad(503), TimeoutError(), karty_html([1])], "1": [blad(429), opis_html("1")]})
    w, k, _ = bieg(siec, {"g": ["A"]}, 1)
    assert f"zapytań: {len(siec.wyslane)}, odmów: 1" in w.podsumowanie
    assert k.statystyki.zapytania == k.http.licznik["zapytania"] == 6

    http = Http(odstep_s=0, otworz=siec, zegar=lambda: 0.0)
    http.ustaw_budzet(0)
    stat = Statystyki()
    with pytest.raises(Blokada):
        PulaLinkedin().wykonaj(lambda: http.tekst("https://example.test/"), stat=stat)
    assert (stat.zapytania, stat.odmowy) == (0, 0)  # kontrola budżetu nie wysłała zapytania
