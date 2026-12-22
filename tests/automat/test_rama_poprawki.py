"""Testy poprawek 1:1 wspólnej ramy panelu (cv-match-98): górny pasek, lewy pasek, przycisk Asystent, kreator."""

from __future__ import annotations

import json
import os
import re
import unittest

from test_rama_tabler import DanePelnegoPanelu, SwiatPelny

from automat import cykl, dziennik, ikony, rama, stan as st

PLUS_SCIEZKI = ikony.SCIEZKI["plus"]
TYTULY_EKRANOW: dict[str, str] = {
    "": "Do zrobienia",
    "oferty": "Oferty",
    "oferty?dzien=dzis": "Oferty",
    "wyslane": "Wysłane",
    "oferta/625/101": "Teczka oferty",
    "dziennik": "Praca automatu i koszty",
    "dziennik?okno=dzis": "Praca automatu i koszty",
    "dziennik?okno=7": "Praca automatu i koszty",
    "dziennik?okno=30": "Praca automatu i koszty",
    "baza": "Moje CV",
    "baza/cv": "Moje CV",
    "baza/wklej": "Moje CV",
    "baza/historia": "Moje CV",
    "baza/rozmowa": "Kilka pytań o to, czego w CV nie ma",
    "baza/pytania": "Tryb zbiorczego uzupełniania pytań i faktów",
    "ustawienia": "Ustawienia",
    "ustawienia/profil": "Ustawienia",
    "ustawienia/szukanie": "Ustawienia",
    "ustawienia/ocena": "Ustawienia",
    "ustawienia/samodzielnosc": "Ustawienia",
    "ustawienia/modele": "Ustawienia",
    "ustawienia/konta": "Ustawienia",
    "ustawienia/harmonogram": "Ustawienia",
    "zaawansowane": "Ustawienia",
}


class TestRamaPoprawkiJednostkowe(unittest.TestCase):
    def test_wyglad_css_ma_pasek_86_px_i_kafelki_z_podpisami(self):
        css = rama.WYGLAD_CSS
        self.assertRegex(css, r"\.cv-shell\s*\{[^}]*grid-template-columns:\s*86px\s+minmax\(0,\s*1fr\)")
        kafelek = re.search(r"\.cv-nav-item\s*\{([^}]*)", css).group(1)
        for deklaracja in ("flex-direction: column", "width: 100%", "gap: 5px", "padding: 10px 4px"):
            self.assertIn(f"{deklaracja};", kafelek)
        self.assertRegex(css, r"\.cv-nav-item\.active\s*\{[^}]*background:\s*var\(--mint-soft\)")
        self.assertRegex(css, r"\.cv-nav-item\.active\s+\.cv-nav-badge\.subtle\s*\{[^}]*background:\s*var\(--mint-dark\)[^}]*color:\s*#ffffff")
        self.assertRegex(css, r"\.nav-status-dot\s*\{[^}]*border-radius:\s*50%")

    def test_ikona_moje_cv_to_dokument_z_dwiema_liniami_bez_liter_cv(self):
        html = rama.strona_html("Tytuł", "baza", "<p>x</p>", "tok")
        nav = re.search(r'<nav\b[^>]*id="cv-nav"[^>]*>(.*?)</nav>', html, re.S)
        self.assertIsNotNone(nav)
        link_baza = re.search(r'<a\b[^>]*href="baza"[^>]*>.*?</a>', nav.group(1), re.S)
        self.assertIsNotNone(link_baza)
        self.assertIn(ikony.SCIEZKI["file-lines"], link_baza.group(0))
        self.assertNotIn(ikony.SCIEZKI["file-cv"], link_baza.group(0))

    def test_pasek_gorny_ma_slot_na_wlasna_pigulke_i_przycisk_asystenta_z_plusem(self):
        html = rama.strona_html(
            "Wysłane",
            "wyslane",
            "<p>x</p>",
            "tok",
            pasek_lewa='<div class="page-title-row"><h1 class="page-h1">Wysłane</h1></div>',
            pasek_prawa='<div class="mail-status-pill">Poczta sprawdzona dziś, 06:00</div>',
        )
        topbar = re.search(r'<header\b[^>]*class="[^"]*cv-topbar[^"]*"[^>]*>(.*?)</header>', html, re.S)
        self.assertIsNotNone(topbar)
        tb = topbar.group(1)
        self.assertIn("Wysłane", tb)
        self.assertIn("Poczta sprawdzona dziś, 06:00", tb)
        self.assertNotIn("CV Match", html)
        self.assertNotIn("cv-cykl", tb)
        btn = re.search(r'<button\b[^>]*data-agent-katalog[^>]*>.*?</button>', tb, re.S)
        self.assertIsNotNone(btn)
        self.assertIn(PLUS_SCIEZKI, btn.group(0))
        self.assertIn("Asystent", btn.group(0))

    def test_kropka_stanu_automatu_zmienia_klase_dla_ostrzezenia_i_bledu(self):
        for stan, oczekiwana in (("ok", 'class="nav-status-dot"'), ("warn", 'class="nav-status-dot warn"'), ("error", 'class="nav-status-dot error"')):
            html = rama.strona_html("Tytuł", "dziennik", "<p>x</p>", "tok", stan_automatu=stan)
            link_auto = re.search(r'<a\b[^>]*href="dziennik"[^>]*>.*?</a>', html, re.S)
            self.assertIsNotNone(link_auto)
            self.assertIn(oczekiwana, link_auto.group(0), stan)

    def test_pasek_gorny_nie_dopisuje_pigulki_cyklu_podczas_biegu_gdy_ekran_jej_nie_chce(self):
        html = rama.strona_html(
            "Ustawienia",
            "ustawienia",
            "<p>x</p>",
            "tok",
            wskaznik="Szukam teraz, krok 2 z 5, od 12:00",
            trwa=True,
        )
        topbar = re.search(r'<header\b[^>]*class="[^"]*cv-topbar[^"]*"[^>]*>(.*?)</header>', html, re.S)
        self.assertIsNotNone(topbar)
        self.assertNotIn("cv-cykl", topbar.group(1))
        self.assertNotIn("fragment/pasek", html)


