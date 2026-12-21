"""Testy instalatora `automat.instaluj`: pliki z wzorów, tokeny, ścieżki w jednym katalogu, magazyn, ponowne uruchomienie.

Wszystko dzieje się w katalogu tymczasowym z podmienionym HOME; strony nie uruchamiamy (`--bez-serwera`), więc nic nie
zajmuje portów i nie dotyka prawdziwych plików ani kluczy.
"""

import contextlib
import io
import os
import socket
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc_ustawienia as pu
import tomllib
ZNACZNIKI = ("/Us" + "ers/", "/ro" + "ot", "~/.cl" + "aude")  # wersja publiczna: ogólne znaczniki ścieżek

from automat import instaluj, konfiguracja


class Podstawa(unittest.TestCase):
    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dom = Path(t.name).resolve()
        p = mock.patch.dict(os.environ, {"HOME": str(self.dom)})
        p.start()
        self.addCleanup(p.stop)
        self.config = self.dom / "config"

    def instaluj(self, *argumenty):
        wyjscie = io.StringIO()
        with contextlib.redirect_stdout(wyjscie):
            kod = instaluj.main(
                ["--katalog-config", str(self.config), "--bez-serwera", *argumenty]
            )
        return kod, wyjscie.getvalue()


class TestInstalacjaOdZera(Podstawa):
    def test_konczy_sie_kodem_0_i_wypisuje_adres_kreatora(self):
        kod, wyjscie = self.instaluj()
        self.assertEqual(kod, 0)
        kon = konfiguracja.wczytaj(str(self.config / "automat.toml"))
        self.assertIn(
            f"http://127.0.0.1:{kon['strona.port']}/{kon['strona.token']}/start",
            wyjscie,
        )

    def test_zaklada_piec_plikow_bez_kandydata(self):
        self.instaluj()
        self.assertEqual(
            sorted(p.name for p in self.config.glob("*.toml")),
            [
                "automat.toml",
                "czujka.toml",
                "modele.toml",
                "odsiew.toml",
                "systemy.toml",
            ],
        )

    def test_pliki_sa_tylko_dla_wlasciciela(self):
        self.instaluj()
        for p in self.config.glob("*.toml"):
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600, p.name)

    def test_tokeny_sa_losowe_i_poprawne(self):
        self.instaluj()
        kon = konfiguracja.wczytaj(str(self.config / "automat.toml"))
        self.assertGreaterEqual(len(kon["strona.token"]), 20)
        self.assertNotIn("ZMIEN", kon["strona.token"])
        self.assertGreaterEqual(len(kon["wysylka.api_token"]), 24)
        self.assertNotEqual(kon["strona.token"], kon["wysylka.api_token"])

    def test_dwie_instalacje_maja_rozne_tokeny(self):
        self.instaluj()
        pierwszy = konfiguracja.wczytaj(str(self.config / "automat.toml"))[
            "strona.token"
        ]
        inny = self.dom / "inna"
        with contextlib.redirect_stdout(io.StringIO()):
            instaluj.main(["--katalog-config", str(inny / "config"), "--bez-serwera"])
        self.assertNotEqual(
            pierwszy,
            konfiguracja.wczytaj(str(inny / "config" / "automat.toml"))["strona.token"],
        )

    def test_sciezki_leza_w_katalogu_instalacji(self):
        self.instaluj()
        kon = konfiguracja.wczytaj(str(self.config / "automat.toml"))
        for klucz in ("sciezki.wyniki", "sciezki.dane", "sciezki.kandydat"):
            self.assertTrue(
                Path(kon[klucz]).expanduser().is_relative_to(self.dom), klucz
            )
        self.assertTrue(
            Path(kon["sciezki.stan_db"]).expanduser().is_relative_to(self.dom)
        )
        odsiew = tomllib.loads(
            (self.config / "odsiew.toml").read_text(encoding="utf-8")
        )
        self.assertEqual(
            Path(odsiew["sciezki"]["dane"]), Path(kon["sciezki.dane"])
        )

    def test_zaklada_katalogi_i_pusty_magazyn(self):
        _, wyjscie = self.instaluj()
        kon = konfiguracja.wczytaj(str(self.config / "automat.toml"))
        self.assertTrue(Path(kon["sciezki.wyniki"]).is_dir())
        self.assertTrue(Path(kon["sciezki.dane"]).is_dir())
        self.assertTrue(Path(kon["sqlite.plik"]).expanduser().is_file())
        self.assertIn("magazyn ofert: założony", wyjscie)

    def test_lista_narzedzi_czeka_na_kandydata(self):
        self.instaluj()
        odsiew = tomllib.loads(
            (self.config / "odsiew.toml").read_text(encoding="utf-8")
        )
        self.assertEqual(odsiew["narzedzia_bez_odrzutu"], [])

    def test_komentarze_wzoru_zostaja(self):
        self.instaluj()
        tekst = (self.config / "automat.toml").read_text(encoding="utf-8")
        self.assertIn("# Wzór konfiguracji automatu cv-match", tekst)
        self.assertIn("poziom = 1", tekst)

    def test_nie_zostawia_cudzych_sekretow_ani_sciezek_autora(self):
        self.instaluj()
        for p in self.config.glob("*.toml"):
            tekst = p.read_text(encoding="utf-8").lower()
            for z in ZNACZNIKI:
                self.assertNotIn(z.lower(), tekst, f"{p.name}: {z}")


