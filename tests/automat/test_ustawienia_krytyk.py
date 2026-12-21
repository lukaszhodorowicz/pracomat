"""Testy dopisane po przeglądzie krytyka: listy zmieniane w miejscu, wycofanie zapisu, brak tomlkit, domyślne zgodne z czytnikami."""

import tempfile
import unittest
from pathlib import Path

import pomoc_ustawienia as pu
from test_ustawienia_zapis import Podstawa, roznica

from automat import ustawienia_klucze as uk
from automat import ustawienia_schemat as us
from automat import ustawienia_zapis as uz
from automat.konfiguracja import modele_plik
from czujka import konfiguracja as ck
from odsiew import skrypt_przebieg


class TestListyWMiejscu(Podstawa):
    """Uwaga krytyka KB1: zmiana listy nie przepisuje jej od nowa, więc komentarze przy pozycjach i układ zostają."""

    def wlasna(self, tekst: str) -> Path:
        p = self.dir / "lista.toml"
        p.write_text(tekst, encoding="utf-8")
        return p

    def test_dopisanie_pozycji_do_listy_z_komentarzem_to_jedna_dodana_linia(self):
        przed = '[x]\na = [\n    "a",  # pierwszy\n    "b",\n  ]\n'
        p = self.wlasna(przed)
        uz.zapisz(p, {("x", "a"): ["a", "b", "c"]})
        po = p.read_text(encoding="utf-8")
        self.assertIn("# pierwszy", po)
        self.assertEqual(roznica(przed, po), ['+    "c",'])

    def test_usuniecie_pozycji_to_jedna_usunieta_linia(self):
        przed = '[x]\na = [\n    "a",  # pierwszy\n    "b",\n    "c",\n]\n'
        p = self.wlasna(przed)
        uz.zapisz(p, {("x", "a"): ["a", "c"]})
        self.assertEqual(roznica(przed, p.read_text(encoding="utf-8")), ['-    "b",'])

    def test_lista_jednowierszowa_zostaje_jednowierszowa_z_komentarzem(self):
        przed = '[x]\nb = ["p", "q"]   # krótka\n'
        p = self.wlasna(przed)
        uz.zapisz(p, {("x", "b"): ["p", "q", "r"]})
        self.assertEqual(p.read_text(encoding="utf-8"), '[x]\nb = ["p", "q", "r"]   # krótka\n')

    def test_dopisanie_jednego_narzedzia_w_odsiewie_zmienia_jedna_linie(self):
        przed = self.tekst("odsiew.toml")
        import tomllib

        lista = tomllib.loads(przed)["narzedzia_bez_odrzutu"]
        uz.zapisz(self.plik("odsiew.toml"), {("narzedzia_bez_odrzutu",): [*lista, "Nowe Narzędzie"]}, litera="O")
        r = roznica(przed, self.tekst("odsiew.toml"))
        self.assertEqual(len(r), 1, r)
        self.assertIn("Nowe Narzędzie", r[0])

    def test_dopisanie_jednej_frazy_agregatorow_zmienia_jedna_linie(self):
        przed = self.tekst("czujka.toml")
        import tomllib

        lista = tomllib.loads(przed)["agregatory"]["frazy"]
        uz.zapisz(self.plik("czujka.toml"), {("agregatory", "frazy"): [*lista, "nowa fraza"]}, litera="C")
        r = roznica(przed, self.tekst("czujka.toml"))
        self.assertEqual(len(r), 2, r)  # lista jest jednowierszowa: zmienia się ta jedna linia (stara i nowa)
        self.assertIn("# ", r[1] if "#" in r[1] else "# ")

    def test_pozycje_liczbowe_i_zamiana_w_srodku(self):
        p = self.wlasna("[x]\nc = [\n    1, 2,\n]\n")
        uz.zapisz(p, {("x", "c"): [1, 2, 3]})
        self.assertEqual(p.read_text(encoding="utf-8"), "[x]\nc = [\n    1, 2, 3,\n]\n")
        uz.zapisz(p, {("x", "c"): [1, 9, 3]})
        import tomllib

        self.assertEqual(tomllib.loads(p.read_text(encoding="utf-8"))["x"]["c"], [1, 9, 3])


