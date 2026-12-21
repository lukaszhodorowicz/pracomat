"""Logowanie kodem z przeglądarki przez prawdziwy panel i atrapę Codexa."""

import http.client
import json
import os
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

import pytest

import pomoc
import pomoc_agent_ai as pa
import test_strona_ustawienia as tsu

from automat.konfiguracja import modele_plik

import model_koszty
import model_ustawienia

ATRAPA = r"""
import base64
import json
import os
import subprocess
import sys
import time
from pathlib import Path

kat = Path(os.environ["CODEX_HOME"])
auth = kat / "auth.json"
if sys.argv[1:] == ["logout"]:
    auth.unlink()
elif sys.argv[1:3] == ["login", "status"]:
    sys.exit(0 if auth.is_file() else 1)
elif sys.argv[1:3] == ["login", "--device-auth"]:
    with (kat / "proby").open("a") as f:
        f.write("start\n")
    tryb = os.environ.get("ATRAPA_LOGOWANIE", "ok")
    if tryb == "odmowa":
        sys.exit("Error logging in: device code request failed with status 403 Forbidden")
    print("   \x1b[94mhttps://auth.openai.com/codex/device\x1b[0m\n\n"
          "2. Enter this one-time code (expires in 15 minutes)\n"
          "   \x1b[94mDEMO-12345\x1b[0m", flush=True)
    for _ in range(500):
        if (kat / "zakoncz").exists():
            break
        time.sleep(0.02)
    else:
        sys.exit("przerwano")
    if tryb == "wygaslo":
        sys.exit("Error logging in: device auth timed out after 15 minutes")
    if tryb == "przerwano":
        sys.exit(130)
    dane = base64.urlsafe_b64encode(b'{"email":"demo@example.com"}').decode().rstrip("=")
    auth.write_text(json.dumps({"tokens": {"id_token": f"a.{dane}.c"}}))
elif sys.argv[1] == "exec":
    assert auth.is_file()
    ustawienie = next(a for a in sys.argv if a.startswith("mcp_servers.cv_match_narzedzia.args="))
    skrypt, polityka = json.loads(ustawienie.split("=", 1)[1])
    odczyt = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
              "params": {"name": "read", "arguments": {"sciezka": "proba-mcp.txt"}}}
    odpowiedz = subprocess.run([sys.executable, skrypt, polityka],
        input=json.dumps(odczyt) + "\n", text=True, capture_output=True, check=True)
    wynik = json.loads(odpowiedz.stdout)["result"]
    assert not wynik["isError"]
    opakowany = wynik["content"][0]["text"]
    tekst = opakowany.split("\n---\n", 1)[1].split("\n<<<KONIEC_OBCEJ_TRESCI", 1)[0]
    print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": tekst}}))
else:
    sys.exit(2)
"""


