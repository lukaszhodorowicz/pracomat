"""Postęp pisania CV po kliknięciu „Napisz CV”: kroki potoku z stan.db, strona oferty z postępem i przekierowanie po kliku.

KONTRAKT DLA KODERA (to, czego interfejs zlecenia nie przesądza; testy sprawdzają dokładnie to):

1. `automat/postep_pisania.py`, `kroki(stan, tab, wiersz) -> list[dict]`; `stan` to otwarty `automat.stan.Stan`.
   - Dokładnie tyle słowników, ile kroków w `potok.KROKI_ZWIADU + potok.KROKI_CV` (dziś 15), w tej kolejności.
   - Każdy ma co najmniej pola `nazwa`, `stan`, `czas_s`, `usd` (dodatkowe pola wolno dodać).
   - Wpisy z tabeli `kroki` tylko tej oferty (tab, wiersz) i tylko z jej ostatniego biegu: `bieg` z najnowszego
     wpisu tej oferty (największe `id`). Wpisy starszego biegu i innych ofert się nie liczą.
   - Ponowne kliknięcie: liczą się tylko wpisy biegu, który zaczął się nie wcześniej niż ostatnie przejście oferty
     do WYBRANA, czyli czas (`czas`) najnowszego wpisu w `decyzje` z `akcja='przejscie'` i `do_stanu='WYBRANA'`
     dla tej oferty (`aplikacje.zmieniono` się nie nadaje: zmienia się przy każdym przejściu). Czasy porównywać
     jako daty ze strefą; równe się liczą. W testach `bieg` == `poczatek` każdego wpisu, więc wolno filtrować po
     jednym albo drugim. Zaraz po ponownym kliknięciu (stare wpisy, brak nowych): wszystkie kroki `czeka`.
   - Krok z wpisem: wynik `ok` -> stan `gotowe`; `blad`, `czas` i `stop` -> `blad`; `czas_s` i `usd` z wpisu.
   - Krok trwa, gdy strażnik zapisał jego początek. Krok bez wyniku ani początku czeka.
   - `nazwa`: niepusta, różna dla każdego kroku, nie jest kluczem kroku z potoku. Pięć nazw ustalonych dosłownie:
     ocena „Oceniam dopasowanie”, cv „Piszę CV”, list „Piszę list”, weryfikacja „Sprawdzam fakty i język”,
     pdf „Robię PDF”. Pozostałe dowolne, zrozumiałe po polsku.
2. Strona `/oferta/<tab>/<wiersz>` (`automat/oferta_ekran.py`):
   - Oferta w WYBRANA, ZWIAD albo CV_W_TOKU: w `<head>` dokładnie jeden `http-equiv="refresh"` i jest to
     `<meta http-equiv="refresh" content="10">`. Sekcja z nagłówkiem `<h2>Piszę CV</h2>` (jak `_panel`), w niej
     (do pierwszego `</section>` po nagłówku) dokładnie jeden `<li>` na krok, w kolejności `kroki()`. `<li>` kroku
     zawiera jego nazwę (`html.escape`), a krok z wpisem także liczbę sekund z `czas_s` (np. „37 s”, „0:37”).
   - Znak stanu: `<li>` kroków o różnym stanie (gotowe, trwa, czeka) różnią się czymś poza nazwą, cyframi
     i kluczem kroku (np. klasą albo znakiem ✓ / … / ○); `<li>` kroków o tym samym stanie po usunięciu nazwy,
     cyfr i klucza kroku są takie same. `<li>` kroku w stanie `blad` ma znak ✗ (dosłownie albo `&#10007;`).
   - Dokładnie jedno odświeżanie (10 s) także wtedy, gdy trwa szukanie: rama nie dokłada wtedy swojego
     `content="60"`. Inne strony w czasie szukania dalej mają odświeżanie ramy co 60 s.
   - Inne stany (NOWA, CV_GOTOWE): bez `<meta http-equiv="refresh" content="10">`. Po CV_GOTOWE odnośniki do CV
     i listu z teczki (`teczka/<tab>/<wiersz>/<plik>`) jak dziś.
3. `automat/serwer_strony.py`, POST `/<token>/klik`: odpowiedź 303 po udanym `napisz`, `mimo`, `aktualizuj` ma
   `Location: /<token>/oferta/<tab>/<wiersz>`; po `odrzuc` dalej `Location: /<token>/`. Pod tym adresem jest strona
   oferty (GET 200). `test_serwer_http.py` (`test_post_bez_znacznika_403_a_z_znacznikiem_przekierowuje`) sprawdza
   ten sam adres po `napisz`.
"""

