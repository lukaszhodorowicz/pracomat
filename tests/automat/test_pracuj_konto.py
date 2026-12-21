"""Podmiana CV na koncie pracuj.pl (`pracuj_konto`) na atrapie strony Dokumenty z fixture'ów zwiadu 20.11.2026.

Komplet 6 CV bez przełącznika = zatrzymanie z nazwami i nic nie usunięte; z przełącznikiem = usunięte najstarsze,
wgrane CV z teczki, ustawione domyślne; mniej niż 6 = bez usuwania; nazwa > 50 znaków = zatrzymanie przed wgraniem.
Osobna klasa sprawdza skrypty LISTA, OKNA i menu na tych samych fixture'ach w prawdziwym Chrome bez okna (bez Chrome: pominięta).
"""

import datetime
import json
import functools
import http.server
import os
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path

import pomoc  # noqa: F401 — ścieżka repozytorium
from atrapa_pracuj_konto import (
    ADRES,
    KATALOG,
    AtrapaKonta,
    kafelki_z_fixture,
    pozycje_menu_z_fixture,
)
from atrapa_safari import teczka
from automat import pracuj_konto as pk
from automat.agent_wysylki import Stop
from automat.przebieg_wysylki import pliki_teczki
from test_cien_chrome import Ciche, bez_okna, znajdz_chrome

DZIS = datetime.date(2026, 11, 20)
NAJSTARSZE = "CV-Jan-Kowalski-Zeta.pdf"  # 28.07.2026 w fixture
DOMYSLNE = "CV-Jan-Kowalski-Gamma.pdf"


def nic(*_):
    pass


def cv_z_teczki(test=None, *, katalog=None) -> tuple:
    """(nazwa, opis pliku) CV z testowej teczki pracuj.pl."""
    _, pliki = pliki_teczki(
        teczka(kanal="https://www.pracuj.pl/praca/x,oferta,1", test=test, katalog=katalog)
    )
    return next((n, p) for n, p in pliki.items() if p["rola"] == "cv")


def podmien(strona, nazwa=None, plik=None, usuwaj=False, dowod=None):
    with tempfile.TemporaryDirectory() as kat:
        n, p = cv_z_teczki(katalog=kat)
        return pk.podmien(
            strona, ADRES, nazwa or n, plik or p, usuwaj, spij=nic, dzis=DZIS, dowod=dowod
        )


class TestFixture(unittest.TestCase):
    def test_fixture_ma_komplet_szesciu_cv_jedno_domyslne_i_menu_z_trzema_pozycjami(
        self,
    ):
        kafelki, limit = kafelki_z_fixture()
        self.assertEqual((len(kafelki), limit), (6, 6))
        self.assertEqual([k["nazwa"] for k in kafelki if k["domyslne"]], [DOMYSLNE])
        self.assertEqual(pk.najstarszy(kafelki)["nazwa"], NAJSTARSZE)
        self.assertEqual(pozycje_menu_z_fixture(), ["Pobierz CV", pk.DOMYSLNE, pk.USUN])


