"""Pula zapytań LinkedIna (D-2026-12-17-02): N naraz, bez przerwy po sukcesie, krótka przerwa tylko po odmowie.

Atrapa sieci (`otworz`) i zegara (przesuwa się tylko przez `spij`), bez prawdziwego czekania. Równoczesność sprawdzają
bariery i warunki z limitem czasu, który służy wyłącznie do wykrycia zakleszczenia.
"""

from __future__ import annotations

import contextlib
import io
import threading
import unittest
import urllib.parse

from atrapy import TERAZ, kontekst
from czujka import pula_linkedin
from czujka.http import Blokada, Http
from czujka.konfiguracja import BladKonfiguracji
from pomoc_frazy import sprawdz
from czujka.pula_linkedin import PulaLinkedin, Statystyki
from czujka.zrodla import linkedin, linkedin_frazy
from test_czujka_http import Odp, blad
from test_czujka_linkedin_rundy import Zegar, karty_html, opis_html

LIMIT_S = 5.0  # tylko wykrycie zakleszczenia


def ust_li(frazy: list[str], **zmiany) -> dict:
    return sprawdz({"portale": {"linkedin": {"kolejnosc": ["g"], "grupy": {"g": frazy}, **zmiany}}}).portale["linkedin"]


def zapytanie_listy(url: str) -> tuple[str, int]:
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    return q["keywords"][0], int(q["start"][0])


class Siec:
    """Atrapa `otworz`: strony listy z `strony[fraza][start]` (numery kart), opisy po numerze; zapisuje kolejność zapytań."""

    def __init__(self, strony: dict, odmowy=None, zegar: Zegar | None = None):
        self.strony = strony
        self.odmowy = odmowy or (lambda url, nr: None)  # (adres, numer próby tego adresu) -> wyjątek/odpowiedź albo None
        self.zegar = zegar
        self.zamek = threading.Lock()
        self.kolejnosc: list[tuple[str, str]] = []
        self.proby: dict[str, int] = {}
        self.aktywne = 0
        self.maks = 0
        self.przed = None  # opcjonalny hak wołany w trakcie zapytania (np. bariera)

    def __call__(self, zapytanie, timeout=None):
        url = zapytanie.full_url
        with self.zamek:
            self.aktywne += 1
            self.maks = max(self.maks, self.aktywne)
            self.proby[url] = self.proby.get(url, 0) + 1
            nr = self.proby[url]
            if url.startswith(linkedin.BAZA_LISTING):
                kw, start = zapytanie_listy(url)
                self.kolejnosc.append(("lista", f"{kw}:{start}"))
            else:
                self.kolejnosc.append(("opis", url.rsplit("/", 1)[1]))
        try:
            if self.przed is not None:
                self.przed(url)
            odmowa = self.odmowy(url, nr)
            if isinstance(odmowa, Exception):
                raise odmowa
            if odmowa is not None:
                return odmowa
            if url.startswith(linkedin.BAZA_LISTING):
                kw, start = zapytanie_listy(url)
                numery = self.strony.get(kw, {}).get(start, [])
                return Odp(karty_html(numery) if numery else "")
            return Odp(opis_html(url.rsplit("/", 1)[1]))
        finally:
            with self.zamek:
                self.aktywne -= 1


def bieg(siec: Siec, ust: dict, stan=None, zegar: Zegar | None = None):
    zegar = zegar or Zegar()
    przerwy: list[float] = []

    def spij(s):
        przerwy.append(s)
        zegar.spij(s)

    http = Http(odstep_s=0, otworz=siec, spij=spij, zegar=zegar)
    k = kontekst(ust, http, stan={} if stan is None else stan)
    return linkedin.zbierz(k), k, przerwy