import html as htmllib
import http.client
import os
import re
import sqlite3
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

import pomoc
import pomoc_panel
from pomoc_serwer import AtrapaMagazynu
from test_dubel_klik import Baza
from test_panel_strony import Podstawa as PodstawaPanelu

from automat import blokada, straznik_krokow as sk
from automat import odswiez, poprawa_cv, potok
from automat import serwer_strony as sv
from automat import stan as st
from automat import strona

KLUCZE = [n for n, _ in (*potok.KROKI_ZWIADU, *potok.KROKI_CV)]
NAZWY_USTALONE = {
    "ocena": "Oceniam dopasowanie",
    "cv": "Piszę CV",
    "list": "Piszę list",
    "weryfikacja": "Sprawdzam fakty i język",
    "pdf": "Robię PDF",
}
DROGA = {  # przejścia od braku wpisu (NOWA) do stanu, tak jak robi to potok
    st.NOWA: [st.NOWA],
    st.WYBRANA: [st.WYBRANA],
    st.ZWIAD: [st.WYBRANA, st.ZWIAD],
    st.CV_W_TOKU: [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU],
    st.CV_GOTOWE: [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE],
    st.ZATRZYMANA: [st.WYBRANA, st.ZWIAD, st.ZATRZYMANA],
}
BIEG_STARY = "2026-11-10T09:00:00+01:00"
BIEG = "2026-11-12T10:00:00+01:00"
PRZED_STARYM = "2026-11-10T08:59:00+01:00"  # kliknięcie przed pierwszym biegiem
PRZED_BIEGIEM = "2026-11-12T09:59:00+01:00"  # kliknięcie przed biegiem BIEG
CYKL = "2026-11-12T16:00:03+00:00"  # numer trwającego cyklu szukania (bez wiersza `koniec`)
ODSWIEZ = f'data-odswiez="fragment/postep/625/105" data-co="{odswiez.CO_POSTEP}"'
ODSWIEZ_1 = f'data-odswiez="fragment/postep/625/1" data-co="{odswiez.CO_POSTEP}"'


def postep():
    """Moduł `automat.postep_pisania`; brak modułu to czytelny błąd testu, nie wyjątek importu całego pliku."""
    import importlib

    try:
        return importlib.import_module("automat.postep_pisania")
    except ModuleNotFoundError as e:
        if e.name != "automat.postep_pisania":
            raise
        raise AssertionError("brak modułu automat/postep_pisania.py") from e


def przejdz(s: st.Stan, tab: int, wiersz: int, do: str, czas: str, zrodlo="automat", *, powod="test") -> None:
    """`Stan.przejdz` z zegarem ustawionym na `czas` (wpis w `decyzje` i `aplikacje` ma ten czas)."""
    with mock.patch.object(st, "teraz", return_value=czas):
        s.przejdz(tab, wiersz, do, zrodlo, powod, {"firma": "Firma Test", "tytul": "Rola Test"})


def prowadz(s: st.Stan, tab: int, wiersz: int, do: str, czas=PRZED_BIEGIEM) -> None:
    """Oferta do stanu `do` drogą potoku; przejścia z czasem `czas`, czyli przed biegiem, który potem zapisuje kroki."""
    for krok in DROGA[do]:
        przejdz(s, tab, wiersz, krok, czas)


def wpisz(
    s: st.Stan,
    tab: int,
    wiersz: int,
    bieg: str,
    n: int,
    ostatni="ok",
    czasy=None,
    usd=None,
    od=0,
) -> None:
    """Wpisy `kroki` dla kroków potoku od `od` do `n` (tak jak `Potok._krok`); ostatni z wynikiem `ostatni`."""
    for i, klucz in list(enumerate(KLUCZE))[od:n]:
        s.zapisz_krok(
            tab,
            wiersz,
            {
                "bieg": bieg,
                "krok": klucz,
                "poczatek": bieg,
                "czas_s": (czasy or {}).get(i, 10.0 + i),
                "wynik": ostatni if i == n - 1 else "ok",
                "powod": "",
                "uzycie": {"usd": (usd or {}).get(i, 0.0)},
            },
        )


