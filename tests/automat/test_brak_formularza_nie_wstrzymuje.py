"""Testy cv-match-76: brak formularza nie wstrzymuje pisania CV, znak braku linku po CV, migracja i powtórki."""

from __future__ import annotations

import datetime
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

import atrapa_bramy as ab
import pomoc  # noqa: F401
from automat import (
    api_wysylki as aw,
    dzis_ekran,
    oferta_ekran,
    serwer_strony as sv,
    stan as st,
    stan_oferty_opis as opis,
    strona,
    strona_dziennik,
    teczka,
)
from automat.strona_widok import Widok
from pomoc_serwer import AtrapaMagazynu

PROD_STAN_DB = Path("/srv/cv-automat/stan.db")


def _uruchom(tmp_path, **kw):
    Path(tmp_path).mkdir(parents=True, exist_ok=True)
    p, stan, wyniki = ab.zbuduj(katalog=tmp_path, **kw)
    with (
        mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
        mock.patch("automat.teczka.strony_pdf", return_value=2),
    ):
        wynik = p.przetworz(625, 7)
    kat = teczka.znajdz(wyniki, 625, 7)
    return wynik, stan, kat, p


@pytest.mark.parametrize(
    ("przypadek", "mag_dane", "zwiad_nadpis", "brama_odp", "fragment_powodu"),
    [
        (
            "brak_formularza",
            {"kanal_url": "", "kanal": "zwiad padł — sprawdź w sesji"},
            None,
            None,
            "brak darmowej ścieżki",
        ),
        (
            "inna_oferta",
            {},
            {"tytul": "Growth Manager (Web)", "firma": "Alfa Studio"},
            None,
            "prowadzi do innej oferty",
        ),
        (
            "niepotwierdzony_tytul",
            {},
            "BRAK_API",
            {},
            "niepotwierdzone",
        ),
    ],
)
def test_brak_formularza_przechodzi_do_cv_i_pokazuje_brak_linku_do_wysylki(
    tmp_path, przypadek, mag_dane, zwiad_nadpis, brama_odp, fragment_powodu
):
    narz = ab.AtrapaNarzedzi()
    if zwiad_nadpis == "BRAK_API":
        narz.ustaw.update(zwiad_api=None, ogloszenie_html={})
    elif zwiad_nadpis:
        narz.ustaw["zwiad_api"].update(zwiad_nadpis)

    wynik, stan, kat, p = _uruchom(
        tmp_path,
        magazyn=ab.AtrapaMagazynu(mag_dane),
        narzedzia=narz,
        brama=ab.AtrapaBramy(brama_odp) if brama_odp else None,
    )

    assert wynik == st.CV_GOTOWE, f"{przypadek}: {stan.aplikacja(625, 7)}"
    kroki = [k["krok"] for k in stan.kroki_oferty(625, 7)]
    assert "kanal" in kroki
    assert "ocena" in kroki
    assert "cv" in kroki
    assert kat is not None

    dw = json.loads((kat / "do-wysylki.json").read_text(encoding="utf-8"))
    assert dw["kanal_url"] == ""
    assert fragment_powodu in dw["brak_linku_wysylki"]["powod"].lower()

    app = stan.aplikacja(625, 7)
    d = opis.opisz(app["stan"], app["powod"], stan.kroki_oferty(625, 7), kat, o=ab.WIERSZ)
    assert "Brak linku do wysyłki: podaj link do formularza" in d.znaczek
    assert fragment_powodu in d.co_sie_stalo.lower()
    assert "wyslij" not in d.akcje

    # Wysyłka czeka na link — próba zlecenia bez linku kończy się 409
    p.kon.dane["poziom"] = 2
    for akcja in ("wyslij", "proba", "reczna"):
        kod, kom = aw.obsluz_klik(p.kon, AtrapaMagazynu(), stan, akcja, 625, 7, ab.WIERSZ)
        assert kod == 409, f"{akcja}: {kom}"
        assert "brak linku" in kom.lower()

    # Ekran oferty i ekran Dziś pokazują znak braku linku i powód z kroku kanału
    w = Widok(p.kon, stan, strona.znacznik(p.kon["strona.token"]))
    html_oferty = oferta_ekran.strona_oferta(w, 625, 7)
    assert "Brak linku do wysyłki: podaj link do formularza" in html_oferty
    assert fragment_powodu in html_oferty.lower()
    assert 'name="akcja" value="zapisz_link_wysylki"' in html_oferty
    assert 'name="akcja" value="wyslij"' not in html_oferty

    html_dzis = dzis_ekran.strona(w)
    assert "Brak linku do wysyłki: podaj link do formularza" in html_dzis
    assert "Podaj link do formularza" in html_dzis
    assert "data-pozycja" in html_dzis
    assert "Otwórz sprawę" not in html_dzis

    # Podanie linku przy gotowym CV odblokowuje wysyłkę bez ponownego pisania CV
    nowy_url = "https://jobs.lever.co/alfa-studio/wlasciwy-123"
    kod, kom = sv.obsluz_klik(
        p.kon,
        AtrapaMagazynu(),
        stan,
        {
            "znacznik": strona.znacznik(p.kon["strona.token"]),
            "akcja": "zapisz_link_wysylki",
            "tab": "625",
            "wiersz": "7",
            "kanal_url": nowy_url,
        },
    )
    assert kod == 303, kom
    assert stan.stan_wiersza(625, 7) == st.CV_GOTOWE
    dw_po = json.loads((kat / "do-wysylki.json").read_text(encoding="utf-8"))
    assert dw_po["kanal_url"] == nowy_url
    assert "brak_linku_wysylki" not in dw_po
    d_po = opis.opisz(st.CV_GOTOWE, stan.aplikacja(625, 7)["powod"], stan.kroki_oferty(625, 7), kat, o=ab.WIERSZ)
    assert d_po.znaczek == "CV gotowe"
    assert "wyslij" in d_po.akcje
    assert aw.obsluz_klik(p.kon, AtrapaMagazynu(), stan, "wyslij", 625, 7, ab.WIERSZ)[0] == 303


