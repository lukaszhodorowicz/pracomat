"""CV z konta pracuj.pl w biegu wysyłki: konfiguracja, bieg.json, odmowa wgrania CV przez agenta, podmiana przed agentem.

Bieg idzie na atrapie, która pod adresem strony Dokumenty odpowiada jak konto z fixture'ów zwiadu (`AtrapaKonta`),
a pod innymi adresami jak ogłoszenie i formularz pracuj.pl (`AtrapaSafari`). Próba konta nie dotyka; wysyłka
podmienia CV (przy komplecie usuwa najstarsze tylko z przełącznikiem) i zapisuje dowód `konto_cv` w wynik.json.
"""

import contextlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc  # noqa: F401 — ścieżka repozytorium
from atrapa_pracuj_konto import ADRES, AtrapaKonta
from atrapa_safari import (
    KANDYDAT,
    AtrapaBramyAgenta,
    AtrapaKlienta,
    AtrapaSafari,
    pole,
    teczka,
)
from automat import agent_wysylki as ag
from automat import konfiguracja as k
from automat import konfiguracja_mac as km
from automat import narzedzia_agenta as na
from automat import pliki_agenta as pa
from automat import stan as st
from automat.konfiguracja import Konfiguracja, System
from automat.przebieg_wysylki import Przebieg, pliki_teczki

WZORY = pomoc.KORZEN / "config" / "przyklad"
KANAL = "https://www.pracuj.pl/praca/marketing-automation-specialist,oferta,1"
CV, LIST = "CV-Anna-Alfa.pdf", "List-Anna-Alfa.pdf"
PRACUJ = System(
    "pracuj",
    ("pracuj.pl",),
    przycisk_wysylki=("Wyślij formularz",),
    wzorzec_potwierdzenia=("kwestionariusz.pracuj.pl", "dziekujemy.pracuj.pl"),
    kolejnosc_plikow=("list", "cv"),
    pliki_w_probie=False,
    cv_z_konta=True,
    adres_konta_cv=ADRES,
)
NAJSTARSZE = "CV-Jan-Kowalski-Zeta.pdf"


class AtrapaPracuj(AtrapaSafari):
    """Formularz pracuj.pl (AtrapaSafari) plus strona Dokumenty konta (AtrapaKonta) pod jej adresem."""

    def __init__(self, strona, konto, po_kliku=None):
        super().__init__(strona, po_kliku)
        self.konto, self.na_koncie = konto, False

    def otworz(self, adres):
        self.na_koncie = adres == ADRES
        return super().otworz(adres)

    def idz(self, adres):
        self.na_koncie = adres == ADRES
        self.konto.idz(adres)
        self.wywolania.append(("idz", adres))

    def adres(self):
        return self.konto.adres() if self.na_koncie else super().adres()

    def js(self, kod):
        return self.konto.js(kod) if self.na_koncie else super().js(kod)


def formularz(tekst_cv=CV):
    return {
        "adres": "https://www.pracuj.pl/aplikowanie/formularz/1",
        "tekst": f"Alfa Studio sp. z o.o. Marketing Automation Specialist. Formularz aplikacyjny. CV: {tekst_cv}",
        "pola": [
            pole(
                "p1", "textarea", "Wiadomość do pracodawcy", maxlength=500, wartosc=""
            ),
            pole("p3", "file", "Dodatkowe załączniki", pliki=[]),
        ],
        "przyciski": [{"sel": "p9", "tekst": "Wyślij formularz", "typ": "submit"}],
    }


def kon(usuwaj=False):
    dane = {
        "sciezki": {"repo": str(pomoc.KORZEN)},
        "limity": {"agent_s": 60, "czekaj_na_potwierdzenie_s": 10},
        "modele": {
            "dostawca": "claude-cli",
            "wysilek": "medium",
            "wysylka": "sonnet",
            "nowy_system": "opus",
        },
        "pracuj": {"usuwaj_najstarsze_cv": usuwaj},
    }
    return Konfiguracja(
        dane, {"pracuj": System(**{**PRACUJ.__dict__, "zaliczony": True})}
    )


