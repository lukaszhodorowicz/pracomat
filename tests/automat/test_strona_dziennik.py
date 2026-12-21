"""Testy ekranu `/dziennik` (Automat: praca automatu i koszty) — nowy wygląd z makiety automat.html oraz wszystkie funkcje."""

import datetime
import http.client
import os
import re
import shutil
import tempfile
import threading
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pomoc
import pomoc_panel
from automat import cykl, dziennik, kurs_nbp, serwer_strony, strona_cykl, strona_dziennik
from automat import stan as st
from automat.stan_wysylki import Wysylki
from automat.strona_widok import Widok
from pomoc_serwer import AtrapaMagazynu

DZIS = datetime.date(2026, 11, 8)
ZN = "znacznik-testowy"
TOKEN = "tajny-token-strony-testowy-01"


def _portal(nazwa: str, **kw) -> dict:
    return {
        "portal": nazwa,
        "tabela": 625,
        "pobrane": 10,
        "po_filtrach": 5,
        "nowe": 3,
        "zapytania": 4,
        "bledy_http": 0,
        "blokady": 0,
        "przerwany": 0,
        "wstrzymany": 0,
        "bledy": [],
        "odrzucone": {},
        **kw,
    }


def _wiersz_portalu(html: str, nazwa_portalu: str) -> str:
    sekcja = re.search(r'<section[^>]*id="portale"[^>]*>(.*?)</section>', html, re.S)
    if not sekcja:
        raise AssertionError("Nie znaleziono sekcji tabeli portali #portale")
    wiersze = re.findall(r"<tr\b[^>]*>.*?</tr>", sekcja.group(1), re.S)
    for w in wiersze:
        if nazwa_portalu in w:
            return w
    raise AssertionError(f"Nie znaleziono wiersza dla portalu {nazwa_portalu!r}")


