"""Poprawki kroku „Czego szukasz” po przeglądzie i odbiorze: wyłączone portale, stawka, „Każda” umowa, brak modelu w trakcie rozmowy i rozstrzygnięcia sprzeczności.

Zmyślona księgowa i atrapa modelu z `test_kreator_rozmowa`; wywołania funkcji w procesie testu, bez serwera HTTP.

1. Każdy portal wyłączony po rozmowie (zagranica = nie, sama praca hybrydowa, „bez Pracuj.pl”, „Zmień portale”) z pustą
   listą fraz pozwala wczytać czujka.toml i zapisać zakładkę Ustawienia › Szukanie, a podsumowanie nie wypisuje jego fraz.
2. Pisana odpowiedź ze stawką, walutą, rozliczeniem albo dojazdem zapisuje wszystkie podane składniki po sprawdzeniu
   i dopytuje tylko o brakujące; wartość spoza zakresu nie przechodzi.
3. „Każda” umowa zostaje zaznaczona w historii rozmowy.
4. Brak potwierdzonego połączenia z modelem (przed pierwszą wiadomością, w trakcie rozmowy, na podsumowaniu, sprzeczności,
   wyborze portali, po błędzie i po zapisie) ukrywa pole pisania i aktywne przyciski oraz pokazuje odsyłacz do „Model AI”.
5. Sprzeczność prośby z CV tworzy rozstrzygnięcie przez `automat/rozstrzygniecia.py` i zapisuje w nim decyzję właściciela,
   zostawiając wygląd rozmowy bez zmian (przyciski „Dodaj mimo to” / „Nie dodawaj” w oknie rozmowy).
"""

import tomllib
import unittest
from unittest import mock

import pomoc_ustawienia as pu
from test_kreator_rozmowa import FRAZY, Podstawa

from automat import rozstrzygniecia as roz
from automat import start_rozmowa as sr
from automat import start_rozmowa_pytania as rp
from automat import start_rozmowa_stan as rs
from automat import start_rozmowa_zapis as rz
from automat import start_stan as ss
from automat import strona_start, strona_ustawienia
from automat import ustawienia_schemat as us
from czujka import konfiguracja as ck

BEZ_ZAGRANICY = {**FRAZY, "zagraniczne": []}
BEZ_PRACUJ = {**FRAZY, "pracuj": [], "pomijam": [*FRAZY["pomijam"], {"portal": "pracuj", "powod": "prosisz bez Pracuj.pl"}]}
ZAGRANICZNE = ("himalayas", "jobicy", "euremotejobs")


