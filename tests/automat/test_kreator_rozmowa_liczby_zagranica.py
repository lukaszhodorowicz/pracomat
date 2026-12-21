"""Rozmowa „Czego szukasz”: liczby z częścią dziesiętną i prośba tekstem o portale zagraniczne (poprawki po przeglądzie 3e67aa7).

Zmyślona księgowa i atrapa modelu z `test_kreator_rozmowa`; wywołania funkcji w procesie testu, bez serwera HTTP.

1. Reguła: pisana odpowiedź ze stawką albo dojazdem, w której liczba ma przecinek albo kropkę dziesiętną, daje poprawną
   wartość albo pytanie doprecyzowujące, nigdy inną liczbę (także gdy odpowiedź przekłada model).
2. Reguła: prośba tekstem o dodanie albo zdjęcie portali zagranicznych uzgadnia zgodę na zagranicę, kraje, włączone
   portale i frazy jak „Zmień portale”, albo asystent mówi, że tego tekstem nie ustawi; zdanie asystenta, podsumowanie
   i `czujka.toml` po „Zapisz” mówią to samo.
"""

import tomllib

from test_kreator_rozmowa_spojnosc import BEZ_ZAGRANICY, FRAZY, Wspolne

from automat import start_rozmowa_koniec as rk
from automat import start_rozmowa_pytania as rp
from automat import start_rozmowa_stan as rs
from automat import start_rozmowa_zapis as rz
from czujka import konfiguracja as ck

R = {"odpowiedzi": {"miasto": "Poznań"}}


