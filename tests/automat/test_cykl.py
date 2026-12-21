"""Testy cyklu: kolejność kroków, tryb na sucho, błąd kroku (pomijanie zależnych), ostrzeżenie czujki, blokada drugiego cyklu."""

import contextlib
import datetime
import io
import json
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat import blokada, cykl
from automat.magazyn_sqlite import MagazynSqlite
from pomoc import KORZEN

TOML = """poziom = 1
[sciezki]
wyniki = "{kat}/wyniki"
stan_db = "{kat}/stan/stan.db"
[strona]
bind = "127.0.0.1"
port = 8898
token = "wylosowany-token-0123456789abcd"
[sqlite]
plik = "{kat}/oferty.db"
"""


# Potok (i jego próba) wymaga bazy faktów: szablon z repozytorium.
TOML = TOML.replace("[sciezki]\n", f'[sciezki]\ndane = "{KORZEN}/dane/przyklad"\n')


class Pracownik:
    """Atrapa `cykl.podproces`: zapisuje wywołania, zwraca kody z słownika (domyślnie 0), czujce podsuwa plik wyniku."""

    def __init__(self, kody=None, nowych=0, do_triazu=None):
        self.kody, self.nowych, self.wywolania, self.id_plik = kody or {}, nowych, [], None
        self.do_triazu = do_triazu or {}

    def __call__(self, arg):
        nazwa = self.nazwa(arg)
        self.wywolania.append(arg)
        if nazwa == "czujka":
            Path(arg[arg.index("--wynik-json") + 1]).write_text(json.dumps([{}] * self.nowych), encoding="utf-8")
        if nazwa == "pytania_trybu":
            Path(arg[arg.index("--wynik-json") + 1]).write_text(
                json.dumps(dict(przed=3, zamkniete=2, zostaje=1, do_triazu=self.do_triazu)), encoding="utf-8"
            )
        if nazwa == "kanal":
            kod = self.kody.get(nazwa, 0)
            status = {0: "na_sucho" if "--na-sucho" in arg else "ok", 1: "blad", 3: "ostrzezenie"}[kod]
            Path(arg[arg.index("--wynik-json") + 1]).write_text(
                json.dumps({"status": status, "zapisane": 1, "odrzucone": 0, "bledy": 0}), encoding="utf-8"
            )
        if nazwa == "wymogi":
            kod = self.kody.get(nazwa, 0)
            status = {0: "na_sucho" if "--na-sucho" in arg else "ok", 1: "blad", 3: "ostrzezenie"}[kod]
            Path(arg[arg.index("--wynik-json") + 1]).write_text(
                json.dumps({"status": status, "uwagi": "wynik odczytu wymogów"}), encoding="utf-8"
            )
        if nazwa == "ocena":
            kod = self.kody.get(nazwa, 0)
            status = {0: "na_sucho" if "--na-sucho" in arg else "ok", 1: "blad", 3: "ostrzezenie"}[kod]
            dane = {"status": status, "oferty": 2} if status == "na_sucho" else {
                "status": status, "ocenione": 2, "bez_procentu": 1, "bledy_oceny": 0,
            }
            if status == "blad":
                dane["powod"] = "agent niedostępny"
            Path(arg[arg.index("--wynik-json") + 1]).write_text(json.dumps(dane), encoding="utf-8")
        if nazwa == "odsiew":
            self.id_plik = json.loads(Path(arg[arg.index("--tylko-id") + 1]).read_text(encoding="utf-8"))
        return self.kody.get(nazwa, 0)

    @staticmethod
    def nazwa(arg):
        if arg[0] == "odsiew.kanal_uruchom":
            return "kanal"
        if arg[0] == "odsiew.wymogi_uruchom":
            return "wymogi"
        if arg[0] == "odsiew.ocena_uruchom":
            return "ocena"
        if arg[0] == "automat.przelicz_pytania_trybu":
            return "pytania_trybu"
        return arg[0].split(".")[0] if arg[0] != "automat.uruchom" else arg[1]

    def kroki(self):
        return [self.nazwa(a) for a in self.wywolania]


