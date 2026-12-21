"""Karta „Wymogi ogłoszenia” w teczce oferty (wariant A makiety): stany a–g, ucieczka HTML, kolejność, liczby i stary magazyn."""

from __future__ import annotations

import json
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from unittest.mock import patch

import pomoc
from test_dzis_poprawki_wygladu import _oferta, _swiat

from automat import (
    agent_oferty,
    oferta_ekran,
    oferta_naglowek_wymogi as onw,
    oferta_stan_zywy,
    oferta_wymogi as ow,
    oferty_magazyn as om,
    serwer_kanal,
    serwer_strony,
    stan as st,
)
from automat.dopasowanie_wymogow import BRAK, CZESCIOWE, MOCNE, NIE_DOTYCZY, policz
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok
from odsiew import dopasowanie_magazyn as dm

KLUCZOWE = ["Projektowanie ścieżek zakupowych", "Prototypy w narzędziu graficznym", "Ciekawość świata"]
MILE = ["Biblioteka komponentów", "<script>alert(1)</script>"]
# numer wymogu (1..5, najpierw kluczowe) -> (znak, koszyk); kolejność pozycji celowo pomieszana
OCENY = {4: (CZESCIOWE, "Systemy projektowe"), 1: (MOCNE, "Projektowanie <b>produktów</b>"),
         5: (BRAK, "Narzędzia"), 3: (NIE_DOTYCZY, ""), 2: (MOCNE, "Narzędzia projektowe")}


def _wymogi(stan: str = "ok") -> dict:
    ok = stan == "ok"
    return {"stan": stan, "kluczowe": KLUCZOWE if ok else [], "mile_widziane": MILE if ok else []}


def _lista() -> list[dict]:
    return [{"typ": "kluczowy", "tekst": t} for t in KLUCZOWE] + [{"typ": "mile_widziany", "tekst": t} for t in MILE]


def _dopasowanie(oceny=OCENY, *, blad=None) -> dict:
    lista = _lista()
    pozycje = [{"nr": nr, "ocena": z, "koszyk": k} for nr, (z, k) in oceny.items()]
    if blad is not None:
        return dm.wynik_oceny(lista, {}, "w1", "model", blad=blad)
    policzone = policz(lista, pozycje)
    return dm.wynik_oceny(lista, {**policzone, "oceny": pozycje}, "w1", "model")


def _oferta_z(**pola) -> dict:
    o = {"tab": 625, "id": 41, "ocena": "", "wymogi": "", "dopasowanie": ""}
    for klucz in ("wymogi", "dopasowanie"):
        if isinstance(pola.get(klucz), dict):
            pola[klucz] = json.dumps(pola[klucz], ensure_ascii=False)
    o.update(pola)
    return o


def _wiersze(html: str) -> list[str]:
    return re.findall(r"<tr class=\"wymog[^\"]*\".*?</tr>", html, re.S)