class TestPodmiana(unittest.TestCase):
    def test_komplet_bez_przelacznika_zatrzymanie_z_nazwami_i_nic_nie_usuniete(self):
        s, dowod = AtrapaKonta(), {}
        with self.assertRaises(Stop) as e:
            podmien(s, dowod=dowod)
        for k in kafelki_z_fixture()[0]:
            self.assertIn(k["nazwa"], str(e.exception))
        self.assertIn("usuwaj_najstarsze_cv", str(e.exception))
        self.assertEqual([z for z in s.zdarzenia if z[0] != "otworz"], [])
        self.assertEqual(len(s.kafelki), 6)
        self.assertEqual(len(dowod["przed"]), 6)
        self.assertEqual(
            (dowod["usuniete"], dowod["wgrane"], dowod["domyslne"]),
            ([], False, DOMYSLNE),
        )

    def test_komplet_z_przelacznikiem_usuwa_najstarsze_wgrywa_i_ustawia_domyslne(self):
        s = AtrapaKonta()
        nazwa, plik = cv_z_teczki(self)
        d = podmien(s, usuwaj=True)
        self.assertEqual(d["usuniete"], [NAJSTARSZE])
        self.assertTrue(d["wgrane"])
        self.assertEqual(d["domyslne"], nazwa)
        self.assertEqual([x["nazwa"] for x in d["po"] if x["domyslne"]], [nazwa])
        self.assertNotIn(NAJSTARSZE, [x["nazwa"] for x in d["po"]])
        self.assertIn(NAJSTARSZE, [x["nazwa"] for x in d["przed"]])
        dzialania = [z[:2] for z in s.zdarzenia if z[0] != "otworz"]
        self.assertEqual(
            dzialania, [("menu", pk.USUN), ("wgraj", nazwa), ("menu", pk.DOMYSLNE)]
        )
        self.assertIn(("wgraj", nazwa, plik["rozmiar"]), s.zdarzenia)

    def test_najstarsze_domyslne_i_z_kreatora_zostaja_przy_rownej_dacie_nizsze_na_liscie(
        self,
    ):
        kafelki, _ = kafelki_z_fixture()
        for k in kafelki:
            k["domyslne"] = k["nazwa"] == NAJSTARSZE
        self.assertEqual(
            pk.najstarszy(kafelki)["nazwa"], "CV-Jan-Kowalski-Epsilon.pdf"
        )  # Delta i Epsilon: 30.07
        kafelki[4]["kreator"] = True
        self.assertEqual(pk.najstarszy(kafelki)["nazwa"], "CV-Jan-Kowalski-Delta.pdf")
        d = podmien(AtrapaKonta(kafelki=kafelki), usuwaj=True)
        self.assertEqual(d["usuniete"], ["CV-Jan-Kowalski-Delta.pdf"])

    def test_mniej_niz_szesc_bez_usuwania(self):
        s = AtrapaKonta(kafelki=kafelki_z_fixture()[0][:5])
        nazwa, _ = cv_z_teczki(self)
        d = podmien(s, usuwaj=True)
        self.assertEqual(d["usuniete"], [])
        self.assertEqual(len(d["po"]), 6)
        self.assertEqual(d["domyslne"], nazwa)
        self.assertNotIn(pk.USUN, [z[1] for z in s.zdarzenia if z[0] == "menu"])

    def test_nazwa_dluzsza_niz_50_znakow_zatrzymuje_przed_wgraniem(self):
        s = AtrapaKonta(kafelki=kafelki_z_fixture()[0][:5])
        with self.assertRaises(Stop) as e:
            podmien(s, nazwa="CV-" + "x" * 44 + ".pdf", usuwaj=True)
        self.assertIn("50 znaków", str(e.exception))
        self.assertEqual(s.zdarzenia, [])

    def konto_z_tym_cv(self, nazwa, domyslne=False, data="20.11.2026"):
        tile = {"nazwa": nazwa, "data": data, "domyslne": domyslne, "kreator": False}
        kafelki = [dict(k, domyslne=False) for k in kafelki_z_fixture()[0][:5]] + [tile]
        if not domyslne:
            kafelki[2]["domyslne"] = True
        return AtrapaKonta(kafelki=kafelki)

    def dowod_w_teczce(self, plik, **zmiany):
        """wynik.json wcześniejszego biegu tej teczki z `konto_cv` (wgrane, nazwa, sha256, data wgrania)."""
        kat = Path(plik["sciezka"]).parent / "_wysylka" / "20261120-090000-wyslij"
        kat.mkdir(parents=True)
        konto = {"wgrane": True, "cv": Path(plik["sciezka"]).name, "sha256": plik["sha256"], "data_wgrania": "20.11.2026"}
        (kat / "wynik.json").write_text(json.dumps({"konto_cv": {**konto, **zmiany}}), encoding="utf-8")

    def test_to_samo_cv_dzis_bez_dowodu_w_teczce_usuniete_i_wgrane_od_nowa(self):
        """Ta sama nazwa może być CV innej roli w tej firmie: bez dowodu w teczce nigdy sukces bez wgrania."""
        nazwa, plik = cv_z_teczki(self)
        s = self.konto_z_tym_cv(nazwa)
        d = pk.podmien(s, ADRES, nazwa, plik, False, spij=nic, dzis=DZIS)
        self.assertTrue(d["wgrane"])
        self.assertFalse(d["wgrane_wczesniej"])
        self.assertEqual(d["usuniete"], [nazwa])
        self.assertEqual([z[:3] for z in s.zdarzenia if z[0] != "otworz"][:2], [("menu", pk.USUN, nazwa), ("wgraj", nazwa, plik["rozmiar"])])
        self.assertEqual((d["domyslne"], d["sha256"], d["data_wgrania"]), (nazwa, plik["sha256"], "20.11.2026"))

    def test_to_samo_cv_domyslne_bez_dowodu_zatrzymanie(self):
        nazwa, plik = cv_z_teczki(self)
        s = self.konto_z_tym_cv(nazwa, domyslne=True)
        with self.assertRaises(Stop) as e:
            pk.podmien(s, ADRES, nazwa, plik, True, spij=nic, dzis=DZIS)
        self.assertIn("tej samej nazwie z innej oferty", str(e.exception))
        self.assertFalse([z for z in s.zdarzenia if z[0] in ("menu", "wgraj")])

    def test_to_samo_cv_z_dowodem_w_teczce_bez_drugiego_wgrania(self):
        nazwa, plik = cv_z_teczki(self)
        self.dowod_w_teczce(plik)
        s = self.konto_z_tym_cv(nazwa)
        d = pk.podmien(s, ADRES, nazwa, plik, False, spij=nic, dzis=DZIS)
        self.assertEqual((d["wgrane"], d["wgrane_wczesniej"], d["usuniete"], d["domyslne"]), (False, True, [], nazwa))
        self.assertEqual([z[:2] for z in s.zdarzenia if z[0] != "otworz"], [("menu", pk.DOMYSLNE)])

    def test_dowod_z_innym_sha_albo_inna_data_nie_wystarcza(self):
        for zmiana in ({"sha256": "0" * 64}, {"data_wgrania": "19.11.2026"}, {"wgrane": False}):
            nazwa, plik = cv_z_teczki(self)
            self.dowod_w_teczce(plik, **zmiana)
            s = self.konto_z_tym_cv(nazwa)
            d = pk.podmien(s, ADRES, nazwa, plik, False, spij=nic, dzis=DZIS)
            self.assertTrue(d["wgrane"], zmiana)
            self.assertEqual(d["usuniete"], [nazwa], zmiana)

    def test_wgrane_cv_nie_pojawia_sie_zatrzymanie_a_dowod_pamieta_usuniete(self):
        dowod = {}
        with self.assertRaises(Stop) as e:
            podmien(AtrapaKonta(wgranie=False), usuwaj=True, dowod=dowod)
        self.assertIn("nie pojawiło się", str(e.exception))
        self.assertEqual(dowod["usuniete"], [NAJSTARSZE])

    def test_domyslne_nie_przechodzi_zatrzymanie(self):
        with self.assertRaises(Stop) as e:
            podmien(AtrapaKonta(domyslne=False), usuwaj=True)
        self.assertIn("nie zostało domyślne", str(e.exception))

    def test_pytanie_o_potwierdzenie_usuniecia_zatrzymanie_bez_potwierdzenia(self):
        s = AtrapaKonta(pyta_o_usuniecie=True)
        with self.assertRaises(Stop) as e:
            podmien(s, usuwaj=True)
        self.assertIn("nie potwierdzam", str(e.exception))
        self.assertEqual(len(s.kafelki), 6)
        self.assertNotIn("wgraj", [z[0] for z in s.zdarzenia])

    def test_usuniecie_nie_dziala_zatrzymanie_przed_wgraniem(self):
        s = AtrapaKonta(usuwanie=False)
        with self.assertRaises(Stop) as e:
            podmien(s, usuwaj=True)
        self.assertIn("nadal jest na koncie", str(e.exception))
        self.assertNotIn("wgraj", [z[0] for z in s.zdarzenia])

    def test_ekran_logowania_zatrzymanie_z_poleceniem_logowania(self):
        s = AtrapaKonta(zalogowany=False)
        with self.assertRaises(Stop) as e:
            podmien(s, usuwaj=True)
        self.assertIn("chrome_logowanie --system pracuj", str(e.exception))
        self.assertEqual([z[0] for z in s.zdarzenia], ["otworz"])

    def test_plik_zmieniony_po_weryfikacji_zatrzymanie_przed_wgraniem(self):
        nazwa, plik = cv_z_teczki(self)
        s = AtrapaKonta(kafelki=kafelki_z_fixture()[0][:5])
        with self.assertRaises(Stop) as e:
            podmien(s, plik={**plik, "sha256": "0" * 64})
        self.assertIn("sha256", str(e.exception))
        self.assertNotIn("wgraj", [z[0] for z in s.zdarzenia])


