"""Potok po kliknięciu „Napisz CV”: panel startuje pisanie w tle od razu, `potok --czekaj` czeka na zajętą blokadę.

KONTRAKT DLA KODERA (to, czego lista skutków nie przesądza; testy sprawdzają dokładnie to):

1. `automat/potok_w_tle.py`, `uruchom(kon, tab, wiersz, popen=subprocess.Popen) -> bool`.
   - Jedno wywołanie `popen(argumenty, **opcje)`, argumenty dokładnie w tej kolejności (10 pozycji):
     [sys.executable, "-m", "automat.uruchom", "potok", "--config", str(kon.plik),
      "--oferta", f"{tab}/{wiersz}", "--czekaj", "<liczba całkowita sekund > 0, jako tekst>"]
     `kon.plik` to `Konfiguracja.plik` ustawiane przez `konfiguracja.wczytaj` (ścieżka automat.toml).
   - opcje: `cwd` = katalog `kon["sciezki.repo"]` (str albo Path); na POSIX `start_new_session=True`;
     `stdout` = plik `potok-klik.log` w katalogu `Path(kon["sciezki.stan_db"]).expanduser().parent`, otwarty
     do dopisywania ("a" albo "ab"; obiekt pliku albo numer deskryptora; dotychczasowa treść zostaje);
     `stderr` = `subprocess.STDOUT` albo ten sam obiekt co `stdout`.
   - Wynik True, gdy `popen` wrócił; `OSError` (także FileNotFoundError, PermissionError, BlockingIOError)
     z `popen` daje False, bez wyjątku.
2. `automat/serwer_strony.py`, `obsluz_klik`: moduł importowany jako `from automat import potok_w_tle`
   i wołany przez atrybut modułu, `potok_w_tle.uruchom(kon, tab, wiersz)` (tab i wiersz jako int), dopiero
   po zapisie przejścia do WYBRANA; jedno wywołanie na klik `napisz`, `mimo`, `aktualizuj`. Bez wywołania
   przy `odrzuc`, akcjach wysyłki (`api_wysylki.AKCJE`) i każdej odmowie (403, 400, 404, 409). Wynik False
   nie zmienia odpowiedzi: (303, "ok"), stan WYBRANA. Testy podmieniają `automat.potok_w_tle.uruchom`;
   `pomoc.py` robi to domyślnie dla wszystkich testów, prawdziwa funkcja jest w `pomoc.PRAWDZIWY_START_POTOKU`.
3. `python -m automat.uruchom potok [--oferta TAB/WIERSZ] [--czekaj SEKUNDY]` (testy wołają `uruchom.main`
   w tym samym procesie; żaden test nie startuje prawdziwego procesu potoku):
   - `--czekaj` to liczba całkowita ≥ 0, domyślnie 0. Blokadę bierze `automat.potok.blokada` (czyli
     `automat.blokada.zajmij` na `potok.lock` obok stan.db); `uruchom_potok.potok` dalej importuje w funkcji
     `Potok` i `blokada` z `automat.potok`, `Brama` z `automat.brama`, `Narzedzia` z `automat.kroki_bramki`.
   - 0: jak dziś, jedna próba bez czekania, przy zajętej blokadzie na stdout linia
     „potok: inny bieg trwa (potok.lock), kończę”, kod 0.
   - > 0: kolejne próby co najwyżej kilka sekund po sobie; ostatnia próba nie później niż SEKUNDY po pierwszej.
     Zajęta w trakcie: bieg jak dziś (Potok,
     sprzątanie, oferty), kod 0. Nie zajęta do końca: na stdout linia z „inny bieg trwa”
     (reszta treści dowolna, np. czas czekania), kod 0, Potok nie powstaje.
"""

import contextlib
import errno
import importlib
import inspect
import io
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import pomoc
from pomoc_serwer import AtrapaMagazynu
from test_dubel_klik import DZIS, Baza

from automat import blokada as zamek
from automat import konfiguracja
from automat import potok
from automat import serwer_strony as sv
from automat import stan as st
from automat import uruchom
from automat import uruchom_potok

SYGNATURA_STARTU = inspect.signature(lambda kon, tab, wiersz, popen=None: None)
ODMOWY_POPEN = (  # tak odmawia prawdziwy Popen: brak programu, brak praw, brak zasobów na nowy proces
    FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), sys.executable),
    PermissionError(errno.EACCES, os.strerror(errno.EACCES), sys.executable),
    BlockingIOError(errno.EAGAIN, os.strerror(errno.EAGAIN)),
)


