"""Testy ekranu ustawień przez prawdziwy serwer HTTP na kopii wzorów: formularze, zapis, odmowy, sekrety, zepsuty plik."""

import http.client
import re
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path

import pomoc_ustawienia as pu

from automat import konfiguracja, serwer_baza, serwer_strony
from automat import ustawienia_klucze as uk
from pomoc_serwer import uruchom_w_tle, zadanie_w_pamieci

BAZA = f"/{pu.TOKEN}"


class Podstawa(unittest.TestCase):
    tylko_odczyt = False
    serwer_http = True  # False: żądania przez obsługę tras w procesie testu, bez portu (testy zapisu i renderowania)

    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.kon = konfiguracja.wczytaj(str(pu.kopia_wzorow(self.dir)))
        if not self.serwer_http:
            return
        self.serwer = serwer_strony.zrob_serwer(
            self.kon, pu.AtrapaMagazynu(), self.tylko_odczyt
        )
        self.port = self.serwer.server_address[1]
        uruchom_w_tle(self, self.serwer)

    def zadanie(self, metoda, sciezka, pola=None):
        if not self.serwer_http:
            cialo = urllib.parse.urlencode(pola, doseq=True).encode() if pola is not None else b""
            naglowki = {"Content-Type": "application/x-www-form-urlencoded"} if cialo else {}
            return zadanie_w_pamieci(self.kon, metoda, sciezka, cialo, naglowki, pu.AtrapaMagazynu(), self.tylko_odczyt)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        cialo = urllib.parse.urlencode(pola, doseq=True) if pola is not None else None
        c.request(
            metoda,
            sciezka,
            cialo,
            {"Content-Type": "application/x-www-form-urlencoded"} if cialo else {},
        )
        r = c.getresponse()
        return r.status, r.read().decode(), dict(r.getheaders())

    def get(self, adres):
        return self.zadanie("GET", f"{BAZA}/{adres}")

    def post(self, adres, pola):
        return self.zadanie("POST", f"{BAZA}/{adres}", pola)

    def formularz(self, adres):
        """Pola formularza tak, jak wysłałaby je przeglądarka bez zmian."""
        kod, html, _ = self.get(f"ustawienia/{adres}")
        self.assertEqual(kod, 200)
        return pu.pola_formularza(html, f"ustawienia/{adres}")

    def plik(self, nazwa):
        return self.dir / nazwa


