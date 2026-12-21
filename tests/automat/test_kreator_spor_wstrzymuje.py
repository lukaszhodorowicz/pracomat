"""Otwarta sprzeczność z CV w rozmowie „Czego szukasz” wstrzymuje zapis, „Dalej” i próbę aż do decyzji człowieka.

Zasada 3 z `CLAUDE.md` i lekcja „spór aż do wyboru”: dopóki czeka pytanie „Dodaj mimo to / Nie dodawaj”, jedyne drogi
naprzód to odpowiedź na nie (przycisk albo tekst tak/nie) albo nowa prośba, która zamyka spór jako „zastąpione”.
Odpowiedź spoza aktywnego pytania (stary ekran, druga karta) jest odrzucana kodem 409, a rozstrzygnięcie zostaje otwarte.
Zmyślona księgowa i atrapa modelu z `test_kreator_rozmowa`; wywołania funkcji w procesie testu, bez serwera HTTP.
"""

from test_kreator_rozmowa import Podstawa

from automat import rozstrzygniecia as roz
from automat import start_rozmowa_koniec as rk
from automat import start_rozmowa_stan as rs
from automat import start_stan as ss
from automat import strona_start

KROK_ROZ = "kreator_szukanie"


class TestSporWstrzymuje(Podstawa):
    def setUp(self):
        super().setUp()
        self._migawka = {p.name: p.read_bytes() for p in self.config.iterdir() if p.is_file()}

    def _resetuj(self):
        for p in list(self.config.iterdir()):
            if p.is_file():
                p.unlink()
        for nazwa, bajty in self._migawka.items():
            (self.config / nazwa).write_bytes(bajty)

    def czujka(self) -> str:
        return (self.config / "czujka.toml").read_text(encoding="utf-8")

    def otwarte(self) -> list:
        return roz.otwarte(rs.wczytaj(self.kon).get("rozstrzygniecia") or [], krok=KROK_ROZ)

    def do_sporu(self, *, zapisz_najpierw: bool) -> None:
        self._resetuj()
        self.rozmowa_do_podsumowania()
        if zapisz_najpierw:
            self.assertEqual(self.post(odp="podsumowanie=zapisz").kod, 303)
            self.assertTrue(rs.wczytaj(self.kon)["zapisano"])
            self.assertIn(2, ss.zrobione(self.kon))
        self.assertEqual(self.post(akcja="napisz", tekst="Dodaj jeszcze kontroling.").kod, 303)
        self.assertEqual(self.ostatnia()["pytanie"]["slot"], "sprzecznosc")
        self.assertEqual(len(self.otwarte()), 1)

    def sprawdz_wstrzymane(self, czujka_przed: str) -> None:
        """Nic nie zapisane, rozstrzygnięcie otwarte, „Dalej” wyłączone i odrzucone, próba nie rusza."""
        r = rs.wczytaj(self.kon)
        self.assertEqual(self.czujka(), czujka_przed)
        self.assertEqual(len(self.otwarte()), 1)
        self.assertTrue(r.get("oczekuje"))
        self.assertFalse(r["zapisano"])
        self.assertEqual(self.ostatnia()["pytanie"]["slot"], "sprzecznosc")
        self.assertNotIn(2, ss.zrobione(self.kon))
        html = strona_start.strona(self.w, 2)
        self.assertIn('value="sprzecznosc=tak"', html)
        dalej = self.post()
        self.assertEqual(dalej.kod, 409)
        self.assertIn("Dodać mimo to?", dalej.tresc)
        self.assertEqual(strona_start.obsluz_post(self.w, ["7"], {"znacznik": [self.w.zn]}).kod, 409)
        self.assertEqual(len(self.otwarte()), 1)

    def test_odpowiedz_spoza_aktywnego_pytania_odrzucona(self):
        """(a) „Dalej” po wcześniejszym zapisie, (b) „Zapisz” i (c) „Zmień portale” ze starego ekranu przy otwartym sporze."""
        przypadki = (
            ("a_dalej_po_zapisie", True, {}),
            ("b_zapisz_ze_starego_ekranu", True, {"odp": "podsumowanie=zapisz"}),
            ("b_zapisz_przed_pierwszym_zapisem", False, {"odp": "podsumowanie=zapisz"}),
            ("c_portale_ze_starego_ekranu", True, {"odp": "podsumowanie=portale"}),
            ("c_gotowe_portali_ze_starego_ekranu", False, {"odp": "gotowe", "wyb__portale": ["pracuj"]}),
        )
        for nazwa, zapisz_najpierw, pola in przypadki:
            with self.subTest(nazwa):
                self.do_sporu(zapisz_najpierw=zapisz_najpierw)
                czujka_przed = self.czujka()
                liczba = len(rs.wczytaj(self.kon)["wiadomosci"])
                if pola:
                    odp = self.post(**pola)
                    self.assertEqual(odp.kod, 409, nazwa)
                    self.assertIn(rk.SPOR, odp.tresc)
                    self.assertEqual(len(rs.wczytaj(self.kon)["wiadomosci"]), liczba)  # bez dymka i bez wyboru portali
                self.sprawdz_wstrzymane(czujka_przed)

    def test_kontrprzyklad_odpowiedz_na_aktywne_pytanie_odblokowuje(self):
        """Te same drogi po decyzji przyciskiem albo tekstem przechodzą; „Nie dodawaj” przywraca wcześniejszy zapis."""
        przypadki = (
            ("dodaj_mimo_to", True, {"odp": "sprzecznosc=tak"}, True),
            ("dodaj_tekstem", False, {"akcja": "napisz", "tekst": "tak"}, True),
            ("nie_dodawaj_po_zapisie", True, {"odp": "sprzecznosc=nie"}, False),
        )
        for nazwa, zapisz_najpierw, pola, dodano in przypadki:
            with self.subTest(nazwa):
                self.do_sporu(zapisz_najpierw=zapisz_najpierw)
                self.assertEqual(self.post(**pola).kod, 303)
                r = rs.wczytaj(self.kon)
                self.assertEqual(self.otwarte(), [])
                self.assertFalse(r.get("oczekuje"))
                self.assertTrue(r["zapisano"])
                self.assertIn(2, ss.zrobione(self.kon))
                frazy = self.toml("czujka.toml")["portale"]["pracuj"]["frazy"]
                self.assertEqual("kontroling" in frazy, dodano)
                dalej = self.post()
                self.assertEqual((dalej.kod, dalej.location), (303, f"/{self.w.token}/start/4"))

    def test_nie_dodawaj_bez_wczesniejszego_zapisu_wymaga_zapisz(self):
        self.do_sporu(zapisz_najpierw=False)
        self.assertEqual(self.post(odp="sprzecznosc=nie").kod, 303)
        self.assertEqual(self.post().kod, 409)  # nic jeszcze nie zapisano
        self.assertEqual(self.post(odp="podsumowanie=zapisz").kod, 303)
        self.assertEqual(self.post().kod, 303)
