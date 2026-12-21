"""Testy jednego przycisku „Odrzuć ofertę” z oknem wyboru powodu (modal Tablera) oraz własnego powodu odrzucenia."""

from __future__ import annotations

import datetime
import http.client
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path

import pomoc
from pomoc_serwer import AtrapaMagazynu
from test_dzis_ekran import DZIS, TOKEN, SwiatDzis

from automat import ikony, oferta_ekran, serwer_strony as sv, stan as st, strona
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok


def _artykul(html: str) -> str:
    m = re.search(r"<article\b[^>]*>(.*?)</article>", html, re.S)
    assert m is not None, "brak karty szczegółów <article>"
    return m.group(1)


class TestModalOdrzuceniaDzis(SwiatDzis):
    """Szczegóły oferty na ekranie Dziś: jeden przycisk „Odrzuć ofertę”, bez „Pomiń” i bez `<details>` powodów."""

    def test_szczegoly_oferty_maja_jeden_przycisk_odrzuc_i_modal_z_kafelkami_bez_details(self):
        h = self.html("?oferta=625-11")
        art = _artykul(h)

        # Brak starego „Pomiń” i rozwijanego bloku „Pomiń z konkretnym powodem”
        self.assertNotIn("Pomiń z konkretnym powodem", art)
        self.assertNotIn("<details", art)
        self.assertNotIn("<select", art)
        self.assertNotRegex(art, r">\s*Pomiń\s*</button>")

        # Dokładnie jeden przycisk „Odrzuć ofertę” z ikoną x i atrybutem otwierającym modal
        przyciski_otworz = re.findall(r'<button\b[^>]*data-modal-otworz="([^"]+)"[^>]*>(.*?)</button>', art, re.S)
        self.assertEqual(len(przyciski_otworz), 1, przyciski_otworz)
        modal_id, tresc_przycisku = przyciski_otworz[0]
        self.assertIn("Odrzuć ofertę", tresc_przycisku)
        self.assertIn(ikony.SCIEZKI["x"], tresc_przycisku)

        # Modal Tablera z kafelkami powodów, polem „inny powód” oraz przyciskami „Odrzuć” i „Anuluj”
        self.assertIn(f'id="{modal_id}"', art)
        self.assertIn('role="dialog"', art)
        self.assertIn('class="modal ', art)
        self.assertIn('class="modal-dialog', art)
        self.assertIn('class="modal-content"', art)
        for powod in strona.POWODY_ODRZUTU:
            self.assertIn(f'name="powod" value="{powod}"', art)
        self.assertIn('name="inny_powod"', art)
        self.assertIn("Inny powód", art)
        self.assertRegex(art, r'<button\b[^>]*type="submit"[^>]*>.*?Odrzuć</button>')
        self.assertRegex(art, r'<button\b[^>]*data-modal-zamknij[^>]*>Anuluj</button>')
        # Pole „inny powód” leży w osobnym formularzu niż kafelki, więc Enter w polu wysyła własny powód
        inny_form = re.search(r'<form\b[^>]*class="cv-odrzuc-inny-form"[^>]*>(.*?)</form>', art, re.S)
        self.assertIsNotNone(inny_form)
        self.assertIn('name="inny_powod"', inny_form.group(1))
        self.assertNotIn('name="powod"', inny_form.group(1))

    def test_modal_korzysta_z_ustawienia_powody_odrzutu_gdy_niepuste(self):
        self.kon.dane["powody_odrzutu"] = ["za niska stawka", "nie ta branża"]
        h = self.html("?oferta=625-11")
        art = _artykul(h)
        self.assertIn('name="powod" value="za niska stawka"', art)
        self.assertIn('name="powod" value="nie ta branża"', art)
        self.assertNotIn(f'name="powod" value="{strona.POWODY_ODRZUTU[0]}"', art)
        self.assertIn('name="inny_powod"', art)

    def test_na_sucho_wylacza_przycisk_otwarcia_modala_kafelki_i_pole_wlasne(self):
        from automat import strona_pulpit

        h = strona_pulpit.strona_pulpit(self.widok(aktywna=False), {"oferta": ["625-11"]})
        art = _artykul(h)
        otworz = re.search(r'<button\b[^>]*data-modal-otworz="[^"]+"[^>]*>', art)
        self.assertIsNotNone(otworz)
        self.assertIn(" disabled", otworz.group(0))
        for btn in re.findall(r'<button\b[^>]*type="submit"[^>]*>', art):
            self.assertIn(" disabled", btn)
        pole = re.search(r'<input\b[^>]*name="inny_powod"[^>]*>', art)
        self.assertIsNotNone(pole)
        self.assertIn(" disabled", pole.group(0))