class TestStronaDziennik(unittest.TestCase):
    def setUp(self):
        nbp = patch.object(kurs_nbp, "_pobierz", return_value=(Decimal("4.25"), "2026-12-07"))
        self.pobierz_kurs = nbp.start()
        self.addCleanup(nbp.stop)
        self.kat = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.kat, True)
        self.kon = pomoc.kon(2)
        self.kon.dane["sciezki"]["stan_db"] = str(self.kat / "stan.db")
        self.kon.dane["sciezki"]["wyniki"] = str(self.kat / "wyniki")
        self.s = st.Stan(self.kat / "stan.db", 2)
        self.addCleanup(self.s.zamknij)
        self.s.db.executescript(dziennik.SCHEMAT)

    def widok(self, okno: str = "dzis") -> Widok:
        return Widok(self.kon, self.s, ZN, dzis=DZIS, okno=okno)

    def test_portal_z_zerem_pobranych_w_trzech_biegach_ma_stan_nic_nie_daje_i_trafia_do_uwag(
        self,
    ):
        for i in range(3):
            czas = f"2026-11-08T0{8 + i}:00:00+01:00"
            dziennik.zapisz_portale(
                self.s.db,
                czas,
                czas,
                [
                    _portal("remoteok", pobrane=0, po_filtrach=0, nowe=0, zapytania=2),
                    _portal("pracuj", pobrane=15, po_filtrach=8, nowe=4, zapytania=3),
                ],
            )
        h = strona_dziennik.strona_dziennik(self.widok())

        self.assertIn("1 do uwagi", h)
        self.assertIn("1 / 2", h)

        w_remote = _wiersz_portalu(h, "RemoteOK")
        self.assertIn("row-warn", w_remote)
        self.assertIn("static-badge amber", w_remote)
        self.assertIn("Nic nie daje", w_remote)
        self.assertIn("od 3 szukań nic nie daje", w_remote)

        w_pracuj = _wiersz_portalu(h, "Pracuj.pl")
        self.assertNotIn("row-warn", w_pracuj)
        self.assertIn("static-badge green", w_pracuj)
        self.assertIn("Działa", w_pracuj)

    def test_portal_z_samymi_bledami_http_w_trzech_biegach_trafia_do_uwag(self):
        for i in range(4):
            czas = f"2026-11-08T0{8 + i}:00:00+01:00"
            dziennik.zapisz_portale(
                self.s.db,
                czas,
                czas,
                [_portal("jobicy", pobrane=5, po_filtrach=2, nowe=1, zapytania=2, bledy_http=2)],
            )
        self.assertEqual(dziennik.ile_zlych_biegow(self.s.db, "jobicy"), 4)
        h = strona_dziennik.strona_dziennik(self.widok())
        w_jobicy = _wiersz_portalu(h, "Jobicy")
        self.assertIn("row-warn", w_jobicy)
        self.assertIn("od 4 szukań nic nie daje", w_jobicy)
        self.assertIn("static-badge amber", w_jobicy)

    def test_dwa_puste_biegi_bez_alarmu_trzech_biegow_a_czesciowe_bledy_daja_uwage(self):
        for i in range(2):
            czas = f"2026-11-08T0{8 + i}:00:00+01:00"
            dziennik.zapisz_portale(
                self.s.db,
                czas,
                czas,
                [
                    _portal("himalayas", pobrane=0, po_filtrach=0, nowe=0, zapytania=2),
                    _portal(
                        "nofluffjobs",
                        pobrane=20,
                        po_filtrach=10,
                        nowe=5,
                        zapytania=4,
                        bledy_http=1,
                        bledy=["503 NoFluffJobs"],
                        odrzucone={"za stare": 6, "ban": 2, "WYKL_TYTUL": 1},
                    ),
                    _portal("linkedin", pobrane=100, po_filtrach=40, nowe=12, zapytania=10),
                ],
            )
        h = strona_dziennik.strona_dziennik(self.widok())
        self.assertNotIn("od 2 szukań nic nie daje", h)
        self.assertNotIn("od 3 szukań nic nie daje", h)

        w_nfj = _wiersz_portalu(h, "No Fluff Jobs")
        self.assertIn("row-warn", w_nfj)
        self.assertIn("static-badge amber", w_nfj)
        self.assertIn("Błędy HTTP", w_nfj)
        self.assertIn("2 błędy", w_nfj)
        self.assertIn("503 NoFluffJobs", w_nfj)
        self.assertIn("za stare (12)", w_nfj)
        self.assertIn("zakazane słowa w tytule (4), wykluczony tytuł (2)", w_nfj)
        self.assertNotIn("WYKL_TYTUL", w_nfj)
        self.assertNotIn("<details", w_nfj)

        w_lin = _wiersz_portalu(h, "LinkedIn")
        self.assertIn("static-badge green", w_lin)
        self.assertIn("Działa", w_lin)
        self.assertIn("200", w_lin)
        self.assertIn("mini-bar-fill", w_lin)
        self.assertRegex(w_lin, r'class="portal-name tip-inline"[^>]*data-tooltip="[^"]*Ostatnie pobranie: [^"]*"[^>]*>LinkedIn')

    def test_naglowek_pokazuje_czas_i_wynik_ostatniego_szukania(self):
        h_pusto = strona_dziennik.strona_dziennik(self.widok())
        self.assertIn("Brak wykonanych cykli", h_pusto)
        self.assertIn("Automat nie wykonał jeszcze żadnego cyklu", h_pusto)

        cykl_id = "2026-11-08T15:06:00+01:00"
        dziennik.zapisz_krok(
            self.s.db,
            {"cykl": cykl_id, "czas": "2026-11-08T15:12:00+01:00", "krok": "czujka", "status": "ok", "uwagi": "nowych ofert: 12"},
        )
        dziennik.zapisz_krok(
            self.s.db,
            {"cykl": cykl_id, "czas": "2026-11-08T15:58:00+01:00", "krok": "koniec", "status": "ok"},
        )
        h_ok = strona_dziennik.strona_dziennik(self.widok())
        self.assertIn("dziś, 15:58", h_ok)
        self.assertIn("bez błędu", h_ok)

        cykl_blad = "2026-11-08T16:10:00+01:00"
        dziennik.zapisz_krok(
            self.s.db,
            {"cykl": cykl_blad, "czas": "2026-11-08T16:15:00+01:00", "krok": "odsiew", "status": "blad", "uwagi": "limit"},
        )
        dziennik.zapisz_krok(
            self.s.db,
            {"cykl": cykl_blad, "czas": "2026-11-08T16:15:00+01:00", "krok": "koniec", "status": "blad"},
        )
        h_blad = strona_dziennik.strona_dziennik(self.widok())
        self.assertIn("Błędy: 1", h_blad)
        self.assertNotIn("Zakończenie szukania: błąd", h_blad)
        self.assertIn("dziś, 16:15", h_blad)
        self.assertIn("z błędem", h_blad)

    def test_uklad_automatu_i_piec_najnowszych_cykli(self):
        for godzina in range(6):
            czas = f"2026-11-08T{godzina:02}:00:00+01:00"
            dziennik.zapisz_krok(self.s.db, {
                "cykl": czas, "czas": czas, "krok": "czujka", "status": "ostrzezenie",
            })
        h = strona_dziennik.strona_dziennik(self.widok())
        pasek = re.search(r'<header class="cv-topbar\b.*?</header>', h, re.S).group()
        self.assertIn("Praca automatu i koszty", pasek)
        self.assertIn("Ostatni cykl:", pasek)
        self.assertEqual(h.count('id="cv-cykl"'), 1)
        self.assertLess(pasek.index("Ostatni cykl:"), pasek.index('aria-label="Okres"'))
        self.assertLess(pasek.index('aria-label="Okres"'), pasek.index("cv-asystent-btn"))
        self.assertEqual(len(re.findall(r'<article class="cycle-row', h)), 5)
        self.assertIn('class="step-chip warn"', h)
        self.assertIn('class="bottom-grid"', h)
        self.assertNotIn('<details class="cv-card cv-dziennik-karta"', h)

    def test_przelacznik_okresu_bez_select_i_filtrowanie_okien(self):
        dziennik.zapisz_portale(
            self.s.db,
            "2026-11-08T08:00:00+01:00",
            "2026-11-08T08:00:00+01:00",
            [_portal("pracuj", pobrane=10, po_filtrach=4, nowe=2)],
        )
        dziennik.zapisz_portale(
            self.s.db,
            "2026-11-04T08:00:00+01:00",
            "2026-11-04T08:00:00+01:00",
            [_portal("pracuj", pobrane=40, po_filtrach=16, nowe=9)],
        )
        h_dzis = strona_dziennik.strona_dziennik(self.widok("dzis"))
        self.assertNotIn("<select", h_dzis)
        self.assertIn('class="segmented-control', h_dzis)
        self.assertRegex(
            h_dzis,
            r'<a class="seg-btn active"[^>]*href="dziennik\?okno=dzis"[^>]*aria-current="page"[^>]*>Dziś</a>',
        )
        self.assertIn(">10<", _wiersz_portalu(h_dzis, "Pracuj.pl"))

        h_7 = strona_dziennik.strona_dziennik(self.widok("7"))
        self.assertRegex(
            h_7,
            r'<a class="seg-btn active"[^>]*href="dziennik\?okno=7"[^>]*aria-current="page"[^>]*>7 dni</a>',
        )
        self.assertIn(">50<", _wiersz_portalu(h_7, "Pracuj.pl"))

    def test_karty_kpi_lejek_portali_koszty_modeli_i_historia_z_5_krokami(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kon, s, _ = pomoc_panel.swiat(Path(t.name), dzis=DZIS)
        self.addCleanup(s.zamknij)
        s.db.execute(
            "INSERT INTO kroki (tab, wiersz, bieg, krok, model, poczatek, koniec, we, we_cache_odczyt, we_cache_zapis, wy, usd, wynik) "
            "VALUES (625, 101, 'b1', 'cv', 'claude-sonnet-4-5', '2026-11-08T10:00:00+01:00', '2026-11-08T10:01:00+01:00', 4000, 12000, 1000, 1500, 0.25, 'ok')"
        )
        s.db.execute(
            "INSERT INTO kroki (tab, wiersz, bieg, krok, model, poczatek, koniec, we, we_cache_odczyt, we_cache_zapis, wy, usd, wynik) "
            "VALUES (0, 0, 'b1', 'baza_wyciag', 'claude-haiku-4-5', '2026-11-08T10:02:00+01:00', '2026-11-08T10:02:30+01:00', 1000, 3000, 0, 400, 0.05, 'ok')"
        )
        s.db.execute(
            "UPDATE cykle SET usd = 0.12 WHERE krok = 'odsiew' AND id = (SELECT MAX(id) FROM cykle WHERE krok = 'odsiew')"
        )
        s.db.commit()

        h = strona_dziennik.strona_dziennik(Widok(kon, s, ZN, dzis=DZIS))

        # Brak paska podglądu stanów z makiety
        self.assertNotIn("Podgląd stanów", h)
        self.assertNotIn("proto-bar", h)

        # 4 karty KPI
        kpi_cards = re.findall(r'<article class="kpi-card\b', h)
        self.assertEqual(len(kpi_cards), 4)
        self.assertIn("Koszt AI (Dziś)", h)
        self.assertIn("$0.42", h)
        self.assertIn("$0.42 łącznie", h)
        self.assertIn('<div class="kpi-value">1,79 zł</div>', h)
        for kwota in ("0,51", "1,06", "0,21"):
            self.assertIn(f'<span class="kpi-breakdown-val">{kwota} zł</span>', h)
        self.assertIn("~0,01 zł ($0.00)", h)
        self.assertIn("z 2026-12-07: 4,25 zł/USD", h)
        self.pobierz_kurs.assert_called_once_with()
        self.assertIn("Zaoszczędzono", h)
        self.assertIn("$0.00", h)  # 3000 trafień Haiku to $0.0027 przed zaokrągleniem
        self.assertNotIn(">Zapis do cache<", h)
        self.assertIn("0 błędów krytycznych", h)
        self.assertIn("Pamięć podręczna (cache)", h)
        self.assertIn("71%", h)  # (12000+3000) / (4000+12000+1000+1000+3000) = 15000 / 21000 = 71%
        self.assertIn("Zdrowie portali", h)
        self.assertIn("Cykle i wysyłki", h)

        # Tabela portali z lejkiem
        self.assertIn("Zdrowie i skuteczność portali", h)
        for kol in ("Portal", "Status", "Pobrane", "Po filtrach", "Nowe", "Odrzucone w czujce", "Powody odrzuceń i uwagi"):
            self.assertIn(kol, h)

        # Koszty według etapu i modelu (odsiew bez modelu, liczby wywołań i % cache)
        self.assertIn("Koszty według etapu i modelu", h)
        self.assertIn("claude-sonnet-4-5", h)
        self.assertIn("claude-haiku-4-5", h)
        self.assertIn("Pisanie CV", h)
        m_odsiew = re.search(r"<tr><td><span[^>]*>Odsiew ofert</span></td>.*?</tr>", h, re.S)
        self.assertIsNotNone(m_odsiew)
        self.assertIn('<td class="num"><span class="num-muted">—</span></td>', m_odsiew.group(0))
        self.assertIn('mini-bar-track mini-bar-sm', m_odsiew.group(0))
        self.assertRegex(m_odsiew.group(0), r'class="num-strong tip-inline"[^>]*data-tooltip="[^"]*0,51 zł[^"]*"[^>]*>\$0\.12')
        m_stopka = re.search(r"<tfoot><tr><td>Razem \(Dziś\)</td>.*?</tr></tfoot>", h, re.S)
        self.assertIsNotNone(m_stopka)
        self.assertIn('<td class="num">2</td>', m_stopka.group(0))
        self.assertRegex(m_stopka.group(0), r'class="num-strong tip-inline"[^>]*data-tooltip="[^"]*1,79 zł[^"]*"[^>]*>\$0\.42')

        tabela_kosztow = h.split('id="koszty-etapy"', 1)[1].split("</section>", 1)[0]
        self.assertEqual(re.findall(r"<th[^>]*>([^<]+)</th>", tabela_kosztow),
                         ["Etap", "Wywołania", "Cache", "Koszt (USD)"])
        self.assertEqual(re.findall(r'class="stage-name tip-inline"[^>]*>([^<]+)', tabela_kosztow), [
            "Odsiew ofert", "Wybór i ocena dopasowania", "Pisanie CV",
            "Kontrola jakości CV", "Baza faktów", "Asystent", "Koszyki umiejętności",
        ])
        self.assertIn('data-tooltip="Model: claude-sonnet-4-5.', tabela_kosztow)

        # Historia pracy z 3 zakładkami i 5 krótkimi nazwami kroków cyklu
        self.assertIn("Historia pracy", h)
        for zak in ("Cykle szukania", "Kroki modeli", "Ostatnie wysyłki"):
            self.assertIn(zak, h)
        self.assertIn("step-markers", h)
        self.assertRegex(h, r'class="cv-btn-outline cv-asystent-btn"[^>]*>\s*<svg[^>]*width="16"')
        self.assertRegex(h, r'class="step-chip ok"[^>]*><svg[^>]*stroke-width="3"')
        self.assertRegex(h, r'class="step-chip skip"[^>]*><svg[^>]*stroke-width="2\.6"')
        for krok_krotki in ("Czujka", "Odsiew", "Wybór", "Pisanie CV", "Odświeżenie"):
            self.assertIn(f'<span class="step-chip-label">{krok_krotki}</span>', h)
        self.assertRegex(h, r"Cykl #\d+")
        self.assertIn("42 nowe · 0 CV", h)
        self.assertIn("oferta/625/103", h)

    def test_podsumowanie_cyklu_liczy_wyniki_potoku_i_uwagi_portali(self):
        czas = "2026-11-08T10:00:00+01:00"
        for krok, minuta in (("czujka", 1), ("wybor", 2), ("potok", 4)):
            dziennik.zapisz_krok(self.s.db, {
                "cykl": czas, "czas": f"2026-11-08T10:0{minuta}:00+01:00",
                "krok": krok, "status": "ok", "uwagi": "nowych ofert: 2" if krok == "czujka" else "",
            })
        dziennik.zapisz_portale(self.s.db, czas, czas, [
            _portal("pracuj", nowe=8, bledy_http=1, bledy=["HTTP 429"]),
            _portal("linkedin", bledy_http=1), _portal("jobicy", przerwany=1),
        ])
        self.s.db.executemany(
            "INSERT INTO decyzje (czas, tab, wiersz, akcja, do_stanu, zrodlo) "
            "VALUES (?, 625, ?, 'przejscie', ?, 'automat')",
            [(f"2026-11-08T09:0{minuta}:00+00:00", wiersz, st.CV_GOTOWE)
             for minuta, wiersz in ((3, 10), (3, 10), (5, 11))],
        )
        html = strona_dziennik.strona_dziennik(self.widok())
        self.assertIn("2 nowe · 1 CV · 3 uwagi portali", html)
        self.assertEqual(html.count('class="kpi-issue-item"'), 2)
        self.assertIn('class="kpi-issue-reason">HTTP 429', html)
        self.assertRegex(html, r'class="kpi-issue-more"[^>]*>\+ 1</a>')

    def test_cache_odsiewu_i_bazy_faktow_z_krokow(self):
        czas = "2026-11-08T10:00:00+01:00"
        self.s.db.executemany(
            "INSERT INTO kroki (tab, wiersz, bieg, krok, model, poczatek, koniec, "
            "we, we_cache_odczyt, wynik) VALUES (0, 0, 'b1', ?, '', ?, ?, ?, ?, 'ok')",
            [(krok, czas, czas, 100 - odczyt, odczyt)
             for krok, odczyt in (("odsiew_agent", 74), ("baza_wyciag", 52))],
        )
        html = strona_dziennik.strona_dziennik(self.widok())
        for etap, pct in (("Odsiew ofert", 74), ("Baza faktów", 52)):
            wiersz = re.search(rf"<tr><td><span[^>]*>{etap}</span></td>.*?</tr>", html, re.S)
            self.assertIsNotNone(wiersz)
            self.assertIn('<td class="num">1</td>', wiersz.group())
            self.assertIn(f'class="mini-bar-fill mint" style="width:{pct}%"', wiersz.group())

    def test_pasek_i_fragment_pokazuja_termin_lub_krotki_status(self):
        czas = "2026-11-08T10:00:00+01:00"
        dziennik.zapisz_krok(self.s.db, {"cykl": czas, "czas": czas, "krok": "koniec", "status": "ok"})
        cel = datetime.datetime.fromisoformat("2026-11-08T10:15:00+01:00")
        for juz_pora, tekst in ((False, "10:15"), (True, "oczekuje")):
            with patch.object(Widok, "nastepne_szukanie", (cel, juz_pora)):
                w = self.widok()
                for html in (strona_dziennik.strona_dziennik(w), strona_dziennik.fragment_paska(w)["html"]):
                    self.assertIn(f'Następny: <strong class="tabular">{tekst}</strong>', html)

    def test_historia_pokazuje_wynik_przeliczenia_pytan_o_tryb(self):
        czas = "2026-11-08T10:00:00+01:00"
        dziennik.zapisz_krok(self.s.db, {
            "cykl": czas, "czas": czas, "krok": "pytania_trybu", "status": "ok",
            "uwagi": "pytań o tryb: przed 47, zamknięte 26, zostaje 21",
        })
        h = strona_dziennik.strona_dziennik(self.widok())
        self.assertIn('<span class="step-chip-label">Tryb pracy</span>', h)
        self.assertIn("pytań o tryb: przed 47, zamknięte 26, zostaje 21", h)

    def test_sam_koszt_odsiewu_bez_wywolan_w_krokach_pomija_liczbe_wywolan(self):
        czas = "2026-11-08T10:00:00+01:00"
        dziennik.zapisz_krok(
            self.s.db,
            {"cykl": czas, "czas": czas, "krok": "odsiew", "status": "ok"},
            usd=0.09,
        )
        h = strona_dziennik.strona_dziennik(self.widok())
        self.assertIn("$0.09", h)
        self.assertIn("$0.09 łącznie", h)
        self.assertNotIn("1 wywoł", h)
        m_stopka = re.search(r"<tfoot><tr><td>Razem \(Dziś\)</td>.*?</tr></tfoot>", h, re.S)
        self.assertIsNotNone(m_stopka)
        self.assertIn('<td class="num">—</td><td class="num">—</td>', m_stopka.group(0))
        self.assertIn('>$0.09</span>', m_stopka.group(0))

    def test_okres_bez_wydatkow_pokazuje_zero_w_obu_walutach(self):
        czas = "2026-11-08T10:00:00+01:00"
        dziennik.zapisz_portale(self.s.db, czas, czas, [_portal("pracuj")])

        h = strona_dziennik.strona_dziennik(self.widok())
        self.assertIn('<div class="kpi-value">0,00 zł</div>', h)
        self.assertIn('<span class="kpi-sub-inline">$0.00 łącznie</span>', h)

    def test_karty_pokazuja_usd_gdy_nbp_jest_niedostepny_i_brak_zapisanego_kursu(self):
        self.pobierz_kurs.side_effect = TimeoutError
        czas = "2026-11-08T10:00:00+01:00"
        self.s.db.execute(
            "INSERT INTO kroki (tab, wiersz, bieg, krok, model, poczatek, koniec, "
            "we_cache_odczyt, usd, wynik) VALUES (0, 0, 'b1', 'cv', "
            "'claude-haiku-4-5', ?, ?, 1000000, 0.30, 'ok')",
            (czas, czas),
        )
        self.s.db.commit()

        h = strona_dziennik.strona_dziennik(self.widok())
        self.assertIn('<div class="kpi-value">$0.30</div>', h)
        self.assertIn('<span class="kpi-sub-inline">Brak kursu NBP</span>', h)
        self.assertIn('<span class="kpi-breakdown-val">$0.30</span>', h)
        self.assertIn("~$0.90 (brak kursu NBP)", h)
        self.assertRegex(h, r'class="num-strong tip-inline"[^>]*data-tooltip="Brak kursu NBP\."[^>]*>\$0\.30')

    def test_filtr_portali_i_rozwijanie_ponad_szesc_portali(self):
        czas = "2026-11-08T08:00:00+01:00"
        lista = [
            _portal("linkedin", pobrane=100, po_filtrach=40, nowe=12),
            _portal("pracuj", pobrane=80, po_filtrach=30, nowe=9),
            _portal("justjoin", pobrane=60, po_filtrach=20, nowe=7),
            _portal("nofluffjobs", pobrane=50, po_filtrach=18, nowe=6),
            _portal("rocketjobs", pobrane=40, po_filtrach=15, nowe=5, bledy_http=1, bledy=["429 RocketJobs"]),
            _portal("himalayas", pobrane=30, po_filtrach=10, nowe=4),
            _portal("jobicy", pobrane=20, po_filtrach=8, nowe=2),
            _portal("remoteok", pobrane=10, po_filtrach=4, nowe=1),
        ]
        dziennik.zapisz_portale(self.s.db, czas, czas, lista)

        h_dom = strona_dziennik.strona_dziennik(self.widok())
        self.assertIn("Pokaż pozostałe 2 portali", h_dom)
        self.assertIn("RocketJobs", h_dom)  # portal z uwagą zawsze na górze
        self.assertNotIn(">RemoteOK<", h_dom)

        h_roz = strona_dziennik.strona_dziennik(self.widok(), {"portale": ["wszystkie"]})
        self.assertIn("RemoteOK", h_roz)
        self.assertIn("Zwiń pozostałe 2 portali", h_roz)

        h_uwaga = strona_dziennik.strona_dziennik(self.widok(), {"filtr": ["uwaga"]})
        self.assertIn("RocketJobs", h_uwaga)
        self.assertNotIn(">LinkedIn<", h_uwaga)
        self.assertIn("Pokaż wszystkie 8 portali", h_uwaga)

    def test_trwajacy_cykl_widoczny_w_pasku_statusu_i_historii(self):
        start = "2026-11-08T13:00:03+00:00"
        dziennik.zapisz_krok(
            self.s.db,
            {"cykl": start, "czas": start, "krok": "czujka", "status": "ok", "uwagi": "nowych ofert: 9"},
        )
        (self.kat / "cykl.lock").write_text(f"{os.getpid()}\n{start}\n", encoding="utf-8")

        aktywny = strona_cykl.aktywny(self.s.db, self.kat)
        self.assertIsNotNone(aktywny)
        self.assertEqual(aktywny["krok_nr"], 2)
        self.assertEqual(aktywny["krok_klucz"], "odsiew")

        h = strona_dziennik.strona_dziennik(self.widok())
        self.assertIn("cycle-status-pill running", h)
        self.assertIn("Pobrane 9, sprawdzone 0, z procentem 0", h)
        self.assertNotIn("Krok 2/", h)
        self.assertIn("inline-progress-track", h)
        self.assertIn("cycle-row is-running", h)
        self.assertIn("W trakcie", h)
        self.assertIn("step-chip running", h)

    def test_brak_podpisow_pod_opcjami_opisy_w_data_tooltip(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        kon, s, _ = pomoc_panel.swiat(Path(t.name), dzis=DZIS)
        self.addCleanup(s.zamknij)
        s.db.execute(
            "INSERT INTO kroki (tab, wiersz, bieg, krok, model, poczatek, koniec, we, we_cache_odczyt, we_cache_zapis, wy, usd, wynik) "
            "VALUES (625, 101, 'b1', 'agent_oferty', 'claude-sonnet-4-5', '2026-11-08T10:00:00+01:00', '2026-11-08T10:01:00+01:00', 400, 1200, 0, 300, 0.04, 'ok')"
        )
        s.db.commit()

        h = strona_dziennik.strona_dziennik(Widok(kon, s, ZN, dzis=DZIS))
        main = re.search(r'<div class="cv-dziennik\b.*?id="cv-dziennik"[^>]*>(.*)</main>', h, re.S)
        self.assertIsNotNone(main)
        tresc = main.group(1)

        # Brak podpisów/opisów tekstowych pod nagłówkami i opcjami
        self.assertNotIn("cv-dziennik-karta-opis", tresc)
        self.assertNotIn("text-secondary", tresc)
        self.assertNotIn("form-hint", tresc)
        self.assertNotRegex(tresc, r"<h1\b[^>]*>.*?</h1>\s*<p\b")
        self.assertNotRegex(tresc, r"<h2\b[^>]*>.*?</h2>\s*<p\b")
        self.assertNotIn("<small", tresc)

        # Opisy siedzą w data-tooltip (przełączniki, nagłówki kart, kolumny, kroki)
        tooltipy = re.findall(r'data-tooltip="([^"]+)"', tresc)
        self.assertGreaterEqual(len(tooltipy), 15)
        self.assertIn("tip-indicator", tresc)

    def test_menu_godziny_i_pelny_powod_alarmu(self):
        start = "2026-11-08T18:59:00+01:00"
        link = "https://example.com/" + "dlugi-adres-" * 20 + "koniec"
        dziennik.zapisz_krok(self.s.db, {
            "cykl": start, "czas": "2026-11-08T20:10:00+01:00",
            "krok": "czujka", "status": "blad",
            "uwagi": "Błąd konfiguracji: dubel wiersza 625/7809, bramki mechaniczne, dociąganie opisu",
        })
        Wysylki(self.s)
        self.s.db.execute(
            "INSERT INTO wysylki (tab, wiersz, zlecono, tryb, system, powod) VALUES (625, 10, ?, ?, ?, ?)",
            ("2026-11-08T17:59:00+00:00", "proba", "", f"ALARM: {link}"),
        )
        h = strona_dziennik.strona_dziennik(self.widok())
        self.assertRegex(h, r'<a class="cv-nav-item active" href="dziennik" aria-current="page"[^>]*>.*?<span>Automat</span></a>')
        self.assertIn("dziś, 20:10", h)
        self.assertIn('<td>dziś 18:59</td><td><a href="oferta/625/10">', h)
        self.assertRegex(h, r"<details[^>]*><summary>.*?</summary><div>ALARM: " + re.escape(link))
        self.assertIn('href="start">Kreator ustawień</a>', h)
        for napis in ("dubel wiersza", "bramki mechaniczne", "dociąganie"):
            self.assertNotIn(napis, h.lower())

    def test_etykieta_kroku_i_pelne_powody_sa_tlumaczone_osobno(self):
        czas = "2026-11-08T19:11:00+01:00"
        blad = "himalayas: strona ogłoszenia przerwana (timeout); czytam odsiew.toml"
        alarm = "agent zatrzymał się: strona wymaga logowania, potok formularza 3b"
        dziennik.zapisz_krok(self.s.db, {
            "cykl": czas, "czas": czas, "krok": "czujka", "status": "blad",
            "uwagi": blad,
        })
        dziennik.zapisz_portale(self.s.db, czas, czas, [_portal("himalayas", bledy_http=1, bledy=[blad])])
        Wysylki(self.s)
        self.s.db.execute(
            "INSERT INTO wysylki (tab, wiersz, zlecono, tryb, system, powod) VALUES (625, 10, ?, ?, ?, ?)",
            (czas, "proba", "", alarm),
        )

        h = strona_dziennik.strona_dziennik(self.widok())
        self.assertIn(f"<div>Szukanie ofert: {blad}</div>", h)
        self.assertIn(f'{blad}"', h)
        self.assertNotIn(">Szczegóły błędu<", h)
        self.assertIn(f"<div>{alarm}</div>", h)

    def test_portal_z_opisem_bledu_bez_bledu_http_ma_ostrzezenie(self):
        czas = "2026-11-08T08:00:00+01:00"
        powod = "Strona ogłoszenia wymaga logowania"
        dziennik.zapisz_portale(self.s.db, czas, czas, [_portal("himalayas", bledy=[powod])])

        w = _wiersz_portalu(strona_dziennik.strona_dziennik(self.widok()), "Himalayas")
        self.assertIn("row-warn", w)
        self.assertIn("static-badge amber", w)
        self.assertRegex(w, rf'data-tooltip="[^"]*{powod}')

    def test_ostatni_blad_portalu_jest_escapowany(self):
        czas = "2026-11-08T08:00:00+01:00"
        dziennik.zapisz_portale(
            self.s.db,
            czas,
            czas,
            [_portal("pracuj", bledy_http=1, bledy=["<script>alert(1)</script>"])],
        )
        h = strona_dziennik.strona_dziennik(self.widok())
        self.assertNotIn("<script>alert(1)</script>", h)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", h)

    def test_zakladka_kroki_modeli_pokazuje_wejscie_odczyt_i_zapis(self):
        self.s.db.execute(
            "INSERT INTO kroki (tab, wiersz, bieg, krok, model, poczatek, koniec, we, we_cache_odczyt, we_cache_zapis, wy, usd, wynik) "
            "VALUES (624, 121, 'b1', 'list', 'claude-opus-5-5', '2026-11-08T10:00:00+01:00', '2026-11-08T10:01:00+01:00', 500, 120000, 1500, 800, 0.14, 'ok')"
        )
        h = strona_dziennik.strona_dziennik(self.widok(), {"zakladka": ["modele"]})
        self.assertIn("Kroki modeli", h)
        self.assertIn("Tokeny", h)
        self.assertIn('href="oferta/624/121">624/121</a>', h)
        self.assertIn("claude-opus-5-5", h)
        self.assertIn("122\u00a0000", h)
        self.assertIn("120\u00a0000", h)
        self.assertIn("1\u00a0500", h)
        self.assertIn("$0.14", h)


class TestDziennikHTTP(unittest.TestCase):
    """Testy HTTP ekranu /dziennik na działającym serwerze panelu."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        kon, s, _ = pomoc_panel.swiat(self.kat, dzis=DZIS)
        s.zamknij()
        self.serwer = serwer_strony.zrob_serwer(kon, AtrapaMagazynu())
        self.port = self.serwer.server_address[1]
        threading.Thread(target=self.serwer.serve_forever, daemon=True).start()
        self.addCleanup(self.serwer.server_close)
        self.addCleanup(self.serwer.shutdown)

    def _get(self, sciezka: str, naglowki: dict | None = None) -> tuple[int, str]:
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", f"/{TOKEN}/{sciezka}", headers=naglowki or {})
        r = c.getresponse()
        return r.status, r.read().decode("utf-8")

    def test_ekran_dziennik_odpowiada_200_i_obsluguje_parametry_oraz_fragmenty(self):
        for sciezka in (
            "dziennik",
            "dziennik?okno=dzis",
            "dziennik?okno=7",
            "dziennik?okno=30",
            "dziennik?okno=7&filtr=uwaga",
            "dziennik?okno=7&portale=wszystkie",
            "dziennik?okno=7&zakladka=modele",
            "dziennik?okno=7&zakladka=wysylki",
            "dziennik?okno=nieznane&filtr=zly&zakladka=inna",
        ):
            with self.subTest(sciezka=sciezka):
                kod, html = self._get(sciezka)
                self.assertEqual(kod, 200)
                self.assertIn("Praca automatu i koszty", html)
                self.assertIn("Zdrowie i skuteczność portali", html)
                self.assertIn("Koszty według etapu i modelu", html)
                self.assertIn("Historia pracy", html)
                self.assertIn("data-tooltip=", html)
                self.assertNotIn("data-dz-tabs", html)
                self.assertNotIn("data-dz-get", html)
                self.assertIn(".kpi-grid", html)

        status, archiwum = self._get("dziennik/archiwum")
        self.assertEqual(status, 200)
        self.assertIn("Archiwum pracy automatu", archiwum)
        _, domyslny = self._get("dziennik")
        self.assertRegex(domyslny, r'<a class="seg-btn active"[^>]*>7 dni</a>')
        # Zakładki historii działają przez GET (?zakladka=...) bez nowego JS
        kod_m, html_m = self._get("dziennik?okno=7&zakladka=modele")
        self.assertEqual(kod_m, 200)
        self.assertRegex(html_m, r'<a class="history-tab active"[^>]*>Kroki modeli</a>')
        self.assertIn('<div class="cv-dz-panel" data-dz-panel="modele" role="tabpanel">', html_m)
        self.assertIn('<div class="cv-dz-panel" data-dz-panel="cykle" role="tabpanel" hidden>', html_m)

        kod_f, frag = self._get("dziennik?okno=7", {"X-Fragment": "1"})
        self.assertEqual(kod_f, 200)
        self.assertIn('data-podmien="cv-main"', frag)


if __name__ == "__main__":
    unittest.main()