class TestWylaczonePortale(Podstawa):
    """Reguła: wyłączony portal z pustą listą fraz nie psuje czujki ani zapisu zakładki Szukanie."""

    def kroki(self, *, tryb=("zdalna",), zagranica="nie"):
        strona_start.strona(self.w, 2)
        self.post(odp="gotowe", wyb__obszary=["Księgowość"])
        self.post(odp="cv_0=tak")
        self.post(odp="gotowe", wyb__poziom=["specjalista"])
        self.post(odp="gotowe", wyb__tryb=list(tryb))
        if set(tryb) - {"zdalna"}:
            self.post(odp="miasto=Poznań")
            self.post(odp="dojazd=20")
        self.post(odp="stawka=0")
        self.post(odp="umowa=")
        if "zdalna" in tryb:
            self.post(odp=f"zagranica={zagranica}")

    def sprawdz_po_zapisie(self, wylaczone):
        c = tomllib.loads((self.config / "czujka.toml").read_text(encoding="utf-8"))
        for n in wylaczone:
            self.assertFalse(c["portale"][n]["wlaczony"], n)
        ust = ck.wczytaj(str(self.config / "czujka.toml"))  # bez BladKonfiguracji „brak fraz”
        self.assertTrue(ust)
        pola = pu.pola_formularza(strona_ustawienia.strona(self.w, "szukanie", {}), "ustawienia/szukanie")
        odp = strona_ustawienia.obsluz_post(self.w, ["szukanie"], pola)
        self.assertIn(odp.kod, (200, 303), odp.tresc[:400] if isinstance(odp.tresc, str) else odp)

    def zapisz(self):
        self.assertEqual(self.post(odp="podsumowanie=zapisz").kod, 303)
        self.assertTrue(rs.wczytaj(self.kon)["zapisano"], self.ostatnia()["tekst"])

    def test_wylaczone_portale_z_pustymi_frazami(self):
        przypadki = {
            "zagranica_nie": dict(frazy=BEZ_ZAGRANICY, kroki=dict(zagranica="nie"), wyl=ZAGRANICZNE, zmiana=None),
            "tylko_hybryda": dict(frazy=BEZ_ZAGRANICY, kroki=dict(tryb=("hybrydowa",)), wyl=ZAGRANICZNE, zmiana=None),
            "bez_pracuj_rozmowa": dict(frazy=FRAZY, kroki=dict(zagranica="tak"), wyl=("pracuj",), zmiana="bez Pracuj.pl"),
            "zmien_portale": dict(frazy={**BEZ_PRACUJ, "zagraniczne": []}, kroki=dict(zagranica="tak"),
                                  wyl=("pracuj", *rz.zagraniczne()), zmiana="portale"),
            "zmien_portale_z_frazami": dict(frazy=FRAZY, kroki=dict(zagranica="tak"), wyl=("pracuj", *rz.zagraniczne()),
                                            zmiana="portale"),
        }
        for nazwa, p in przypadki.items():
            with self.subTest(nazwa):
                self.setUp()
                self.model.odpowiedzi["frazy"] = p["frazy"]
                if p["zmiana"] == "bez Pracuj.pl":
                    self.model.odpowiedzi["zmiana"] = {"propozycja": BEZ_PRACUJ, "zdanie": "Pomijam Pracuj.pl.",
                                                       "sprzecznosc": "", "dopytaj": ""}
                self.kroki(**p["kroki"])
                if p["zmiana"] == "bez Pracuj.pl":
                    self.post(akcja="napisz", tekst="bez Pracuj.pl")
                elif p["zmiana"] == "portale":
                    self.post(odp="podsumowanie=portale")
                    zostaja = [n for n, _ in rz.uks.PORTALE if n not in p["wyl"]]
                    self.post(odp="gotowe", wyb__portale=zostaja)
                podsumowanie = self.ostatnia()["tekst"]
                if "pracuj" in p["wyl"]:
                    self.assertNotIn("- Pracuj.pl:", podsumowanie)
                if set(rz.zagraniczne()) <= set(p["wyl"]):
                    self.assertNotIn("- Zagraniczne portale", podsumowanie)
                self.zapisz()
                self.sprawdz_po_zapisie(p["wyl"])

    def test_wlaczony_portal_bez_fraz_dalej_jest_bledem(self):
        """Kontrprzykład: włączone Pracuj.pl bez fraz nadal nie przechodzi czytnika czujki."""
        surowe = {"portale": {"pracuj": {"wlaczony": True, "frazy": []}, "linkedin": {"wlaczony": False}}}
        with self.assertRaisesRegex(ck.BladKonfiguracji, "portale.pracuj: brak fraz"):
            ck.sprawdz({**surowe, "agregatory": {"frazy": ["accountant"]}})
        surowe["portale"]["pracuj"]["wlaczony"] = False
        self.assertTrue(ck.sprawdz({**surowe, "agregatory": {"frazy": ["accountant"]}}))

    def test_kod_nie_ma_domyslnych_fraz(self):
        self.assertEqual((ck.FRAZY_AGREGATOROW, ck.DOMYSLNE["pracuj"]["frazy"]), ([], []))
        po = rz.uk.po_nazwie()
        self.assertEqual((po["portale.pracuj.frazy"].domyslna, po["agregatory.frazy"].domyslna), ([], []))

    def test_blad_pliku_przy_podsumowaniu_nie_wywraca_rozmowy(self):
        self.kroki(zagranica="tak")
        r = rs.wczytaj(self.kon)
        with mock.patch.object(rz.sz, "wczytaj", side_effect=us.BladPliku("zły plik")):
            self.assertEqual(rz.usuwane(self.kon, r), ([], []))
            self.assertTrue(rz.podsumowanie(self.kon, r).endswith("Zmienić coś, czy zapisuję?"))


