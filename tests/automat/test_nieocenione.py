"""Oferty nieocenione (model nie dał werdyktu triażu): rozpoznanie starych i nowych wierszy, ponowienie w cyklu z limitem, wiersz na liście ofert."""

import contextlib
import datetime
import io
import types
import unittest
from unittest import mock

import pomoc
import pomoc_odsiew as po
from test_oferty_ekran import Baza

from automat import oferty_magazyn as om
from automat import stan as st
from automat import wybor
from automat.magazyn_sqlite import MagazynSqlite
from automat.pula_cyklu import pula_ponowien
from odsiew import koszty, uruchom, zwiad
from odsiew import ustawienia as ust
from odsiew.nieocenione import NIEOCENIONA, POWOD, nieoceniona

STARY = "bezpiecznik: brak werdyktu triażu po 3 próbach"  # zapis z 14-17.11.2026 (Triaż DO_POTWIERDZENIA)


class TestRozpoznanie(unittest.TestCase):
    def test_nowy_i_stary_zapis_sa_nieocenione(self):
        self.assertTrue(nieoceniona(NIEOCENIONA, POWOD))
        self.assertTrue(nieoceniona("NIEOCENIONA", ""))
        self.assertTrue(nieoceniona("DO_POTWIERDZENIA", STARY))
        self.assertTrue(nieoceniona(" DO_POTWIERDZENIA ", "  Bezpiecznik: coś"))

    def test_werdykt_modelu_nie_jest_nieoceniony(self):
        self.assertFalse(
            nieoceniona("DO_POTWIERDZENIA", "nie wiadomo, czy zdalna\nCYTAT: …")
        )
        self.assertFalse(
            nieoceniona("DO_POTWIERDZENIA_TRYB", "ogłoszenie milczy o trybie")
        )
        self.assertFalse(nieoceniona("DO_POTWIERDZENIA_WYMOG", ""))
        self.assertFalse(nieoceniona("KANDYDAT", STARY))  # powód sam nie wystarcza
        self.assertFalse(nieoceniona("ODRZUC", STARY))
        self.assertFalse(nieoceniona("", ""))

    def test_ocena_slowem_i_stan_w_liscie(self):
        self.assertEqual(om.ocena_slowem("DO_POTWIERDZENIA", STARY), "Bez oceny")
        self.assertEqual(om.ocena_slowem(NIEOCENIONA, POWOD), "Bez oceny")
        self.assertEqual(
            om.ocena_slowem("DO_POTWIERDZENIA_TRYB", "milczy"), "Do potwierdzenia"
        )
        self.assertEqual(
            om.stan_wolnej({"triaz": "DO_POTWIERDZENIA", "powod_odsiewu": STARY}),
            "Nieoceniona",
        )
        self.assertEqual(
            om.stan_wolnej({"triaz": "DO_POTWIERDZENIA", "powod_odsiewu": "tryb"}), ""
        )
        self.assertEqual(
            om.stan_wolnej({"triaz": NIEOCENIONA, "status": "WYSŁANE 2026-11-01"}),
            "Wysłane",
        )
        # status od automatu (duplikat wysłanej, wygaszenie) zamyka sprawę: „Pominięta przez automat”, nie „Nieoceniona”
        self.assertEqual(
            om.stan_wolnej(
                {
                    "triaz": NIEOCENIONA,
                    "powod_odsiewu": POWOD,
                    "status": "POMINIĘTE 2026-11-17 (duplikat wysłanego 5)",
                }
            ),
            "Pominięta przez automat",
        )

    def test_stary_bezpiecznik_nie_jest_w_worku_ani_nie_wygasa(self):
        from odsiew import worek

        po.konfiguracja(test=self)
        r = {
            "id": 1,
            "Triaż": "DO_POTWIERDZENIA",
            "Powód odsiewu": STARY,
            "Status aplikacji": "",
            "Pobrano": f"{(datetime.date.today() - datetime.timedelta(days=30)).isoformat()}T09:00:00Z",
        }
        self.assertFalse(worek.w_worku(r))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(worek.wygaszanie(625, [r], dry_run=True), 0)
        # werdykt modelu: worek i wygaszanie jak dotąd
        self.assertTrue(worek.w_worku({**r, "Powód odsiewu": "nie wiadomo, czy zdalna"}))

def dzien(n=0) -> str:
    return (datetime.date.today() - datetime.timedelta(days=n)).isoformat()


