"""Testy ekranów bazy faktów (faza 2): wklejony CV → „Sprawdź fakty” → zapis, fakty po tematach, popraw, usuń, limity treści.

Prawdziwy serwer HTTP na kopii danych Anny w katalogu tymczasowym; model to atrapa zwracająca gotową odpowiedź
(`fixtures/wyciag-anna.json`) przepuszczaną przez prawdziwą bramkę cytatu. Bazy właściciela testy nie dotykają.
"""

import datetime
import json
import re
import shutil
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from pomoc import KORZEN, kon
from pomoc_serwer import AtrapaMagazynu, uruchom_w_tle, zadanie_w_pamieci
from test_baza_wyciag import Atrapa

from automat import baza_akcje as ba
from automat import baza_czytaj as bc
from automat import koszyki_panel
from automat import serwer_strony as sv
from automat import stan as st
from automat import strona

ODPOWIEDZ = (KORZEN / "tests/automat/fixtures/wyciag-anna.json").read_text(
    encoding="utf-8"
)
CV = (KORZEN / "dane/przyklad/zrodla/cv-anna.txt").read_text(encoding="utf-8")
TOKEN = "tajny-token-strony-testowy-01"
PRAWDZIWA_BRAMA = ba.brama_modelu  # zanim setUp podmieni ją atrapą


class Podstawa(unittest.TestCase):
    def setUp(self):
        # Te próby dotyczą importu i bazy, a osobne testy koszyków czekają na ich wątek.
        self.enterContext(mock.patch.object(koszyki_panel, "po_imporcie", return_value=False))
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dane = self.tmp / "dane"
        shutil.copytree(KORZEN / "dane/przyklad", self.dane)
        self.kon = kon(1)
        self.kon.dane["sciezki"].update(
            {"dane": str(self.dane), "stan_db": str(self.tmp / "stan.db")}
        )
        st.Stan(self.tmp / "stan.db").zamknij()
        self.zn = strona.znacznik(TOKEN)
        self._serwer = None
        for cel, nazwa, wartosc in (
            (ba, "brama_modelu", lambda k: (Atrapa(ODPOWIEDZ), "model-test", "medium")),
            (koszyki_panel, "po_imporcie", lambda k: False),
            (koszyki_panel, "po_zmianie_bazy", lambda k: False),
        ):
            p = mock.patch.object(cel, nazwa, wartosc)
            p.start()
            self.addCleanup(p.stop)

    @property
    def port(self) -> int:
        """Port prawdziwego serwera tylko dla testów w przeglądarce; pozostałe żądania idą przez obsługę w pamięci."""
        if self._serwer is None:
            self._serwer = sv.zrob_serwer(self.kon, AtrapaMagazynu())
            uruchom_w_tle(self, self._serwer)
        return self._serwer.server_address[1]

    def zadanie(self, metoda, sciezka, cialo=None):
        """Żądanie przez prawdziwą obsługę tras panelu w procesie testu, bez otwierania portu HTTP."""
        tresc = urllib.parse.urlencode(cialo).encode() if cialo else b""
        naglowki = {"Content-Type": "application/x-www-form-urlencoded"} if cialo else {}
        return zadanie_w_pamieci(self.kon, metoda, f"/{TOKEN}/{sciezka}", tresc, naglowki)

    def post(self, sciezka, **pola):
        return self.zadanie("POST", sciezka, {"znacznik": self.zn, **pola})

    def wyciag(self, sciezka="start/5"):
        """POST z CV daje 303 na stronę GET z wyciągiem (odświeżenie nie wysyła CV drugi raz); zwraca (HTML, id)."""
        kod, tresc, nag = self.post(sciezka, tekst=CV)
        self.assertEqual(kod, 303, tresc[:300])
        kod, html, _ = self.zadanie("GET", nag["Location"].split(f"/{TOKEN}/", 1)[1])
        self.assertEqual(kod, 200, html[:300])
        return html, re.search(r'name="wyciag" value="([0-9a-f]{16})"', html).group(1)

    def linie(self):
        return sum(len(w) for w in (p["wpisy"] for p in bc.czytaj(self.dane)))


