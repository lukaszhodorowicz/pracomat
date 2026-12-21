"""Testy maszyny stanów aplikacji w stan.db: przejścia dozwolone i zabronione, dziennik, zapis biegu."""

import ast
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from automat import stan as st
from automat.stan_wysylki import Wysylki

KORZEN = Path(__file__).resolve().parents[2]


class TestPrzejscia(unittest.TestCase):
    def setUp(self):
        self.s = st.Stan(":memory:", poziom=1)
        self.addCleanup(self.s.zamknij)

    def test_brak_wpisu_to_nowa(self):
        self.assertEqual(self.s.stan_wiersza(625, 1), st.NOWA)

    def test_sciezka_pomyslna_od_nowej_do_wyslanej(self):
        for do in (
            st.WYBRANA,
            st.ZWIAD,
            st.CV_W_TOKU,
            st.CV_GOTOWE,
            st.DO_WYSYLKI,
            st.PROBA,
            st.WYSLANA,
        ):
            self.s.przejdz(625, 1, do, "wlasciciel:strona")
        self.assertEqual(self.s.stan_wiersza(625, 1), st.WYSLANA)

    def test_dozwolone_zrodla_odrzutu_i_mimo_to(self):
        self.s.przejdz(625, 1, st.POMINIETA, "automat", "limit dnia")
        self.s.przejdz(625, 1, st.WYBRANA, "wlasciciel:strona", "mimo to")  # „mimo to”
        self.s.przejdz(625, 2, st.ODRZUCONA, "wlasciciel:strona", "rola wygasła")
        self.assertEqual(self.s.stan_wiersza(625, 1), st.WYBRANA)
        self.assertEqual(self.s.stan_wiersza(625, 2), st.ODRZUCONA)

    def test_zabronione_przejscia_rzucaja_wyjatek_i_nic_nie_zmieniaja(self):
        self.s.przejdz(625, 1, st.WYBRANA, "wlasciciel:strona")
        for do in (st.CV_GOTOWE, st.DO_WYSYLKI, st.WYSLANA, st.PROBA, st.NOWA):
            with self.assertRaises(st.PrzejscieZabronione, msg=do):
                self.s.przejdz(625, 1, do, "x")
        self.assertEqual(self.s.stan_wiersza(625, 1), st.WYBRANA)

    def test_nowa_nie_przeskoczy_od_razu_do_wyslanej(self):
        with self.assertRaises(st.PrzejscieZabronione):
            self.s.przejdz(625, 9, st.WYSLANA, "automat")

    def test_stany_koncowe_nie_maja_wyjscia(self):
        for koniec in (st.ODRZUCONA, st.WYSLANA, st.WYSLANA_NIEPOTW):
            self.assertEqual(st.PRZEJSCIA[koniec], set(), koniec)
        self.s.przejdz(625, 1, st.ODRZUCONA, "wlasciciel:strona")
        with self.assertRaises(st.PrzejscieZabronione):
            self.s.przejdz(625, 1, st.WYBRANA, "wlasciciel:strona")

    def test_nieznany_stan(self):
        with self.assertRaises(st.PrzejscieZabronione):
            self.s.przejdz(625, 1, "WYMYSLONY", "x")

    def test_mozna_sprawdza_bez_zapisu(self):
        self.assertTrue(self.s.mozna(625, 1, st.WYBRANA))
        self.assertFalse(self.s.mozna(625, 1, st.WYSLANA))
        self.assertEqual(self.s.stan_wiersza(625, 1), st.NOWA)

    def test_ponowne_wyliczenie_nowej_i_pominietej_jest_dozwolone(self):
        self.s.przejdz(625, 1, st.NOWA, "automat")
        self.s.przejdz(625, 1, st.POMINIETA, "automat", "powód A")
        self.s.przejdz(625, 1, st.POMINIETA, "automat", "powód B")
        self.s.przejdz(625, 1, st.NOWA, "automat")
        self.assertEqual(self.s.stan_wiersza(625, 1), st.NOWA)


