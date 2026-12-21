"""Skrypt naprawczy uruchamiany wyłącznie na tymczasowej bazie."""

import sqlite3
import subprocess
import sys
from contextlib import closing

from pomoc import KORZEN


def test_naprawa_czysci_tylko_bledne_kanaly_po_podaniu_zapisz(tmp_path):
    plik = tmp_path / "oferty z testu.db"
    skrypt = KORZEN / "bin/napraw-kanaly-erecruiter-blog.py"
    wiersze = [
        (624, 1, "eRecruiter", "https://erecruiter.pl/blog/", "WYSŁANE"),
        (624, 2, "eRecruiter", "https://www.erecruiter.pl/BLOG/porady", ""),
        (624, 3, "eRecruiter", "https://system.erecruiter.pl/Offer.aspx?WebID=abc", ""),
        (624, 4, "pracuj.pl", "https://www.pracuj.pl/praca/rola,oferta,123", ""),
    ]
    with closing(sqlite3.connect(plik)) as baza, baza:
        baza.execute("CREATE TABLE oferty (tab, id, kanal, kanal_url, status_aplikacji)")
        baza.executemany("INSERT INTO oferty VALUES (?, ?, ?, ?, ?)", wiersze)

    def stan():
        with closing(sqlite3.connect(plik)) as baza:
            return baza.execute("SELECT * FROM oferty ORDER BY id").fetchall()

    def uruchom(*flagi):
        return subprocess.check_output([sys.executable, skrypt, plik, *flagi], text=True)

    assert "Kanały do wyczyszczenia (próba na sucho): 2" in uruchom()
    assert stan() == wiersze
    assert "Wyczyszczone kanały: 2" in uruchom("--zapisz")
    assert stan() == [(624, 1, "", "", "WYSŁANE"), (624, 2, "", "", ""), *wiersze[2:]]
    assert "Wyczyszczone kanały: 0" in uruchom("--zapisz")
