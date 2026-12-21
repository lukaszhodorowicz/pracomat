"""Sortowanie wszystkich list ofert, powrót z oferty z filtrami, filtry źródeł i porządki w tabeli (cv-match-48).

Sprawdza:
- sortowanie po każdym nagłówku kolumny w tabelach „Wszystkie oferty”, „Pominięte” (cały zbiór, także na stronie 2)
  oraz „Wysłane” parametrami `?sort=<kolumna>&kierunek=rosnaco|malejaco`, z przeliczeniem stawki liczbowo i brakami na końcu;
- HTML nagłówków: każdy sortowalny nagłówek jest linkiem z `sort` i `kierunek`, aktywny ma strzałkę i `aria-sort`,
  kolumna akcji nie jest klikalna;
- wybór kolejności na ekranie Dziś (`ocena`, `data`, `stawka`, `firma`, `zrodlo`);
- adres powrotu `wroc` (tylko ścieżki wewnętrzne panelu, nazwa linku według listy, zachowanie filtrów i sortowania);
- chipy źródeł („tylko to”, „Włącz wszystkie”, wyłączenie ostatniego nie włącza wszystkich, blokada kliknięć i wskaźnik);
- brak ikony oka, „Napisz CV” z napisem, komunikaty sprzecznych filtrów i pustych zakładek bez filtrów.
"""

import datetime
import re
import unittest
from pathlib import Path
from urllib.parse import quote

import pomoc  # noqa: F401 — ścieżka repozytorium
from test_dzis_ekran import SwiatDzis
from test_oferty_ekran import Baza, tekst, wiersz_oferty, wiersze

from automat import ikony, powrot, stan as st, stan_wysylki as sv
from automat import oferty_filtry as f
from automat.magazyn_sqlite import MagazynSqlite

DZIS = datetime.date(2026, 11, 10)
KOLUMNY_OFERT = ("ocena", "stanowisko", "firma", "zrodlo", "miejsce", "stawka", "stan", "data")
KOLUMNY_WYSLANYCH = ("stanowisko", "firma", "data", "stan")


def _oferta(
    id_,
    tytul,
    pobrano,
    *,
    firma="Sortownia",
    salary="",
    ocena="",
    triaz="KANDYDAT",
    zrodlo="czujka:justjoin",
    lokalizacja="Polska",
    work_mode="Zdalnie",
    status="",
) -> dict:
    return {
        "id": id_,
        "tytul": tytul,
        "firma": firma,
        "zrodlo": zrodlo,
        "pobrano": pobrano,
        "url": f"https://sortownia.example.test/{id_}",
        "lokalizacja": lokalizacja,
        "work_mode": work_mode,
        "salary": salary,
        "triaz": triaz,
        "ocena": ocena,
        "status": status,
    }


def _przejdz_stan(s: st.Stan, tab: int, wid: int, cel: str, tytul: str, firma: str) -> None:
    o = {"tab": tab, "id": wid, "tytul": tytul, "firma": firma, "url": f"https://sortownia.example.test/{wid}"}
    if cel == st.ODRZUCONA:
        s.przejdz(tab, wid, st.ODRZUCONA, "test", "odrzuc", o)
        return
    sciezka = [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU]
    if cel in (st.CV_GOTOWE, st.WYSLANA, st.WYSLANA_NIEPOTW):
        sciezka.append(st.CV_GOTOWE)
    if cel in (st.WYSLANA, st.WYSLANA_NIEPOTW):
        sciezka.extend([st.DO_WYSYLKI, st.W_WYSYLCE, cel])
    elif cel not in sciezka:
        sciezka.append(cel)
    for krok in sciezka:
        s.przejdz(tab, wid, krok, "test", "krok", o)


