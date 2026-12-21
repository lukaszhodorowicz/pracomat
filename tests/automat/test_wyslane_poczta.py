"""Testy sprawdzania poczty na ekranie Wysłane (decyzja 774): kolejka w stan.db, API, Mac, skan i pigułka."""

from __future__ import annotations

import datetime
import http.client
import json
import os
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

import pomoc  # noqa: F401 — ścieżka repozytorium
from test_panel_strony import TOKEN, Podstawa, doprowadz

from automat import ikony
from automat import konfiguracja_mac as km
from automat import poczta_skan as ps
from automat import stan as st
from automat import stan_odpowiedzi as so
from automat import stan_poczty as sp
from automat import strona
from automat import wysylka_mac as wm
from automat.harmonogram import STREFA
from automat.klient_serwera import Klient
from automat.konfiguracja import BladKonfiguracji, Konfiguracja
from automat.stan_wysylki import Wysylki

API_TOKEN = "token-api-poczta-testowy-123456"


def _mail(nadawca: str, temat: str, tresc: str, data_rfc: str) -> dict:
    return {"from": nadawca, "subject": temat, "body": tresc, "date": data_rfc}


def _rfc(dt: datetime.datetime) -> str:
    from email.utils import format_datetime

    return format_datetime(dt)


class TestStanPoczty(unittest.TestCase):
    """Kolejka zleceń sprawdzenia poczty i zapis ostatniego udanego sprawdzenia w stan.db."""

    def setUp(self):
        self.s = st.Stan(":memory:", 2)
        self.addCleanup(self.s.zamknij)
        self.poczta = sp.SprawdzaniePoczty(self.s)

    def test_zlecenie_jest_idempotentne_i_mac_je_przejmuje(self):
        z1 = self.poczta.zlec("wlasciciel:strona")
        z2 = self.poczta.zlec("wlasciciel:strona")
        self.assertEqual(z1["id"], z2["id"])

        przejete = self.poczta.zglos_gotowosc_i_pobierz("mac", True)
        self.assertIsNotNone(przejete)
        self.assertEqual(przejete["id"], z1["id"])
        self.assertEqual(przejete["przyjal"], "mac")
        self.assertTrue(przejete["przyjeto"])

        # Drugie pobranie nie wydaje ponownie tego samego zlecenia
        self.assertIsNone(self.poczta.zglos_gotowosc_i_pobierz("mac", True))

    def test_mac_bez_konfiguracji_zamyka_kolejke_jako_nieustawione(self):
        z = self.poczta.zlec("wlasciciel:strona")
        przejete = self.poczta.zglos_gotowosc_i_pobierz("mac", False, "brak polecenia migawki")
        self.assertIsNone(przejete)

        pod = self.poczta.podsumowanie()
        self.assertFalse(pod["trwa"])
        self.assertIs(pod["mac_ustawione"], False)
        self.assertEqual(pod["ostatnie"]["id"], z["id"])
        self.assertEqual(pod["ostatnie"]["wynik"], sp.WYNIK_NIEUSTAWIONE)
        self.assertIn("brak polecenia migawki", pod["komunikat"])

    def test_udane_sprawdzenie_zapisuje_czas_takze_bez_nowych_wiadomosci_a_blad_nie_kasuje_poprzedniego(self):
        z1 = self.poczta.zlec("wlasciciel:strona")
        self.poczta.zglos_gotowosc_i_pobierz("mac", True)
        t1 = "2026-12-08T06:00:00+01:00"
        self.poczta.zakoncz(z1["id"], sp.WYNIK_OK, sprawdzono_o=t1, potwierdzenia=0, odpowiedzi=0, kto="mac")

        pod1 = self.poczta.podsumowanie()
        self.assertEqual(pod1["ostatnie_udane"], t1)
        self.assertIs(pod1["mac_ustawione"], True)
        self.assertFalse(pod1["trwa"])

        # Kolejna próba kończy się błędem — poprzedni czas udanego sprawdzenia zostaje
        z2 = self.poczta.zlec("wlasciciel:strona")
        self.poczta.zglos_gotowosc_i_pobierz("mac", True)
        self.poczta.zakoncz(z2["id"], sp.WYNIK_BLAD, komunikat="skrypt zwrócił kod 1", kto="mac")

        pod2 = self.poczta.podsumowanie()
        self.assertEqual(pod2["ostatnie_udane"], t1)
        self.assertEqual(pod2["ostatnie"]["wynik"], sp.WYNIK_BLAD)
        self.assertIn("kod 1", pod2["ostatnie"]["komunikat"])

    def test_przejete_zlecenie_bez_wyniku_zamyka_sie_po_limicie_czasu(self):
        z0 = self.poczta.zlec("wlasciciel:strona")
        self.poczta.zglos_gotowosc_i_pobierz("mac", True)
        t_ok = "2026-12-08T06:00:00+01:00"
        self.poczta.zakoncz(z0["id"], sp.WYNIK_OK, sprawdzono_o=t_ok, kto="mac")

        z1 = self.poczta.zlec("wlasciciel:strona")
        przejete = self.poczta.zglos_gotowosc_i_pobierz("mac", True)
        self.assertIsNotNone(przejete)
        t_przyjeto = datetime.datetime.fromisoformat(przejete["przyjeto"])

        # Przed limitem czasu zlecenie nadal trwa i nie jest wydawane ponownie
        przed = t_przyjeto + datetime.timedelta(seconds=sp.LIMIT_PRZEJECIA_S - 30)
        self.assertTrue(self.poczta.podsumowanie(teraz=przed)["trwa"])
        self.assertIsNone(self.poczta.zglos_gotowosc_i_pobierz("mac", True, teraz=przed))

        # Po przekroczeniu limitu czasu zlecenie zamyka się jako błąd bez kasowania ostatniego udanego czasu
        po = t_przyjeto + datetime.timedelta(seconds=sp.LIMIT_PRZEJECIA_S + 5)
        pod = self.poczta.podsumowanie(teraz=po)
        self.assertFalse(pod["trwa"])
        self.assertEqual(pod["ostatnie"]["id"], z1["id"])
        self.assertEqual(pod["ostatnie"]["wynik"], sp.WYNIK_BLAD)
        self.assertEqual(pod["ostatnie_udane"], t_ok)
        self.assertIn("limit czasu", pod["komunikat"].lower())

        # Kolejne zlecenie tworzy nowy wiersz, który Mac normalnie przejmuje
        z2 = self.poczta.zlec("wlasciciel:strona", teraz=po)
        self.assertNotEqual(z2["id"], z1["id"])
        przejete2 = self.poczta.zglos_gotowosc_i_pobierz("mac", True, teraz=po)
        self.assertIsNotNone(przejete2)
        self.assertEqual(przejete2["id"], z2["id"])

    def test_zglos_gotowosc_zamyka_przeterminowane_zlecenie_bez_wczesniejszego_podsumowania(self):
        z1 = self.poczta.zlec("wlasciciel:strona")
        przejete = self.poczta.zglos_gotowosc_i_pobierz("mac", True)
        po = datetime.datetime.fromisoformat(przejete["przyjeto"]) + datetime.timedelta(
            seconds=sp.LIMIT_PRZEJECIA_S + 10
        )

        self.assertIsNone(self.poczta.zglos_gotowosc_i_pobierz("mac", True, teraz=po))
        pod = self.poczta.podsumowanie(teraz=po)
        self.assertFalse(pod["trwa"])
        self.assertEqual(pod["ostatnie"]["id"], z1["id"])
        self.assertEqual(pod["ostatnie"]["wynik"], sp.WYNIK_BLAD)