def zapisz_config(katalog: Path) -> Path:
    """Prawdziwy automat.toml (i systemy.toml) w katalogu testu: magazyn SQLite, stan.db i dane przykładowe."""
    (katalog / "systemy.toml").write_text(
        '[lever]\ndomeny = ["jobs.lever.co"]\n', encoding="utf-8"
    )
    plik = katalog / "automat.toml"
    plik.write_text(
        'poziom = 1\nmagazyn = "sqlite"\n'
        f'[sqlite]\nplik = "{(katalog / "oferty.db").as_posix()}"\ntabele = [625, 624]\n'
        f'[sciezki]\nwyniki = "{(katalog / "wyniki").as_posix()}"\nstan_db = "{(katalog / "stan.db").as_posix()}"\n'
        f'dane = "{(pomoc.KORZEN / "dane" / "przyklad").as_posix()}"\n'
        '[strona]\nbind = "127.0.0.1"\nport = 0\ntoken = "token-testowy-potok-po-kliku-01"\n',
        encoding="utf-8",
    )
    return plik


def izoluj_srodowisko(test) -> None:
    """Bez zmiennych CV_MATCH_* z prawdziwego środowiska (np. modele.toml właściciela) na czas testu."""
    p = mock.patch.dict(os.environ)
    p.start()
    test.addCleanup(p.stop)
    for nazwa in [n for n in os.environ if n.startswith("CV_MATCH_")]:
        os.environ.pop(nazwa)


def katalog_testu(test) -> Path:
    k = Path(tempfile.mkdtemp())
    test.addCleanup(shutil.rmtree, k, True)
    return k


def prawdziwy_start(test):
    """Prawdziwe `potok_w_tle.uruchom` (pomoc.py podmienia je atrapą dla reszty testów)."""
    try:
        importlib.import_module("automat.potok_w_tle")
    except ModuleNotFoundError as e:
        test.fail(f"brak modułu automat/potok_w_tle.py: {e}")
    return pomoc.PRAWDZIWY_START_POTOKU


def _dopisz(cel, tekst: str) -> None:
    """Pisze do tego, co dostał proces jako stdout (obiekt pliku tekstowego, binarnego albo numer deskryptora)."""
    if isinstance(cel, int):
        os.write(cel, tekst.encode())
        return
    try:
        cel.write(tekst)
    except TypeError:
        cel.write(tekst.encode())
    cel.flush()


class AtrapaPopen:
    """Zamiast subprocess.Popen: zapisuje argumenty i opcje, dopisuje linię do stdout; `blad` = odmowa jak prawdziwa."""

    def __init__(self, blad=None):
        self.wywolania, self.blad = [], blad

    def __call__(self, argumenty, **opcje):
        self.wywolania.append((list(argumenty), dict(opcje)))
        if self.blad is not None:
            raise self.blad
        _dopisz(opcje.get("stdout"), "linia z procesu potoku\n")
        return types.SimpleNamespace(pid=4242, args=argumenty)


class Klik(Baza):
    """Kliknięcia w panelu (oferty 625/1 i 625/2 z biegu, bliźniak w 624) z atrapą startu, która zapisuje stan oferty."""

    def setUp(self):
        super().setUp()
        try:
            importlib.import_module("automat.potok_w_tle")
        except ModuleNotFoundError as e:
            self.fail(f"brak modułu automat/potok_w_tle.py: {e}")
        self.kat = katalog_testu(self)
        self.kon.dane["sciezki"]["stan_db"] = str(
            self.kat / "stan.db"
        )  # dziennik startu w katalogu testu
        self.kon.plik = zapisz_config(self.kat)
        self.starty, self.wynik_startu = [], True

        def start(*a, **k):
            b = SYGNATURA_STARTU.bind(*a, **k)
            tab, wiersz = int(b.arguments["tab"]), int(b.arguments["wiersz"])
            self.starty.append(
                (b.arguments["kon"], tab, wiersz, self.stan.stan_wiersza(tab, wiersz))
            )
            return (
                self.wynik_startu(*a, **k)
                if callable(self.wynik_startu)
                else self.wynik_startu
            )

        p = mock.patch("automat.potok_w_tle.uruchom", side_effect=start)
        p.start()
        self.addCleanup(p.stop)

    def oferty_startu(self):
        return [(t, w) for _, t, w, _ in self.starty]