class TestCykl(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        (self.kat / "automat.toml").write_text(TOML.format(kat=self.kat), encoding="utf-8")
        shutil.copy(KORZEN / "config" / "przyklad" / "systemy.toml", self.kat / "systemy.toml")
        (self.kat / "czujka.toml").write_text("", encoding="utf-8")
        (self.kat / "odsiew.toml").write_text("", encoding="utf-8")
        self.dziennik = self.kat / "stan" / "biegi-cyklu.jsonl"

    def uruchom(self, praca, *flagi, pula=None):
        wyjscie = io.StringIO()
        with mock.patch.object(cykl, "podproces", praca), mock.patch.object(cykl, "pula_do_triazu", lambda kon, dni: pula or {}), \
                contextlib.redirect_stdout(wyjscie):
            kod = cykl.main(["--config", str(self.kat / "automat.toml"), *flagi])
        return kod, wyjscie.getvalue()

    def wiersze(self):
        return [json.loads(l) for l in self.dziennik.read_text(encoding="utf-8").splitlines()]

    def test_na_sucho_przekazuje_tryb_i_nie_woluje_odsiewu_ani_potoku(self):
        p = Pracownik(nowych=4)
        kod, wy = self.uruchom(p, "--na-sucho", "--portal", "himalayas")
        self.assertEqual(kod, 0)
        self.assertEqual(p.kroki(), ["czujka", "pytania_trybu", "kanal", "wymogi", "ocena", "wybierz", "strona"])
        for a in p.wywolania:
            self.assertIn("--na-sucho", a)
        self.assertEqual(p.wywolania[0][-2:], ["--portal", "himalayas"])
        for krok in ("czujka", "odsiew", "kanal", "wymogi", "ocena", "wybor", "potok", "strona"):
            self.assertIn(krok, wy)
        self.assertIn("czujka zgłosiła 4", wy)
        self.assertIn("--bez-agenta", p.wywolania[1])
        self.assertFalse(self.dziennik.exists(), "na sucho nic nie zapisuje do dziennika biegów")

    def test_pelny_cykl_w_kolejnosci_a_odsiew_dostaje_wiersze_z_okna_nowych(self):
        p = Pracownik(nowych=2)
        kod, _ = self.uruchom(p, pula={625: {2, 3}, 624: set()})
        self.assertEqual(kod, 0)
        self.assertEqual(p.kroki(), ["czujka", "odsiew", "pytania_trybu", "kanal", "wymogi", "ocena", "wybierz", "potok", "strona"])
        self.assertEqual(p.id_plik, {"625": [2, 3], "624": []})
        odsiew = p.wywolania[1]
        self.assertEqual(odsiew[odsiew.index("--config-automatu") + 1], str(self.kat / "automat.toml"))
        pytania = p.wywolania[2]
        self.assertEqual(
            odsiew[odsiew.index("--budzet-trybu") + 1],
            pytania[pytania.index("--budzet-trybu") + 1],
        )
        self.assertNotIn("--na-sucho", p.wywolania[0])
        wiersze = self.wiersze()
        self.assertEqual([w["krok"] for w in wiersze], ["czujka", "odsiew", "pytania_trybu", "kanal", "wymogi", "ocena", "wybor", "potok", "audyt_formatu", "strona", "koniec"])
        self.assertEqual(wiersze[2]["uwagi"], "pytań o tryb: przed 3, zamknięte 2, zostaje 1")
        self.assertIn("oceniono: 2, bez procentu: 1", wiersze[5]["uwagi"])
        self.assertTrue(all(w["status"] == "ok" and "czas_s" in w and "cykl" in w for w in wiersze))

    def test_triaz_po_pytaniu_jest_przed_wyborem_przy_limicie_ponowien_zero(self):
        p = Pracownik(do_triazu={625: [7]})
        kod, _ = self.uruchom(p)
        self.assertEqual(kod, 0)
        self.assertEqual(p.kroki(), ["czujka", "pytania_trybu", "odsiew", "kanal", "wymogi", "ocena", "wybierz", "potok", "strona"])
        self.assertIn("--scisle-id", p.wywolania[2])
        self.assertEqual(p.id_plik, {"625": [7]})

    def test_brak_nowych_ofert_pomija_odsiew_ale_reszta_idzie(self):
        p = Pracownik()
        kod, _ = self.uruchom(p, pula={625: set()})
        self.assertEqual(kod, 0)
        self.assertEqual(p.kroki(), ["czujka", "pytania_trybu", "kanal", "wymogi", "ocena", "wybierz", "potok", "strona"])
        self.assertEqual({w["krok"]: w["status"] for w in self.wiersze()}["odsiew"], "pominiety")

    def test_cykl_bez_nowych_ofert_dociaga_dawniej_uciete_opisy(self):
        kon = cykl.konfiguracja.wczytaj(str(self.kat / "automat.toml"))
        magazyn = MagazynSqlite(kon)
        try:
            magazyn.wstaw(625, [{"tytul": "Stara oferta", "opis": "x" * 8000, "job_id": "j1"}])
        finally:
            magazyn.zamknij()
        p = Pracownik()
        kod, _ = self.uruchom(p)
        self.assertEqual(kod, 0)
        self.assertIn("--tylko-opisy", p.wywolania[1])
        self.assertEqual(p.id_plik, {})

    def test_blad_kroku_zapisany_kod_niezerowy_zalezne_pominiete(self):
        p = Pracownik(kody={"odsiew": 1}, nowych=1)
        kod, _ = self.uruchom(p, pula={625: {5}})
        self.assertEqual(kod, 1)
        self.assertEqual(p.kroki(), ["czujka", "odsiew", "strona"])  # wybór i potok zależą od odsiewu
        st = {w["krok"]: w for w in self.wiersze()}
        self.assertEqual(st["odsiew"]["status"], "blad")
        self.assertEqual(st["odsiew"]["kod"], 1)
        self.assertEqual(st["wybor"]["status"], "zalezny")
        self.assertEqual(st["potok"]["status"], "zalezny")
        self.assertEqual(st["koniec"]["status"], "blad")

    def test_blad_wymogow_trafia_do_dziennika(self):
        p = Pracownik(kody={"wymogi": 1})
        kod, _ = self.uruchom(p)
        self.assertEqual(kod, 1)
        self.assertEqual(p.kroki(), ["czujka", "pytania_trybu", "kanal", "wymogi", "strona"])
        wpisy = {w["krok"]: w for w in self.wiersze()}
        self.assertEqual(wpisy["wymogi"]["status"], "blad")
        self.assertTrue(wpisy["wymogi"]["uwagi"].startswith("wynik odczytu wymogów; ofert z okna nowych: 0"))
        self.assertEqual(wpisy["ocena"]["status"], "zalezny")
        self.assertEqual(wpisy["wybor"]["status"], "zalezny")

    def test_blad_oceny_blokuje_wybor_i_trafia_do_dziennika(self):
        p = Pracownik(kody={"ocena": 1})
        kod, _ = self.uruchom(p)
        self.assertEqual(kod, 1)
        self.assertEqual(p.kroki(), ["czujka", "pytania_trybu", "kanal", "wymogi", "ocena", "strona"])
        wpisy = {w["krok"]: w for w in self.wiersze()}
        self.assertEqual(wpisy["ocena"]["status"], "blad")
        self.assertIn("agent niedostępny", wpisy["ocena"]["uwagi"])
        self.assertEqual(wpisy["wybor"]["status"], "zalezny")
        self.assertEqual(wpisy["potok"]["status"], "zalezny")

    def test_blad_czujki_zatrzymuje_lancuch_ale_strona_sie_odswieza(self):
        p = Pracownik(kody={"czujka": 1})
        kod, _ = self.uruchom(p)
        self.assertEqual(kod, 1)
        self.assertEqual(p.kroki(), ["czujka", "strona"])

    def test_czujka_z_zablokowanym_portalem_to_ostrzezenie_nie_blad(self):
        p = Pracownik(kody={"czujka": 2}, nowych=1)
        kod, _ = self.uruchom(p, pula={625: {9}})
        self.assertEqual(kod, 0)
        self.assertEqual(p.kroki()[:2], ["czujka", "odsiew"])
        self.assertEqual({w["krok"]: w["status"] for w in self.wiersze()}["czujka"], "ostrzezenie")

    def test_drugi_cykl_przy_trwajacym_pierwszym_odmawia_osobnym_kodem(self):
        zamek = blokada.zajmij(self.kat / "stan" / "cykl.lock")
        try:
            p = Pracownik()
            wyjscie = io.StringIO()
            with mock.patch.object(cykl, "podproces", p), contextlib.redirect_stderr(wyjscie):
                kod = cykl.main(["--config", str(self.kat / "automat.toml"), "--na-sucho"])
        finally:
            zamek.close()
        self.assertEqual(kod, cykl.KOD_BLOKADY)
        self.assertNotIn(kod, (0, 1, 2))
        self.assertEqual(p.wywolania, [])
        self.assertIn("inny cykl już trwa", wyjscie.getvalue())

    def test_brak_czujka_toml_to_blad_konfiguracji(self):
        (self.kat / "czujka.toml").unlink()
        p = Pracownik()
        wyjscie = io.StringIO()
        with mock.patch.object(cykl, "podproces", p), contextlib.redirect_stderr(wyjscie):
            kod = cykl.main(["--config", str(self.kat / "automat.toml")])
        self.assertEqual(kod, 2)
        self.assertEqual(p.wywolania, [])


    def test_brak_smieci_w_katalogu_tymczasowym_po_cyklu(self):
        przed = set(Path(tempfile.gettempdir()).glob("cykl-*"))
        self.uruchom(Pracownik(nowych=1), pula={625: {1}})
        self.assertEqual(set(Path(tempfile.gettempdir()).glob("cykl-*")), przed)


def dzis_iso(dni_temu=0, godzin_temu=1) -> str:
    """Chwila sprzed `dni_temu` dni i `godzin_temu` godzin (UTC), w formacie `Pobrano`."""
    t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=dni_temu, hours=godzin_temu)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class TestOknoNowych(unittest.TestCase):
    """Prawdziwy magazyn SQLite: oferta z cyklu, w którym odsiew padł, wraca w następnym; stare wiersze bez triażu nie."""

    def setUp(self):
        import pomoc_odsiew as po
        from odsiew import ustawienia as ust

        self.kat = po.konfiguracja([
            po.wiersz(5, pobrano=dzis_iso()),
            po.wiersz(6, pobrano="2026-08-01T10:00:00Z"),  # import sprzed miesięcy, bez triażu
            po.wiersz(7, pobrano=dzis_iso(2), triaz="KANDYDAT"),
        ], test=self)
        self.kon = types.SimpleNamespace(
            dane={"magazyn": "sqlite", "sqlite": {"plik": str(self.kat / "oferty.db"), "tabele": [625, 624]}, "auto_odrzut_powody": []},
            tabele=[625, 624],
        )
        self.ust = ust

    def test_pula_to_wiersze_bez_triazu_z_okna(self):
        self.assertEqual(cykl.pula_do_triazu(self.kon, 24), {625: {5}, 624: set()})
        self.assertEqual(cykl.pula_do_triazu(self.kon, 24000), {625: {5, 6}, 624: set()})

    def test_cykl_po_upadku_odsiewu_przekazuje_oferte_w_nastepnym_cyklu(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kat = Path(t.name)
        toml = TOML.format(kat=kat).replace(f'plik = "{kat}/oferty.db"', f'plik = "{self.kat / "oferty.db"}"\ntabele = [625, 624]')
        (kat / "automat.toml").write_text(toml, encoding="utf-8")
        shutil.copy(KORZEN / "config" / "przyklad" / "systemy.toml", kat / "systemy.toml")
        (kat / "czujka.toml").write_text("", encoding="utf-8")
        (kat / "odsiew.toml").write_text("", encoding="utf-8")
        przekazane = []

        def praca(arg):
            if arg[0] == "czujka.uruchom":
                Path(arg[arg.index("--wynik-json") + 1]).write_text("[]", encoding="utf-8")
            if arg[0] == "odsiew.uruchom":
                przekazane.append(json.loads(Path(arg[arg.index("--tylko-id") + 1]).read_text(encoding="utf-8")))
                return 1 if len(przekazane) == 1 else 0  # cykl N: odsiew pada, cykl N+1: bez nowych ofert, odsiew działa
            return Pracownik()(arg)

        with mock.patch.object(cykl, "podproces", praca), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cykl.main(["--config", str(kat / "automat.toml")]), 1)
            self.assertEqual(cykl.main(["--config", str(kat / "automat.toml"), "--wymus"]), 0)
        self.assertEqual(przekazane, [{"625": [5], "624": []}] * 2)  # 625/5 wraca; 625/6 (stary) nigdy


