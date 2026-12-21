"""Data publikacji ogłoszenia (`posted`) w tabeli ofert i w nagłówku oferty (cv-match-249), na danych zmyślonych.

Funkcje wołane w procesie testu, bez serwera: opis daty, druga linia komórki „Znaleziona”,
pole „Opublikowana” w nagłówku, odczyt `posted` z magazynu i liczba kolumn wiersza tabeli.
"""

from __future__ import annotations

import re
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import pomoc  # noqa: F401 — ścieżka repozytorium
from automat import oferta_naglowek, oferta_publikacja as opub, oferty_magazyn as om, oferty_tabela
from automat import stan as st
from automat.magazyn_sqlite_schemat import SCHEMAT


@pytest.mark.parametrize(
    ("posted", "oczekiwany"),
    [
        ("2026-12-16", "16 gru"),
        ("2026-03-01", "1 mar"),
        ("2026-12-16T09:30:00+01:00", "16 gru, 09:30"),
        ("2026-12-16T08:30:00Z", "16 gru, 09:30"),
        ("2026-12-16 09:30", "16 gru, 09:30"),
        ("", "—"),
        (None, "—"),
        ("   ", "—"),
        ("wczoraj", "—"),
        ("2026-13-45", "—"),
        ("2 days ago", "—"),
        ("16.12.2026 zł", "—"),
    ],
)
def test_opis_daty_publikacji(posted, oczekiwany):
    assert opub.opis(posted) == oczekiwany


def test_druga_linia_komorki_znaleziona():
    assert opub.linia_tabeli({"posted": "2026-12-16"}) == '<span class="date-sub">opubl. 16 gru</span>'
    assert "opubl. 16 gru, 09:30" in opub.linia_tabeli({"posted": "2026-12-16T09:30:00+01:00"})
    assert "opubl. —" in opub.linia_tabeli({})
    assert "opubl. —" in opub.linia_tabeli({"posted": "<b>śmieć</b>"})


def _wiersz(o: dict) -> str:
    w = SimpleNamespace(s=None, teczki_ofert={}, zn="zn", aktywna=False, kon=None)
    with (
        patch.object(oferty_tabela.postep_pisania, "aktywny", return_value=None),
        patch.object(oferty_tabela, "dubel_blok", return_value=("", True)),
    ):
        return oferty_tabela.wiersz(w, o, {(o["tab"], o["id"]): st.NOWA})


def _oferta(**pola) -> dict:
    return {
        "tab": 625, "id": 7, "tytul": "Projektant usług", "firma": "Przykładowa Spółka",
        "pobrano": "2026-12-17T10:15:00+01:00", "portal": "pracuj", **pola,
    }


@pytest.mark.parametrize("posted", ["2026-12-16", "2026-12-16T09:30:00+01:00", "", "śmieć"])
def test_wiersz_tabeli_ma_tyle_samo_kolumn_i_linie_publikacji(posted):
    przed = _wiersz(_oferta())
    po = _wiersz(_oferta(posted=posted))
    assert po.count("<td") == przed.count("<td") == 7
    komorka = re.search(r'<td class="num cv-oferty-data">(.*?)</td>', po).group(1)
    assert '<span class="date-cell">17 gru, 10:15</span>' in komorka
    assert f"opubl. {opub.opis(posted)}" in komorka


@pytest.mark.parametrize(
    ("posted", "wartosc"),
    [("2026-12-16", "16 gru"), ("2026-12-16T09:30:00+01:00", "16 gru, 09:30"), ("", "—"), ("śmieć", "—")],
)
def test_naglowek_ma_pole_opublikowana_obok_znalezionej(posted, wartosc):
    html = oferta_naglowek._pasek_metadanych(_oferta(posted=posted), "Pracuj.pl", "#2563eb", "17 gru, 10:15")
    etykiety = re.findall(r'<span class="meta-label">([^<]+)</span>', html)
    assert etykiety[-2:] == ["Znaleziona", "Opublikowana"]
    assert html.count('class="meta-cell"') == 7
    assert f'<span class="meta-label">Opublikowana</span><span class="meta-val muted tabular">{wartosc}</span>' in html


def test_magazyn_czyta_posted_dla_tabeli_i_naglowka():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    for polecenie in SCHEMAT:
        db.execute(polecenie)
    db.execute("INSERT INTO oferty (tab, id, tytul, pobrano, posted) VALUES (625, 1, 'Analityk', '2026-12-17T10:00:00Z', '2026-12-15')")
    kol = om._kolumny_z_opcjonalnymi(db)
    o = om._oferta(db.execute(f"SELECT {kol} FROM oferty").fetchone())
    assert o["posted"] == "2026-12-15"
    assert o["pobrano"] == "2026-12-17T10:00:00Z"