class TestPocztaSkanJednostkowe(unittest.TestCase):
    """Konfiguracja [sprawdzanie_poczty] w wysylka-mac.toml i klasyfikacja potwierdzeń oraz odpowiedzi firm."""

    def test_konfiguracja_mac_waliduje_sprawdzanie_poczty(self):
        with tempfile.TemporaryDirectory() as td:
            kat = Path(td)
            sys_toml = pomoc.KORZEN / "config" / "przyklad" / "systemy.toml"
            bazowe = (
                'serwer = "http://127.0.0.1:8898/tok"\n'
                f'[sciezki]\nwyniki = "{kat}"\nkandydat = "{kat}"\nsystemy = "{sys_toml}"\nstan = "{kat}"\n'
            )
            p_ok = kat / "ok.toml"
            p_ok.write_text(
                bazowe + '[sprawdzanie_poczty]\npolecenie_migawki = "/bin/echo ok"\nmigawka = "/tmp/dump.jsonl"\nlimit_s = 60\n',
                encoding="utf-8",
            )
            kon = km.wczytaj(str(p_ok))
            self.assertEqual(ps.polecenie_migawki(kon), ["/bin/echo", "ok"])
            self.assertEqual(ps.sciezka_migawki(kon), Path("/tmp/dump.jsonl"))
            self.assertTrue(ps.czy_ustawione(kon)[0])

            p_brak = kat / "brak.toml"
            p_brak.write_text(bazowe, encoding="utf-8")
            kon_brak = km.wczytaj(str(p_brak))
            self.assertFalse(ps.czy_ustawione(kon_brak)[0])

            p_zly = kat / "zly.toml"
            p_zly.write_text(bazowe + "[sprawdzanie_poczty]\nlimit_s = 0\n", encoding="utf-8")
            with self.assertRaises(BladKonfiguracji):
                km.wczytaj(str(p_zly))

    def test_klasyfikacja_potwierdzen_rozmow_i_odmow(self):
        t0 = datetime.datetime(2026, 12, 7, 10, 0, tzinfo=STREFA)
        app = {
            "tab": 625,
            "wiersz": 103,
            "firma": "Acme Labs Sp. z o.o.",
            "tytul": "Lead Designer",
            "system": "greenhouse",
            "zakonczono": t0.isoformat(),
            "wyslano": t0.isoformat(),
        }
        domeny = ("greenhouse.io",)

        m_potw = _mail(
            "Acme <no-reply@greenhouse.io>",
            "Thank you for applying to Acme Labs",
            "We have received your application for Lead Designer.",
            _rfc(t0 + datetime.timedelta(minutes=5)),
        )
        m_rozmowa = _mail(
            "Anna HR <hr@acmelabs.example.test>",
            "Acme Labs — zaproszenie na rozmowę rekrutacyjną",
            "Cześć! Zapraszamy na rozmowę rekrutacyjną w tym tygodniu.",
            _rfc(t0 + datetime.timedelta(days=1)),
        )
        m_odmowa = _mail(
            "Acme Recruiting <no-reply@greenhouse.io>",
            "Update on your application at Acme Labs",
            "Thank you for applying to Acme Labs. Unfortunately, we have decided not to move forward with your application.",
            _rfc(t0 + datetime.timedelta(days=2)),
        )
        m_stary = _mail(
            "Anna HR <hr@acmelabs.example.test>",
            "Acme Labs — zaproszenie na rozmowę",
            "Zapraszamy na rozmowę rekrutacyjną.",
            _rfc(t0 - datetime.timedelta(days=2)),
        )

        self.assertTrue(ps.pasuje_potwierdzenie(m_potw, app, domeny))
        self.assertFalse(ps.pasuje_potwierdzenie(m_odmowa, app, domeny))
        self.assertIsNone(ps.klasyfikuj_odpowiedz(m_potw, app, domeny))
        self.assertEqual(ps.klasyfikuj_odpowiedz(m_rozmowa, app, domeny), "rozmowa")
        self.assertEqual(ps.klasyfikuj_odpowiedz(m_odmowa, app, domeny), "odmowa")
        self.assertIsNone(ps.klasyfikuj_odpowiedz(m_stary, app, domeny))

    def test_wyjatek_podczas_skanu_odsyla_wynik_blad_do_panelu(self):
        from automat.klient_serwera import BladSerwera

        with tempfile.TemporaryDirectory() as td:
            migawka = Path(td) / "dump.jsonl"
            migawka.write_text("", encoding="utf-8")
            kon = Konfiguracja(
                {
                    "kto": "mac-test",
                    "sprawdzanie_poczty": {
                        "polecenie_migawki": "/bin/true",
                        "migawka": str(migawka),
                        "limit_s": 30,
                    },
                }
            )
            klient = mock.MagicMock()
            klient.do_sprawdzenia_poczty.side_effect = BladSerwera("503: chwilowy błąd sieci", 503)
            logi: list[str] = []

            wyn = ps.skanuj_i_wyslij(
                kon,
                klient,
                logi.append,
                zlecenie_id=7,
                uruchom=lambda *a, **kw: mock.Mock(returncode=0, stdout="", stderr=""),
            )
            self.assertEqual(wyn["wynik"], "blad")
            self.assertIn("503", wyn["komunikat"])
            klient.wynik_poczty.assert_called_once()
            args, kwargs = klient.wynik_poczty.call_args
            self.assertEqual(args, (7, "blad"))
            self.assertIn("503", kwargs["komunikat"])
            self.assertEqual(kwargs["kto"], "mac-test")

    def test_blad_sieci_przy_odsylaniu_wyniku_nie_wywraca_skanu(self):
        from automat.klient_serwera import BladSerwera

        with tempfile.TemporaryDirectory() as td:
            migawka = Path(td) / "dump.jsonl"
            migawka.write_text("", encoding="utf-8")
            kon = Konfiguracja(
                {
                    "kto": "mac-test",
                    "sprawdzanie_poczty": {
                        "polecenie_migawki": "/bin/true",
                        "migawka": str(migawka),
                        "limit_s": 30,
                    },
                }
            )
            klient = mock.MagicMock()
            klient.do_sprawdzenia_poczty.return_value = {"do_potwierdzenia": [], "wyslane": []}
            klient.wynik_poczty.side_effect = BladSerwera("połączenie zerwane", 0)
            logi: list[str] = []

            wyn = ps.skanuj_i_wyslij(
                kon,
                klient,
                logi.append,
                zlecenie_id=9,
                uruchom=lambda *a, **kw: mock.Mock(returncode=0, stdout="", stderr=""),
            )
            self.assertEqual(wyn["wynik"], "blad")
            self.assertTrue(any("nie udało się odesłać wyniku" in l for l in logi))