class BazaSortu(Baza):
    """Pełny zestaw ofert (>50 w „Wszystkie oferty” i >50 w „Pominięte”) ze skrajnymi wartościami i brakami."""

    def setUp(self):
        self.uruchom()
        # Czyścimy magazyn z domyślnych ofert Bazy, żeby sprawdzać dokładne pozycje na stronach 1 i 2
        plik_db = Path(self.kon.dane["sqlite"]["plik"])
        if plik_db.exists():
            plik_db.unlink()
        m = MagazynSqlite(self.kon)
        wypelniacze = [
            _oferta(
                1000 + i,
                f"K_Oferta {i:02d}",
                f"2026-11-05T10:{i:02d}:00Z",
                firma="M_Srodek",
                salary="16 000 PLN",
                ocena="80% (mediana z 3, wstępna)",
                triaz="KANDYDAT",
                zrodlo="czujka:nofluffjobs",
                lokalizacja="Łódź",
                work_mode="Zdalnie",
            )
            for i in range(48)
        ]
        wyroznione = [
            _oferta(
                2001, "A_Alfa Dev", "2026-11-01T10:00:00Z",
                firma="B_Beta", salary="50 zł/h", ocena="95% (mediana z 3, wstępna)",
                triaz="KANDYDAT", zrodlo="czujka:justjoin", lokalizacja="Gdańsk", work_mode="Zdalnie",
            ),
            _oferta(
                2002, "Z_Zeta Arch", "2026-11-09T10:00:00Z",
                firma="A_Alfa", salary="30 000 PLN", ocena="70% (mediana z 3, wstępna)",
                triaz="KANDYDAT", zrodlo="czujka:pracuj", lokalizacja="Warszawa", work_mode="Hybrydowo",
            ),
            _oferta(
                2003, "M_Dzienny Ops", "2026-11-07T10:00:00Z",
                firma="Z_Zeta", salary="1 000 zł/dzień", ocena="",
                triaz="DO_POTWIERDZENIA", zrodlo="czujka:euremotejobs", lokalizacja="Białystok", work_mode="",
            ),
            _oferta(
                2004, "M_Braki Oferta", "",
                firma="", salary="", ocena="",
                triaz="", zrodlo="czujka:linkedin", lokalizacja="", work_mode="",
            ),
            _oferta(
                2005, "M_Srednia Widelek", "2026-11-03T10:00:00Z",
                firma="C_Cel", salary="15 000 – 18 000 PLN", ocena="85% (mediana z 3, wstępna)",
                triaz="KANDYDAT", zrodlo="czujka:rocketjobs", lokalizacja="Kraków", work_mode="Zdalnie",
            ),
        ]
        pom_wypelniacze = [
            _oferta(
                4000 + i,
                f"Pom_Srodek {i:02d}",
                f"2026-11-04T10:{i:02d}:00Z",
                firma="M_PomFirma",
                salary="12 000 PLN",
                ocena="50% (mediana z 3, wstępna)",
                triaz="ODRZUC",
                zrodlo="czujka:nofluffjobs",
                lokalizacja="Łódź",
                work_mode="Zdalnie",
            )
            for i in range(50)
        ]
        pom_wyroznione = [
            _oferta(
                4101, "A_Pom Alfa", "2026-11-01T08:00:00Z",
                firma="A_Pom", salary="40 zł/h", ocena="10% (mediana z 3, wstępna)",
                triaz="ODRZUC", zrodlo="czujka:euremotejobs", lokalizacja="Bydgoszcz", work_mode="",
            ),
            _oferta(
                4102, "Z_Pom Zeta", "2026-11-09T08:00:00Z",
                firma="Z_Pom", salary="28 000 PLN", ocena="88% (mediana z 3, wstępna)",
                triaz="ODRZUC", zrodlo="czujka:rocketjobs", lokalizacja="Wrocław", work_mode="Zdalnie",
                status="ODRZUCONE 2026-11-09 (decyzja właściciela: strona, inna rola)",
            ),
            _oferta(
                4103, "M_Pom Braki", "",
                firma="", salary="", ocena="",
                triaz="ODRZUC", zrodlo="czujka:linkedin", lokalizacja="", work_mode="",
            ),
            _oferta(
                4104, "M_Pom Odrzucona", "2026-11-06T08:00:00Z",
                firma="C_Pom", salary="18 000 PLN", ocena="60% (mediana z 3, wstępna)",
                triaz="ODRZUC", zrodlo="czujka:pracuj", lokalizacja="Gdańsk", work_mode="Hybrydowo",
            ),
        ]
        m.wstaw(625, [*wypelniacze, *wyroznione, *pom_wypelniacze, *pom_wyroznione], zachowaj_id=True)
        m.zamknij()

        s = st.Stan(self.kon["sciezki.stan_db"])
        try:
            # Lista łączy magazyn z aplikacjami i ostatnim biegiem: czyścimy też te ze świata Bazy
            s.db.execute("DELETE FROM aplikacje")
            s.db.execute("DELETE FROM biegi")
            s.db.commit()
            _przejdz_stan(s, 625, 2001, st.CV_GOTOWE, "A_Alfa Dev", "B_Beta")
            _przejdz_stan(s, 625, 2002, st.ZATRZYMANA, "Z_Zeta Arch", "A_Alfa")
            _przejdz_stan(s, 625, 2003, st.CZEKA, "M_Dzienny Ops", "Z_Zeta")
            _przejdz_stan(s, 625, 4104, st.ODRZUCONA, "M_Pom Odrzucona", "C_Pom")
        finally:
            s.zamknij()

    def wszystkie_strony(self, bazowy_adres: str, ile_stron: int) -> tuple[list[str], list[list[str]]]:
        strony = []
        for nr in range(1, ile_stron + 1):
            lacznik = "&" if "?" in bazowy_adres else "?"
            adres = bazowy_adres if nr == 1 else f"{bazowy_adres}{lacznik}strona={nr}"
            strony.append(wiersze(self.html(adres)))
        return [t for s in strony for t in s], strony