class TestS1KlikStartujePotok(Klik):
    def test_s1_napisz_na_nowej_wybrana_303_i_jeden_start_tej_oferty(self):
        kod, _ = self.klik_oferty(AtrapaMagazynu(), "napisz")
        self.assertEqual(kod, 303)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.WYBRANA)
        self.assertEqual(
            len(self.starty), 1, "klik „Napisz CV” ma wystartować potok dokładnie raz"
        )
        kon, tab, wiersz, stan_przy_starcie = self.starty[0]
        self.assertIs(kon, self.kon)
        self.assertEqual((tab, wiersz), (625, 1))
        self.assertEqual(
            stan_przy_starcie,
            st.WYBRANA,
            "start dopiero po zapisie przejścia do WYBRANA",
        )

    def test_s1_mimo_na_pominietej_tez_startuje(
        self,
    ):  # z interfejsu zlecenia: te same trzy akcje
        self.stan.przejdz(
            625,
            2,
            st.NOWA,
            "automat",
            "",
            {"firma": "Alfa Studio", "tytul": "Marketing Lead"},
        )
        self.stan.przejdz(625, 2, st.POMINIETA, "automat", "ocena poniżej progu")
        self.assertEqual(self.klik(AtrapaMagazynu(), akcja="mimo", wiersz="2")[0], 303)
        self.assertEqual(self.stan.stan_wiersza(625, 2), st.WYBRANA)
        self.assertEqual(
            [(t, w, s) for _, t, w, s in self.starty], [(625, 2, st.WYBRANA)]
        )

    def test_s1_aktualizuj_przy_starym_cv_tez_startuje(
        self,
    ):  # z interfejsu zlecenia: te same trzy akcje
        self.bliznik(st.CV_GOTOWE, data="2026-10-01")
        self.assertEqual(self.klik_oferty(AtrapaMagazynu(), "aktualizuj")[0], 303)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.WYBRANA)
        self.assertEqual(
            [(t, w, s) for _, t, w, s in self.starty], [(625, 1, st.WYBRANA)]
        )


class TestS3StartNieudany(Klik):
    def test_s3_start_zwraca_false_klik_dalej_303_i_wybrana(self):
        self.wynik_startu = False
        kod, komunikat = self.klik_oferty(AtrapaMagazynu(), "napisz")
        self.assertEqual((kod, komunikat), (303, "ok"))
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.WYBRANA)
        self.assertEqual(self.oferty_startu(), [(625, 1)])

    def test_s3_prawdziwy_start_z_odmowa_popen_klik_dalej_303_i_wybrana(self):
        prawdziwy, odmowa = prawdziwy_start(self), AtrapaPopen(blad=ODMOWY_POPEN[0])
        self.wynik_startu = lambda kon, tab, wiersz, **_: prawdziwy(
            kon, tab, wiersz, popen=odmowa
        )
        kod, komunikat = self.klik_oferty(AtrapaMagazynu(), "napisz")
        self.assertEqual((kod, komunikat), (303, "ok"))
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.WYBRANA)
        self.assertEqual(
            len(odmowa.wywolania),
            1,
            "prawdziwa funkcja miała spróbować uruchomić proces",
        )


class TestS4BezStartu(Klik):
    def test_s4_odrzuc_nie_startuje(self):
        kod, _ = self.klik_oferty(AtrapaMagazynu(), "odrzuc", powod="rola wygasła")
        self.assertEqual(kod, 303)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.ODRZUCONA)
        self.assertEqual(self.starty, [])

    def test_s4_odmowa_reguly_dubli_409_nie_startuje(self):
        self.bliznik(st.CV_GOTOWE)
        kod, _ = self.klik_oferty(AtrapaMagazynu(), "napisz")
        self.assertEqual(kod, 409)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.NOWA)
        self.assertEqual(self.starty, [])

    def test_s4_zly_znacznik_nie_startuje(self):
        pola = {"znacznik": "zly", "akcja": "napisz", "tab": "625", "wiersz": "1"}
        self.assertEqual(
            sv.obsluz_klik(self.kon, AtrapaMagazynu(), self.stan, pola, DZIS)[0], 403
        )
        self.assertEqual(self.starty, [])

    def test_s4_inne_odmowy_400_404_409_nie_startuja(
        self,
    ):  # z interfejsu: każda odmowa
        self.assertEqual(self.klik(AtrapaMagazynu(), akcja="wymysl")[0], 400)
        self.assertEqual(
            self.klik(AtrapaMagazynu(), akcja="napisz", wiersz="x")[0], 400
        )
        self.assertEqual(
            self.klik(AtrapaMagazynu(), akcja="napisz", wiersz="424242")[0], 404
        )
        for do in (st.NOWA, st.WYBRANA, st.ZWIAD):
            self.stan.przejdz(
                625,
                1,
                do,
                "automat",
                "",
                {"firma": "Alfa Studio", "tytul": "Marketing Lead"},
            )
        self.assertEqual(
            self.klik(AtrapaMagazynu(), akcja="napisz")[0], 409
        )  # oferta właśnie w potoku
        self.assertEqual(self.starty, [])

    def test_s4_akcja_wysylki_nie_startuje(self):  # z interfejsu: akcje wysyłki
        for do in (st.NOWA, st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
            self.stan.przejdz(
                625,
                1,
                do,
                "automat",
                "",
                {"firma": "Alfa Studio", "tytul": "Marketing Lead"},
            )
        self.assertEqual(self.klik(AtrapaMagazynu(), akcja="proba")[0], 303)
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.DO_WYSYLKI)
        self.assertEqual(self.starty, [])


