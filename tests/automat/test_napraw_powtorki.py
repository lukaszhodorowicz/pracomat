"""Jednorazowa naprawa stanu oryginałów pominiętych przez kolejkę dnia."""

import sqlite3
import subprocess
import sys
from contextlib import closing

from pomoc import KORZEN

from automat import stan as st


def test_naprawa_na_sucho_kopia_i_ponowienie(tmp_path):
    baza = tmp_path / "stan.db"
    kopia = tmp_path / "stan.bak"
    powod = "duplikat: ta sama oferta jest już w kolejce dnia"
    stan = st.Stan(baza, 2)
    for tab, wiersz, p in ((625, 13387, powod), (625, 13388, powod), (624, 13387, powod),
                           (625, 13389, "limit dnia")):
        stan.przejdz(tab, wiersz, st.POMINIETA, "automat", p)
    for wiersz, p in (
        (13439, "powtórka oferty 625/13387: 87% (dubel wiersza 625/13387)"),
        (13440, "powtórka oferty 625/13387"),
        (13441, "kanał: brak danych (dubel wiersza 625/13388)"),
        (13442, "powtórka oferty 625/13389"),
    ):
        stan.przejdz(625, wiersz, st.WYBRANA, "automat")
        stan.przejdz(625, wiersz, st.ZATRZYMANA, "automat", p)
    przed = stan.stany()
    stan.zamknij()

    def uruchom(*flagi):
        return subprocess.check_output(
            [sys.executable, str(KORZEN / "bin/napraw-powtorki-kolejki.py"), str(baza), *flagi],
            text=True,
        )

    def odczytaj(plik):
        with closing(sqlite3.connect(plik)) as db:
            return {(t, w): s for t, w, s in db.execute("SELECT tab, wiersz, stan FROM aplikacje")}

    assert "Do przywrócenia: 1" in uruchom()
    assert odczytaj(baza) == przed
    assert "Do przywrócenia: 1" in uruchom("--wykonaj", "--kopia", str(kopia))
    assert odczytaj(kopia) == przed
    assert odczytaj(baza) == {**przed, (625, 13387): st.NOWA}
    assert "Do przywrócenia: 0" in uruchom("--wykonaj", "--kopia", str(tmp_path / "druga.bak"))
    with closing(sqlite3.connect(baza)) as db:
        assert db.execute(
            "SELECT z_stanu, do_stanu FROM decyzje WHERE tab=625 AND wiersz=13387 ORDER BY id DESC LIMIT 1"
        ).fetchone() == (st.POMINIETA, st.NOWA)