class TestOdpowiedziPisane(Podstawa):
    """Reguła: pisana odpowiedź zapisuje wszystkie podane składniki i dopytuje tylko o brakujące."""

    def do_stawki(self):
        strona_start.strona(self.w, 2)
        with rs.zmien(self.kon) as r:
            r["odpowiedzi"].update(obszary=["Księgowość"], cv_0="tak", poziom=["specjalista"], tryb=["zdalna"])
            r["wiadomosci"][-1]["wybrane"] = []
            sr._dalej(r)
        self.assertEqual(self.ostatnia()["pytanie"]["slot"], "stawka")

    def odp(self):
        return rs.wczytaj(self.kon)["odpowiedzi"]

    def test_kwota_z_waluta_i_rozliczeniem(self):
        przypadki = (
            ("3000 EUR", {"stawka": 3000, "waluta": "EUR"}, "3000 EUR brutto czy netto?", ["rozliczenie"]),
            ("9000 PLN", {"stawka": 9000, "waluta": "PLN"}, "9000 PLN brutto czy netto?", ["rozliczenie"]),
            ("9000 zł netto", {"stawka": 9000, "waluta": "PLN", "rozliczenie": "netto"}, "", []),
            ("12 000 netto", {"stawka": 12000, "rozliczenie": "netto"}, "12000 w jakiej walucie?", ["waluta"]),
            ("9000", {"stawka": 9000}, "9000 w jakiej walucie i jak liczone?", ["waluta", "rozliczenie"]),
        )
        for tekst, oczekiwane, pytanie, wiersze in przypadki:
            with self.subTest(tekst):
                self.setUp()
                self.do_stawki()
                self.assertEqual(self.post(akcja="napisz", tekst=tekst).kod, 303)
                odp = self.odp()
                self.assertEqual({k: odp[k] for k in ("stawka", "waluta", "rozliczenie") if k in odp}, oczekiwane)
                ost = self.ostatnia()
                if pytanie:
                    self.assertTrue(ost["tekst"].endswith(pytanie), ost["tekst"])
                    self.assertEqual([w["pole"] for w in ost["pytanie"]["wiersze"]], wiersze)
                else:
                    self.assertEqual(ost["pytanie"]["slot"], "umowa")
                self.assertNotIn("odpowiedz", [r for r, _ in self.model.zapytania])  # liczbę i walutę czyta kod

    def test_wartosc_spoza_zakresu_nie_przechodzi(self):
        self.do_stawki()
        self.model.odpowiedzi["odpowiedz"] = {"ustawienia": {"stawka": 99_000_000}, "zdanie": "Ustawiam.", "dopytaj": ""}
        self.post(akcja="napisz", tekst="99000000 PLN")
        self.assertNotIn("stawka", self.odp())
        self.assertEqual(self.ostatnia()["pytanie"]["slot"], "stawka")
        self.assertEqual(rp.z_tekstu("dojazd", "50000 km", {"odpowiedzi": {}}), None)

    def test_model_ustawia_stawke_i_walute_a_pytanie_o_rozliczenie_zostaje(self):
        self.do_stawki()
        self.model.odpowiedzi["odpowiedz"] = {"ustawienia": {"stawka": 5000, "waluta": "EUR"},
                                              "zdanie": "Ustawiam próg 5000 EUR.", "dopytaj": ""}
        self.post(akcja="napisz", tekst="co najmniej pięć tysięcy euro")
        self.assertEqual((self.odp()["stawka"], self.odp()["waluta"]), (5000, "EUR"))
        self.assertNotIn("rozliczenie", self.odp())  # bez cichego „brutto”
        self.assertEqual([w["pole"] for w in self.ostatnia()["pytanie"]["wiersze"]], ["rozliczenie"])
        self.post(odp="rozliczenie=netto")
        self.assertEqual(self.odp()["rozliczenie"], "netto")
        self.assertEqual(self.ostatnia()["pytanie"]["slot"], "umowa")

    def test_klik_waluty_potem_pisane_rozliczenie_nie_gubi_waluty(self):
        self.do_stawki()
        self.post(akcja="napisz", tekst="9000")
        self.post(odp="waluta=EUR")
        self.post(akcja="napisz", tekst="netto")
        self.assertEqual((self.odp()["waluta"], self.odp()["rozliczenie"]), ("EUR", "netto"))
        self.assertEqual(self.ostatnia()["pytanie"]["slot"], "umowa")
        pyt_waluty = next(m for m in rs.wczytaj(self.kon)["wiadomosci"] if (m.get("pytanie") or {}).get("slot") == "waluta")
        self.assertEqual(pyt_waluty["wybrane"], ["EUR"])  # klik zostaje zaznaczony w historii

    def test_pisany_dojazd_z_km(self):
        strona_start.strona(self.w, 2)
        with rs.zmien(self.kon) as r:
            r["odpowiedzi"].update(obszary=["Księgowość"], cv_0="tak", poziom=["specjalista"], tryb=["hybrydowa"],
                                   miasto="Poznań", miasto_dopelniacz="Poznania")
            r["wiadomosci"][-1]["wybrane"] = []
            sr._dalej(r)
        self.post(akcja="napisz", tekst="35 km")
        self.assertEqual(self.odp()["dojazd"], 35)
        self.assertTrue(any(m["tekst"].startswith("Ustawiam dojazd do 35 km od Poznania.") for m in rs.wczytaj(self.kon)["wiadomosci"]))
        self.assertIsNone(rp.z_tekstu("dojazd", "35 EUR", {"odpowiedzi": {}}))  # waluta przy dojeździe idzie do modelu