class TestPulaPonowien(unittest.TestCase):
    """Prawdziwy magazyn SQLite: wybór nieocenionych z okna `okno_dni`, najnowsze pierwsze, z limitem na cykl."""

    def setUp(self):
        self.kat = po.konfiguracja(
            [
                po.wiersz(
                    1,
                    triaz="DO_POTWIERDZENIA",
                    powod_odsiewu=STARY,
                    posted=dzien(0),
                    pobrano=f"{dzien(0)}T09:00:00Z",
                ),
                po.wiersz(
                    2,
                    triaz=NIEOCENIONA,
                    powod_odsiewu=POWOD,
                    posted=dzien(1),
                    pobrano=f"{dzien(1)}T09:00:00Z",
                ),
                po.wiersz(
                    3,
                    triaz=NIEOCENIONA,
                    powod_odsiewu=POWOD,
                    posted=dzien(2),
                    pobrano=f"{dzien(2)}T09:00:00Z",
                ),
                po.wiersz(
                    4,
                    triaz=NIEOCENIONA,
                    powod_odsiewu=POWOD,
                    posted=dzien(30),
                    pobrano=f"{dzien(30)}T09:00:00Z",
                ),  # poza oknem
                po.wiersz(
                    5,
                    triaz="DO_POTWIERDZENIA_TRYB",
                    powod_odsiewu="milczy",
                    ocena_trybu='{"werdykt":"niepewne","profil":{"tryby":["zdalna"]},"agent":true}',
                    posted=dzien(0),
                ),  # werdykt modelu
                po.wiersz(
                    6,
                    triaz=NIEOCENIONA,
                    powod_odsiewu=POWOD,
                    posted=dzien(0),
                    status="WYSŁANE 2026-11-17",
                ),  # ma status
                po.wiersz(
                    7, posted=dzien(0), pobrano=f"{dzien(0)}T09:00:00Z"
                ),  # bez triażu: to nie ponowienie
            ],
            test=self,
        )
        self.kon = types.SimpleNamespace(
            dane={
                "magazyn": "sqlite",
                "sqlite": {"plik": str(self.kat / "oferty.db"), "tabele": [625, 624]},
            },
            tabele=[625, 624],
        )

    def test_okno_kolejnosc_i_limit(self):
        self.assertEqual(pula_ponowien(self.kon, 7, 50), {625: {1, 2, 3}, 624: set()})
        self.assertEqual(
            pula_ponowien(self.kon, 7, 2), {625: {1, 2}, 624: set()}
        )  # najnowsze pierwsze
        self.assertEqual(
            pula_ponowien(self.kon, 60, 50), {625: {1, 2, 3, 4}, 624: set()}
        )
        self.assertEqual(pula_ponowien(self.kon, 7, 0), {})  # 0 wyłącza ponawianie

    def test_brak_pliku_magazynu_to_pusta_pula(self):
        self.kon.dane["sqlite"]["plik"] = str(self.kat / "nie-ma.db")
        self.assertEqual(pula_ponowien(self.kon, 7, 50), {})


