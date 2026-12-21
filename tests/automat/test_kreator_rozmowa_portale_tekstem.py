"""Rozmowa „Czego szukasz”: prośba tekstem o portale, także sporna, zgodna z podsumowaniem i zapisem (poprawki po przeglądzie 825f68b).

Zmyślona księgowa i atrapa modelu z `test_kreator_rozmowa`; wywołania funkcji w procesie testu, bez serwera HTTP.

Reguła: prośba tekstem o dodanie albo zdjęcie portalu (zagranicznych po „Nie, tylko polskie” albo po „Tak”, portalu
wyłączonego wcześniej w „Zmień portale”) uzgadnia zgodę na zagranicę, kraje, włączone portale i frazy jak „Zmień
portale” albo asystent mówi jednym zdaniem, że tego tekstem nie ustawi. Dotyczy zmiany od razu i zmiany spornej po
„Dodaj mimo to”; wiadomość nigdy nie twierdzi, że coś ustawiła, gdy podsumowanie i `czujka.toml` pokazują odwrotnie.
"""

import tomllib

from test_kreator_rozmowa_liczby_zagranica import ZAGR_POMINIETE, zmiana
from test_kreator_rozmowa_spojnosc import BEZ_ZAGRANICY, FRAZY, Wspolne

from automat import start_rozmowa_koniec as rk
from automat import start_rozmowa_portale as rpt
from automat import start_rozmowa_stan as rs
from automat import start_rozmowa_zapis as rz
from automat import ustawienia_klucze_szukanie as uks
from czujka import konfiguracja as ck

DODAJ_ZAGR = "W odpowiedzi wybrałaś tylko polskie oferty. Dodać mimo to?"


def sporna(propozycja, zdanie, zagranica="", sprzecznosc=DODAJ_ZAGR, wlacz=()):
    return {**zmiana(propozycja, zdanie, zagranica), "sprzecznosc": sprzecznosc, "wlacz": list(wlacz)}


class Sprawdzenia(Wspolne):
    def zapis_zgodny(self, zagr: bool):
        """`czujka.toml` po zapisie: portale zagraniczne, kraje i zgoda tak jak w rozmowie; czujka wczytuje plik."""
        c, r = tomllib.loads(self.czujka()), rs.wczytaj(self.kon)
        wl = rz.wlaczone(r)
        for n in uks.NAZWY_PORTALI:
            self.assertEqual(c["portale"][n]["wlaczony"], wl[n], n)
        self.assertEqual(any(wl[n] for n in rz.zagraniczne()), zagr)
        self.assertEqual(r["odpowiedzi"]["zagranica"], "tak" if zagr else "nie")
        self.assertEqual(c["filtry"]["kraje_ok"], list(rz.KRAJE_ZAGRANICA if zagr else rz.KRAJE_POLSKA))
        self.assertTrue(ck.wczytaj(str(self.config / "czujka.toml")))

    def spor(self, w, tekst):
        self.model.odpowiedzi["zmiana"] = w
        self.assertEqual(self.post(akcja="napisz", tekst=tekst).kod, 303)
        self.assertEqual(self.ostatnia()["pytanie"]["slot"], "sprzecznosc")
        self.assertEqual(len(self.otwarte()), 1)
        self.assertEqual(self.post().kod, 409)  # bez decyzji „Dalej” czeka