def test_brak_formularza_z_niska_ocena_zatrzymuje_przed_cv(tmp_path):
    """Jak 625/11739: brak formularza nie wstrzymuje, ale ocena poniżej progu nadal zatrzymuje przed CV."""
    wynik, stan, _, _ = _uruchom(
        tmp_path,
        magazyn=ab.AtrapaMagazynu({"kanal_url": "", "kanal": "zwiad padł", "dopasowanie": ab.dopasowanie(38)}),
    )
    assert wynik == st.ZATRZYMANA
    kroki = stan.kroki_oferty(625, 7)
    assert [k["krok"] for k in kroki][-1] == "ocena"
    assert "cv" not in [k["krok"] for k in kroki]
    assert "ocena 38%" in stan.aplikacja(625, 7)["powod"]


def test_brak_formularza_nie_blokuje_na_niepewnej_zywotnosci_ale_martwa_zatrzymuje(tmp_path):
    narz_niepewna = ab.AtrapaNarzedzi(zywotnosc={"werdykt": "NIEPEWNA", "szczegol": "HTTP 403"})
    wynik, stan, _, _ = _uruchom(
        tmp_path / "niepewna",
        magazyn=ab.AtrapaMagazynu({"kanal_url": "", "kanal": "zwiad padł"}),
        narzedzia=narz_niepewna,
    )
    assert wynik == st.CV_GOTOWE, stan.aplikacja(625, 7)

    narz_martwa = ab.AtrapaNarzedzi(zywotnosc={"werdykt": "MARTWA", "cytat": "This job has expired"})
    wynik_m, stan_m, _, _ = _uruchom(
        tmp_path / "martwa",
        magazyn=ab.AtrapaMagazynu({"kanal_url": "", "kanal": "zwiad padł"}),
        narzedzia=narz_martwa,
        potok={"auto_odrzut_zapis": False},
    )
    assert wynik_m == st.ZATRZYMANA
    assert "rola wygasła" in stan_m.aplikacja(625, 7)["powod"]