class TestPula(unittest.TestCase):
    def test_pula_wpuszcza_najwyzej_n_zapytan_naraz(self):
        """12 wątków naraz, N = 5: pięć zapytań trwa, siedem czeka na miejsce, a żadne szóste nie wchodzi."""
        pula = PulaLinkedin(naraz=5)
        zwolnij = threading.Event()
        cond = threading.Condition()
        stan = {"w_zapytaniu": 0, "zgloszone": 0}

        def zapytanie():
            with cond:
                stan["w_zapytaniu"] += 1
                cond.notify_all()
            self.assertTrue(zwolnij.wait(LIMIT_S))
            with cond:
                stan["w_zapytaniu"] -= 1
            return "ok"

        def watek():
            with cond:
                stan["zgloszone"] += 1
                cond.notify_all()
            pula.wykonaj(zapytanie, czekaj=lambda s: None)

        watki = [threading.Thread(target=watek) for _ in range(12)]
        for t in watki:
            t.start()
        with cond:
            self.assertTrue(cond.wait_for(lambda: stan["zgloszone"] == 12 and stan["w_zapytaniu"] == 5, LIMIT_S))
        with pula._cond:  # stan puli: 5 miejsc zajętych, reszta czeka na zwolnienie
            self.assertEqual(pula._aktywne, 5)
        self.assertEqual(stan["w_zapytaniu"], 5)
        zwolnij.set()
        for t in watki:
            t.join(LIMIT_S)
        self.assertEqual(pula.maks_naraz, 5)
        self.assertEqual(pula._aktywne, 0)

    def test_po_sukcesie_brak_przerwy_a_odmowa_wraca_po_zadanej_przerwie(self):
        przerwy: list[float] = []
        odpowiedzi = iter([Blokada("HTTP 429"), Blokada("ściana logowania"), "treść"])

        def zapytanie():
            o = next(odpowiedzi)
            if isinstance(o, Exception):
                raise o
            return o

        stat = Statystyki(zegar=lambda: 0.0)
        pula = PulaLinkedin(naraz=5, przerwa_po_odmowie_s=7, odmow_pod_rzad=20)
        self.assertEqual(pula.wykonaj(zapytanie, czekaj=przerwy.append, stat=stat), "treść")
        self.assertEqual(przerwy, [7.0, 7.0])
        self.assertEqual(pula.wykonaj(lambda: "dalej", czekaj=przerwy.append, stat=stat), "dalej")
        self.assertEqual(przerwy, [7.0, 7.0])  # po sukcesie nic nie dochodzi
        self.assertEqual((stat.zapytania, stat.odmowy, stat.najdluzsza_seria), (4, 2, 2))

    def test_odmowy_pod_rzad_koncza_zapytanie_ostatnia_odmowa(self):
        przerwy: list[float] = []
        proby = []

        def zapytanie():
            proby.append(1)
            raise Blokada(f"HTTP 429 próba {len(proby)}")

        pula = PulaLinkedin(odmow_pod_rzad=20, przerwa_po_odmowie_s=3)
        with self.assertRaisesRegex(Blokada, "próba 20"):
            pula.wykonaj(zapytanie, czekaj=przerwy.append)
        self.assertEqual(len(proby), 20)
        self.assertEqual(przerwy, [3.0] * 19)