def agent(zadanie, dozwolone):
    """Atrapa modelu: wiadomość, próba wgrania CV (strażnik odmawia) i list przez prawdziwe narzędzie agenta."""
    b = na.Bieg(os.environ["CVM_BIEG"], safari=agent.safari)
    na.wykonaj(b, "wpisz", ["p1", "--sekcja", "Wiadomość do pracodawcy"])
    try:
        na.wykonaj(b, "plik", ["p3", CV])
    except na.Odmowa as e:
        agent.odmowy.append(str(e))
    if LIST in b.d["pliki"] and b.d["tryb"] != "proba":
        na.wykonaj(b, "plik", ["p3", LIST])
    return '{"status": "gotowe"}'


def uruchom(tryb="wyslij", usuwaj=False, konto=None, tekst_cv=CV, list_=False, teczka_=None):
    po = {"p9": {"adres": "https://kwestionariusz.pracuj.pl/1", "tekst": "Dziękujemy"}}
    s = AtrapaPracuj(formularz(tekst_cv), konto or AtrapaKonta(), po)
    agent.safari, agent.odmowy = s, []
    with contextlib.ExitStack() as stos:
        t = teczka_ or teczka(
            kanal=KANAL,
            list_=list_,
            katalog=stos.enter_context(tempfile.TemporaryDirectory()),
        )
        brama = AtrapaBramyAgenta(agent)
        p = Przebieg(
            kon(usuwaj),
            {"id": 4, "tab": 624, "wiersz": 5, "tryb": tryb},
            t,
            s,
            brama,
            AtrapaKlienta(),
            KANDYDAT,
            spij=lambda _s: None,
        )
        with mock.patch.object(na.time, "sleep"):
            stan, powod, wynik = p.uruchom()
        plik = sorted((t / "_wysylka").iterdir())[-1] / "wynik.json"
        return stan, powod, json.loads(plik.read_text(encoding="utf-8")), s, brama


class TestKonfiguracja(unittest.TestCase):
    def test_wzor_systemow_ma_cv_z_konta_dla_pracuj_i_tylko_dla_niego(self):
        systemy = k.wczytaj_systemy(WZORY / "systemy.toml")
        self.assertTrue(systemy["pracuj"].cv_z_konta)
        self.assertEqual(systemy["pracuj"].adres_konta_cv, ADRES)
        self.assertFalse(any(s.cv_z_konta for n, s in systemy.items() if n != "pracuj"))

    def test_cv_z_konta_bez_adresu_odmowa(self):
        with tempfile.TemporaryDirectory() as t:
            kat = Path(t)
            (kat / "systemy.toml").write_text(
                '[p]\ndomeny = ["pracuj.pl"]\ncv_z_konta = true\n', encoding="utf-8"
            )
            with self.assertRaises(k.BladKonfiguracji) as e:
                k.wczytaj_systemy(kat / "systemy.toml")
        self.assertIn("adres_konta_cv", str(e.exception))

    def wysylka_mac(self, dopisek: str = "") -> Path:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kat = Path(t.name)
        shutil.copy(WZORY / "systemy.toml", kat / "systemy.toml")
        tekst = (
            (WZORY / "wysylka-mac.toml")
            .read_text(encoding="utf-8")
            .replace("/sciezka/do/config/systemy.toml", str(kat / "systemy.toml"))
        )
        (kat / "wysylka-mac.toml").write_text(tekst + dopisek, encoding="utf-8")
        return kat / "wysylka-mac.toml"

    def test_przelacznik_usuwania_we_wzorze_wylaczony_a_domyslnie_false(self):
        with mock.patch.object(km, "modele_z_pliku", return_value=None):
            self.assertIs(
                km.wczytaj(str(self.wysylka_mac())).dane["pracuj"][
                    "usuwaj_najstarsze_cv"
                ],
                False,
            )
        self.assertIs(km.DOMYSLNE["pracuj"]["usuwaj_najstarsze_cv"], False)
        self.assertIn(
            "usuwaj_najstarsze_cv = false",
            (WZORY / "wysylka-mac.toml").read_text(encoding="utf-8"),
        )

    def test_przelacznik_w_cudzyslowie_odmowa(self):
        plik = self.wysylka_mac()
        plik.write_text(
            plik.read_text(encoding="utf-8").replace(
                "usuwaj_najstarsze_cv = false", 'usuwaj_najstarsze_cv = "tak"'
            ),
            encoding="utf-8",
        )
        with (
            mock.patch.object(km, "modele_z_pliku", return_value=None),
            self.assertRaises(k.BladKonfiguracji),
        ):
            km.wczytaj(str(plik))