class TestKazdaUmowa(Podstawa):
    def test_kazda_zaznaczona_w_historii(self):
        strona_start.strona(self.w, 2)
        with rs.zmien(self.kon) as r:
            r["odpowiedzi"].update(obszary=["Księgowość"], cv_0="tak", poziom=["specjalista"], tryb=["hybrydowa"],
                                   miasto="Poznań", dojazd=0, stawka=0)
            r["wiadomosci"][-1]["wybrane"] = []
            sr._dalej(r)
        self.assertEqual(self.post(odp="umowa=").kod, 303)
        pyt = next(m for m in rs.wczytaj(self.kon)["wiadomosci"] if (m.get("pytanie") or {}).get("slot") == "umowa")
        self.assertEqual(pyt["wybrane"], [""])
        self.assertEqual(rs.wczytaj(self.kon)["odpowiedzi"]["umowa"], [])
        html = strona_start.strona(self.w, 2)
        self.assertIn('<span class="cv-agent-chip kr-wyb">✓ Każda</span>', html)
        self.assertIn('<span class="cv-agent-chip">Umowa o pracę</span>', html)


class TestBrakModeluPoRozpoczeciu(Podstawa):
    """Reguła: brak potwierdzonego modelu w każdym stanie rozmowy pokazuje odsyłacz do „Model AI” i nie pokazuje aktywnych kontrolek."""

    def setUp(self):
        super().setUp()
        self._migawka = {p.name: p.read_bytes() for p in self.config.iterdir() if p.is_file()}

    def _resetuj(self):
        for p in list(self.config.iterdir()):
            if p.is_file():
                p.unlink()
        for nazwa, bajty in self._migawka.items():
            (self.config / nazwa).write_bytes(bajty)
        self.model.zapytania.clear()

    def _sprawdz_zablokowany_ekran(self, html: str, *, ma_historie: bool):
        self.assertIn(sr.BEZ_MODELU, html)
        self.assertIn('href="start/3"', html)
        self.assertIn("Przejdź do kroku „Model AI”", html)
        cialo = html.split('class="step-stage"', 1)[1]
        self.assertNotIn("<textarea", cialo)
        self.assertNotIn('name="akcja"', cialo)
        self.assertNotIn('name="odp"', cialo)
        self.assertNotIn('type="checkbox"', cialo)
        self.assertNotIn('for="kr-rozmowa-tekst"', cialo)
        if ma_historie:
            self.assertIn("Cześć Anno, przeczytałem Twoje CV.", cialo)

    def _przygotuj_stan(self, stan: str):
        if stan == "przed_pierwsza_wiadomoscia":
            return False
        strona_start.strona(self.w, 2)
        if stan == "pytanie_wielokrotne":
            return True
        if stan == "czesciowy_wybor_waluty":
            with rs.zmien(self.kon) as r:
                r["odpowiedzi"].update(obszary=["Księgowość"], cv_0="tak", poziom=["specjalista"], tryb=["zdalna"], stawka=9000)
                r["wiadomosci"][-1]["wybrane"] = []
                sr._dalej(r)
            self.post(odp="waluta=EUR")
            return True
        if stan == "blad_z_ponow":
            with rs.zmien(self.kon) as r:
                r["blad"] = "Asystent nie odpowiedział (limit)."
            return True
        self.rozmowa_do_podsumowania()
        if stan == "podsumowanie":
            return True
        if stan == "sprzecznosc":
            self.post(akcja="napisz", tekst="Dodaj jeszcze kontroling.")
            return True
        if stan == "wybor_portali":
            self.post(odp="podsumowanie=portale")
            return True
        if stan == "zapisana":
            self.post(odp="podsumowanie=zapisz")
            return True
        raise AssertionError(stan)

    def test_cofniecie_modelu_w_kazdym_stanie_rozmowy(self):
        stany = (
            "przed_pierwsza_wiadomoscia",
            "pytanie_wielokrotne",
            "czesciowy_wybor_waluty",
            "blad_z_ponow",
            "podsumowanie",
            "sprzecznosc",
            "wybor_portali",
            "zapisana",
        )
        for stan in stany:
            with self.subTest(stan):
                self._resetuj()
                ma_historie = self._przygotuj_stan(stan)
                ss.zapisz_polaczenie(self.kon, None)

                html = strona_start.strona(self.w, 2)
                self._sprawdz_zablokowany_ekran(html, ma_historie=ma_historie)
                if stan == "czesciowy_wybor_waluty":
                    self.assertIn('<span class="cv-agent-chip kr-wyb">✓ EUR</span>', html)

                # Przestarzały POST (klik przycisku, wysłanie tekstu, ponowienie) zwraca 409 z tym samym odsyłaczem do „Model AI”.
                for pola in (dict(odp="gotowe"), dict(akcja="napisz", tekst="hej"), dict(akcja="ponow")):
                    odp = self.post(**pola)
                    self.assertEqual(odp.kod, 409, (stan, pola))
                    self._sprawdz_zablokowany_ekran(odp.tresc, ma_historie=ma_historie)

                # Nawigacja „Wstecz” działa zawsze; „Dalej” działa, gdy rozmowa była już zapisana.
                self.assertEqual(self.post(wstecz="1").kod, 303)
                self.assertEqual(self.post().kod, 303 if stan == "zapisana" else 409)

                # Fragment odświeżania zatrzymuje odpytywanie i odświeża ekran bez aktywnych przycisków.
                frag = strona_start.fragment(self.w, ["2"])
                self.assertFalse(frag["dalej"])
                self.assertTrue(frag.get("odswiez_ekran"))
                self.assertNotIn('name="odp"', frag["html"])
                self.assertNotIn('name="akcja"', frag["html"])

                # Kontrprzykład: po ponownym połączeniu modelu pole pisania wraca, a odsyłacz znika.
                ss.zapisz_polaczenie(self.kon, "claude-cli", "Działa.")
                html_ok = strona_start.strona(self.w, 2)
                self.assertNotIn(sr.BEZ_MODELU, html_ok)
                self.assertNotIn("Przejdź do kroku „Model AI”", html_ok)
                self.assertIn("<textarea", html_ok)

    def test_rozne_przyczyny_utraty_polaczenia_z_modelem(self):
        """Cofnięcie potwierdzenia, zmiana dostawcy w modele.toml i brak pliku modele.toml działają tak samo."""
        def cofnij():
            ss.zapisz_polaczenie(self.kon, None)

        def inny_dostawca():
            (self.config / "modele.toml").write_text('[model]\ndostawca = "chatgpt"\n', encoding="utf-8")

        def uszkodzony_modele():
            (self.config / "modele.toml").write_text("[model\n", encoding="utf-8")

        for nazwa, akcja in (("cofniecie", cofnij), ("inny_dostawca", inny_dostawca), ("zly_modele", uszkodzony_modele)):
            with self.subTest(nazwa):
                self._resetuj()
                strona_start.strona(self.w, 2)
                akcja()
                self._sprawdz_zablokowany_ekran(strona_start.strona(self.w, 2), ma_historie=True)