class TestWyciagIZatwierdzanie(Podstawa):
    def setUp(self):
        super().setUp()
        # Zapis faktów testujemy bez uruchamiania osobnego potoku koszyków w tle.
        self.enterContext(mock.patch.object(koszyki_panel, "po_imporcie"))

    def test_post_60_kb_na_start5_to_303_a_na_klik_413(self):
        wielki = CV + "\n" + "Dodatkowy opis projektów. " * 2400
        self.assertGreater(len(wielki.encode()), 60_000)
        kod, _, nag = self.post("start/5", tekst=wielki)
        self.assertEqual(kod, 303)
        kod, html, _ = self.zadanie("GET", nag["Location"].split(f"/{TOKEN}/", 1)[1])
        self.assertEqual(kod, 200)
        self.assertIn("Sprawdź fakty", html)
        kod, _, _ = self.zadanie(
            "POST",
            "klik",
            {
                "znacznik": self.zn,
                "akcja": "napisz",
                "tab": "625",
                "wiersz": "1",
                "tekst": wielki,
            },
        )
        self.assertEqual(kod, 413)

    def test_wiersze_formularza_to_fakty_pewne_a_liczby_bez_domyslnego_zaznaczenia(
        self,
    ):
        html, id_ = self.wyciag()
        zapis = json.loads(
            (self.dane / "_wyciag" / f"{id_}.json").read_text(encoding="utf-8")
        )
        pewne = zapis["pewne"]
        self.assertEqual(html.count("data-fakt-pewny"), len(pewne))
        self.assertEqual(
            len(re.findall(r'type="checkbox"[^>]* name="f\d+" value="ok"', html)),
            len(pewne),
        )
        bez_liczby = sum(1 for f in pewne if not f["liczba"])
        self.assertEqual(html.count(" checked"), bez_liczby)
        self.assertLess(bez_liczby, len(pewne))
        self.assertNotIn("zaznacz wszystko", html.lower())
        self.assertNotIn("model-test", html)

    def test_zapis_dziesieciu_z_pietnastu_daje_dziesiec_nowych_linii_z_cv(self):
        _, id_ = self.wyciag()
        zapis = json.loads(
            (self.dane / "_wyciag" / f"{id_}.json").read_text(encoding="utf-8")
        )
        n = len(zapis["pewne"])
        wybrane = {f"f{i}": "ok" for i in range(10)}
        wybrane.update({f"f{i}": "usun" for i in range(10, n)})
        przed = self.linie()
        kod, _, nag = self.post("start/5/zapisz", wyciag=id_, **wybrane)
        self.assertEqual(kod, 303, nag)
        self.assertEqual(nag["Location"], f"/{TOKEN}/start/5?zapisano=10")  # kreator zostaje na swoim kroku
        self.assertEqual(self.linie() - przed, 10)
        z_cv = [w for w in bc.wpisy(self.dane) if w["zrodlo"] == "z CV"]
        self.assertEqual(len(z_cv), 10)
        self.assertTrue(
            all(
                w["data"] == datetime.datetime.now().astimezone().date().isoformat()
                for w in z_cv
            )
        )
        self.assertFalse((self.dane / "_wyciag" / f"{id_}.json").exists())

    def test_poprawiony_fakt_idzie_z_nowa_trescia_a_powtorny_zapis_to_409(self):
        _, id_ = self.wyciag("baza/wyciag")
        kod, _, _ = self.post(
            "baza/zapisz",
            wyciag=id_,
            f0="popraw",
            t0="Specjalistka marketingu z pięcioletnim stażem.",
        )
        self.assertEqual(kod, 303)
        self.assertTrue(
            any(
                w["tresc"] == "Specjalistka marketingu z pięcioletnim stażem."
                for w in bc.wpisy(self.dane)
            )
        )
        kod, _, _ = self.post("baza/zapisz", wyciag=id_, f0="ok")
        self.assertEqual(kod, 409)

    def test_zly_znacznik_i_zly_numer_wyciagu(self):
        kod, _, _ = self.zadanie("POST", "start/5", {"znacznik": "x", "tekst": CV})
        self.assertEqual(kod, 403)
        self.assertEqual(self.post("baza/zapisz", wyciag="../../etc/passwd")[0], 400)
        self.assertEqual(self.post("start/5", tekst="  ")[0], 400)

    def test_zapis_zmienia_naglowek_bazowego_cv_na_swiezy(self):
        cv = self.dane / "cv-bazowe.md"
        cv.write_text(
            "<!-- złożone z bazy faktów 2000-01-01 00:00; nie edytuj ręcznie, zmień fakt -->\n\n# stare\n",
            encoding="utf-8",
        )
        _, id_ = self.wyciag()
        self.post(
            "start/5/zapisz", wyciag=id_, f1="popraw", t1="Ma pięć lat doświadczenia."
        )
        pierwsza = cv.read_text(encoding="utf-8").splitlines()[0]
        czas = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", pierwsza).group(1)
        self.assertTrue(
            czas.startswith(datetime.datetime.now().astimezone().date().isoformat()),
            pierwsza,
        )

    def test_nowy_uzytkownik_bez_bazy_zapisuje_pierwsze_fakty(self):
        shutil.rmtree(self.dane / "baza-nowa")
        (self.dane / "cv-bazowe.md").unlink()
        _, id_ = self.wyciag()
        kod, _, _ = self.post("start/5/zapisz", wyciag=id_, f0="ok", f2="ok", f4="ok")
        self.assertEqual(kod, 303)
        self.assertEqual(self.linie(), 3)
        self.assertTrue((self.dane / "cv-bazowe.md").is_file())


