"""Testy składu i kontroli CV po kroku 3: tytuł z oferty, klauzula RODO (D-2026-09-21-01), pierwsza osoba w profilu."""

import json
import unittest
from unittest import mock

import atrapa_bramy as ab
from automat import cv_sklad
from automat import stan as st
from automat import strona_slowa as ss


def uruchom_potok(test, wiersz=None, brama=None, research_md=None, oferta_md=None):
    """Uruchamia potok dla pojedynczej oferty z atrapą bramy i atrapą PDF; zwraca (stan, powod, kroki, brama, kat)."""
    odp = dict(brama or {})
    if research_md is not None:
        def _res(krok, kw):
            (kw["katalog"] / "research-firmy.md").write_text(research_md, encoding="utf-8")
            return 'Gotowe.\n{"blokada": null}'

        odp["research"] = _res
    if oferta_md is not None:
        odp["oferta"] = json.dumps({"oferta_md": oferta_md})

    mag = ab.AtrapaMagazynu(wiersz)
    narz = ab.AtrapaNarzedzi()
    if wiersz and wiersz.get("tytul"):
        narz.ustaw["zwiad_api"]["tytul"] = wiersz["tytul"]
    b = ab.AtrapaBramy(odp)
    p, stan, wyniki = ab.zbuduj(magazyn=mag, narzedzia=narz, brama=b, test=test)
    if wiersz and wiersz.get("tytul"):
        stan.db.execute("UPDATE aplikacje SET tytul=? WHERE tab=625 AND wiersz=7", (wiersz["tytul"],))
        stan.db.commit()
    with (
        mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
        mock.patch("automat.teczka.strony_pdf", return_value=2),
    ):
        wynik = p.przetworz(625, 7)
    kat = next(wyniki.glob("alfa-studio-*"))
    return wynik, stan.aplikacja(625, 7)["powod"], stan.kroki_oferty(625, 7), b, kat


class TestTytulStanowiska(unittest.TestCase):
    def test_inny_tytul_od_modelu_zostaje_podmieniony_na_tytul_z_oferty(self):
        cv_html = (
            "<h1>Anna Wzorcowa</h1>"
            "<h2>Contact</h2><ul><li>Email: anna@example.test</li></ul>"
            "<h2>Position</h2><p>Process Automation Specialist</p>"
            "<h2>Professional Profile</h2><p>I design and build reliable workflows.</p>"
        )
        wynik, _, _, _, kat = uruchom_potok(
            self,
            wiersz={"tytul": "Operations Automation Analyst"},
            brama={"cv": json.dumps({"cv_html": cv_html, "uzasadnienie_zmian": "ok"})},
        )
        self.assertEqual(wynik, st.CV_GOTOWE)
        zapisany_html = (kat / "cv-dopasowane.html").read_text(encoding="utf-8")
        zapisany_md = (kat / "cv-dopasowane.md").read_text(encoding="utf-8")
        self.assertIn("Operations Automation Analyst", zapisany_html)
        self.assertNotIn("Process Automation Specialist", zapisany_html)
        self.assertIn("Operations Automation Analyst", zapisany_md)
        self.assertNotIn("Process Automation Specialist", zapisany_md)

    def test_tytul_wstawiany_gdy_model_pominal_sekcje_stanowisko(self):
        cv_html = (
            "<h1>Anna Wzorcowa</h1>"
            "<h2>Contact</h2><ul><li>Email: anna@example.test</li></ul>"
            "<h2>Profile</h2><p>I design scalable automation pipelines.</p>"
        )
        out = cv_sklad.wstaw_tytul(cv_html, "Operations Automation Analyst", "en")
        self.assertIn("<h2>Position</h2>", out)
        self.assertIn("<p>Operations Automation Analyst</p>", out)
        self.assertLess(out.index("Email:"), out.index("Operations Automation Analyst"))
        self.assertLess(out.index("Operations Automation Analyst"), out.index("<h2>Profile</h2>"))

    def test_tytul_ze_znakami_specjalnymi_jest_escapowany(self):
        cv_html = "<h1>Anna</h1><h2>Stanowisko</h2><p>Stary</p><h2>Profil zawodowy</h2><p>Projektuję systemy.</p>"
        out = cv_sklad.wstaw_tytul(cv_html, "AI & Automation <Lead>", "pl")
        self.assertIn("<p>AI &amp; Automation &lt;Lead&gt;</p>", out)
        self.assertNotIn("Stary", out)

    def test_poprawka_po_filtrach_nie_nadpisuje_tytulu_z_oferty(self):
        cv_ok = (
            "<h1>Anna</h1><h2>Position</h2><p>Process Automation Specialist</p>"
            "<h2>Profile</h2><p>I design automation flows.</p>"
        )
        licznik = {"n": 0}

        def filtr(krok, kw):
            licznik["n"] += 1
            return "Popraw styl.\nWERDYKT: POPRAW" if licznik["n"] == 1 else "WERDYKT: OK BEZ ZMIAN"

        popr = json.dumps({
            "cv_html": "<h1>Anna</h1><h2>Position</h2><p>Another Invented Title</p><h2>Profile</h2><p>I design flows.</p>",
            "poprawiono": ["styl"],
            "odrzucono": [],
        })
        wynik, _, _, _, kat = uruchom_potok(
            self,
            wiersz={"tytul": "Operations Automation Analyst"},
            brama={
                "cv": json.dumps({"cv_html": cv_ok, "uzasadnienie_zmian": "ok"}),
                "filtr-cv-filtr-jasnosci": filtr,
                "poprawka": popr,
            },
        )
        self.assertEqual(wynik, st.CV_GOTOWE)
        zapisany_html = (kat / "cv-dopasowane.html").read_text(encoding="utf-8")
        self.assertIn("Operations Automation Analyst", zapisany_html)
        self.assertNotIn("Another Invented Title", zapisany_html)