class TestLiczbaZCzesciaDziesietna(Wspolne):
    """Reguła 1: z przecinkiem albo kropką dziesiętną poprawna wartość albo pytanie, nigdy inna liczba."""

    DOPYTAJ = (  # (slot, tekst, liczba w pytaniu)
        ("stawka", "4500,50 zł", "4500,50"),
        ("stawka", "8 500,50 zł brutto", "8 500,50"),
        ("stawka", "4.500,50 zł", "4.500,50"),
        ("stawka", "4500.5", "4500.5"),
        ("stawka", "4,5 tys. zł", "4,5"),
        ("dojazd", "35,5 km", "35,5"),
        ("dojazd", "35.5", "35.5"),
    )
    POPRAWNE = (  # (slot, tekst, oczekiwane wartości) — kontrprzykłady: te same znaki w poprawnych liczbach
        ("stawka", "9 000 zł", {"stawka": 9000, "waluta": "PLN"}),
        ("stawka", "9.000", {"stawka": 9000}),
        ("stawka", "8 500,00 zł", {"stawka": 8500, "waluta": "PLN"}),
        ("stawka", "4.500,00 zł", {"stawka": 4500, "waluta": "PLN"}),
        ("stawka", "3000 EUR, netto", {"stawka": 3000, "waluta": "EUR", "rozliczenie": "netto"}),
        ("dojazd", "35 km", {"dojazd": 35}),
    )

    def test_odczyt_liczby(self):
        for slot, tekst, liczba in self.DOPYTAJ:
            with self.subTest(tekst):
                self.assertIsNone(rp.z_tekstu(slot, tekst, R))
                self.assertEqual(rp.ulamek(tekst), liczba)
        for slot, tekst, wartosci in self.POPRAWNE:
            with self.subTest(tekst):
                self.assertEqual(rp.z_tekstu(slot, tekst, R), wartosci)
                self.assertEqual(rp.ulamek(tekst), "")
        for wartosc in (4500.5, "4500,50", "35,5", "4.500,50"):  # wartość z modelu też nie jest zaokrąglana
            with self.subTest(wartosc=wartosc), self.assertRaises(ValueError):
                rp.normalizuj("stawka", wartosc, R)
        self.assertEqual(rp.normalizuj("stawka", 9000.0, R), 9000)

    def do_pytania(self, slot):
        self.kroki(tryb=("hybrydowa",) if slot == "dojazd" else ("zdalna",), stop=slot)
        self.assertEqual(self.ostatnia()["pytanie"]["slot"], slot)

    def test_pisana_odpowiedz_dopytuje(self):
        for slot, tekst, liczba in self.DOPYTAJ:
            with self.subTest(tekst):
                self.setUp()
                self.do_pytania(slot)
                zapytania = len(self.model.zapytania)
                self.assertEqual(self.post(akcja="napisz", tekst=tekst).kod, 303)
                m = self.ostatnia()
                self.assertEqual(m["rola"], "Agent")
                self.assertIn(f"„{liczba}”", m["tekst"])
                self.assertEqual(m["pytanie"]["slot"], slot)  # to samo pytanie z przyciskami
                odp = rs.wczytaj(self.kon)["odpowiedzi"]
                self.assertNotIn(slot, odp)
                self.assertEqual(len(self.model.zapytania), zapytania)  # model nie zgaduje liczby

    def test_kontrprzyklad_poprawna_liczba_ustawiona(self):
        for slot, tekst, wartosci in self.POPRAWNE:
            with self.subTest(tekst):
                self.setUp()
                self.do_pytania(slot)
                self.assertEqual(self.post(akcja="napisz", tekst=tekst).kod, 303)
                odp = rs.wczytaj(self.kon)["odpowiedzi"]
                self.assertEqual({k: odp[k] for k in wartosci}, wartosci)

    def test_model_nie_ustawia_liczby_z_czescia_dziesietna(self):
        """Odpowiedź przekładana przez model (inne pytanie): liczba z ułamkiem daje pytanie, nie próg 450050."""
        self.do_pytania("umowa")
        self.model.odpowiedzi["odpowiedz"] = {"ustawienia": {"umowa": ["UoP"], "stawka": 450050}, "zdanie": "Ustawiam.", "dopytaj": ""}
        self.assertEqual(self.post(akcja="napisz", tekst="tylko UoP i co najmniej 4500,50 zł").kod, 303)
        odp = rs.wczytaj(self.kon)["odpowiedzi"]
        self.assertNotEqual(odp.get("stawka"), 450050)
        self.assertNotIn("umowa", odp)
        self.assertIn("„4500,50”", self.ostatnia()["tekst"])
        self.assertEqual(self.ostatnia()["pytanie"]["slot"], "umowa")

    def test_kontrprzyklad_model_z_pelna_liczba(self):
        self.do_pytania("umowa")
        self.model.odpowiedzi["odpowiedz"] = {"ustawienia": {"umowa": ["UoP"]}, "zdanie": "Ustawiam umowę o pracę.", "dopytaj": ""}
        self.assertEqual(self.post(akcja="napisz", tekst="tylko UoP, 9 000 zł mam już ustawione").kod, 303)
        self.assertEqual(rs.wczytaj(self.kon)["odpowiedzi"]["umowa"], ["UoP"])


def zmiana(propozycja, zdanie, zagranica=""):
    return {"propozycja": propozycja, "zdanie": zdanie, "sprzecznosc": "", "dopytaj": "", "zagranica": zagranica}


ZAGR_POMINIETE = {**BEZ_ZAGRANICY, "pomijam": [*FRAZY["pomijam"], *({"portal": n, "powod": "tak chcesz"} for n in rz.zagraniczne()
                                                                    if n not in ("justjoin", "n8n_zlecenia"))]}