class TestAgent(unittest.TestCase):
    def bieg(self, tryb="wyslij"):
        kat = teczka(kanal=KANAL, test=self)
        _, pliki = pliki_teczki(kat)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        plik = ag.zapisz_bieg(
            Path(t.name), 7, kat, KANDYDAT, tryb, {}, PRACUJ, pliki
        )
        strona = formularz()
        strona["pola"].append(pole("p4", "file", "CV", pliki=[]))
        s = AtrapaSafari(strona)
        return na.Bieg(str(plik), s), s

    def test_bieg_json_niesie_cv_z_konta(self):
        b, _ = self.bieg()
        self.assertIs(b.system()["cv_z_konta"], True)

    def test_agent_nie_wgra_cv_przy_cv_z_konta_a_list_tak_i_bez_klikam(self):
        for tryb in ("wyslij", "reczna"):
            b, s = self.bieg(tryb)
            with self.assertRaises(na.Odmowa) as e, mock.patch.object(pa.time, "sleep"):
                na.wykonaj(b, "plik", ["p4", CV])
            self.assertIn("podpięte z konta", str(e.exception))
            self.assertNotIn("plik", [w[0] for w in s.wywolania])
            with (
                mock.patch.object(na.time, "sleep"),
                mock.patch.object(pa.time, "sleep"),
            ):
                na.wykonaj(b, "plik", ["p3", LIST])
            self.assertIn(
                ("plik", "p3"), [w[:2] for w in s.wywolania]
            )
            self.assertNotIn(
                "kliknieto", b.d
            )  # list nie wysyła: żaden plik nie jest „wysyłający”

    def test_plik_wysylajacy_pusty_przy_cv_z_konta(self):
        _, pliki = pliki_teczki(teczka(kanal=KANAL, test=self))
        system = {"pliki_w_probie": False, "kolejnosc_plikow": ["list", "cv"]}
        self.assertEqual(pa.plik_wysylajacy(system, pliki), CV)
        self.assertEqual(pa.plik_wysylajacy({**system, "cv_z_konta": True}, pliki), "")