class TestZawezenieOdsiewu(unittest.TestCase):
    def setUp(self):
        import pomoc_odsiew as po
        from odsiew import opisy, wiersze

        self.po, self.opisy, self.wiersze = po, opisy, wiersze
        self.enterContext(po.osobna_pula())
        self.kat = po.konfiguracja([
            po.wiersz(7, opis="krótko", url="https://www.pracuj.pl/praca/a,1", triaz="DO_POTWIERDZENIA", powod_odsiewu="brak opisu", pobrano="2026-08-01T10:00:00Z"),
            po.wiersz(8, opis="krótko", url="https://www.pracuj.pl/praca/b,2", pobrano="2026-08-01T10:00:00Z"),  # stary, bez triażu
            po.wiersz(9, opis="krótko", url="https://www.pracuj.pl/praca/c,3", pobrano=dzis_iso()),  # świeży, bez triażu
        ], test=self)
        wiersze.otworz(False)

    def test_tylko_id_obejmuje_wiersze_wyczyszczone_w_biegu(self):
        self.wiersze.TYLKO_ID = {625: set()}
        blok = {"@type": "JobPosting", "description": "Pełny opis oferty. " * 40}
        strona = f'<script type="application/ld+json">{json.dumps(blok)}</script>'
        with mock.patch.object(self.opisy, "pobierz_strone", return_value=strona) as pobierz, \
                mock.patch.object(self.opisy.time, "sleep"), contextlib.redirect_stdout(io.StringIO()):
            self.opisy.dociagnij_opisy(tab=625)
        pula = self.wiersze.pobierz_pule(625)
        self.assertEqual([r["Triaż"] for r in pula if r["id"] == 7], [""], "etap 0 wyczyścił triaż worka")
        self.assertEqual(sorted(r["id"] for r in self.wiersze.ogranicz(625, [r for r in pula if not r["Triaż"]])), [7, 9])
        self.assertCountEqual([c.args[0] for c in pobierz.call_args_list],
                              ["https://www.pracuj.pl/praca/a,1", "https://www.pracuj.pl/praca/c,3"])

    def test_stary_wiersz_bez_triazu_nie_jest_pobierany_przy_zawezeniu_a_bez_niego_tak(self):
        with mock.patch.object(self.opisy, "pobierz_strone", return_value=None) as pobierz, \
                mock.patch.object(self.opisy.time, "sleep"), contextlib.redirect_stdout(io.StringIO()):
            self.wiersze.TYLKO_ID = {625: set()}
            self.opisy.dociagnij_opisy(tab=625)
            self.assertCountEqual([c.args[0] for c in pobierz.call_args_list],
                                  ["https://www.pracuj.pl/praca/a,1", "https://www.pracuj.pl/praca/c,3"])
            pobierz.reset_mock()
            self.wiersze.TYLKO_ID = None  # bez zawężenia odsiew działa jak dotąd: nieudane 7 i 9 są ponawiane
            self.opisy.dociagnij_opisy(tab=625)
            self.assertCountEqual([c.args[0] for c in pobierz.call_args_list],
                                  ["https://www.pracuj.pl/praca/a,1", "https://www.pracuj.pl/praca/b,2",
                                   "https://www.pracuj.pl/praca/c,3"])