def test_migracja_na_bazie_syntetycznej_idempotentna_i_rozroznia_powtorki(tmp_path):
    plik = tmp_path / "stan.db"
    with closing(sqlite3.connect(plik)) as db, db:
        db.executescript(st.SCHEMAT)
        db.executemany(
            "INSERT INTO aplikacje (tab, wiersz, stan, zrodlo, powod, firma, tytul, url, utworzono, zmieniono) "
            "VALUES (625, ?, ?, 'automat', ?, 'Firma', 'Rola', 'https://x.test/1', '2026-12-03', '2026-12-03')",
            [
                (52301, st.ZATRZYMANA, "kanał: brak darmowej ścieżki aplikowania: zwiad padł — sprawdź w sesji"),
                (11501, st.ZATRZYMANA, "kanał prowadzi do innej oferty: na stronie: „Inna” (ashby)"),
                (11661, st.ZATRZYMANA, "kanał: brak darmowej ścieżki aplikowania: dubel wiersza 625/7809"),
                (11662, st.ZATRZYMANA, "kanał: brak darmowej ścieżki aplikowania: dubel wiersza 625/7810"),
                (11739, st.ZATRZYMANA, "ocena 38%: za niskie dopasowanie"),
                (11800, st.ZATRZYMANA, "kanał płatny: himalayas.app"),
                (11801, st.ZATRZYMANA, "kanał: ogłoszenia nie ma w publicznym API systemu (możliwe, że wygasło)"),
            ],
        )

    stan = st.Stan(plik)
    assert stan.stan_wiersza(625, 52301) == st.CV_W_TOKU
    assert stan.stan_wiersza(625, 11501) == st.CV_W_TOKU
    assert stan.stan_wiersza(625, 11661) == st.ZATRZYMANA
    assert stan.stan_wiersza(625, 11662) == st.ZATRZYMANA
    assert "625/7809" in stan.aplikacja(625, 11661)["powod"]
    assert "625/7810" in stan.aplikacja(625, 11662)["powod"]
    assert stan.stan_wiersza(625, 11739) == st.ZATRZYMANA
    assert stan.stan_wiersza(625, 11800) == st.ZATRZYMANA
    assert stan.stan_wiersza(625, 11801) == st.ZATRZYMANA

    # Wpis w Dzienniku dla wznowionych ofert i powtórek
    wpis_52301 = stan.ostatnie_przejscie(625, 52301, st.CV_W_TOKU)
    assert wpis_52301 is not None and wpis_52301["z_stanu"] == st.ZATRZYMANA
    widok = SimpleNamespace(s=stan, okno="dzis", dzis=datetime.date.fromisoformat(wpis_52301["czas"][:10]))
    html_dz = strona_dziennik.zmiany_kanalu(widok, strona_dziennik._czas_wysylki)
    assert 'href="oferta/625/52301"' in html_dz
    assert 'href="oferta/625/11501"' in html_dz
    assert 'href="oferta/625/11661"' in html_dz

    # Opis powtórki pokazuje, której oferty jest powtórką, i nie włącza karty kanału
    d_dup = opis.opisz(st.ZATRZYMANA, stan.aplikacja(625, 11661)["powod"])
    assert not d_dup.krok_kanal
    assert "625/7809" in d_dup.znaczek
    assert "625/7809" in d_dup.co_sie_stalo

    ile_decyzji = len(stan.db.execute("SELECT * FROM decyzje").fetchall())
    stan.zamknij()

    # Idempotentność: ponowne otwarcie nie zmienia stanów ani nie dopisuje decyzji
    stan2 = st.Stan(plik)
    assert stan2.stan_wiersza(625, 52301) == st.CV_W_TOKU
    assert stan2.stan_wiersza(625, 11661) == st.ZATRZYMANA
    assert len(stan2.db.execute("SELECT * FROM decyzje").fetchall()) == ile_decyzji
    stan2.zamknij()


def _skopiuj_niezmigrowana_prod_stan_db(cel: Path) -> str | None:
    """Kopiuje lokalną bazę prod w trybie tylko do odczytu; zwraca powód pominięcia albo None, gdy kopia gotowa."""
    from automat import migracja_kanalu

    try:
        if not PROD_STAN_DB.is_file():
            return "brak lokalnej kopii produkcyjnej stan.db"
        with closing(sqlite3.connect(f"file:{PROD_STAN_DB}?mode=ro", uri=True)) as src:
            if src.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='migracje'"
            ).fetchone() and src.execute(
                "SELECT 1 FROM migracje WHERE nazwa=?", (migracja_kanalu.MIGRACJA,)
            ).fetchone():
                return "lokalna kopia produkcyjna stan.db jest już po migracji cv-match-76"
            with closing(sqlite3.connect(cel)) as dst:
                src.backup(dst)
    except (OSError, sqlite3.Error) as e:
        return f"brak dostępu do lokalnej kopii produkcyjnej stan.db: {e}"
    return None


def test_kopia_produkcyjnej_stan_db_nie_wywala_przy_braku_uprawnien(tmp_path, monkeypatch):
    def _odmowa(_self):
        raise PermissionError(13, "Permission denied", str(PROD_STAN_DB))

    monkeypatch.setattr(Path, "is_file", _odmowa)
    powod = _skopiuj_niezmigrowana_prod_stan_db(tmp_path / "stan.db")
    assert powod is not None and "brak dostępu" in powod


