"""Spójne komunikaty o stanie oferty: jedno źródło napisów, prawdziwy warunek CV, akcje zatrzymania na kroku `kanal`.

Pokrywa przypadek 625/11501 (ZATRZYMANA na kroku `kanal`/`stop`, teczka bez pliku CV), warunek „Zobacz CV i list”
tylko gdy plik CV naprawdę istnieje, zamianę „Popraw CV” na „Uzupełnij swoje dane” / „Odpowiedz na pytania”,
przyciski „Pisz mimo to” i „Pisz z tym linkiem” z zapisem w `decyzje` i pominięciem tej jednej kontroli w kolejnym biegu,
kartę postępu po zakończeniu oraz zgodność nazw zakładek `/oferty` ze znaczkami stanu.
"""

from __future__ import annotations

import datetime
import http.client
import json
import re
import shutil
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

import atrapa_bramy as ab
import pomoc  # noqa: F401 — ścieżka repozytorium
from pomoc_serwer import AtrapaMagazynu

from automat import (
    oferta_ekran,
    oferty_stan as ostan,
    postep_pisania,
    serwer_strony as sv,
    stan as st,
    stan_oferty_opis as opis,
    strona,
    strona_slowa as ss,
    teczka,
)
from automat.magazyn_sqlite import MagazynSqlite

TOKEN = "tajny-token-cv-match-35-01"
DZIS = datetime.date(2026, 12, 2)
POWOD_11501 = (
    "kanał prowadzi do innej oferty: "
    "na stronie: „Growth Manager (Web)” (ashby), "
    "w wierszu: „Content Manager” (Firma Theta)"
)
URL_WIERSZA = "https://www.linkedin.com/jobs/view/11501"
URL_STRONY = "https://jobs.ashbyhq.com/firmatheta/growth-pm-123"


def _zasiej_11501(kat: Path, kon, *, z_adresem_w_powodzie: bool = False):
    """Tworzy stan oferty jak 625/11501: ZATRZYMANA, krok kanal/stop po 0,4 s, teczka bez pliku CV."""
    m = MagazynSqlite(kon)
    m.wstaw(
        625,
        [
            {
                "id": 11501,
                "tytul": "Content Manager",
                "firma": "Firma Theta",
                "zrodlo": "czujka:linkedin",
                "pobrano": f"{DZIS.isoformat()}T08:00:00Z",
                "posted": DZIS.isoformat(),
                "url": URL_WIERSZA,
                "kanal": "ashby",
                "kanal_url": URL_STRONY,
                "lokalizacja": "Europa",
                "work_mode": "W pełni zdalnie",
                "salary": "",
                "triaz": "KANDYDAT",
                "ocena": "85% (mediana z 3, wstępna)",
                "powod_odsiewu": "Zarządzanie produkcją treści w zespole zdalnym.",
                "opis": "Pełny opis ogłoszenia Content Manager w Firma Theta.",
            }
        ],
        zachowaj_id=True,
    )
    m.zamknij()

    powod = f"{POWOD_11501}, adres: {URL_STRONY}" if z_adresem_w_powodzie else POWOD_11501
    oferta = {
        "tab": 625,
        "id": 11501,
        "firma": "Firma Theta",
        "tytul": "Content Manager",
        "url": URL_WIERSZA,
    }
    s = st.Stan(kon["sciezki.stan_db"], 2)
    try:
        s.przejdz(625, 11501, st.WYBRANA, "wlasciciel:strona", "napisz CV", oferta)
        s.przejdz(625, 11501, st.ZWIAD, "automat", "potok: start", oferta)
        s.zapisz_krok(
            625,
            11501,
            {
                "bieg": "2026-12-02T08:05:00+01:00",
                "krok": "wiersz",
                "poczatek": "2026-12-02T08:05:00+01:00",
                "czas_s": 0.1,
                "wynik": "ok",
            },
        )
        s.zapisz_krok(
            625,
            11501,
            {
                "bieg": "2026-12-02T08:05:00+01:00",
                "krok": "tryb",
                "poczatek": "2026-12-02T08:05:01+01:00",
                "czas_s": 0.1,
                "wynik": "ok",
            },
        )
        s.zapisz_krok(
            625,
            11501,
            {
                "bieg": "2026-12-02T08:05:00+01:00",
                "krok": "kanal",
                "poczatek": "2026-12-02T08:05:02+01:00",
                "czas_s": 0.4,
                "wynik": "stop",
                "powod": "kanał prowadzi do innej oferty",
            },
        )
        s.przejdz(625, 11501, st.ZATRZYMANA, "automat", powod, oferta)
    finally:
        s.zamknij()

    # Teczka istnieje, ale NIE ma w niej pliku CV (tylko surowe dane kroku `kanal` i pytania.md)
    kat_oferty = teczka.zaloz(Path(kon["sciezki.wyniki"]), oferta, "2026-12-02T08:05:00+01:00", DZIS)
    teczka.zapisz(
        kat_oferty,
        "_surowe/kanal.json",
        {
            "url": URL_STRONY,
            "kanal": "ashby",
            "zwiad_api": {
                "system": "ashby",
                "tytul": "Growth Manager (Web)",
                "firma": "",
                "tablica": "firmatheta",
                "na_liscie": True,
                "lokalizacje": ["Remote"],
            },
            "strona": None,
        },
    )
    teczka.Pytania(kat_oferty).zapisz("Firma Theta, Content Manager")
    return kat_oferty