class TestBiegLinkedinZPula(unittest.TestCase):
    def test_n5_daje_najwyzej_5_zapytan_w_tej_samej_chwili(self):
        """10 fraz, N = 5: pierwszych pięć zapytań czeka na siebie (dowód równoczesności), a więcej niż 5 naraz nie ma nigdy."""
        frazy = [f"f{i}" for i in range(10)]
        siec = Siec({f: {0: [1000 + i]} for i, f in enumerate(frazy)})
        bariera = threading.Barrier(5, timeout=LIMIT_S)
        licznik = {"n": 0}
        zamek = threading.Lock()

        def przed(_url):
            with zamek:
                licznik["n"] += 1
                pierwsze = licznik["n"] <= 5
            if pierwsze:
                bariera.wait()

        siec.przed = przed
        w, k, przerwy = bieg(siec, ust_li(frazy, zapytan_naraz=5))
        self.assertFalse(w.przerwany, w.bledy)
        self.assertEqual(siec.maks, 5)
        self.assertEqual(k.pula.maks_naraz, 5)
        self.assertEqual(len(w.oferty), 10)
        self.assertEqual(przerwy, [])  # po udanych zapytaniach żadnej przerwy

    def test_odmowa_wraca_po_przerwie_z_ustawien_dla_403_429_i_sciany_logowania(self):
        for nazwa, odmowa in (
            ("403", lambda: blad(403)),
            ("429", lambda: blad(429)),
            ("ściana logowania", lambda: Odp("<html>authwall</html>", "https://www.linkedin.com/authwall?x")),
        ):
            with self.subTest(nazwa):
                def odmowy(url, nr):
                    return odmowa() if url.startswith(linkedin.BAZA_LISTING) and "start=0" in url and nr <= 2 else None

                siec = Siec({"f1": {0: [11]}}, odmowy)
                w, _, przerwy = bieg(siec, ust_li(["f1"], zapytan_naraz=5, przerwa_po_odmowie_s=9))
                self.assertFalse(w.przerwany, w.bledy)
                self.assertEqual(przerwy, [9.0, 9.0])
                self.assertEqual([o["job_id"] for o in w.oferty], ["11"])
                self.assertIn("odmów: 2, najdłuższa seria odmów: 2", w.podsumowanie)

    def test_20_odmow_pod_rzad_przerywa_bieg(self):
        def odmowy(url, nr):
            return blad(429) if url.startswith(linkedin.BAZA_LISTING) and "keywords=f2" in url else None

        siec = Siec({"f1": {0: [21]}, "f2": {0: [22]}}, odmowy)
        w, k, przerwy = bieg(siec, ust_li(["f1", "f2"], zapytan_naraz=2))
        self.assertTrue(w.przerwany)
        self.assertTrue(any("lista przerwana" in b and "seeMoreJobPostings" in b for b in w.bledy), w.bledy)
        proby_f2 = [n for url, n in siec.proby.items() if "keywords=f2" in url]
        self.assertEqual(proby_f2, [20])
        self.assertEqual(przerwy, [3.0] * 19)
        self.assertNotIn("f2", linkedin_frazy.wpisy_frazy((k.stan["linkedin"]["grupy"]).get("g")))
        self.assertIn("najdłuższa seria odmów: 20", w.podsumowanie)

    def test_kolejnosc_rund_przy_n_wiekszym_od_1(self):
        """N = 3, 8 fraz po 3 strony: pula bierze stronę 2 żadnej frazy przed stroną 1 wszystkich fraz; strony frazy po kolei.

        Kolejność wzięcia z kolejki (pod zamkiem biegu); samo wysłanie zapytań z trzech wątków może się przeplatać."""
        frazy = [f"f{i}" for i in range(8)]
        strony = {f: {0: [100 * i + 1], 10: [100 * i + 2], 20: [100 * i + 3]} for i, f in enumerate(frazy)}
        siec = Siec(strony)
        w, k, _ = bieg(siec, ust_li(frazy, zapytan_naraz=3))
        self.assertFalse(w.przerwany, w.bledy)
        listy = [f"{f}:{nr * 10}" for f, nr in k.kolejka_linkedin.wziete]
        self.assertEqual(sorted(listy), sorted(z for r, z in siec.kolejnosc if r == "lista"))
        pierwsze = [i for i, z in enumerate(listy) if z.endswith(":0")]
        dalsze = [i for i, z in enumerate(listy) if not z.endswith(":0")]
        self.assertEqual([listy[i].split(":")[0] for i in pierwsze], frazy)  # strona 1 w kolejności fraz
        self.assertLess(max(pierwsze), min(dalsze))
        for f in frazy:
            self.assertEqual([z for z in listy if z.split(":")[0] == f], [f"{f}:0", f"{f}:10", f"{f}:20", f"{f}:30"])
        self.assertEqual(len(w.oferty), 24)
        self.assertEqual(set(linkedin_frazy.wpisy_frazy(k.stan["linkedin"]["grupy"]["g"])), set(frazy))

    def test_ta_sama_oferta_z_dwoch_fraz_pobrana_raz(self):
        siec = Siec({"f1": {0: [501, 502]}, "f2": {0: [502, 503]}, "f3": {0: [501, 503]}})
        w, _, _ = bieg(siec, ust_li(["f1", "f2", "f3"], zapytan_naraz=5))
        opisy = [z for r, z in siec.kolejnosc if r == "opis"]
        self.assertEqual(sorted(opisy), ["501", "502", "503"])
        self.assertEqual(sorted(o["job_id"] for o in w.oferty), ["501", "502", "503"])

    def test_n1_daje_dzisiejszy_wynik_bez_przerw_a_n5_te_same_oferty_i_znaczniki(self):
        strony = {"f1": {0: [1001, 1002], 10: [1003]}, "f2": {0: [2001]}, "f3": {0: [3001], 10: [3002], 20: [3003]}}
        siec1 = Siec(strony)
        w1, k1, przerwy1 = bieg(siec1, ust_li(["f1", "f2", "f3"], zapytan_naraz=1))
        self.assertEqual(przerwy1, [])
        self.assertEqual(
            siec1.kolejnosc,
            [
                ("lista", "f1:0"), ("opis", "1001"), ("opis", "1002"),
                ("lista", "f2:0"), ("opis", "2001"),
                ("lista", "f3:0"), ("opis", "3001"),
                ("lista", "f1:10"), ("opis", "1003"),
                ("lista", "f2:10"),
                ("lista", "f3:10"), ("opis", "3002"),
                ("lista", "f1:20"),
                ("lista", "f3:20"), ("opis", "3003"),
                ("lista", "f3:30"),
            ],
        )  # dawna kolejność rund: strona 1 każdej frazy, potem 2, a opisy zaraz po swojej stronie
        self.assertTrue(w1.podsumowanie.startswith(
            "LinkedIn: strona 1 z 3 fraz, strona 2 z 3, strona 3 z 2, strona 4 z 1; przeczytane do końca: 3 frazy"
        ))
        w5, k5, przerwy5 = bieg(Siec(strony), ust_li(["f1", "f2", "f3"], zapytan_naraz=5))
        self.assertEqual(przerwy5, [])
        self.assertEqual(sorted(o["job_id"] for o in w5.oferty), sorted(o["job_id"] for o in w1.oferty))
        self.assertEqual(
            set(linkedin_frazy.wpisy_frazy(k5.stan["linkedin"]["grupy"]["g"])),
            set(linkedin_frazy.wpisy_frazy(k1.stan["linkedin"]["grupy"]["g"])),
        )

    def test_podsumowanie_podaje_zapytania_odmowy_serie_i_czasy_list_oraz_opisow(self):
        zegar = Zegar()

        def odmowy(url, nr):
            zegar.spij(2 if url.startswith(linkedin.BAZA_LISTING) else 1)  # samo zapytanie: lista 2 s, opis 1 s
            return blad(429) if "keywords=f1" in url and "start=0" in url and nr == 1 else None

        siec = Siec({"f1": {0: [61, 62]}}, odmowy)
        w, _, _ = bieg(siec, ust_li(["f1"], zapytan_naraz=1, przerwa_po_odmowie_s=3), zegar=zegar)
        # listy: 429 (2 s) + przerwa 3 s + strona 1 (2 s) + pusta strona 2 (2 s) = 9 s; opisy: 2 x 1 s
        self.assertIn("zapytań: 5, odmów: 1, najdłuższa seria odmów: 1, czas list: 9 s, czas opisów: 2 s", w.podsumowanie)