class TestSporOZagranice(Sprawdzenia):
    """Przypadek 1: „Dodaj mimo to” po sprzeczności z odpowiedzią o zagranicę uzgadnia zgodę, kraje i portale."""

    def test_dodaj_zagraniczne_po_tylko_polskie(self):
        for nazwa, tryb, zagranica in (("po_nie", ("zdalna",), "nie"), ("hybrydowa_bez_pytania", ("hybrydowa",), "")):
            with self.subTest(nazwa):
                self.setUp()
                self.model.odpowiedzi["frazy"] = BEZ_ZAGRANICY
                self.kroki(tryb=tryb, zagranica=zagranica or "nie")
                self.spor(sporna(FRAZY, "Dodaję portale zagraniczne.", "tak"), "dodaj też portale zagraniczne")
                self.assertEqual(self.post(odp="sprzecznosc=tak").kod, 303)
                self.assertTrue(self.ostatnia()["tekst"].startswith("Dodane i zapisane."), self.ostatnia()["tekst"])
                self.assertEqual(self.otwarte(), [])
                self.zapis_zgodny(True)
                self.assertEqual(self.post().kod, 303)

    def test_bez_zagranicznych_po_tak(self):
        self.kroki(zagranica="tak")
        self.spor(sporna(BEZ_ZAGRANICY, "Pomijam portale zagraniczne.", "nie"), "bez zagranicznych")
        self.assertEqual(self.post(odp="sprzecznosc=tak").kod, 303)
        self.assertTrue(self.ostatnia()["tekst"].startswith("Dodane i zapisane."))
        self.zapis_zgodny(False)

    def test_dodaj_mimo_to_ktorego_nie_da_sie_ustawic(self):
        """Model pominął wszystkie portale zagraniczne: zamiast „Dodane i zapisane.” zdanie z odesłaniem, bez zapisu."""
        self.model.odpowiedzi["frazy"] = BEZ_ZAGRANICY
        self.kroki(zagranica="nie")
        czujka = self.czujka()
        self.spor(sporna({**ZAGR_POMINIETE, "zagraniczne": ["accountant"]}, "Dodaję portale zagraniczne.", "tak"), "dodaj zagraniczne")
        self.assertEqual(self.post(odp="sprzecznosc=tak").kod, 303)
        m = self.ostatnia()
        zdanie, pod = m["tekst"].split("\n\n", 1)
        self.assertEqual(zdanie, rk.NIE_TEKSTEM)
        self.assertNotIn("Dodane i zapisane", m["tekst"])
        self.assertIn("Pomijam portale zagraniczne", pod)
        self.assertEqual(m["pytanie"]["slot"], "podsumowanie")
        self.assertEqual(self.czujka(), czujka)
        r = rs.wczytaj(self.kon)
        self.assertEqual(r["odpowiedzi"]["zagranica"], "nie")
        self.assertEqual(r["propozycja"]["zagraniczne"], [])  # frazy sprzed prośby
        self.zapisz()
        self.zapis_zgodny(False)

    def test_kontrprzyklad_nie_dodawaj(self):
        self.model.odpowiedzi["frazy"] = BEZ_ZAGRANICY
        self.kroki(zagranica="nie")
        self.spor(sporna(FRAZY, "Dodaję portale zagraniczne.", "tak"), "dodaj też portale zagraniczne")
        self.assertEqual(self.post(odp="sprzecznosc=nie").kod, 303)
        self.assertIn("Nie dodaję", self.ostatnia()["tekst"])
        self.zapisz()
        self.zapis_zgodny(False)


class TestNieTekstemZastepujeZdanie(Sprawdzenia):
    """Przypadek 2: przy odesłaniu do „Zmień portale” zdanie modelu „Dodaję…” znika, a frazy zagraniczne wracają."""

    def test_zdanie_zastapione_i_frazy_przywrocone(self):
        przypadki = (
            ("zgoda_pusta_z_frazami", zmiana(FRAZY, "Dodaję portale zagraniczne.")),
            ("tak_wszystkie_pominiete", zmiana({**ZAGR_POMINIETE, "zagraniczne": ["accountant"]}, "Dodaję portale zagraniczne.", "tak")),
        )
        for nazwa, w in przypadki:
            with self.subTest(nazwa):
                self.setUp()
                self.model.odpowiedzi["frazy"] = BEZ_ZAGRANICY
                self.kroki(zagranica="nie")
                self.model.odpowiedzi["zmiana"] = w
                self.assertEqual(self.post(akcja="napisz", tekst="dodaj też portale zagraniczne").kod, 303)
                zdanie, pod = self.ostatnia()["tekst"].split("\n\n", 1)
                self.assertEqual(zdanie, rk.NIE_TEKSTEM)
                self.assertIn("Pomijam portale zagraniczne", pod)
                self.assertEqual(rs.wczytaj(self.kon)["propozycja"]["zagraniczne"], [])
                self.zapisz()
                self.zapis_zgodny(False)


BEZ_RECZNIE = [n for n in uks.NAZWY_PORTALI if n not in ("pracuj", "justjoin", "n8n_zlecenia")]


