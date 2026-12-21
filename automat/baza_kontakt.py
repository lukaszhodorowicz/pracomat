"""Składa plik rdzenia `00-rdzen/dane-kontaktowe.md` z danych kandydata (`kandydat.toml`): jedno źródło kontaktu.

Plik ma komentarz „składane z danych kandydata” i jest przepisywany w całości, gdy zmieni się imię, e-mail,
telefon, LinkedIn albo kraj; dlatego wyciąg z CV nie kieruje tu żadnych faktów (miasto idzie do profilu).
Zapis idzie przez `baza_zapis` (historia, zapis atomowy, składanie bazowego CV).
"""

from __future__ import annotations

from pathlib import Path

import tomllib

from automat import baza_cv
from automat import baza_czytaj as bc
from automat import baza_zapis as bz

PLIK_KONTAKT = "00-rdzen/dane-kontaktowe.md"
KOMENTARZ_KONTAKT = "<!-- składane z danych kandydata (kandydat.toml); zmień je w ustawieniach, nie tutaj -->"
POLA_KONTAKTU = (("E-mail", "email"), ("Telefon", "telefon"), ("LinkedIn", "linkedin"))


def zloz_kontakt(dane, kandydat_toml, data=None) -> bool:
    """Składa `00-rdzen/dane-kontaktowe.md` z danych kandydata; False = treść faktów bez zmian."""
    with open(Path(kandydat_toml).expanduser(), "rb") as f:
        k = tomllib.load(f)
    zrodlo = "ustawienia"
    imie = " ".join(str(k.get(x, "")).strip() for x in ("imie", "nazwisko")).strip()
    kontakt = [(baza_cv.POLE_IMIE, imie)] + [
        (e, str(k.get(p, "")).strip()) for e, p in POLA_KONTAKTU
    ]
    fakty = {"Kontakt": [(e, v) for e, v in kontakt if v]}
    if str(k.get("kraj", "")).strip():
        fakty["Lokalizacja"] = [("Kraj", str(k["kraj"]).strip())]
    sciezka = bz.plik_bazy(dane, PLIK_KONTAKT)
    stare = bc.czytaj_plik(sciezka) if sciezka.is_file() else {"wpisy": []}
    nowe_tresci = [f"**{e}** — {v}." for sek in fakty.values() for e, v in sek]
    if [w["tresc"] for w in stare["wpisy"]] == nowe_tresci:
        return False
    out = [KOMENTARZ_KONTAKT, "# dane-kontaktowe"]
    for sekcja, pary in fakty.items():
        out += ["", f"## {sekcja}", ""] + [
            bz.linia_wpisu(f"**{e}** — {v}.", "", zrodlo, data) for e, v in pary
        ]
    bz.zapisz_zmiane(dane, sciezka, ["\n".join(out) + "\n"])
    return True