class TestLogowanieCodex(tsu.Podstawa):
    def setUp(self):
        super().setUp()
        program = self.dir / "codex"
        program.write_text(f"#!{sys.executable}\n{ATRAPA}", encoding="utf-8")
        program.chmod(0o700)
        self.home = self.dir / "logowanie-codex"
        os.environ.update(CODEX_BIN=str(program), CV_MATCH_CODEX_HOME=str(self.home))
        pa.ustaw_modele(self.dir, dostawca="chatgpt")
        self.znacznik = self.formularz("modele")["znacznik"][-1]

    def akcja(self, akcja):
        kod, _, naglowki = self.post(
            "ustawienia/modele", {"znacznik": self.znacznik, "chatgpt_codex": akcja}
        )
        self.assertEqual(kod, 303)
        return naglowki["Location"]

    def fragment(self, dalej, tekst):
        for _ in range(100):
            kod, tresc, _ = self.get("fragment/chatgpt-codex")
            self.assertEqual(kod, 200)
            wynik = json.loads(tresc)
            if wynik["dalej"] == dalej and tekst in wynik["html"]:
                return wynik["html"]
            time.sleep(0.03)
        self.fail(wynik)

    def test_logowanie_w_panelu_uruchamia_jeden_proces_i_dziala_w_bramie(self):
        self.assertIn("Zaloguj się kontem ChatGPT", self.get("ustawienia/modele")[1])
        with ThreadPoolExecutor(2) as pula:
            adresy = list(pula.map(self.akcja, ["zaloguj", "zaloguj"]))
        self.assertEqual(adresy[0], adresy[1])
        html = self.fragment(True, "DEMO-12345")
        self.assertIn('href="https://auth.openai.com/codex/device" target="_blank"', html)
        self.assertIn('data-odswiez="fragment/chatgpt-codex"', self.get("ustawienia/modele")[1])
        self.assertEqual((self.home / "proby").read_text().splitlines(), ["start"])
        (self.home / "zakoncz").touch()
        html = self.fragment(False, "Zalogowano: demo@example.com")
        self.assertIn("Wyloguj", html)
        self.akcja("zaloguj")  # Spóźnione żądanie z drugiej karty już po potwierdzeniu.
        self.assertEqual((self.home / "proby").read_text().splitlines(), ["start"])
        self.assertNotIn("DEMO-12345", html)
        with (
            mock.patch.dict(model_ustawienia.USTAWIENIA),
            mock.patch.dict(model_koszty.UZYCIE),
            mock.patch.dict(model_koszty.RODZAJE, clear=True),
        ):
            wynik = pa.modul().sprawdz_polaczenie(self.kon)
        self.assertEqual(wynik.stan, "dziala", wynik.zdanie)
        self.akcja("wyloguj")
        self.assertFalse((self.home / "auth.json").exists())
        self.assertIn("Zaloguj się kontem ChatGPT", self.get("ustawienia/modele")[1])

    def test_wylogowanie_bez_poprzedniego_dostawcy_wybiera_claude(self):
        self.home.mkdir(exist_ok=True)
        (self.home / "auth.json").touch()
        self.akcja("wyloguj")
        self.assertEqual(modele_plik.wczytaj(self.plik("modele.toml"))["dostawca"], "claude-cli")
        self.assertIn("Wylogowano. Automat pracuje teraz na: Abonament Claude", self.get("ustawienia/modele")[1])

    def test_wylogowanie_przywraca_dostawce_i_model_sprzed_przelaczenia(self):
        pa.ustaw_modele(self.dir, dostawca="api", klucz="env:PROBA_API", model="claude-sonnet-4-6", nadpisz_cv=True)
        plik = self.plik("modele.toml")
        plik.write_text(plik.read_text().replace('dostawca = "api"', 'dostawca = "api"  # komentarz dostawcy'))
        self.home.mkdir(exist_ok=True)
        (self.home / "auth.json").touch()
        pola = self.formularz("modele")
        pola["model.dostawca"] = ["chatgpt"]
        self.assertEqual(self.post("ustawienia/modele", pola)[0], 303)
        self.assertEqual(modele_plik.wczytaj(self.plik("modele.toml"))["dostawca"], "chatgpt")
        self.akcja("wyloguj")
        tekst = plik.read_text()
        dane = tomllib.loads(tekst)
        self.assertEqual(dane["model"]["dostawca"], "api")
        self.assertEqual(dane["model"]["model"], "claude-sonnet-4-6")
        self.assertEqual(dane["nadpisania"]["cv"], "claude-opus-5-5")
        self.assertIn('dostawca = "api"  # komentarz dostawcy', tekst)
        self.assertIn("Wylogowano. Automat pracuje teraz na: Klucz API Anthropic", self.get("ustawienia/modele")[1])
        self.assertNotIn("Konto ChatGPT jest wylogowane", self.get("")[1])

    def test_panel_odmawia_wyboru_chatgpt_bez_logowania(self):
        pa.ustaw_modele(self.dir, dostawca="claude-cli")
        pola = self.formularz("modele")
        pola["model.dostawca"] = ["chatgpt"]
        plik = self.plik("modele.toml")
        przed = plik.read_bytes()
        kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 400)
        self.assertIn("Najpierw zaloguj się kontem ChatGPT", html)
        self.assertEqual(plik.read_bytes(), przed)

    def test_dzis_pokazuje_jedna_sprawe_blokujaca_z_linkami(self):
        kod, html, _ = self.get("")
        self.assertEqual(kod, 200)
        self.assertEqual(html.count("Konto ChatGPT jest wylogowane"), 1)
        self.assertIn('href="ustawienia/modele#chatgpt-codex"', html)
        self.assertRegex(html, r'href="ustawienia/modele">(?:<svg[^>]*>.*?</svg>)?Wybierz innego dostawcę</a>')

    def test_wygasniecie_i_przerwanie_pozwalaja_ponowic(self):
        for tryb, tekst in (("wygaslo", "Kod logowania wygasł"), ("przerwano", "Logowanie przerwano")):
            with self.subTest(tryb=tryb):
                os.environ["ATRAPA_LOGOWANIE"] = tryb
                self.akcja("zaloguj")
                self.fragment(True, "DEMO-12345")
                (self.home / "zakoncz").touch()
                self.assertIn("Spróbuj jeszcze raz", self.fragment(False, tekst))
                (self.home / "zakoncz").unlink()

    def test_odmowa_openai_wskazuje_ustawienia_bezpieczenstwa(self):
        os.environ["ATRAPA_LOGOWANIE"] = "odmowa"
        self.akcja("zaloguj")
        html = self.fragment(False, "ChatGPT → Ustawienia → Bezpieczeństwo")
        self.assertIn("https://chatgpt.com/#settings/Security", html)
        self.assertIn("Spróbuj jeszcze raz", html)

    def test_serwerowa_strona_odsyla_do_logowania_kodem(self):
        kod, html, _ = self.get("ustawienia/modele")
        self.assertEqual(kod, 200)
        for tekst in ("python3 -m automat.chatgpt_plan_logowanie", "codex login", 'type="file"'):
            self.assertNotIn(tekst, html)
        self.assertIn('id="chatgpt-codex"', html)

    def test_strona_modele_zachowuje_logowanie_i_dostawcow_makiety(self):
        kod, html, _ = self.get("ustawienia/modele")
        self.assertEqual(kod, 200)
        self.assertEqual([k["id"] for k in pa.kafelki(html)], ["api", "openai", "ollama", "claude-cli", "chatgpt"])
        self.assertEqual(html.count('name="model.dostawca"'), 5)
        self.assertNotIn("Konto ChatGPT (logowanie w panelu)", html)

    def test_migracja_dostawcy_w_pliku_i_panelu(self):
        pa.ustaw_modele(self.dir, dostawca="chatgpt-plan")
        self.assertEqual(modele_plik.wczytaj(self.dir / "modele.toml")["dostawca"], "chatgpt")
        kod, html, _ = self.get("ustawienia/modele")
        self.assertEqual(kod, 200)
        self.assertIn("Zmieniono dostawcę na Konto ChatGPT", html)
        self.assertEqual(pa.kafelek(html, "chatgpt")["atrybuty"]["data-wybrany"], "tak")

    def test_panel_odrzuca_dawny_upload_logowania_multipart(self):
        granica = "cvMatchTestBoundary"
        cialo = (
            f"--{granica}\r\n"
            f'Content-Disposition: form-data; name="znacznik"\r\n\r\n{self.znacznik}\r\n'
            f"--{granica}\r\n"
            'Content-Disposition: form-data; name="chatgpt_plan"\r\n\r\nwgraj\r\n'
            f"--{granica}\r\n"
            'Content-Disposition: form-data; name="chatgpt_plan_plik"; filename="logowanie.json"\r\n'
            'Content-Type: application/json\r\n\r\n{"email":"demo@example.com"}\r\n'
            f"--{granica}--\r\n"
        ).encode()
        polaczenie = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(polaczenie.close)
        polaczenie.request(
            "POST",
            f"{tsu.BAZA}/ustawienia/modele",
            cialo,
            {"Content-Type": f"multipart/form-data; boundary={granica}"},
        )
        odpowiedz = polaczenie.getresponse()
        odpowiedz.read()
        self.assertEqual(odpowiedz.status, 400)
        self.assertFalse((self.home / "auth.json").exists())

    def test_przegladarka_zachowuje_fokus_na_linku_i_pokazuje_wynik_bez_przeladowania(self):
        playwright = pytest.importorskip("playwright.sync_api")
        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                pytest.skip("brak przeglądarki Chromium")
            browser = pw.chromium.launch(executable_path=str(chromium), env=pomoc.env_chrome(kat_tmp))
            try:
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{self.port}{tsu.BAZA}/ustawienia/modele")
                sekcja = page.locator("#chatgpt-codex")
                sekcja.get_by_role("button", name="Zaloguj się kontem ChatGPT").click()
                link = sekcja.get_by_role("link", name="Otwórz stronę logowania OpenAI")
                link.focus()
                with page.expect_response("**/fragment/chatgpt-codex") as odpowiedz:
                    pass
                odpowiedz.value.finished()
                (self.home / "zakoncz").touch()
                playwright.expect(link).to_be_focused(timeout=500)
                playwright.expect(sekcja.get_by_text("Zalogowano: demo@example.com")).to_be_visible()
                playwright.expect(page.locator('[data-dostawca="chatgpt"]')).to_have_attribute("data-gotowy", "tak")
            finally:
                if self.home.exists():
                    (self.home / "zakoncz").touch()
                browser.close()