class TestStanyKarty(unittest.TestCase):
    def test_a_ocenione_procent_i_liczby_z_json(self):
        wynik = _dopasowanie()
        html = ow.karta_wymogow(_oferta_z(wymogi=_wymogi(), dopasowanie=wynik))
        self.assertIn('data-wymogi-stan="ocenione"', html)
        self.assertIn(f'<strong class="wymogi-procent tabular">{wynik["procent"]}%</strong>', html)
        n = wynik["liczby"]
        self.assertEqual((n["mocne"], n["czesciowe"], n["braki"], n["nie_dotyczy"]), (2, 1, 1, 1))
        self.assertIn("2 pełne, 1 częściowe, 1 brak, 1 nie dotyczy", html)
        self.assertEqual(len(_wiersze(html)), 5)
        self.assertIn("Koszyk „Systemy projektowe”", html)

    def test_kluczowe_przed_mile_widzianymi(self):
        html = ow.karta_wymogow(_oferta_z(dopasowanie=_dopasowanie()))
        rodzaje = re.findall(r'<span class="wymog-rodzaj">([^<]+)</span>', html)
        self.assertEqual(rodzaje, ["Kluczowy"] * 3 + ["Mile widziany"] * 2)
        teksty = re.findall(r"<tr class=\"wymog[^\"]*\"[^>]*><td>([^<]+)(?:<br>.*?)?</td>", html)
        self.assertEqual(teksty[:4], [*KLUCZOWE, MILE[0]])

    def test_nie_dotyczy_wyszarzone_i_poza_procentem(self):
        wiersze = _wiersze(ow.karta_wymogow(_oferta_z(dopasowanie=_dopasowanie())))
        szare = [w for w in wiersze if 'class="wymog poza-ocena"' in w]
        self.assertEqual(len(szare), 1)
        self.assertIn("Ciekawość świata", szare[0])
        self.assertIn('status-icon-circle neutral', szare[0])
        self.assertIn("nie liczy się do procentu", szare[0])

    def test_obca_tresc_wymogu_i_koszyka_jako_tekst(self):
        for o in (_oferta_z(dopasowanie=_dopasowanie()), _oferta_z(wymogi=_wymogi())):
            html = ow.karta_wymogow(o)
            self.assertNotIn("<script>", html)
            self.assertNotIn("<b>", html)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)

    def test_b_wymogi_bez_ocen_czekaja(self):
        html = ow.karta_wymogow(_oferta_z(wymogi=_wymogi()))
        self.assertIn('data-wymogi-stan="oczekuje"', html)
        self.assertIn("<strong>Czeka na ocenę</strong>", html)
        self.assertIn("Wymogi są gotowe do oceny.", html)
        self.assertIn(">Brak</strong>", html)
        self.assertEqual(html.count("status-icon-circle pending"), 5)

    def test_b_blad_oceny_z_lista_bez_ocen(self):
        html = ow.karta_wymogow(_oferta_z(wymogi=_wymogi(), dopasowanie=_dopasowanie(blad="zła odpowiedź")))
        self.assertIn('data-wymogi-stan="blad-oceny"', html)
        self.assertIn("Ocena wróci w następnym cyklu.", html)
        self.assertEqual(html.count("status-icon-circle pending"), 5)

    def test_c_brak_procentu_bez_wymogow(self):
        wynik = dm.wynik_oceny([], {"procent": None}, "w1", "model")
        html = ow.karta_wymogow(_oferta_z(wymogi={"stan": "ok", "kluczowe": [], "mile_widziane": []}, dopasowanie=wynik))
        self.assertIn('data-wymogi-stan="puste"', html)
        self.assertIn("<strong>Brak wymogów</strong>", html)
        self.assertIn("W ogłoszeniu nie ma wymogów.", html)
        self.assertNotIn("<table", html)

    def test_c_brak_procentu_gdy_nic_nie_dotyczy_pokazuje_oceny(self):
        wynik = _dopasowanie({nr: (NIE_DOTYCZY, "") for nr in range(1, 6)})
        self.assertEqual(wynik["stan"], "brak_procentu")
        html = ow.karta_wymogow(_oferta_z(dopasowanie=wynik))
        self.assertIn(">Brak</strong>", html)
        self.assertIn("0 pełne, 0 częściowe, 0 brak, 5 nie dotyczy", html)

    def test_d_wymogi_nieczytelne_i_za_dlugie(self):
        for stan, klucz, tekst in (
            ("blad_odpowiedzi", "blad-odczytu", "Nie udało się odczytać wymogów z ogłoszenia."),
            ("za_dlugie", "za-dlugie", "Ogłoszenie jest za długie, żeby odczytać wymogi."),
        ):
            with self.subTest(stan=stan):
                html = ow.karta_wymogow(_oferta_z(wymogi=_wymogi(stan), ocena="70% (stara)"))
                self.assertIn(f'data-wymogi-stan="{klucz}"', html)
                self.assertIn("<strong>Wymogi niedostępne</strong>", html)
                self.assertIn(tekst, html)
                self.assertIn(">Brak</strong>", html)

    def test_e_starsza_oferta_ze_stara_ocena(self):
        html = ow.karta_wymogow(_oferta_z(ocena="94% (mediana z 3, wstępna)"))
        self.assertIn('data-wymogi-stan="starsza"', html)
        self.assertIn(">94%</strong>", html)
        self.assertIn("Lista wymogów nie została zapisana.", html)

    def test_f_blizniak_z_dopiskiem_dubla(self):
        html = ow.karta_wymogow(_oferta_z(ocena="80% (dubel wiersza 625/7000)"))
        self.assertIn('data-wymogi-stan="blizniak"', html)
        self.assertIn("<strong>Bliźniacza oferta</strong>", html)
        self.assertIn("Przepisano z oferty #7000. Ta oferta nie ma własnej listy ocen.", html)
        self.assertIn(">80%</strong>", html)

    def test_g_zatrzymana_na_braku_procentu(self):
        a = {"stan": st.ZATRZYMANA, "powod": "brak procentu: ogłoszenie bez wymogów"}
        przypadki = (
            (_oferta_z(wymogi=_wymogi("blad_odpowiedzi")), "Nie udało się odczytać wymogów z ogłoszenia."),
            (_oferta_z(dopasowanie=dm.wynik_oceny([], {"procent": None}, "w", "m")), "W ogłoszeniu nie ma wymogów."),
            (_oferta_z(ocena="90% (mediana z 3, wstępna)"), "Lista wymogów nie została zapisana."),
        )
        for o, opis in przypadki:
            with self.subTest(opis=opis):
                html = ow.karta_wymogow(o, a)
                self.assertIn('data-wymogi-stan="zatrzymana"', html)
                self.assertIn("<strong>Czeka na Twoją decyzję</strong>", html)
                self.assertIn(opis, html)
                self.assertIn(">Brak</strong>", html)
                self.assertIn("Pisz mimo to", html)
                self.assertIn('name="akcja" value="pisz_mimo_to"', html)
                zlecona = ow.karta_wymogow(o, a, zlecone=True)
                self.assertIn("Zlecono pisanie CV", zlecona)
                self.assertIn("disabled", zlecona)
                self.assertNotIn("Pisz mimo to", zlecona)

    def test_inne_zatrzymanie_nie_zmienia_stanu(self):
        a = {"stan": st.ZATRZYMANA, "powod": "ocena 40%"}
        self.assertIn('data-wymogi-stan="oczekuje"', ow.karta_wymogow(_oferta_z(wymogi=_wymogi()), a))

    def test_bez_danych_brak_karty_i_uszkodzony_json(self):
        self.assertEqual(ow.karta_wymogow(_oferta_z()), "")
        self.assertEqual(ow.karta_wymogow(_oferta_z(wymogi="{nie json", dopasowanie="[1]")), "")
        self.assertEqual(ow.karta_wymogow({"tab": 1, "id": 2}), "")