class TestSortowanieWszystkieIPominiete(BazaSortu):
    def test_wszystkie_kolumny_wszystkie_oferty_cala_lista_i_strona_2(self):
        # 48 + 5 + 50 + 4 = 107 ofert -> 3 strony (50, 50, 7)
        sprawdzenia = {
            "ocena": {
                "malejaco": ("A_Alfa Dev", "M_Braki Oferta"),  # Pasuje 95% pierwsze; Bez oceny bez % na końcu
                "rosnaco": ("A_Pom Alfa", "M_Braki Oferta"),  # Odrzucona 10% pierwsze; Bez oceny bez % nadal na końcu
            },
            "stanowisko": {
                "rosnaco": ("A_Alfa Dev", "Z_Zeta Arch"),
                "malejaco": ("Z_Zeta Arch", "A_Alfa Dev"),
            },
            "firma": {
                "rosnaco": ("Z_Zeta Arch", "M_Braki Oferta"),  # A_Alfa pierwsze; puste firmy na końcu strony 3
                "malejaco": ("M_Dzienny Ops", "M_Braki Oferta"),  # Z_Zeta pierwsze; puste firmy nadal na końcu
            },
            "zrodlo": {
                "rosnaco": ("M_Dzienny Ops", "M_Srednia Widelek"),  # EU Remote Jobs pierwsze; RocketJobs (starsze) na końcu
                "malejaco": ("Z_Pom Zeta", "A_Pom Alfa"),  # RocketJobs (nowsze) pierwsze; EU Remote Jobs (starsze) na końcu
            },
            "miejsce": {
                "rosnaco": ("M_Dzienny Ops", "M_Braki Oferta"),  # Białystok pierwsze; puste miejsca na końcu
                "malejaco": ("Z_Pom Zeta", "M_Braki Oferta"),  # Wrocław pierwsze; puste miejsca nadal na końcu
            },
            "stawka": {
                # 30 000 > 28 000 > 1 000 zł/dzień (21 000) > 18 000 > 16 000 > 15 000 > 12 000 > 50 zł/h (8 400) > 40 zł/h (6 720) > brak
                "malejaco": ("Z_Zeta Arch", "M_Braki Oferta"),
                "rosnaco": ("A_Pom Alfa", "M_Braki Oferta"),
            },
            "stan": {
                "rosnaco": ("A_Alfa Dev", "Z_Zeta Arch"),  # „CV gotowe” pierwsze, „Zatrzymana” na końcu
                "malejaco": ("Z_Zeta Arch", "A_Alfa Dev"),
            },
            "data": {
                "malejaco": ("Z_Zeta Arch", "M_Braki Oferta"),  # 2026-11-09 10:00 pierwsze; brak daty na końcu
                "rosnaco": ("A_Pom Alfa", "M_Braki Oferta"),  # 2026-11-01 08:00 pierwsze; brak daty nadal na końcu
            },
        }
        for kolumna in KOLUMNY_OFERT:
            for kierunek in ("rosnaco", "malejaco"):
                with self.subTest(kolumna=kolumna, kierunek=kierunek):
                    cala, strony = self.wszystkie_strony(f"oferty?sort={kolumna}&kierunek={kierunek}", 3)
                    self.assertEqual([len(s) for s in strony], [50, 50, 7])
                    self.assertEqual(len(set(cala)), 107)
                    pierwszy, ostatni = sprawdzenia[kolumna][kierunek]
                    self.assertEqual(cala[0], pierwszy)
                    self.assertEqual(cala[-1], ostatni)
                    # Brak wartości dla kolumn z brakami musi trafiać na sam koniec ostatniej strony
                    if kolumna in ("firma", "miejsce", "stawka", "data"):
                        self.assertEqual(set(cala[-2:]), {"M_Braki Oferta", "M_Pom Braki"})

    def test_stawka_przelicza_godzinowa_i_dzienna_na_miesieczna(self):
        # Porównanie między 30 000 PLN, 1 000 zł/dzień (21 000), 15 000–18 000 PLN, 50 zł/h (8 400) i brakiem stawki
        cala_mal, _ = self.wszystkie_strony("oferty?sort=stawka&kierunek=malejaco", 3)
        pozycje_mal = [
            cala_mal.index(t)
            for t in ("Z_Zeta Arch", "M_Dzienny Ops", "M_Srednia Widelek", "A_Alfa Dev", "A_Pom Alfa", "M_Braki Oferta")
        ]
        self.assertEqual(pozycje_mal, sorted(pozycje_mal))

        cala_ros, _ = self.wszystkie_strony("oferty?sort=stawka&kierunek=rosnaco", 3)
        pozycje_ros = [
            cala_ros.index(t)
            for t in ("A_Pom Alfa", "A_Alfa Dev", "M_Srednia Widelek", "M_Dzienny Ops", "Z_Zeta Arch", "M_Braki Oferta")
        ]
        self.assertEqual(pozycje_ros, sorted(pozycje_ros))

    def test_wszystkie_kolumny_pominiete_cala_lista_i_strona_2(self):
        # Zakładka Pominięte: 50 wypełniaczy + „A_Pom Alfa” + „M_Pom Braki” = 52 oferty -> 2 strony (50, 2);
        # odrzucone przez człowieka („Z_Pom Zeta”, „M_Pom Odrzucona”) są w zakładce Odrzucone
        wyp = "Pom_Srodek"  # dowolny wypełniacz (wszystkie mają te same wartości poza tytułem i godziną)
        sprawdzenia = {
            "ocena": {"malejaco": (wyp, "M_Pom Braki"), "rosnaco": ("A_Pom Alfa", "M_Pom Braki")},
            "stanowisko": {"rosnaco": ("A_Pom Alfa", "Pom_Srodek 49"), "malejaco": ("Pom_Srodek 49", "A_Pom Alfa")},
            "firma": {"rosnaco": ("A_Pom Alfa", "M_Pom Braki"), "malejaco": (wyp, "M_Pom Braki")},
            # EU Remote Jobs < LinkedIn < No Fluff Jobs
            "zrodlo": {"rosnaco": ("A_Pom Alfa", wyp), "malejaco": (wyp, "A_Pom Alfa")},
            # Bydgoszcz < Łódź; puste miejsce zawsze na końcu
            "miejsce": {"rosnaco": ("A_Pom Alfa", "M_Pom Braki"), "malejaco": (wyp, "M_Pom Braki")},
            # 12 000 PLN > 40 zł/h (6 720) > brak stawki
            "stawka": {"malejaco": (wyp, "M_Pom Braki"), "rosnaco": ("A_Pom Alfa", "M_Pom Braki")},
            "data": {"malejaco": ("Pom_Srodek 49", "M_Pom Braki"), "rosnaco": ("A_Pom Alfa", "M_Pom Braki")},
        }
        for kolumna in KOLUMNY_OFERT:
            for kierunek in ("rosnaco", "malejaco"):
                with self.subTest(kolumna=kolumna, kierunek=kierunek):
                    cala, strony = self.wszystkie_strony(f"oferty?zakladka=pominieta&sort={kolumna}&kierunek={kierunek}", 2)
                    self.assertEqual([len(s) for s in strony], [50, 2])
                    self.assertEqual(len(set(cala)), 52)
                    if kolumna == "stan":
                        continue  # w Pominiętych wszystkie mają tę samą plakietkę; stan sprawdza tabela wszystkich ofert
                    pierwszy, ostatni = sprawdzenia[kolumna][kierunek]
                    self.assertTrue(cala[0].startswith(pierwszy), (cala[0], pierwszy))
                    self.assertTrue(cala[-1].startswith(ostatni), (cala[-1], ostatni))

    def test_zakladka_odrzucone_sortuje_sie_tak_samo(self):
        for kolumna, ros in (("data", ["M_Pom Odrzucona", "Z_Pom Zeta"]), ("stawka", ["M_Pom Odrzucona", "Z_Pom Zeta"])):
            with self.subTest(kolumna=kolumna):
                self.assertEqual(wiersze(self.html(f"oferty?zakladka=odrzucona&sort={kolumna}&kierunek=rosnaco")), ros)
                self.assertEqual(wiersze(self.html(f"oferty?zakladka=odrzucona&sort={kolumna}&kierunek=malejaco")), ros[::-1])

    def test_domyslnie_najnowsze_i_nieznany_sort_wraca_do_domyslnego(self):
        domyslna, _ = self.wszystkie_strony("oferty", 3)
        jawna, _ = self.wszystkie_strony("oferty?sort=data&kierunek=malejaco", 3)
        bzdura, _ = self.wszystkie_strony("oferty?sort=bzdura&kierunek=bokiem", 3)
        self.assertEqual(domyslna, jawna)
        self.assertEqual(domyslna, bzdura)
        self.assertEqual(domyslna[0], "Z_Zeta Arch")
        self.assertIn("Najnowsze na górze.", self.html("oferty"))

    def test_html_kazdy_sortowalny_naglowek_jest_linkiem_ze_strzalka_bez_akcji(self):
        for baza_url in ("oferty", "oferty?zakladka=pominieta"):
            with self.subTest(baza_url=baza_url):
                html = self.html(baza_url)
                glowa = re.search(r"<thead>(.*?)</thead>", html, re.S).group(1)
                # Sześć kolumn makiety ma jawne parametry sortowania.
                for kol in (k for k in KOLUMNY_OFERT if k not in ("firma", "zrodlo")):
                    self.assertRegex(
                        glowa,
                        rf'<a class="cv-sort" href="[^"]*sort={kol}&amp;kierunek=(?:rosnaco|malejaco)" data-sort="{kol}"',
                    )
                # Aktywny domyślnie to Znaleziona (data, malejaco) ze strzałką ↓ i aria-sort="descending"
                self.assertEqual(len(re.findall(r'class="cv-sort-strzalka"', glowa)), 6)
                self.assertRegex(
                    glowa,
                    r'<th aria-sort="descending"><a [^>]*sort=data&amp;kierunek=rosnaco[^>]*>Znaleziona <span class="cv-sort-strzalka" aria-hidden="true"><svg [^>]*width="14".*?points="18 13 12 19 6 13".*?</svg></span></a></th>',
                )
                # Kolumna Akcje nie ma odnośnika
                akcje_th = re.findall(r"<th[^>]*>.*?</th>", glowa, re.S)[-1]
                self.assertIn("Akcje", akcje_th)
                self.assertNotIn("<a ", akcje_th)

                # Po kliknięciu w Stawka: aktywna Stawka ze strzałką ↓ i linkiem do rosnaco; po drugim kliknięciu ↑ i malejaco
                lacznik = "&" if "?" in baza_url else "?"
                po_mal = re.search(r"<thead>(.*?)</thead>", self.html(f"{baza_url}{lacznik}sort=stawka&kierunek=malejaco"), re.S).group(1)
                self.assertRegex(
                    po_mal,
                    r'<th aria-sort="descending"><a [^>]*sort=stawka&amp;kierunek=rosnaco[^>]*>Stawka <span class="cv-sort-strzalka" aria-hidden="true"><svg [^>]*width="14".*?points="18 13 12 19 6 13".*?</svg></span></a></th>',
                )
                po_ros = re.search(r"<thead>(.*?)</thead>", self.html(f"{baza_url}{lacznik}sort=stawka&kierunek=rosnaco"), re.S).group(1)
                self.assertRegex(
                    po_ros,
                    r'<th aria-sort="ascending"><a [^>]*sort=stawka&amp;kierunek=malejaco[^>]*>Stawka <span class="cv-sort-strzalka" aria-hidden="true"><svg [^>]*width="14".*?points="6 11 12 5 18 11".*?</svg></span></a></th>',
                )

    def test_sort_zostaje_w_stronach_filtrach_szukaniu_i_wyczysc(self):
        html = self.html("oferty?sort=stawka&kierunek=rosnaco")
        self.assertIn('href="oferty?sort=stawka&amp;kierunek=rosnaco&amp;strona=2"', html)
        self.assertIn('href="oferty?zakladka=decyzja&amp;sort=stawka&amp;kierunek=rosnaco"', html)
        self.assertIn('<input type="hidden" name="sort" value="stawka">', html)
        self.assertIn('<input type="hidden" name="kierunek" value="rosnaco">', html)
        self.assertEqual(
            f.Filtry.z_zapytania({"sort": ["stawka"], "kierunek": ["rosnaco"]}, DZIS).adres(ocena_od="80"),
            "oferty?ocena_od=80&sort=stawka&kierunek=rosnaco",
        )
        self.assertFalse(f.Filtry.z_zapytania({"sort": ["stawka"]}, DZIS).aktywne)  # samo sortowanie to nie filtr
        z_filtrem = self.html("oferty?q=Alfa&sort=stawka&kierunek=rosnaco")
        self.assertRegex(z_filtrem, r'class="[^"]*\bcv-clear\b[^"]*" href="oferty\?sort=stawka&amp;kierunek=rosnaco"')


