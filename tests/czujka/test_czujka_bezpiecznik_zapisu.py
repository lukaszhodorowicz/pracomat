"""Poprawki z przeglądu karty 225: bezpiecznik parsera LinkedIna przed każdym zapisem (także na końcu grupy i biegu),
wstrzymanie cofające znaczniki całej grupy (od razu na dysku), izolacja błędu filtra agregatora, klucze dedupu tylko
z udanych porcji i błąd magazynu z raportem oraz plikami JSON."""

import json
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from automat.magazyn import BladMagazynu
from czujka import filtry, zapis
from czujka.http import Blokada, Http
from czujka.zrodla import himalayas, jobicy, linkedin, linkedin_frazy
from test_czujka_http import Odp
from test_czujka_rownolegle import Zegar, karty_linkedin, oferta_linkedin_html, toml_konfig, uruchom_main, wiersze_db
from test_czujka_uruchom import himalayas_swieza, jobicy_swieza

PUSTA_STRONA = "<html>pusto</html>"


class _Katalog(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.k = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def linkedin_cfg(self, frazy_li: dict, *, min_probka: int = 5, stron: int | None = None) -> Path:
        cfg = toml_konfig(self.k, ("linkedin",), frazy_li=frazy_li, min_probka=min_probka)
        if stron is not None:
            tekst = cfg.read_text(encoding="utf-8")
            cfg.write_text(tekst.replace(f"min_probka = {min_probka}\n", f"min_probka = {min_probka}\nmax_stron_na_fraze = {stron}\n"), encoding="utf-8")
        return cfg

    def frazy_w_stanie(self, grupa: str = "g") -> set:
        stan = json.loads((self.k / "stan.json").read_text(encoding="utf-8"))
        return set(linkedin_frazy.wpisy_frazy(stan["linkedin"]["grupy"].get(grupa)))


def siec_linkedina(listy: dict, puste_opisy: set, blokady: set = frozenset()):
    """Atrapa sieci: `listy[fraza]` = numery kart strony 1 (dalsze strony puste), `blokady` = frazy z HTTP 429 listy."""

    def otworz(zapytanie, timeout=None):
        url = zapytanie.full_url
        if url.startswith(linkedin.BAZA_LISTING):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            fraza = q["keywords"][0]
            if fraza in blokady:
                raise Blokada("HTTP 429")
            return Odp(karty_linkedin(listy[fraza]) if int(q["start"][0]) == 0 else "")
        if url.startswith(linkedin.BAZA_OFERTA):
            nr = int(url.rsplit("/", 1)[1])
            return Odp(PUSTA_STRONA if nr in puste_opisy else oferta_linkedin_html())
        raise AssertionError(f"nieznany adres: {url}")

    return Http(odstep_s=0, otworz=otworz, spij=lambda s: None, zegar=Zegar())


class TestMalaProbkaGrupy(_Katalog):
    def test_ostatnia_fraza_z_brudna_mala_probka_nie_zapisuje_ofert_ani_znacznika(self):
        """Dwie karty z pustymi opisami (próbka < min_probka) na końcu grupy: nic w bazie, brak znacznika, alarm."""
        cfg = self.linkedin_cfg({"g": ["f1"]})
        kod, _, bl = uruchom_main(["--config", str(cfg)], http=siec_linkedina({"f1": [6001, 6002]}, {6001, 6002}))

        self.assertEqual(kod, 0)
        self.assertEqual(wiersze_db(self.k), [])
        self.assertEqual(self.frazy_w_stanie(), set())
        self.assertIn("czekają do następnego biegu", bl)

    def test_przerwanie_kolejnej_frazy_nie_zapisuje_brudnej_malej_probki(self):
        """Po HTTP 429 w następnej frazie bufor grupy (2 puste opisy) nie trafia do bazy i nie dostaje znacznika."""
        cfg = self.linkedin_cfg({"g": ["f1", "f2"]}, stron=1)
        http = siec_linkedina({"f1": [6101, 6102]}, {6101, 6102}, blokady={"f2"})
        kod, _, _ = uruchom_main(["--config", str(cfg)], http=http)

        self.assertEqual(kod, 2)
        self.assertEqual(wiersze_db(self.k), [])
        self.assertEqual(self.frazy_w_stanie(), set())

    def test_czysta_mala_probka_grupy_zapisuje_sie_ze_znacznikiem(self):
        """Grupa z dwiema dobrymi ofertami (cicha fraza) nie gubi ich: zapis i znacznik po ostatniej frazie."""
        cfg = self.linkedin_cfg({"g": ["f1"]})
        kod, _, _ = uruchom_main(["--config", str(cfg)], http=siec_linkedina({"f1": [6201, 6202]}, set()))

        self.assertEqual(kod, 0)
        self.assertEqual({r[1] for r in wiersze_db(self.k)}, {"6201", "6202"})
        self.assertEqual(self.frazy_w_stanie(), {"f1"})


class TestWstrzymanieCalejGrupy(_Katalog):
    LISTY = {"f1": [7001, 7002, 7003, 7004, 7005], "f2": [7101 + i for i in range(8)]}
    PUSTE = {7101 + i for i in range(8)}

    def test_wstrzymanie_cofa_znacznik_frazy_ktora_wczesniej_przeszla_prog(self):
        """5 dobrych kart f1 (próg przeszedł, zapis), potem 8 pustych opisów f2: kod 3 i brak znacznika f1.

        Oferty f1 zapisane przed wstrzymaniem zostają w bazie (decyzja z 17.12: zapisanych ofert nie kasujemy).
        """
        cfg = self.linkedin_cfg({"g": ["f1", "f2"]}, stron=1)
        kod, _, bl = uruchom_main(["--config", str(cfg)], http=siec_linkedina(self.LISTY, self.PUSTE))

        self.assertEqual(kod, 3)
        self.assertIn("parser pękł", bl)
        self.assertEqual(self.frazy_w_stanie(), set())
        self.assertEqual({r[1] for r in wiersze_db(self.k)}, {str(n) for n in self.LISTY["f1"]})

    def test_przerwanie_przed_raportem_nie_zostawia_na_dysku_znacznika_wstrzymanej_grupy(self):
        """Znaczniki grupy wracają na dysku już w chwili wstrzymania, a nie dopiero przy zapisie stanu na końcu biegu."""
        cfg = self.linkedin_cfg({"g": ["f1", "f2"]}, stron=1)
        with mock.patch("czujka.uruchom.wypisz", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            uruchom_main(["--config", str(cfg)], http=siec_linkedina(self.LISTY, self.PUSTE))

        self.assertEqual(self.frazy_w_stanie(), set())
        self.assertEqual({r[1] for r in wiersze_db(self.k)}, {str(n) for n in self.LISTY["f1"]})

    def test_wstrzymanie_przywraca_na_dysku_znacznik_sprzed_biegu(self):
        """Grupa ze znacznikiem z poprzedniego biegu: po wstrzymaniu i przerwaniu plik ma znowu dawny znacznik."""
        cfg = self.linkedin_cfg({"g": ["f1", "f2"]}, stron=1)
        dawny = {"linkedin": {"grupy": {"g": {"frazy": {"f1": "2026-11-01T00:00:00+00:00", "f2": "2026-11-01T06:00:00+00:00"}}}, "cisza_biegi": 0}}
        (self.k / "stan.json").write_text(json.dumps(dawny), encoding="utf-8")
        with mock.patch("czujka.uruchom.wypisz", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            uruchom_main(["--config", str(cfg)], http=siec_linkedina(self.LISTY, self.PUSTE))

        stan = json.loads((self.k / "stan.json").read_text(encoding="utf-8"))
        self.assertEqual(stan["linkedin"]["grupy"]["g"], dawny["linkedin"]["grupy"]["g"])

    def test_na_sucho_i_z_zapisem_daja_te_same_oferty(self):
        """Bieg na sucho wypisuje dokładnie te oferty, które bieg z zapisem zostawia w bazie."""
        cfg = self.linkedin_cfg({"g": ["f1", "f2"]}, stron=1)
        na_sucho = self.k / "sucho.json"
        kod_s, _, _ = uruchom_main(["--config", str(cfg), "--na-sucho", "--wynik-json", str(na_sucho)],
                                   http=siec_linkedina(self.LISTY, self.PUSTE))
        kod_z, _, _ = uruchom_main(["--config", str(cfg)], http=siec_linkedina(self.LISTY, self.PUSTE))

        self.assertEqual((kod_s, kod_z), (3, 3))
        sucho = {o["klucz"] for o in json.loads(na_sucho.read_text(encoding="utf-8"))}
        self.assertEqual(sucho, {r[1] for r in wiersze_db(self.k)})


class TestBledyAgregatorow(_Katalog):
    def siec(self, odpowiedz_himalayas):
        zapytania = []

        def otworz(zapytanie, timeout=None):
            url = zapytanie.full_url
            zapytania.append(url)
            if url.startswith(himalayas.URL):
                return Odp(json.dumps(odpowiedz_himalayas))
            if url.startswith(jobicy.URL):
                return Odp(json.dumps(jobicy_swieza(jid="j_ok")))
            raise AssertionError(f"nieznany adres: {url}")

        return Http(odstep_s=0, otworz=otworz, spij=lambda s: None, zegar=Zegar()), zapytania

    def pliki(self):
        return ["--wynik-json", str(self.k / "w.json"), "--portale-json", str(self.k / "p.json")]

    def test_kwota_podana_tekstem_przechodzi_przez_filtr_stawki(self):
        """Kwota jako tekst porównuje się jak liczba, zamiast przerywać filtr wyjątkiem."""
        for kwota, za_niska in (("50000", True), ("70000", False), ("70 000", False), ("brak", False)):
            with self.subTest(kwota=kwota):
                meta = {"salmin": kwota, "salmax": None, "salperiod": "annual"}
                self.assertEqual(filtry._za_niska_stawka(meta, {"min_roczne": 60000}), za_niska)

    def test_blad_filtra_jednego_agregatora_nie_zatrzymuje_kolejnego(self):
        """Wyjątek w filtrze Himalayas: Jobicy dostaje zapytanie i zapis, raport i oba pliki JSON powstają, kod 2."""
        http, zapytania = self.siec(himalayas_swieza(guid="h_zly"))
        cfg = toml_konfig(self.k, ("himalayas", "jobicy"))
        prawdziwy = filtry.powod_odrzucenia

        def psuje_himalayas(tytul, *args, **kwargs):
            if tytul == "AI Automation Manager":
                raise TypeError("'>=' not supported between instances of 'str' and 'int'")
            return prawdziwy(tytul, *args, **kwargs)

        with mock.patch("czujka.filtry.powod_odrzucenia", side_effect=psuje_himalayas):
            kod, wy, _ = uruchom_main(["--config", str(cfg), *self.pliki()], http=http)

        self.assertEqual(kod, 2)
        self.assertTrue(any(u.startswith(jobicy.URL) for u in zapytania))
        self.assertIn("filtr: TypeError", wy)
        portale = {p["portal"]: p for p in json.loads((self.k / "p.json").read_text(encoding="utf-8"))}
        self.assertEqual((portale["himalayas"]["nowe"], portale["jobicy"]["nowe"]), (0, 1))
        self.assertEqual([o["portal"] for o in json.loads((self.k / "w.json").read_text(encoding="utf-8"))], ["jobicy"])

    def test_blad_magazynu_w_drugim_portalu_daje_kod_1_raport_i_oba_pliki_json(self):
        """Himalayas zapisany, odmowa INSERT dla Jobicy: kod 1, wiersz Himalayas w bazie i w obu plikach JSON."""
        http, _ = self.siec(himalayas_swieza(guid="h_ok"))
        cfg = toml_konfig(self.k, ("himalayas", "jobicy"))
        prawdziwy = zapis.zapisz_paczke

        def odmowa_jobicy(magazyn, tabela, portal, oferty):
            if portal == "jobicy":
                raise BladMagazynu("odmowa INSERT")
            return prawdziwy(magazyn, tabela, portal, oferty)

        with mock.patch("czujka.zapis.zapisz_paczke", side_effect=odmowa_jobicy):
            kod, wy, bl = uruchom_main(["--config", str(cfg), *self.pliki()], http=http)

        self.assertEqual(kod, 1)
        self.assertIn("BŁĄD zapisu do magazynu (jobicy)", bl)
        self.assertIn("RAZEM nowych: 1", wy)
        self.assertEqual([r[5] for r in wiersze_db(self.k)], ["czujka:himalayas"])
        self.assertEqual([o["portal"] for o in json.loads((self.k / "w.json").read_text(encoding="utf-8"))], ["himalayas"])
        portale = {p["portal"]: p for p in json.loads((self.k / "p.json").read_text(encoding="utf-8"))}
        self.assertIn("zapis do magazynu: odmowa INSERT", portale["jobicy"]["bledy"])

    def test_blad_filtra_nie_blokuje_tej_samej_oferty_z_kolejnego_portalu(self):
        """Himalayas: dobra karta (ta sama co w Jobicy) i karta z `categories=[null]`; Jobicy zapisuje swoją kopię."""
        dobra = himalayas_swieza(tytul="Marketing Operations Lead", firma="Beta", guid="h_ok")["jobs"][0]
        zla = {**himalayas_swieza(guid="h_zla")["jobs"][0], "categories": [None]}
        http, _ = self.siec({"jobs": [dobra, zla]})
        cfg = toml_konfig(self.k, ("himalayas", "jobicy"))
        kod, wy, _ = uruchom_main(["--config", str(cfg), *self.pliki()], http=http)

        self.assertEqual(kod, 2)
        self.assertIn("filtr: TypeError", wy)
        self.assertEqual([(r[1], r[5]) for r in wiersze_db(self.k)], [("jobicy_j_ok", "czujka:jobicy")])

    def test_nieudany_zapis_nie_blokuje_tej_samej_oferty_z_kolejnego_portalu(self):
        """Odmowa INSERT tylko dla Himalayas: kopia tej samej oferty z Jobicy trafia do bazy, kod 1."""
        http, _ = self.siec(himalayas_swieza(tytul="Marketing Operations Lead", firma="Beta", guid="h_ok"))
        cfg = toml_konfig(self.k, ("himalayas", "jobicy"))
        prawdziwy = zapis.zapisz_paczke

        def odmowa_himalayas(magazyn, tabela, portal, oferty):
            if portal == "himalayas":
                raise BladMagazynu("odmowa INSERT")
            return prawdziwy(magazyn, tabela, portal, oferty)

        with mock.patch("czujka.zapis.zapisz_paczke", side_effect=odmowa_himalayas):
            kod, _, _ = uruchom_main(["--config", str(cfg), *self.pliki()], http=http)

        self.assertEqual(kod, 1)
        self.assertEqual([(r[1], r[5]) for r in wiersze_db(self.k)], [("jobicy_j_ok", "czujka:jobicy")])

    def test_udany_zapis_wczesniejszego_portalu_nadal_blokuje_duplikat(self):
        """Po udanym zapisie Himalayas ta sama oferta z Jobicy jest duplikatem tytuł+firma, jak w wersji po kolei."""
        http, _ = self.siec(himalayas_swieza(tytul="Marketing Operations Lead", firma="Beta", guid="h_ok"))
        cfg = toml_konfig(self.k, ("himalayas", "jobicy"))
        kod, _, _ = uruchom_main(["--config", str(cfg), *self.pliki()], http=http)

        self.assertEqual(kod, 0)
        self.assertEqual([r[5] for r in wiersze_db(self.k)], ["czujka:himalayas"])

    def test_blad_magazynu_linkedina_zostawia_wczesniejsze_oferty_w_raporcie(self):
        """Odmowa zapisu drugiej grupy LinkedIna: kod 1, oferty pierwszej grupy w bazie i w pliku wyniku."""
        cfg = self.linkedin_cfg({"a": ["f1"], "b": ["f2"]}, min_probka=1, stron=1)
        http = siec_linkedina({"f1": [8001], "f2": [8101]}, set())
        prawdziwy = zapis.zapisz_paczke

        def odmowa_drugiej(magazyn, tabela, portal, oferty):
            if any(o["job_id"] == "8101" for o in oferty):
                raise BladMagazynu("odmowa INSERT")
            return prawdziwy(magazyn, tabela, portal, oferty)

        with mock.patch("czujka.zapis.zapisz_paczke", side_effect=odmowa_drugiej):
            kod, _, _ = uruchom_main(["--config", str(cfg), *self.pliki()], http=http)

        self.assertEqual(kod, 1)
        self.assertEqual([r[1] for r in wiersze_db(self.k)], ["8001"])
        self.assertEqual([o["klucz"] for o in json.loads((self.k / "w.json").read_text(encoding="utf-8"))], ["8001"])
        self.assertEqual(self.frazy_w_stanie("b"), set())


if __name__ == "__main__":
    unittest.main()