class TestS1KrokiZBazy(unittest.TestCase):
    def setUp(self):
        self.s = st.Stan(":memory:")
        self.addCleanup(self.s.zamknij)

    def kroki(self, wiersz=7):
        wynik = postep().kroki(self.s, 625, wiersz)
        self.assertEqual(len(wynik), len(KLUCZE), "jeden słownik na krok potoku")
        for k in wynik:
            self.assertLessEqual({"nazwa", "stan", "czas_s", "usd"}, set(k), k)
        return wynik

    def stany(self, wiersz=7):
        return [k["stan"] for k in self.kroki(wiersz)]

    def test_s1_weryfikacja_zakonczona_decyzja_zachowuje_czas(self):
        prowadz(self.s, 625, 7, st.CV_W_TOKU)
        i = KLUCZE.index("weryfikacja")
        wpisz(self.s, 625, 7, BIEG, i + 1, ostatni="decyzja", czasy={i: 234})
        self.s.przejdz(625, 7, st.DECYZJA, "automat", "czeka na decyzję: 5 (weryfikacja)")

        kroki = self.kroki()
        self.assertEqual(kroki[i]["stan"], "decyzja")
        self.assertEqual(kroki[i]["czas_s"], 234)
        self.assertNotIn("trwa", [k["stan"] for k in kroki])

    def test_s1_wybrana_bez_startu_kroki_czekaja(self):
        prowadz(self.s, 625, 7, st.WYBRANA)
        self.assertEqual(self.stany(), ["czeka"] * len(KLUCZE))

    def test_s1_kolejnosc_potoku_gotowe_z_czasem_i_kosztem_potem_trwa(self):
        prowadz(self.s, 625, 7, st.CV_W_TOKU)
        czasy = {i: 20.5 + i for i in range(7)}
        usd = {5: 0.02, 6: 0.13}  # oferta i ocena idą przez model
        wpisz(self.s, 625, 7, BIEG, 7, czasy=czasy, usd=usd)
        sk.rozpocznij(self.s, 625, 7, KLUCZE[7], BIEG)
        k = self.kroki()
        self.assertEqual(
            [x["stan"] for x in k],
            ["gotowe"] * 7 + ["trwa"] + ["czeka"] * (len(KLUCZE) - 8),
        )
        for i in range(7):
            self.assertAlmostEqual(k[i]["czas_s"], czasy[i], places=1, msg=KLUCZE[i])
            self.assertAlmostEqual(
                k[i]["usd"], usd.get(i, 0.0), places=4, msg=KLUCZE[i]
            )

    def test_s1_zwiad_w_toku_pokazuje_zapisany_krok(self):
        prowadz(self.s, 625, 7, st.ZWIAD)
        wpisz(self.s, 625, 7, BIEG, 3)
        sk.rozpocznij(self.s, 625, 7, KLUCZE[3], BIEG)
        self.assertEqual(
            self.stany(), ["gotowe"] * 3 + ["trwa"] + ["czeka"] * (len(KLUCZE) - 4)
        )

    def test_nowy_bieg_po_przerwaniu_nie_pokazuje_wynikow_poprzedniego(self):
        self._sprawdz_nowy_bieg_po_przerwaniu("test")

    def test_nowy_bieg_po_przerwanej_poprawie_cv_pokazuje_zwiad(self):
        self._sprawdz_nowy_bieg_po_przerwaniu(poprawa_cv.POWOD)

    def _sprawdz_nowy_bieg_po_przerwaniu(self, powod_startu):
        przejdz(self.s, 625, 7, st.WYBRANA, PRZED_STARYM, powod=powod_startu)
        przejdz(self.s, 625, 7, st.ZWIAD, BIEG_STARY)
        przejdz(self.s, 625, 7, st.CV_W_TOKU, BIEG_STARY)
        i_cv = KLUCZE.index("cv")
        wpisz(self.s, 625, 7, BIEG_STARY, KLUCZE.index("weryfikacja") + 1,
              ostatni="stop", czasy={i_cv: 70})
        przejdz(self.s, 625, 7, st.ZATRZYMANA, BIEG_STARY)
        przejdz(self.s, 625, 7, st.WYBRANA, PRZED_BIEGIEM, "czlowiek", powod="wznów pisanie")
        przejdz(self.s, 625, 7, st.ZWIAD, BIEG)
        sk.rozpocznij(self.s, 625, 7, KLUCZE[0], BIEG, bieg=BIEG)

        self.assertEqual(self.stany(), ["trwa"] + ["czeka"] * (len(KLUCZE) - 1))

        wpisz(self.s, 625, 7, BIEG, 1)
        sk.rozpocznij(self.s, 625, 7, KLUCZE[1], BIEG, bieg=BIEG)
        self.assertEqual(self.stany(), ["gotowe", "trwa"] + ["czeka"] * (len(KLUCZE) - 2))

    def test_s1_tylko_ostatni_bieg_tej_oferty(self):
        prowadz(self.s, 625, 7, st.ZATRZYMANA, PRZED_STARYM)  # pierwszy bieg padł na liście
        wpisz(
            self.s,
            625,
            7,
            BIEG_STARY,
            KLUCZE.index("list") + 1,
            ostatni="blad",
            czasy={0: 99.9},
        )
        przejdz(self.s, 625, 7, st.WYBRANA, PRZED_BIEGIEM, "wlasciciel:strona")  # drugie kliknięcie
        przejdz(self.s, 625, 7, st.ZWIAD, BIEG)  # drugi bieg
        prowadz(self.s, 625, 8, st.CV_W_TOKU)
        wpisz(self.s, 625, 8, BIEG, 10)  # inna oferta w tym samym czasie
        wpisz(self.s, 625, 7, BIEG, 2, czasy={0: 11.0, 1: 12.0})
        sk.rozpocznij(self.s, 625, 7, KLUCZE[2], BIEG)
        k = self.kroki()
        self.assertEqual(
            [x["stan"] for x in k],
            ["gotowe"] * 2 + ["trwa"] + ["czeka"] * (len(KLUCZE) - 3),
        )
        self.assertAlmostEqual(
            k[0]["czas_s"],
            11.0,
            places=1,
            msg="czas z ostatniego biegu, nie ze starego",
        )

    def test_s1_blad_przekroczony_czas_i_stop_to_blad_a_zatrzymana_nie_ma_trwa(self):
        for wiersz, wynik in ((20, "blad"), (21, "czas"), (22, "stop")):
            with self.subTest(wynik=wynik):
                prowadz(self.s, 625, wiersz, st.ZATRZYMANA)
                wpisz(self.s, 625, wiersz, BIEG, 5, ostatni=wynik)  # formularz padł
                self.assertEqual(
                    self.stany(wiersz),
                    ["gotowe"] * 4 + ["blad"] + ["czeka"] * (len(KLUCZE) - 5),
                )

    def test_s1_ponowne_klikniecie_stare_wpisy_nie_sa_gotowe(self):
        """Po ZATRZYMANA (bieg padł) i po CZEKA (bieg doszedł do końca) nowe kliknięcie zaczyna listę od nowa."""
        for wiersz, koniec, n, ostatni in (
            (30, st.ZATRZYMANA, KLUCZE.index("formularz") + 1, "stop"),
            (31, st.CZEKA, len(KLUCZE), "ok"),
        ):
            with self.subTest(stan=koniec):
                prowadz(self.s, 625, wiersz, st.CV_W_TOKU, PRZED_STARYM)
                wpisz(self.s, 625, wiersz, BIEG_STARY, n, ostatni=ostatni)
                przejdz(self.s, 625, wiersz, koniec, BIEG_STARY)
                przejdz(self.s, 625, wiersz, st.WYBRANA, PRZED_BIEGIEM, "wlasciciel:strona")
                self.assertEqual(
                    self.stany(wiersz), ["czeka"] * len(KLUCZE)
                )

    def test_s1_cv_gotowe_wszystko_gotowe_a_nowa_wszystko_czeka(self):
        prowadz(self.s, 625, 7, st.CV_GOTOWE)
        wpisz(self.s, 625, 7, BIEG, len(KLUCZE))
        self.assertEqual(self.stany(7), ["gotowe"] * len(KLUCZE))
        prowadz(self.s, 625, 9, st.NOWA)
        self.assertEqual(self.stany(9), ["czeka"] * len(KLUCZE))

    def test_s1_nazwy_po_polsku_rozne_i_nie_klucze_potoku(self):
        prowadz(self.s, 625, 7, st.WYBRANA)
        nazwy = [k["nazwa"] for k in self.kroki()]
        self.assertTrue(all(isinstance(n, str) and n.strip() for n in nazwy), nazwy)
        self.assertEqual(len(set(nazwy)), len(nazwy), nazwy)
        for klucz, nazwa in zip(KLUCZE, nazwy):
            self.assertNotEqual(
                nazwa.strip().lower(),
                klucz,
                "nazwa ma być dla człowieka, nie klucz kroku",
            )
        for klucz, nazwa in NAZWY_USTALONE.items():
            self.assertEqual(nazwy[KLUCZE.index(klucz)], nazwa, klucz)