class TestPrzebieg(unittest.TestCase):
    def test_proba_konta_nie_dotyka(self):
        konto = AtrapaKonta()
        stan, powod, wynik, s, _ = uruchom("proba", usuwaj=True, konto=konto)
        self.assertEqual(stan, st.PROBA, powod)
        self.assertNotIn(("idz", ADRES), s.wywolania)
        self.assertEqual(konto.zdarzenia, [])
        self.assertNotIn("konto_cv", wynik)
        self.assertEqual([p.get("z_konta") for p in wynik["pliki"]], [True])

    def test_wysylka_podmienia_cv_przed_agentem_i_zapisuje_konto_cv(self):
        konto = AtrapaKonta()
        stan, powod, wynik, s, brama = uruchom("wyslij", usuwaj=True, konto=konto)
        self.assertEqual(stan, st.WYSLANA, powod)
        kc = wynik["konto_cv"]
        self.assertEqual(
            (kc["cv"], kc["domyslne"], kc["usuniete"], kc["wgrane"]),
            (CV, CV, [NAJSTARSZE], True),
        )
        self.assertEqual(len(kc["przed"]), 6)
        self.assertIn({"nazwa": CV, "data": konto.dzis, "domyslne": True}, kc["po"])
        self.assertIs(kc["nazwa_w_formularzu"], True)
        idz = [w for w in s.wywolania if w[0] == "idz"]
        self.assertEqual(idz, [("idz", ADRES), ("idz", KANAL)])  # konto, potem znów ogłoszenie
        self.assertEqual(len(brama.wywolania), 1)
        self.assertEqual(len(agent.odmowy), 1)
        self.assertIn(("klik", "p9"), s.wywolania)

    def test_komplet_bez_przelacznika_zatrzymanie_przed_agentem_z_dowodem(self):
        konto = AtrapaKonta()
        stan, powod, wynik, _, brama = uruchom("reczna", usuwaj=False, konto=konto)
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertIn(NAJSTARSZE, powod)
        self.assertIn("usuwaj_najstarsze_cv", powod)
        self.assertEqual(brama.wywolania, [])
        self.assertEqual(len(konto.kafelki), 6)
        self.assertEqual(
            (len(wynik["konto_cv"]["przed"]), wynik["konto_cv"]["usuniete"]), (6, [])
        )

    def test_mniej_niz_szesc_bez_usuwania_a_list_wgrywa_agent(self):
        konto = AtrapaKonta(kafelki=AtrapaKonta().kafelki[:5])
        stan, powod, wynik, s, _ = uruchom("wyslij", konto=konto, list_=True)
        self.assertEqual(stan, st.WYSLANA, powod)
        self.assertEqual(wynik["konto_cv"]["usuniete"], [])
        self.assertEqual(wynik["konto_cv"]["domyslne"], CV)
        self.assertTrue(
            next(p for p in wynik["pliki"] if p["nazwa"] == LIST)["potwierdzony"]
        )

    def test_nazwa_cv_niewidoczna_w_formularzu_w_wyslij_zatrzymanie_bez_klikniecia(self):
        stan, powod, wynik, s, _ = uruchom("wyslij", usuwaj=True, tekst_cv="CV-stare.pdf")
        self.assertEqual(stan, st.ZATRZYMANA)
        self.assertIn(f"CV z konta niewidoczne w formularzu: {CV}", powod)
        self.assertNotIn(("klik", "p9"), s.wywolania)
        self.assertFalse(wynik["kliknieto_wyslij"])
        self.assertIs(wynik["konto_cv"]["nazwa_w_formularzu"], False)

    def test_nazwa_cv_niewidoczna_w_formularzu_w_recznej_tylko_dowod(self):
        stan, powod, wynik, s, _ = uruchom("reczna", usuwaj=True, tekst_cv="CV-stare.pdf")
        self.assertIn("Nie potwierdzono wysyłki", powod)  # dalej czeka na człowieka; atrapa nie zmienia strony
        self.assertEqual(wynik["problemy"], [])
        self.assertIs(wynik["konto_cv"]["nazwa_w_formularzu"], False)
        self.assertNotIn(("klik", "p9"), s.wywolania)

    def test_ponowny_bieg_tej_teczki_bez_drugiego_wgrania_dzieki_dowodowi(self):
        """Drugi bieg tej samej oferty widzi CV wgrane przez pierwszy (dowód w wynik.json teczki) i go nie dubluje."""
        konto, t = AtrapaKonta(), teczka(kanal=KANAL, test=self)
        stan, powod, pierwszy, *_ = uruchom("wyslij", usuwaj=True, konto=konto, teczka_=t)
        self.assertEqual(stan, st.WYSLANA, powod)
        self.assertEqual(pierwszy["konto_cv"]["sha256"], pliki_teczki(t)[1][CV]["sha256"])
        wgrania = [z for z in konto.zdarzenia if z[0] == "wgraj"]
        stan, powod, drugi, *_ = uruchom("wyslij", usuwaj=True, konto=konto, teczka_=t)
        self.assertEqual(stan, st.WYSLANA, powod)
        self.assertEqual([z for z in konto.zdarzenia if z[0] == "wgraj"], wgrania)
        self.assertEqual((drugi["konto_cv"]["wgrane"], drugi["konto_cv"]["wgrane_wczesniej"]), (False, True))

if __name__ == "__main__":
    unittest.main()