def test_magazyn_bez_kolumny_posted_daje_kreske():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute(
        "CREATE TABLE oferty (tab INTEGER, id INTEGER, " + ", ".join(f"{k} TEXT" for k in om.KOLUMNY.split(", ")[2:]) + ")"
    )
    db.execute("INSERT INTO oferty (tab, id, tytul) VALUES (625, 2, 'Analityk')")
    o = om._oferta(db.execute(f"SELECT {om._kolumny_z_opcjonalnymi(db)} FROM oferty").fetchone())
    assert o["posted"] == ""
    assert opub.opis(o["posted"]) == "—"


# --- układ dat na każdej szerokości (reguła: „opubl.” pod datą, „Opublikowana” obok „Znaleziona”) ---

_CSS = pomoc.KORZEN / "automat"
_POSTED = ["2026-12-16", "2026-12-16T09:30:00+01:00", "", "śmieć"]


def _bloki_media(css: str, warunek: str) -> str:
    """Treść wszystkich bloków `@media (<warunek>)` z arkusza (nawiasy klamrowe liczone, bez wyrażeń regularnych)."""
    wynik, start = [], 0
    while (i := css.find(f"@media ({warunek})", start)) >= 0:
        j = css.index("{", i)
        glebia, k = 1, j + 1
        while glebia:
            glebia += {"{": 1, "}": -1}.get(css[k], 0)
            k += 1
        wynik.append(css[j + 1 : k - 1])
        start = k
    return "\n".join(wynik)


def _rzedy_siatki(css_bloku: str, ile_pol: int) -> list[int]:
    """Numer rzędu każdego pola `.meta-grid` według reguł bloku: liczba kolumn i pola rozciągnięte na cały rząd."""
    kolumny = int(re.search(r"\.meta-grid\s*\{[^}]*grid-template-columns:\s*repeat\((\d+),", css_bloku).group(1))
    cale = {
        int(n)
        for n in re.findall(r"\.meta-grid > \.meta-cell:nth-child\((\d+)\)\s*\{[^}]*grid-column:\s*1 / -1", css_bloku)
    }
    rzedy, rzad, wolne = [], 0, kolumny
    for nr in range(1, ile_pol + 1):
        potrzeba = kolumny if nr in cale else 1
        if potrzeba > wolne:
            rzad, wolne = rzad + 1, kolumny
        rzedy.append(rzad)
        wolne -= potrzeba
    return rzedy


@pytest.mark.parametrize("posted", _POSTED)
@pytest.mark.parametrize("warunek", ["", "max-width: 1140px", "max-width: 767px"], ids=["1440", "tablet", "telefon"])
def test_naglowek_znaleziona_i_opublikowana_w_jednym_rzedzie_na_kazdej_szerokosci(warunek, posted):
    css = (_CSS / "oferta.css").read_text(encoding="utf-8")
    blok = _bloki_media(css, warunek) if warunek else css[: css.index("@media")]
    html = oferta_naglowek._pasek_metadanych(_oferta(posted=posted), "Pracuj.pl", "#2563eb", "17 gru, 10:15")
    etykiety = re.findall(r'<span class="meta-label">([^<]+)</span>', html)
    rzedy = _rzedy_siatki(blok, len(etykiety))
    assert rzedy[etykiety.index("Znaleziona")] == rzedy[etykiety.index("Opublikowana")]
    assert etykiety.index("Opublikowana") == etykiety.index("Znaleziona") + 1


@pytest.mark.parametrize("posted", _POSTED)
@pytest.mark.parametrize("arkusz", sorted(p.name for p in _CSS.glob("*.css")))
def test_linia_opubl_stoi_pod_data_znalezienia_takze_na_telefonie(arkusz, posted):
    css = (_CSS / arkusz).read_text(encoding="utf-8")
    klasa = re.search(r'class="([^"]+)">opubl\.', opub.linia_tabeli({"posted": posted})).group(1)
    reguly = re.findall(rf"[^{{}}]*\.{klasa}\b[^{{}}]*\{{([^}}]*)\}}", css)
    if arkusz == "oferty.css":
        assert len(reguly) == 1 and re.search(r"display:\s*block", reguly[0])
    else:
        assert reguly == []
    # komórka daty zostaje zwykłą komórką siatki telefonu: żaden arkusz nie zmienia jej układu w wąskim oknie
    assert ".cv-oferty-data" not in _bloki_media(css, "max-width: 767px")