def sekcja_pisania(html: str) -> str:
    """HTML od nagłówka „Piszę CV” do końca jego sekcji."""
    m = re.search(r"<h2[^>]*>\s*Piszę CV\s*</h2>", html)
    if not m:
        raise AssertionError("na stronie oferty nie ma sekcji „Piszę CV”")
    reszta = html[m.end() :]
    return reszta.split("</section>")[0]


def normalny(li: str, nazwy: list) -> str:
    """`<li>` bez nazw kroków, kluczy kroków, cyfr i białych znaków: zostaje znak stanu i stała reszta."""
    for n in sorted(
        {*nazwy, *(htmllib.escape(x) for x in nazwy)}, key=len, reverse=True
    ):
        li = li.replace(n, "")
    for k in sorted(KLUCZE, key=len, reverse=True):
        li = li.replace(k, "")
    return re.sub(r"[\d\s]", "", li)


class TestS2StronaOferty(PodstawaPanelu):
    """Prawdziwy serwer na świecie z `pomoc_panel`: 625/105 w CV_W_TOKU (bez teczki), 625/1 nowa z ostatniego biegu."""

    def setUp(self):
        self.uruchom()
        self.s = st.Stan(self.kat / "stan.db", 2)
        self.addCleanup(self.s.zamknij)
        self.bieg = st.teraz()  # bieg po przejściach świata, jak w potoku po kliknięciu

    def naglowek(self, html: str) -> str:
        return html.split("</head>")[0]

    def test_s2_cv_w_toku_odswieza_co_10_s_i_pokazuje_kroki_ze_znakiem_i_czasem(self):
        czasy = {0: 37.0, 1: 41.0, 2: 13.0, 3: 14.0, 4: 15.0}
        wpisz(
            self.s, 625, 105, self.bieg, 5, czasy=czasy
        )  # zwiad skończony, potok w CV_W_TOKU
        self.addCleanup(blokada.zajmij(Path(self.kon["sciezki.stan_db"]).with_name("potok.lock")).close)
        sk.rozpocznij(self.s, 625, 105, KLUCZE[5], self.bieg)
        h = self.html("oferta/625/105")
        self.assertNotIn("http-equiv", h, "strona nie przeładowuje się w całości")
        self.assertIn(ODSWIEZ, h, "blok postępu nie odświeża się sam co 10 s")
        self.assertEqual(h.count("data-odswiez="), 1, "jedno odświeżanie, co 10 s")
        sek = sekcja_pisania(h)
        kroki = postep().kroki(self.s, 625, 105)
        nazwy = [k["nazwa"] for k in kroki]
        self.assertEqual(
            [k["stan"] for k in kroki[:7]], ["gotowe"] * 5 + ["trwa", "czeka"]
        )
        li = re.findall(r"<li\b[^>]*>.*?</li>", sek, re.S)
        self.assertEqual(len(li), len(KLUCZE), "jeden <li> na krok potoku")
        for i, n in enumerate(nazwy):
            self.assertTrue(
                n in li[i] or htmllib.escape(n) in li[i], f"krok {i}: brak nazwy {n!r}"
            )
        self.assertIn("37", li[0], "czas kroku gotowego")
        self.assertIn("41", li[1], "czas kroku gotowego")
        gotowe, trwa, czeka = (
            normalny(li[0], nazwy),
            normalny(li[5], nazwy),
            normalny(li[6], nazwy),
        )
        self.assertEqual(
            gotowe, normalny(li[1], nazwy), "dwa kroki gotowe mają ten sam znak"
        )
        self.assertEqual(
            czeka, normalny(li[7], nazwy), "dwa kroki czekające mają ten sam znak"
        )
        self.assertEqual(
            len({gotowe, trwa, czeka}), 3, "gotowe, trwa i czeka mają różne znaki"
        )

    def test_s2_wybrana_i_zwiad_tez_odswiezaja_z_pierwszym_krokiem_trwa(self):
        h = self.html("oferta/625/1")
        self.assertNotIn("fragment/postep", h, "oferta NOWA bez odświeżania")
        for do in (st.WYBRANA, st.ZWIAD):
            with self.subTest(stan=do):
                self.s.przejdz(
                    625,
                    1,
                    do,
                    "wlasciciel:strona" if do == st.WYBRANA else "automat",
                    "napisz CV",
                )
                h = self.html("oferta/625/1")
                self.assertIn(ODSWIEZ_1, h, f"{do}: blok postępu nie odświeża się sam")
                self.assertNotIn("http-equiv", h)
                li = re.findall(r"<li\b[^>]*>.*?</li>", sekcja_pisania(h), re.S)
                self.assertEqual(len(li), len(KLUCZE))

    def test_s2_po_cv_gotowe_bez_odswiezania_z_odnosnikami_do_cv_i_listu(self):
        wpisz(self.s, 625, 105, self.bieg, 5)
        self.assertIn(ODSWIEZ, self.html("oferta/625/105"), "w trakcie pisania blok postępu się odświeża")
        wpisz(self.s, 625, 105, self.bieg, len(KLUCZE), od=5)  # reszta kroków tego samego biegu
        o = {
            "tab": 625,
            "id": 105,
            "firma": "NORDLYS TRAVEL",
            "tytul": "Specjalistka automatyzacji marketingu",
        }
        pomoc_panel._teczka(self.kon, o, pomoc.DZIS)
        self.s.przejdz(625, 105, st.CV_GOTOWE, "automat", "teczka: gotowa")
        h = self.html("oferta/625/105")
        self.assertNotIn("fragment/postep", h, "po CV_GOTOWE nic się już nie odświeża")
        for plik in ("CV-Anna.pdf", "Cover-Letter-Anna.pdf"):
            self.assertTrue(f'href="teczka/625/105/{plik}"' in h, f"brak odnośnika do {plik}")

    def test_s2_krok_z_bledem_ma_znak_krzyzyka(self):
        """Chwila między zapisem kroku `stop` a przejściem potoku do ZATRZYMANA: oferta jeszcze w CV_W_TOKU."""
        wpisz(self.s, 625, 105, self.bieg, 5, ostatni="stop")  # formularz zatrzymał bieg
        li = re.findall(r"<li\b[^>]*>.*?</li>", sekcja_pisania(self.html("oferta/625/105")), re.S)
        self.assertEqual(len(li), len(KLUCZE))
        self.assertTrue(
            "✗" in li[4] or "&#10007;" in li[4] or "&#x2717;" in li[4].lower(),
            f"krok z błędem bez znaku ✗: {li[4]!r}",
        )
        self.assertFalse(any("✗" in x for x in li[:4]), "kroki gotowe bez krzyżyka")

    def test_s2_w_czasie_szukania_pasek_i_postep_odswiezaja_sie_osobno_bez_przeladowania(self):
        (self.kat / "cykl.lock").write_text(f"{os.getpid()}\n{CYKL}\n", encoding="utf-8")
        pulpit = self.html("")
        self.assertIn('data-odswiez="fragment/pasek" data-co="60"', pulpit, "warunek testu: szukanie trwa")
        self.assertNotIn("http-equiv", pulpit)
        oferty = self.html("oferty")
        self.assertIn('data-odswiez="fragment/pasek/oferty" data-co="60"', oferty)
        self.assertNotIn("http-equiv", oferty)
        wpisz(self.s, 625, 105, self.bieg, 5)
        h = self.html("oferta/625/105")
        self.assertNotIn("http-equiv", h)
        self.assertNotIn("fragment/pasek", h, "teczka oferty nie ma globalnej pigułki cyklu (teczka #3)")
        self.assertIn(ODSWIEZ, h, "postęp pisania co 10 s")
        inna = self.html("oferta/625/101")  # CV_GOTOWE: bez paska cyklu i bez bloku postępu
        self.assertNotIn("fragment/pasek", inna)
        self.assertNotIn("fragment/postep", inna)