@unittest.skipUnless(znajdz_chrome(), "brak Chrome/Chromium w systemie")
class TestSkryptyNaFixtureWChrome(unittest.TestCase):
    """LISTA, OKNA i menu na zapisanych stronach w prawdziwym Chrome bez okna (fixture bez skryptów strony)."""

    @classmethod
    def setUpClass(cls):
        from automat import chrome_start as cs
        from automat.chrome import Chrome

        cls.serwer = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Ciche, directory=str(KATALOG))
        )
        threading.Thread(target=cls.serwer.serve_forever, daemon=True).start()
        cls.profil = tempfile.mkdtemp(prefix="kp-", dir=cs.baza_tmp_chrome())
        cls.addClassCleanup(shutil.rmtree, cls.profil, ignore_errors=True)
        cls.chrome = None
        try:
            cls.chrome = Chrome.uruchom(
                {
                    "program": znajdz_chrome(),
                    "profil": cls.profil,
                    "bez_piaskownicy": os.geteuid() == 0,
                },
                start=bez_okna,
            )
        except BaseException:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "chrome", None) is not None:
            cls.chrome.sprzatnij()
            cls.chrome = None
        cls.serwer.shutdown()
        cls.serwer.server_close()
        shutil.rmtree(cls.profil, ignore_errors=True)

    def otworz(self, plik: str) -> None:
        self.chrome.otworz(f"http://127.0.0.1:{self.serwer.server_address[1]}/{plik}")
        for _ in range(50):
            if not self.chrome.czy_laduje():
                break
            time.sleep(0.2)

    def test_lista_widzi_szesc_cv_domyslne_i_wylaczone_dodaj(self):
        self.otworz("dokumenty.html")
        lista = self.chrome.js(pk.LISTA)
        oczekiwane = [
            {k: x[k] for k in ("nazwa", "data", "domyslne")}
            for x in kafelki_z_fixture()[0]
        ]
        self.assertEqual(pk.opis(lista), oczekiwane)
        self.assertEqual(
            (lista["limit"], lista["dodaj_wylaczone"], pk.pelne(lista)), (6, True, True)
        )
        self.assertFalse(any(x["kreator"] for x in lista["kafelki"]))
        self.assertTrue(all(x["wiecej"] for x in lista["kafelki"]))
        self.assertEqual(
            self.chrome.js(pk.OKNA), {"okna": [], "plik": "", "pola_plikow": 0}
        )  # zamknięte okno „usunąć?”

    def test_menu_najstarszego_ma_trzy_pozycje_a_innego_kafelka_jest_zamkniete(self):
        self.otworz("menu.html")
        lista = self.chrome.js(pk.LISTA)
        cel = pk.kafelek(lista, NAJSTARSZE)
        m = self.chrome.js(pk.menu(cel["wiecej"]))
        self.assertTrue(m["ok"])
        self.assertEqual(
            [p["tekst"] for p in m["pozycje"]], ["Pobierz CV", pk.DOMYSLNE, pk.USUN]
        )
        inny = self.chrome.js(pk.menu(pk.kafelek(lista, DOMYSLNE)["wiecej"]))
        self.assertEqual(inny, {"ok": False, "blad": "menu się nie otworzyło"})


if __name__ == "__main__":
    unittest.main()