class TestFaktyPoTematach(Podstawa):
    def test_pusty_przeglad_ma_akcje_i_formularz_pierwszego_faktu(self):
        shutil.rmtree(self.dane / "baza-nowa")
        kod, html, _ = self.zadanie("GET", "baza")
        self.assertEqual(kod, 200)
        self.assertIn('href="baza#tematy"', html)
        self.assertIn('id="tematy"', html)
        self.assertIn("Baza jest jeszcze pusta.", html)
        self.assertEqual(html.count("status-pill blocked"), 2)
        self.assertIn("Poziom 2 zablokowany", html)
        self.assertIn('action="baza/dodaj"', html)
        self.assertIn('href="baza/pytania"', html)
        self.assertRegex(html, r'href="baza/pytania"[^>]*>.*?<span class="profile-tab-count">0</span>')

    def test_strona_jezykow_nie_ma_znakow_zakazu_tylko_etykiety(self):
        kod, html, nag = self.zadanie("GET", "baza/fakty/jezyki")
        self.assertEqual(kod, 200)
        self.assertEqual(html.count("⛔"), 0)
        self.assertEqual(html.count("⚠"), 0)
        self.assertIn(">Zakaz<", html)
        self.assertIn("default-src 'none'", nag["Content-Security-Policy"])
        self.assertEqual(re.findall(r"<script[^>]*>", html), ['<script src="panel.js" defer>'])
        self.assertNotIn("<script>", html)
        self.assertNotIn(".md", html)

    def test_przeglad_i_zly_temat(self):
        kod, html, _ = self.zadanie("GET", "baza")
        self.assertEqual(kod, 200)
        self.assertIn('href="baza/fakty/jezyki"', html)
        self.assertEqual(self.zadanie("GET", "baza/fakty/nie-ma")[0], 404)
        self.assertEqual(self.zadanie("GET", "baza/fakty/..%2Fx")[0], 404)
        self.assertIn("Zapisano 3 fakty", self.zadanie("GET", "baza?zapisano=3")[1])

    def wpis(self, fragment):
        return next(w for w in bc.wpisy(self.dane) if fragment in w["tresc"])

    def test_popraw_zmienia_linie_i_sklada_cv_a_nieaktualny_skrot_to_409(self):
        w = self.wpis("Raportuje wyniki")
        kod, html, _ = self.zadanie("GET", f"baza/popraw?skrot={w['skrot']}")
        self.assertEqual(kod, 200)
        self.assertIn("Raportuje wyniki w arkuszu", html)
        kod, _, nag = self.post(
            "baza/popraw",
            skrot=w["skrot"],
            tresc="Raportuje wyniki w arkuszu co tydzień.",
            rodzaj="fakt",
        )
        self.assertEqual(
            (kod, nag["Location"]), (303, f"/{TOKEN}/baza/fakty/doswiadczenie")
        )
        self.assertIn(
            "Raportuje wyniki w arkuszu co tydzień.",
            (self.dane / "cv-bazowe.md").read_text(encoding="utf-8"),
        )
        kod, _, _ = self.post(
            "baza/popraw", skrot=w["skrot"], tresc="Jeszcze raz.", rodzaj="fakt"
        )
        self.assertEqual(kod, 409)
        self.assertEqual(self.zadanie("GET", f"baza/popraw?skrot={w['skrot']}")[0], 404)

    def test_usun_i_dodaj_fakt_oraz_nowy_temat(self):
        w = self.wpis("Raportuje wyniki")
        przed = self.linie()
        self.assertEqual(self.zadanie("GET", f"baza/usun?skrot={w['skrot']}")[0], 200)
        self.assertEqual(self.post("baza/usun", skrot=w["skrot"])[0], 303)
        self.assertEqual(self.linie(), przed - 1)
        kod, _, nag = self.post(
            "baza/dodaj",
            temat="jezyki",
            tresc="**Niemiecki** — podstawy.",
            rodzaj="granica",
        )
        self.assertEqual((kod, nag["Location"]), (303, f"/{TOKEN}/baza/fakty/jezyki"))
        self.assertEqual(self.linie(), przed)
        nowy = next(w for w in bc.wpisy(self.dane) if "Niemiecki" in w["tresc"])
        self.assertEqual((nowy["znacznik"], nowy["zrodlo"]), (bc.GRANICA, "panel"))
        kod, _, nag = self.post(
            "baza/dodaj",
            nowy_temat="Wideo i montaż",
            tresc="Montuje krótkie filmy.",
            rodzaj="fakt",
        )
        self.assertEqual(
            (kod, nag["Location"]), (303, f"/{TOKEN}/baza/fakty/wideo-i-montaz")
        )
        self.assertEqual(self.zadanie("GET", "baza/fakty/wideo-i-montaz")[0], 200)
        self.assertEqual(self.post("baza/dodaj", temat="../x", tresc="x")[0], 404)

    def test_bazowe_cv_pomija_wewnetrzne_adnotacje_i_odnosniki(self):
        profil = self.dane / "baza-nowa" / "00-rdzen" / "profil.md"
        with profil.open("a", encoding="utf-8") as plik:
            plik.write(
                "\n- **Warsztaty** — prowadzi zajęcia _(potw. 2026-10-23, rozmowa)_. "
                "Szkoli zespoły; pełny zapis w `10-umiejetnosci/szkolenia-dydaktyka.md`.\n"
            )
        _, html, _ = self.zadanie("GET", "baza/cv")
        self.assertIn("prowadzi zajęcia. Szkoli zespoły.", html)
        self.assertNotIn("potw.", html)
        self.assertNotIn("szkolenia-dydaktyka.md", html)

    def test_bazowe_cv_podglad_i_zlozenie_na_nowo(self):
        kod, html, _ = self.zadanie("GET", "baza/cv")
        self.assertEqual(kod, 200)
        self.assertNotIn("złożone z bazy faktów", html)
        self.assertIn('class="cv-baza-papier', html)
        self.assertRegex(html, r'action="baza/cv".*<button[^>]*>\s*<svg')
        (self.dane / "cv-bazowe.md").write_text(
            "<!-- złożone z bazy faktów 2000-01-01 00:00; x -->\n", encoding="utf-8"
        )
        podglad = self.zadanie("GET", "baza/cv")[1]
        self.assertNotIn("powstanie, gdy zapiszesz", podglad)
        self.assertNotIn("**", podglad)
        self.assertIn("Raportuje wyniki", podglad)
        self.assertEqual(self.post("baza/cv")[0], 303)
        self.assertNotIn(
            "2000-01-01", (self.dane / "cv-bazowe.md").read_text(encoding="utf-8")
        )

    def test_menu_ma_pozycje_twoje_cv_a_wklej_dziala_w_kreatorze_i_z_bazy(self):
        for adres, tekst, ma_menu in (
            ("start/5", "Wyciągnij fakty", False),
            ("baza/wklej", "Wyciągnij fakty", True),
        ):
            kod, html, _ = self.zadanie("GET", adres)
            self.assertEqual(
                (kod, tekst in html, 'href="baza"' in html), (200, True, ma_menu)
            )
        self.assertIn('action="start/5"', self.zadanie("GET", "start/5")[1])
        self.assertIn('action="baza/wyciag"', self.zadanie("GET", "baza/wklej")[1])