class TestSortowanieWyslane(Baza):
    """Sortowanie po każdym nagłówku na ekranie Wysłane (`/wyslane`)."""

    def setUp(self):
        self.uruchom()
        s = st.Stan(self.kon["sciezki.stan_db"])
        try:
            sv.Wysylki(s)  # tworzy tabele wysyłek
            s.db.execute("DELETE FROM wysylki")
            s.db.execute("DELETE FROM aplikacje")
            s.db.commit()
            dane = [
                (9901, "Alfa Backend", "B_Beta", st.WYSLANA, "2026-11-02T10:00:00Z", "Dziękujemy za zgłoszenie", ""),
                (9902, "Zeta Data", "A_Alfa", st.WYSLANA, "2026-11-08T10:00:00Z", "", ""),
                (9903, "Gamma AI", "Z_Zeta", st.WYSLANA_NIEPOTW, "2026-11-05T10:00:00Z", "", ""),
                (
                    9904, "Beta BrakFirmy", "", st.WYSLANA, "2026-11-04T10:00:00Z", "",
                    '{"potwierdzenie":{"cytat":"SMTP przyjął wiadomość 123"}}',
                ),
            ]
            for wid, tytul, firma, stan_doc, kiedy, potwierdzenie, dowod in dane:
                _przejdz_stan(s, 625, wid, stan_doc, tytul, firma)
                s.db.execute(
                    "INSERT INTO wysylki (tab, wiersz, tryb, system, zrodlo, zlecono, kliknieto, zakonczono, wynik, dowod, potwierdzenie) "
                    "VALUES (625, ?, 'wyslij', 'lever', 'test', ?, ?, ?, 'wyslane', ?, ?)",
                    (wid, kiedy, kiedy, kiedy, dowod, potwierdzenie),
                )
            s.db.commit()
        finally:
            s.zamknij()

    def _tytuly(self, adres: str) -> list[str]:
        html = self.html(adres)
        return re.findall(r'<a class="wyslane-role-link" href="oferta/[^"]+"[^>]*>([^<]+)</a>', html)

    def test_wszystkie_kolumny_wyslane_rosnaco_i_malejaco(self):
        # Domyślnie: ostatnio wysłane na górze
        self.assertEqual(
            self._tytuly("wyslane"),
            ["Zeta Data", "Gamma AI", "Beta BrakFirmy", "Alfa Backend"],
        )
        self.assertEqual(
            self._tytuly("wyslane?sort=data&kierunek=rosnaco"),
            ["Alfa Backend", "Beta BrakFirmy", "Gamma AI", "Zeta Data"],
        )
        self.assertEqual(
            self._tytuly("wyslane?sort=stanowisko&kierunek=rosnaco"),
            ["Alfa Backend", "Beta BrakFirmy", "Gamma AI", "Zeta Data"],
        )
        self.assertEqual(
            self._tytuly("wyslane?sort=stanowisko&kierunek=malejaco"),
            ["Zeta Data", "Gamma AI", "Beta BrakFirmy", "Alfa Backend"],
        )
        # Brak firmy (Beta BrakFirmy) zawsze na końcu w obu kierunkach
        self.assertEqual(
            self._tytuly("wyslane?sort=firma&kierunek=rosnaco"),
            ["Zeta Data", "Alfa Backend", "Gamma AI", "Beta BrakFirmy"],
        )
        self.assertEqual(
            self._tytuly("wyslane?sort=firma&kierunek=malejaco"),
            ["Gamma AI", "Alfa Backend", "Zeta Data", "Beta BrakFirmy"],
        )
        # Odpowiedź: Brak odpowiedzi < Firma potwierdziła odbiór. < Serwer poczty przyjął wiadomość. < Wysłane, ale nie mam potwierdzenia...
        self.assertEqual(
            self._tytuly("wyslane?sort=stan&kierunek=rosnaco"),
            ["Zeta Data", "Alfa Backend", "Beta BrakFirmy", "Gamma AI"],
        )
        self.assertEqual(
            self._tytuly("wyslane?sort=stan&kierunek=malejaco"),
            ["Gamma AI", "Beta BrakFirmy", "Alfa Backend", "Zeta Data"],
        )

    def test_wyslane_sortuje_caly_zbior_przed_podzialem_na_strony(self):
        s = st.Stan(self.kon["sciezki.stan_db"])
        try:
            for i in range(50):
                _przejdz_stan(s, 625, 10000 + i, st.WYSLANA, f"Oferta {i:02d}", "M_Srodek")
        finally:
            s.zamknij()

        for kolumna in KOLUMNY_WYSLANYCH:
            for kierunek in ("rosnaco", "malejaco"):
                with self.subTest(kolumna=kolumna, kierunek=kierunek):
                    adres = f"wyslane?sort={kolumna}&kierunek={kierunek}"
                    pierwsza = self._tytuly(adres)
                    druga = self._tytuly(f"{adres}&strona=2")
                    self.assertEqual((len(pierwsza), len(druga)), (50, 4))
                    self.assertEqual(len(set(pierwsza + druga)), 54)
                    if kolumna == "stanowisko":
                        alfabetycznie = sorted(pierwsza + druga, reverse=kierunek == "malejaco")
                        self.assertEqual(pierwsza + druga, alfabetycznie)

        adres = "wyslane?sort=firma&kierunek=rosnaco"
        self.assertIn(f'href="{adres.replace("&", "&amp;")}&amp;strona=2"', self.html(adres))
        druga = self.html(f"{adres}&strona=2")
        self.assertIn("Beta BrakFirmy", self._tytuly(f"{adres}&strona=2"))
        self.assertIn(f"?wroc={quote(f'{adres}&strona=2', safe='')}", druga)

    def test_html_naglowki_wyslane_strzalka_i_zachowanie_w_filtrach_i_powrocie(self):
        html = self.html("wyslane")
        glowa = re.search(r'<tr class="wyslane-glowa"[^>]*>(.*?)</tr>', html, re.S).group(1)
        for kol in KOLUMNY_WYSLANYCH:
            self.assertRegex(
                glowa,
                rf'<a class="cv-sort[^"]*" href="wyslane\?sort={kol}&amp;kierunek=(?:rosnaco|malejaco)" data-sort="{kol}"',
            )
        self.assertEqual(len(re.findall(r'class="cv-sort-strzalka"', glowa)), 1)
        self.assertRegex(glowa, r'aria-sort="descending"[^>]*>.*?Wysłane <span class="cv-sort-strzalka" aria-hidden="true">↓</span>')
        # Kolumna akcji na końcu nagłówka jest niesortowalna (bez linku sortowania)
        ostatni_th = re.findall(r"<th[^>]*>.*?</th>", glowa, re.S)[-1]
        self.assertIn("Akcje", ostatni_th)
        self.assertNotIn("data-sort=", ostatni_th)

        posortowane = self.html("wyslane?stan=czeka&sort=firma&kierunek=rosnaco")
        self.assertIn('href="wyslane?sort=firma&amp;kierunek=rosnaco"', posortowane)  # filtr „Wszystkie” zachowuje sort
        self.assertIn('href="wyslane?stan=rozmowa&amp;sort=firma&amp;kierunek=rosnaco"', posortowane)
        # Link do oferty niesie adres powrotu z filtrem i sortowaniem
        oczekiwany_wroc = quote("wyslane?stan=czeka&sort=firma&kierunek=rosnaco", safe="")
        self.assertIn(f"?wroc={oczekiwany_wroc}", posortowane)