class TestStanOfertyOpisModul(unittest.TestCase):
    def test_znaczki_nazywaja_przyczyne_i_nigdy_nie_uzywaja_wstrzymana(self):
        przypadki = (
            (st.ZATRZYMANA, POWOD_11501, "Zatrzymane: Link do innej oferty"),
            (st.ZATRZYMANA, "kanał: brak darmowej ścieżki aplikowania: brak", "Zatrzymane: Brak formularza"),
            (st.CZEKA, "czeka na odpowiedzi: 2 (pytania.md)", "Czeka na Twoje odpowiedzi"),
            (st.ZATRZYMANA, "spór filtrów: cv-filtr-faktow", "Zatrzymane: Kontrola CV"),
            (st.ZATRZYMANA, "nieznany kłopot z portalem", "Zatrzymane: nieznany kłopot z portalem"),
        )
        for stan, powod, oczekiwany in przypadki:
            with self.subTest(stan=stan, powod=powod):
                d = opis.opisz(stan, powod)
                self.assertEqual(d.znaczek, oczekiwany)
                self.assertNotIn("Wstrzymana", d.znaczek)
                self.assertNotIn("Wstrzymana", d.co_sie_stalo)
                self.assertNotIn("Wstrzymana", d.co_zrobic)
                self.assertTrue(d.co_sie_stalo)

    def test_powod_zatrzymania_tlumaczy_kanal_inna_oferta_jasnym_zdaniem(self):
        zdanie = ss.powod_zatrzymania(POWOD_11501)
        self.assertIn("Link do aplikowania prowadzi do innej oferty, więc nie zacząłem pisać CV", zdanie)
        self.assertIn("otwórz oba linki i sprawdź, czy to ta sama oferta", zdanie.lower())

    def test_nazwa_zakladki_na_oferty_i_znaczek_dla_tego_samego_stanu_sa_identyczne(self):
        mapa_zakladek = dict(ostan.ZAKLADKI)
        przypadki = (
            ("decyzja", st.NOWA, {}),
            ("pytania", st.CZEKA, {}),
            ("zatrzymane", st.ZATRZYMANA, {}),
            ("gotowe", st.CV_GOTOWE, {}),
            ("wyslana", st.WYSLANA, {}),
            ("pominieta", st.POMINIETA, {}),
        )
        for kl_zakladki, stan, oferta in przypadki:
            with self.subTest(zakladka=kl_zakladki, stan=stan):
                self.assertIn(kl_zakladki, mapa_zakladek)
                nazwa_zakladki = mapa_zakladek[kl_zakladki]
                znaczek_modulu = opis.opisz(stan, o=oferta).znaczek
                tekst_kolumny, _ = ostan.plakietka_stanu(oferta, stan)
                self.assertEqual(nazwa_zakladki, znaczek_modulu)
                self.assertEqual(nazwa_zakladki, tekst_kolumny)
                self.assertNotIn("Wstrzymana", nazwa_zakladki)


def swiat_11501(kat: Path):
    """Konfiguracja, bazy i teczka oferty 625/11501 w `kat`, bez serwera; zwraca (konfiguracja, katalog teczki)."""
    kon = pomoc.kon(2)
    kon.dane["strona"]["token"] = TOKEN
    kon.dane["sciezki"]["stan_db"] = str(kat / "stan.db")
    kon.dane["sciezki"]["wyniki"] = str(kat / "wyniki")
    kon.dane["magazyn"] = "sqlite"
    kon.dane["sqlite"] = {"plik": str(kat / "oferty.db"), "tabele": [625, 624]}
    dane_bazy = kat / "dane"
    shutil.copytree(pomoc.KORZEN / "dane" / "przyklad", dane_bazy)
    kon.dane["sciezki"]["dane"] = str(dane_bazy)
    return kon, _zasiej_11501(kat, kon)


