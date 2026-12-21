"""Odsiew skryptem, krok 6: pensja, czyli górny koniec widełek przeliczony na miesiąc wobec progu z Profilu.

Próg i jego waluta pochodzą z Profilu (`preferencje.prog_stawki`, `preferencje.waluta_stawki`; 0 wyłącza
kryterium), godziny, dni i kursy z pól `stawka.*`. Netto i brutto oferty nie są porównywane (jak w prototypie).
Oferta bez widełek dostaje wynik z pola `odsiew_skrypt.pensja.bez_widelek`; widełki bez okresu albo kursu
dają „nie wiem”. „Odpada” zamienia na „do weryfikacji” przebieg według pola
`odsiew_skrypt.weryfikuj_odrzucenia` (D-2026-12-12-02).
"""

import tomllib
from pathlib import Path

from automat import kryteria, slad
from odsiew import filtry_zrodla, ustawienia as ust
from odsiew.skrypt_ocena import NIE_WIEM, ODPADA, PRZECHODZI, do_sladu, ocena
from odsiew.skrypt_widelki import miesiecznie, przeliczenie, widelki

KROK = 6
PENSJA = "pensja"
PROFIL = "preferencje.prog_stawki"
DOMYSLNE = tomllib.loads(Path(__file__).with_name("skrypt_pensja_domyslne.toml").read_text(encoding="utf-8"))["pensja"]
BEZ_WIDELEK = (PRZECHODZI, NIE_WIEM)
PRZELICZENIE = "stawka.godziny_miesiaca, stawka.dni_miesiaca, stawka.kursy_pln"


def ustawienia(rekord):
    """Wartości pól grupy „pensja” i ich ścieżki, z nadpisaniem dla źródła oferty."""
    wspolne = (ust.DANE.get("odsiew_skrypt") or {}).get("pensja") or {}
    zrodlo = filtry_zrodla.portal(rekord)
    wlasne = ((ust.DANE.get("odsiew_skrypt_portali") or {}).get(zrodlo) or {}).get("pensja") or {}
    wartosci, reguly = {}, {}
    for pole, domyslna in DOMYSLNE.items():
        if wlasne.get(pole):
            wartosci[pole], reguly[pole] = wlasne[pole], f"odsiew_skrypt_portali.{zrodlo}.pensja.{pole}"
        else:
            wartosci[pole], reguly[pole] = wspolne.get(pole, domyslna), f"odsiew_skrypt.pensja.{pole}"
    return wartosci, reguly


def _kwota(x):
    return f"{x:,.0f}".replace(",", " ")


@slad.wezel("Odsiew skryptem: pensja")
def pensja(rekord):
    """Ocena pensji; odrzucenie zamienia na „do weryfikacji” przebieg (`odsiew/skrypt_przebieg.py`) według panelu."""
    stawka = kryteria.aktywne(ust.KANDYDAT).get("stawka")
    if not stawka:
        return do_sladu(ocena(PENSJA, PRZECHODZI, "kryterium wyłączone: próg 0", krok=KROK), PROFIL)

    wartosci, reguly = ustawienia(rekord)
    grupy, skad = widelki(rekord, wartosci["slowa_nie_o_placy"])
    if not grupy:
        decyzja = wartosci["bez_widelek"] if wartosci["bez_widelek"] in BEZ_WIDELEK else NIE_WIEM
        return do_sladu(ocena(PENSJA, decyzja, "oferta bez widełek (pola portalu i opis)", krok=KROK),
                        f"{PROFIL}, {reguly['bez_widelek']}, {reguly['slowa_nie_o_placy']}")

    p = przeliczenie(stawka["waluta"])
    regula = f"{PROFIL}, preferencje.waluta_stawki, {PRZELICZENIE}, {reguly['slowa_nie_o_placy']}"
    znane = [(m, g) for g in grupy if (m := miesiecznie(g, p)) is not None]
    if not znane:
        g = grupy[0]
        powod = f"widełki ({skad}) bez okresu albo kursu waluty: do {_kwota(g['do'])} {g['waluta']}"
        return do_sladu(ocena(PENSJA, NIE_WIEM, powod, g["cytat"], krok=KROK), regula)

    m, g = max(znane, key=lambda x: x[0])
    prog = stawka["wartosc"]
    powod = (f"górny koniec widełek ({skad}): {g['do']:,.2f} {g['waluta']}/{g['okres']} ≈ {_kwota(m)} {p['waluta']}/mies.; "
             f"próg {_kwota(prog)} {p['waluta']} {stawka['rozliczenie']}/mies.; netto/brutto oferty nie porównane"
             ).replace(",", " ")
    if m >= prog:
        return do_sladu(ocena(PENSJA, PRZECHODZI, powod, g["cytat"], krok=KROK), regula)
    return do_sladu(ocena(PENSJA, ODPADA, powod, g["cytat"], krok=KROK), regula)
