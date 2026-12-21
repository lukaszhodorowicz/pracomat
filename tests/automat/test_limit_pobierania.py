"""Testy limitu czasu pobierania ofert wyliczanego z odstępu harmonogramu (cv-match-224)."""

from __future__ import annotations

import contextlib
import datetime
import io
import os
import plistlib
import shutil
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from pomoc import KORZEN
from test_cykl import TOML, Pracownik

from automat import blokada, cykl, harmonogram, limit_pobierania, start_cykl, start_harmonogram
from automat import ustawienia_klucze as uk
from automat import ustawienia_kontrolki as ctl

WAW = ZoneInfo("Europe/Warsaw")


def dt_waw(rok: int, miesiac: int, dzien: int, godz: int, minuta: int, *, fold: int = 0) -> datetime.datetime:
    return datetime.datetime(rok, miesiac, dzien, godz, minuta, tzinfo=WAW, fold=fold)


class TestLimityZOstepu(unittest.TestCase):
    def test_przyklady_z_decyzji_wlasciciela(self):
        przypadki = (
            (60 * 60, 50 * 60, 55 * 60),
            (3 * 3600, 150 * 60, 155 * 60),
            (12 * 3600, 690 * 60, 695 * 60),
            (24 * 3600, 1410 * 60, 1415 * 60),
            (15 * 60, 12.5 * 60, 13.75 * 60),
        )
        for odstep, ocz_li, ocz_cal in przypadki:
            with self.subTest(odstep=odstep):
                li, cal = limit_pobierania.limity_s(odstep)
                self.assertAlmostEqual(li, ocz_li, places=6)
                self.assertAlmostEqual(cal, ocz_cal, places=6)

    def test_tryb_co_zwraca_ustawiony_odstep_i_limity(self):
        przypadki = (
            ({"tryb": "co", "co": 60, "jednostka": "minut"}, 3600, 3000, 3300, "Pobieranie ofert potrwa najwyżej 50 min."),
            ({"tryb": "co", "co": 3, "jednostka": "godzin"}, 10800, 9000, 9300, "Pobieranie ofert potrwa najwyżej 2 godz. 30 min."),
            ({"tryb": "co", "co": 12, "jednostka": "godzin"}, 43200, 41400, 41700, "Pobieranie ofert potrwa najwyżej 11 godz. 30 min."),
            ({"tryb": "co", "co": 24, "jednostka": "godzin"}, 86400, 84600, 84900, "Pobieranie ofert potrwa najwyżej 23 godz. 30 min."),
            ({"tryb": "co", "co": 15, "jednostka": "minut"}, 900, 750, 825, "Pobieranie ofert potrwa najwyżej 12 min 30 s."),
            ({"co_minut": 60}, 3600, 3000, 3300, "Pobieranie ofert potrwa najwyżej 50 min."),
        )
        start = dt_waw(2026, 12, 16, 10, 0)
        for sekcja, ocz_odst, ocz_li, ocz_cal, ocz_zdanie in przypadki:
            with self.subTest(sekcja=sekcja):
                self.assertEqual(limit_pobierania.odstep_s(sekcja, start), ocz_odst)
                self.assertEqual(limit_pobierania.limity_harmonogramu(sekcja, start), (ocz_li, ocz_cal))
                self.assertEqual(limit_pobierania.zdanie_limitu(sekcja, start), ocz_zdanie)

    def test_tryb_godziny_jedna_dwie_i_trzy_nierowne_oraz_polnoc(self):
        # Jedna godzina dziennie -> 24 godziny, także przy ręcznym starcie o 9:50 przed 10:05
        jedna = {"tryb": "godziny", "godziny": ["10:05"]}
        for chwila in (dt_waw(2026, 12, 16, 10, 5), dt_waw(2026, 12, 16, 9, 50), dt_waw(2026, 12, 16, 23, 30)):
            with self.subTest(przypadek="jedna", chwila=chwila):
                self.assertEqual(limit_pobierania.odstep_s(jedna, chwila), 24 * 3600)
                self.assertEqual(limit_pobierania.limity_harmonogramu(jedna, chwila), (1410 * 60, 1415 * 60))
                self.assertEqual(limit_pobierania.zdanie_limitu(jedna, chwila), "Pobieranie ofert potrwa najwyżej 23 godz. 30 min.")

        # Dwie godziny: 8:00 i 20:00 -> zawsze 12 godzin, także przez północ
        dwie = {"tryb": "godziny", "godziny": ["08:00", "20:00"]}
        for chwila in (
            dt_waw(2026, 12, 16, 8, 0),
            dt_waw(2026, 12, 16, 14, 15),
            dt_waw(2026, 12, 16, 20, 0),
            dt_waw(2026, 12, 16, 23, 45),
            dt_waw(2026, 12, 17, 2, 10),
        ):
            with self.subTest(przypadek="dwie", chwila=chwila):
                self.assertEqual(limit_pobierania.odstep_s(dwie, chwila), 12 * 3600)
                self.assertEqual(limit_pobierania.limity_harmonogramu(dwie, chwila), (690 * 60, 695 * 60))

        # Trzy nierówne godziny: 6:00, 10:00, 22:00
        trzy = {"tryb": "godziny", "godziny": ["06:00", "10:00", "22:00"]}
        for chwila, ocz_h in (
            (dt_waw(2026, 12, 16, 6, 0), 4),
            (dt_waw(2026, 12, 16, 9, 50), 4),
            (dt_waw(2026, 12, 16, 10, 0), 12),
            (dt_waw(2026, 12, 16, 18, 0), 12),
            (dt_waw(2026, 12, 16, 22, 0), 8),
            (dt_waw(2026, 12, 17, 2, 0), 8),
        ):
            with self.subTest(przypadek="trzy", chwila=chwila):
                self.assertEqual(limit_pobierania.odstep_s(trzy, chwila), ocz_h * 3600)

    def test_dzien_zmiany_czasu_nie_daje_wartosci_ujemnej(self):
        # Wiosenna zmiana czasu w Polsce: 29.03.2026 02:00 -> 03:00
        # Jesienna zmiana czasu w Polsce: 25.10.2026 03:00 -> 02:00
        konfiguracje = (
            {"tryb": "godziny", "godziny": ["10:05"]},
            {"tryb": "godziny", "godziny": ["08:00", "20:00"]},
            {"tryb": "godziny", "godziny": ["01:00", "04:00"]},
            {"tryb": "godziny", "godziny": ["02:00", "03:00"]},
            {"tryb": "godziny", "godziny": ["02:30", "03:00"]},
            {"tryb": "godziny", "godziny": ["02:00", "02:30"]},
        )
        chwile = (
            dt_waw(2026, 3, 29, 0, 30),
            dt_waw(2026, 3, 29, 1, 30),
            dt_waw(2026, 3, 29, 3, 0),
            dt_waw(2026, 3, 29, 9, 50),
            dt_waw(2026, 10, 25, 1, 30),
            dt_waw(2026, 10, 25, 2, 15, fold=0),
            dt_waw(2026, 10, 25, 2, 15, fold=1),
            dt_waw(2026, 10, 25, 3, 30),
        )
        for sekcja in konfiguracje:
            for chwila in chwile:
                with self.subTest(godziny=sekcja["godziny"], chwila=chwila):
                    odst = limit_pobierania.odstep_s(sekcja, chwila)
                    li, cal = limit_pobierania.limity_s(odst)
                    self.assertGreater(odst, 0)
                    self.assertGreater(li, 0)
                    self.assertGreaterEqual(cal, li)

    def test_formatowanie_pelnej_godziny_bez_podwojnej_kropki(self):
        # 72 min -> zapas 12 min -> limit LinkedIna 60 min = 1 godz.
        self.assertEqual(
            limit_pobierania.zdanie_limitu({"tryb": "co", "co": 72, "jednostka": "minut"}),
            "Pobieranie ofert potrwa najwyżej 1 godz.",
        )

    def test_bezpieczniki_nie_maja_kluczy_budzet_s(self):
        klucze_poza = {(p, sc) for p, sc, _ in uk.POZA}
        self.assertNotIn(("C", ("czujka", "budzet_s")), klucze_poza)
        self.assertNotIn(("C", ("portale", "*", "budzet_s")), klucze_poza)


