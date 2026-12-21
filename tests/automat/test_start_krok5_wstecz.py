"""„Wstecz” w kroku 5 kreatora nie gubi tekstu CV (wklejonego, z PDF, z DOCX, z poprawkami) ani zaznaczeń na ekranie faktów.

Wywołania funkcji w procesie testu (`serwer_baza.obsluz`, `strona_start`, `serwer_trasy.strona`), bez serwera HTTP;
dane zmyślone.
"""

import json
import re
from unittest import mock

import probki_cv as probki
from test_start_kroki import Podstawa

from automat import baza_akcje as ba
from automat import cv_plik, serwer_baza, serwer_trasy, strona_start
from automat import start_krok5_szkic as k5s
from automat import start_stan as ss
from automat.strona_widok import Widok

ID = "0123456789abcdef"
FAKTY = [
    {"temat": "doswiadczenie", "tresc": "Prowadziła kampanie e-mail dla 12 klientów.", "cytat": "kampanie e-mail dla 12 klientów",
     "plik": "00-rdzen/doswiadczenie.md"},
    {"temat": "doswiadczenie", "tresc": "Tworzyła raporty sprzedaży.", "cytat": "raporty sprzedaży", "plik": "00-rdzen/doswiadczenie.md"},
    {"temat": "doswiadczenie", "tresc": "Kierowała zespołem 4 osób.", "cytat": "zespołem 4 osób", "plik": "00-rdzen/doswiadczenie.md",
     "liczba": True},
]


def pole_tekstu(html: str) -> str:
    return html.split('name="tekst"', 1)[1].split(">", 1)[1].split("</textarea>", 1)[0]