class SwiatSerwera35(unittest.TestCase):
    def setUp(self):
        self.kat = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.kat, True)
        self.kon, self.kat_11501 = swiat_11501(self.kat)
        self.mag = AtrapaMagazynu()
        self.zn = strona.znacznik(TOKEN)
        self.serwer = sv.zrob_serwer(self.kon, self.mag)
        self.port = self.serwer.server_address[1]
        threading.Thread(target=self.serwer.serve_forever, daemon=True).start()
        self.addCleanup(self.serwer.server_close)
        self.addCleanup(self.serwer.shutdown)

    def zadanie(self, metoda: str, sciezka: str, cialo: dict | None = None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        nag = {"Content-Type": "application/x-www-form-urlencoded"} if cialo is not None else {}
        c.request(metoda, f"/{TOKEN}/{sciezka}", urllib.parse.urlencode(cialo) if cialo is not None else None, nag)
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read().decode("utf-8")

    def html(self, sciezka: str = "") -> str:
        kod, _, tresc = self.zadanie("GET", sciezka)
        self.assertEqual(kod, 200, f"GET /{sciezka} -> {kod}")
        return tresc


class TestOferta62511501NaWszystkichEkranach(SwiatSerwera35):
    def test_dzis_oferty_ekran_oferty_i_postep_bez_sprzecznych_napisow(self):
        ekrany = {
            "dzis": self.html("?oferta=625-11501"),
            "oferty": self.html("oferty"),
            "oferta": self.html("oferta/625/11501"),
        }
        zakazane = ("Wstrzymana", "Zobacz CV i list", "Popraw CV", "Pisanie zakończone")
        for nazwa, h in ekrany.items():
            for z in zakazane:
                self.assertNotIn(z, h, f"Na ekranie {nazwa} nie powinno być {z!r}")
            if nazwa == "oferty":
                self.assertIn('<span class="status-text">Zatrzymana</span>', h)
                self.assertRegex(h, r'data-tooltip="[^"]*Link do aplikowania prowadzi do innej oferty')
            else:
                self.assertIn("Link do innej oferty", h, nazwa)

        # Na Dziś i na ekranie oferty: oba adresy jako klikalne linki w nowej karcie, tytuły/firmy, komunikaty i przyciski
        for nazwa in ("dzis", "oferta"):
            h = ekrany[nazwa]
            self.assertIn("Link do aplikowania prowadzi do innej oferty, więc nie zacząłem pisać CV", h, nazwa)
            self.assertIn("Otwórz oba linki i sprawdź, czy to ta sama oferta", h, nazwa)
            self.assertIn(f'href="{URL_WIERSZA}"', h, nazwa)
            self.assertIn(f'href="{URL_STRONY}"', h, nazwa)
            self.assertIn("Growth Manager (Web)", h, nazwa)
            self.assertIn("Content Manager", h, nazwa)
            self.assertIn("Firma Theta", h, nazwa)
            self.assertIn("Pisz mimo to", h, nazwa)
            self.assertIn("Odrzuć ofertę", h, nazwa)
            self.assertIn("Właściwy link do formularza", h, nazwa)
            self.assertIn("Pisz z tym linkiem", h, nazwa)

        # Karta postępu po zakończeniu zatrzymania: nie ma „Pisanie zakończone”, ma komunikat zatrzymania
        kod, _, tresc = self.zadanie("GET", "fragment/postep/625/11501")
        self.assertEqual(kod, 200)
        d = json.loads(tresc)
        self.assertFalse(d["dalej"])
        self.assertNotIn("Pisanie zakończone", d["html"])
        self.assertIn("Link do innej oferty", d["html"])
        self.assertIn("Link do aplikowania prowadzi do innej oferty, więc nie zacząłem pisać CV", d["html"])
        self.assertIn(URL_STRONY, d["html"])
        self.assertIn("Pisz mimo to", d["html"])

    def test_oferta_z_plikiem_cv_w_teczce_ma_zobacz_cv_i_list_i_uzupelnij_swoje_dane(self):
        # Dodajemy drugą ofertę (625/11502) z prawdziwym plikiem CV w teczce i stanem CV_GOTOWE
        oferta_cv = {
            "tab": 625,
            "id": 11502,
            "firma": "Beta Corp",
            "tytul": "AI Product Manager",
            "url": "https://example.test/job/11502",
        }
        m = MagazynSqlite(self.kon)
        m.wstaw(
            625,
            [
                {
                    **oferta_cv,
                    "zrodlo": "czujka:linkedin",
                    "pobrano": f"{DZIS.isoformat()}T09:00:00Z",
                    "posted": DZIS.isoformat(),
                    "triaz": "KANDYDAT",
                    "ocena": "90% (mediana z 3, wstępna)",
                    "powod_odsiewu": "Świetne dopasowanie.",
                    "opis": "Pełny opis oferty AI Product Manager.",
                }
            ],
            zachowaj_id=True,
        )
        m.zamknij()
        s = st.Stan(self.kon["sciezki.stan_db"], 2)
        try:
            for stan_doc in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
                s.przejdz(625, 11502, stan_doc, "automat", "teczka: ok", oferta_cv)
        finally:
            s.zamknij()
        kat_cv = teczka.zaloz(Path(self.kon["sciezki.wyniki"]), oferta_cv, "b2", DZIS)
        (kat_cv / "CV-Anna-Beta.pdf").write_bytes(b"%PDF-1.4 cv")
        (kat_cv / "do-wysylki.json").write_text(json.dumps({"cv": "CV-Anna-Beta.pdf", "list": None}), encoding="utf-8")

        dzis_html = self.html("?oferta=625-11502")
        self.assertIn("Zobacz CV i list", dzis_html)

        oferta_html = self.html("oferta/625/11502")
        self.assertIn("Popraw CV", oferta_html)
        self.assertIn('href="baza"', oferta_html)

        # Karta postępu przy CV_GOTOWE ma „CV i list gotowe” i link do wyniku, bez „Pisanie zakończone”
        kod, _, tresc = self.zadanie("GET", "fragment/postep/625/11502")
        self.assertEqual(kod, 200)
        d = json.loads(tresc)
        self.assertFalse(d["dalej"])
        self.assertIn("CV i list gotowe", d["html"])
        self.assertIn('href="oferta/625/11502"', d["html"])
        self.assertNotIn("Pisanie zakończone", d["html"])

    def test_przycisk_odpowiedz_na_pytania_w_stanie_czeka(self):
        oferta_c = {
            "tab": 625,
            "id": 11503,
            "firma": "Gamma",
            "tytul": "AI Lead",
            "url": "https://example.test/job/11503",
        }
        s = st.Stan(self.kon["sciezki.stan_db"], 2)
        try:
            for stan_doc in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CZEKA):
                s.przejdz(625, 11503, stan_doc, "automat", "czeka na odpowiedzi: 2 (pytania.md)", oferta_c)
        finally:
            s.zamknij()
        teczka.zaloz(Path(self.kon["sciezki.wyniki"]), oferta_c, "b3", DZIS)

        html = self.html("oferta/625/11503")
        self.assertNotIn("Popraw CV", html)
        self.assertIn("Odpowiedz na pytania", html)
        self.assertIn('href="baza/pytania"', html)
        self.assertIn("Czeka na Twoje odpowiedzi", html)