class TestStrony(Podstawa):
    def test_zakladki_odpowiadaja_z_naglowkami_bezpieczenstwa(self):
        for adres, _, _ in uk.ZAKLADKI:
            kod, html, nag = self.get(f"ustawienia/{adres}")
            self.assertEqual(kod, 200, adres)
            self.assertIn("default-src 'none'", nag["Content-Security-Policy"])
            skrypty = re.findall(r"<script[^>]*>", html)
            if skrypty:
                self.assertEqual(skrypty, ['<script src="panel.js" defer>'], adres)
                self.assertNotIn("<script>", html, adres)
        self.assertEqual(self.get("ustawienia")[0], 200)
        self.assertEqual(self.get("ustawienia/nie-ma")[0], 404)
        self.assertEqual(self.get("zaawansowane")[0], 200)

    def test_kazdy_klucz_z_ekranem_ma_kontrolke_o_swojej_nazwie(self):
        for adres, _, _ in uk.ZAKLADKI:
            pola = self.formularz(adres)
            for k in uk.dla_zakladki(adres):
                if k.typ == "grupy":
                    self.assertIn("portale.linkedin.grupy.wdrozenia", pola)
                    self.assertIn("portale.linkedin.grupy._nowa_nazwa", pola)
                elif k.nazwa != "model.wysilek":
                    self.assertIn(k.nazwa, pola, f"{adres}: {k.nazwa}")

    def test_na_ekranie_nie_ma_nazw_plikow_ani_kluczy_w_etykietach(self):
        for adres, _, _ in uk.ZAKLADKI:
            html = self.get(f"ustawienia/{adres}")[1]
            widoczne = re.sub(r"<style>.*?</style>", "", html, flags=re.S)
            widoczne = re.sub(
                r"<[^>]+>", " ", widoczne
            )  # same teksty widoczne, bez atrybutów (tam stoją name=)
            self.assertNotIn(".toml", widoczne)
            for k in uk.KLUCZE:
                if "_" in k.sciezka[-1]:
                    self.assertNotIn(k.sciezka[-1], widoczne, f"{adres}: {k.nazwa}")

    def test_formularz_wyslany_bez_zmian_niczego_nie_zmienia_na_zadnej_zakladce(self):
        przed = {n: self.plik(n).read_bytes() for n in uk.PLIKI_NAZWY.values()}
        for adres, _, _ in uk.ZAKLADKI:
            kod, _, nag = self.post(f"ustawienia/{adres}", self.formularz(adres))
            self.assertEqual(kod, 303, adres)
            self.assertTrue(
                nag["Location"].endswith(f"/ustawienia/{adres}?bez=1"), nag["Location"]
            )
        self.assertEqual(
            {n: self.plik(n).read_bytes() for n in uk.PLIKI_NAZWY.values()}, przed
        )
        self.assertEqual(list(self.dir.glob("*.bak-ui-*")), [])

    def test_najwiekszy_formularz_miesci_sie_w_limicie_tresci_zadania(self):
        for adres, _, _ in uk.ZAKLADKI:
            dlugosc = len(urllib.parse.urlencode(self.formularz(adres), doseq=True))
            limit = serwer_baza.limit_tresci(["ustawienia", adres], serwer_strony.MAKS_CIALO)
            self.assertLess(dlugosc, limit, f"{adres}: {dlugosc} B")

    def test_zaawansowane_pokazuje_powody_bez_wartosci(self):
        html = self.get("zaawansowane")[1]
        self.assertIn("automat.toml", html)
        self.assertIn("Ścieżki ustala instalacja", html)
        self.assertNotIn(
            pu.TOKEN, html.split("<main", 1)[1].replace(f'<base href="{BAZA}/">', "")
        )
        self.assertNotIn(str(self.dir), html)


