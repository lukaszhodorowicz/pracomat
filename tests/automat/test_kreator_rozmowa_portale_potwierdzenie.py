"""Rozmowa „Czego szukasz”: zdanie o portalach z faktycznej zmiany ustawień (poprawki po przeglądzie c31a372).

Zmyślona księgowa i atrapa modelu z `test_kreator_rozmowa`; wywołania funkcji w procesie testu, bez serwera HTTP.

1. Prośba o wskazany portal zagraniczny włącza tylko jego: pozostałe portale wyłączone przez osobę zostają wyłączone,
   a zgoda na zagranicę i kraje wynikają z końcowego wyboru. Całą grupę włącza tylko prośba o grupę.
2. Wiadomość asystenta powstaje z różnicy stanu, nie ze zdania modelu: gdy pole modelu prosi o stan, którego nie ma
   („Wykluczam LinkedIn.” z LinkedInem w `pomijam`), asystent odsyła do „Zmień portale”, od razu i po „Dodaj mimo to”.
   Wszystkie przypadki z przeglądów sprawdza `test_kreator_rozmowa_wiadomosc_z_roznicy`.
"""

import tomllib

from test_kreator_rozmowa_liczby_zagranica import zmiana
from test_kreator_rozmowa_portale_tekstem import Sprawdzenia
from test_kreator_rozmowa_spojnosc import BEZ_ZAGRANICY, FRAZY

from automat import start_rozmowa_portale as rpt
from automat import start_rozmowa_stan as rs
from automat import start_rozmowa_zapis as rz
from automat import ustawienia_klucze_szukanie as uks

RECZNIE = ["linkedin", "pracuj", "jobicy"]


def z_wlacz(w: dict, wlacz) -> dict:
    return {**w, "wlacz": list(wlacz)}


class Pomoc(Sprawdzenia):
    def zdanie(self) -> str:
        return self.ostatnia()["tekst"].split("\n\n", 1)[0]

    def wlaczone_w_pliku(self) -> set:
        c = tomllib.loads(self.czujka())
        return {n for n in uks.NAZWY_PORTALI if c["portale"][n]["wlaczony"]}

    def napisz(self, w: dict, tekst: str, *, sporem: bool):
        """Prośba od razu albo jako spór z CV rozstrzygnięty „Dodaj mimo to”."""
        if sporem:
            self.spor({**w, "sprzecznosc": "To kłóci się z wcześniejszą odpowiedzią. Dodać mimo to?"}, tekst)
            self.assertEqual(self.post(odp="sprzecznosc=tak").kod, 303)
        else:
            self.model.odpowiedzi["zmiana"] = w
            self.assertEqual(self.post(akcja="napisz", tekst=tekst).kod, 303)


class TestWskazanyPortalZagraniczny(Pomoc):
    """Przypadek 1: „dodaj też Himalayas” włącza Himalayas, a nie całą grupę."""

    def test_reczny_wybor_zostaje(self):
        for sporem in (False, True):
            with self.subTest(sporem=sporem):
                self.setUp()
                self.kroki(zagranica="tak")
                self.portale(RECZNIE)
                self.napisz(z_wlacz(zmiana(FRAZY, "Dodaję też Himalayas.", "tak"), ["himalayas"]), "dodaj też Himalayas", sporem=sporem)
                self.assertNotIn("nie włączę", self.ostatnia()["tekst"])
                if not sporem:
                    self.assertEqual(self.zdanie(), "Włączam Himalayas.")
                    self.zapisz()
                self.assertEqual(self.wlaczone_w_pliku(), {*RECZNIE, "himalayas"})
                self.zapis_zgodny(True)

    def test_po_tylko_polskie_jeden_portal(self):
        for sporem in (False, True):
            with self.subTest(sporem=sporem):
                self.setUp()
                self.model.odpowiedzi["frazy"] = BEZ_ZAGRANICY
                self.kroki(zagranica="nie")
                w = z_wlacz(zmiana({**FRAZY, "pomijam": []}, "Dodaję Himalayas.", "tak"), ["himalayas"])
                self.napisz(w, "dodaj Himalayas", sporem=sporem)
                if not sporem:
                    zdanie = self.zdanie()  # pomijam=[] włącza też Just Join IT: zdanie mówi o każdej faktycznej zmianie
                    self.assertEqual(zdanie, "Włączam Himalayas i Just Join IT. Zagraniczne portale z pracą zdalną: dodaję „accountant”, "
                                             "„payroll”. Szukam też ofert zagranicznych z pracą zdalną z Polski.")
                    self.zapisz()
                wl = rz.wlaczone(rs.wczytaj(self.kon))
                self.assertEqual([n for n in rz.zagraniczne() if wl[n]], ["himalayas"])
                self.zapis_zgodny(True)

    def test_kontrprzyklad_prosba_o_grupe_wlacza_wszystkie(self):
        self.model.odpowiedzi["frazy"] = BEZ_ZAGRANICY
        self.kroki(zagranica="nie")
        self.napisz(zmiana({**FRAZY, "pomijam": []}, "Dodaję portale zagraniczne.", "tak"), "dodaj zagraniczne", sporem=False)
        self.zapisz()
        wl = rz.wlaczone(rs.wczytaj(self.kon))
        self.assertTrue(all(wl[n] for n in rz.zagraniczne()))
        self.zapis_zgodny(True)