class TestModalOdrzuceniaEkranOferty(SwiatDzis):
    """Ekran `/oferta/<tab>/<wiersz>`: modal Tablera zamiast `<details>`, także dla ofert z magazynu."""

    def test_ekran_oferty_ma_przycisk_odrzuc_i_modal_bez_details(self):
        for sciezka in ("oferta/625/11", "oferta/625/13"):
            with self.subTest(sciezka=sciezka):
                h = self.html(sciezka)
                self.assertNotIn("Pomiń z konkretnym powodem", h)
                self.assertNotIn('class="cv-reject"', h)
                self.assertNotIn("<select", h)
                przyciski = re.findall(r'<button\b[^>]*data-modal-otworz="([^"]+)"[^>]*>(.*?)</button>', h, re.S)
                self.assertEqual(len(przyciski), 1, sciezka)
                modal_id, tresc = przyciski[0]
                self.assertIn("Odrzuć ofertę", tresc)
                self.assertIn(ikony.SCIEZKI["x"], tresc)
                self.assertIn(f'id="{modal_id}"', h)
                self.assertIn('name="inny_powod"', h)
                for powod in strona.POWODY_ODRZUTU:
                    self.assertIn(f'name="powod" value="{powod}"', h)

    def test_oferta_z_magazynu_spoza_biegu_ma_odrzuc_a_juz_odrzucona_nie_ma(self):
        # Oferta #50 istnieje tylko w magazynie (nie w ostatnim biegu) i nie jest zajęta
        m = MagazynSqlite(self.kon)
        m.wstaw(
            625,
            [
                {
                    "id": 50,
                    "tytul": "Automation Engineer",
                    "firma": "MagFirma",
                    "zrodlo": "czujka:pracuj",
                    "pobrano": f"{DZIS.isoformat()}T10:00:00Z",
                    "url": "https://www.pracuj.pl/praca/50",
                    "triaz": "KANDYDAT",
                    "ocena": "85%",
                }
            ],
            zachowaj_id=True,
        )
        m.zamknij()

        h = self.html("oferta/625/50")
        self.assertIn("Odrzuć ofertę", h)
        self.assertIn("data-modal-otworz=", h)

        # Po odrzuceniu ekran oferty nie pokazuje już przycisku „Odrzuć ofertę”
        kod, _, _ = self.zadanie(
            "POST",
            "klik",
            {"akcja": "odrzuc", "tab": "625", "wiersz": "50", "inny_powod": "zły zakres", "znacznik": self.zn},
        )
        self.assertEqual(kod, 303)
        h_po = self.html("oferta/625/50")
        self.assertNotIn("data-modal-otworz=", h_po)
        self.assertNotIn('name="akcja" value="odrzuc"', h_po)

    def test_karta_zatrzymania_kanalu_uzywa_modala_bez_details(self):
        from automat import oferta_kanal_karta as okk
        from automat import stan_oferty_opis as opis

        d = opis.opisz(
            st.ZATRZYMANA,
            "kanał prowadzi do innej oferty: na stronie: „Inna rola” (ashby), w wierszu: „Moja rola” (Firma X)",
        )
        html = okk.karta_zatrzymania_kanalu(d, 625, 99, self.zn, True, strona.POWODY_ODRZUTU, id_prefiks="dzis-kanal")
        self.assertNotIn("<details", html)
        przyciski = re.findall(r'<button\b[^>]*data-modal-otworz="([^"]+)"[^>]*>(.*?)</button>', html, re.S)
        self.assertEqual(len(przyciski), 1, przyciski)
        modal_id, tresc = przyciski[0]
        self.assertIn("Odrzuć ofertę", tresc)
        self.assertIn(ikony.SCIEZKI["x"], tresc)
        self.assertIn(f'id="{modal_id}"', html)
        self.assertIn('class="modal ', html)
        self.assertIn('name="inny_powod"', html)
        for powod in strona.POWODY_ODRZUTU:
            self.assertIn(f'name="powod" value="{powod}"', html)