class TestS2S3StartWTle(unittest.TestCase):
    """Prawdziwe `potok_w_tle.uruchom` na prawdziwym automat.toml; tylko `popen` jest atrapą."""

    def setUp(self):
        izoluj_srodowisko(self)
        self.kat = katalog_testu(self)
        self.config = zapisz_config(self.kat)
        with contextlib.redirect_stderr(
            io.StringIO()
        ):  # ostrzeżenie o braku modele.toml
            self.kon = konfiguracja.wczytaj(str(self.config))
        self.dziennik = self.kat / "potok-klik.log"
        self.dziennik.write_text("stara linia\n", encoding="utf-8")

    def test_s2_argumenty_katalog_odlaczenie_dziennik_i_wynik_true(self):
        popen = AtrapaPopen()
        self.assertIs(prawdziwy_start(self)(self.kon, 625, 1, popen=popen), True)
        self.assertEqual(len(popen.wywolania), 1)
        argumenty, opcje = popen.wywolania[0]
        self.assertEqual(
            argumenty[:8],
            [
                sys.executable,
                "-m",
                "automat.uruchom",
                "potok",
                "--config",
                argumenty[5],
                "--oferta",
                "625/1",
            ],
        )
        self.assertEqual(Path(argumenty[5]).resolve(), self.config.resolve())
        self.assertEqual(len(argumenty), 10, argumenty)
        self.assertEqual(argumenty[8], "--czekaj")
        self.assertTrue(argumenty[9].isdigit() and int(argumenty[9]) > 0, argumenty[9])
        self.assertEqual(
            Path(opcje["cwd"]).resolve(), Path(self.kon["sciezki.repo"]).resolve()
        )
        self.assertEqual(Path(opcje["cwd"]).resolve(), pomoc.KORZEN.resolve())
        if os.name == "posix":
            self.assertIs(opcje.get("start_new_session"), True)
        self.assertTrue(
            opcje.get("stderr") == subprocess.STDOUT
            or opcje.get("stderr") is opcje.get("stdout"),
            "błędy procesu też mają trafić do potok-klik.log",
        )
        self.assertEqual(
            self.dziennik.read_text(encoding="utf-8"),
            "stara linia\nlinia z procesu potoku\n",
        )

    def test_s3_odmowa_popen_daje_false_bez_wyjatku(self):
        start = prawdziwy_start(self)
        for blad in ODMOWY_POPEN:
            with self.subTest(blad=type(blad).__name__):
                popen = AtrapaPopen(blad=blad)
                self.assertIs(start(self.kon, 625, 1, popen=popen), False)
                self.assertEqual(len(popen.wywolania), 1)


