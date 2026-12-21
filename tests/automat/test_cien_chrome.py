"""Pola w shadow DOM (SmartRecruiters) na prawdziwym Chrome bez okna: `SPIS` je widzi, `ustaw`, `wybierz`, `zaznacz`, `plik` trafiają w nie.

Chrome startuje przez istniejący sterownik (`Chrome.uruchom`) z flagą `--headless=new`, w próbnym profilu i na lokalnym
formularzu `fixtures/formularz-cien.html` (serwer HTTP na 127.0.0.1). Brak Chrome w systemie to pominięcie testu, nie błąd.
Zwykłe pola poza cieniem nadal działają, a ich kolejność w spisie zostaje (pola z cieni dochodzą na końcu).
"""

import base64
import functools
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

import pomoc  # noqa: F401 — ścieżka repozytorium
from automat import chrome_start as cs
from automat import safari_js as sj
from automat.chrome import Chrome

KATALOG = Path(__file__).parent / "fixtures"
SCIEZKI = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)
PDF = b"%PDF-1.4\n% proba cienia\n%%EOF\n"


def znajdz_chrome() -> str:
    """Ścieżka do Chrome/Chromium albo pusty tekst."""
    for s in SCIEZKI:
        if Path(s).is_file():
            return s
    for nazwa in ("google-chrome", "chromium", "chromium-browser"):
        if shutil.which(nazwa):
            return shutil.which(nazwa)
    return ""


def bez_okna(polecenie, **kw):
    """`start` dla `Chrome.uruchom`: to samo polecenie z flagą bez okna i krótkim TMPDIR w profilu, żeby Chrome nie śmiecił w /tmp."""
    profil = next((a.split("=", 1)[1] for a in polecenie if a.startswith("--user-data-dir=")), "")
    if profil:
        tmp = Path(profil) / "t"
        tmp.mkdir(parents=True, exist_ok=True)
        env = cs.bezpieczne_env_chrome({**(kw.get("env") or os.environ), "TMPDIR": str(tmp)})
        kw = {**kw, "env": env}
    return subprocess.Popen([*polecenie[:-1], "--headless=new", polecenie[-1]], **kw)