class TestZapis(Podstawa):
    def test_poprawny_zapis_zmienia_wartosc_jedna_linia_i_robi_kopie(self):
        przed = self.plik("automat.toml").read_text(encoding="utf-8")
        pola = self.formularz("ocena")
        pola["okno_dni"] = ["12"]
        kod, _, nag = self.post("ustawienia/ocena", pola)
        self.assertEqual(
            (kod, nag["Location"]), (303, f"{BAZA}/ustawienia/ocena?zapisano=1")
        )
        po = self.plik("automat.toml").read_text(encoding="utf-8")
        self.assertEqual(
            [l for l in po.splitlines() if l not in przed.splitlines()],
            [l for l in po.splitlines() if l.startswith("okno_dni")],
        )
        self.assertIn("okno_dni = 12", po)
        self.assertEqual(len(list(self.dir.glob("automat.toml.bak-ui-*"))), 1)
        self.assertIn("Zapisane", self.get("ustawienia/ocena?zapisano=1")[1])

    def test_wartosc_poza_zakresem_to_400_a_plik_bez_zmiany_czasu(self):
        czas = self.plik("automat.toml").stat().st_mtime_ns
        pola = self.formularz("ocena")
        pola["progi_kolejki"] = ["50", "80"]
        kod, html, _ = self.post("ustawienia/ocena", pola)
        self.assertEqual(kod, 400)
        self.assertIn("pierwsza liczba nie może być mniejsza od drugiej", html)
        self.assertIn('value="50"', html)  # formularz pokazuje to, co wpisał użytkownik
        self.assertEqual(self.plik("automat.toml").stat().st_mtime_ns, czas)
        self.assertEqual(list(self.dir.glob("*.bak-ui-*")), [])

    def test_nieaktualny_czas_to_409_a_plik_bez_zmiany(self):
        pola = self.formularz("ocena")
        time.sleep(0.01)
        self.plik("automat.toml").touch()  # ktoś zapisał plik po pokazaniu formularza
        czas = self.plik("automat.toml").stat().st_mtime_ns
        pola["okno_dni"] = ["12"]
        kod, html, _ = self.post("ustawienia/ocena", pola)
        self.assertEqual(kod, 409)
        self.assertIn("Nic nie zapisałem", html)
        self.assertEqual(self.plik("automat.toml").stat().st_mtime_ns, czas)
        self.assertIn(
            "okno_dni = 7", self.plik("automat.toml").read_text(encoding="utf-8")
        )

    def test_zly_znacznik_to_403_a_zly_token_404(self):
        pola = self.formularz("ocena")
        pola["znacznik"] = ["zly"]
        self.assertEqual(self.post("ustawienia/ocena", pola)[0], 403)
        self.assertEqual(
            self.zadanie("POST", "/zly-token/ustawienia/ocena", pola)[0], 404
        )
        self.assertEqual(
            self.post("ustawienia/nie-ma", self.formularz("ocena"))[0], 404
        )

    def test_zapis_zakladki_z_dwoma_plikami_zmienia_oba(self):
        pola = self.formularz("ocena")
        pola["okno_dni"], pola["progi.dni_wygaszenia"] = ["9"], ["30"]
        self.assertEqual(self.post("ustawienia/ocena", pola)[0], 303)
        self.assertIn(
            "okno_dni = 9", self.plik("automat.toml").read_text(encoding="utf-8")
        )
        self.assertIn(
            "dni_wygaszenia = 30", self.plik("odsiew.toml").read_text(encoding="utf-8")
        )

    def test_panel_zmienia_kolejnosc_grup_linkedina(self):
        from czujka.konfiguracja import wczytaj
        from czujka.zrodla.linkedin_frazy import kolejnosc_fraz

        plik = self.plik("czujka.toml")
        przed = kolejnosc_fraz(wczytaj(plik).portale["linkedin"], {})
        pola = self.formularz("szukanie")
        pola["portale.linkedin.kolejnosc"] = ["marketing\nszkoleniowe\nwdrozenia"]
        self.assertEqual(self.post("ustawienia/szukanie", pola)[0], 303)
        po = kolejnosc_fraz(wczytaj(plik).portale["linkedin"], {})
        self.assertEqual(przed[0][0], "wdrozenia")
        self.assertEqual(po[0][0], "marketing")

    def test_przelacznik_portalu_i_nowa_grupa_linkedina(self):
        pola = self.formularz("szukanie")
        pola["portale.jobicy.wlaczony"] = [
            "0"
        ]  # odznaczone pole wysyła tylko ukryte „0”
        (
            pola["portale.linkedin.grupy._nowa_nazwa"],
            pola["portale.linkedin.grupy._nowe_frazy"],
        ) = ["nowa"], ["AI Lead\nAI Coach"]
        kod, _, _ = self.post("ustawienia/szukanie", pola)
        self.assertEqual(kod, 303)
        t = self.plik("czujka.toml").read_text(encoding="utf-8")
        import tomllib

        d = tomllib.loads(t)
        self.assertIs(d["portale"]["jobicy"]["wlaczony"], False)
        self.assertEqual(
            d["portale"]["linkedin"]["kolejnosc"],
            ["wdrozenia", "szkoleniowe", "marketing", "nowa"],
        )
        self.assertEqual(
            d["portale"]["linkedin"]["grupy"]["nowa"], ["AI Lead", "AI Coach"]
        )
        self.assertIn(
            "# Grupy fraz przechodzone w jednym biegu", t
        )  # komentarze zostają

    def test_czytnik_odrzuca_zapis_z_komunikatem(self):
        pola = self.formularz("modele")
        pola["model.dostawca"] = ["api"]
        kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 400)
        self.assertIn("Nic nie zapisałem", html)
        self.assertIn("klucz", html)
        self.assertIn(
            'dostawca = "claude-cli"',
            self.plik("modele.toml").read_text(encoding="utf-8"),
        )