class TestSortowanieZaleglosci(SwiatDzis):
    def test_sortowanie_zaleglosci_zachowuje_filtr_i_adres_powrotu(self):
        dzis = self.html("")
        self.assertIn('href="oferty?zalegle=1"', dzis)
        lista = self.html("oferty?zalegle=1")
        self.assertIn("PPC Marketing Specialist", lista)
        self.assertNotIn("System Analyst – AI", lista)
        self.assertIn("zalegle=1&amp;sort=stawka", lista)
        posortowane = self.html("oferty?zalegle=1&sort=stawka&kierunek=rosnaco")
        wroc = quote("oferty?zalegle=1&sort=stawka&kierunek=rosnaco", safe="")
        self.assertIn(f'href="oferta/625/10?wroc={wroc}"', posortowane)


class TestPowrotAdres(unittest.TestCase):
    def test_tylko_wewnetrzne_sciezki_panelu(self):
        for dobry in ("oferty", "oferty?zakladka=do-decyzji&ocena=80", "wyslane?stan=czeka", "./", "./?zrodlo=pracuj"):
            self.assertEqual(powrot.bezpieczny(dobry), dobry, dobry)
        for zly in (
            "https://zly.example.test/oferty", "//zly.example.test/oferty", "/oferty", "\\\\zly.example.test",
            "javascript:alert(1)", "oferty/../ustawienia", "ustawienia", "oferta/625/900", "oferty\n?x=1",
            "oferty?" + "x" * 3000, "", None,
        ):
            self.assertEqual(powrot.bezpieczny(zly), "", zly)

    def test_napis_wedlug_ekranu(self):
        self.assertEqual(powrot.napis("oferty?zakladka=decyzja"), "Wszystkie oferty")
        self.assertEqual(powrot.napis("wyslane"), "Wysłane")
        self.assertEqual(powrot.napis("./?zrodlo=pracuj"), "Dziś")
        self.assertEqual(powrot.napis(""), "Wszystkie oferty")


