"""Testy całego biegu czujki na prawdziwym magazynie SQLite (plik tymczasowy) i atrapie HTTP: na sucho, zapis, drugi bieg bez nowych, błędy."""

import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atrapy import TERAZ, AtrapaHttp, fx, fxj
from czujka import powiadomienie, uruchom
from czujka.http import Blokada
from czujka.oferta import Wynik, oferta
from czujka.zrodla import himalayas, jobicy, linkedin, pracuj

WLACZONE = ("pracuj", "himalayas", "jobicy")


def toml(katalog: Path, wlaczone=WLACZONE, extra="") -> Path:
    from czujka.konfiguracja import DOMYSLNE

    p = katalog / "czujka.toml"
    sekcje = "".join(f"[portale.{n}]\nwlaczony = {str(n in wlaczone).lower()}\n" + ('frazy = ["księgowa"]\n' if n == "pracuj" else "") for n in DOMYSLNE if n != "linkedin")
    linkedin_sekcja = (
        '[portale.linkedin]\nwlaczony = true\nkolejnosc = ["g"]\nzapytan_naraz = 1\n[portale.linkedin.grupy]\ng = ["AI Consultant"]\n'
        if "linkedin" in wlaczone
        else "[portale.linkedin]\nwlaczony = false\n"
    )
    p.write_text(
        f'[magazyn]\nplik = "{katalog}/oferty.db"\n[stan]\nplik = "{katalog}/stan.json"\n'
        f'[powiadomienie]\nplik = "{katalog}/powiadomienia.txt"\n[agregatory]\nokno_h = 24000\nfrazy = ["automation"]\n'
        f"{linkedin_sekcja}{sekcje}{extra}",
        encoding="utf-8",
    )
    return p


def himalayas_swieza(tytul="AI Automation Manager", firma="Acme", guid="g1"):
    """Świeża oferta w kształcie API Himalayas, która przechodzi wspólny filtr agregatorów."""
    return {"jobs": [{"title": tytul, "companyName": firma, "locationRestrictions": [], "seniority": ["Senior"], "employmentType": "Full Time",
                      "minSalary": None, "maxSalary": None, "salaryPeriod": "annual", "description": "automation workflow gpt prompt",
                      "categories": ["AI"], "parentCategories": ["Marketing"], "pubDate": "1793966400", "applicationLink": f"https://h.test/{guid}", "guid": guid}]}


def jobicy_swieza(tytul="Marketing Operations Lead", firma="Beta", jid="7"):
    return {"jobs": [{"id": jid, "url": f"https://jobicy.test/{jid}", "jobTitle": tytul, "companyName": firma, "jobGeo": "Worldwide", "jobLevel": "Senior",
                      "jobType": "Full-Time", "jobIndustry": ["Marketing"], "pubDate": "2026-11-06T12:00:00+00:00", "jobDescription": "automation hubspot crm"}]}


def http_portali(**nadpisz):
    trasy = {
        "pracuj": (pracuj.API, lambda u, p, d: fxj("pracuj.json") if p["pn"] == 1 else {"groupedOffers": []}),
        "himalayas": (himalayas.URL, himalayas_swieza()),
        "jobicy": (jobicy.URL, jobicy_swieza()),
        "linkedin_lista": (linkedin.BAZA_LISTING, lambda u, p, d: fx("li-listing.html") if p.get("start") == 0 else ""),
        "linkedin_oferta": (linkedin.BAZA_OFERTA, fx("li-oferta.html")),
    }
    trasy.update(nadpisz)
    return AtrapaHttp(list(trasy.values()))


def bieg(*argv, http=None):
    wyjscie, bledy = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(wyjscie), contextlib.redirect_stderr(bledy):
        kod = uruchom.main(list(argv), teraz=TERAZ, http=http or http_portali())
    return kod, wyjscie.getvalue(), bledy.getvalue()


def wiersze(katalog: Path) -> list:
    db = sqlite3.connect(katalog / "oferty.db")
    return db.execute("select tab, job_id, url, tytul, zrodlo, status_aplikacji, pobrano from oferty order by tab, id").fetchall()