class TestWyslanePocztaSerwerE2E(Podstawa):
    """Pełny obieg: przycisk Sprawdź na /wyslane -> stan.db -> API -> wysylka_mac -> pigułka i tabela."""

    def _uruchom_z_api(self, api_token: str = API_TOKEN, tylko_odczyt: bool = False):
        import pomoc_panel
        from automat import serwer_strony as sv
        from pomoc_serwer import AtrapaMagazynu, uruchom_w_tle

        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        self.kon, s, self.zadanie = pomoc_panel.swiat(self.kat)
        self.kon.dane["wysylka"]["api_token"] = api_token
        self.zn = strona.znacznik(TOKEN)

        dzis = datetime.datetime.now(STREFA)
        wczoraj = (dzis - datetime.timedelta(days=1)).isoformat(timespec="seconds")
        w = Wysylki(s)
        try:
            # 103: bez potwierdzenia z poczty, w etapie czeka (automat może ustawić rozmowa/odmowa)
            z103 = w.ostatnie(625, 103)
            s.w_zamku(
                lambda db: (
                    db.execute(
                        "UPDATE wysylki SET kliknieto=?, zakonczono=?, tryb='wyslij', system='greenhouse', potwierdzenie='', dowod='' WHERE id=?",
                        (wczoraj, wczoraj, z103["id"]),
                    ),
                    db.commit(),
                )
            )
            # 204: wysłane, z ręcznie ustawionym etapem — poczta nie może go nadpisać
            doprowadz(
                s,
                st.WYSLANA_NIEPOTW,
                {"tab": 625, "id": 204, "firma": "BetaCloud", "tytul": "Staff Designer", "url": "https://beta.test/204"},
            )
            z204 = w.ostatnie(625, 204)
            s.w_zamku(
                lambda db: (
                    db.execute(
                        "UPDATE wysylki SET kliknieto=?, zakonczono=?, tryb='wyslij', system='lever', potwierdzenie='', dowod='' WHERE id=?",
                        (wczoraj, wczoraj, z204["id"]),
                    ),
                    db.commit(),
                )
            )
            so.Odpowiedzi(s).ustaw(625, 204, "rozmowa", so.ZRODLO_RECZNE, data=wczoraj)
        finally:
            s.zamknij()

        self.serwer = sv.zrob_serwer(self.kon, AtrapaMagazynu(), tylko_odczyt=tylko_odczyt)
        self.port = self.serwer.server_address[1]
        uruchom_w_tle(self, self.serwer)
        self.adres_api = f"http://127.0.0.1:{self.port}/{TOKEN}"

    def _post(self, sciezka: str, pola: dict, naglowki: dict | None = None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        nag = {"Content-Type": "application/x-www-form-urlencoded", **(naglowki or {})}
        c.request("POST", f"/{TOKEN}/{sciezka}", urllib.parse.urlencode(pola), nag)
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read().decode("utf-8")

    def _kon_mac(self, polecenie: str, migawka: Path) -> Konfiguracja:
        kon = Konfiguracja(
            {
                "kto": "mac-test",
                "sciezki": {"wyniki": str(self.kat / "wyniki"), "stan": str(self.kat / "mac-stan")},
                "sprawdzanie_poczty": {
                    "polecenie_migawki": polecenie,
                    "migawka": str(migawka),
                    "limit_s": 30,
                },
            }
        )
        kon.systemy = self.kon.systemy
        return kon

    def test_przycisk_sprawdz_mac_skanuje_potwierdzenia_i_odpowiedzi_oraz_zapisuje_czas_bez_nowych(self):
        self._uruchom_z_api()

        # 1. Przed sprawdzeniem: przycisk Sprawdź aktywny z dokładną podpowiedzią i pojedynczą strzałką z makiety
        h0 = self.html("wyslane")
        self.assertIn('id="mailStatusPill"', h0)
        self.assertIn('action="wyslane/sprawdz-poczte"', h0)
        self.assertIn("Sprawdź skrzynkę teraz, aby odświeżyć potwierdzenia i odpowiedzi firm.", h0)
        self.assertIn(ikony.SCIEZKI["rotate-cw"], h0)
        self.assertNotIn(ikony.SCIEZKI["refresh"], h0)
        self.assertNotIn("stan.db", h0)
        self.assertNotIn("odpowiedzi_wyslanych", h0)

        # 2. Klik „Sprawdź” przez X-Fragment kolejkuje zlecenie i uruchamia odświeżanie fragmentu
        kod, _, frag = self._post(
            "wyslane/sprawdz-poczte",
            {"znacznik": self.zn, "wroc": "wyslane"},
            {"X-Fragment": "1", "X-Adres": "wyslane"},
        )
        self.assertEqual(kod, 200)
        self.assertIn('data-podmien="mailStatusPill"', frag)
        self.assertIn("Sprawdzam…", frag)
        self.assertIn("mail-refresh-btn spinning", frag)
        self.assertIn('data-odswiez="fragment/pasek/wyslane"', frag)

        # Fragment paska w trakcie czekania zwraca dalej=True
        kod_f, _, cialo_f = self.get("fragment/pasek/wyslane")
        self.assertEqual(kod_f, 200)
        dane_f = json.loads(cialo_f.decode("utf-8"))
        self.assertTrue(dane_f["dalej"])

        # 3. Mac uruchamia bieg z poleceniem odświeżającym migawkę dump.jsonl
        migawka = self.kat / "dump.jsonl"
        teraz = datetime.datetime.now(STREFA)
        maile = [
            _mail(
                "Massive Rocket <no-reply@greenhouse.io>",
                "Thank you for applying to Massive Rocket",
                "We received your application for Lead CRM Consultant.",
                _rfc(teraz - datetime.timedelta(hours=4)),
            ),
            _mail(
                "Recruiting <jobs@massiverocket.example.test>",
                "Massive Rocket — invitation to interview",
                "We would like to invite you to an interview next week.",
                _rfc(teraz - datetime.timedelta(hours=2)),
            ),
            _mail(
                "BetaCloud <no-reply@lever.co>",
                "Update on your BetaCloud application",
                "Unfortunately we decided not to move forward with your application.",
                _rfc(teraz - datetime.timedelta(hours=1)),
            ),
        ]
        skrypt = self.kat / "odswiez.py"
        skrypt.write_text(
            "import json, sys\n"
            f"linie = {json.dumps([json.dumps(m, ensure_ascii=False) for m in maile])}\n"
            f"open({str(migawka)!r}, 'w', encoding='utf-8').write('\\n'.join(linie) + '\\n')\n",
            encoding="utf-8",
        )
        kon_mac = self._kon_mac(f"{os.sys.executable} {skrypt}", migawka)
        dz = wm.Dziennik(self.kat / "mac-stan")
        klient = Klient(self.adres_api, API_TOKEN)
        wynik_biegu = wm.bieg(kon_mac, klient, dz, None, lambda _m: None)
        self.assertEqual(wynik_biegu, 1)

        # 4. Panel pokazuje czas udanego sprawdzenia, potwierdzenie z poczty i odpowiedź firmy (bez nadpisania ręcznej!)
        kod_f2, _, cialo_f2 = self.get("fragment/pasek/wyslane")
        self.assertEqual(kod_f2, 200)
        dane_f2 = json.loads(cialo_f2.decode("utf-8"))
        self.assertFalse(dane_f2["dalej"])
        self.assertIn("Poczta sprawdzona", dane_f2["html"])
        self.assertIn("dziś,", dane_f2["html"])

        h1 = self.html("wyslane")
        self.assertRegex(h1, r'Poczta sprawdzona <strong id="mailCheckTime">dziś, \d\d:\d\d</strong>')
        self.assertIn("Potwierdzone (poczta)", h1)
        # 103 przeszło z poczty na Rozmowa; 204 pozostało Rozmowa (ręczny wybór ma pierwszeństwo nad odmową z poczty!)
        s = st.Stan(self.kat / "stan.db", 2)
        try:
            odp103 = so.Odpowiedzi(s).odczyt(625, 103)
            odp204 = so.Odpowiedzi(s).odczyt(625, 204)
            czas1 = sp.SprawdzaniePoczty(s).podsumowanie()["ostatnie_udane"]
        finally:
            s.zamknij()
        self.assertEqual((odp103["stan"], odp103["zrodlo"]), ("rozmowa", so.ZRODLO_POCZTA))
        self.assertEqual((odp204["stan"], odp204["zrodlo"]), ("rozmowa", so.ZRODLO_RECZNE))
        self.assertTrue(czas1)

        # 5. Drugie sprawdzenie z pustą migawką (0 nowych wiadomości) nadal odsyła czas udanego sprawdzenia
        skrypt.write_text(f"open({str(migawka)!r}, 'w', encoding='utf-8').write('')\n", encoding="utf-8")
        kod2, _, _ = self._post("wyslane/sprawdz-poczte", {"znacznik": self.zn, "wroc": "wyslane"})
        self.assertEqual(kod2, 303)
        nowy_czas = (datetime.datetime.now(STREFA) + datetime.timedelta(minutes=2)).isoformat(timespec="seconds")
        with mock.patch.object(ps.st, "teraz", return_value=nowy_czas):
            self.assertEqual(wm.bieg(kon_mac, klient, dz, None, lambda _m: None), 1)
        s = st.Stan(self.kat / "stan.db", 2)
        try:
            czas2 = sp.SprawdzaniePoczty(s).podsumowanie()["ostatnie_udane"]
        finally:
            s.zamknij()
        self.assertEqual(czas2, nowy_czas)

    def test_brak_polecenia_migawki_na_macu_mowi_wprost_bez_martwego_przycisku(self):
        self._uruchom_z_api()
        kod, _, _ = self._post("wyslane/sprawdz-poczte", {"znacznik": self.zn, "wroc": "wyslane"})
        self.assertEqual(kod, 303)

        # Mac bez polecenia migawki łączy się z API -> serwer zamyka zlecenie jako nieustawione
        kon_mac = self._kon_mac("", self.kat / "brak.jsonl")
        dz = wm.Dziennik(self.kat / "mac-stan")
        klient = Klient(self.adres_api, API_TOKEN)
        self.assertEqual(wm.bieg(kon_mac, klient, dz, None, lambda _m: None), 0)

        h = self.html("wyslane")
        self.assertIn("Mac nie ma ustawionego sprawdzania poczty", h)
        self.assertNotIn('id="btnCheckMail"', h)
        self.assertNotIn('action="wyslane/sprawdz-poczte"', h)

        # Kolejny POST nie kolejkuje martwego zlecenia
        kod_odm, _, body_odm = self._post("wyslane/sprawdz-poczte", {"znacznik": self.zn})
        self.assertEqual(kod_odm, 409)
        self.assertIn("Mac nie ma ustawionego sprawdzania poczty", body_odm)

    def test_brak_tokenu_api_wysylki_mowi_wprost_bez_martwego_przycisku(self):
        self._uruchom_z_api(api_token="")
        h = self.html("wyslane")
        self.assertIn("Mac nie ma ustawionego sprawdzania poczty", h)
        self.assertNotIn('id="btnCheckMail"', h)
        kod, _, _ = self._post("wyslane/sprawdz-poczte", {"znacznik": self.zn})
        self.assertEqual(kod, 409)

    def test_na_sucho_blokuje_sprawdzanie_poczty(self):
        self._uruchom_z_api(tylko_odczyt=True)
        h = self.html("wyslane")
        self.assertIn('id="btnCheckMail"', h)
        self.assertRegex(h, r'<button[^>]*id="btnCheckMail"[^>]*disabled')
        kod, _, _ = self._post("wyslane/sprawdz-poczte", {"znacznik": self.zn})
        self.assertEqual(kod, 403)

    def test_przeterminowane_zlecenie_odblokowuje_przycisk_sprawdz_w_panelu(self):
        self._uruchom_z_api()
        kod, _, _ = self._post("wyslane/sprawdz-poczte", {"znacznik": self.zn, "wroc": "wyslane"})
        self.assertEqual(kod, 303)

        klient = Klient(self.adres_api, API_TOKEN)
        z1 = klient.pobierz_zlecenie_poczty("mac-test", True)
        self.assertIsNotNone(z1)

        # Symulacja uśpienia Maca albo zerwania połączenia bez odesłania wyniku po limicie czasu
        dawno = (
            datetime.datetime.now(STREFA) - datetime.timedelta(seconds=sp.LIMIT_PRZEJECIA_S + 60)
        ).isoformat(timespec="seconds")
        s = st.Stan(self.kat / "stan.db", 2)
        try:
            s.w_zamku(
                lambda db: (
                    db.execute("UPDATE sprawdzanie_poczty SET przyjeto=? WHERE id=?", (dawno, z1["id"])),
                    db.commit(),
                )
            )
        finally:
            s.zamknij()

        kod_f, _, cialo_f = self.get("fragment/pasek/wyslane")
        self.assertEqual(kod_f, 200)
        dane_f = json.loads(cialo_f.decode("utf-8"))
        self.assertFalse(dane_f["dalej"])
        self.assertEqual(dane_f["stan_poczty"], "blad")
        self.assertIn('action="wyslane/sprawdz-poczte"', dane_f["html"])
        self.assertNotIn("Sprawdzam…", dane_f["html"])

        # Ponowne kliknięcie „Sprawdź” tworzy nowe zlecenie, które Mac od razu dostaje
        kod2, _, _ = self._post("wyslane/sprawdz-poczte", {"znacznik": self.zn, "wroc": "wyslane"})
        self.assertEqual(kod2, 303)
        z2 = klient.pobierz_zlecenie_poczty("mac-test", True)
        self.assertIsNotNone(z2)
        self.assertNotEqual(z2["id"], z1["id"])

    def test_przegladarka_klik_sprawdz_odswieza_pigulke_i_tabele_bez_przeladowania(self):
        import pytest

        self._uruchom_z_api()
        playwright = pytest.importorskip("playwright.sync_api")
        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                self.skipTest("Brak Chromium dla Playwright")
            browser = pw.chromium.launch(
                executable_path=str(chromium),
                env=pomoc.env_chrome(kat_tmp),
            )
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 900})
                page.set_default_timeout(8000)
                page.goto(f"http://127.0.0.1:{self.port}/{TOKEN}/wyslane")

                page.locator("#btnCheckMail").click()
                page.locator("#btnCheckMail.spinning", has_text="Sprawdzam…").wait_for()

                # Mac kończy skan w tle podczas otwartej strony
                migawka = self.kat / "dump.jsonl"
                teraz = datetime.datetime.now(STREFA)
                maile = [
                    _mail(
                        "Massive Rocket <no-reply@greenhouse.io>",
                        "Thank you for applying to Massive Rocket",
                        "We received your application.",
                        _rfc(teraz - datetime.timedelta(hours=1)),
                    ),
                ]
                skrypt = self.kat / "odswiez.py"
                skrypt.write_text(
                    f"open({str(migawka)!r}, 'w', encoding='utf-8').write({json.dumps(maile[0], ensure_ascii=False)!r} + '\\n')\n",
                    encoding="utf-8",
                )
                kon_mac = self._kon_mac(f"{os.sys.executable} {skrypt}", migawka)
                wm.bieg(kon_mac, Klient(self.adres_api, API_TOKEN), wm.Dziennik(self.kat / "mac-stan"), None, lambda _m: None)

                # Strona sama odbiera wynik i odświeża pigułkę oraz potwierdzenie w tabeli
                page.locator("#mailCheckTime", has_text="dziś,").wait_for()
                page.locator(".wyslane-confirm-label", has_text="Potwierdzone (poczta)").wait_for()
            finally:
                browser.close()

    def test_przegladarka_telefon_gorny_pasek_miesci_sie_w_65px_w_obu_stanach(self):
        import pytest

        self._uruchom_z_api()
        playwright = pytest.importorskip("playwright.sync_api")
        with pomoc.katalog_tmp_chrome() as kat_tmp, playwright.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                self.skipTest("Brak Chromium dla Playwright")
            browser = pw.chromium.launch(
                executable_path=str(chromium),
                env=pomoc.env_chrome(kat_tmp),
            )
            try:
                page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
                page.set_default_timeout(8000)

                # 1. Stan z ustawionym tokenem API i przyciskiem „Sprawdź”
                resp = page.goto(f"http://127.0.0.1:{self.port}/{TOKEN}/wyslane")
                self.assertEqual(resp.status, 200)
                sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
                self.assertEqual(cw, 390)
                self.assertLessEqual(sw, cw)
                self.assertLessEqual(page.locator(".cv-topbar").bounding_box()["height"], 65)
                self.assertTrue(page.locator("#btnCheckMail").is_visible())

                # 2. Stan w trakcie sprawdzania („Sprawdzam…”)
                page.locator("#btnCheckMail").click()
                page.locator("#btnCheckMail.spinning", has_text="Sprawdzam…").wait_for()
                sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
                self.assertLessEqual(sw, cw)
                self.assertLessEqual(page.locator(".cv-topbar").bounding_box()["height"], 65)

                # 3. Stan bez tokenu API („Mac nie ma ustawionego sprawdzania poczty”)
                self.kon.dane["wysylka"]["api_token"] = ""
                s = st.Stan(self.kat / "stan.db", 2)
                try:
                    s.w_zamku(lambda db: (db.execute("DELETE FROM sprawdzanie_poczty"), db.commit()))
                finally:
                    s.zamknij()
                resp = page.goto(f"http://127.0.0.1:{self.port}/{TOKEN}/wyslane")
                self.assertEqual(resp.status, 200)
                sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
                self.assertEqual(cw, 390)
                self.assertLessEqual(sw, cw)
                self.assertLessEqual(page.locator(".cv-topbar").bounding_box()["height"], 65)
                self.assertTrue(page.locator("#mailStatusPill").is_visible())
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