class TestPowrotZOferty(Baza):
    def _link(self, html: str) -> tuple:
        m = re.search(r'<a class="cv-back" href="([^"]*)">(.*?)</a>', html, re.S)
        self.assertIsNotNone(m)
        return m.group(1), tekst(m.group(2))

    def test_link_powrotu_prowadzi_do_adresu_listy(self):
        adres = "oferty?zakladka=do-decyzji&ocena=80"
        html = self.html(f"oferta/625/902?wroc={quote(adres, safe='')}")
        self.assertEqual(self._link(html), ("oferty?zakladka=do-decyzji&amp;ocena=80", "Wróć do ofert"))

    def test_adres_powrotu_wlacza_zakladke_do_decyzji_i_prog(self):
        html = self.html("oferty?zakladka=do-decyzji&ocena=80")
        self.assertEqual(wiersze(html), wiersze(self.html("oferty?zakladka=decyzja&ocena_od=80")))
        filtry = f.Filtry.z_zapytania({"zakladka": ["do-decyzji"], "ocena": ["80"]}, DZIS)
        self.assertEqual((filtry.zakladka, filtry.ocena_od), ("decyzja", "80"))

    def test_adres_zewnetrzny_jest_ignorowany(self):
        for zly in ("https://zly.example.test/", "//zly.example.test/oferty", "/inny-token/oferty", "javascript:alert(1)"):
            html = self.html(f"oferta/625/902?wroc={quote(zly, safe='')}")
            self.assertEqual(self._link(html), ("oferty", "Wróć do ofert"), zly)
            self.assertNotIn("zly.example.test", html)

    def test_bez_parametru_wszystkie_oferty(self):
        self.assertEqual(self._link(self.html("oferta/625/902")), ("oferty", "Wróć do ofert"))

    def test_napis_dzis_i_wyslane(self):
        self.assertEqual(self._link(self.html("oferta/625/902?wroc=wyslane%3Fstan%3Dczeka")), ("wyslane?stan=czeka", "Wróć do ofert"))
        self.assertEqual(self._link(self.html("oferta/625/902?wroc=.%2F%3Fzrodlo%3Dlinkedin")), ("./?zrodlo=linkedin", "Wróć do ofert"))

    def test_wiersz_listy_niesie_biezacy_adres_z_sortowaniem(self):
        html = self.html("oferty?q=Delta&zakladka=decyzja&sort=stawka&kierunek=malejaco")
        w = wiersz_oferty(html, "AI Specialist")
        oczekiwany = "oferta/625/902?wroc=" + quote("oferty?q=Delta&zakladka=decyzja&sort=stawka&kierunek=malejaco", safe="")
        self.assertIn(f'href="{oczekiwany}"', w)
        self.assertEqual(
            self._link(self.html(oczekiwany))[0],
            "oferty?q=Delta&amp;zakladka=decyzja&amp;sort=stawka&amp;kierunek=malejaco",
        )

    def test_wyslane_i_dzis_podaja_swoj_adres(self):
        wyslane = self.html("wyslane")
        for href in re.findall(r'<a class="wyslane-role-link" href="([^"]+)"', wyslane):
            self.assertRegex(href, r"^oferta/\d+/\d+\?wroc=wyslane$")
        dzis = self.html("")
        tytuly = re.findall(r'<h2 class="cv-dzis-detail-title"><a href="([^"]+)"', dzis)
        for href in tytuly:
            self.assertRegex(href, r"^oferta/\d+/\d+\?wroc=\.%2F")