class TestCyklPonowien(unittest.TestCase):
    """Krok `odsiew` w cyklu bierze `limit_ponowien_triazu` i `okno_dni` z automat.toml i dokłada ponowienia do `--tylko-id`."""

    def _cykl(self, naglowek: str):
        """Cały `cykl.main` z magazynem z dwiema nieocenionymi; zwraca obiekt `Pracownik` (wywołania kroków)."""
        import shutil
        import tempfile
        from pathlib import Path
        from unittest import mock

        from test_cykl import KORZEN, TOML, Pracownik

        from automat import cykl

        baza = po.konfiguracja(
            [
                po.wiersz(
                    1,
                    triaz=NIEOCENIONA,
                    powod_odsiewu=POWOD,
                    posted=dzien(2),
                    pobrano=f"{dzien(2)}T09:00:00Z",
                ),
                po.wiersz(
                    2,
                    triaz="DO_POTWIERDZENIA",
                    powod_odsiewu=STARY,
                    posted=dzien(0),
                    pobrano=f"{dzien(0)}T09:00:00Z",
                ),
            ],
            test=self,
        )
        self.baza = baza
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kat = Path(t.name)
        toml = naglowek + TOML.format(
            kat=kat
        ).replace(
            f'plik = "{kat}/oferty.db"',
            f'plik = "{baza / "oferty.db"}"\ntabele = [625, 624]',
        )
        (kat / "automat.toml").write_text(toml, encoding="utf-8")
        shutil.copy(
            KORZEN / "config" / "przyklad" / "systemy.toml", kat / "systemy.toml"
        )
        (kat / "czujka.toml").write_text("", encoding="utf-8")
        (kat / "odsiew.toml").write_text("", encoding="utf-8")
        praca = Pracownik()
        with (
            mock.patch.object(cykl, "podproces", praca),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            cykl.main(["--config", str(kat / "automat.toml")])
        return praca

    def test_limit_z_konfiguracji(self):
        praca = self._cykl("limit_ponowien_triazu = 1\nokno_dni = 7\n")
        self.assertEqual(praca.id_plik, {"625": [2], "624": []})  # tylko nowsza z dwóch nieocenionych

    def test_domyslnie_bez_ponowien(self):
        """D-2026-11-17-01: bez klucza w automat.toml limit to 0, więc nieocenione nie wracają, a odsiew bez nowych ofert się nie uruchamia."""
        from automat import konfiguracja
        from automat.pula_cyklu import pula_ponowien

        self.assertEqual(konfiguracja.DOMYSLNE["limit_ponowien_triazu"], 0)
        praca = self._cykl("")
        self.assertIsNone(praca.id_plik)
        self.assertNotIn("odsiew", praca.kroki())
        kon = types.SimpleNamespace(
            dane={"magazyn": "sqlite", "sqlite": {"plik": str(self.baza / "oferty.db"), "tabele": [625, 624]}},
            tabele=[625, 624],
        )
        self.assertEqual(pula_ponowien(kon, 7, konfiguracja.DOMYSLNE["limit_ponowien_triazu"]), {})


class TestPonowienieWOdsiewie(unittest.TestCase):
    """Pełny bieg `odsiew.uruchom --tylko-id`: wskazane nieocenione wracają do odsiewu, niewskazane czekają, awaria nie daje odrzutu."""

    def setUp(self):
        teraz = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        self.kat = po.konfiguracja(
            [
                po.wiersz(
                    1, triaz="DO_POTWIERDZENIA", powod_odsiewu=STARY, pobrano=teraz
                ),
                po.wiersz(
                    2,
                    triaz=NIEOCENIONA,
                    powod_odsiewu=POWOD,
                    pobrano=teraz,
                    tytul="Account Manager",
                    firma="Gamma",
                ),
                po.wiersz(
                    3,
                    triaz=NIEOCENIONA,
                    powod_odsiewu=POWOD,
                    pobrano=teraz,
                    firma="Delta",
                ),  # poza limitem cyklu
            ],
            test=self,
        )
        self.atrapa = po.AtrapaModelu({})
        self.atrapa.podmien(self)
        stare = (zwiad.warstwy, koszty.kurs_nbp)
        zwiad.warstwy, koszty.kurs_nbp = None, lambda: (4.0, "test")
        self.addCleanup(
            lambda: (
                setattr(zwiad, "warstwy", stare[0]),
                setattr(koszty, "kurs_nbp", stare[1]),
            )
        )
        self.enterContext(po.osobna_pula())
        self.plik = self.kat / "tylko-id.json"
        self.plik.write_text('{"625": [1, 2], "624": []}', encoding="utf-8")

    def _triaz(self):
        mag = MagazynSqlite(ust.KON, tylko_odczyt=True)
        try:
            return {
                r["id"]: (r["triaz"], r["powod_odsiewu"], r["status_aplikacji"])
                for r in mag._zapytanie(
                    "SELECT id, triaz, powod_odsiewu, status_aplikacji FROM oferty WHERE tab = 625"
                )
            }
        finally:
            mag.zamknij()

    def _bieg(self, *opcje):
        with (
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            return uruchom.main(
                [
                    "--config",
                    str(self.kat / "odsiew.toml"),
                    "--tylko-id",
                    str(self.plik),
                    *opcje,
                ]
            )

    def test_wskazane_dostaja_werdykt_a_niewskazane_czekaja(self):
        self.assertEqual(self._bieg(), 0)
        t = self._triaz()
        self.assertEqual(
            t[1][0], "KANDYDAT"
        )  # stary bezpiecznik dostał prawdziwy werdykt
        self.assertFalse(nieoceniona(t[1][0], t[1][1]))
        self.assertEqual(t[2][0], "DO_POTWIERDZENIA_KRYTERIUM")
        self.assertEqual(
            t[3], (NIEOCENIONA, POWOD, "")
        )  # poza limitem: bez zmian, bez wywołania modelu
        self.assertCountEqual(self.atrapa.wywolania, ["zwiad"] * 2)

    def test_reczne_ponowienie_zapisuje_werdykt_duplikatu_wyslanej(self):
        mag = MagazynSqlite(ust.KON)
        try:
            mag.wstaw(624, [po.wiersz(
                5, tytul="Account Manager", firma="Gamma", status="WYSŁANE 2026-12-01",
            )], zachowaj_id=True)
        finally:
            mag.zamknij()
        self.plik.write_text('{"625": [2]}', encoding="utf-8")

        self.assertEqual(self._bieg("--scisle-id"), 0)
        triaz, powod, status = self._triaz()[2]
        self.assertEqual(triaz, "ODRZUC")
        self.assertEqual(powod, "duplikat wysłanego 5")
        self.assertTrue(status.startswith("POMINIĘTE "))
        self.assertEqual(self._triaz()[3], (NIEOCENIONA, POWOD, ""))
        self.assertNotIn("triaz", self.atrapa.wywolania)

        from automat import ponow_triaz

        self.assertEqual(ponow_triaz._oceniono(ust.KON, [(625, 2)]), 1)

    def test_reczne_ponowienie_nie_ocenia_innych_nowosci(self):
        mag = MagazynSqlite(ust.KON)
        self.addCleanup(mag.zamknij)
        mag.wstaw(625, [{
            "id": 4,
            "tytul": "Nowa oferta",
            "firma": "Epsilon",
            "url": "https://example.test/4",
            "opis": po.OPIS_ZDALNY,
            "pobrano": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }], zachowaj_id=True)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(uruchom.main([
                "--config", str(self.kat / "odsiew.toml"), "--tylko-id", str(self.plik), "--scisle-id",
            ]), 0)
        self.assertEqual(self._triaz()[2][0], "DO_POTWIERDZENIA_KRYTERIUM")
        self.assertEqual(self._triaz()[4][0], "")

    def test_bez_zawezenia_nieocenione_nie_wracaja(self):
        with (
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(
                uruchom.main(["--config", str(self.kat / "odsiew.toml")]), 0
            )
        self.assertEqual(self.atrapa.wywolania, [])
        self.assertEqual(self._triaz()[2], (NIEOCENIONA, POWOD, ""))

    def test_znowu_awaria_modelu_zostawia_nieoceniona(self):
        def pada(*a, **k):
            raise ust.brama_modelu.BladModelu("429")

        ust.brama_modelu.uruchom_agenta = pada
        self.assertEqual(self._bieg(), 0)
        t = self._triaz()
        self.assertEqual(
            t[1], (NIEOCENIONA, "Zwiad kanału czeka na ponowienie", "")
        )  # stary zapis przechodzi na nowy, bez odrzutu
        self.assertEqual(t[2], (NIEOCENIONA, "Zwiad kanału czeka na ponowienie", ""))


class TestWyborISekcje(Baza):
    """Kolejka dnia rozdziela nieocenione od niepewnych; ekran Oferty pokazuje je na jednej liście: ocena „Bez oceny” i stan „Nieoceniona”."""

    def oferta(self, n, triaz, powod):
        o = pomoc.oferta(
            kanal="lever",
            id=n,
            firma=f"Firma {n}",
            tytul=f"Stanowisko {n}",
            url=f"https://x.example.test/{n}",
        )
        dzis = datetime.date.today().isoformat()
        o.update(
            triaz=triaz, powod_odsiewu=powod, posted=dzis, pobrano=f"{dzis}T08:00:00Z"
        )
        return o

    def setUp(self):
        self.uruchom()
        self.oferty = [
            self.oferta(901, "DO_POTWIERDZENIA_TRYB", "nie wiadomo, czy zdalna"),
            self.oferta(902, "DO_POTWIERDZENIA", STARY),
            self.oferta(903, NIEOCENIONA, POWOD),
        ]

    def test_wybor_rozdziela_listy(self):
        wynik = wybor.wybierz(
            self.oferty, [], [], self.kon, None, datetime.date.today(), 0
        )
        self.assertEqual([o["id"] for o in wynik["do_potwierdzenia"]], [901])
        self.assertEqual(sorted(o["id"] for o in wynik["nieocenione"]), [902, 903])
        self.assertEqual(wynik["liczby"]["nieocenione_w_oknie"], 2)
        self.assertEqual(wynik["liczby"]["inne_triaze"], 0)

    def _zapisz_bieg(self, wynik):
        s = st.Stan(self.kon["sciezki.stan_db"])
        s.zapisz_bieg(wynik)
        s.zamknij()

    def _do_magazynu(self):
        """Te same trzy oferty w magazynie SQLite pod numerami 981-983 (901-903 zajmuje `pomoc_oferty`)."""
        m = MagazynSqlite(self.kon)
        m.wstaw(
            625,
            [
                {
                    "id": o["id"] + 80,
                    "tytul": o["tytul"],
                    "firma": o["firma"],
                    "zrodlo": "czujka:linkedin",
                    "pobrano": o["pobrano"],
                    "url": o["url"],
                    "triaz": o["triaz"],
                    "powod_odsiewu": o["powod_odsiewu"],
                }
                for o in self.oferty
            ],
            zachowaj_id=True,
        )
        m.zamknij()

    def test_w1_w3_niepewne_i_nieocenione_w_jednej_liscie(self):
        """Przy braku wyniku wszystkie trzy wiersze mają kartę Bez oceny."""
        from test_oferty_ekran import komorka_oceny, tekst, wiersz_oferty

        self._zapisz_bieg(
            wybor.wybierz(self.oferty, [], [], self.kon, None, datetime.date.today(), 0)
        )
        self._do_magazynu()
        html = self.html("oferty?q=Stanowisko")
        for napis in ("<details", "Niepewne: sprawdź sam", "Nieocenione:"):
            self.assertNotIn(napis, html, napis)
        for tytul, klasa, slowo in (
            ("Stanowisko 901", "score-card unrated", "Bez oceny"),
            ("Stanowisko 902", "score-card unrated", "Bez oceny"),
            ("Stanowisko 903", "score-card unrated", "Bez oceny"),
        ):
            k, td = komorka_oceny(wiersz_oferty(html, tytul))
            self.assertEqual((k, tekst(td)), (klasa, f"— {slowo}"), tytul)

    def test_w1_bez_tytulu_nieocenionych_przy_kazdym_limicie(self):
        """D-2026-11-17-01 mówił, który tytuł grupy pokazać; po W1 grupy nie ma przy limicie 0 ani przy limicie > 0."""
        self._zapisz_bieg(
            wybor.wybierz(self.oferty, [], [], self.kon, None, datetime.date.today(), 0)
        )
        for limit in (0, 50):
            self.kon.dane["limit_ponowien_triazu"] = limit
            html = self.html("oferty")
            for napis in (
                "Nieocenione: model ich nie ocenił",
                "Nieocenione: automat spróbuje jeszcze raz",
                "spróbuje jeszcze raz",
                "ocenia kolejną partię",
            ):
                self.assertNotIn(napis, html, (limit, napis))

    def test_klik_odrzuc_dziala_dla_nieocenionej(self):
        from automat import serwer_klik

        self._zapisz_bieg(
            wybor.wybierz(self.oferty, [], [], self.kon, None, datetime.date.today(), 0)
        )
        s = st.Stan(self.kon["sciezki.stan_db"])
        try:
            self.assertEqual(serwer_klik.znajdz(s.ostatni_bieg(), 625, 903)["id"], 903)
        finally:
            s.zamknij()

    def test_kolumna_stan_pokazuje_nieoceniona(self):
        m = MagazynSqlite(self.kon)
        m.wstaw(
            625,
            [
                {
                    "id": 950,
                    "tytul": "Nieoceniony Specjalista",
                    "firma": "Omega",
                    "zrodlo": "czujka:linkedin",
                    "pobrano": f"{datetime.date.today().isoformat()}T08:00:00Z",
                    "url": "https://x.example.test/950",
                    "triaz": "DO_POTWIERDZENIA",
                    "powod_odsiewu": STARY,
                }
            ],
            zachowaj_id=True,
        )
        m.zamknij()
        html = self.html("oferty?q=Nieoceniony")
        self.assertRegex(html, r'<span class="status-indicator amber[^"]*"[^>]*>.*?Nieoceniona</span>')
        self.assertIn("Bez oceny", html)


if __name__ == "__main__":
    unittest.main()