class TestPortalWylaczonyPrzyciskiem(Sprawdzenia):
    """Przypadek 3: portal wyłączony w „Zmień portale” włączony tekstem albo zdanie z odesłaniem; inna zmiana działa."""

    def do_wylaczonego_pracuj(self):
        self.kroki(zagranica="tak")
        self.portale(BEZ_RECZNIE)
        self.assertIn("Nie szukam w: Pracuj.pl", self.ostatnia()["tekst"])

    def wynik(self):
        zdanie, pod = self.ostatnia()["tekst"].split("\n\n", 1)
        return zdanie, pod

    def test_dodaj_pracuj_wlacza_portal(self):
        self.do_wylaczonego_pracuj()
        self.model.odpowiedzi["zmiana"] = {**zmiana(FRAZY, "Włączam Pracuj.pl."), "wlacz": ["pracuj"]}
        self.assertEqual(self.post(akcja="napisz", tekst="dodaj Pracuj.pl").kod, 303)
        zdanie, pod = self.wynik()
        self.assertEqual(zdanie, "Włączam Pracuj.pl.")
        self.assertNotIn("Nie szukam w: Pracuj.pl", pod)
        self.zapisz()
        self.assertTrue(tomllib.loads(self.czujka())["portale"]["pracuj"]["wlaczony"])
        self.zapis_zgodny(True)
        _, tresc = self.model.zapytania[-1]
        self.assertIn("<portale>", tresc)  # model zna ręczny wybór portali

    def test_model_nie_wlaczyl_portalu_bez_zmian(self):
        self.do_wylaczonego_pracuj()
        self.model.odpowiedzi["zmiana"] = zmiana(FRAZY, "Włączam Pracuj.pl.")
        self.assertEqual(self.post(akcja="napisz", tekst="dodaj Pracuj.pl").kod, 303)
        zdanie, pod = self.wynik()
        self.assertEqual(zdanie, rpt.BEZ_ZMIAN)  # zdanie modelu nie trafia do wiadomości
        self.assertIn("Nie szukam w: Pracuj.pl", pod)
        self.zapisz()
        self.assertFalse(tomllib.loads(self.czujka())["portale"]["pracuj"]["wlaczony"])

    def test_inna_zmiana_bez_fraz_wylaczonego_pracuj(self):
        """Model zwraca pracuj=[] dla ręcznie wyłączonego Pracuj.pl: zmiana przechodzi, bez błędu asystenta."""
        self.do_wylaczonego_pracuj()
        nowe = {**FRAZY, "pracuj": [], "rdzen": [*FRAZY["rdzen"], "kontroling*"]}
        self.model.odpowiedzi["zmiana"] = zmiana(nowe, "Dodaję kontroling do słów tytułu.")
        self.assertEqual(self.post(akcja="napisz", tekst="dodaj kontroling").kod, 303)
        r = rs.wczytaj(self.kon)
        self.assertEqual(r["blad"], "")
        self.assertEqual(self.wynik()[0], "Słowa tytułu na portalach bez wyszukiwarki: dodaję „kontroling…”.")
        self.assertIn("kontroling*", r["propozycja"]["rdzen"])
        self.zapisz()
        self.assertFalse(tomllib.loads(self.czujka())["portale"]["pracuj"]["wlaczony"])
        self.assertTrue(ck.wczytaj(str(self.config / "czujka.toml")))

    def test_bez_portalu_ktorego_model_nie_wylaczyl(self):
        self.kroki(zagranica="tak")
        self.model.odpowiedzi["zmiana"] = zmiana(FRAZY, "Pomijam Pracuj.pl.")
        self.assertEqual(self.post(akcja="napisz", tekst="bez Pracuj.pl").kod, 303)
        self.assertEqual(self.wynik()[0], rpt.BEZ_ZMIAN)

    def test_kontrprzyklad_zdanie_o_zmienionym_portalu_zostaje(self):
        self.kroki(zagranica="tak")
        bez = {**FRAZY, "pomijam": [*FRAZY["pomijam"], {"portal": "pracuj", "powod": "tak chcesz"}]}
        self.model.odpowiedzi["zmiana"] = zmiana(bez, "Pomijam Pracuj.pl i dodaję kontroling.")
        self.assertEqual(self.post(akcja="napisz", tekst="bez Pracuj.pl").kod, 303)
        self.assertEqual(self.wynik()[0], "Wyłączam Pracuj.pl.")  # wiadomość z faktycznej zmiany, bez zdania modelu
        self.zapisz()
        self.assertFalse(tomllib.loads(self.czujka())["portale"]["pracuj"]["wlaczony"])

    def test_nieustawione_z_pol_modelu(self):
        wl = {n: True for n in uks.NAZWY_PORTALI}
        po = {**wl, "himalayas": False}
        self.assertEqual(rpt._nieustawione({"himalayas"}, set(), po), [rpt.NIE_WLACZE.format("Himalayas")])
        self.assertEqual(rpt._nieustawione(set(), {"pracuj"}, wl), [rpt.NIE_WYLACZE.format("Pracuj.pl")])
        self.assertEqual(rpt._nieustawione(set(), {"himalayas"}, po), [])