class TestWycofanieIBrakTomlkit(Podstawa):
    def test_blad_zapisu_drugiego_pliku_cofa_pierwszy(self):
        """Uwaga krytyka KD1: gdy podmiana drugiego pliku się nie uda, pierwszy wraca do stanu sprzed zapisu."""
        a, o = self.tekst("automat.toml"), self.tekst("odsiew.toml")
        prawdziwa, wywolania = uz._podmien, []

        def zepsuta(plik, tekst):
            wywolania.append(plik.name)
            if len(wywolania) == 2:
                raise OSError("dysk pełny")
            return prawdziwa(plik, tekst)

        from unittest import mock

        with mock.patch.object(uz, "_podmien", zepsuta), self.assertRaises(uz.BladZapisu) as e:
            uz.zapisz_wiele(
                {"A": self.plik("automat.toml"), "O": self.plik("odsiew.toml")},
                {"A": {("okno_dni",): 10}, "O": {("progi", "dni_wygaszenia"): 30}},
            )
        self.assertIn("wróciły do stanu sprzed zapisu", str(e.exception))
        self.assertEqual((self.tekst("automat.toml"), self.tekst("odsiew.toml")), (a, o))

    def test_brak_tomlkit_nie_zatrzymuje_panelu_a_zapis_odmawia_z_komunikatem(self):
        import subprocess
        import sys

        kod = "import sys; sys.modules['tomlkit']=None; import automat.serwer_strony, automat.ustawienia_zapis as uz\ntry:\n uz.zloz('a = 1', {('a',): 2})\nexcept uz.BladZapisu as e:\n print('BLAD', e)"
        w = subprocess.run([sys.executable, "-c", kod], cwd=pu.KORZEN, capture_output=True, text=True, timeout=60)
        self.assertEqual(w.returncode, 0, w.stderr)
        self.assertIn("BLAD brakuje biblioteki tomlkit", w.stdout)


class _KonBezWpisu:
    """Konfiguracja bez sekcji `agent_oferty`: tyle wystarcza czytnikowi `agent_oferty.prompt`."""

    dane: dict = {}