class Ciche(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@unittest.skipUnless(znajdz_chrome(), "brak Chrome/Chromium w systemie")
class TestCien(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.serwer = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Ciche, directory=str(KATALOG))
        )
        threading.Thread(target=cls.serwer.serve_forever, daemon=True).start()
        cls.profil = tempfile.mkdtemp(prefix="cp-", dir=cs.baza_tmp_chrome())
        cls.addClassCleanup(shutil.rmtree, cls.profil, ignore_errors=True)
        cls.chrome = None
        try:
            cls.chrome = Chrome.uruchom(
                {"program": znajdz_chrome(), "profil": cls.profil, "bez_piaskownicy": os.geteuid() == 0},
                start=bez_okna,
            )
            cls.chrome.otworz(f"http://127.0.0.1:{cls.serwer.server_address[1]}/formularz-cien.html")
            for _ in range(50):
                if not cls.chrome.czy_laduje():
                    break
                time.sleep(0.2)
        except BaseException:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "chrome", None) is not None:
            cls.chrome.sprzatnij()
            cls.chrome = None
        cls.serwer.shutdown()
        cls.serwer.server_close()
        shutil.rmtree(cls.profil, ignore_errors=True)

    def spis(self) -> dict:
        return {p["nazwa"]: p for p in self.chrome.js(sj.SPIS)["pola"]}

    def odczyt(self, wyrazenie: str):
        """Stan pola czytany prosto z cienia, niezależnie od skryptów pod testem."""
        return self.chrome.js(
            "(function(){ const g = document.getElementById('gospodarz').shadowRoot;"
            " const w = " + wyrazenie + "; return JSON.stringify({w: w}); })()"
        )["w"]

    def test_spis_widzi_pola_z_cienia_i_zwykle_zostaje_pierwsze(self):
        spis = self.chrome.js(sj.SPIS)
        nazwy = [p["nazwa"] for p in spis["pola"]]
        print("SPIS pól:", json.dumps([(p["nazwa"], p["typ"]) for p in spis["pola"]], ensure_ascii=False))
        self.assertEqual(nazwy, ["zwykle", "imie", "kraj", "zgoda", "cv", "wiadomosc"])
        self.assertEqual(len(set(p["sel"] for p in spis["pola"])), 6)
        self.assertEqual({p["nazwa"]: p["typ"] for p in spis["pola"]}["wiadomosc"], "textarea")
        self.assertIn("Imię i nazwisko", self.spis()["imie"]["etykieta"])  # etykieta `for` z cienia
        self.assertTrue(self.spis()["imie"]["wymagane"])
        self.assertIn("Dalej", [b["tekst"] for b in spis["przyciski"]])

    def test_ustaw_wybierz_zaznacz_i_klik_trafiaja_w_pola_z_cienia(self):
        p = self.spis()
        w = self.chrome.js(sj.ustaw(p["imie"]["sel"], "Anna Przykładowa"))
        self.assertTrue(w["ok"])
        self.assertEqual(self.odczyt("g.querySelector('[name=imie]').value"), "Anna Przykładowa")
        w = self.chrome.js(sj.ustaw(p["wiadomosc"]["sel"], "Z cienia w cieniu"))  # cień zagnieżdżony
        self.assertTrue(w["ok"])
        self.assertEqual(
            self.odczyt("g.getElementById('wnetrze').shadowRoot.querySelector('textarea').value"), "Z cienia w cieniu"
        )
        self.assertTrue(self.chrome.js(sj.wybierz(p["kraj"]["sel"], "Polska"))["ok"])
        self.assertEqual(self.odczyt("g.querySelector('select').value"), "pl")
        self.assertTrue(self.chrome.js(sj.zaznacz(p["zgoda"]["sel"], True))["ok"])
        self.assertTrue(self.odczyt("g.querySelector('[name=zgoda]').checked"))
        self.assertTrue(self.chrome.js(sj.klik(next(b["sel"] for b in self.chrome.js(sj.SPIS)["przyciski"] if b["tekst"] == "Dalej")))["ok"])

    def test_plik_podpina_plik_w_polu_z_cienia(self):
        sel = self.spis()["cv"]["sel"]
        w = self.chrome.js(sj.plik(sel, base64.b64encode(PDF).decode(), "CV-proba.pdf"))
        self.assertTrue(w["ok"])
        self.assertEqual(w["pliki"], [{"nazwa": "CV-proba.pdf", "rozmiar": len(PDF)}])
        self.assertEqual(
            self.odczyt("[...g.querySelector('[name=cv]').files].map(f => [f.name, f.size])"), [["CV-proba.pdf", len(PDF)]]
        )
        self.assertEqual(self.spis()["cv"]["pliki"], [{"nazwa": "CV-proba.pdf", "rozmiar": len(PDF)}])

    def test_zwykle_pole_poza_cieniem_dziala_jak_dawniej(self):
        sel = self.spis()["zwykle"]["sel"]
        self.assertTrue(self.chrome.js(sj.ustaw(sel, "zwykła wartość"))["ok"])
        self.assertEqual(
            self.chrome.js("JSON.stringify({w: document.querySelector('[name=zwykle]').value})")["w"], "zwykła wartość"
        )
        self.assertFalse(self.chrome.js(sj.ustaw('[data-cvm="p999"]', "x"))["ok"])  # brakujący element nadal daje ok: false


@unittest.skipUnless(znajdz_chrome(), "brak Chrome/Chromium w systemie")
class TestLadowanieWolnejStronyWChrome(unittest.TestCase):
    """`Chrome.czy_laduje` po `otworz` czeka, aż wolna strona zastąpi początkowe `about:blank`."""

    def test_czy_laduje_czeka_na_wolny_serwer_zanim_pusci_odczyt_dom(self):
        pusc = threading.Event()
        weszlo = threading.Event()

        class Zatrzymane(Ciche):
            def do_GET(self):
                weszlo.set()
                pusc.wait(timeout=5)
                super().do_GET()

        serwer = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Zatrzymane, directory=str(KATALOG))
        )
        threading.Thread(target=serwer.serve_forever, daemon=True).start()
        profil = tempfile.mkdtemp(prefix="cw-", dir=cs.baza_tmp_chrome())
        self.addCleanup(shutil.rmtree, profil, ignore_errors=True)
        chrome = None
        try:
            chrome = Chrome.uruchom(
                {"program": znajdz_chrome(), "profil": profil, "bez_piaskownicy": os.geteuid() == 0},
                start=bez_okna,
            )
            url = f"http://127.0.0.1:{serwer.server_address[1]}/formularz-cien.html"
            chrome.otworz(url)
            self.assertTrue(weszlo.wait(timeout=5))
            self.assertTrue(chrome.czy_laduje())
            pusc.set()
            for _ in range(50):
                if not chrome.czy_laduje():
                    break
                time.sleep(0.1)
            self.assertEqual(chrome.adres(), url)
            nazwy = [p["nazwa"] for p in chrome.js(sj.SPIS)["pola"]]
            self.assertIn("cv", nazwy)
        finally:
            pusc.set()
            if chrome is not None:
                chrome.sprzatnij()
            serwer.shutdown()
            serwer.server_close()
            shutil.rmtree(profil, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