class TestRozstrzygniecieSprzecznosci(Podstawa):
    """Reguła 3: sprzeczność z CV tworzy rozstrzygnięcie przez `automat/rozstrzygniecia.py`, a wygląd rozmowy zostaje 1:1 z makietą."""

    def setUp(self):
        super().setUp()
        self._migawka = {p.name: p.read_bytes() for p in self.config.iterdir() if p.is_file()}

    def _resetuj(self):
        for p in list(self.config.iterdir()):
            if p.is_file():
                p.unlink()
        for nazwa, bajty in self._migawka.items():
            (self.config / nazwa).write_bytes(bajty)
        self.model.zapytania.clear()

    def test_sprzecznosc_tworzy_rozstrzygniecie_i_zapisuje_decyzje_wlasciciela(self):
        przypadki = (
            ("przycisk_tak", dict(odp="sprzecznosc=tak"), "tak", True, True),
            ("przycisk_nie", dict(odp="sprzecznosc=nie"), "nie", False, False),
            ("tekst_tak", dict(akcja="napisz", tekst="tak"), "tak", True, True),
            ("tekst_nie", dict(akcja="napisz", tekst="nie dodawaj"), "nie", False, False),
            ("inna_prosba_zastepuje", dict(akcja="napisz", tekst="Dodaj też rozliczenia podatkowe"), "zastąpione", False, False),
        )
        for nazwa, odpowiedz_pola, oczekiwana_odp, dodano_kontroling, zapisano in przypadki:
            with self.subTest(nazwa):
                self._resetuj()
                if nazwa == "inna_prosba_zastepuje":
                    self.model.odpowiedzi["zmiana"] = {
                        "propozycja": {**FRAZY, "pracuj": [*FRAZY["pracuj"], "kontroling"]},
                        "zdanie": "Dodaję kontroling.",
                        "sprzecznosc": "W Twoim CV nie ma kontrolingu. Dodać mimo to?",
                        "dopytaj": "",
                    }
                self.rozmowa_do_podsumowania()
                self.assertEqual(self.post(akcja="napisz", tekst="Dodaj jeszcze kontroling.").kod, 303)

                r_przed = rs.wczytaj(self.kon)
                otwarte = roz.otwarte(r_przed.get("rozstrzygniecia") or [], krok="kreator_szukanie")
                self.assertEqual(len(otwarte), 1)
                wpis = otwarte[0]
                self.assertEqual(wpis["dokument"], "CV")
                self.assertEqual(wpis["rodzaj"], "sprzecznosc_cv")
                self.assertEqual(wpis["sporna_rzecz"], "Dodaj jeszcze kontroling.")
                self.assertIn("kontroling", wpis["z_czym_sie_kloci"]["uwaga_filtra"])
                self.assertEqual(
                    [(o["dzialanie"], o["etykieta"]) for o in wpis["odpowiedzi"]],
                    [("tak", "Dodaj mimo to"), ("nie", "Nie dodawaj")],
                )
                # Wygląd rozmowy bez osobnej karty rozstrzygnięcia poza oknem rozmowy.
                html = strona_start.strona(self.w, 2)
                self.assertIn('value="sprzecznosc=tak"', html)
                self.assertIn('value="sprzecznosc=nie"', html)
                self.assertNotIn("rozstrzygniecie-karta", html)

                if nazwa == "inna_prosba_zastepuje":
                    self.model.odpowiedzi["zmiana"] = {
                        "propozycja": {**FRAZY, "pracuj": [*FRAZY["pracuj"], "rozliczenia podatkowe"]},
                        "zdanie": "Dodaję rozliczenia podatkowe.",
                        "sprzecznosc": "",
                        "dopytaj": "",
                    }
                self.assertEqual(self.post(**odpowiedz_pola).kod, 303)

                r_po = rs.wczytaj(self.kon)
                self.assertEqual(roz.otwarte(r_po["rozstrzygniecia"], krok="kreator_szukanie"), [])
                zamkniete = roz.rozstrzygniete(r_po["rozstrzygniecia"], krok="kreator_szukanie")
                self.assertEqual(len(zamkniete), 1)
                self.assertEqual(zamkniete[0]["odpowiedz"], oczekiwana_odp)
                self.assertTrue(zamkniete[0]["zastosowano"])
                self.assertTrue(zamkniete[0]["kto"])
                self.assertTrue(zamkniete[0]["kiedy"])
                self.assertEqual(r_po["zapisano"], zapisano)
                if dodano_kontroling:
                    self.assertIn("kontroling", self.toml("czujka.toml")["portale"]["pracuj"]["frazy"])
                else:
                    self.assertNotIn("kontroling", r_po["propozycja"]["pracuj"])


if __name__ == "__main__":
    unittest.main()