class TestZapisOdrzuceniaPowodZListyIWlasny(unittest.TestCase):
    """Zapis odrzucenia: powód z listy, własny powód, walidacja i brak regresji dla powodu spoza listy."""

    def setUp(self):
        self.kat = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.kat, True)
        self.kon = pomoc.kon(2)
        self.kon.dane["sciezki"]["stan_db"] = str(self.kat / "stan.db")
        self.stan = st.Stan(self.kon["sciezki"]["stan_db"], 2)
        self.addCleanup(self.stan.zamknij)
        self.stan.zapisz_bieg(
            {
                "data": "2026-12-02",
                "poziom": 2,
                "kolejka": [
                    {"tab": 625, "id": 1, "firma": "Alfa", "tytul": "Rola 1", "url": "https://x.test/1", "ocena": 85},
                    {"tab": 625, "id": 2, "firma": "Beta", "tytul": "Rola 2", "url": "https://x.test/2", "ocena": 80},
                    {"tab": 625, "id": 3, "firma": "Gamma", "tytul": "Rola 3", "url": "https://x.test/3", "ocena": 78},
                ],
                "pominiete": [],
                "do_potwierdzenia": [],
                "liczby": {"kolejka": 3, "pominiete": 0},
            }
        )
        self.zn = strona.znacznik(self.kon["strona.token"])
        self.data = datetime.date(2026, 12, 2)

    def _klik(self, mag, wiersz: int, **pola):
        dane = {"znacznik": self.zn, "akcja": "odrzuc", "tab": "625", "wiersz": str(wiersz), **pola}
        return sv.obsluz_klik(self.kon, mag, self.stan, dane, self.data)

    def test_odrzucenie_z_powodem_z_listy_zapisuje_status_i_decyzje(self):
        mag = AtrapaMagazynu()
        kod, _ = self._klik(mag, 1, powod="dziedzina poza profilem")
        self.assertEqual(kod, 303)
        self.assertEqual(
            mag.zapisy,
            [(625, 1, "ODRZUCONE 2026-12-02 (decyzja właściciela: strona, dziedzina poza profilem)", "wlasciciel:strona")],
        )
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.ODRZUCONA)
        dz = self.stan.db.execute("SELECT zrodlo, powod, do_stanu FROM decyzje WHERE wiersz=1").fetchone()
        self.assertEqual((dz["zrodlo"], dz["powod"], dz["do_stanu"]), ("wlasciciel:strona", "dziedzina poza profilem", st.ODRZUCONA))

    def test_odrzucenie_z_wlasnym_powodem_zapisuje_status_i_decyzje(self):
        mag = AtrapaMagazynu()
        kod, _ = self._klik(mag, 1, inny_powod="  za niska   stawka B2B\nna ten etap  ")
        self.assertEqual(kod, 303)
        self.assertEqual(
            mag.zapisy,
            [(625, 1, "ODRZUCONE 2026-12-02 (decyzja właściciela: strona, za niska stawka B2B na ten etap)", "wlasciciel:strona")],
        )
        self.assertEqual(self.stan.stan_wiersza(625, 1), st.ODRZUCONA)
        dz = self.stan.db.execute("SELECT zrodlo, powod, do_stanu FROM decyzje WHERE wiersz=1").fetchone()
        self.assertEqual(
            (dz["zrodlo"], dz["powod"], dz["do_stanu"]),
            ("wlasciciel:strona", "za niska stawka B2B na ten etap", st.ODRZUCONA),
        )

    def test_odrzucenie_z_inny_powod_i_kafelkiem_inny_powod_uzywa_wpisanego_tekstu(self):
        mag = AtrapaMagazynu()
        kod, _ = self._klik(mag, 2, powod="inny powód", inny_powod="praca w weekendy")
        self.assertEqual(kod, 303)
        self.assertEqual(
            mag.zapisy,
            [(625, 2, "ODRZUCONE 2026-12-02 (decyzja właściciela: strona, praca w weekendy)", "wlasciciel:strona")],
        )

    def test_pusty_albo_za_dlugi_wlasny_powod_daje_400_bez_zapisu(self):
        mag = AtrapaMagazynu()
        kod_pusty, kom_pusty = self._klik(mag, 3, inny_powod="   ")
        self.assertEqual(kod_pusty, 400)
        self.assertTrue(kom_pusty)
        kod_dlugi, _ = self._klik(mag, 3, inny_powod="x" * 201)
        self.assertEqual(kod_dlugi, 400)
        self.assertEqual(mag.zapisy, [])
        self.assertEqual(self.stan.stan_wiersza(625, 3), st.NOWA)