class TestWsteczKroku5(Podstawa):
    def setUp(self):
        super().setUp()
        self.kroki_1_2()
        ss.oznacz(self.kon, 3)

    def wstecz(self, pola: dict, w=None):
        return serwer_baza.obsluz(self.kon, self.stan, ["start", "5"], {"znacznik": self.w.zn, "wstecz": "1", **pola}, (w or self.w).aktywna, w=w or self.w)

    def przez_krok_3(self, sposob: str):
        """Z kroku „Model AI” (przed „Twoje CV”) z powrotem do kroku 5: „Dalej” albo kliknięcie kroku w pasku (bez zapisu)."""
        if sposob == "pasek":
            return
        ss.zapisz_polaczenie(self.kon, "claude-cli", "Działa.")
        odp = self.post("3", self.pola(3, model__dostawca="claude-cli"))
        self.assertEqual((odp.kod, odp.location), (303, f"/{self.w.token}/start/5"), odp.tresc[:200])

    def ekrany_kroku_5(self) -> list:
        return [strona_start.strona(self.w, 5), serwer_trasy.strona(self.w, ["start", "5"], {})]

    def wyciag(self):
        katalog = ba.dane_kandydata(self.kon) / ba.KATALOG_WYCIAGU
        katalog.mkdir(parents=True, exist_ok=True)
        (katalog / f"{ID}.json").write_text(json.dumps({"pewne": FAKTY, "niepewne": [], "zrodlo": "cv.txt"}), encoding="utf-8")

    def test_wstecz_wysyla_formularz_ekranu_a_nie_link(self):
        html = strona_start.strona(self.w, 5)
        przycisk = re.search(r'<button[^>]*name="wstecz"[^>]*>', html).group(0)
        self.assertIn(f'form="{k5s.FORM_WKLEJ}"', przycisk)
        self.assertRegex(html, rf'<form method="post" action="start/5"[^>]*id="{k5s.FORM_WKLEJ}"')
        self.wyciag()
        html = serwer_trasy.strona(self.w, ["start", "5", "fakty"], {"id": [ID]})
        self.assertIn(f'form="{k5s.FORM_FAKTY}"', re.search(r'<button[^>]*name="wstecz"[^>]*>', html).group(0))
        self.assertRegex(html, rf'<form method="post" action="start/5/zapisz"[^>]*id="{k5s.FORM_FAKTY}"')

    def test_tekst_wklejony_z_pdf_i_z_docx_wraca_z_poprawkami_po_dalej_i_z_paska(self):
        zrodla = {
            "wklejony": None,
            "pdf": ("cv.pdf", probki.pdf([probki.LINIE_CV])),
            "linkedin": ("Profile.pdf", probki.pdf([probki.LINIE_CV])),
            "docx": ("cv.docx", probki.docx(probki.LINIE_CV)),
        }
        for zrodlo, plik in zrodla.items():
            for sposob in ("dalej", "pasek"):
                with self.subTest(zrodlo=zrodlo, sposob=sposob):
                    if plik is None:
                        tekst = "\n".join(probki.LINIE_CV)
                    else:
                        typ, cialo = probki.multipart({"znacznik": self.w.zn}, ("plik", *plik))
                        odp = strona_start.obsluz_post(self.w, ["5", "plik"], cv_plik.pola_formularza(typ, cialo))
                        self.assertEqual(odp.kod, 200)
                        tekst = pole_tekstu(odp.tresc).replace("&#x27;", "'").replace("&quot;", '"').replace("&amp;", "&")
                    tekst += f"\nPoprawka po wczytaniu: {zrodlo} {sposob}"
                    self.assertEqual(self.wstecz({"tekst": tekst}), (303, "", "start/3"))
                    self.przez_krok_3(sposob)
                    for html in self.ekrany_kroku_5():
                        self.assertIn(f"Poprawka po wczytaniu: {zrodlo} {sposob}", pole_tekstu(html))
                        self.assertIn(probki.LINIE_CV[0], pole_tekstu(html))

    def test_ekran_faktow_wraca_z_tym_samym_wyciagiem_zaznaczeniami_i_poprawkami(self):
        self.wyciag()
        # domyślnie: fakty 0 i 1 zaznaczone, 2 (z liczbą) nie; użytkownik odwraca wybór i poprawia treść faktu 1
        pola = {"wyciag": ID, "f1": "ok", "f2": "ok", "t1": "Tworzyła miesięczne raporty sprzedaży."}
        self.assertEqual(self.wstecz(pola), (303, "", "start/3"))
        for sposob in ("dalej", "pasek"):
            self.przez_krok_3(sposob)
            for html in self.ekrany_kroku_5():
                with self.subTest(sposob=sposob):
                    self.assertIn(f'name="wyciag" value="{ID}"', html)
                    self.assertNotRegex(html, r'<input type="checkbox" id="f0" name="f0" value="ok" checked>')
                    self.assertRegex(html, r'<input type="checkbox" id="f1" name="f1" value="ok" checked>')
                    self.assertRegex(html, r'<input type="checkbox" id="f2" name="f2" value="ok" checked>')
                    self.assertIn("Tworzyła miesięczne raporty sprzedaży.</textarea>", html)
                    self.assertIn("Zaznaczone: <span data-ile>2</span> z 3", html)

    def test_inne_cv_i_zapis_faktow_zamykaja_ekran_faktow_ze_szkicu(self):
        self.wyciag()
        self.wstecz({"wyciag": ID, "f0": "ok"})
        html = serwer_trasy.strona(self.w, ["start", "5"], {"inne": ["1"]})
        self.assertIn('name="tekst"', html)
        self.assertNotIn('name="wyciag"', html)
        with mock.patch.object(serwer_baza.koszyki_panel, "po_imporcie"), mock.patch.object(serwer_baza.koszyki_panel, "po_zmianie_bazy"):
            kod, _, adres = serwer_baza.obsluz(self.kon, self.stan, ["start", "5", "zapisz"], {"znacznik": self.w.zn, "wyciag": ID, "f0": "ok"}, w=self.w)
        self.assertEqual((kod, adres), (303, "start/5?zapisano=1"))
        self.assertIsNone(ss.szkic(self.kon, 5))
        self.assertIn('name="tekst"', strona_start.strona(self.w, 5))

    def test_wygasly_wyciag_ze_szkicu_daje_ekran_wklejania(self):
        self.wstecz({"wyciag": ID, "f0": "ok"})  # pliku wyciągu nie ma
        html = strona_start.strona(self.w, 5)
        self.assertIn('name="tekst"', html)

    def test_tryb_tylko_do_odczytu_niczego_nie_zapisuje(self):
        przed = ss.plik_stanu(self.kon).read_bytes()
        podglad = Widok(self.kon, self.stan, self.w.zn, False)
        self.assertEqual(self.wstecz({"tekst": "Tekst z podglądu"}, w=podglad), (303, "", "start/3"))
        self.assertEqual(ss.plik_stanu(self.kon).read_bytes(), przed)

    def test_fragment_po_wstecz_pokazuje_krok_modelu_z_nowym_adresem(self):
        """Przeglądarka z JS wysyła „Wstecz” z `X-Fragment: 1`: odpowiedź to ekran kroku „Model AI” i nowy adres paska."""
        from automat import serwer_fragmenty as sf

        pola = {"znacznik": self.w.zn, "wstecz": "1", "tekst": "Tekst CV do zachowania"}
        kod, tresc, adres = serwer_baza.obsluz(self.kon, self.stan, ["start", "5"], pola, w=self.w)
        kod, html, naglowki = sf.fragment_po_bazie(self.w, ["start", "5"], pola, kod, tresc, adres, "start/5")
        self.assertEqual((kod, naglowki.get(sf.NAGLOWEK_NOWY_ADRES)), (200, "start/3"))
        self.assertIn('name="model.dostawca"', html)
        self.assertIn("Tekst CV do zachowania", pole_tekstu(strona_start.strona(self.w, 5)))