class TestRamaPoprawkiHTTP(SwiatPelny):
    def _trasy_poza_kreatorem(self) -> list[tuple[str, str]]:
        trasy = list(TYTULY_EKRANOW.items())
        trasy.extend([
            (f"baza/fakty/{self.temat}", "Moje CV"),
            (f"baza/popraw?skrot={self.skrot}", "Moje CV"),
            (f"baza/usun?skrot={self.skrot}", "Moje CV"),
            ("teczka/625/777/pytania.md", "Pytania do Ciebie"),
        ])
        return trasy

    def test_kazdy_adres_get_poza_kreatorem_ma_tytul_bez_cv_match_asystenta_i_kropke_automatu(self):
        # Otwarte pytanie przy ofercie daje pomarańczową plakietkę na „Moje CV”.
        s = st.Stan(self.kon["sciezki.stan_db"], 2)
        try:
            o = {"tab": 625, "id": 777, "firma": "Beta", "tytul": "Lead", "url": "https://example.test/777"}
            s.przejdz(625, 777, st.WYBRANA, "test", "napisz", o)
            s.przejdz(625, 777, st.ZWIAD, "test", "zwiad", o)
            s.przejdz(625, 777, st.CV_W_TOKU, "test", "cv", o)
            s.przejdz(625, 777, st.CZEKA, "test", "pytania", o)
        finally:
            s.zamknij()
        teczka_777 = self.kat / "wyniki" / "beta-lead-2026-12-07"
        teczka_777.mkdir(parents=True, exist_ok=True)
        (teczka_777 / "_automat.json").write_text(json.dumps({"tab": 625, "wiersz": 777}), encoding="utf-8")
        (teczka_777 / "pytania.md").write_text(
            "# Pytania\n\n## 1. Zwiad (blokuje)\n- **Pytanie:** Czy masz prawo jazdy?\n", encoding="utf-8"
        )

        for sciezka, oczekiwany_tytul in self._trasy_poza_kreatorem():
            with self.subTest(sciezka=sciezka or "/"):
                kod, _, dane = self.get_panel(sciezka)
                self.assertEqual(kod, 200, f"GET /{sciezka} -> {kod}")
                html = dane.decode("utf-8")

                # Zero napisu „CV Match” na całym ekranie
                self.assertNotIn("CV Match", html)

                # Górny pasek ma tytuł ekranu i ikonę Asystenta zgodną z makietą widoku.
                topbar = re.search(r'<header\b[^>]*class="[^"]*cv-topbar[^"]*"[^>]*>(.*?)</header>', html, re.S)
                self.assertIsNotNone(topbar, f"brak .cv-topbar na /{sciezka}")
                tb = topbar.group(1)
                self.assertIn(oczekiwany_tytul, tb, f"brak tytułu {oczekiwany_tytul!r} w .cv-topbar na /{sciezka}")

                btn = re.search(r'<button\b[^>]*data-agent-katalog[^>]*>.*?</button>', tb, re.S)
                self.assertIsNotNone(btn, f"brak przycisku Asystent w .cv-topbar na /{sciezka}")
                if sciezka == "":
                    self.assertIn(ikony.SCIEZKI["sparkle"], btn.group(0), "przycisk Asystent bez ikony gwiazdki na /")
                elif sciezka.startswith("ustawienia") or sciezka.split("?", 1)[0] in {"dziennik", "zaawansowane"}:
                    self.assertIn(ikony.SCIEZKI["message-circle-question"], btn.group(0))
                    self.assertIn("<span>+ Asystent</span>", btn.group(0))
                else:
                    self.assertIn(PLUS_SCIEZKI, btn.group(0), f"przycisk Asystent bez ikony plusa na /{sciezka}")
                self.assertIn("Asystent", btn.group(0))

                # Kropka stanu przy „Automat” oraz ikona dokumentu z 2 liniami przy „Moje CV” (z jednym otwartym pytaniem w danych testowych)
                nav = re.search(r'<nav\b[^>]*id="cv-nav"[^>]*>(.*?)</nav>', html, re.S)
                self.assertIsNotNone(nav)
                self.assertEqual(
                    re.findall(r'</svg><span>([^<]+)</span></a>', nav.group(1)),
                    ["Do zrobienia", "Oferty", "Wysłane", "Moje CV", "Automat", "Ustawienia"],
                )
                link_auto = re.search(r'<a\b[^>]*href="dziennik"[^>]*>.*?</a>', nav.group(1), re.S)
                self.assertIsNotNone(link_auto)
                self.assertIn("nav-status-dot", link_auto.group(0), f"brak kropki stanu przy Automat na /{sciezka}")
                link_baza = re.search(r'<a\b[^>]*href="baza"[^>]*>.*?</a>', nav.group(1), re.S)
                self.assertIsNotNone(link_baza)
                self.assertIn(ikony.SCIEZKI["file-lines"], link_baza.group(0))
                self.assertRegex(link_baza.group(0), r'class="cv-nav-badge warn"[^>]*>1</span>')

                # Brak zduplikowanych nagłówków ekranu wewnątrz szarego obszaru .cv-canvas
                main_m = re.search(r'<main\b[^>]*id="cv-main"[^>]*>(.*?)</main>', html, re.S)
                self.assertIsNotNone(main_m)
                main_html = main_m.group(1)
                for stary_naglowek in ("cv-oferty-head", "offer-subbar", "wyslane-head", "cv-baza-head", "zb-glowa", "cv-dz-head", "ust-top-bar"):
                    self.assertNotIn(stary_naglowek, main_html, f"zduplikowany nagłówek {stary_naglowek} w .canvas na /{sciezka}")

    def test_sama_sprzecznosc_nie_zwieksza_licznika_pytan_moje_cv(self):
        # Dodaj parę sprzecznych wpisów (fakt + zakaz) bez otwartych pytań.
        rdzen = self.dane / "baza-nowa" / "00-rdzen"
        dosw = rdzen / "doswiadczenie.md"
        braki = rdzen / "swiadome-braki.md"
        dosw.write_text(
            dosw.read_text(encoding="utf-8") + "\n- **Google Ads** — prowadzi kampanie w wyszukiwarce.\n",
            encoding="utf-8",
        )
        braki.write_text(
            braki.read_text(encoding="utf-8") + "\n- ⛔ **Google Ads** — nie prowadziła kampanii płatnych.\n",
            encoding="utf-8",
        )
        kod, _, dane = self.get_panel("baza")
        self.assertEqual(kod, 200)
        html = dane.decode("utf-8")
        nav = re.search(r'<nav\b[^>]*id="cv-nav"[^>]*>(.*?)</nav>', html, re.S)
        self.assertIsNotNone(nav)
        link_baza = re.search(r'<a\b[^>]*href="baza"[^>]*>.*?</a>', nav.group(1), re.S)
        self.assertIsNotNone(link_baza)
        self.assertNotIn("cv-nav-badge warn", link_baza.group(0))

    def test_stan_cyklu_nie_stoi_dwa_razy(self):
        for sciezka in ("", "dziennik", "oferty", "wyslane", "oferta/625/101", "baza", "ustawienia"):
            with self.subTest(sciezka=sciezka or "/"):
                kod, _, dane = self.get_panel(sciezka)
                self.assertEqual(kod, 200)
                html = dane.decode("utf-8")
                ile_cykl = len(re.findall(r'class="[^"]*(?<![\w-])(?:cv-cykl|cycle-status|cycle-status-pill)(?![\w-])[^"]*"', html))
                self.assertLessEqual(ile_cykl, 1, f"stan cyklu stoi {ile_cykl} razy na /{sciezka}")

    def _utworz_teczke_pytan(self):
        s = st.Stan(self.kon["sciezki.stan_db"], 2)
        try:
            o = {"tab": 625, "id": 777, "firma": "Beta", "tytul": "Lead", "url": "https://example.test/777"}
            s.przejdz(625, 777, st.WYBRANA, "test", "napisz", o)
            s.przejdz(625, 777, st.ZWIAD, "test", "zwiad", o)
            s.przejdz(625, 777, st.CV_W_TOKU, "test", "cv", o)
            s.przejdz(625, 777, st.CZEKA, "test", "pytania", o)
        finally:
            s.zamknij()
        teczka_777 = self.kat / "wyniki" / "beta-lead-2026-12-07"
        teczka_777.mkdir(parents=True, exist_ok=True)
        (teczka_777 / "_automat.json").write_text(json.dumps({"tab": 625, "wiersz": 777}), encoding="utf-8")
        (teczka_777 / "pytania.md").write_text(
            "# Pytania\n\n## 1. Zwiad (blokuje)\n- **Pytanie:** Czy masz prawo jazdy?\n", encoding="utf-8"
        )

    def _ustaw_cykl_w_biegu(self, cykl_id: str = "2026-11-08T13:00:00+00:00"):
        blokada = self.kat / "cykl.lock"
        blokada.write_text(f"{os.getpid()}\n{cykl_id}\n", encoding="utf-8")
        self.addCleanup(lambda: blokada.unlink(missing_ok=True))
        return blokada

    def test_podczas_trwajacego_cyklu_pigulka_nie_wraca_na_ekrany_bez_niej_i_nie_stoi_dwa_razy(self):
        self._utworz_teczke_pytan()
        self._ustaw_cykl_w_biegu()
        wzorzec_cykl = r'class="[^"]*(?<![\w-])(?:cv-cykl|cycle-status|cycle-status-pill)(?![\w-])[^"]*"'
        for sciezka, oczekiwany_tytul in self._trasy_poza_kreatorem():
            with self.subTest(sciezka=sciezka or "/"):
                kod, _, dane = self.get_panel(sciezka)
                self.assertEqual(kod, 200, f"GET /{sciezka} -> {kod}")
                html = dane.decode("utf-8")
                self.assertNotIn("CV Match", html)
                topbar = re.search(r'<header\b[^>]*class="[^"]*cv-topbar[^"]*"[^>]*>(.*?)</header>', html, re.S)
                self.assertIsNotNone(topbar)
                tb = topbar.group(1)
                self.assertIn(oczekiwany_tytul, tb)
                ile_cykl = len(re.findall(wzorzec_cykl, html))
                if sciezka == "":
                    self.assertEqual(ile_cykl, 1, "na / stan cyklu stoi tylko raz (w karcie Hero)")
                    self.assertNotIn("cv-cykl", tb)
                    self.assertNotIn("fragment/pasek", tb)
                    self.assertIn('data-odswiez="fragment/pasek" data-co="60"', html)
                elif sciezka == "oferty" or sciezka.startswith("oferty?"):
                    self.assertEqual(ile_cykl, 1, f"na /{sciezka} stan cyklu stoi dokładnie raz")
                    self.assertIn('data-odswiez="fragment/pasek/oferty" data-co="60"', tb)
                elif sciezka == "dziennik" or sciezka.startswith("dziennik?"):
                    self.assertEqual(ile_cykl, 1, f"na /{sciezka} stan cyklu stoi dokładnie raz")
                    self.assertIn("cycle-status-pill running", tb)
                    self.assertIn('data-odswiez="fragment/pasek/dziennik" data-co="60"', tb)
                else:
                    self.assertEqual(ile_cykl, 0, f"globalna pigułka cyklu wróciła na /{sciezka} w trakcie cyklu")
                    self.assertNotIn("fragment/pasek", html, f"nieoczekiwane odświeżanie cyklu na /{sciezka}")

    def test_kreator_ma_wlasny_naglowek_z_makiety_bez_ramy(self):
        for sciezka in ("start", "start/1", "start/2", "start/5", "start/5/rozmowa/1", "start/7"):
            with self.subTest(sciezka=sciezka):
                kod, _, dane = self.get_panel(sciezka)
                self.assertEqual(kod, 200, f"GET /{sciezka} -> {kod}")
                html = dane.decode("utf-8")
                self.assertNotIn("cv-rail", html)
                self.assertNotIn("cv-topbar", html)
                self.assertNotIn("CV Match", html)
                nag = re.search(r'<header\b[^>]*class="[^"]*onboarding-header[^"]*"[^>]*>(.*?)</header>', html, re.S)
                self.assertIsNotNone(nag)
                self.assertIn('<span class="brand-name">Pracomat</span>', nag.group(1))
                self.assertIn('id="headerAutosavePill"', nag.group(1))
                self.assertIn("Zapisano automatycznie", nag.group(1))
                self.assertIn("Pomiń konfigurację", nag.group(1))
                self.assertNotIn("Pomiń i przejdź do ofert", nag.group(1))


