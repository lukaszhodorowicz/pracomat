"""Testy poprawek ustawień cv-match-50 (P9, P22, P27, M3, P26, P14, M15, M18, M13, M22, M20)."""

from __future__ import annotations

import http.client
import json
import re
import tomllib
import types
import unittest
import urllib.parse
from unittest import mock

from test_strona_ustawienia import Podstawa

from automat import (
    agent_oferty,
    oferta_czesci,
    sesje_portali as sesje,
    strona,
    strona_agent_ai as sai,
    strona_karty,
    ustawienia_klucze as uk,
)
from automat.ustawienia_klucze_szukanie import PORTALE


class TestPoprawkiUstawien50(Podstawa):
    def _post_frag(self, sciezka: str, pola: dict, pole_auto: str = ""):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        cialo = urllib.parse.urlencode(pola, doseq=True)
        nag = {
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Fragment": "1",
        }
        if pole_auto:
            nag["X-Pole"] = pole_auto
        c.request("POST", f"/{self.kon['strona.token']}/{sciezka}", cialo, nag)
        r = c.getresponse()
        return r.status, r.read().decode("utf-8", "replace"), dict(r.getheaders())

    # --- P9: pole wyboru z „Tak” ma „Nie wybrano” i usuwa klucz; zero angielskich napisów ---
    def test_pole_wyboru_tak_ma_nie_wybrano_i_usuwa_klucz_z_pliku(self):
        html = self.get("ustawienia/profil")[1]
        for nazwa in (
            "stale_odpowiedzi.prawo_do_pracy",
            "stale_odpowiedzi.sponsoring_wizy",
        ):
            self.assertRegex(
                html,
                rf'<input\b[^>]*type="radio"[^>]*name="{re.escape(nazwa)}"[^>]*value=""',
                f"brak opcji Nie wybrano przy {nazwa}",
            )
        # Wybór „Nie wybrano” dla pola z wartością „tak” usuwa klucz z kandydat.toml
        dane_przed = tomllib.loads(self.plik("kandydat.toml").read_text(encoding="utf-8"))
        self.assertEqual(dane_przed["stale_odpowiedzi"]["prawo_do_pracy"], "tak")
        pola = self.formularz("profil")
        pola["stale_odpowiedzi.prawo_do_pracy"] = [""]
        kod, _, _ = self.post("ustawienia/profil", pola)
        self.assertEqual(kod, 303)
        dane_po = tomllib.loads(self.plik("kandydat.toml").read_text(encoding="utf-8"))
        self.assertNotIn("prawo_do_pracy", dane_po.get("stale_odpowiedzi") or {})

    def test_stary_wysilek_zostaje_w_pliku_gdy_katalog_nie_podaje_poziomow(self):
        sciezka = self.plik("modele.toml")
        sciezka.write_text('[model]\ndostawca = "claude-cli"\nmodel = "sonnet"\nwysilek = "high"\n')
        html = self.get("ustawienia/modele")[1]
        self.assertNotIn('name="model.wysilek"', html)
        self.assertEqual(self.post("ustawienia/modele", self.formularz("modele"))[0], 303)
        self.assertEqual(tomllib.loads(sciezka.read_text())["model"]["wysilek"], "high")

    def test_nie_wybrano_zapisuje_domyslny_poziom_samodzielnosci(self):
        pola = self.formularz("samodzielnosc")
        pola["poziom"] = ["2"]
        self.assertEqual(self.post("ustawienia/samodzielnosc", pola)[0], 303)
        html = self.get("ustawienia/samodzielnosc")[1]
        self.assertRegex(html, r'<input\b[^>]*name="poziom"[^>]*value=""')
        pola = self.formularz("samodzielnosc")
        self.assertEqual(pola["poziom"], ["2"])
        pola["poziom"] = [""]
        self.assertEqual(self.post("ustawienia/samodzielnosc", pola)[0], 303)
        dane = tomllib.loads(self.plik("automat.toml").read_text(encoding="utf-8"))
        self.assertEqual(dane["poziom"], 1)
        self.assertEqual(self.formularz("samodzielnosc")["poziom"], ["1"])

    def test_angielskie_yes_no_w_kandydat_toml_nie_pokazuja_angielskich_napisow(self):
        k_plik = self.plik("kandydat.toml")
        t = k_plik.read_text(encoding="utf-8")
        t = t.replace('prawo_do_pracy = "tak"', 'prawo_do_pracy = "Yes"')
        t = t.replace('sponsoring_wizy = "nie"', 'sponsoring_wizy = "No"')
        k_plik.write_text(t, encoding="utf-8")
        html = self.get("ustawienia/profil")[1]
        self.assertNotIn("Yes (ustawione poza tym ekranem)", html)
        self.assertNotIn("No (ustawione poza tym ekranem)", html)
        self.assertRegex(
            html,
            r'<input\b[^>]*name="stale_odpowiedzi\.prawo_do_pracy"[^>]*value="tak"[^>]*checked',
        )
        self.assertRegex(
            html,
            r'<input\b[^>]*name="stale_odpowiedzi\.sponsoring_wizy"[^>]*value="nie"[^>]*checked',
        )

    # --- P22: autozapis + Zapisz daje jeden komunikat; błąd czyści zielony baner; błąd adresu przy polu ---
    def test_autozapis_i_zapisz_daje_jeden_komunikat(self):
        pola = self.formularz("profil")
        kod1, frag1, _ = self._post_frag(
            "ustawienia/profil",
            {"znacznik": pola["znacznik"][0], "mt.K": pola["mt.K"][0], "imie": ["Marek"]},
            pole_auto="imie",
        )
        self.assertEqual(kod1, 200)
        m = re.search(r'name="mt\.K" value="(\d+)"', frag1)
        self.assertIsNotNone(m)

        pola2 = self.formularz("profil")
        pola2["mt.K"] = [m.group(1)]
        kod2, frag2, _ = self._post_frag("ustawienia/profil", pola2)
        self.assertEqual(kod2, 200)
        # Dokładnie jeden komunikat (tylko baner #ust-baner, bez drugiego data-komunikat i bez „Nic nie zmieniłem”)
        self.assertIn('data-podmien="ust-baner"', frag2)
        self.assertNotIn('data-komunikat="ok"', frag2)
        self.assertNotIn("Nic nie zmieniłem", frag2)

    def test_blad_walidacji_fragmentu_czysci_poprzedni_zielony_baner(self):
        pola = self.formularz("profil")
        pola["email"] = ["zly-adres"]
        kod, frag, _ = self._post_frag("ustawienia/profil", pola)
        self.assertEqual(kod, 400)
        self.assertIn('data-podmien="ust-baner"', frag)
        self.assertNotIn("alert-success", frag)
        self.assertIn('data-blad-pole="email"', frag)

    def test_harmonogram_blad_adresu_tylko_pod_polem_a_nie_przy_przelaczniku(self):
        html = self.get("ustawienia/harmonogram")[1]
        # data-pole="powiadomienie.webhook_url" ma być dokładnie raz — na polu wejściowym, nie na przełączniku u góry
        self.assertEqual(html.count('data-pole="powiadomienie.webhook_url"'), 1)
        self.assertEqual(html.count('data-pole="powiadomienie.plik"'), 1)
        self.assertEqual(html.count('data-pole="powiadomienie.polecenie"'), 1)
        # Przełącznik u góry nie może mieć data-pole kolizyjnego z inputem
        self.assertNotRegex(html, r'data-ust-js="powiadom-sw"[^>]*data-pole="powiadomienie\.')
        pola = self.formularz("harmonogram")
        for adres in ("https://", "https://przyklad.test:abc", "https://zly adres.test"):
            with self.subTest(adres=adres):
                pola["powiadomienie.webhook_url"] = [adres]
                kod, fragment, _ = self._post_frag(
                    "ustawienia/harmonogram", pola, pole_auto="powiadomienie.webhook_url"
                )
                self.assertEqual(kod, 400)
                self.assertIn('data-blad-pole="powiadomienie.webhook_url"', fragment)

    # --- P27, M3: pigułki w „Wzorce odsiewu” mają adres tej zakładki; brak duplikatu „Odsiew” w Filtrach ---
    def test_pigulki_w_wzorce_odsiewu_maja_adres_tej_zakladki_i_jedno_miejsce(self):
        html_ods = self.get("ustawienia/odsiew")[1]
        pasek_ods = re.search(r'<div\b[^>]*aria-label="Sekcje wzorców odsiewu"[^>]*>(.*?)</div>', html_ods, re.S)
        self.assertIsNotNone(pasek_ods, "brak pigułek w Wzorce odsiewu")
        hrefy = re.findall(r'href="([^"]+)"', pasek_ods.group(1))
        self.assertTrue(hrefy)
        for h in hrefy:
            self.assertTrue(h.startswith("ustawienia/odsiew"), f"zły adres pigułki w Wzorce odsiewu: {h}")
            self.assertNotIn("ustawienia/filtry", h)
        # Filtrowanie zakładki „Wzorce odsiewu” przez parametr URL działa
        html_alarm = self.get("ustawienia/odsiew?sekcja=alarm_ai")[1]
        self.assertIn('data-ust-odsiew-sekcja="alarm_ai"', html_alarm)

        # W Filtrach nie ma zduplikowanej pigułki „Odsiew”
        html_f = self.get("ustawienia/filtry")[1]
        pasek_f = re.search(r'<div\b[^>]*aria-label="Źródła filtrów"[^>]*>(.*?)</div>', html_f, re.S)
        self.assertIsNotNone(pasek_f)
        self.assertNotIn('href="ustawienia/odsiew"', pasek_f.group(1))

    # --- P26 część, P14 część: tabela kont, przeglądarka z systemu, Sprawdź logowanie z postępem i krótkim błędem ---
    def test_tabela_systemow_zgodna_z_gora_dla_linkedin_i_pracuj(self):
        html = self.get("ustawienia/konta")[1]
        for sys_nazwa in ("LinkedIn", "Pracuj.pl"):
            m = re.search(rf"<tr><td><strong>{re.escape(sys_nazwa)}</strong></td>(.*?)</tr>", html, re.S)
            self.assertIsNotNone(m, f"brak wiersza {sys_nazwa}")
            komorki = re.findall(r"<td>(.*?)</td>", m.group(1), re.S)
            # kolumna 0 = Wysyłka, kolumna 1 = Wymaga logowania
            self.assertIn("Tak", komorki[1], f"{sys_nazwa} ma mieć Wymaga logowania: Tak")

    def test_wybor_przegladarki_tylko_dostepne_na_systemie(self):
        w_plik = self.plik("wysylka-mac.toml")
        with mock.patch("sys.platform", "linux"):
            html_safari = self.get("ustawienia/konta")[1]
            self.assertNotRegex(html_safari, r'type="radio" name="przegladarka\.rodzaj"[^>]*value="safari"')

        w_plik.write_text(
            w_plik.read_text(encoding="utf-8")
            .replace('rodzaj = "safari"', 'rodzaj = "chrome"')
            .replace('# program = "/usr/bin/google-chrome"', 'program = "/usr/bin/google-chrome"')
            .replace('# profil = "~/.local/state/cv-automat/chrome-profil"', f'profil = "{self.dir}/profil"'),
            encoding="utf-8",
        )
        with mock.patch("sys.platform", "linux"):
            html_lin = self.get("ustawienia/konta")[1]
            self.assertNotRegex(html_lin, r'name="przegladarka\.rodzaj"[^>]*value="safari"')
            self.assertRegex(html_lin, r'name="przegladarka\.rodzaj"[^>]*value="chrome"')
            pola = self.formularz("konta")
            pola["przegladarka.rodzaj"] = ["safari"]
            kod, html_bl, _ = self.post("ustawienia/konta", pola)
            self.assertEqual(kod, 400)
            self.assertIn("macOS", html_bl)

        with mock.patch("sys.platform", "darwin"):
            html_mac = self.get("ustawienia/konta")[1]
            self.assertRegex(html_mac, r'name="przegladarka\.rodzaj"[^>]*value="safari"')
            self.assertRegex(html_mac, r'name="przegladarka\.rodzaj"[^>]*value="chrome"')

    def test_sprawdz_logowanie_ma_postep_odswiezanie_i_krotki_blad(self):
        stan = self.dir / "stan-wysylki"
        self.plik("wysylka-mac.toml").write_text(
            f'serwer = "http://127.0.0.1:8898/tokenprobny"\n'
            f"[sciezki]\n"
            f'wyniki = "{self.dir}/wyniki"\n'
            f'kandydat = "{self.dir}/kandydat.toml"\n'
            f'systemy = "{self.dir}/systemy.toml"\n'
            f'stan = "{stan}"\n'
            f"[przegladarka]\n"
            f'rodzaj = "chrome"\n'
            f'program = "/usr/bin/google-chrome"\n'
            f'profil = "{self.dir}/profil"\n',
            encoding="utf-8",
        )
        zn = strona.znacznik(self.kon["strona.token"])
        with mock.patch.object(sesje, "uruchom_w_tle"):
            kod, frag, _ = self._post_frag(
                "ustawienia/konta",
                {"znacznik": zn, "system": "linkedin", "portal": "sprawdz"},
            )
        self.assertEqual(kod, 200)
        self.assertIn("Sprawdzam logowanie", frag)
        self.assertIn('data-odswiez="fragment/konta-portali"', frag)

        kod_f, cialo_f, _ = self.get("fragment/konta-portali")
        self.assertEqual(kod_f, 200)
        dane_f = json.loads(cialo_f)
        self.assertTrue(dane_f["dalej"])
        self.assertIn("Sprawdzam logowanie", dane_f["html"])

        # Zapis długiego technicznego błędu daje krótki komunikat po polsku i zatrzymuje odświeżanie
        sesje.zapisz_blad(
            stan,
            "linkedin",
            "przerwane (BladChrome: Chrome nie wystartował w 30 s: [1234:5678:ERROR:ozone_platform_x11.cc(240)] Missing X server)",
        )
        kod_f2, cialo_f2, _ = self.get("fragment/konta-portali")
        self.assertEqual(kod_f2, 200)
        dane_f2 = json.loads(cialo_f2)
        self.assertFalse(dane_f2["dalej"])
        self.assertNotIn("BladChrome", dane_f2["html"])
        self.assertNotIn("ozone_platform", dane_f2["html"])
        self.assertNotIn("przerwane (", dane_f2["html"])
        self.assertIn("Nie udało się sprawdzić", dane_f2["html"])

    # --- M15, M18, M13, M22, M20 ---
    def test_podpowiedzi_chipow_opis_klucza_i_hasla_poczty(self):
        for adres, _, _ in uk.ZAKLADKI:
            html = self.get(f"ustawienia/{adres}")[1]
            widoczne = re.sub(r"<style>.*?</style>", "", html, flags=re.S)
            widoczne = re.sub(r"<[^>]+>", " ", widoczne)
            self.assertNotIn("w linii", widoczne, f"napis 'w linii' na zakładce {adres}")
            self.assertNotIn("Nie wpisuję", widoczne, f"napis 'Nie wpisuję' na zakładce {adres}")

        # Błąd pustego hasła poczty pyta o „hasło”, nie „klucz”
        pola = self.formularz("konta")
        pola["poczta.haslo"] = [""]
        pola["sprawdz"] = ["poczta.haslo"]
        kod, frag, _ = self._post_frag("ustawienia/konta", pola)
        self.assertEqual(kod, 200)
        self.assertIn("hasło", frag.lower())
        self.assertNotIn("klucz", frag.lower())

    def test_link_agent_ai_opis_przycisku_pierwsza_zakladka_waluta_i_portale(self):
        # Makieta asystent.html nie ma linku „Ustawienia pytań” w panelu Asystenta;
        # Żądanie POST dla agent_oferty.prompt pozostaje obsługiwane pod /ustawienia/modele.
        karta_html = agent_oferty.panel(
            types.SimpleNamespace(kon=self.kon, zn="z", aktywna=True),
            {"tab": 625, "id": 1},
            625,
            1,
        )
        self.assertNotIn('<a href="ustawienia/modele">', karta_html)
        kod_m, html_m, _ = self.get("ustawienia/modele")
        self.assertEqual(kod_m, 200)
        self.assertNotIn('name="agent_oferty.prompt"', html_m)

        # M13: opis „Sprawdź połączenie” zgrupowany razem z przyciskiem w .ust-sprawdz-box
        box = re.search(r'<div\b[^>]*class="[^"]*ust-sprawdz-box[^"]*"[^>]*>(.*?)</div>', html_m, re.S)
        self.assertIsNotNone(box, "brak kontenera ust-sprawdz-box przy przycisku Sprawdź połączenie")
        self.assertIn(sai.PRZYCISK, box.group(1))
        self.assertIn(sai.PODPOWIEDZ, box.group(1))

        # Ustawienia otwierają grupę Ocena i samodzielność.
        kod_u, html_u, _ = self.get("ustawienia")
        self.assertEqual(kod_u, 200)
        self.assertRegex(html_u, r'data-group-id="ocena"[^>]*aria-current="page"')

        # M22: waluta przy progach stawki w Filtrach i dopisek brutto/netto w Profilu
        html_f = self.get("ustawienia/filtry")[1]
        self.assertRegex(html_f, r"walucie ogłoszenia|USD|EUR")
        html_p = self.get("ustawienia/profil")[1]
        self.assertIn("brutto", html_p.lower())
        self.assertIn("netto", html_p.lower())

        # M20: jeden spis nazw portali (13 pozycji)
        self.assertEqual(len(PORTALE), 13)
        self.assertEqual(strona_karty.NAZWY_PORTALI, dict(PORTALE))
        self.assertEqual(oferta_czesci.NAZWY_SYSTEMOW["pracuj"], "formularz Pracuj.pl")
        self.assertEqual(oferta_czesci.NAZWY_SYSTEMOW["justjoin"], "formularz Just Join IT")
        self.assertEqual(oferta_czesci.NAZWY_SYSTEMOW["nofluffjobs"], "formularz No Fluff Jobs")


if __name__ == "__main__":
    unittest.main()
