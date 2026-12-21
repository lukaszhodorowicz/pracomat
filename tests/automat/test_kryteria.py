"""Testy kryteriów kandydata przy ofercie: pola profilu, liczenie kodem, zapis i odczyt, stare klucze."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import tomllib
import unittest
from pathlib import Path

import pomoc
import pomoc_odsiew as po
import pomoc_ustawienia as pu

from automat import kryteria, oferta_ekran
from automat import oferty_magazyn as om
from automat import stan as st
from automat import ustawienia_klucze as uk
from automat import ustawienia_schemat as us
from automat import ustawienia_widok as uw
from automat import ustawienia_zapis as uz
from automat.magazyn import Magazyn
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok
from odsiew import koszty, uruchom, zwiad
from odsiew import ustawienia as ust


KLUCZE_KODU = ["stanowisko", "tryb_pracy", "forma_umowy", "stawka"]
STARE_KLUCZE = ("strefa_czasowa", "wiza", "angielski", "prawo_jazdy", "przeprowadzka")
STARY_KANDYDAT = """imie = "Anna"
nazwisko = "Test"
email = "a@example.com"
kraj = "Polska"

[stale_odpowiedzi]
prawo_do_pracy = "tak"
sponsoring_wizy = "nie"
angielski = "tak"

[preferencje]
stanowiska = ["Marketing Automation Specialist"]
tryb_pracy = ["zdalna"]
forma_umowy = ["B2B"]
prog_stawki = 12000
strefy_czasowe = ["CET"]
prawo_jazdy = "tak"
przeprowadzka = "nie"
"""


class TestPolaProfiluKryteria(unittest.TestCase):
    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        pu.kopia_wzorow(self.dir)

    def test_pola_usunietych_kryteriow_znikaja_ze_schematu_i_wzoru(self):
        self.assertEqual(us.braki_pokrycia(pu.WZORY), [])
        wzor = tomllib.loads((pu.WZORY / "kandydat.toml").read_text(encoding="utf-8"))
        for sekcja, pole in (
            ("preferencje", "strefy_czasowe"),
            ("preferencje", "prawo_jazdy"),
            ("preferencje", "przeprowadzka"),
            ("stale_odpowiedzi", "angielski"),
        ):
            self.assertNotIn(f"{sekcja}.{pole}", uk.po_nazwie())
            self.assertNotIn(pole, wzor[sekcja])

    def test_istniejace_pola_profilu_zostaja(self):
        mapa = uk.po_nazwie()
        for nazwa in (
            "preferencje.tryb_pracy",
            "preferencje.prog_stawki",
            "preferencje.stanowiska",
            "stale_odpowiedzi.prawo_do_pracy",
            "stale_odpowiedzi.sponsoring_wizy",
        ):
            self.assertIn(nazwa, mapa)

    def test_stary_plik_kandydata_wczytuje_sie_i_daje_tylko_kryteria_z_kodu(self):
        plik = self.dir / "kandydat.toml"
        plik.write_text(STARY_KANDYDAT, encoding="utf-8")
        kandydat = kryteria.wczytaj_kandydata(plik)
        self.assertEqual(kandydat["imie"], "Anna")
        self.assertEqual(list(kryteria.aktywne(kandydat)), KLUCZE_KODU)
        self.assertEqual([k["klucz"] for k in kryteria.zloz({"tytul": "A"}, kandydat)], KLUCZE_KODU)
        # Zapis innego pola z panelu nie psuje pliku ze starymi kluczami.
        uz.zapisz(plik, {("preferencje", "prog_stawki"): 9000}, litera="K")
        self.assertEqual(us.wczytaj(plik)[0]["preferencje"]["prog_stawki"], 9000)

    def test_panel_profil_ze_starym_plikiem_nie_pokazuje_usunietych_pol(self):
        plik = self.dir / "kandydat.toml"
        plik.write_text(STARY_KANDYDAT, encoding="utf-8")
        html = uw._profil(uk.dla_zakladki("profil"), {"K": us.wczytaj(plik)[0]}, None, {}, {})
        self.assertIn('value="Anna"', html)
        self.assertIn("stale_odpowiedzi.sponsoring_wizy", html)
        for slowo in ("strefy_czasowe", "prawo_jazdy", "przeprowadzka", "angielski", "Strefy czasowe", "Prawo jazdy", "Przeprowadzka", "Angielski w pracy"):
            self.assertNotIn(slowo, html)


class TestKryteriaKodu(unittest.TestCase):
    def _znajdz(self, lista: list, klucz: str) -> dict:
        return next(x for x in lista if x["klucz"] == klucz)

    def test_panel_bierze_zapisany_werdykt_trybu(self):
        kand = {"preferencje": {"tryb_pracy": "tylko zdalny"}}
        oferta = {
            "tytul": "Content Creator & Trainer",
            "work_mode": "hybrydowo, 2 dni w biurze",
            "lokalizacja": "Wrocław",
            "opis": "Benefits: Work entirely remotely",
            "ocena_trybu": {"werdykt": "nie_pasuje", "cytat": "2 dni w biurze"},
        }
        lista = kryteria.zloz(oferta, kand)
        self.assertEqual([k["klucz"] for k in lista], ["tryb_pracy"])
        k = self._znajdz(lista, "tryb_pracy")
        self.assertEqual(k["werdykt"], "nie")
        self.assertLessEqual(len(k["uzasadnienie"]), 60)
        self.assertIn("2 dni", k["uzasadnienie"].lower())

    def test_bez_zapisu_panel_nie_ocenia_tekstu_i_metadanych(self):
        oferta = {'opis': 'Fully remote role.', 'work_mode': 'Zdalna'}
        wynik = kryteria.zloz(oferta, {'preferencje': {'tryb_pracy': ['zdalna']}})
        self.assertEqual(wynik[0]['werdykt'], 'brak')

    def test_oferta_bez_stawki_daje_brak(self):
        kand = {"preferencje": {"prog_stawki": 12000}}
        for oferta in (
            {"tytul": "A", "salary": "", "opis": "Praca w zespole marketingu."},
            {"tytul": "B", "salary": "B2B, kwoty brak", "opis": "Bez widełek."},
        ):
            lista = kryteria.zloz(oferta, kand)
            self.assertEqual([k["klucz"] for k in lista], ["stawka"])
            self.assertEqual(lista[0]["werdykt"], "brak")
            self.assertLessEqual(len(lista[0]["uzasadnienie"]), 60)

    def test_stawka_powyzej_i_ponizej_progu(self):
        kand = {"preferencje": {"prog_stawki": 12000}}
        powyzej = kryteria.zloz(
            {"tytul": "A", "salary": "15 000 - 20 000 PLN"}, kand
        )[0]
        self.assertEqual(powyzej["werdykt"], "tak")
        self.assertLessEqual(len(powyzej["uzasadnienie"]), 60)

        godzinowa = kryteria.zloz(
            {"tytul": "B", "salary": "B2B 110–130 zł netto/godz."}, kand
        )[0]
        self.assertEqual(godzinowa["werdykt"], "tak")

        z_kolumn = kryteria.zloz(
            {"tytul": "C", "stawka_od": "14000", "stawka_do": "18000"}, kand
        )[0]
        self.assertEqual(z_kolumn["werdykt"], "tak")

        ponizej = kryteria.zloz(
            {"tytul": "D", "salary": "6500–10 000 zł/mies."}, kand
        )[0]
        self.assertEqual(ponizej["werdykt"], "nie")

    def test_waluta_i_rozliczenie_stawki_zmieniaja_ocene_oferty(self):
        # Próg 4000 EUR (~17 040 zł po kursie czujka.stawka.KURS['eur']=4.26): 18 000 zł przechodzi, 15 000 zł nie
        kand_eur = {"preferencje": {"prog_stawki": 4000, "waluta_stawki": "EUR", "rozliczenie_stawki": "netto"}}
        self.assertEqual(
            kryteria.zloz({"tytul": "A", "salary": "18 000 zł netto"}, kand_eur)[0]["werdykt"],
            "tak",
        )
        self.assertEqual(
            kryteria.zloz({"tytul": "B", "salary": "15 000 zł netto"}, kand_eur)[0]["werdykt"],
            "nie",
        )
        self.assertEqual(
            kryteria.zloz({"tytul": "C", "salary": "4 500 EUR netto"}, kand_eur)[0]["werdykt"],
            "tak",
        )

        # Rozliczenie netto vs brutto: oferta 18 000 zł brutto spełnia próg 18 000 brutto, ale przy progu 18 000 netto daje „brak”
        oferta_brutto = {"tytul": "D", "salary": "18 000 zł brutto"}
        self.assertEqual(
            kryteria.zloz(oferta_brutto, {"preferencje": {"prog_stawki": 18000, "rozliczenie_stawki": "brutto"}})[0]["werdykt"],
            "tak",
        )
        w_netto = kryteria.zloz(oferta_brutto, {"preferencje": {"prog_stawki": 18000, "rozliczenie_stawki": "netto"}})[0]
        self.assertEqual(w_netto["werdykt"], "brak")
        self.assertIn("brutto", w_netto["uzasadnienie"].lower())

        # Oferta 15 000 zł brutto jest niższa niż próg 18 000 netto nawet przed podatkami -> pewne „nie”
        self.assertEqual(
            kryteria.zloz({"tytul": "E", "salary": "15 000 zł brutto"}, {"preferencje": {"prog_stawki": 18000, "rozliczenie_stawki": "netto"}})[0]["werdykt"],
            "nie",
        )

    def test_forma_umowy_oceniana_kodem(self):
        kand_b2b = {"preferencje": {"forma_umowy": ["B2B"]}}
        self.assertEqual(
            kryteria.zloz({"tytul": "A", "employment_type": "Kontrakt B2B"}, kand_b2b)[0]["werdykt"],
            "tak",
        )
        self.assertEqual(
            kryteria.zloz({"tytul": "B", "employment_type": "Umowa o pracę"}, kand_b2b)[0]["werdykt"],
            "nie",
        )
        # Oferta z B2B i UoP pasuje kandydatowi z B2B
        self.assertEqual(
            kryteria.zloz({"tytul": "C", "salary": "18 000 zł B2B / UoP"}, kand_b2b)[0]["werdykt"],
            "tak",
        )
        # Brak wzmianki o umowie -> „brak”
        self.assertEqual(
            kryteria.zloz({"tytul": "D", "opis": "Praca w zespole produktowym."}, kand_b2b)[0]["werdykt"],
            "brak",
        )
        # Pusta lista akceptowanych form -> kryterium nieaktywne
        self.assertEqual(kryteria.zloz({"tytul": "E", "employment_type": "Umowa o pracę"}, {"preferencje": {"forma_umowy": []}}), [])

    def test_kryterium_nieustawione_nie_wystepuje(self):
        self.assertEqual(kryteria.zloz({"tytul": "A"}, {}), [])
        kand = {
            "preferencje": {
                "tryb_pracy": "tylko zdalny",
                "prog_stawki": 0,
                "stanowiska": [],
            },
            "stale_odpowiedzi": {},
        }
        lista = kryteria.zloz({"tytul": "A", "work_mode": "Praca zdalna"}, kand)
        self.assertEqual([k["klucz"] for k in lista], ["tryb_pracy"])

    def test_uzasadnienie_przycinane_do_60_znakow_i_kod_bije_model(self):
        kand = {
            "preferencje": {
                "stanowiska": ["AI Specialist"],
                "tryb_pracy": "tylko zdalny",
                "prog_stawki": 10000,
            },
        }
        oferta = {
            "tytul": "AI Specialist",
            "work_mode": "hybrydowo, 2 dni w biurze",
            "ocena_trybu": {"werdykt": "nie_pasuje", "cytat": "2 dni w biurze"},
            "salary": "15 000 - 20 000 zł/mies.",
        }
        z_modelu = [
            {
                "klucz": "stanowisko",
                "werdykt": "tak",
                "uzasadnienie": "A" * 120,
            },
            {
                "klucz": "tryb_pracy",
                "werdykt": "tak",  # model nie może nadpisać oceny kodu
                "uzasadnienie": "Błędna podpowiedź modelu",
            },
            *({"klucz": kl, "werdykt": "nie", "uzasadnienie": "Stary zapis"} for kl in STARE_KLUCZE),
        ]
        lista = kryteria.zloz(oferta, kand, z_modelu)
        klucze = [k["klucz"] for k in lista]
        self.assertEqual(
            klucze,
            ["stanowisko", "tryb_pracy", "stawka"],
        )
        mapa = {k["klucz"]: k for k in lista}
        self.assertEqual(mapa["tryb_pracy"]["werdykt"], "nie")
        self.assertEqual(mapa["stawka"]["werdykt"], "tak")
        for item in lista:
            self.assertIn(item["werdykt"], ("tak", "nie", "brak"))
            self.assertLessEqual(len(item["uzasadnienie"]), 60)


class TestKryteriaOdsiewIOdczyt(unittest.TestCase):
    def setUp(self):
        stare = (zwiad.warstwy, koszty.kurs_nbp)
        zwiad.warstwy, koszty.kurs_nbp = None, lambda: (4.0, "test")
        self.addCleanup(
            lambda: (
                setattr(zwiad, "warstwy", stare[0]),
                setattr(koszty, "kurs_nbp", stare[1]),
            )
        )

    def test_odsiew_liczy_kryteria_kodem_bez_modelu_oceny_i_zapisuje_do_odczytu(self):
        opis_w2 = po.OPIS_ZDALNY + "Tryb pracy: hybrydowa."
        wzor = po.wiersz(
            10,
            tytul="Marketing Automation Specialist",
            firma="Beta",
            opis=opis_w2,
            triaz="KANDYDAT",
            ocena="85% (z poprzedniego biegu)",
            kryteria=kryteria.zapisz_json([
                {"klucz": "stanowisko", "nazwa": "Stanowisko", "werdykt": "tak", "uzasadnienie": "Marketing Automation"},
            ]),
        )
        w1 = po.wiersz(
            1,
            tytul="Marketing Automation Specialist",
            salary="15 000 - 20 000 zł/mies.",
            work_mode="Praca zdalna",
        )
        w2 = po.wiersz(
            2,
            tytul="Marketing Automation Specialist",
            firma="Beta",
            salary="",
            opis=opis_w2,
            work_mode="hybrydowo, 2 dni w biurze",
        )
        self.enterContext(po.osobna_pula())
        kat = po.konfiguracja([wzor, w1, w2], test=self)
        (kat / "kandydat.toml").write_text(
            STARY_KANDYDAT,
            encoding="utf-8",
        )
        atrapa = po.AtrapaModelu({})
        atrapa.podmien(self)

        self.assertEqual(uruchom.main(["--config", str(kat / "odsiew.toml")]), 0)
        # Odsiew nie woła modelu oceny wstępnej; wzorzec 10 ma procent bez wyniku szukania kanału, więc w1 i w2 mają zwiad.
        self.assertEqual(atrapa.wywolania, ["zwiad", "zwiad"])

        kon = pomoc.kon(magazyn="sqlite", sqlite={"plik": str(kat / "oferty.db")})
        lista_dzis = om.oferty(kon)
        o1 = next(x for x in lista_dzis if x["id"] == 1)
        self.assertEqual(o1["ocena"], "")
        k1 = kryteria.z_oferty(o1)
        self.assertEqual(k1, kryteria.dla_oferty(kon, 625, 1))
        mapa1 = {k["klucz"]: k for k in k1}
        self.assertEqual([k["klucz"] for k in k1], KLUCZE_KODU)
        self.assertEqual(mapa1["tryb_pracy"]["werdykt"], "tak")
        self.assertEqual(mapa1["stawka"]["werdykt"], "tak")
        self.assertEqual(mapa1["stanowisko"]["werdykt"], "brak")

        # Kopia w2 ma kryteria policzone z własnych danych; dawny werdykt modelu ze wzorca na nią nie przechodzi.
        k2 = kryteria.dla_oferty(kon, 625, 2)
        mapa2 = {k["klucz"]: k for k in k2}
        self.assertEqual(mapa2["tryb_pracy"]["werdykt"], "brak")
        self.assertIn("model nie podał trybu", mapa2["tryb_pracy"]["uzasadnienie"])
        self.assertEqual(mapa2["stawka"]["werdykt"], "brak")
        self.assertEqual(mapa2["stanowisko"]["werdykt"], "brak")

    def test_odczyt_ze_starej_bazy_bez_kolumny_kryteria_nie_pada(self):
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "stara.db"
            db = sqlite3.connect(plik)
            try:
                with db:
                    db.execute(
                        "CREATE TABLE oferty (tab INTEGER NOT NULL, id INTEGER NOT NULL, "
                        "tytul TEXT NOT NULL DEFAULT '', firma TEXT NOT NULL DEFAULT '', "
                        "url TEXT NOT NULL DEFAULT '', job_id TEXT NOT NULL DEFAULT '', "
                        "lokalizacja TEXT NOT NULL DEFAULT '', salary TEXT NOT NULL DEFAULT '', "
                        "work_mode TEXT NOT NULL DEFAULT '', pobrano TEXT NOT NULL DEFAULT '', "
                        "triaz TEXT NOT NULL DEFAULT '', ocena_wstepna TEXT NOT NULL DEFAULT '', "
                        "powod_odsiewu TEXT NOT NULL DEFAULT '', kanal_url TEXT NOT NULL DEFAULT '', "
                        "status_aplikacji TEXT NOT NULL DEFAULT '', zrodlo TEXT NOT NULL DEFAULT '', "
                        "opis TEXT NOT NULL DEFAULT '', PRIMARY KEY (tab, id))"
                    )
                    db.execute(
                        "INSERT INTO oferty (tab, id, tytul, firma, pobrano) "
                        "VALUES (625, 1, 'SEO Lead', 'Alfa', '2026-11-10T10:00:00Z')"
                    )
            finally:
                db.close()
            kon = pomoc.kon(magazyn="sqlite", sqlite={"plik": str(plik)})
            self.assertEqual(kryteria.dla_oferty(kon, 625, 1), [])
            self.assertEqual(len(om.oferty(kon)), 1)
            self.assertEqual(kryteria.z_oferty(om.oferty(kon)[0]), [])

    def test_zapis_werdyktu_magazynu_przenosi_kryteria(self):
        kon = pomoc.kon(magazyn="sqlite", sqlite={"plik": ":memory:"})
        mag = Magazyn(kon)
        mag.wstaw(625, [pomoc.oferta(tab=625, id=1)], zachowaj_id=True)
        zapisane = kryteria.zapisz_json(
            [
                {
                    "klucz": "stawka",
                    "nazwa": "Stawka od Twojego progu",
                    "werdykt": "tak",
                    "uzasadnienie": "18 000 zł/mies.",
                }
            ]
        )
        mag.zapisz_werdykt(625, 1, {"kryteria": zapisane})
        self.assertEqual(
            kryteria.z_oferty(mag.wiersz(625, 1))[0]["werdykt"], "tak"
        )
        self.assertEqual(
            kryteria.z_oferty(mag.kandydaci()[0])[0]["uzasadnienie"], "18 000 zł/mies."
        )
        mag.zamknij()

    def test_stary_zapis_kryteriow_pomija_klucze_spoza_kodu_i_nie_psuje_strony_oferty(self):
        zapis = json.dumps(
            [{"klucz": "stawka", "nazwa": "Stawka od progu", "werdykt": "tak", "uzasadnienie": "18 000 zł"}]
            + [{"klucz": kl, "nazwa": f"Dawne {kl}", "werdykt": "nie", "uzasadnienie": "Stary zapis"} for kl in STARE_KLUCZE]
        )
        self.assertEqual([k["klucz"] for k in kryteria.z_oferty({"Kryteria": zapis})], ["stawka"])

        s = st.Stan(":memory:", 2)
        self.addCleanup(s.zamknij)
        w = Widok(pomoc.kon(2), s, "zn")
        oferta = {"tab": 625, "id": 1, "tytul": "SEO Lead", "firma": "Alfa", "kryteria": zapis}
        self.assertEqual([k["klucz"] for k in kryteria.z_oferty(oferta)], ["stawka"])
        # Zapis z samymi starymi kluczami też nie psuje strony oferty.
        same_stare = json.dumps([x for x in json.loads(zapis) if x["klucz"] != "stawka"])
        self.assertEqual(kryteria.z_oferty({**oferta, "kryteria": same_stare}), [])
        w.z_biegu = {}
        html = oferta_ekran.strona_oferta(w, 625, 1)
        self.assertIsNone(html)  # brak oferty w magazynie nie wywołuje błędu przy starych kluczach

    def test_uszkodzony_json_kryteriow_daje_pusta_liste(self):
        self.assertEqual(kryteria.z_oferty({"kryteria": "{zepsute"}), [])
        self.assertEqual(kryteria.z_oferty(None), [])


if __name__ == "__main__":
    unittest.main()
