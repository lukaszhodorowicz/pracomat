"""Poziom 1 potoku: przetwarza oferty WYBRANA od właściciela i agenta właściciela (`agent_tokeny`); blokuje `automat` i agenta wysyłki."""

import contextlib
import io
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import atrapa_bramy as ab
import pomoc
import pomoc_ustawienia as pu
from automat import (
    agent_tokeny,
    api_agenta,
    dubel,
    konfiguracja,
    potok_w_tle,
    rozstrzygniecia as roz,
    stan as st,
    teczka,
    uruchom,
    uruchom_potok,
)
from pomoc_serwer import AtrapaMagazynu


def _dodaj(stan, wiersz, zrodlo, tab=625):
    stan.przejdz(tab, wiersz, st.WYBRANA, zrodlo, "napisz CV", {"firma": "F", "tytul": "T"})


class TestPoziom1(unittest.TestCase):
    def test_tylko_oferta_z_klikniecia(self):
        p, stan, _ = ab.zbuduj(poziom=1, test=self)  # 625/7 ze źródłem "test"
        _dodaj(stan, 8, "wlasciciel:strona")
        _dodaj(stan, 9, "automat")
        with mock.patch.object(p, "przetworz", return_value="gotowa") as m:
            wynik = p.uruchom(tylko_zrodla="wlasciciel")
        self.assertEqual(wynik, [(625, 8, "gotowa")])
        m.assert_called_once_with(625, 8)

    def test_bez_filtra_wszystkie(self):
        p, stan, _ = ab.zbuduj(poziom=2, test=self)
        _dodaj(stan, 8, "wlasciciel:strona")
        with mock.patch.object(p, "przetworz", return_value="gotowa"):
            self.assertEqual(len(p.uruchom()), 2)

    def test_potok_poziom1_bez_ofert_zwraca_0(self):
        stan = st.Stan(":memory:", 1)
        stan.przejdz(625, 9, st.WYBRANA, "automat", "x", {"firma": "F", "tytul": "T"})
        a = types.SimpleNamespace(na_sucho=False, oferta=None)
        with (
            mock.patch("automat.potok.blokada", return_value=mock.MagicMock()),
            mock.patch("automat.kroki_bramki.Narzedzia"),
            mock.patch("automat.brama.Brama"),
            mock.patch("builtins.print") as pr,
        ):
            kon = pomoc.kon(1)
            kon.dane["sciezki"]["dane"] = str(pomoc.KORZEN / "dane/przyklad")  # potok wymaga bazy faktów
            kod = uruchom_potok.potok(a, kon, None, stan)
        self.assertEqual(kod, 0)
        self.assertIn(
            mock.call("potok: brak ofert WYBRANA z kliknięcia (poziom 1)"), pr.call_args_list
        )

    def test_poziom1_bierze_agenta_z_tabeli_i_odrzuca_wysylke_automat_oraz_obcego(self):
        p, stan, _ = ab.zbuduj(poziom=1, test=self)  # 625/7 ze źródłem "test"
        agent_tokeny.utworz(stan, "claude-cole", ["odczyt", "decyzje"])
        _dodaj(stan, 8, "wlasciciel:strona")
        _dodaj(stan, 9, "agent:claude-cole")
        _dodaj(stan, 10, "automat")
        _dodaj(stan, 11, "agent:wysylka")
        _dodaj(stan, 12, "agent:mac")
        _dodaj(stan, 13, "agent:serwer")
        _dodaj(stan, 14, "agent:nieznany")
        with mock.patch.object(p, "przetworz", return_value="gotowa") as m:
            wynik = p.uruchom(tylko_zrodla="wlasciciel")
        self.assertEqual([(t, w) for t, w, _ in wynik], [(625, 8), (625, 9)])
        self.assertEqual([c.args for c in m.call_args_list], [(625, 8), (625, 9)])

    def test_dubel_aktualizacja_dozwolona_dla_agenta_z_tokenu(self):
        stan = st.Stan(":memory:", 1)
        agent_tokeny.utworz(stan, "claude-cole", ["odczyt", "decyzje"])
        stare = dubel.Trafienie("cv_napisane", 625, 1, "alfa-2026-01-01", None, 40, True, "duplikat")
        self.assertTrue(dubel.wolno_pisac(stare, "wlasciciel:strona", stan, aktualizacja=True))
        self.assertTrue(dubel.wolno_pisac(stare, "agent:claude-cole", stan, aktualizacja=True))
        self.assertFalse(dubel.wolno_pisac(stare, "automat", stan, aktualizacja=True))
        self.assertFalse(dubel.wolno_pisac(stare, "agent:wysylka", stan, aktualizacja=True))
        self.assertFalse(dubel.wolno_pisac(stare, "agent:nieznany", stan, aktualizacja=True))


