import http.client
import re
import tomllib
import urllib.parse
from unittest import mock

import pomoc_agent_ai as pa
from test_strona_ustawienia import BAZA, Podstawa

from automat import katalog_modeli
from automat.brama import Brama
from model_domyslny import ModelKatalogu


class TestListyModeli(Podstawa):
    def setUp(self):
        super().setUp()
        self.katalog = katalog_modeli.Katalog()
        self.katalog.zrodla = {
            "claude-cli": mock.Mock(return_value=(("claude-sonnet-5-5", "Sonnet"),)),
            "api": mock.Mock(return_value=(("api-model", "Model API"),)),
            "chatgpt": mock.Mock(return_value=(("gpt-model", "Model ChatGPT"),)),
        }
        p = mock.patch.object(katalog_modeli, "KATALOG", self.katalog)
        p.start()
        self.addCleanup(p.stop)

        for funkcja, wynik in (("gotowosc", (True, "Gotowy")), ("sprawdz_logowanie", None)):
            p = mock.patch(f"automat.strona_chatgpt_codex.codex.{funkcja}", return_value=wynik)
            p.start()
            self.addCleanup(p.stop)

    def test_listy_z_trzech_polaczen_i_zmiana_dostawcy(self):
        pa.ustaw_modele(self.dir, dostawca="claude-cli", model="claude-sonnet-5-5", nadpisz_cv=True)
        opcje = self.get("ustawienia/modele")[1]
        self.assertRegex(opcje, r'<input[^>]+type="radio"[^>]+name="model\.model"')
        self.assertIn("Sonnet", opcje)
        self.assertNotIn('value="gpt-model"', opcje)

        for dostawca, model in (("chatgpt", "gpt-model"), ("api", "api-model")):
            pola = self.formularz("modele")
            pola["model.dostawca"] = [dostawca]
            if dostawca == "api":
                pola["model.klucz"] = [f"plik:{pa.plik_klucza(self.dir)}"]
            kod, html, naglowki = self.post("ustawienia/modele", pola)
            self.assertEqual(kod, 303, html)
            if dostawca == "chatgpt":
                self.assertIn("przestawiono=model.model,nadpisania.cv", naglowki["Location"])
            html = self.get("ustawienia/modele")[1]
            self.assertIn(f'value="{model}"', html)
            self.assertIn('Polecany przez dostawcę', html)
            self.assertIn('Jak model główny', html)
            dane = tomllib.loads(self.plik("modele.toml").read_text())
            self.assertNotEqual(dane["model"]["model"], "claude-sonnet-5-5")
            self.assertNotIn("cv", dane.get("nadpisania", {}))

    def test_myslenie_w_zaawansowanych_i_tylko_z_katalogu(self):
        pa.ustaw_modele(self.dir, dostawca="chatgpt")
        self.katalog.zrodla["chatgpt"].return_value = (
            ModelKatalogu("gpt-bez", "Bez poziomów", ()),
            ModelKatalogu("gpt-model", "Model polecany", ("medium", "xhigh"), "medium", True),
        )
        html = self.get("ustawienia/modele")[1]
        self.assertIn("Polecany przez dostawcę (Model polecany)", html)
        self.assertEqual(self.formularz("modele")["model.model"], ["default"])
        self.assertLess(html.index('id="ust-ai-dostawcy"'), html.index('name="model.model"'))
        self.assertLess(html.index('id="ust-modele-etapy"'), html.index('name="model.model"'))
        self.assertNotIn(">Nie wybrano</span>", html)
        self.assertNotIn("Jak starannie", html)
        from automat.serwer_fragmenty import wytnij_element
        szczegoly = wytnij_element(html, "ust-modele-etapy")
        self.assertIn("Ustawienia dodatkowe", szczegoly)
        self.assertIn("Jak długo model myśli przed odpowiedzią", szczegoly)
        self.assertIn('name="nadpisania.research"', szczegoly)
        self.assertEqual(
            re.findall(r'name="model.wysilek" value="([^"]*)"[^>]*>', szczegoly), ["medium", "xhigh"]
        )
        self.assertEqual(self.formularz("modele")["model.wysilek"], ["medium"])
        self.assertEqual(self.katalog.pobierz("chatgpt").model("gpt-model").wysilek("max"), "xhigh")

        pola = self.formularz("modele")
        pola["model.wysilek"] = ["xhigh"]
        self.assertEqual(self._post_fragment(pola, "model.wysilek")[0], 200)
        d = katalog_modeli.modele_plik.wczytaj(self.plik("modele.toml"))
        self.assertEqual(d["wysilek"], "xhigh")
        pola = self.formularz("modele")
        pola["model.wysilek"] = ["low"]
        self.assertEqual(self._post_fragment(pola, "model.wysilek")[0], 400)

        pola = self.formularz("modele")
        pola["model.model"] = ["gpt-bez"]
        kod, html = self._post_fragment(pola, "model.model")
        self.assertEqual(kod, 200)
        self.assertIn('data-podmien="ust-modele-etapy"', html)
        self.assertNotIn('name="model.wysilek"', self.get("ustawienia/modele")[1])
        self.assertEqual(self.post("ustawienia/modele", self.formularz("modele"))[0], 303)
        self.assertEqual(katalog_modeli.modele_plik.wczytaj(self.plik("modele.toml"))["wysilek"], "xhigh")

    def test_brama_czyta_zapisany_wysilek_i_dopasowuje_go_do_modelu_etapu(self):
        plik = self.plik("modele.toml")
        plik.write_text(
            '[model]\ndostawca = "chatgpt"\nmodel = "gpt-model"\nwysilek = "high"\n'
            '[nadpisania]\nresearch = "gpt-bez"\ncv = "gpt-inny"\n'
        )
        self.katalog.zrodla["chatgpt"].return_value = (
            ModelKatalogu("gpt-model", "Model", ("medium", "high")),
            ModelKatalogu("gpt-bez", "Bez poziomów", ()),
            ModelKatalogu("gpt-inny", "Inne poziomy", ("low", "xhigh"), "xhigh"),
        )
        modele = katalog_modeli.modele_plik.wczytaj(plik)
        atrapa = mock.Mock(RODZAJE={})
        brama = Brama({"modele": modele}, model=atrapa)
        for etap, oczekiwany in (("filtry", "high"), ("research", ""), ("cv", "xhigh")):
            brama.zapytaj(etap, "system", "treść", modele["etapy"][etap], 10)
            self.assertEqual(atrapa.zapytaj_model.call_args.kwargs["wysilek"], oczekiwany)

    def _post_fragment(self, pola, pole):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            c.request("POST", f"{BAZA}/ustawienia/modele", urllib.parse.urlencode(pola, doseq=True), {
                "Content-Type": "application/x-www-form-urlencoded", "X-Fragment": "1", "X-Pole": pole,
            })
            r = c.getresponse()
            return r.status, r.read().decode()
        finally:
            c.close()

    def test_autozapis_odmawia_wyboru_chatgpt_bez_logowania(self):
        pa.ustaw_modele(self.dir, dostawca="claude-cli")
        pola = self.formularz("modele")
        pola["model.dostawca"] = ["chatgpt"]
        plik = self.plik("modele.toml")
        przed = plik.read_text()
        with mock.patch("automat.strona_chatgpt_codex.codex.gotowosc", return_value=(False, "Wylogowano")):
            kod, html = self._post_fragment(pola, "model.dostawca")
        self.assertEqual(kod, 400)
        self.assertIn("Najpierw zaloguj się kontem ChatGPT", html)
        self.assertEqual(plik.read_text(), przed)

    def test_autozapis_dostawcy_odswieza_obie_listy_i_mowi_o_resecie(self):
        pa.ustaw_modele(self.dir, dostawca="claude-cli", model="claude-sonnet-5-5", nadpisz_cv=True)
        pola = self.formularz("modele")
        pola["model.dostawca"] = ["chatgpt"]
        kod, html = self._post_fragment(pola, "model.dostawca")
        self.assertEqual(kod, 200)
        for id_ in ("ust-modele-glowny", "ust-modele-etapy"):
            self.assertIn(f'data-podmien="{id_}"', html)
        self.assertIn('value="gpt-model"', html)
        self.assertIn("Przestawiono", html)
        self.assertIn("Pisanie CV i listu", html)
        dane = tomllib.loads(self.plik("modele.toml").read_text())
        self.assertEqual(dane["model"]["model"], "default")
        self.assertNotIn("cv", dane.get("nadpisania", {}))

    def test_wybrane_modele_trafiaja_do_pliku_na_nastepny_bieg(self):
        pa.ustaw_modele(self.dir, dostawca="chatgpt", nadpisz_cv=True)
        pola = self.formularz("modele")
        self.assertEqual(pola["model.model"], ["default"])
        self.assertEqual(pola["nadpisania.cv"], ["default"])
        pola["model.model"] = ["gpt-model"]
        pola["nadpisania.cv"] = ["default"]
        kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 303, html[-500:])
        d = katalog_modeli.modele_plik.wczytaj(self.plik("modele.toml"))
        self.assertEqual(d["etapy"]["research"], "gpt-model")
        self.assertEqual(d["etapy"]["cv"], "default")

    def test_obca_nazwa_jest_odrzucona(self):
        pa.ustaw_modele(self.dir, dostawca="chatgpt")
        pola = self.formularz("modele")
        self.assertNotEqual(pola["model.model"], ["claude-sonnet-5-5"])
        pola["model.model"] = ["obcy-model"]
        kod, html, _ = self.post("ustawienia/modele", pola)
        self.assertEqual(kod, 400)
        self.assertIn("spoza listy", html)

    def test_po_awarii_odswiezenia_zostaje_ostatnia_lista(self):
        pa.ustaw_modele(self.dir, dostawca="chatgpt")
        self.get("ustawienia/modele")
        zrodlo = self.katalog.zrodla["chatgpt"]
        self.get("ustawienia/modele")
        self.assertEqual(zrodlo.call_count, 1)
        zrodlo.side_effect = OSError("awaria")
        pola = self.formularz("modele")
        pola["sprawdz_polaczenie"] = ["1"]
        with mock.patch.object(pa.modul(), "sprawdz_polaczenie", return_value=pa.modul().Wynik("dziala", "Działa")):
            kod, html, _ = pa.czekaj_na_wynik(self.post("ustawienia/modele", pola), self.get)
        self.assertEqual(kod, 200)
        self.assertIn('value="gpt-model"', html)
        self.assertIn("ostatnią znaną listę", html)
        self.assertEqual(zrodlo.call_count, 2)

    def test_ponowne_pobranie_po_24_godzinach(self):
        zrodlo = self.katalog.zrodla["chatgpt"]
        with mock.patch.object(katalog_modeli, "monotonic", return_value=100) as zegar:
            self.katalog.pobierz("chatgpt")
            zegar.return_value += katalog_modeli.TTL - 1
            self.katalog.pobierz("chatgpt")
            self.assertEqual(zrodlo.call_count, 1)
            zegar.return_value += 1
            self.katalog.pobierz("chatgpt")
            self.assertEqual(zrodlo.call_count, 2)