class TestKlauzulaRodo(unittest.TestCase):
    def test_oferta_po_angielsku_pracodawca_z_ue_daje_klauzule_angielska(self):
        cv_html = (
            "<h1>Anna Wzorcowa</h1>"
            "<h2>Position</h2><p>Automation Analyst</p>"
            "<h2>Professional Profile</h2><p>I design and build workflow automations for global teams.</p>"
            "<p><em>Wyrażam zgodę na przetwarzanie moich danych osobowych w celach rekrutacji.</em></p>"
        )
        wynik, _, _, _, kat = uruchom_potok(
            self,
            wiersz={"tytul": "Operations Automation Analyst", "lokalizacja": "Remote (EU)"},
            research_md="# Research\n\n- Headquarters: Berlin, Germany — https://alfa.example.test\n",
            brama={"cv": json.dumps({"cv_html": cv_html, "uzasadnienie_zmian": "ok"})},
        )
        self.assertEqual(wynik, st.CV_GOTOWE)
        html = (kat / "cv-dopasowane.html").read_text(encoding="utf-8")
        self.assertIn(cv_sklad.KLAUZULA_EN, html)
        self.assertNotIn("Wyrażam zgodę", html)
        self.assertEqual(html.count("Regulation (EU) 2016/679"), 1)

    def test_oferta_po_polsku_daje_klauzule_polska(self):
        cv_html = (
            "<h1>Anna Wzorcowa</h1>"
            "<h2>Stanowisko</h2><p>Specjalistka automatyzacji</p>"
            "<h2>Profil zawodowy</h2><p>Projektuję i wdrażam automatyzacje procesów dla zespołów operacyjnych.</p>"
        )
        wynik, _, _, _, kat = uruchom_potok(
            self,
            wiersz={
                "tytul": "Specjalistka ds. automatyzacji",
                "lokalizacja": "Zdalnie, Polska",
                "opis": "Szukamy osoby do budowania automatyzacji procesów biznesowych. " * 10,
            },
            research_md="# Research\n\n- Siedziba: Warszawa, Polska — https://alfa.example.test\n",
            brama={"cv": json.dumps({"cv_html": cv_html, "uzasadnienie_zmian": "ok"})},
        )
        self.assertEqual(wynik, st.CV_GOTOWE)
        html = (kat / "cv-dopasowane.html").read_text(encoding="utf-8")
        self.assertIn(cv_sklad.KLAUZULA_PL, html)
        self.assertNotIn("I hereby consent", html)

    def test_oferta_po_angielsku_bez_wymogu_spoza_ue_bez_klauzuli(self):
        cv_html = (
            "<h1>Anna Wzorcowa</h1>"
            "<h2>Position</h2><p>Operations Automation Analyst</p>"
            "<h2>Professional Profile</h2><p>I design and maintain internal automation systems.</p>"
            "<p><em>Wyrażam zgodę na przetwarzanie danych osobowych na potrzeby rekrutacji.</em></p>"
        )
        wynik, _, _, _, kat = uruchom_potok(
            self,
            wiersz={"tytul": "Operations Automation Analyst", "lokalizacja": "Remote"},
            research_md=(
                "# Research\n\n"
                "- Headquarters: Texas, United States (no office in Poland / outside the EU) — https://alfa.example.test\n"
                "- Helps clients hire globally, including in Poland and Germany.\n"
            ),
            brama={"cv": json.dumps({"cv_html": cv_html, "uzasadnienie_zmian": "ok"})},
        )
        self.assertEqual(wynik, st.CV_GOTOWE)
        html = (kat / "cv-dopasowane.html").read_text(encoding="utf-8")
        self.assertNotIn("Wyrażam zgodę", html)
        self.assertNotIn("I hereby consent", html)
        self.assertNotIn("2016/679", html)

    def test_pracuj_pl_z_cv_po_angielsku_daje_klauzule_angielska(self):
        cv_html = "<h1>Anna</h1><h2>Profile</h2><p>I build automation pipelines for engineering teams.</p>"
        out = cv_sklad.zloz_cv(
            cv_html,
            {"tab": 624, "tytul": "Automation Engineer", "firma": "Acme", "lokalizacja": "Remote"},
        )
        self.assertIn(cv_sklad.KLAUZULA_EN, out)
        self.assertNotIn("Wyrażam zgodę", out)