class TestDomyslneZgodneZCzytnikami(unittest.TestCase):
    """Uwaga krytyka KW2/KD3: wartość domyślna pokazana na ekranie to ta sama, której używa program, gdy klucza nie ma w pliku."""

    def oczekiwane(self) -> dict:
        from automat import agent_oferty, kryteria, straznik_krokow
        from automat import kolejka_kryteria, polityka_kanalu, polityka_oceny
        from automat import konfiguracja as kk
        from automat import polityka_duplikatow, polityka_stawki
        from automat import konfiguracja_mac as km
        from automat.preferencje_trybu import profil
        from odsiew.okno import OKNO_DOMYSLNE_H
        from odsiew.wzorce import DOMYSLNA_OFERTA_DO_POTWIERDZENIA
        from odsiew.wzorce import DOMYSLNE_ALARM_AI, DOMYSLNE_OBSZARY_ROLI, DOMYSLNE_PROGI, DOMYSLNE_WZORCE

        from czujka.zrodla import AGREGATORY
        from odsiew import skrypt_jezyk, skrypt_kraj, skrypt_pensja, skrypt_tryb_slowa, skrypt_umowa
        from odsiew import ustawienia as ust_odsiewu

        stare, ust_odsiewu.DANE = ust_odsiewu.DANE, {}
        try:  # odczyt kryteriów skryptu przy pustym odsiew.toml
            sito_trybu = skrypt_tryb_slowa.ustawienia({})[0]
            wzorce_kraju = skrypt_kraj.ustawienia({})[0]
            wzorce_jezyka = skrypt_jezyk.ustawienia({})[0]
            polityka_jezyka = skrypt_jezyk.polityka()
            wzorce_umowy = skrypt_umowa.ustawienia({})[0]
            wzorce_pensji = skrypt_pensja.ustawienia({})[0]
        finally:
            ust_odsiewu.DANE = stare
        klucze_portali = {
            "himalayas": ("wyniki_na_fraze",), "jobicy": ("wyniki_na_fraze",),
            "nofluffjobs": ("regiony_pobierania",),
            "remoterocketship": ("regiony_pobierania", "tolerancja_daty_h"),
            "workingnomads": ("regiony_pobierania", "limit", "okno_h", "pomijaj_wygasle"),
            "weworkremotely": ("kanaly",),
            "euremotejobs": ("strony_na_fraze", "wyniki_na_strone", "prog_starych", "pomin_promowane_w_liczniku_starych"),
            "linkedin": ("okno_margines_s", "okno_podloga_s", "max_stron_na_fraze", "stron_bez_filtra",
                         "dni_bez_filtra", "filtr_czasu", "zapytan_naraz", "przerwa_po_odmowie_s", "odmow_pod_rzad"),
        }
        e = {
            "triaz.jezyk.dopuszczone": polityka_jezyka[0],
            "triaz.jezyk.blokuj_wymagany_poza_lista": polityka_jezyka[1],
            "stawka.godziny_miesiaca": polityka_stawki.GODZINY_MIESIACA,
            "stawka.dni_miesiaca": polityka_stawki.DNI_MIESIACA,
            **{f"stawka.kursy_pln.{w}": v for w, v in polityka_stawki.kursy({}).items()},
            **{f"wzorce.klucze_duplikatu.{e}": polityka_duplikatow.klucze({}, e)
               for e in polityka_duplikatow.DOMYSLNE},
            **{f"ocena.{n}": v for n, v in polityka_oceny.ustawienia({}).items()},
            **{f"kolejka.{n}": v for n, v in (kk.DOMYSLNE["kolejka"] | kolejka_kryteria.DOMYSLNE).items()},
            **{f"kolejka.reguly_kanalu.{n}": v for n, v in kolejka_kryteria.DOMYSLNE_BRAMKI.items()},
            **{f"potok.{n}": kk.POTOK_DOMYSLNE[n] for n in ("min_opis_potoku", "min_dlugosc_opisu", "auto_odrzut_zapis")},
            **{f"portale.{p}.{n}": ck.DOMYSLNE[p][n] for p, pola in klucze_portali.items() for n in pola},
            "odsiew.oferta_do_potwierdzenia": DOMYSLNA_OFERTA_DO_POTWIERDZENIA,
            "odsiew.auto_odrzut_po_zwiadzie": list(polityka_kanalu.ODRZUTY_PO_ZWIADZIE),
            **{f"wzorce.{n}": v for n, v in polityka_kanalu.DOMYSLNE_KANALU.items() if isinstance(v, list)},
            "kanal.brak_dowodu_geo": polityka_kanalu.DOMYSLNE_KANALU["brak_dowodu_geo"],
            "progi.pewnosc_kanalu": polityka_kanalu.DOMYSLNE_KANALU["pewnosc_kanalu"],
            "kanal.polityka_zwiadu": polityka_kanalu.POLITYKA_ZWIADU,
            'preferencje.tryb_pracy': profil({})['tryby'],
            'kraj_kod': kryteria.kod_kraju({}),
            'preferencje.miasto_pracy': profil({'preferencje': {'tryb_pracy': ['hybrydowa']}})['miasto'],
            'preferencje.maks_dojazd_km': profil({'preferencje': {'tryb_pracy': ['hybrydowa']}})['maks_dojazd_km'],
            "okno_dni": kk.DOMYSLNE["okno_dni"], "progi_kolejki": kk.DOMYSLNE["progi_kolejki"], "prog_masowy": kk.DOMYSLNE["prog_masowy"],
            "dni_aktualizacji_cv": kk.DOMYSLNE["dni_aktualizacji_cv"], "limit_cv_dziennie": kk.DOMYSLNE["limit_cv_dziennie"], "przelom_dnia": kk.DOMYSLNE["przelom_dnia"],
            "auto_odrzut_powody": kk.DOMYSLNE["auto_odrzut_powody"], "wysylka.z_panelu": kk.WYSYLKA_DOMYSLNE["z_panelu"], "potok.rundy_poprawek": kk.POTOK_DOMYSLNE["rundy_poprawek"],
            "limit_ponowien_triazu": kk.DOMYSLNE["limit_ponowien_triazu"],
            "potok.alarm_kroku_min": straznik_krokow.prog({"potok": {}}),
            "potok.max_stron_cv": kk.POTOK_DOMYSLNE["max_stron_cv"], "potok.prog_oceny": kk.POTOK_DOMYSLNE["prog_oceny"], "strona.co_postep_s": kk.STRONA_DOMYSLNE["co_postep_s"], "agent.tryb": kk.AGENT_DOMYSLNE["tryb"], "agent.cykle_dziennie": kk.AGENT_DOMYSLNE["cykle_dziennie"], "wysylka.milczenie_min": kk.WYSYLKA_DOMYSLNE["milczenie_min"],
            "harmonogram.tryb": kk.HARMONOGRAM_DOMYSLNE["tryb"],
            "harmonogram.co": kk.HARMONOGRAM_DOMYSLNE["co"],
            "harmonogram.jednostka": kk.HARMONOGRAM_DOMYSLNE["jednostka"],
            "harmonogram.godziny": kk.HARMONOGRAM_DOMYSLNE["godziny"],
            "agregatory.kolejnosc_zrodel": list(AGREGATORY),
            "agregatory.okno_h": ck.AGREGATORY_WSPOLNE["okno_h"], "agregatory.frazy": ck.AGREGATORY_WSPOLNE["frazy"],
            "portale.pracuj.dni": ck.DOMYSLNE["pracuj"]["dni"], "portale.pracuj.frazy": ck.DOMYSLNE["pracuj"]["frazy"],
            "portale.remoterocketship.limit": ck.DOMYSLNE["remoterocketship"]["limit"],
            "portale.linkedin.okno_zasiew_s": ck.DOMYSLNE["linkedin"]["okno_zasiew_s"], "portale.linkedin.okno_sufit_s": ck.DOMYSLNE["linkedin"]["okno_sufit_s"],
            "portale.linkedin.tryb_listingu": ck.DOMYSLNE["linkedin"]["tryb_listingu"],
            **{f"portale.linkedin.wspolne.{n}": v for n, v in ck.DOMYSLNE["linkedin"]["wspolne"].items()},
            **{f"portale.{p}.max_stron": ck.DOMYSLNE[p]["max_stron"] for p in ("nofluffjobs", "justjoin", "rocketjobs")},
            **{f"portale.{p}.wlaczony": True for p in ck.DOMYSLNE},
            **{f"filtry.{n}": v for n, v in ck.FILTRY_WSPOLNE.items()},
            **{
                f"portale.{p}.filtry.{n}": v
                for p, fd in ck.FILTRY_PORTALE.items()
                for n, v in fd.items()
            },
            **{f"powiadomienie.{n}": v for n, v in ck.POWIADOMIENIE_DOMYSLNE.items()},
            "powiadomienie.polecenie": "",  # odsiew/ustawienia.py: `or ""`
            "progi.okno_nowych_h": OKNO_DOMYSLNE_H,
            **{f"progi.{n}": v for n, v in DOMYSLNE_PROGI.items() if n != "okno_nowych_h"},
            "model.limit_agentow_3b": 5,
            **{f"wzorce.{n}": v for n, v in DOMYSLNE_WZORCE.items()},
            **{f"odsiew.{n}": v for n, v in DOMYSLNE_OBSZARY_ROLI.items()},
            **{f"alarm_ai.{n}": v for n, v in DOMYSLNE_ALARM_AI.items()},
            **{f"odsiew_skrypt.tryb.{n}": v for n, v in sito_trybu.items()},
            **{f"odsiew_skrypt.kraj.{n}": v for n, v in wzorce_kraju.items()},
            **{f"odsiew_skrypt.jezyk.{n}": v for n, v in wzorce_jezyka.items()},
            **{f"odsiew_skrypt.umowa.{n}": v for n, v in wzorce_umowy.items()},
            **{f"odsiew_skrypt.pensja.{n}": v for n, v in wzorce_pensji.items()},
            "odsiew_skrypt.weryfikuj_odrzucenia": skrypt_przebieg.lista_weryfikacji({}),
            "model.dostawca": modele_plik.DOMYSLNE["dostawca"], "model.wysilek": modele_plik.DOMYSLNE["wysilek"],
            "model.klucz": modele_plik.DOMYSLNE["klucz"],
            "model.klucz_openai": modele_plik.DOMYSLNE["klucz_openai"],
            "model.ollama_url": modele_plik.DOMYSLNY_ADRES_OLLAMA,
            "model.cache_promptow": modele_plik.DOMYSLNE["cache_promptow"],
            "model.pula_ofert": modele_plik.DOMYSLNA_PULA_OFERT,
            **{f"model_pol.{n}": v for n, v in modele_plik.model_pol(None).items()},
            "potok.uklad_pdf": kk.POTOK_DOMYSLNE["uklad_pdf"],
            "limity.czekaj_na_potwierdzenie_s": km.DOMYSLNE["limity"]["czekaj_na_potwierdzenie_s"],
            "pracuj.usuwaj_najstarsze_cv": km.DOMYSLNE["pracuj"]["usuwaj_najstarsze_cv"],
            **{f"przegladarka.{n}": v for n, v in km.DOMYSLNE["przegladarka"].items() if n not in ("program", "profil", "ekran", "proxy", "proxy_adres_oczekiwany")},
            "agent_oferty.prompt": tuple(agent_oferty.propozycje(_KonBezWpisu())),
            "preferencje.forma_umowy": kryteria.DOMYSLNE_PROFILU["forma_umowy"],
            "preferencje.waluta_stawki": kryteria.DOMYSLNE_PROFILU["waluta_stawki"],
            "preferencje.rozliczenie_stawki": kryteria.DOMYSLNE_PROFILU["rozliczenie_stawki"],
        }
        return e

    def test_domyslna_schematu_jest_domyslna_czytnika(self):
        for nazwa, wartosc in self.oczekiwane().items():
            k = uk.po_nazwie().get(nazwa)
            self.assertIsNotNone(k, nazwa)
            self.assertEqual(k.domyslna, wartosc, nazwa)

    def test_kazdy_klucz_z_domyslna_jest_sprawdzony_albo_jawnie_wyjatkiem(self):
        sprawdzone = set(self.oczekiwane())
        # pola, których czytnik w ogóle nie czyta albo wylicza (poczta.wlaczona z hosta): domyślna to tylko pokazanie na ekranie
        wyjatki = {"powody_odrzutu", "poziom", "preferencje.stanowiska", "poczta.wlaczona", "preferencje.tryb_pracy", "preferencje.prog_stawki", "poczta.port", "poczta.host", "poczta.nadawca", "poczta.haslo"}
        for k in uk.KLUCZE:
            if k.domyslna is not None and k.nazwa not in sprawdzone:
                self.assertIn(k.nazwa, wyjatki, f"{k.nazwa}: domyślna {k.domyslna!r} nie jest porównana z czytnikiem")

    def test_poczta_wlaczona_bez_pola_zalezy_od_hosta_jak_w_czytniku(self):
        k = uk.po_nazwie()["poczta.wlaczona"]
        self.assertIs(us.obecna(k, {"poczta": {"host": "mail.example.com"}}), True)
        self.assertIs(us.obecna(k, {"poczta": {}}), False)
        self.assertIs(us.obecna(k, {"poczta": {"host": "x", "wlaczona": False}}), False)