class TestPowtorneUruchomienie(Podstawa):
    def test_nie_nadpisuje_istniejacych_plikow(self):
        self.instaluj()
        a = self.config / "automat.toml"
        a.write_text(
            a.read_text(encoding="utf-8") + "\n# moja notatka\n", encoding="utf-8"
        )
        przed = a.read_text(encoding="utf-8")
        kod, wyjscie = self.instaluj()
        self.assertEqual(kod, 0)
        self.assertEqual(a.read_text(encoding="utf-8"), przed)
        self.assertIn("już były, nic nie zmieniam", wyjscie)
        self.assertIn("magazyn ofert: już istnieje", wyjscie)

    def test_brakujacy_plik_jest_dolozony_reszta_zostaje(self):
        self.instaluj()
        token = konfiguracja.wczytaj(str(self.config / "automat.toml"))["strona.token"]
        (self.config / "czujka.toml").unlink()
        _, wyjscie = self.instaluj()
        self.assertIn("założone czujka.toml", wyjscie)
        self.assertEqual(
            konfiguracja.wczytaj(str(self.config / "automat.toml"))["strona.token"],
            token,
        )


class TestBledy(Podstawa):
    def test_zepsuty_automat_toml_to_kod_2_z_komunikatem(self):
        self.config.mkdir()
        (self.config / "automat.toml").write_text(
            "to nie jest toml [", encoding="utf-8"
        )
        for nazwa in instaluj.PLIKI[1:]:
            (self.config / nazwa).write_text("", encoding="utf-8")
        bledy = io.StringIO()
        with (
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(bledy),
        ):
            kod = instaluj.main(["--katalog-config", str(self.config), "--bez-serwera"])
        self.assertEqual(kod, 2)
        self.assertIn("BŁĄD", bledy.getvalue())


class TestPort(unittest.TestCase):
    def test_zajety_port_jest_pomijany(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            s.listen()
            zajety = s.getsockname()[1]
            self.assertNotEqual(instaluj.wolny_port(zajety), zajety)


class TestUruchomienieStrony(Podstawa):
    def _kon(self):
        self.instaluj()
        return self.config / "automat.toml", konfiguracja.wczytaj(
            str(self.config / "automat.toml")
        )

    def test_czeka_dluzej_niz_podstawowy_limit_gdy_proces_zyje(self):
        plik, kon = self._kon()
        zegar = [0.0]

        def monotonic():
            return zegar[0]

        def sleep(dt):
            zegar[0] += 5.0

        odpowiedzi = iter([False, False, False, False, False, True])  # ok. 25 s > 20 s
        proc = mock.Mock()
        proc.poll.return_value = None

        with (
            mock.patch.object(instaluj.subprocess, "Popen", return_value=proc),
            mock.patch.object(instaluj, "_odpowiada", side_effect=lambda _: next(odpowiedzi)),
            mock.patch.object(instaluj.time, "monotonic", side_effect=monotonic),
            mock.patch.object(instaluj.time, "sleep", side_effect=sleep),
        ):
            self.assertTrue(instaluj.uruchom_strone(plik, kon))
        self.assertGreaterEqual(zegar[0], instaluj.LIMIT_STARTU_S)

    def test_konczy_szybko_gdy_proces_padnie(self):
        plik, kon = self._kon()
        proc = mock.Mock()
        proc.poll.return_value = 1

        with (
            mock.patch.object(instaluj.subprocess, "Popen", return_value=proc),
            mock.patch.object(instaluj, "_odpowiada", return_value=False),
            mock.patch.object(instaluj.time, "sleep") as uspij,
        ):
            self.assertFalse(instaluj.uruchom_strone(plik, kon))
        uspij.assert_not_called()

    def test_komunikat_timeoutu_mowi_ze_panel_moze_wciaz_startowac(self):
        self.instaluj()
        bledy = io.StringIO()
        with (
            mock.patch.object(instaluj, "uruchom_strone", return_value=False),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(bledy),
        ):
            kod = instaluj.main(["--katalog-config", str(self.config), "--bez-przegladarki"])
        self.assertEqual(kod, 1)
        tekst = bledy.getvalue()
        self.assertIn("może się jeszcze uruchamiać", tekst)
        self.assertIn("strona.log", tekst)
        self.assertIn("/start", tekst)


if __name__ == "__main__":
    unittest.main()