class TestOdrzucenieBezPrzeladowania(SwiatDzis):
    """Zapis przez X-Fragment: 1 z własnym powodem i z listy: wiersz znika, liczniki się aktualizują."""

    def _post_fragment(self, pola: dict, adres: str):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        nag = {
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Fragment": "1",
            "X-Adres": adres,
        }
        c.request("POST", f"/{TOKEN}/klik", urllib.parse.urlencode(pola), nag)
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read().decode("utf-8")

    def test_odrzucenie_wlasnym_powodem_na_dzis_usuwa_wiersz_i_aktualizuje_liczniki(self):
        kod, _, html = self._post_fragment(
            {
                "akcja": "odrzuc",
                "tab": "625",
                "wiersz": "11",
                "inny_powod": "nie pasuje strefa czasowa",
                "znacznik": self.zn,
            },
            "?oferta=625-11",
        )
        self.assertEqual(kod, 200)
        self.assertNotIn("<!doctype", html.lower())
        self.assertIn('data-podmien="cv-nav"', html)
        self.assertIn('data-podmien="cv-dzis"', html)
        self.assertNotIn("oferta=625-11", html)
        self.assertIn("Masz dziś 2 sprawy do załatwienia", html)
        self.assertTrue(
            any("decyzja właściciela: strona, nie pasuje strefa czasowa" in z[2] for z in self.mag.zapisy),
            self.mag.zapisy,
        )

    def test_pusty_powod_z_x_fragment_daje_400_z_komunikatem_bledu(self):
        kod, _, html = self._post_fragment(
            {
                "akcja": "odrzuc",
                "tab": "625",
                "wiersz": "11",
                "inny_powod": "",
                "znacznik": self.zn,
            },
            "?oferta=625-11",
        )
        self.assertEqual(kod, 400)
        self.assertIn('data-komunikat="blad"', html)

    def test_odrzucenie_na_ekranie_oferty_z_x_fragment_odswieza_oferte_i_usuwa_przycisk(self):
        kod, _, html = self._post_fragment(
            {
                "akcja": "odrzuc",
                "tab": "625",
                "wiersz": "13",
                "powod": strona.POWODY_ODRZUTU[0],
                "znacznik": self.zn,
            },
            "oferta/625/13",
        )
        self.assertEqual(kod, 200)
        self.assertIn('data-podmien="cv-oferta"', html)
        self.assertIn('data-podmien="cv-nav"', html)
        self.assertNotIn("data-modal-otworz=", html)

    def test_panel_js_obsluguje_otwieranie_i_zamykanie_modala_odrzucenia(self):
        kod, _, js = self.zadanie("GET", "panel.js")
        self.assertEqual(kod, 200)
        for znacznik in ("data-modal-otworz", "data-modal-zamknij", "data-modal-blad", "Escape", "modal-open"):
            self.assertIn(znacznik, js, znacznik)

    def test_autozapis_ustawien_naklada_cv_busy_tylko_na_kotwice_pola_a_nie_caly_formularz(self):
        """Regresja cv-match-29: w `wyslijPost` autozapis ustawień oznacza `cv-busy` zmieniane pole, nie cały `.ust-form`."""
        kod, _, js = self.zadanie("GET", "panel.js")
        self.assertEqual(kod, 200)
        m = re.search(r"var celZajety\s*=\s*([^;]+);", js)
        self.assertIsNotNone(m, "brak przypisania celZajety w wyslijPost")
        wyr = m.group(1)
        self.assertIn("kotwica", wyr, f"celZajety musi uwzględniać kotwica dla autozapisu: {wyr}")
        self.assertIn("data-modal-blad", wyr, f"celZajety powinien pomijać [data-modal-blad]: {wyr}")

        node = shutil.which("node")
        if node:
            skrypt = r"""
const fs = require("fs");
const kod = fs.readFileSync(0, "utf8");
const m = kod.match(/var celZajety\s*=\s*([^;]+);/);
if (!m) throw new Error("brak celZajety");
const ocen = new Function("submitter", "kotwica", "form", "return (" + m[1] + ");");
const el = (attrs) => ({
  hasAttribute: (k) => Object.prototype.hasOwnProperty.call(attrs, k),
});
const form = el({ class: "ust-form" });
const pole = el({ "data-pole": "model" });
const modalBlad = el({ "data-modal-blad": "" });
const przycisk = el({ type: "submit" });

// 1. Autozapis ustawień (submitter = null, kotwica = kontener pola) -> cv-busy tylko na polu, nie na całym formularzu
if (ocen(null, pole, form) !== pole) throw new Error("autozapis nie wybrał kotwicy pola");
// 2. Modal bez submittera (kotwica = [data-modal-blad]) -> pomija kotwicę i bierze form
if (ocen(null, modalBlad, form) !== form) throw new Error("modal bez submittera nie pominął [data-modal-blad]");
// 3. Kliknięcie przycisku (kafelka lub Odrzuć) -> bierze submitter
if (ocen(przycisk, modalBlad, form) !== przycisk) throw new Error("kliknięcie nie wybrało submittera");
// 4. Autozapis bez kotwicy -> spada na form
if (ocen(null, null, form) !== form) throw new Error("brak kotwicy nie spadł na form");
"""
            wynik = subprocess.run([node, "-e", skrypt], input=js, text=True, capture_output=True, timeout=10)
            self.assertEqual(wynik.returncode, 0, wynik.stderr or wynik.stdout)


if __name__ == "__main__":
    unittest.main()