class TestPotwierdzenieZFaktycznejZmiany(Pomoc):
    """Przypadek 2: fałszywe potwierdzenie modelu zastępuje odesłanie do „Zmień portale”, stan bez zmian."""

    def sprawdz(self, przygotuj, w, tekst, oczekiwane, portal, wlaczony):
        for sporem in (False, True):
            with self.subTest(tekst, sporem=sporem):
                self.setUp()
                przygotuj(self)
                self.zapisz()
                czujka, r = self.czujka(), rs.wczytaj(self.kon)
                self.napisz(w, tekst, sporem=sporem)
                m = self.ostatnia()
                self.assertEqual(self.zdanie(), oczekiwane)
                self.assertNotIn("Dodane i zapisane", m["tekst"])
                self.assertEqual(m["pytanie"]["slot"], "podsumowanie")
                po = rs.wczytaj(self.kon)
                self.assertEqual(po["propozycja"], r["propozycja"])
                self.assertEqual(po["odpowiedzi"], r["odpowiedzi"])
                self.assertEqual(self.czujka(), czujka)
                self.assertEqual(any(rz.wlaczone(po)[n] for n in portal), wlaczony)

    def test_wykluczam_linkedin(self):
        bez = {**FRAZY, "pomijam": [*FRAZY["pomijam"], {"portal": "linkedin", "powod": "tak chcesz"}]}
        self.sprawdz(lambda t: t.kroki(zagranica="tak"), zmiana(bez, "Wykluczam LinkedIn."), "bez LinkedIna",
                     rpt.NIE_WYLACZE.format("LinkedIn"), ["linkedin"], True)

    def test_kontrprzyklad_zmiana_bez_portali_zostaje(self):
        self.kroki(zagranica="tak")
        nowe = {**FRAZY, "pracuj": [*FRAZY["pracuj"], "główna księgowa"]}
        self.napisz(zmiana(nowe, "Dodaję frazę „główna księgowa” do Pracuj.pl."), "dodaj główna księgowa", sporem=False)
        self.assertEqual(self.zdanie(), "Pracuj.pl: dodaję „główna księgowa”.")
        self.assertIn("główna księgowa", rs.wczytaj(self.kon)["propozycja"]["pracuj"])

    def test_kontrprzyklad_faktyczne_wylaczenie_potwierdzone(self):
        self.kroki(zagranica="tak")
        w = zmiana({**BEZ_ZAGRANICY, "pomijam": [*FRAZY["pomijam"], {"portal": "pracuj", "powod": "tak chcesz"}]},
                   "Wykluczam Pracuj.pl i portale zagraniczne.", "nie")
        self.napisz(w, "bez Pracuj.pl i bez zagranicznych", sporem=False)
        zdanie = self.zdanie()
        self.assertTrue(zdanie.startswith("Wyłączam Pracuj.pl, Himalayas"), zdanie)
        self.assertTrue(zdanie.endswith("Szukam tylko polskich ofert."), zdanie)
        self.zapisz()
        self.assertNotIn("pracuj", self.wlaczone_w_pliku())
        self.zapis_zgodny(False)