class TestWycofaneKlucze(unittest.TestCase):
    def test_tempo_s_i_backoff_s_daja_ostrzezenie_i_nic_nie_zmieniaja(self):
        pula_linkedin._ostrzez.cache_clear()
        bl = io.StringIO()
        with contextlib.redirect_stderr(bl):
            ust = ust_li(["f1"], tempo_s=[30, 60], backoff_s=[120, 240], zapytan_naraz=1)
        self.assertIn("portale.linkedin.tempo_s jest wycofany", bl.getvalue())
        self.assertIn("portale.linkedin.backoff_s jest wycofany", bl.getvalue())
        self.assertNotIn("tempo_s", ust)
        self.assertNotIn("backoff_s", ust)
        siec = Siec({"f1": {0: [71, 72]}}, lambda url, nr: blad(429) if "start=10" in url and nr == 1 else None)
        w, _, przerwy = bieg(siec, ust)
        self.assertFalse(w.przerwany, w.bledy)
        self.assertEqual(przerwy, [3.0])  # bez tempa po sukcesach; po odmowie przerwa puli, nie backoff_s
        self.assertEqual(ust, ust_li(["f1"], zapytan_naraz=1))

    def test_liczby_puli_spoza_granic_panelu_to_blad_konfiguracji(self):
        for klucz, zla in (("zapytan_naraz", 0), ("zapytan_naraz", 21), ("przerwa_po_odmowie_s", 601),
                           ("przerwa_po_odmowie_s", -1), ("odmow_pod_rzad", 0), ("odmow_pod_rzad", 1001), ("zapytan_naraz", 2.5)):
            with self.subTest(klucz=klucz, zla=zla), self.assertRaises(BladKonfiguracji):
                ust_li(["f1"], **{klucz: zla})


if __name__ == "__main__":
    unittest.main()