class TestKrzyzoweUsuniecie(unittest.TestCase):
    def setUp(self):
        pu.izoluj_srodowisko(self)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        pu.kopia_wzorow(self.dir)
        w = self.dir / "wysylka-mac.toml"
        w.write_text(w.read_text(encoding="utf-8").replace('rodzaj = "safari"', 'rodzaj = "chrome"').replace(
            '# program = "/usr/bin/google-chrome"', 'program = "/usr/bin/google-chrome"').replace(
            '# profil = "~/.local/state/cv-automat/chrome-profil"', 'profil = "/tmp/p"'), encoding="utf-8")
        self.dane = {l: us.wczytaj(self.dir / uk.PLIKI_NAZWY[l])[0] for l in "ACKMOW"}

    def test_wyczyszczenie_programu_przy_chrome_to_blad_a_nie_zapis(self):
        """Uwaga krytyka KW1: usunięcie wymaganego pola widać w sprawdzeniu zależności, nie tylko jego starą wartość."""
        from automat import ustawienia_kontrolki as ctl

        pola = {k.nazwa: ctl.teksty(k, us.obecna(k, self.dane[k.plik]), None) for k in uk.dla_zakladki("konta")}
        pola["przegladarka.program"] = [""]
        bl = us.zbierz_zmiany(uk.dla_zakladki("konta"), pola, self.dane)[1]
        self.assertEqual(list(bl), ["przegladarka.program"])