class TestFragmentPaska(DanePelnegoPanelu):
    def test_odswiezanie_fragmentu_paska_zachowuje_ksztalt_pigulki_dziennika_i_ofert(self):
        from pomoc_serwer import fragment_w_pamieci

        cykl_id = "2026-11-08T13:00:00+00:00"
        blokada = TestRamaPoprawkiHTTP._ustaw_cykl_w_biegu(self, cykl_id)

        # W trakcie cyklu: /dziennik zachowuje własny układ z paskiem postępu, /oferty ma stan bieżący
        kod_dz, dane_dz, _ = fragment_w_pamieci(self.kon, "fragment/pasek/dziennik")
        self.assertEqual(kod_dz, 200)
        odp_dz = json.loads(dane_dz)
        self.assertTrue(odp_dz["dalej"])
        self.assertEqual(odp_dz["klasa"], "cycle-status-pill running")
        self.assertIn("Trwa cykl szukania", odp_dz["podpowiedz"])
        self.assertIn("Trwa cykl", odp_dz["html"])
        self.assertIn("Pobrane 0, sprawdzone 0, z procentem 0", odp_dz["html"])
        self.assertIn("inline-progress-track", odp_dz["html"])
        self.assertNotIn("Krok 1/", odp_dz["html"])

        kod_of, dane_of, _ = fragment_w_pamieci(self.kon, "fragment/pasek/oferty")
        self.assertEqual(kod_of, 200)
        odp_of = json.loads(dane_of)
        self.assertTrue(odp_of["dalej"])
        self.assertIn("Pobrane 0, sprawdzone 0, z procentem 0", odp_of["html"])
        self.assertIn("status-dot-animated", odp_of["html"])

        # Po zakończeniu cyklu: /dziennik wraca do „Ostatni cykl: …”, /oferty do „Ostatnie skanowanie: …”
        s = st.Stan(self.kon["sciezki.stan_db"], 2)
        try:
            dziennik.zapisz_krok(
                s.db,
                {"cykl": cykl_id, "czas": "2026-11-08T13:12:00+00:00", "krok": "koniec", "status": "ok", "uwagi": ""},
            )
        finally:
            s.zamknij()
        blokada.unlink()

        kod_dz2, dane_dz2, _ = fragment_w_pamieci(self.kon, "fragment/pasek/dziennik")
        self.assertEqual(kod_dz2, 200)
        odp_dz2 = json.loads(dane_dz2)
        self.assertFalse(odp_dz2["dalej"])
        self.assertEqual(odp_dz2["klasa"], "cycle-status-pill")
        self.assertTrue(odp_dz2["podpowiedz"].startswith("Ostatni cykl:"))
        self.assertIn("Ostatni cykl:", odp_dz2["html"])
        self.assertNotIn("Gotowe o", odp_dz2["html"])
        self.assertNotIn("Trwa cykl", odp_dz2["html"])
        self.assertNotIn("inline-progress-track", odp_dz2["html"])

        kod_of2, dane_of2, _ = fragment_w_pamieci(self.kon, "fragment/pasek/oferty")
        self.assertEqual(kod_of2, 200)
        odp_of2 = json.loads(dane_of2)
        self.assertFalse(odp_of2["dalej"])
        self.assertIn("Ostatnie skanowanie:", odp_of2["html"])
        self.assertNotIn("Gotowe o", odp_of2["html"])
        self.assertNotIn("następne", odp_of2["html"])


if __name__ == "__main__":
    unittest.main()