class TestS3PrzekierowanieNaOferte(Baza):
    """Prawdziwy serwer HTTP; stan z testów dubli (oferty 625/1 i 625/2, bliźniak w 624) kopiowany do pliku stan.db."""

    def setUp(self):
        super().setUp()
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.plik = Path(t.name) / "stan.db"
        self.kon.dane["sciezki"]["stan_db"] = str(self.plik)
        self.token = self.kon["strona.token"]

    def serwer(self) -> int:
        cel = sqlite3.connect(self.plik)
        self.stan.db.backup(cel)
        cel.close()
        serwer = sv.zrob_serwer(self.kon, AtrapaMagazynu())
        threading.Thread(target=serwer.serve_forever, daemon=True).start()
        self.addCleanup(serwer.server_close)
        self.addCleanup(serwer.shutdown)
        return serwer.server_address[1]

    def post(self, akcja: str, wiersz: int, **pola) -> tuple:
        port = self.serwer()
        cialo = urllib.parse.urlencode(
            {
                "znacznik": strona.znacznik(self.token),
                "akcja": akcja,
                "tab": "625",
                "wiersz": str(wiersz),
                **pola,
            }
        )
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request(
            "POST",
            f"/{self.token}/klik",
            cialo,
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        r = c.getresponse()
        r.read()
        self.port = port
        return r.status, r.getheader("Location")

    def get(self, adres: str) -> int:
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", adres)
        r = c.getresponse()
        r.read()
        return r.status

    def oferta_nowa(self, wiersz: int) -> None:
        self.stan.przejdz(
            625,
            wiersz,
            st.NOWA,
            "automat",
            "",
            {
                "firma": "Alfa Studio",
                "tytul": "Marketing Lead",
                "url": f"https://x.test/{wiersz}",
            },
        )

    def test_s3_napisz_kieruje_na_strone_oferty(self):
        self.oferta_nowa(1)
        kod, adres = self.post("napisz", 1)
        self.assertEqual((kod, adres), (303, f"/{self.token}/oferta/625/1"))
        self.assertEqual(
            self.get(adres), 200, "pod adresem z przekierowania jest strona oferty"
        )

    def test_s3_mimo_kieruje_na_strone_oferty(self):
        self.oferta_nowa(2)
        self.stan.przejdz(625, 2, st.POMINIETA, "automat", "ocena poniżej progu")
        self.assertEqual(self.post("mimo", 2), (303, f"/{self.token}/oferta/625/2"))

    def test_s3_aktualizuj_kieruje_na_strone_oferty(self):
        self.bliznik(
            st.CV_GOTOWE, data="2026-10-01"
        )  # stare CV bliźniaka: wolno je zaktualizować
        self.oferta_nowa(1)
        self.assertEqual(
            self.post("aktualizuj", 1), (303, f"/{self.token}/oferta/625/1")
        )

    def test_s3_odrzuc_dalej_kieruje_na_pulpit(self):
        self.oferta_nowa(1)
        kod, adres = self.post("odrzuc", 1, powod=strona.POWODY_ODRZUTU[0])
        self.assertEqual((kod, adres), (303, f"/{self.token}/"))


if __name__ == "__main__":
    unittest.main()