def test_migracja_na_kopii_produkcyjnej_stan_db(tmp_path):
    kopia = tmp_path / "stan.db"
    if powod := _skopiuj_niezmigrowana_prod_stan_db(kopia):
        pytest.skip(powod)

    stan = st.Stan(kopia)
    try:
        assert stan.stan_wiersza(625, 52301) == st.CV_W_TOKU
        assert stan.stan_wiersza(625, 11501) == st.CV_W_TOKU
        assert stan.stan_wiersza(625, 11661) == st.ZATRZYMANA
        assert stan.stan_wiersza(625, 11662) == st.ZATRZYMANA
        assert "625/7809" in stan.aplikacja(625, 11661)["powod"]
        assert "625/7810" in stan.aplikacja(625, 11662)["powod"]
        assert stan.stan_wiersza(625, 11739) == st.ZATRZYMANA
        ile_decyzji = len(stan.db.execute("SELECT * FROM decyzje").fetchall())
    finally:
        stan.zamknij()

    # Ponowne otwarcie kopii jest idempotentne
    stan2 = st.Stan(kopia)
    try:
        assert stan2.stan_wiersza(625, 52301) == st.CV_W_TOKU
        assert stan2.stan_wiersza(625, 11501) == st.CV_W_TOKU
        assert stan2.stan_wiersza(625, 11661) == st.ZATRZYMANA
        assert stan2.stan_wiersza(625, 11662) == st.ZATRZYMANA
        assert len(stan2.db.execute("SELECT * FROM decyzje").fetchall()) == ile_decyzji
    finally:
        stan2.zamknij()


def test_potok_podejmuje_oferte_po_migracji_kanalu_i_konczy_z_brakiem_linku(tmp_path):
    from automat import migracja_kanalu

    p, stan, wyniki = ab.zbuduj(
        katalog=tmp_path,
        magazyn=ab.AtrapaMagazynu({"kanal_url": "", "kanal": "zwiad padł"}),
    )
    stan.przejdz(625, 7, st.ZWIAD, "automat")
    stan.przejdz(625, 7, st.CV_W_TOKU, "automat", migracja_kanalu.POWOD)

    assert p.sprzatnij() == []
    with (
        mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
        mock.patch("automat.teczka.strony_pdf", return_value=2),
    ):
        assert p.uruchom() == [(625, 7, st.CV_GOTOWE)]
    kat = teczka.znajdz(wyniki, 625, 7)
    dw = json.loads((kat / "do-wysylki.json").read_text(encoding="utf-8"))
    assert dw["kanal_url"] == ""
    assert "brak darmowej ścieżki" in dw["brak_linku_wysylki"]["powod"]


def test_powtorka_z_oceny_wstepnej_nie_pisze_cv_i_pokazuje_pierwowzor(tmp_path):
    wynik, stan, _, p = _uruchom(
        tmp_path,
        magazyn=ab.AtrapaMagazynu({"ocena": "88% (dubel wiersza 625/7809)", "kanal": "dubel wiersza 625/7809", "kanal_url": ""}),
    )
    assert wynik == st.ZATRZYMANA
    assert "powtórka oferty 625/7809" in stan.aplikacja(625, 7)["powod"]
    assert p.brama.wywolania == []

    w = Widok(p.kon, stan, strona.znacznik(p.kon["strona.token"]))
    html_o = oferta_ekran.strona_oferta(w, 625, 7)
    assert "Powtórka oferty 625/7809" in html_o
    assert "oferta/625/7809" in html_o

    html_dzis = dzis_ekran.strona(w)
    assert "Powtórka ogłoszenia" in html_dzis
    assert "Otwórz pierwotną ofertę" in html_dzis
    assert "Powtórka oferty 625/7809" not in html_dzis
    assert "oferta/625/7809" in html_dzis
    assert "Otwórz sprawę" not in html_dzis


def test_migracja_wykrywa_powtorke_rowniez_z_oferty_db(tmp_path):
    stan_plik = tmp_path / "stan.db"
    oferty_plik = tmp_path / "oferty.db"
    with closing(sqlite3.connect(oferty_plik)) as odb, odb:
        odb.execute(
            "CREATE TABLE oferty (tab INTEGER NOT NULL, id INTEGER NOT NULL, "
            "ocena_wstepna TEXT NOT NULL DEFAULT '', kanal TEXT NOT NULL DEFAULT '', PRIMARY KEY (tab, id))"
        )
        odb.execute(
            "INSERT INTO oferty (tab, id, ocena_wstepna, kanal) VALUES (625, 9001, '85% (dubel wiersza 625/7000)', 'zwiad padł')"
        )
    with closing(sqlite3.connect(stan_plik)) as db, db:
        db.executescript(st.SCHEMAT)
        db.execute(
            "INSERT INTO aplikacje (tab, wiersz, stan, zrodlo, powod, utworzono, zmieniono) "
            "VALUES (625, 9001, ?, 'automat', 'kanał: brak darmowej ścieżki aplikowania: zwiad bez wyniku', '2026-12-03', '2026-12-03')",
            (st.ZATRZYMANA,),
        )
    stan = st.Stan(stan_plik)
    try:
        assert stan.stan_wiersza(625, 9001) == st.ZATRZYMANA
        assert "625/7000" in stan.aplikacja(625, 9001)["powod"]
    finally:
        stan.zamknij()