class TestPierwszaOsobaProfilu(unittest.TestCase):
    def test_profil_en_z_himself_zglasza(self):
        cv_html = (
            "<h1>Jan</h1>"
            "<h2>Professional Profile</h2>"
            "<p>Automation specialist who designs and builds workflows himself.</p>"
            "<h2>Experience</h2><p>I built integrations.</p>"
        )
        trafienia = cv_sklad.sprawdz_osobe_profilu(cv_html)
        self.assertTrue(trafienia)
        self.assertIn("himself", [t.lower() for t in trafienia])

    def test_profil_en_z_he_his_zglasza(self):
        cv_html = (
            "<h1>Jan</h1>"
            "<h2>Profile</h2>"
            "<ul><li>He designs scalable pipelines and owns his delivery end to end.</li></ul>"
        )
        trafienia = cv_sklad.sprawdz_osobe_profilu(cv_html)
        low = [t.lower() for t in trafienia]
        self.assertIn("he", low)
        self.assertIn("his", low)

    def test_profil_en_w_pierwszej_osobie_przechodzi(self):
        cv_html = (
            "<h1>Jan</h1>"
            "<h2>Professional Profile</h2>"
            "<p>I design and build end-to-end automation workflows. My focus is reliable delivery.</p>"
            "<h2>Experience</h2><p>Partnered with a lead who manages his own pipeline.</p>"
        )
        self.assertEqual(cv_sklad.sprawdz_osobe_profilu(cv_html), [])

    def test_profil_pl_w_trzeciej_osobie_bez_ja_zglasza(self):
        cv_html = (
            "<h1>Jan</h1>"
            "<h2>Profil zawodowy</h2>"
            "<p>Specjalista automatyzacji. Projektuje i buduje przepływy pracy we współpracy z działem IT.</p>"
        )
        trafienia = cv_sklad.sprawdz_osobe_profilu(cv_html)
        low = [t.lower() for t in trafienia]
        self.assertIn("projektuje", low)
        self.assertIn("buduje", low)

    def test_ponowienie_po_trzeciej_osobie_pl_i_sukces_w_drugiej_probie(self):
        zly = (
            "<h1>Anna</h1><h2>Stanowisko</h2><p>Inna rola</p>"
            "<h2>Profil zawodowy</h2><p>Projektuje i buduje automatyzacje procesów dla firm.</p>"
        )
        dobry = (
            "<h1>Anna</h1><h2>Stanowisko</h2><p>Inna rola</p>"
            "<h2>Profil zawodowy</h2><p>Projektuję i buduję automatyzacje procesów dla firm.</p>"
        )
        wywolania = []

        def cv_odp(krok, kw):
            wywolania.append((krok, kw))
            return json.dumps({"cv_html": zly if len(wywolania) == 1 else dobry, "uzasadnienie_zmian": "ok"})

        wynik, _, _, _, kat = uruchom_potok(
            self,
            wiersz={
                "tytul": "Specjalistka ds. automatyzacji",
                "lokalizacja": "Zdalnie, Polska",
                "opis": "Szukamy osoby do budowania automatyzacji procesów biznesowych. " * 10,
            },
            brama={"cv": cv_odp},
        )
        self.assertEqual(wynik, st.CV_GOTOWE)
        self.assertEqual(len(wywolania), 2)
        self.assertIn("Projektuje", wywolania[1][1]["tresc"])
        zapisany = (kat / "cv-dopasowane.html").read_text(encoding="utf-8")
        self.assertIn("Projektuję i buduję", zapisany)
        self.assertIn("Specjalistka ds. automatyzacji", zapisany)
        self.assertIn(cv_sklad.KLAUZULA_PL, zapisany)

    def test_profil_pl_w_pierwszej_osobie_przechodzi(self):
        cv_html = (
            "<h1>Jan</h1>"
            "<h2>Profil zawodowy</h2>"
            "<p>Projektuję i buduję systemy automatyzacji. Wdrożyłem narzędzie, które wspiera zespół każdego dnia.</p>"
        )
        self.assertEqual(cv_sklad.sprawdz_osobe_profilu(cv_html), [])

    def test_ponowienie_po_trzeciej_osobie_z_uwaga_i_sukces_w_drugiej_probie(self):
        zly = (
            "<h1>Jan</h1><h2>Position</h2><p>Wrong Title</p>"
            "<h2>Professional Profile</h2><p>Analyst who designs and builds workflows himself.</p>"
        )
        dobry = (
            "<h1>Jan</h1><h2>Position</h2><p>Wrong Title</p>"
            "<h2>Professional Profile</h2><p>I design and build end-to-end automation workflows.</p>"
        )
        wywolania = []

        def cv_odp(krok, kw):
            wywolania.append((krok, kw))
            html = zly if len(wywolania) == 1 else dobry
            return json.dumps({"cv_html": html, "uzasadnienie_zmian": "ok"})

        wynik, _, _, _, kat = uruchom_potok(
            self,
            wiersz={"tytul": "Operations Automation Analyst"},
            brama={"cv": cv_odp},
        )
        self.assertEqual(wynik, st.CV_GOTOWE)
        self.assertEqual(len(wywolania), 2)
        self.assertIn("himself", wywolania[1][1]["tresc"])
        self.assertIn("pierwszej osobie", wywolania[1][1]["tresc"].lower())
        zapisany = (kat / "cv-dopasowane.html").read_text(encoding="utf-8")
        self.assertIn("I design and build", zapisany)
        self.assertIn("Operations Automation Analyst", zapisany)
        self.assertNotIn("himself", zapisany)

    def test_trzecia_osoba_po_drugiej_probie_oznacza_do_poprawki_czlowieka(self):
        zly = (
            "<h1>Jan</h1><h2>Position</h2><p>Automation Analyst</p>"
            "<h2>Professional Profile</h2><p>Specialist who builds automations himself.</p>"
        )
        wynik, powod, kroki, brama, kat = uruchom_potok(
            self,
            wiersz={"tytul": "Operations Automation Analyst"},
            brama={"cv": json.dumps({"cv_html": zly, "uzasadnienie_zmian": "ok"})},
        )
        self.assertEqual(wynik, st.ZATRZYMANA)
        self.assertIn("trzeciej osobie", powod.lower())
        self.assertIn("himself", powod.lower())
        self.assertEqual(kroki[-1]["krok"], "cv")
        self.assertEqual(kroki[-1]["wynik"], "stop")
        cv_wywolania = [w for w in brama.wywolania if w == "cv" or w.startswith("cv-")]
        self.assertEqual(len(cv_wywolania), 2)
        self.assertNotIn("list", brama.wywolania)
        pytania = (kat / "pytania.md").read_text(encoding="utf-8")
        self.assertIn("(blokuje)", pytania)
        self.assertIn("trzeciej osobie", pytania.lower())
        zdanie = ss.powod_zatrzymania(powod)
        self.assertIn("trzeciej osobie", zdanie.lower())

    def test_prompt_kroku_3_wymaga_pierwszej_osoby_bez_rodo_i_zmiany_tytulu(self):
        systemy = []

        def cv_odp(krok, kw):
            systemy.append(kw["system"])
            return json.dumps({
                "cv_html": "<h1>Anna</h1><h2>Profile</h2><p>I design workflows.</p>",
                "uzasadnienie_zmian": "ok",
            })

        wynik, *_ = uruchom_potok(self, brama={"cv": cv_odp})
        self.assertEqual(wynik, st.CV_GOTOWE)
        self.assertEqual(len(systemy), 1)
        prompt = systemy[0].lower()
        self.assertIn("pierwszej osobie", prompt)
        self.assertIn("profil", prompt)
        self.assertIn("doświadczenie", prompt)
        self.assertIn("nie dopisuj klauzuli rodo", prompt)


if __name__ == "__main__":
    unittest.main()