class TestUruchom(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.k = Path(self._t.name)
        self.addCleanup(self._t.cleanup)

    def test_na_sucho_wypisuje_per_portal_i_niczego_nie_zapisuje(self):
        # magazyn z importu (plik istnieje, ale pusty): czujka widzi wszystkie oferty jako nowe, ale nic nie dopisuje
        from automat.magazyn_sqlite import MagazynSqlite
        from types import SimpleNamespace

        MagazynSqlite(SimpleNamespace(dane={"sqlite": {"plik": str(self.k / "oferty.db")}}, tabele=[625, 624])).wstaw(625, [{"id": 1, "job_id": "stare_1", "tytul": "Stara"}], zachowaj_id=True)
        kod, wy, _ = bieg("--config", str(toml(self.k)), "--na-sucho")
        self.assertEqual(kod, 0)
        self.assertRegex(wy, r"pracuj\s+pobrane=\s*3 po_filtrach=\s*1 nowe=\s*1")
        self.assertRegex(wy, r"himalayas\s+pobrane=\s*1 po_filtrach=\s*1 nowe=\s*1")
        self.assertIn("RAZEM nowych:", wy)
        self.assertEqual(len(wiersze(self.k)), 1)  # tylko ten z przygotowania
        self.assertFalse((self.k / "stan.json").exists())
        self.assertFalse((self.k / "powiadomienia.txt").exists())

    def test_na_sucho_bez_pliku_magazynu_traktuje_go_jako_pusty_i_go_nie_zaklada(self):
        kod, wy, _ = bieg("--config", str(toml(self.k)), "--na-sucho")
        self.assertEqual(kod, 0)
        self.assertIn("brak pliku magazynu", wy)
        self.assertFalse((self.k / "oferty.db").exists())

    def test_zapis_do_wlasciwych_tabel_z_zrodlem_i_pustym_statusem(self):
        kod, wy, _ = bieg("--config", str(toml(self.k)))
        self.assertEqual(kod, 0)
        w = wiersze(self.k)
        tabele = {tab for tab, *_ in w}
        self.assertEqual(tabele, {624, 625})
        pracuj_wiersz = next(r for r in w if r[0] == 624)
        self.assertEqual((pracuj_wiersz[1], pracuj_wiersz[3], pracuj_wiersz[4], pracuj_wiersz[5]), ("", "Senior Rekruter IT", "czujka:pracuj", ""))
        self.assertTrue(all(r[4].startswith("czujka:") and r[5] == "" and r[6] for r in w))
        self.assertTrue(any(r[1].startswith("himalayas_") for r in w))
        self.assertTrue((self.k / "stan.json").exists())

    def test_drugi_bieg_zaraz_po_pierwszym_daje_nowych_zero(self):
        c = str(toml(self.k))
        bieg("--config", c)
        ile = len(wiersze(self.k))
        kod, wy, _ = bieg("--config", c, "--wynik-json", str(self.k / "w.json"))
        self.assertEqual(kod, 0)
        self.assertIn("RAZEM nowych: 0", wy)
        self.assertEqual(len(wiersze(self.k)), ile)
        self.assertEqual(json.loads((self.k / "w.json").read_text()), [])

    def test_znane_oferty_z_magazynu_sa_pomijane(self):
        c = str(toml(self.k, wlaczone=("pracuj",)))
        bieg("--config", c)
        self.assertEqual(len(wiersze(self.k)), 1)
        # ten sam bieg na magazynie, który zna adres: nic nowego (klucz pracuj.pl = adres)
        kod, wy, _ = bieg("--config", c, "--na-sucho")
        self.assertIn("nowe=  0", wy)

    def test_wynik_json_ma_klucze_do_porownania(self):
        bieg("--config", str(toml(self.k, wlaczone=("pracuj",))), "--wynik-json", str(self.k / "w.json"))
        wynik = json.loads((self.k / "w.json").read_text())
        self.assertEqual(len(wynik), 1)
        self.assertEqual(set(wynik[0]), {"portal", "klucz", "tytul", "firma", "url", "posted"})
        self.assertEqual(wynik[0]["klucz"], wynik[0]["url"])  # pracuj.pl: kluczem jest adres

    def test_wspolny_filtr_dedup_miedzy_agregatorami_w_jednym_biegu(self):
        # ta sama rola z dwóch agregatorów: zostaje pierwsza z kolejności z konfiguracji
        http = http_portali(jobicy=(jobicy.URL, jobicy_swieza(tytul="AI Automation Manager", firma="Acme", jid="1")))
        kod, wy, _ = bieg("--config", str(toml(self.k, wlaczone=("himalayas", "jobicy"))), "--na-sucho", http=http)
        self.assertRegex(wy, r"jobicy\s+pobrane=\s*1 po_filtrach=\s*0 nowe=\s*0")
        self.assertIn("duplikat tytuł+firma=1", wy)

    def test_wlasna_kolejnosc_zrodel_zmienia_zwyciezce_deduplikacji(self):
        plik = toml(self.k, wlaczone=("himalayas", "jobicy"))
        plik.write_text(plik.read_text().replace("[agregatory]\n", '[agregatory]\nkolejnosc_zrodel = ["jobicy"]\n'))
        http = http_portali(jobicy=(jobicy.URL, jobicy_swieza(tytul="AI Automation Manager", firma="Acme", jid="1")))
        kod, wy, _ = bieg("--config", str(plik), "--na-sucho", http=http)
        self.assertEqual(kod, 0)
        self.assertRegex(wy, r"himalayas\s+pobrane=\s*1 po_filtrach=\s*0 nowe=\s*0")
        self.assertRegex(wy, r"jobicy\s+pobrane=\s*1 po_filtrach=\s*1 nowe=\s*1")

    def test_czujka_pomija_wycofany_limit_opisu_konta(self):
        plik = toml(self.k, wlaczone=("himalayas",))
        (self.k / "odsiew.toml").write_text("[progi]\nlimit_zapisanego_opisu = 10\n", encoding="utf-8")
        kod, _, _ = bieg("--config", str(plik))
        self.assertEqual(kod, 0)
        with sqlite3.connect(self.k / "oferty.db") as db:
            opis, = db.execute("SELECT opis FROM oferty").fetchone()
        self.assertTrue(opis.startswith("automation"))
        self.assertGreater(len(opis), 10)

    def test_blokada_jednego_portalu_nie_zatrzymuje_reszty_i_daje_kod_2(self):
        http = http_portali(pracuj=(pracuj.API, Blokada("x")))
        kod, wy, _ = bieg("--config", str(toml(self.k)), http=http)
        self.assertEqual(kod, 2)
        self.assertIn("PRZERWANY", wy)
        self.assertTrue(any(r[0] == 625 for r in wiersze(self.k)))  # agregatory zapisane mimo blokady pracuj.pl

    def test_blad_kodu_w_portalu_jest_izolowany(self):
        with mock.patch("czujka.zrodla.himalayas.zbierz", side_effect=ZeroDivisionError("bum")):
            from czujka.zrodla import PORTALE

            PORTALE["himalayas"] = __import__("czujka.zrodla.himalayas", fromlist=["x"])
            kod, wy, _ = bieg("--config", str(toml(self.k, wlaczone=("pracuj", "himalayas"))))
        self.assertEqual(kod, 2)
        self.assertIn("ZeroDivisionError", wy)
        self.assertTrue(any(r[0] == 624 for r in wiersze(self.k)))

    def test_bezpiecznik_parsera_nic_nie_zapisuje_i_daje_kod_3_oraz_alarm(self):
        http = http_portali(linkedin_oferta=(linkedin.BAZA_OFERTA, "<html>pusto</html>"))
        kod, wy, bl = bieg("--config", str(toml(self.k, wlaczone=("linkedin",))), http=http)
        self.assertEqual(kod, 3)
        self.assertIn("parser pękł", bl)
        self.assertFalse((self.k / "oferty.db").exists() and wiersze(self.k))
        self.assertIn("parser pękł", (self.k / "powiadomienia.txt").read_text())

    def test_linkedin_trafia_do_tabeli_625_ze_stanem(self):
        kod, wy, _ = bieg("--config", str(toml(self.k, wlaczone=("linkedin",))))
        self.assertEqual(kod, 0)
        w = wiersze(self.k)
        self.assertEqual({r[0] for r in w}, {625})
        self.assertEqual(len(w), 8)
        stan = json.loads((self.k / "stan.json").read_text())
        self.assertEqual(stan["linkedin"]["grupy"]["g"]["ostatni_sukces"], "2026-11-06T14:00:00+00:00")

    def test_zly_portal_w_argumencie_i_blad_konfiguracji_to_kod_1(self):
        kod, _, bl = bieg("--config", str(toml(self.k)), "--portal", "nieistniejacy")
        self.assertEqual(kod, 1)
        self.assertIn("wyłączony albo nieznany", bl)
        kod, _, bl = bieg("--config", str(self.k / "brak.toml"))
        self.assertEqual(kod, 1)

    def test_filtr_portalu_z_argumentu(self):
        kod, wy, _ = bieg("--config", str(toml(self.k)), "--na-sucho", "--portal", "pracuj")
        self.assertIn("pracuj", wy)
        self.assertNotIn("himalayas", wy)


class TestPowiadomienie(unittest.TestCase):
    def wynik(self):
        w = Wynik("pracuj", oferty=[oferta("pracuj", tytul="A", firma="F", url="https://x/1")], pobrane=3)
        w.nowe = list(w.oferty)
        return [w]

    def test_raport_ma_liczby_per_portal_i_liste_ofert(self):
        t = powiadomienie.raport_biegu(self.wynik(), False)
        self.assertIn("nowych ofert 1", t)
        self.assertIn("pracuj: pobrane 3, po filtrach 1, nowe 1 [ok]", t)
        self.assertIn("• A — F [pracuj]", t)
        self.assertIn("(na sucho)", powiadomienie.raport_biegu(self.wynik(), True))

    def test_raport_skraca_liste_ofert(self):
        w = Wynik("p")
        w.nowe = [oferta("p", tytul=f"T{i}", firma="F", url=f"https://x/{i}") for i in range(30)]
        self.assertIn("…i 5 dalszych.", powiadomienie.raport_biegu([w], False, max_ofert=25))

    def test_zapis_do_pliku_i_awaria_webhooka_nie_psuje_biegu(self):
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "p.txt"
            with mock.patch("urllib.request.urlopen", side_effect=OSError("brak sieci")), contextlib.redirect_stderr(io.StringIO()) as bl:
                powiadomienie.wyslij({"plik": str(plik), "webhook_url": "https://hook.test/x"}, "treść")
            self.assertEqual(plik.read_text(), "treść\n\n")
            self.assertIn("webhook padł", bl.getvalue())

    def test_webhook_dostaje_json_z_tekstem(self):
        with mock.patch("urllib.request.urlopen") as o:
            powiadomienie.wyslij({"webhook_url": "https://hook.test/x"}, "cześć")
        zapytanie = o.call_args[0][0]
        self.assertEqual(json.loads(zapytanie.data), {"text": "cześć"})


if __name__ == "__main__":
    unittest.main()