class TestPoprawkiPrzegladu(Podstawa):
    def test_podwojny_klik_zapisuje_raz_jedna_odpowiedz_303_druga_409(self):
        for _ in range(8):
            _, id_ = self.wyciag()
            n = len(
                json.loads(
                    (self.dane / "_wyciag" / f"{id_}.json").read_text(encoding="utf-8")
                )["pewne"]
            )
            przed = self.linie()
            wyniki, bariera = [], threading.Barrier(2)
            pola = {f"f{i}": "ok" for i in range(n)}

            def klik(id_=id_, pola=pola, wyniki=wyniki, bariera=bariera):
                bariera.wait()
                wyniki.append(self.post("start/5/zapisz", wyciag=id_, **pola)[0])

            watki = [threading.Thread(target=klik) for _ in range(2)]
            [t.start() for t in watki]
            [t.join() for t in watki]
            self.assertEqual(sorted(wyniki), [303, 409])
            self.assertEqual(self.linie() - przed, n)

    def test_kopia_bazowego_cv_sprzed_importu_zostaje_w_historii_przy_wielu_faktach(
        self,
    ):
        cv = self.dane / "cv-bazowe.md"
        cv.write_text(
            "<!-- złożone z bazy faktów 2000-01-01 00:00; x -->\n\n# CV poziomu 1\n",
            encoding="utf-8",
        )
        wiele = {
            "pewne": [
                {
                    "temat": "umiejetnosci",
                    "sekcja": "Narzędzia",
                    "tresc": f"Zna narzędzie {i}.",
                    "cytat": "x",
                    "znacznik": "",
                    "liczba": False,
                    "plik": "10-umiejetnosci/narzedzia.md",
                }
                for i in range(32)
            ],
            "niepewne": [],
        }
        id_ = "0123456789abcdef"
        (self.dane / "_wyciag").mkdir()
        (self.dane / "_wyciag" / f"{id_}.json").write_text(
            json.dumps(wiele), encoding="utf-8"
        )
        kod, _, _ = self.post(
            "baza/zapisz", wyciag=id_, **{f"f{i}": "ok" for i in range(32)}
        )
        self.assertEqual(kod, 303)
        kopie = [
            p.read_text(encoding="utf-8")
            for p in (self.dane / "_historia").iterdir()
            if p.name.startswith("cv-bazowe")
        ]
        self.assertTrue(any("# CV poziomu 1" in k for k in kopie))

    def test_nowy_temat_o_nazwie_istniejacego_to_400(self):
        self.assertEqual(
            self.post("baza/dodaj", nowy_temat="Języki", tresc="Zna esperanto.")[0], 400
        )

    def test_niepewny_fakt_ze_znakiem_zakazu_nie_pokazuje_znaku(self):
        from automat import strona_baza_wyciag as sbw

        wynik = {
            "pewne": [],
            "niepewne": [
                {
                    "tresc": "⛔ Nie pracowała w HR",
                    "powod": "Ten fakt wymaga osobnego sprawdzenia.",
                }
            ],
        }
        html = sbw.ekran_sprawdz(wynik, "zn", "start/5/zapisz", "id")
        self.assertEqual(html.count("⛔"), 0)
        self.assertIn("Nie pracowała w HR", html)

    def test_uszkodzony_model_zostawia_tresc_cv_i_zapis_reczny(self):
        zly = self.tmp / "modele.toml"
        zly.write_text("to nie jest toml [[[", encoding="utf-8")
        with (
            mock.patch.dict("os.environ", {"CV_MATCH_MODELE": str(zly)}),
            mock.patch.object(ba, "brama_modelu", PRAWDZIWA_BRAMA),
        ):
            kod, html, _ = self.post("start/5", tekst=CV)
            self.assertEqual(kod, 200)
            self.assertIn("Zapisz tekst jako jeden fakt", html)
            self.assertIn(CV.splitlines()[0], html)
            kod, _, nag = self.post("start/5", tekst="Prowadzę kampanie.", recznie="1")
            self.assertEqual((kod, nag["Location"]), (303, f"/{TOKEN}/baza/fakty/fakty-z-cv"))