class TestPoziom1ApiAgentaIUruchomPotok(unittest.TestCase):
    """Pełna ścieżka: API agenta (DECYZJA->WYBRANA, napisz) -> `uruchom potok` przy poziomie 1."""

    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.cfg = pu.kopia_wzorow(self.dir)
        tekst = self.cfg.read_text(encoding="utf-8")
        tekst = tekst.replace('dane = "dane/przyklad"', f'dane = "{pomoc.KORZEN / "dane/przyklad"}"')
        tekst = tekst.replace('tryb = "tylko_proponuje"', 'tryb = "decyduje_sam"')
        self.cfg.write_text(tekst, encoding="utf-8")
        self.kon = konfiguracja.wczytaj(str(self.cfg))
        self.assertEqual(self.kon.poziom, 1)
        self.wyniki = Path(self.kon["sciezki.wyniki"])
        self.stan = st.Stan(self.kon["sciezki.stan_db"], self.kon.poziom, wyniki=self.wyniki)
        self.addCleanup(self.stan.zamknij)
        self.magazyn = AtrapaMagazynu()
        _, self.token = agent_tokeny.utworz(self.stan, "claude-cole", ["odczyt", "decyzje", "baza"])

    def _uruchom_potok(self, *dodatkowe_arg) -> tuple[int, str, list[tuple[int, int]]]:
        przetworzone = []

        def atrapa_przetworz(_self, tab, wiersz):
            przetworzone.append((tab, wiersz))
            return st.CV_GOTOWE

        out = io.StringIO()
        with (
            mock.patch("automat.potok.Potok.przetworz", atrapa_przetworz),
            mock.patch("automat.brama.Brama", mock.MagicMock()),
            mock.patch("automat.kroki_bramki.Narzedzia", mock.MagicMock()),
            contextlib.redirect_stdout(out),
        ):
            kod = uruchom.main(["potok", "--config", str(self.cfg), *dodatkowe_arg])
        return kod, out.getvalue(), przetworzone

    def test_rozstrzygnij_przez_api_agenta_podejmowane_przez_uruchom_potok_poziom1(self):
        oferta = {"tab": 624, "id": 171, "firma": "Alfa Studio", "tytul": "AI Lead", "url": "https://alfa.test/171"}
        kat = teczka.zaloz(self.wyniki, oferta, "2026-12-06T10:00:00+00:00", pomoc.DZIS)
        teczka.zapisz_stan_biegu(kat, ["wiersz", "tryb"], "kanal")
        roz.zapisz(
            kat,
            [
                {
                    "id": "kanal-1",
                    "krok": "kanal",
                    "dokument": "ogłoszenie",
                    "rodzaj": "link",
                    "sporna_rzecz": "kanał: zwiad znalazł niepewny adres",
                    "wstrzymuje": True,
                    "pytanie": "Czy to właściwa oferta?",
                    "odpowiedzi": [{"dzialanie": "ta_sama_oferta", "etykieta": "Tak"}],
                }
            ],
        )
        self.stan.przejdz(624, 171, st.WYBRANA, "wlasciciel:strona", "napisz CV", oferta)
        self.stan.przejdz(624, 171, st.ZWIAD, "automat", "start", oferta)
        self.stan.przejdz(624, 171, st.DECYZJA, "automat", "czeka na decyzję", oferta)

        cialo = json.dumps(
            {
                "odpowiedzi": {"kanal-1": {"dzialanie": "ta_sama_oferta"}},
                "uzasadnienie": "Link prowadzi do właściwego ogłoszenia.",
            }
        ).encode("utf-8")
        with mock.patch.object(potok_w_tle, "uruchom"):
            kod_api, odp = api_agenta.obsluz_api(
                self.kon,
                self.magazyn,
                self.stan,
                "POST",
                "oferta/624/171/rozstrzygnij",
                {"Authorization": f"Bearer {self.token}"},
                cialo,
            )
        self.assertEqual(kod_api, 200, odp)
        self.assertEqual(self.stan.stan_wiersza(624, 171), st.WYBRANA)
        self.assertEqual(self.stan.aplikacja(624, 171)["zrodlo"], "agent:claude-cole")

        kod, wy, przetworzone = self._uruchom_potok("--oferta", "624/171")
        self.assertEqual(kod, 0, wy)
        self.assertEqual(przetworzone, [(624, 171)])

    def test_napisz_przez_api_agenta_podejmowane_przez_uruchom_potok_poziom1(self):
        oferta = {"tab": 625, "id": 8, "firma": "Beta", "tytul": "PM AI", "url": "https://beta.test/8"}
        self.stan.zapisz_bieg({"kolejka": [oferta], "pominiete": [], "do_potwierdzenia": [], "data": "2026-12-07", "liczby": {}})

        cialo = json.dumps({"uzasadnienie": "Wysokie dopasowanie i właściwy tryb pracy."}).encode("utf-8")
        with mock.patch.object(potok_w_tle, "uruchom"):
            kod_api, odp = api_agenta.obsluz_api(
                self.kon,
                self.magazyn,
                self.stan,
                "POST",
                "oferta/625/8/napisz",
                {"Authorization": f"Bearer {self.token}"},
                cialo,
            )
        self.assertEqual(kod_api, 200, odp)
        self.assertEqual(self.stan.stan_wiersza(625, 8), st.WYBRANA)
        self.assertEqual(self.stan.aplikacja(625, 8)["zrodlo"], "agent:claude-cole")

        kod, wy, przetworzone = self._uruchom_potok("--oferta", "625/8")
        self.assertEqual(kod, 0, wy)
        self.assertEqual(przetworzone, [(625, 8)])

    def test_poziom1_uruchom_potok_pomija_automat_i_agent_wysylka_a_bierze_utknieta_agenta(self):
        _dodaj(self.stan, 20, "automat")
        _dodaj(self.stan, 21, "agent:wysylka")
        _dodaj(self.stan, 22, "agent:mac")
        _dodaj(self.stan, 23, "agent:serwer")
        _dodaj(self.stan, 24, "agent:obcy")

        for nr in (20, 21, 22, 23, 24):
            kod, wy, przetworzone = self._uruchom_potok("--oferta", f"625/{nr}")
            self.assertEqual(kod, 0, wy)
            self.assertEqual(przetworzone, [], f"625/{nr} nie powinno ruszyć na poziomie 1")

        # Oferta, która już stoi w WYBRANA ze źródłem agenta, rusza w najbliższym biegu (jak cykl) bez ręcznej zmiany stanu.
        _dodaj(self.stan, 171, "agent:claude-cole", tab=624)
        kod, wy, przetworzone = self._uruchom_potok()
        self.assertEqual(kod, 0, wy)
        self.assertEqual(przetworzone, [(624, 171)])

    def test_poziom1_liczy_sie_ostatnie_przejscie_do_wybrana_i_wznowienie_po_migracji(self):
        from automat import migracja_logowania

        oferta_a = {"tab": 625, "id": 30, "firma": "A", "tytul": "T"}
        # Wcześniej właściciel, ale ostatnie przejście do WYBRANA wykonał automat -> poziom 1 pomija.
        self.stan.przejdz(625, 30, st.WYBRANA, "wlasciciel:strona", "napisz CV", oferta_a)
        self.stan.przejdz(625, 30, st.ZWIAD, "automat", "start", oferta_a)
        self.stan.przejdz(625, 30, st.DECYZJA, "automat", "pytanie", oferta_a)
        self.stan.przejdz(625, 30, st.WYBRANA, "automat", "automat", oferta_a)

        oferta_b = {"tab": 625, "id": 31, "firma": "B", "tytul": "T"}
        # Przywrócona po migracji (CV_W_TOKU), ostatnie przejście do WYBRANA od agenta z tokenu -> poziom 1 bierze.
        self.stan.przejdz(625, 31, st.WYBRANA, "agent:claude-cole", "napisz CV", oferta_b)
        self.stan.przejdz(625, 31, st.CV_W_TOKU, "automat", migracja_logowania.POWOD, oferta_b)

        kod, wy, przetworzone = self._uruchom_potok()
        self.assertEqual(kod, 0, wy)
        self.assertEqual(przetworzone, [(625, 31)])


if __name__ == "__main__":
    unittest.main()