class TestDziennikIBieg(unittest.TestCase):
    def test_kazde_przejscie_zostawia_wpis_w_dzienniku(self):
        s = st.Stan(":memory:", poziom=1)
        self.addCleanup(s.zamknij)
        s.przejdz(
            625,
            5,
            st.WYBRANA,
            "wlasciciel:strona",
            "napisz CV",
            {"firma": "F", "tytul": "T", "url": "u"},
        )
        w = s.db.execute("SELECT * FROM decyzje WHERE tab=625 AND wiersz=5").fetchall()
        self.assertEqual(len(w), 1)
        self.assertEqual(
            (w[0]["z_stanu"], w[0]["do_stanu"], w[0]["zrodlo"], w[0]["poziom"]),
            (st.NOWA, st.WYBRANA, "wlasciciel:strona", 1),
        )
        a = s.aplikacje(st.WYBRANA)[0]
        self.assertEqual((a["firma"], a["tytul"], a["url"]), ("F", "T", "u"))

    def test_zapis_i_odczyt_ostatniego_biegu(self):
        s = st.Stan(":memory:", poziom=2)
        self.addCleanup(s.zamknij)
        self.assertIsNone(s.ostatni_bieg())
        s.zapisz_bieg({"kolejka": [], "liczby": {"kolejka": 0}}, bledy="")
        s.zapisz_bieg({"kolejka": [1], "liczby": {"kolejka": 1}}, bledy="błąd testowy")
        b = s.ostatni_bieg()
        self.assertEqual(b["wynik"]["kolejka"], [1])
        self.assertEqual((b["poziom"], b["bledy"]), (2, "błąd testowy"))

    def test_wziete_dzis_nie_liczy_nowych_pominietych_ani_odrzuconych(self):
        s = st.Stan(":memory:")
        self.addCleanup(s.zamknij)
        s.przejdz(625, 1, st.WYBRANA, "x")
        s.przejdz(625, 2, st.POMINIETA, "x")
        s.przejdz(625, 3, st.ODRZUCONA, "x")
        self.assertEqual(s.wziete_dzis(st.teraz()[:10]), 1)

    def test_plik_na_dysku_i_tryb_tylko_do_odczytu(self):
        with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
            plik = Path(t1) / "pod" / "stan.db"
            s = st.Stan(plik)
            s.przejdz(625, 1, st.WYBRANA, "x")
            s.zamknij()
            ro = st.Stan(plik, tylko_odczyt=True)
            self.assertEqual(ro.stan_wiersza(625, 1), st.WYBRANA)
            with self.assertRaises(sqlite3.OperationalError):
                ro.przejdz(625, 2, st.WYBRANA, "x")
            ro.zamknij()
            brak = st.Stan(Path(t2) / "nie-ma.db", tylko_odczyt=True)
            self.addCleanup(brak.zamknij)
            self.assertEqual(
                brak.stany(), {}
            )  # brak pliku: baza w pamięci, nic nie powstaje na dysku
            self.assertFalse((plik.parent.parent / "nie-ma.db").exists())


def _metody_stan_z_self_db() -> set[str]:
    """Publiczne metody `Stan` używające `self.db` wprost albo przez inną metodę `Stan` (analiza AST)."""
    sciezka = KORZEN / "automat" / "stan.py"
    drzewo = ast.parse(sciezka.read_text(encoding="utf-8"), str(sciezka))
    klasa = next(
        w for w in drzewo.body if isinstance(w, ast.ClassDef) and w.name == "Stan"
    )
    metody = {
        w.name: w for w in klasa.body if isinstance(w, ast.FunctionDef)
    }
    wprost: set[str] = set()
    wywolania: dict[str, set[str]] = {}
    for nazwa, funkcja in metody.items():
        wyw: set[str] = set()
        for wezel in ast.walk(funkcja):
            if (
                isinstance(wezel, ast.Attribute)
                and isinstance(wezel.value, ast.Name)
                and wezel.value.id == "self"
            ):
                if wezel.attr == "db":
                    wprost.add(nazwa)
                elif wezel.attr in metody:
                    wyw.add(wezel.attr)
        wywolania[nazwa] = wyw
    z_db = set(wprost)
    zmiana = True
    while zmiana:
        zmiana = False
        for nazwa, cele in wywolania.items():
            if nazwa not in z_db and (cele & z_db):
                z_db.add(nazwa)
                zmiana = True
    return {n for n in z_db if not n.startswith("_")}