class TestSekrety(Podstawa):
    TAJNY = "sk-ant-TAJNY-KLUCZ-0123456789"

    def ustaw_klucz(self, wartosc_w_pliku):
        t = (
            self.plik("modele.toml")
            .read_text(encoding="utf-8")
            .replace('klucz = ""', f'klucz = "{wartosc_w_pliku}"')
        )
        self.plik("modele.toml").write_text(t, encoding="utf-8")

    def test_strona_modeli_nie_pokazuje_wartosci_klucza_ani_surowego_wpisu(self):
        sekretny = self.dir / "klucz-api"
        sekretny.write_text(self.TAJNY + "\n", encoding="utf-8")
        self.ustaw_klucz(f"plik:{sekretny}")
        html = self.get("ustawienia/modele")[1]
        self.assertEqual(html.count(self.TAJNY), 0)
        self.assertIn(f"plik:{sekretny}", html)  # wskazanie widać, wartości nie
        t = (
            self.plik("modele.toml")
            .read_text(encoding="utf-8")
            .replace(f"plik:{sekretny}", self.TAJNY)
        )
        self.plik("modele.toml").write_text(
            t, encoding="utf-8"
        )  # surowy klucz wpisany ręcznie do pliku
        self.assertEqual(self.get("ustawienia/modele")[1].count(self.TAJNY), 0)

    def test_sprawdz_odpowiada_tylko_liczba_znakow(self):
        sekretny = self.dir / "klucz-api"
        sekretny.write_text(self.TAJNY + "\n", encoding="utf-8")
        pola = self.formularz("modele")
        pola["model.klucz"], pola["sprawdz"] = [f"plik:{sekretny}"], ["model.klucz"]
        kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 200)
        self.assertIn(f"OK, znalazłem klucz ({len(self.TAJNY)} znaków)", html)
        self.assertEqual(html.count(self.TAJNY), 0)
        self.assertNotIn(
            "bak-ui", "".join(p.name for p in self.dir.iterdir())
        )  # „Sprawdź” niczego nie zapisuje

    def test_sprawdz_brakujacego_pliku_pokazuje_blad_bez_zapisu(self):
        pola = self.formularz("modele")
        pola["model.klucz"], pola["sprawdz"] = (
            [f"plik:{self.dir}/nie-ma"],
            ["model.klucz"],
        )
        kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 200)
        self.assertIn("błąd odczytu", html)

    def test_surowy_klucz_wpisany_w_formularz_jest_odrzucony(self):
        pola = self.formularz("modele")
        pola["model.klucz"] = [self.TAJNY]
        kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 400)
        self.assertNotIn(
            self.TAJNY, self.plik("modele.toml").read_text(encoding="utf-8")
        )


class TestZepsutyPlik(Podstawa):
    def test_zepsuty_plik_nie_zabija_serwera_a_strona_pokazuje_baner(self):
        self.plik("kandydat.toml").write_text("imie = [zepsute", encoding="utf-8")
        kod, html, _ = self.get("ustawienia/profil")
        self.assertEqual(kod, 200)
        self.assertIn("mają błąd i nie mogę ich pokazać", html)
        self.assertEqual(self.get("ustawienia/ocena")[0], 200)  # inne zakładki działają
        self.assertEqual(self.get("")[0], 200)

    def test_brak_pliku_wysylki_to_pusta_czesc_a_nie_blad(self):
        self.plik("wysylka-mac.toml").unlink()
        kod, html, _ = self.get("ustawienia/konta")
        self.assertEqual(kod, 200)
        self.assertNotIn("poczta.host", html)
        self.assertIn("Systemy rekrutacyjne", html)
        pola = self.formularz("konta")
        self.assertEqual(self.post("ustawienia/konta", pola)[0], 303)


class TestTrybNaSucho(Podstawa):
    tylko_odczyt = True

    def test_post_w_trybie_na_sucho_to_403(self):
        self.assertEqual(self.post("ustawienia/ocena", self.formularz("ocena"))[0], 403)


if __name__ == "__main__":
    unittest.main()