class TestPiszMimoToIPiszZLinkiem(unittest.TestCase):
    def test_pisz_mimo_to_przestawia_na_wybrana_z_decyzja_i_ponowny_bieg_nie_zatrzymuje_sie(self):
        narz = ab.AtrapaNarzedzi()
        narz.ustaw["zwiad_api"].update(
            {
                "system": "ashby",
                "tytul": "",
                "firma": "",
                "tablica": "alfa",
                "na_liscie": False,
                "lokalizacje": ["Remote"],
            }
        )
        p, stan, _ = ab.zbuduj(narzedzia=narz, test=self)

        # Pierwszy bieg zatrzymuje się na kroku `kanal` (brak ogłoszenia w API -> ZATRZYMANA)
        with (
            mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
            mock.patch("automat.teczka.strony_pdf", return_value=2),
        ):
            wynik1 = p.przetworz(625, 7)
        self.assertEqual(wynik1, st.ZATRZYMANA)
        a1 = stan.aplikacja(625, 7)
        self.assertIn("ogłoszenia nie ma w publicznym API", a1["powod"])
        self.assertIn(ab.WIERSZ["kanal_url"], a1["powod"])

        # Klik „Pisz mimo to” przestawia ZATRZYMANA -> WYBRANA i zapisuje decyzję w tabeli `decyzje`
        with mock.patch("automat.potok_w_tle.uruchom") as m_tle:
            kod, kom = sv.obsluz_klik(
                p.kon,
                p.magazyn,
                stan,
                {
                    "znacznik": strona.znacznik(p.kon["strona.token"]),
                    "akcja": "pisz_mimo_to",
                    "tab": "625",
                    "wiersz": "7",
                },
            )
        self.assertEqual(kod, 303, kom)
        self.assertEqual(stan.stan_wiersza(625, 7), st.WYBRANA)
        m_tle.assert_called_once()

        decyzje = [
            dict(r)
            for r in stan.db.execute(
                "SELECT * FROM decyzje WHERE tab=625 AND wiersz=7 AND akcja='pomin-kontrole'"
            )
        ]
        self.assertEqual(len(decyzje), 1)
        self.assertEqual(decyzje[0]["powod"], "kanal:brak_w_api")

        # Ponowny bieg NIE zatrzymuje się na tej samej kontroli i kończy się CV_GOTOWE
        with (
            mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
            mock.patch("automat.teczka.strony_pdf", return_value=2),
        ):
            wynik2 = p.przetworz(625, 7)
        self.assertEqual(wynik2, st.CV_GOTOWE, stan.aplikacja(625, 7)["powod"])

    def test_pisz_z_tym_linkiem_uzywa_nowego_adresu_w_ponownym_biegu(self):
        nowy_url = "https://jobs.lever.co/firma-wlasciwa/ok-77"
        narz = ab.AtrapaNarzedzi()
        narz.ustaw["zwiad_api"].update({"na_liscie": False, "tytul": ""})
        p, stan, wyniki = ab.zbuduj(narzedzia=narz, test=self)

        with (
            mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
            mock.patch("automat.teczka.strony_pdf", return_value=2),
        ):
            self.assertEqual(p.przetworz(625, 7), st.ZATRZYMANA)

        with mock.patch("automat.potok_w_tle.uruchom") as m_tle:
            kod, kom = sv.obsluz_klik(
                p.kon,
                p.magazyn,
                stan,
                {
                    "znacznik": strona.znacznik(p.kon["strona.token"]),
                    "akcja": "pisz_z_linkiem",
                    "tab": "625",
                    "wiersz": "7",
                    "kanal_url": nowy_url,
                },
            )
        self.assertEqual(kod, 303, kom)
        self.assertEqual(stan.stan_wiersza(625, 7), st.WYBRANA)
        m_tle.assert_called_once()

        kroki = {k["krok"]: k["stan"] for k in postep_pisania.kroki(stan, 625, 7)}
        self.assertEqual(kroki["wiersz"], "gotowe")
        self.assertEqual(kroki["tryb"], "gotowe")
        self.assertEqual(kroki["kanal"], "czeka")

        # Dla nowego adresu zwiad API zwraca już właściwy tytuł i firmę
        oryg_zwiad = narz.zwiad_api

        def zwiad_po_url(url: str):
            if url == nowy_url:
                return {
                    **oryg_zwiad(url),
                    "system": "lever",
                    "tytul": ab.WIERSZ["tytul"],
                    "firma": ab.WIERSZ["firma"],
                    "na_liscie": True,
                    "lokalizacje": ["Remote Poland"],
                }
            return oryg_zwiad(url)

        narz.zwiad_api = zwiad_po_url
        with (
            mock.patch("automat.teczka.uruchom_skrypt", ab.pdf_atrapa),
            mock.patch("automat.teczka.strony_pdf", return_value=2),
        ):
            wynik2 = p.przetworz(625, 7)
        self.assertEqual(wynik2, st.CV_GOTOWE, stan.aplikacja(625, 7)["powod"])

        bieg = stan.kroki_oferty(625, 7)
        self.assertEqual(len({w["bieg"] for w in bieg}), 1)
        self.assertEqual(sum(w["krok"] == "wiersz" for w in bieg), 1)
        self.assertEqual(sum(w["krok"] == "kanal" for w in bieg), 2)
        self.assertEqual(len(list(wyniki.glob("alfa-studio-*"))), 1)


if __name__ == "__main__":
    unittest.main()