class TestZamekStanu(unittest.TestCase):
    def test_kazda_publiczna_metoda_stan_z_self_db_ma_zamek(self):
        metody = _metody_stan_z_self_db()
        self.assertGreater(len(metody), 10)
        bez_zamka = sorted(
            n for n in metody if not getattr(getattr(st.Stan, n), "_pod_zamkiem", False)
        )
        self.assertEqual(
            bez_zamka,
            [],
            f"Publiczne metody Stan używające self.db bez zamka: {bez_zamka}",
        )

    def test_brak_bezposredniego_dostepu_do_db_poza_stan_py(self):
        """Żaden moduł produkcyjny w automat/ poza automat/stan.py nie dotyka `.db` wprost."""
        naruszenia = []
        katalog = KORZEN / "automat"
        for plik in sorted(katalog.rglob("*.py")):
            if plik == katalog / "stan.py":
                continue
            drzewo = ast.parse(plik.read_text(encoding="utf-8"), str(plik))
            for wezel in ast.walk(drzewo):
                if isinstance(wezel, ast.Attribute) and wezel.attr == "db":
                    naruszenia.append(f"{plik.relative_to(KORZEN)}:{wezel.lineno}")
        self.assertEqual(
            naruszenia,
            [],
            f"Bezpośrednie użycie `.db` poza automat/stan.py: {naruszenia}",
        )

    def test_metody_stan_i_polaczenie_uzywaja_jednego_zamka(self):
        s = st.Stan(":memory:")
        self.addCleanup(s.zamknij)
        self.assertTrue(hasattr(s, "_zamek"), "Stan nie ma wspólnego zamka _zamek")

        for nazwa, praca in (
            ("stan_wiersza", lambda: s.stan_wiersza(625, 1)),
            ("db.execute", lambda: s.db.execute("SELECT 1").fetchone()),
            ("w_zamku", lambda: s.w_zamku(lambda db: db.execute("SELECT 1").fetchone())),
            ("wysylki.ostatnie", lambda: Wysylki(s).ostatnie(625, 1)),
        ):
            ruszyl = threading.Event()
            skonczyl = threading.Event()
            blad = []

            def watek(fn=praca, r=ruszyl, k=skonczyl, b=blad):
                r.set()
                try:
                    fn()
                except BaseException as e:  # noqa: BLE001
                    b.append(e)
                finally:
                    k.set()

            with s._zamek:
                t = threading.Thread(target=watek)
                t.start()
                self.assertTrue(ruszyl.wait(2.0), nazwa)
                self.assertFalse(
                    skonczyl.wait(0.05),
                    f"{nazwa} wykonało się mimo trzymanego s._zamek",
                )
            self.assertTrue(skonczyl.wait(2.0), nazwa)
            t.join(2.0)
            self.assertEqual(blad, [], f"{nazwa}: {blad}")

    def test_rownolegle_watki_na_wspolnym_stanie_bez_bledu_sqlite(self):
        s = st.Stan(":memory:")
        self.addCleanup(s.zamknij)
        w = Wysylki(s)
        bledy = []
        start = threading.Barrier(6)

        def pracownik(nr: int):
            start.wait()
            try:
                for i in range(40):
                    wiersz = nr * 100 + i
                    s.przejdz(625, wiersz, st.WYBRANA, "test", f"p{i}")
                    s.stan_wiersza(625, wiersz)
                    s.aplikacja(625, wiersz)
                    w.ostatnie(625, wiersz)
                    s.db.execute("SELECT COUNT(*) FROM aplikacje").fetchone()
            except BaseException as e:  # noqa: BLE001
                bledy.append(e)

        watki = [threading.Thread(target=pracownik, args=(i,)) for i in range(6)]
        for t in watki:
            t.start()
        for t in watki:
            t.join(15.0)
        self.assertEqual(bledy, [])


if __name__ == "__main__":
    unittest.main()