class TestS5CzekanieNaBlokade(unittest.TestCase):
    """`uruchom potok --czekaj` na prawdziwym automat.toml i prawdziwym pliku potok.lock; Potok jest atrapą."""

    def setUp(self):
        izoluj_srodowisko(self)
        self.czas = 0.0
        self.sleep = mock.Mock(side_effect=self.przesun_czas)
        zegar = types.SimpleNamespace(monotonic=lambda: self.czas, sleep=self.sleep)
        self.enterContext(mock.patch.object(uruchom_potok, "time", zegar))
        self.kat = katalog_testu(self)
        self.config = zapisz_config(self.kat)
        self.trzymana = potok.blokada(
            str(self.kat / "stan.db")
        )  # „inny bieg” trzyma blokadę
        self.assertIsNotNone(self.trzymana)
        self.addCleanup(self.trzymana.close)
        self.biegi = []
        biegi = self.biegi

        class AtrapaPotoku:
            def __init__(self, *a, **k):
                biegi.append("powstal")

            def sprzatnij(self):
                return []

            def uruchom(self, tylko=None, tylko_zrodla=None):
                biegi.append(("uruchom", tylko))
                return []

        for cel, atrapa in (
            ("automat.potok.Potok", AtrapaPotoku),
            ("automat.brama.Brama", mock.MagicMock()),
            ("automat.kroki_bramki.Narzedzia", mock.MagicMock()),
        ):
            p = mock.patch(cel, atrapa)
            p.start()
            self.addCleanup(p.stop)

    def przesun_czas(self, sekundy):
        self.assertGreater(sekundy, 0)
        self.czas += sekundy

    def szpieg_blokady(self, po_pierwszej_odmowie=None) -> list:
        """Liczy próby zajęcia potok.lock: (czas, udana); po pierwszej odmowie woła `po_pierwszej_odmowie`."""
        prawdziwa, proby = zamek.zajmij, []

        def zajmij(plik):
            u = prawdziwa(plik)
            if Path(plik).name == "potok.lock":
                proby.append((self.czas, u is not None))
                if u is None and len(proby) == 1 and po_pierwszej_odmowie:
                    po_pierwszej_odmowie()
            return u

        p = mock.patch.object(zamek, "zajmij", side_effect=zajmij)
        p.start()
        self.addCleanup(p.stop)
        return proby

    def polecenie(self, *argumenty) -> tuple:
        """Zwraca kod wyjścia, stdout i stderr polecenia `potok`."""
        wyjscie, bledy = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(wyjscie), contextlib.redirect_stderr(bledy):
            try:
                kod = uruchom.main(
                    [
                        "potok",
                        "--config",
                        str(self.config),
                        "--oferta",
                        "625/1",
                        *argumenty,
                    ]
                )
            except SystemExit as e:  # argparse odrzuca nieznaną opcję
                kod = e.code
        return kod, wyjscie.getvalue(), bledy.getvalue()

    def test_s5_czekaj_bierze_blokade_zwolniona_w_trakcie_i_prowadzi_oferte(self):
        proby = self.szpieg_blokady(po_pierwszej_odmowie=self.trzymana.close)
        kod, out, err = self.polecenie("--czekaj", "2")
        self.assertEqual(kod, 0, err)
        self.assertGreaterEqual(len(proby), 2, "po odmowie polecenie ma próbować dalej")
        self.assertEqual((proby[0][1], proby[-1][1]), (False, True))
        self.assertEqual(self.biegi, ["powstal", ("uruchom", (625, 1))])
        self.assertNotIn("inny bieg trwa", out)
        self.assertLessEqual(proby[-1][0] - proby[0][0], 2)

    def test_s5_czekaj_bez_zwolnienia_konczy_po_czasie_kodem_0(self):
        proby = self.szpieg_blokady()
        kod, out, err = self.polecenie("--czekaj", "2")
        self.assertEqual(kod, 0, err)
        self.assertIn("inny bieg trwa", out)
        self.assertEqual(self.biegi, [], "bez blokady Potok nie powstaje")
        self.assertGreaterEqual(
            len(proby), 2, "polecenie miało próbować więcej niż raz"
        )
        self.assertFalse(any(udana for _, udana in proby))
        rozpietosc = proby[-1][0] - proby[0][0]
        self.assertEqual(rozpietosc, 2, "ostatnia próba na końcu czasu czekania")
        self.assertEqual(self.czas, proby[-1][0], "bez czekania po ostatniej próbie")

    def test_s5_bez_czekaj_albo_czekaj_0_od_razu_jak_dzis(self):
        for argumenty in ((), ("--czekaj", "0")):
            with self.subTest(argumenty=argumenty):
                self.sleep.reset_mock()
                proby = self.szpieg_blokady()
                kod, out, err = self.polecenie(*argumenty)
                self.assertEqual(kod, 0, err)
                self.assertIn("potok: inny bieg trwa (potok.lock), kończę", out)
                self.assertEqual(len(proby), 1, "bez czekania jedna próba")
                self.sleep.assert_not_called()
                self.assertEqual(self.biegi, [])


if __name__ == "__main__":
    unittest.main()