class TestCyklPrzekazujeLimityCzujce(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        shutil.copy(KORZEN / "config" / "przyklad" / "systemy.toml", self.kat / "systemy.toml")
        (self.kat / "czujka.toml").write_text("", encoding="utf-8")
        (self.kat / "odsiew.toml").write_text("", encoding="utf-8")

    def _uruchom(self, sekcja_harmonogram: str, chwila: datetime.datetime, *flagi: str) -> list[str]:
        plik = self.kat / "automat.toml"
        plik.write_text(TOML.format(kat=self.kat) + "\n" + sekcja_harmonogram + "\n", encoding="utf-8")
        praca = Pracownik()
        with (
            mock.patch.object(cykl, "podproces", praca),
            mock.patch.object(cykl, "pula_do_triazu", lambda kon, dni: {}),
            mock.patch.object(harmonogram, "teraz", return_value=chwila),
            mock.patch.object(cykl, "teraz", return_value=chwila.isoformat(timespec="seconds")),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            kod = cykl.main(["--config", str(plik), *flagi])
        self.assertEqual(kod, 0)
        return praca.wywolania[0]

    def test_cykl_przekazuje_oba_limity_dla_co_i_zmiana_dziala_od_nastepnego_biegu(self):
        arg1 = self._uruchom('[harmonogram]\ntryb = "co"\nco = 12\njednostka = "godzin"', dt_waw(2026, 12, 16, 12, 0), "--wymus")
        self.assertEqual(arg1[arg1.index("--limit-linkedin-s") + 1], "41400")
        self.assertEqual(arg1[arg1.index("--limit-calosci-s") + 1], "41700")

        arg2 = self._uruchom('[harmonogram]\ntryb = "co"\nco = 60\njednostka = "minut"', dt_waw(2026, 12, 16, 13, 0), "--wymus")
        self.assertEqual(arg2[arg2.index("--limit-linkedin-s") + 1], "3000")
        self.assertEqual(arg2[arg2.index("--limit-calosci-s") + 1], "3300")

    def test_start_reczny_w_trybie_godziny_liczy_odstep_miedzy_godzinami(self):
        arg = self._uruchom('[harmonogram]\ntryb = "godziny"\ngodziny = ["10:05"]', dt_waw(2026, 12, 16, 9, 50), "--wymus")
        self.assertEqual(arg[arg.index("--limit-linkedin-s") + 1], "84600")
        self.assertEqual(arg[arg.index("--limit-calosci-s") + 1], "84900")


class _AtrapaKon:
    """Minimalna konfiguracja do testów start_cykl i start_harmonogram w procesie."""

    def __init__(self, katalog: Path, sekcja_harm: dict):
        self.plik = katalog / "automat.toml"
        self.dane = {"harmonogram": sekcja_harm}
        self._stan_db = str(katalog / "stan.db")

    def __getitem__(self, klucz: str):
        return {"sciezki.stan_db": self._stan_db}[klucz]


@pytest.mark.parametrize(
    ("przypadek", "sekcja"),
    [
        ("start_cykl_jedna_godzina", {"tryb": "godziny", "godziny": ["10:05"]}),
        ("start_cykl_co_12h", {"tryb": "co", "co": 12, "jednostka": "godzin"}),
        ("start_cykl_co_24h", {"tryb": "co", "co": 24, "jednostka": "godzin"}),
        ("cykl_podproces", {"tryb": "godziny", "godziny": ["10:05"]}),
        ("harmonogram_windows_xml", {"tryb": "godziny", "godziny": ["10:05"]}),
        ("harmonogram_linux_service", {"tryb": "godziny", "godziny": ["10:05"]}),
        ("harmonogram_mac_plist", {"tryb": "godziny", "godziny": ["10:05"]}),
    ],
)
def test_limit_procesu_cyklu_nie_jest_krotszy_niz_limit_pobierania(tmp_path: Path, przypadek: str, sekcja: dict):
    """Reguła: żaden mechanizm uruchamiający cykl nie ucina go krócej niż limit pobierania z harmonogramu."""
    kon = _AtrapaKon(tmp_path, sekcja)
    _, limit_cal = limit_pobierania.limity_harmonogramu(sekcja, dt_waw(2026, 12, 16, 9, 50))

    if przypadek.startswith("start_cykl_"):
        uruchomiono = threading.Event()
        zwolnij = threading.Event()
        przekazany_timeout: list[object] = []

        def atrapa_run(*args, **kwargs):
            przekazany_timeout.append(kwargs.get("timeout"))
            uruchomiono.set()
            zwolnij.wait(timeout=5.0)
            return mock.Mock(returncode=0)

        start_7h_temu = (datetime.datetime.now().astimezone() - datetime.timedelta(hours=7)).isoformat(timespec="seconds")
        with (
            mock.patch.object(start_cykl.subprocess, "run", side_effect=atrapa_run),
            mock.patch.object(start_cykl, "_teraz", return_value=start_7h_temu),
            mock.patch.object(start_cykl.agent_zdarzenia, "emituj_cykl_koniec"),
        ):
            bieg = start_cykl.uruchom_bieg(kon, kto="panel")
            assert bieg is not None
            assert uruchomiono.wait(timeout=2.0)
            try:
                assert przekazany_timeout == [None] or przekazany_timeout[0] >= limit_cal
                assert start_cykl.trwa(kon) is True
            finally:
                zwolnij.set()
            watek = start_cykl._WATKI.get(start_cykl._katalog(kon))
            if watek is not None:
                watek.join(timeout=2.0)
        assert start_cykl.trwa(kon) is False
        assert start_cykl.stan(kon)["kod"] == 0
        return

    if przypadek == "cykl_podproces":
        przekazane: list[object] = []

        def atrapa_podproces(*args, **kwargs):
            przekazane.append(kwargs.get("timeout"))
            return mock.Mock(returncode=0)

        with mock.patch.object(cykl.subprocess, "run", side_effect=atrapa_podproces):
            assert cykl.podproces(["czujka.uruchom"]) == 0
        assert przekazane == [None]
        return

    if przypadek == "harmonogram_windows_xml":
        tresc = start_harmonogram.plik(kon, "cv-match-cykl.xml", claude="")
        korzen = ET.fromstring(tresc.encode("utf-8"))
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        el = korzen.find(".//t:ExecutionTimeLimit", ns)
        assert el is not None
        assert el.text == "PT0S"
        return

    if przypadek == "harmonogram_linux_service":
        tresc = start_harmonogram.plik(kon, "cv-match-cykl.service", claude="")
        assert "Type=oneshot" in tresc
        assert "TimeoutStartSec=" not in tresc
        assert "RuntimeMaxSec=" not in tresc
        return

    if przypadek == "harmonogram_mac_plist":
        tresc = start_harmonogram.plik(kon, "pl.cv-match.cykl.plist", claude="")
        dane_plist = plistlib.loads(tresc.encode("utf-8"))
        assert "TimeOut" not in dane_plist


def test_start_cykl_trwa_rozpoznaje_zywy_i_martwy_bieg_po_procesie(tmp_path: Path):
    """Bieg sprzed 7 godz. bez żywego procesu strony jest martwy, a blokada cykl.lock wykrywa aktywny cykl."""
    kon = _AtrapaKon(tmp_path, {"tryb": "godziny", "godziny": ["10:05"]})
    start_7h_temu = (datetime.datetime.now().astimezone() - datetime.timedelta(hours=7)).isoformat(timespec="seconds")
    start_cykl._zapisz(
        kon,
        {
            "bieg_id": "cykl-stary-test",
            "start": start_7h_temu,
            "koniec": "",
            "kod": None,
            "pid": os.getpid(),
            "kto": "panel",
            "uzasadnienie": "",
        },
    )
    assert start_cykl.trwa(kon) is False

    uchwyt = blokada.zajmij(tmp_path / "cykl.lock")
    assert uchwyt is not None
    try:
        blokada.opisz(uchwyt, start_7h_temu)
        assert start_cykl.blokada_cyklu_aktywna(kon)[0] is True
    finally:
        blokada.opisz(uchwyt, "")
        uchwyt.close()
    assert start_cykl.blokada_cyklu_aktywna(kon)[0] is False


def test_karta_harmonogramu_przy_nierownych_godzinach_pokazuje_limit_nastepnego_szukania():
    """O 8:00 przy godzinach 6:00, 10:00, 22:00 następne szukanie jest o 10:00 i dostanie 11 godz. 30 min."""
    klucze_mapa = {
        k.nazwa: k
        for k in uk.KLUCZE
        if k.nazwa in ("harmonogram.tryb", "harmonogram.co", "harmonogram.jednostka", "harmonogram.godziny")
    }
    dane_a = {"harmonogram": {"tryb": "godziny", "godziny": ["06:00", "10:00", "22:00"]}}
    cel_10 = dt_waw(2026, 12, 16, 10, 0)
    html = ctl.harmonogram_karta(
        klucze_mapa, dane_a, nastepne="16 grudnia 2026, 10:00", start_limitu=cel_10,
    )
    assert "Pobieranie ofert potrwa najwyżej 11 godz. 30 min." in html


if __name__ == "__main__":
    unittest.main()