class TestPrzenosnosc(unittest.TestCase):
    def test_odsiew_ogranicz_do_wskazanych_id(self):
        from odsiew import wiersze

        pula = [{"id": 1}, {"id": 2}, {"id": 3}]  # bez `Pobrano`: poza oknem
        self.assertEqual(wiersze.ogranicz(625, pula), pula)  # bez ograniczenia pula bez zmian
        with mock.patch.object(wiersze, "TYLKO_ID", {625: {2, 3}}):
            self.assertEqual(wiersze.ogranicz(625, pula), [{"id": 2}, {"id": 3}])
            self.assertEqual(wiersze.ogranicz(624, pula), [])

    def test_bezpiecznik_bez_getloadavg_i_proc(self):
        from automat import bezpiecznik

        with mock.patch.object(bezpiecznik.os, "getloadavg", side_effect=AttributeError, create=True):
            self.assertEqual(bezpiecznik.obciazenie(), 0.0)
        self.assertIsNone(bezpiecznik.wolna_pamiec_mb(Path("/nie/ma/takiego/meminfo")))


if __name__ == "__main__":
    unittest.main()


class TestOknoGodzin(unittest.TestCase):
    """Okno oceny liczone w godzinach: 23 h w oknie 24 h tak, 25 h nie; stary klucz w dniach × 24."""

    def test_granica_godzin(self):
        from odsiew import okno

        teraz = datetime.datetime(2026, 11, 7, 12, 0, tzinfo=datetime.timezone.utc)
        self.assertTrue(okno.w_oknie("2026-11-06T13:00:00Z", 24, teraz))
        self.assertFalse(okno.w_oknie("2026-11-06T11:00:00Z", 24, teraz))
        self.assertFalse(okno.w_oknie("", 24, teraz))

    def test_klucze_konfiguracji(self):
        from odsiew import okno

        self.assertEqual(okno.okno_godzin({}), 24)
        self.assertEqual(okno.okno_godzin({"okno_nowych_h": 72}), 72)
        self.assertEqual(okno.okno_godzin({"okno_nowych_dni": 2}), 48)
        with self.assertRaises(ValueError):
            okno.okno_godzin({"okno_nowych_h": 0})