class TestMagazynIEkran(unittest.TestCase):
    def _sprawdz_niegotowa(self, html: str, tab: int, nr: int, *, aktywna: bool = True, z_ponow: bool = False) -> None:
        self.assertIn('id="wymogi-ogloszenia"', html)
        for ukryty in (
            'aria-label="Dokumenty do aplikacji"',
            'aria-label="Treść ogłoszenia"',
            'aria-label="Historia decyzji i koszty przygotowania"',
            'aria-label="Kontrola przed wysłaniem"',
            'aria-label="Formularz i próba"',
        ):
            self.assertNotIn(ukryty, html, f"oferta {nr}: znaleziono {ukryty}")

        m_prawa = re.search(
            r'<aside class="col-right cv-offer-side" aria-label="Panel decyzji i kontroli">(.*?)</aside>',
            html,
            re.S,
        )
        self.assertIsNotNone(m_prawa, f"oferta {nr}: brak prawej kolumny")
        prawa = m_prawa.group(1)
        self.assertIn('id="oferta-decyzja"', prawa)
        self.assertIn('aria-label="Decyzja i wysyłka"', prawa)
        self.assertEqual(prawa.count("<section "), 1, f"oferta {nr}: prawa kolumna ma więcej niż jedną kartę")

        # Widoczne przyciski w karcie decyzji (poza ukrytym modalem odrzucenia):
        # „Zapytaj agenta” i „Odrzuć ofertę”, a dla ofert bez procentu w trybie aktywnym także „Oceń ponownie”
        przed_modalem = prawa.split('<div class="modal cv-modal"', 1)[0]
        przyciski = re.findall(r"<button\b[^>]*>.*?</button>", przed_modalem, re.S)
        oczekiwane = ["Oceń ponownie", "Zapytaj agenta", "Odrzuć ofertę"] if (aktywna and z_ponow) else ["Zapytaj agenta", "Odrzuć ofertę"]
        self.assertEqual(
            len(przyciski), len(oczekiwane),
            f"oferta {nr}: oczekiwano {len(oczekiwane)} przycisków w karcie decyzji, jest {len(przyciski)}",
        )
        for przycisk, etykieta in zip(przyciski, oczekiwane):
            self.assertIn(etykieta, przycisk)
        self.assertIn('data-agent-otworz', przed_modalem)
        self.assertIn('name="akcja" value="zapytaj"', przed_modalem)
        self.assertIn(f'data-modal-otworz="cv-modal-odrzuc-{tab}-{nr}"', przed_modalem)
        self.assertIn(f'id="cv-modal-odrzuc-{tab}-{nr}"', prawa)
        self.assertIn('name="akcja" value="odrzuc"', prawa)
        for zabronione in ("Napisz CV", "Napisz mimo to", "Pisz mimo to", "Wyślij zgłoszenie", "Popraw CV", "inline-alert-box"):
            self.assertNotIn(zabronione, przed_modalem, f"oferta {nr}: znaleziono {zabronione} w karcie decyzji")

        if aktywna:
            self.assertIn('action="agent-oferty"', html)
            for przycisk in przyciski:
                self.assertNotIn(" disabled", przycisk)
        else:
            self.assertNotIn('action="agent-oferty"', html)
            for przycisk in przyciski:
                self.assertIn(" disabled", przycisk)

    def test_stary_plik_sqlite_bez_kolumn_tylko_do_odczytu(self):
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "stary.db"
            db = sqlite3.connect(plik)
            kolumny = [k.strip() for k in om.KOLUMNY.split(",")] + ["opis"]
            db.execute(f"CREATE TABLE oferty ({', '.join(f'{k} TEXT' for k in kolumny)})")
            db.execute(
                "INSERT INTO oferty (tab, id, tytul, ocena_wstepna) VALUES (625, 5, 'Rola', '88% (mediana z 3, wstępna)')"
            )
            db.commit()
            db.close()
            plik.chmod(0o444)
            kon = pomoc.kon(2)
            kon.dane["magazyn"] = "sqlite"
            kon.dane["sqlite"] = {"plik": str(plik), "tabele": [625]}
            o = om.oferta(kon, 625, 5)
            self.assertEqual((o["wymogi"], o["dopasowanie"]), ("", ""))
            html = ow.blok_wymogow(o)
            self.assertIn('data-stan-rodzaj="oferta-wymogi"', html)
            self.assertIn('data-wymogi-stan="starsza"', html)
            self.assertIn(">88%</strong>", html)

    def test_ekran_oferty_i_odswiezanie_pokazuja_karte(self):
        oferta = {**_oferta(7, "Rola z wymogami", "75%"), "wymogi": json.dumps(_wymogi()),
                  "dopasowanie": json.dumps(_dopasowanie(), ensure_ascii=False)}
        _, _, s, w = _swiat(self, oferty=[oferta])
        self.addCleanup(s.zamknij)
        html = oferta_ekran.strona_oferta(w, 625, 7)
        self.assertEqual(html.count('id="wymogi-ogloszenia"'), 1)
        self.assertIn('data-stan-oferty="625/7" data-stan-rodzaj="oferta-wymogi"', html)
        self.assertIn('data-wymogi-stan="ocenione"', html)
        self.assertNotIn("<script>alert(1)", html)
        self.assertNotIn('aria-label="Ocena dopasowania"', html)
        self.assertLess(html.index('id="wymogi-ogloszenia"'), html.index('aria-label="Dokumenty do aplikacji"'))
        self.assertIn('<div class="score-card fit" aria-label="Ocena dopasowania: 81% — Z wymogów">', html)
        self.assertIn('<div class="score-card-label">Z wymogów</div>', html)
        self.assertIn('data-tooltip="Ocena i firma · 81%"', html)

    def test_odswiezanie_zatrzymanej_podaje_biezaca_karte(self):
        oferta = {**_oferta(8, "Rola bez wymogów", ""), "wymogi": json.dumps(_wymogi("za_dlugie"))}
        _, _, s, w = _swiat(self, oferty=[oferta])
        self.addCleanup(s.zamknij)
        o = {"tab": 625, "id": 8, "firma": "Firma 8", "tytul": "Rola", "url": oferta["url"]}
        for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU):
            s.przejdz(625, 8, do, "automat", "x", o)
        s.przejdz(625, 8, st.ZATRZYMANA, "automat", "ocena brak procentu: ogłoszenie za długie", o)
        stan = oferta_stan_zywy.znaczki_stanu(w, 625, 8)
        self.assertIn('data-wymogi-stan="zatrzymana"', stan[ow.RODZAJ_ZYWY])
        self.assertIn("Ogłoszenie jest za długie", stan[ow.RODZAJ_ZYWY])
        self.assertIn("Pisz mimo to", stan[ow.RODZAJ_ZYWY])
        self.assertNotIn("data-stan-rodzaj", stan[ow.RODZAJ_ZYWY])
        self.assertIn("Zatrzymana na ocenie", stan["oferta-plakietka"])
        self.assertIn("static-badge amber", stan["oferta-plakietka"])
        self.assertEqual(stan["oferta-linia"], "")
        self.assertIn("Czeka na Twoją decyzję", stan["oferta-kroki"])

    def test_stany_a_g_bez_karty_oceny_i_z_naglowkiem_z_makiety(self):
        puste_dop = dm.wynik_oceny([], {"procent": None}, "w1", "model")
        wszystkie_nd = _dopasowanie({nr: (NIE_DOTYCZY, "") for nr in range(1, 6)})
        oferty = [
            {**_oferta(11, "Rola oceniona", ""), "wymogi": json.dumps(_wymogi()),
             "dopasowanie": json.dumps(_dopasowanie(), ensure_ascii=False)},
            {**_oferta(12, "Rola oczekuje", ""), "wymogi": json.dumps(_wymogi())},
            {**_oferta(13, "Rola błąd oceny", ""), "wymogi": json.dumps(_wymogi()),
             "dopasowanie": json.dumps(_dopasowanie(blad="błąd"), ensure_ascii=False)},
            {**_oferta(14, "Rola pusta", ""), "wymogi": json.dumps(_wymogi("ok")),
             "dopasowanie": json.dumps(puste_dop, ensure_ascii=False)},
            {**_oferta(15, "Rola nieczytelna", ""), "wymogi": json.dumps(_wymogi("blad_odpowiedzi"))},
            {**_oferta(16, "Rola za długa", ""), "wymogi": json.dumps(_wymogi("za_dlugie"))},
            {**_oferta(17, "Rola bliźniak", "79% (dubel wiersza 625/7000)")},
            {**_oferta(18, "Rola zatrzymana", ""), "wymogi": json.dumps(_wymogi("blad_odpowiedzi"))},
            {**_oferta(19, "Rola same nie dotyczy", ""), "wymogi": json.dumps(_wymogi()),
             "dopasowanie": json.dumps(wszystkie_nd, ensure_ascii=False)},
        ]
        _, _, s, w = _swiat(self, progi=[80, 65], oferty=oferty)
        self.addCleanup(s.zamknij)
        o18 = {"tab": 625, "id": 18, "firma": "Firma 18", "tytul": "Rola zatrzymana", "url": oferty[7]["url"]}
        for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU):
            s.przejdz(625, 18, do, "automat", "x", o18)
        s.przejdz(625, 18, st.ZATRZYMANA, "automat", "ocena brak procentu: wymogi nieczytelne", o18)

        # W każdym stanie a–g nie ma karty „Ocena dopasowania”
        for nr in range(11, 20):
            html = oferta_ekran.strona_oferta(w, 625, nr)
            self.assertNotIn('aria-label="Ocena dopasowania"', html, f"oferta {nr}")

        # Stan a (ok): procent z kolumny, „Z wymogów”, krok „Ocena i firma” z procentem
        h_ok = oferta_ekran.strona_oferta(w, 625, 11)
        self.assertIn('<span class="score-card-val">81%</span>', h_ok)
        self.assertIn('<div class="score-card-label">Z wymogów</div>', h_ok)
        self.assertIn('class="score-card fit"', h_ok)
        self.assertIn('data-tooltip="Ocena i firma · 81%"', h_ok)

        # Stan c (brak_procentu — zarówno puste, jak i wszystkie nie_dotyczy): „—” i „Dopasowanie”, bez paska
        for nr in (14, 19):
            h_bp = oferta_ekran.strona_oferta(w, 625, nr)
            self.assertIn('<div class="score-card" aria-label="Ocena dopasowania: brak — Dopasowanie">', h_bp, nr)
            self.assertIn('<span class="score-card-val">—</span>', h_bp, nr)
            self.assertIn('<div class="score-card-label">Dopasowanie</div>', h_bp, nr)
            self.assertNotIn("score-card-bar", h_bp, nr)

        # Pozostałe stany niegotowe: plakietka z etykietą, krok „Ocena i firma” z etykietą, kroki 4–6 „Czeka”
        for nr, etykieta, krok_kl in (
            (12, "Czeka na ocenę", "is-czeka"),
            (13, "Błąd oceny", "is-blad"),
            (14, "Brak wymogów", "is-czeka"),
            (15, "Wymogi niedostępne", "is-czeka"),
            (16, "Wymogi niedostępne", "is-czeka"),
            (17, "Bliźniacza oferta", "is-czeka"),
        ):
            with self.subTest(nr=nr, etykieta=etykieta):
                h = oferta_ekran.strona_oferta(w, 625, nr)
                self.assertIn(f'<span class="static-badge gray cv-state-badge">{etykieta}</span>', h)
                self.assertIn(f'<span class="static-badge gray tabular">{etykieta}</span>', h)
                self.assertIn(f'class="step-item cv-step {krok_kl}', h)
                self.assertIn(f'data-tooltip="Ocena i firma · {etykieta}"', h)
                for krok in ("CV i list", "Kontrola", "Wysyłka"):
                    self.assertIn(f'data-tooltip="{krok} · Czeka"', h)

        # Bliźniak ma procent i podpis „Bliźniacza oferta” w kafelku wyniku
        h_bl = oferta_ekran.strona_oferta(w, 625, 17)
        self.assertIn('<span class="score-card-val">79%</span>', h_bl)
        self.assertIn('<div class="score-card-label">Bliźniacza oferta</div>', h_bl)

        # Stan g (zatrzymana): plakietka amber „Zatrzymana na ocenie”, krok 3 decyzja, jeden przycisk „Pisz mimo to”
        h_z = oferta_ekran.strona_oferta(w, 625, 18)
        self.assertIn('<span class="static-badge amber cv-state-badge">Zatrzymana na ocenie</span>', h_z)
        self.assertIn('<span class="static-badge amber tabular">Czeka na Twoją decyzję</span>', h_z)
        self.assertIn('data-tooltip="Ocena i firma · Czeka na Twoją decyzję"', h_z)
        self.assertEqual(h_z.count('name="akcja" value="pisz_mimo_to"'), 1)
        self.assertIn("Pisz mimo to", h_z)

        # W każdym stanie niegotowym (b–d, f–g) lewa kolumna tylko z kartą wymogów, prawa z kartą decyzji
        for nr in (12, 13, 14, 15, 16, 17, 18):
            with self.subTest(niegotowa_oferta=nr):
                h = oferta_ekran.strona_oferta(w, 625, nr)
                self._sprawdz_niegotowa(h, 625, nr, aktywna=True, z_ponow=nr in (12, 13, 14, 15, 16))

        # W stanie gotowym (ocenione: ok i wszystkie nie_dotyczy) dolne karty i prawa kolumna zostają
        for nr in (11, 19):
            with self.subTest(gotowa_oferta=nr):
                h = oferta_ekran.strona_oferta(w, 625, nr)
                self.assertIn('aria-label="Dokumenty do aplikacji"', h)
                self.assertIn('aria-label="Historia decyzji i koszty przygotowania"', h)
                self.assertIn('aria-label="Decyzja i wysyłka"', h)
                self.assertIn('aria-label="Kontrola przed wysłaniem"', h)
                self.assertIn('aria-label="Formularz i próba"', h)

    def test_stan_naglowka_niegotowe_dla_wszystkich_stanow_przed_cv(self):
        puste_dop = dm.wynik_oceny([], {"procent": None}, "w1", "model")
        przypadki_wymogow = (
            ("oczekuje", _oferta_z(wymogi=_wymogi()), "Czeka na ocenę", "czeka"),
            ("blad-oceny", _oferta_z(wymogi=_wymogi(), dopasowanie=_dopasowanie(blad="błąd")), "Błąd oceny", "blad"),
            ("puste", _oferta_z(wymogi=_wymogi("ok"), dopasowanie=puste_dop), "Brak wymogów", "czeka"),
            ("blad-odczytu", _oferta_z(wymogi=_wymogi("blad_odpowiedzi")), "Wymogi niedostępne", "czeka"),
            ("za-dlugie", _oferta_z(wymogi=_wymogi("za_dlugie")), "Wymogi niedostępne", "czeka"),
            ("blizniak", _oferta_z(ocena="79% (dubel wiersza 625/7000)"), "Bliźniacza oferta", "czeka"),
        )
        stany_przed_cv = (None, st.NOWA, st.POMINIETA, st.WYBRANA, st.ZWIAD, st.CV_W_TOKU)
        etapy_bazowe = [
            ("Wybór oferty", "gotowe"),
            ("Zwiad formularza", "gotowe"),
            ("Ocena i firma", "czeka"),
            ("CV i list", "czeka"),
            ("Kontrola", "czeka"),
            ("Wysyłka", "czeka"),
        ]
        for klucz, oferta, etykieta, krok_stan in przypadki_wymogow:
            for stan_a in stany_przed_cv:
                with self.subTest(wymogi=klucz, stan_aplikacji=stan_a):
                    a = {"stan": stan_a, "powod": ""} if stan_a else None
                    nag = onw.stan_naglowka(oferta, a)
                    self.assertIsNotNone(nag)
                    self.assertTrue(nag.niegotowe)
                    self.assertEqual(nag.plakietka_napis, etykieta)
                    self.assertEqual(nag.plakietka_ton, "gray")
                    self.assertEqual(nag.krok_oceny_stan, krok_stan)
                    self.assertEqual(nag.krok_oceny_meta, etykieta)
                    pl = onw.plakietka(nag)
                    self.assertIsNotNone(pl)
                    self.assertIn(etykieta, pl[0])
                    etapy, podsum = onw.dopasuj_etapy(etapy_bazowe, nag)
                    self.assertEqual(etapy[2], ("Ocena i firma", krok_stan, etykieta))
                    self.assertEqual([e[1:] for e in etapy[3:]], [("czeka", "Czeka")] * 3)
                    self.assertEqual(podsum, (etykieta, "gray"))

    def test_ekran_niegotowy_w_stanach_wybrana_i_zwiad_z_plakietka_i_karta_decyzji(self):
        puste_dop = dm.wynik_oceny([], {"procent": None}, "w1", "model")
        szablony = (
            (41, "Czeka na ocenę", {"wymogi": json.dumps(_wymogi())}),
            (42, "Błąd oceny", {"wymogi": json.dumps(_wymogi()), "dopasowanie": json.dumps(_dopasowanie(blad="błąd"), ensure_ascii=False)}),
            (43, "Brak wymogów", {"wymogi": json.dumps(_wymogi("ok")), "dopasowanie": json.dumps(puste_dop, ensure_ascii=False)}),
            (44, "Wymogi niedostępne", {"wymogi": json.dumps(_wymogi("blad_odpowiedzi"))}),
            (45, "Wymogi niedostępne", {"wymogi": json.dumps(_wymogi("za_dlugie"))}),
            (46, "Bliźniacza oferta", {"ocena": "79% (dubel wiersza 625/7000)"}),
        )
        oferty = [{**_oferta(nr, f"Rola {nr}", ""), **pola} for nr, _, pola in szablony]
        _, _, s, w = _swiat(self, oferty=oferty)
        self.addCleanup(s.zamknij)

        for idx, (nr, etykieta, _) in enumerate(szablony):
            docelowy = st.WYBRANA if idx % 2 == 0 else st.ZWIAD
            o_row = {"tab": 625, "id": nr, "firma": f"Firma {nr}", "tytul": f"Rola {nr}", "url": oferty[idx]["url"]}
            s.przejdz(625, nr, st.WYBRANA, "automat", "x", o_row)
            if docelowy == st.ZWIAD:
                s.przejdz(625, nr, st.ZWIAD, "automat", "x", o_row)
            with self.subTest(nr=nr, stan=docelowy, etykieta=etykieta):
                h = oferta_ekran.strona_oferta(w, 625, nr)
                self.assertIn(f'<span class="static-badge gray cv-state-badge">{etykieta}</span>', h)
                self.assertIn(f'data-tooltip="Ocena i firma · {etykieta}"', h)
                for krok in ("CV i list", "Kontrola", "Wysyłka"):
                    self.assertIn(f'data-tooltip="{krok} · Czeka"', h)
                self._sprawdz_niegotowa(h, 625, nr, aktywna=True)

    def test_niegotowa_tryb_suchy_bez_opisu_i_akcje_decyzji(self):
        oferta = {**_oferta(61, "Rola bez opisu", ""), "opis": "", "wymogi": json.dumps(_wymogi("blad_odpowiedzi"))}
        _, kon, s, w = _swiat(self, oferty=[oferta])
        self.addCleanup(s.zamknij)

        # Także bez pobranej treści w magazynie przyciski i okno agenta działają w trybie aktywnym
        self._sprawdz_niegotowa(oferta_ekran.strona_oferta(w, 625, 61), 625, 61, aktywna=True, z_ponow=True)

        # W trybie podglądu (--na-sucho) przyciski są wyłączone, a dialog agenta nie jest renderowany
        w_suchy = Widok(kon, s, w.zn, aktywna=False)
        self._sprawdz_niegotowa(oferta_ekran.strona_oferta(w_suchy, 625, 61), 625, 61, aktywna=False)

        # Akcja „Zapytaj agenta” i „Odrzuć ofertę” używają tych samych ścieżek co w ofertach gotowych
        kod_ag, html_ag = agent_oferty.obsluz(kon, s, 625, 61, "otworz", "")
        self.assertEqual(kod_ag, 200)
        self.assertIn("Zapytaj o ofertę #61", html_ag)

        mag = MagazynSqlite(kon)
        self.addCleanup(mag.zamknij)
        kod_odrz, _ = serwer_strony.obsluz_klik(
            kon, mag, s, {"akcja": "odrzuc", "tab": "625", "wiersz": "61", "znacznik": w.zn, "powod": w.powody[0]},
        )
        self.assertEqual(kod_odrz, 303)
        self.assertEqual(s.stan_wiersza(625, 61), st.ODRZUCONA)

    def test_stan_po_cv_lub_inne_zatrzymanie_nie_ukrywa_ekranu(self):
        oferta_blad = _oferta_z(wymogi=_wymogi("blad_odpowiedzi"))
        stany_po_ocenie = (
            (st.CV_GOTOWE, ""),
            (st.CZEKA, ""),
            (st.DECYZJA, ""),
            (st.DO_WYSYLKI, ""),
            (st.W_WYSYLCE, ""),
            (st.PROBA, ""),
            (st.WYSLANA, ""),
            (st.WYSLANA_NIEPOTW, ""),
            (st.ODRZUCONA, ""),
            (st.ZATRZYMANA, "brak formularza"),
        )
        for stan_a, powod in stany_po_ocenie:
            with self.subTest(stan=stan_a, powod=powod):
                nag = onw.stan_naglowka(oferta_blad, {"stan": stan_a, "powod": powod})
                self.assertIsNotNone(nag)
                self.assertFalse(nag.niegotowe)

        # Po „Pisz mimo to” i dojściu do CV_GOTOWE teczka pokazuje dokumenty i przycisk wysyłki
        o = {**_oferta(51, "Rola po pisaniu mimo to", ""), "wymogi": json.dumps(_wymogi("blad_odpowiedzi"))}
        _, _, s, w = _swiat(self, oferty=[o])
        self.addCleanup(s.zamknij)
        o_row = {"tab": 625, "id": 51, "firma": "Firma 51", "tytul": "Rola", "url": o["url"]}
        for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
            s.przejdz(625, 51, do, "automat", "x", o_row)
        html = oferta_ekran.strona_oferta(w, 625, 51)
        self.assertIn("CV gotowe do wysyłki", html)
        self.assertIn('aria-label="Dokumenty do aplikacji"', html)
        self.assertIn('aria-label="Decyzja i wysyłka"', html)

    def test_klik_pisz_mimo_to_zdejmuje_kontrole_ocena_i_wylacza_przycisk(self):
        oferta = {**_oferta(21, "Rola bez wymogów", ""), "wymogi": json.dumps(_wymogi("blad_odpowiedzi"))}
        _, kon, s, w = _swiat(self, oferty=[oferta])
        self.addCleanup(s.zamknij)
        o = {"tab": 625, "id": 21, "firma": "Firma 21", "tytul": "Rola bez wymogów", "url": oferta["url"]}
        for do in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU):
            s.przejdz(625, 21, do, "automat", "x", o)
        s.przejdz(625, 21, st.ZATRZYMANA, "automat", "ocena brak procentu: wymogi ogłoszenia są nieczytelne", o)

        with patch("automat.serwer_kanal.potok_w_tle.uruchom") as m_tle:
            kod, kom = serwer_kanal.obsluz(kon, s, "pisz_mimo_to", 625, 21, {}, o)
        self.assertEqual((kod, kom), (303, "ok"))
        self.assertEqual(s.stan_wiersza(625, 21), st.WYBRANA)
        self.assertIn("ocena", s.pominiete_kontrole(625, 21))
        m_tle.assert_called_once()

        html = oferta_ekran.strona_oferta(w, 625, 21)
        self.assertIn('data-wymogi-stan="zatrzymana"', html)
        self.assertIn("Zlecono pisanie CV", html)
        self.assertNotIn("Pisz mimo to", html)
        self.assertIn('<span class="static-badge amber cv-state-badge">CV zlecone</span>', html)
        self.assertIn('<span class="static-badge amber tabular">Zlecono pisanie CV</span>', html)
        self._sprawdz_niegotowa(html, 625, 21, aktywna=True)

        stan = oferta_stan_zywy.znaczki_stanu(w, 625, 21)
        self.assertIn("Zlecono pisanie CV", stan[ow.RODZAJ_ZYWY])
        self.assertIn("CV zlecone", stan["oferta-plakietka"])

    def test_oferta_sprzed_zmiany_zostaje_przy_dotychczasowym_naglowku(self):
        oferty = [
            _oferta(31, "Stara wysoka", "92% (mediana z 3, wstępna)"),
            {**_oferta(32, "Stara średnia", "72% (mediana z 3, wstępna)"), "triaz": "DO_POTWIERDZENIA"},
            _oferta(33, "Stara niska", "55% (mediana z 3, wstępna)"),
        ]
        _, _, s, w = _swiat(self, progi=[80, 65], oferty=oferty)
        self.addCleanup(s.zamknij)

        for nr, ton, podpis in ((31, "fit", "Pasuje"), (32, "confirm", "Do potwierdzenia"), (33, "below", "Poniżej progu")):
            with self.subTest(nr=nr):
                html = oferta_ekran.strona_oferta(w, 625, nr)
                self.assertIn(f'class="score-card {ton}"', html)
                self.assertIn(f'<div class="score-card-label">{podpis}</div>', html)
                self.assertNotIn("Z wymogów", html)
                self.assertNotIn('aria-label="Ocena dopasowania"', html)
                self.assertIn('aria-label="Dokumenty do aplikacji"', html)
                self.assertIn('aria-label="Decyzja i wysyłka"', html)

if __name__ == "__main__":
    unittest.main()