class TestDwaKrokiDodajZCV(Podstawa):
    """Ekran „Dodaj z CV” w wyglądzie WklejCV.dc.html: krok 1 (wklejenie), krok 2 (zaznaczanie faktów), POST → 303 → GET."""

    def test_wklejanie_cv_ma_pole_tekstu_i_pasek_odpowiedni_dla_ekranu(self):
        for adres, akcja in (("baza/wklej", "baza/wyciag"), ("start/5", "start/5")):
            kod, html, _ = self.zadanie("GET", adres)
            self.assertEqual(kod, 200, adres)
            if adres == "baza/wklej":
                self.assertIn('aria-label="Kroki"', html)
                self.assertIn("Dodaj z CV", html)
                self.assertIn("Sprawdź fakty", html)
            else:
                self.assertIn('aria-label="Kroki kreatora"', html)
                self.assertNotIn('aria-label="Kroki"', html)
            self.assertIn("Dodaj z CV", html)
            self.assertRegex(html, r'<textarea[^>]*name="tekst"[^>]*required')
            self.assertIn(f'action="{akcja}"', html)
            self.assertIn("Wyciągnij fakty", html)
            self.assertIn("Twoje dane zostają na Twoim komputerze.", html)
            self.assertNotIn("<select", html)
            self.assertEqual('type="file"' in html, adres == "start/5")  # plik CV wgrywa się w kreatorze
        self.assertIn('href="baza/cv"', self.zadanie("GET", "baza/wklej")[1])  # zakładki bazy zostają

    def test_post_cv_to_303_a_odswiezenie_strony_nie_wysyla_cv_drugi_raz(self):
        atrapa = Atrapa(ODPOWIEDZ)
        with mock.patch.object(
            ba, "brama_modelu", lambda k: (atrapa, "model-test", "medium")
        ):
            for adres, cel in (("start/5", "start/5/fakty"), ("baza/wyciag", "baza/wyciag")):
                przed = len(atrapa.wywolania)
                kod, tresc, nag = self.post(adres, tekst=CV)
                self.assertEqual(kod, 303, tresc)
                m = re.fullmatch(
                    rf"/{TOKEN}/{cel}\?id=([0-9a-f]{{16}})", nag["Location"]
                )
                self.assertIsNotNone(m, nag["Location"])
                sciezka = f"{cel}?id={m.group(1)}"
                for _ in range(3):  # trzy odświeżenia
                    kod, html, _ = self.zadanie("GET", sciezka)
                    self.assertEqual(kod, 200)
                    self.assertIn(f'name="wyciag" value="{m.group(1)}"', html)
                self.assertEqual(len(atrapa.wywolania) - przed, 1)
                akcja = "start/5/zapisz" if adres == "start/5" else "baza/zapisz"
                self.assertIn(f'action="{akcja}"', html)
        self.assertEqual(len(list((self.dane / "_wyciag").glob("*.json"))), 2)

    def test_krok_2_lista_z_polem_zaznaczenia_plakietka_tematu_cytatem_i_licznikiem(self):
        html, id_ = self.wyciag()
        pewne = json.loads(
            (self.dane / "_wyciag" / f"{id_}.json").read_text(encoding="utf-8")
        )["pewne"]
        zaznaczone = sum(1 for f in pewne if not f["liczba"])
        self.assertIn("Zaznacz, co się zgadza", html)
        self.assertIn('class="entry-section-pill"', html)
        self.assertIn("Doświadczenie", html)
        self.assertIn(f"„{pewne[0]['cytat']}”", html)
        self.assertRegex(
            html,
            rf"Zaznaczone: <span data-ile>{zaznaczone}</span> z {len(pewne)}",
        )
        self.assertRegex(html, rf"Zapisz <span data-ile>{zaznaczone}</span> ")
        self.assertIn('href="start/5"', html)  # „Inne CV” wraca do kroku 1 w kreatorze
        self.assertIn('<script src="panel.js"', html)  # licznik odświeża się po kliknięciu
        self.assertNotIn("<select", html)

    def test_panel_js_liczy_zaznaczone_fakty(self):
        kod, js, _ = self.zadanie("GET", "panel.js")
        self.assertEqual(kod, 200)
        self.assertIn("data-licznik", js)
        self.assertIn("data-ile", js)

    def test_zapis_tylko_zaznaczonych_a_zmieniona_tresc_zaznaczonego_to_poprawka(self):
        _, id_ = self.wyciag("baza/wyciag")
        pewne = json.loads(
            (self.dane / "_wyciag" / f"{id_}.json").read_text(encoding="utf-8")
        )["pewne"]
        przed = self.linie()
        kod, _, nag = self.post(
            "baza/zapisz",
            wyciag=id_,
            f0="ok",
            t0=pewne[0]["tresc"],
            f2="ok",
            t2="Pracuje zdalnie z Polski.",
            t3="Ta poprawka bez zaznaczenia nie trafi do bazy.",
        )
        self.assertEqual((kod, nag["Location"]), (303, f"/{TOKEN}/baza?zapisano=2"))
        self.assertEqual(self.linie() - przed, 2)
        wpisy = {w["tresc"]: w["zrodlo"] for w in bc.wpisy(self.dane)}
        self.assertEqual(wpisy[pewne[0]["tresc"]], "z CV")
        self.assertEqual(wpisy["Pracuje zdalnie z Polski."], "z CV; poprawione")
        self.assertNotIn("Ta poprawka bez zaznaczenia nie trafi do bazy.", wpisy)

    def test_strona_wyciagu_po_zapisie_mowi_ze_wygasl_a_zly_numer_to_404(self):
        _, id_ = self.wyciag()
        self.assertEqual(self.post("start/5/zapisz", wyciag=id_, f0="ok")[0], 303)
        kod, html, _ = self.zadanie("GET", f"start/5/fakty?id={id_}")
        self.assertEqual(kod, 200)
        self.assertIn("Ten wyciąg został już zapisany albo wygasł", html)
        self.assertIn('href="start/5"', html)
        self.assertIn("Dodaj z CV", html)
        self.assertNotIn("Wklej CV", html)
        self.assertEqual(self.zadanie("GET", "baza/wyciag?id=../../x")[0], 404)
        self.assertEqual(self.zadanie("GET", "baza/wyciag")[0], 404)


if __name__ == "__main__":
    unittest.main()