class TestZrodla(Baza):
    def test_wylaczenie_ostatniego_zrodla_nie_wlacza_wszystkich(self):
        wszystkie = ["euremotejobs", "linkedin", "pracuj"]
        fl = f.Filtry.z_zapytania({"portal": ["pracuj"]}, DZIS)
        wl, adres = fl.przelacz_portal("pracuj", wszystkie)
        self.assertTrue(wl)
        self.assertEqual(adres, "oferty?zrodla=zadne")
        html = self.html(adres)
        self.assertEqual(wiersze(html), [])
        self.assertNotIn('aria-pressed="true"', html)
        # wszystkie chipy źródeł zostają na ekranie, każdy wyłączony
        ile_zrodel = len(re.findall(r'aria-pressed="false"', self.html("oferty")))
        self.assertGreaterEqual(ile_zrodel, 3)
        self.assertEqual(len(re.findall(r'aria-pressed="false"', html)), ile_zrodel)
        self.assertIn("Wszystkie źródła są wyłączone. Włącz przynajmniej jedno, żeby zobaczyć oferty.", html)

    def test_z_pustego_wyboru_klik_wlacza_jedno_zrodlo(self):
        fl = f.Filtry.z_zapytania({"zrodla": ["zadne"]}, DZIS)
        self.assertTrue(fl.aktywne)
        self.assertFalse(fl.pasuje({"portal": "pracuj", "tytul": "X", "firma": "Y"}))
        self.assertEqual(fl.przelacz_portal("pracuj", ["linkedin", "pracuj"]), (False, "oferty?portal=pracuj"))
        self.assertFalse(f.Filtry.z_zapytania({"zrodla": ["zadne"], "portal": ["pracuj"]}, DZIS).bez_zrodel)

    def test_chipy_zrodel_zachowuja_wyszukiwanie(self):
        html = self.html("oferty?q=AI")
        for klucz in ("pracuj", "linkedin", "euremotejobs"):
            self.assertIn(f'href="oferty?q=AI&amp;portal={klucz}" class="facet-chip"', html)
        self.assertNotIn("tylko to</a>", html)
        jedno = self.html("oferty?q=AI&portal=pracuj")
        self.assertRegex(jedno, r'<a href="oferty\?q=AI" class="facet-chip active" aria-pressed="true"')

    def test_wskaznik_ladowania_i_blokada_klikniec(self):
        html = self.html("oferty")
        self.assertRegex(html, r'<div class="cv-laduje-napis" role="status"[^>]*>.*?Odświeżam listę…</div>')
        skrypt = (Path(pomoc.__file__).resolve().parents[2] / "automat" / "panel_odswiez.js").read_text(encoding="utf-8")
        self.assertIn("cv-laduje", skrypt)
        self.assertRegex(skrypt, r"if \(trwaGet\) \{\s+return;")
        self.assertIn('"#wszystkie thead a"', skrypt)
        self.assertIn('".wyslane-glowa a"', skrypt)