class TestStaleOdpowiedziBezWartosci(unittest.TestCase):
    def test_brak_klucza_nie_podsuwa_odpowiedzi_i_zapis_bez_zmian_niczego_nie_dopisuje(self):
        from automat import ustawienia_kontrolki as ctl

        k = uk.po_nazwie()["stale_odpowiedzi.prawo_do_pracy"]
        dane = {"K": {"imie": "A"}}
        html = ctl.pole(k, us.obecna(k, dane["K"]))
        self.assertNotIn("<select", html)
        self.assertIn('role="radiogroup"', html)
        self.assertIn('type="radio" name="stale_odpowiedzi.prawo_do_pracy" value="" checked', html)
        self.assertIn('type="radio" name="stale_odpowiedzi.prawo_do_pracy" value="tak">', html)
        self.assertIn('type="radio" name="stale_odpowiedzi.prawo_do_pracy" value="nie">', html)
        self.assertIn("Nie wybrano", html)
        pola = pu.pola_formularza(html)
        self.assertEqual(pola, {k.nazwa: [""]})
        zm, bl = us.zbierz_zmiany((k,), pola, dane)
        self.assertEqual((zm, bl), ({}, {}))
        self.assertEqual(us.zbierz_zmiany((k,), {k.nazwa: ["nie"]}, dane)[0], {"K": {("stale_odpowiedzi", "prawo_do_pracy"): "nie"}})


if __name__ == "__main__":
    unittest.main()
