"""Sprawdza wybór, klucze i eksport zdań do koszyków kompetencji."""

import hashlib
import json
import shutil
from pathlib import Path

from automat import baza_czytaj
from automat.baza_koszyki_zdania import main, wybierz, zdania

PRZYKLAD = Path(__file__).resolve().parents[2] / "dane" / "przyklad"


def test_wybor_i_kolejnosc_zdan():
    pliki_i_linie = [
        ("00-rdzen/deklaracje-ogolne.md", [5, 9, 13]),
        ("00-rdzen/doswiadczenie.md", [5, 6, 7, 8, 12, 13]),
        ("00-rdzen/edukacja-certyfikaty.md", [5, 9]),
        ("00-rdzen/jezyki.md", [5, 9]),
        ("00-rdzen/profil.md", [3, 4, 5, 6]),
        ("00-rdzen/publikacje-media.md", [5]),
        ("10-umiejetnosci/analityka-pomiar.md", [5, 6]),
        ("10-umiejetnosci/marketing-kampanie.md", [5, 9]),
    ]
    wynik = zdania(PRZYKLAD)
    assert len(wynik) == 22
    assert [z["id"] for z in wynik] == [
        f"{plik}:{linia}" for plik, linie in pliki_i_linie for linia in linie
    ]
    assert [z["nr"] for z in wynik] == list(range(1, 23))
    assert zdania(PRZYKLAD) == wynik
    assert len({z["klucz"] for z in wynik}) == 22
    wpisy = {(w["plik"], w["nr"]): w for w in baza_czytaj.wpisy(PRZYKLAD)}
    for z in wynik:
        plik, linia = z["id"].rsplit(":", 1)
        wpis = wpisy[plik, int(linia)]
        assert set(z) == {"nr", "id", "klucz", "plik", "sekcja", "tekst"}
        assert z["plik"] == plik
        assert z["sekcja"] == wpis["sekcja"]
        assert z["tekst"] == wpis["tresc"]
        assert not z["tekst"].startswith(("⛔", "⚠"))
        assert "_(potw." not in z["tekst"]
        assert z["klucz"] == hashlib.sha1(f"{plik}\n{z['tekst']}".encode()).hexdigest()[:12]


def test_swiadomy_brak_bez_znacznika_i_stalosc_klucza(tmp_path):
    plik = tmp_path / "baza-nowa/00-rdzen/swiadome-braki.md"
    plik.parent.mkdir(parents=True)
    linie = "## Przykład\n- Ćwiczę analizę danych. _(potw. 2026-01-01, przykład)_\n"
    plik.write_text(linie, encoding="utf-8")
    [wpis] = wybierz(baza_czytaj.wpisy(tmp_path))
    assert wpis["plik"] == "00-rdzen/swiadome-braki.md"
    [pierwsze] = zdania(tmp_path)

    linie = linie.replace("2026-01-01", "2026-01-02")
    plik.write_text(linie, encoding="utf-8")
    assert zdania(tmp_path) == [pierwsze]

    linie = linie.replace("## Przykład\n", "## Nowy nagłówek\n\n- Zbieram dane.\n")
    plik.write_text(linie, encoding="utf-8")
    _, przesuniete = zdania(tmp_path)
    assert przesuniete["nr"] == 2
    assert przesuniete["id"] == "00-rdzen/swiadome-braki.md:4"
    assert przesuniete["sekcja"] == "Nowy nagłówek"
    assert przesuniete["klucz"] == pierwsze["klucz"]

    linie = linie.replace("Ćwiczę analizę", "Prowadzę analizę")
    plik.write_text(linie, encoding="utf-8")
    _, zmienione = zdania(tmp_path)
    assert zmienione["klucz"] != przesuniete["klucz"]

    plik.rename(plik.with_name("profil.md"))
    _, przeniesione = zdania(tmp_path)
    assert przeniesione["tekst"] == zmienione["tekst"]
    assert przeniesione["klucz"] != zmienione["klucz"]


def test_eksport_i_podglad(tmp_path, capsys):
    shutil.copytree(PRZYKLAD / "baza-nowa", tmp_path / "baza-nowa")
    argumenty = [str(tmp_path)]
    oczekiwane = zdania(PRZYKLAD)
    assert main([*argumenty, "--pokaz"]) == 0
    assert json.loads(capsys.readouterr().out) == oczekiwane
    katalog = tmp_path / "koszyki"
    assert not katalog.exists()

    assert main(argumenty) == 0
    cel = katalog / "zdania.json"
    assert list(katalog.iterdir()) == [cel]
    assert json.loads(cel.read_text(encoding="utf-8")) == oczekiwane

    cel.write_text("[]\n", encoding="utf-8")
    assert main(argumenty) == 0
    assert list(katalog.iterdir()) == [cel]
    assert json.loads(cel.read_text(encoding="utf-8")) == oczekiwane
