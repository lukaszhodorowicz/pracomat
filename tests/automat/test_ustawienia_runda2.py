"""Regresje widoku Ocena i samodzielność po porównaniu z makietą."""

import http.client
import re
import urllib.parse
from unittest.mock import patch

from test_strona_ustawienia import BAZA, Podstawa
from test_strona_konta_portali import WYSYLKA

from automat import ustawienia_rama as ur


class TestUstawieniaRunda2(Podstawa):
    def test_podpisy_z_zapisanych_ustawien(self):
        kandydat = self.plik("kandydat.toml")
        kandydat.write_text(
            re.sub(r"(?m)^stanowiska\s*=.*$", 'stanowiska = ["A", "B", "C"]', kandydat.read_text()),
        )
        meta, _ = ur.podsumowania(self.kon)
        self.assertEqual(meta["profil"], "Zdalnie")
        self.assertRegex(meta["szukanie"], r"\d+/\d+ portali · 3 role")
        self.assertEqual(meta["harmonogram"], "Co 1 godz. · 7 dni")

    def test_podpis_profilu_po_zapisie_form_umowy(self):
        pola = self.formularz("profil")
        pola["preferencje.forma_umowy"] = ["", "B2B", "UoP"]
        kod, _, _ = self.post("ustawienia/profil", pola)
        self.assertIn(kod, (200, 303))
        kod, html, _ = self.get("ustawienia")
        self.assertEqual(kod, 200)
        self.assertRegex(html, r'id="ust-meta-profil"[^>]*>Zdalnie · B2B/UoP</span>')

    def test_status_chatgpt_odswieza_sie_bez_restartu(self):
        modele = self.plik("modele.toml")
        modele.write_text('[model]\ndostawca = "chatgpt"\nmodel = "default"\n')
        with patch("model_codex.gotowosc", return_value=(False, "")):
            meta, pasek = ur.podsumowania(self.kon)
        self.assertEqual(meta["modele"], "ChatGPT · Wymaga logowania")
        self.assertIn("ChatGPT: wymaga logowania", pasek)
        with patch("model_codex.gotowosc", return_value=(True, "")):
            meta, pasek = ur.podsumowania(self.kon)
        self.assertEqual(meta["modele"], "ChatGPT · Gotowy")
        self.assertIn("ChatGPT gotowy", pasek)

    def test_status_openai_wymaga_dostepnego_klucza(self):
        modele = self.plik("modele.toml")
        modele.write_text('[model]\ndostawca = "openai"\nmodel = "gpt-5"\n')
        self.assertEqual(ur.podsumowania(self.kon)[0]["modele"], "OpenAI · Wymaga klucza")
        klucz = self.plik("klucz")
        modele.write_text(modele.read_text() + f'klucz_openai = "plik:{klucz}"\n')
        self.assertEqual(ur.podsumowania(self.kon)[0]["modele"], "OpenAI · Wymaga klucza")
        klucz.write_text("testowy")
        self.assertEqual(ur.podsumowania(self.kon)[0]["modele"], "OpenAI · Gotowy")

    def test_nieczytelne_modele_nie_blokuja_ustawien(self):
        self.plik("modele.toml").write_bytes(b"\xff")
        kod, html, _ = self.get("ustawienia")
        self.assertEqual(kod, 200)
        self.assertIn("Błąd konfiguracji AI", html)

    def test_podpis_kont_liczy_sprawdzone_sesje(self):
        from automat import sesje_portali
        self.plik("wysylka-mac.toml").write_text(WYSYLKA.format(d=self.dir, rodzaj="chrome"))
        stan = self.dir / "stan-wysylki"
        sesje_portali.zapisz(stan, "pracuj", sesje_portali.ZALOGOWANE)
        sesje_portali.zapisz(stan, "nieznany", sesje_portali.ZALOGOWANE)
        self.assertEqual(ur.podsumowania(self.kon)[0]["konta"], "1 konto · SMTP wył.")

    def test_asystent_uklad_i_licznik(self):
        kod, html, _ = self.get("ustawienia")
        self.assertEqual(kod, 200)
        self.assertRegex(html, r'data-agent-katalog[^>]*>.*?</svg><span>\+ Asystent</span>')
        self.assertIn('class="opt-btn-tag">Domyślny', html)
        self.assertIn('class="opt-btn-tag">Zalecany', html)
        self.plik("odsiew.toml").unlink()
        _, bez_odsiewu, _ = self.get("ustawienia")
        licznik = r'class="collapsible-count">(\d+)'
        self.assertGreater(int(re.search(licznik, html)[1]), int(re.search(licznik, bez_odsiewu)[1]))

    def test_zapis_harmonogramu_odswieza_podpis_menu(self):
        pola = self.formularz("harmonogram")
        pola["harmonogram.co"] = ["90"]
        pola["harmonogram.jednostka"] = ["minut"]
        polaczenie = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(polaczenie.close)
        polaczenie.request("POST", f"{BAZA}/ustawienia/harmonogram", urllib.parse.urlencode(pola, doseq=True), {
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Fragment": "1",
        })
        odpowiedz = polaczenie.getresponse()
        self.assertEqual(odpowiedz.status, 200)
        html = odpowiedz.read().decode()
        self.assertRegex(html, r'data-podmien="ust-meta-harmonogram"[^>]*>Co 1,5 godz\. · 7 dni')