class TestZagranicaTekstem(Wspolne):
    """Reguła 2: zdanie asystenta, podsumowanie i zapis zgodne po prośbie tekstem o portale zagraniczne."""

    def sprawdz(self, zagr: bool, zdanie_ma: str):
        m = self.ostatnia()
        zdanie, pod = m["tekst"].split("\n\n", 1)
        self.assertIn(zdanie_ma, zdanie)
        self.assertEqual("Zagraniczne portale z pracą zdalną" in pod, zagr, pod)
        self.assertEqual("Pomijam portale zagraniczne" in pod, not zagr, pod)
        self.assertEqual(rs.wczytaj(self.kon)["odpowiedzi"]["zagranica"], "tak" if zagr else "nie")
        self.zapisz()
        c = tomllib.loads(self.czujka())
        wl = rz.wlaczone(rs.wczytaj(self.kon))
        for n in rz.zagraniczne():
            self.assertEqual(c["portale"][n]["wlaczony"], wl[n], n)
        self.assertEqual(any(wl[n] for n in rz.zagraniczne()), zagr)
        self.assertEqual(c["filtry"]["kraje_ok"], list(rz.KRAJE_ZAGRANICA if zagr else rz.KRAJE_POLSKA))
        self.assertTrue(ck.wczytaj(str(self.config / "czujka.toml")))

    def test_dodaj_zagraniczne_po_tylko_polskie(self):
        for nazwa, reczne in (("bez_recznego_wyboru", False), ("po_zmien_portale", True)):
            with self.subTest(nazwa):
                self.setUp()
                self.model.odpowiedzi["frazy"] = BEZ_ZAGRANICY
                self.kroki(zagranica="nie")
                if reczne:
                    self.portale(["linkedin", "pracuj"])
                self.model.odpowiedzi["zmiana"] = zmiana(FRAZY, "Dodaję portale zagraniczne.", "tak")
                self.assertEqual(self.post(akcja="napisz", tekst="dodaj też portale zagraniczne").kod, 303)
                self.assertNotIn(rk.NIE_TEKSTEM, self.ostatnia()["tekst"])
                self.sprawdz(True, "Szukam też ofert zagranicznych z pracą zdalną z Polski.")

    def test_kontrprzyklad_model_nie_rozpoznal_prosby(self):
        """Model dał frazy zagraniczne bez zgody na zagranicę: asystent mówi, że tego tekstem nie ustawi."""
        self.model.odpowiedzi["frazy"] = BEZ_ZAGRANICY
        self.kroki(zagranica="nie")
        self.model.odpowiedzi["zmiana"] = zmiana(FRAZY, "Dodaję portale zagraniczne.")
        self.assertEqual(self.post(akcja="napisz", tekst="dodaj też portale zagraniczne").kod, 303)
        self.assertIn(rk.NIE_TEKSTEM, self.ostatnia()["tekst"])
        self.sprawdz(False, rk.NIE_TEKSTEM)

    def test_kontrprzyklad_model_pominal_wszystkie_zagraniczne(self):
        self.model.odpowiedzi["frazy"] = BEZ_ZAGRANICY
        self.kroki(zagranica="nie")
        self.model.odpowiedzi["zmiana"] = zmiana({**ZAGR_POMINIETE, "zagraniczne": ["accountant"]}, "Dodaję portale zagraniczne.", "tak")
        self.assertEqual(self.post(akcja="napisz", tekst="dodaj też portale zagraniczne").kod, 303)
        self.sprawdz(False, rk.NIE_TEKSTEM)

    def test_bez_zagranicznych_po_tak(self):
        przypadki = (
            ("zgoda_nie_od_modelu", zmiana(BEZ_ZAGRANICY, "Pomijam portale zagraniczne.", "nie")),
            ("tylko_pomijam", zmiana(ZAGR_POMINIETE, "Pomijam portale zagraniczne.")),
        )
        for nazwa, w in przypadki:
            for reczne in (False, True):
                with self.subTest(nazwa, reczne=reczne):
                    self.setUp()
                    self.kroki(zagranica="tak")
                    if reczne:
                        self.portale(["linkedin", "pracuj", "himalayas", "jobicy"])
                    self.model.odpowiedzi["zmiana"] = w
                    self.assertEqual(self.post(akcja="napisz", tekst="bez zagranicznych").kod, 303)
                    self.assertNotIn(rk.NIE_TEKSTEM, self.ostatnia()["tekst"])
                    self.sprawdz(False, "Szukam tylko polskich ofert.")

    def test_kontrprzyklad_inna_zmiana_nie_rusza_zagranicy(self):
        self.kroki(zagranica="tak")
        self.model.odpowiedzi["zmiana"] = zmiana({**FRAZY, "pracuj": [*FRAZY["pracuj"], "księgowa zdalnie"]}, "Dodaję frazę.")
        self.assertEqual(self.post(akcja="napisz", tekst="dodaj księgowa zdalnie").kod, 303)
        self.assertNotIn(rk.NIE_TEKSTEM, self.ostatnia()["tekst"])
        self.sprawdz(True, "Pracuj.pl: dodaję „księgowa zdalnie”.")