class TestTabelaAkcje(Baza):
    def test_bez_ikony_oka_tytul_jest_linkiem(self):
        html = self.html("oferty?q=Delta")
        w = wiersz_oferty(html, "AI Specialist")
        self.assertNotIn("Otwórz ofertę", w)
        self.assertNotIn(ikony.SCIEZKI["eye"], w)
        self.assertRegex(w, r'<a class="tytul" href="oferta/625/902\?wroc=[^"]+">AI Specialist</a>')

    def test_pisz_cv_ma_napis(self):
        w = wiersz_oferty(self.html("oferty?q=Delta"), "AI Specialist")
        przycisk = re.search(r'name="akcja" value="napisz">.*?<button[^>]*>(.*?)</button>', w, re.S)
        self.assertIsNotNone(przycisk)
        self.assertEqual(tekst(przycisk.group(1)), "Pisz CV")
        self.assertNotIn("btn-icon", re.search(r'value="napisz">.*?(<button[^>]*>)', w, re.S).group(1))


class TestPustaLista(Baza):
    def test_sprzeczne_filtry_mowia_ktore_sie_wykluczaja(self):
        html = self.html("oferty?ocena_od=90&ocena=bez-oceny")
        self.assertEqual(wiersze(html), [])
        self.assertIn("Filtry „Ocena od: 90+” i „Ocena automatu: Bez oceny” wykluczają się", tekst(html))
        self.assertIn("Wyłącz jeden z nich.", tekst(html))

    def test_pusta_zakladka_bez_filtrow_nie_mowi_o_filtrach(self):
        html = self.html("oferty?zakladka=pytania")
        self.assertEqual(wiersze(html), [])
        karta = re.search(r'<section class="table-card" id="wszystkie"[^>]*>(.*?)<div class="table-footer', html, re.S).group(1)
        self.assertIn("W zakładce „Czeka na Twoje odpowiedzi” nie ma teraz żadnej oferty.", tekst(karta))
        self.assertNotIn("filtr", tekst(karta).lower())

    def test_pusta_lista_z_filtrem_wymienia_wlaczone_filtry(self):
        html = self.html("oferty?zakladka=zatrzymane&q=nieistniejace&ocena_od=80")
        karta = tekst(re.search(r'<section class="table-card" id="wszystkie"[^>]*>(.*?)<div class="table-footer', html, re.S).group(1))
        self.assertEqual(
            karta,
            "W zakładce „Zatrzymane” żadna oferta nie pasuje do włączonych filtrów: szukanie „nieistniejace”, ocena od 80+.",
        )
        bez_zakladki = self.html("oferty?q=nieistniejace")
        self.assertIn("Żadna oferta nie pasuje do włączonych filtrów: szukanie „nieistniejace”.", tekst(bez_zakladki))


if __name__ == "__main__":
    unittest.main()
