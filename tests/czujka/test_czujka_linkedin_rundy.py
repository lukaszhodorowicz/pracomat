"""Testy czytania LinkedIna rundami (strona 1 każdej frazy, potem 2 itd.) z zapisem po każdej stronie.

Wszystkie testy używają atrapy sieci i fałszywego zegara (bez prawdziwego czekania ani zapytań w sieć).
"""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import sqlite3
import tempfile
import unittest
import urllib.parse
from pathlib import Path

from atrapy import TERAZ, AtrapaHttp, kontekst
from czujka import uruchom, zapis
from czujka.http import Blokada, Http
from czujka.konfiguracja import DOMYSLNE
from pomoc_frazy import sprawdz
from czujka.zrodla import linkedin, linkedin_frazy
from test_czujka_http import Odp


class Zegar:
    """Fałszywy zegar testowy: `spij` i `przesun` przesuwają czas bez prawdziwego czekania."""

    def __init__(self, start: float = 0.0):
        self.t = start

    def spij(self, s: float) -> None:
        self.t += s

    def przesun(self, s: float) -> None:
        self.t += s

    def __call__(self) -> float:
        return self.t


def karty_html(numery: list[int], tytul: str = "AI Consultant") -> str:
    """Syntetyczny HTML listingu LinkedIna z podanymi numerami ofert (zmyślone firmy)."""
    return "".join(
        f'<li><div data-entity-urn="urn:li:jobPosting:{nr}"><a class="base-card__full-link" '
        f'href="https://www.linkedin.com/jobs/view/{nr}"></a>'
        f'<h3 class="base-search-card__title">{tytul} {nr}</h3>'
        f'<h4 class="base-search-card__subtitle">SpółkaTest {nr}</h4>'
        f'<span class="job-search-card__location">Poland</span>'
        f'<time datetime="2026-11-06"></time></div></li>'
        for nr in numery
    )


def opis_html(nr: str = "1") -> str:
    return f'<div class="show-more-less-html__markup">Pełny opis stanowiska automatyzacji AI numer {nr}.</div>'


def ust_linkedin(grupy: dict[str, list[str]], **zmiany) -> dict:
    surowe = {
        "kolejnosc": list(grupy),
        "grupy": grupy,
        "zapytan_naraz": 1,
        "odmow_pod_rzad": 1,
        **zmiany,
    }
    return sprawdz({"portale": {"linkedin": surowe}}).portale["linkedin"]


def toml_linkedin(katalog: Path, grupy: dict[str, list[str]], **zmiany) -> Path:
    sekcje = "".join(
        f"[portale.{n}]\nwlaczony = false\n" for n in DOMYSLNE if n != "linkedin"
    )
    kolejnosc = json.dumps(list(grupy))
    grupy_toml = "".join(f"{g} = {json.dumps(lst)}\n" for g, lst in grupy.items())
    dodatki = ""
    for klucz, wart in zmiany.items():
        dodatki += f"{klucz} = {json.dumps(wart)}\n"
    plik = katalog / "czujka.toml"
    plik.write_text(
        f'[magazyn]\nplik = "{katalog}/oferty.db"\n[stan]\nplik = "{katalog}/stan.json"\n'
        f'[powiadomienie]\nplik = "{katalog}/powiadomienia.txt"\n'
        f"[portale.linkedin]\nwlaczony = true\nkolejnosc = {kolejnosc}\n"
        f"zapytan_naraz = 1\nodmow_pod_rzad = 1\n{dodatki}"
        f"[portale.linkedin.grupy]\n{grupy_toml}{sekcje}",
        encoding="utf-8",
    )
    return plik


def wiersze_db(katalog: Path) -> list[tuple]:
    sciezka = katalog / "oferty.db"
    if not sciezka.is_file():
        return []
    with sqlite3.connect(sciezka) as db:
        return db.execute(
            "SELECT job_id, tytul, opis FROM oferty ORDER BY id"
        ).fetchall()


class TestLinkedinRundy(unittest.TestCase):
    def test_limit_na_40_stron_czyta_strone_1_kazdej_z_40_fraz(self):
        """Przy limicie czasu na 40 stron każda z 40 fraz ma przeczytaną stronę 1, zanim zacznie się runda 2."""
        frazy = [f"fraza-{i:02d}" for i in range(1, 41)]
        grupy = {"g1": frazy[:20], "g2": frazy[20:]}
        odwiedzone: list[tuple[str, int]] = []
        zegar = Zegar()

        def otworz(zapytanie, timeout=None):
            zegar.przesun(4)  # samo zapytanie trwa 4 s zegara testu; przerw między zapytaniami nie ma
            url = zapytanie.full_url
            if url.startswith(linkedin.BAZA_LISTING):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                kw, start = q["keywords"][0], int(q["start"][0])
                odwiedzone.append((kw, start))
                idx = int(kw.split("-")[1])
                if start < 30:
                    return Odp(karty_html([idx * 1000 + start + 1]))
                return Odp("")
            if url.startswith(linkedin.BAZA_OFERTA):
                return Odp(opis_html(url.rsplit("/", 1)[1]))
            raise AssertionError(f"nieznany adres: {url}")

        # Każda strona (1 listing + 1 opis) to 2 zapytania po 4 s = 8 s; jeden wątek (dawny wynik bez przerw).
        # 40 stron = 320 s; budżet 320 s starcza na całą rundę 1 (40 stron), a ucina rundę 2.
        http = Http(odstep_s=0, otworz=otworz, spij=zegar.spij, zegar=zegar)
        http.ustaw_budzet(320.0)
        k = kontekst(ust_linkedin(grupy), http, stan={})
        w = linkedin.zbierz(k)

        self.assertTrue(w.przerwany)
        strona1 = [kw for kw, start in odwiedzone if start == 0]
        self.assertEqual(strona1, frazy)
        self.assertEqual(len(w.oferty), 40)
        self.assertIn("strona 1 z 40 fraz", w.podsumowanie)
        self.assertIn("przeczytane do końca: 0 fraz", w.podsumowanie)

    def test_przerwanie_w_rundzie_2_zostawia_zapisane_oferty_i_brak_znacznikow_niedoczytanych(self):
        """Przerwanie w rundzie 2 zostawia oferty w bazie, znaczniki tylko fraz doczytanych, a kolejny bieg nie pobiera opisów powtórnie."""
        # f1 kończy się na stronie 2 (pusta), f2 ma jeszcze stronę 3, f3 rzuca blokadę w rundzie 2.
        strony_danych = {
            "f1": {0: [101, 102, 103], 10: []},
            "f2": {0: [201, 202, 203], 10: [211, 212], 20: []},
            "f3": {0: [301, 302], 10: [311], 20: []},
        }
        pobrane_opisy_bieg1: list[str] = []
        pobrane_opisy_bieg2: list[str] = []
        zapisy_porcji: list[int] = []

        with tempfile.TemporaryDirectory() as kat:
            k_kat = Path(kat)
            cfg = toml_linkedin(k_kat, {"g": ["f1", "f2", "f3"]}, min_probka=5)

            def otworz_bieg1(zapytanie, timeout=None):
                url = zapytanie.full_url
                if url.startswith(linkedin.BAZA_LISTING):
                    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                    kw, start = q["keywords"][0], int(q["start"][0])
                    if kw == "f3" and start == 10:
                        raise Blokada("HTTP 429")
                    numery = strony_danych[kw].get(start, [])
                    return Odp(karty_html(numery) if numery else "")
                if url.startswith(linkedin.BAZA_OFERTA):
                    jid = url.rsplit("/", 1)[1]
                    pobrane_opisy_bieg1.append(jid)
                    return Odp(opis_html(jid))
                raise AssertionError(url)

            ust = uruchom.wczytaj(cfg)
            magazyn, znane = uruchom.otworz_magazyn(ust, tylko_odczyt=False)
            stan: dict = {}
            znane_chr = zapis.ZnaneKlucze(znane)
            sesja = zapis.SesjaZapisu(
                magazyn, znane_chr, stan, ust.plik_stanu,
                po_zapisie_porcji=lambda _t, _p, ile: zapisy_porcji.append(ile),
            )
            http1 = Http(odstep_s=0, otworz=otworz_bieg1, spij=lambda s: None, zegar=Zegar())
            wyniki1 = uruchom.zbierz_portale(ust, znane_chr, stan, TERAZ, http1, sesja=sesja)
            w1 = wyniki1[0]

            self.assertTrue(w1.przerwany)
            # Zapis szedł porcjami w trakcie biegu (nie dopiero na końcu)
            self.assertGreaterEqual(len(zapisy_porcji), 2)
            ids_po_1 = {r[0] for r in wiersze_db(k_kat)}
            # f1 str1 (3), f2 str1 (3), f3 str1 (2), f2 str2 (2) -> 10 ofert zapisanych
            self.assertEqual(ids_po_1, {"101", "102", "103", "201", "202", "203", "301", "302", "211", "212"})
            # Znacznik ma TYLKO f1 (przeczytana do końca w rundzie 2); niedoczytane f2 i f3 nie mają znacznika
            frazy_w_stanie = linkedin_frazy.wpisy_frazy(stan["linkedin"]["grupy"].get("g"))
            self.assertEqual(set(frazy_w_stanie), {"f1"})
            self.assertNotIn("ostatni_sukces", stan["linkedin"]["grupy"]["g"])

            # Drugi bieg (bez blokady): nie pobiera ponownie opisów ofert już zapisanych w bazie!
            def otworz_bieg2(zapytanie, timeout=None):
                url = zapytanie.full_url
                if url.startswith(linkedin.BAZA_LISTING):
                    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                    kw, start = q["keywords"][0], int(q["start"][0])
                    numery = strony_danych[kw].get(start, [])
                    return Odp(karty_html(numery) if numery else "")
                if url.startswith(linkedin.BAZA_OFERTA):
                    jid = url.rsplit("/", 1)[1]
                    pobrane_opisy_bieg2.append(jid)
                    return Odp(opis_html(jid))
                raise AssertionError(url)

            magazyn2, znane2 = uruchom.otworz_magazyn(ust, tylko_odczyt=False)
            znane_chr2 = zapis.ZnaneKlucze(znane2)
            sesja2 = zapis.SesjaZapisu(magazyn2, znane_chr2, stan, ust.plik_stanu)
            http2 = Http(odstep_s=0, otworz=otworz_bieg2, spij=lambda s: None, zegar=Zegar())
            wyniki2 = uruchom.zbierz_portale(
                ust, znane_chr2, stan, TERAZ + dt.timedelta(hours=1), http2, sesja=sesja2
            )
            w2 = wyniki2[0]

            self.assertFalse(w2.przerwany)
            # Tylko jedyna nowa oferta z rundy 2 f3 (311) wymagała pobrania opisu!
            self.assertEqual(pobrane_opisy_bieg2, ["311"])
            self.assertEqual(set(linkedin_frazy.wpisy_frazy(stan["linkedin"]["grupy"]["g"])), {"f1", "f2", "f3"})
            self.assertEqual(len(wiersze_db(k_kat)), 11)

    def test_bieg_bez_limitu_daje_ten_sam_zbior_ofert_co_fraza_po_frazie(self):
        """Bieg bez limitu daje dokładnie ten sam zbiór ofert, liczbę pobranych i odrzuceń co czytanie fraza po frazie."""
        grupy = {"g1": ["f1", "f2"], "g2": ["f3"]}
        # Nakładające się oferty między frazami (wspólny numer 1005 i 2002) oraz zakazany tytuł (Intern)
        strony = {
            "f1": {
                0: [(1001, "AI Consultant"), (1002, "Intern AI"), (1005, "AI Automation Lead")],
                10: [(1011, "AI Architect"), (2002, "Automation Manager")],
            },
            "f2": {
                0: [(1005, "AI Automation Lead"), (2001, "AI Strategist"), (2002, "Automation Manager")],
                10: [(2011, "AI Ops Specialist")],
                20: [(2021, "AI Solution Consultant")],
            },
            "f3": {
                0: [(3001, "AI Consultant"), (1011, "AI Architect"), (3002, "Junior Intern")],
            },
        }

        def strona_html(kw: str, start: int) -> str:
            pozycje = strony.get(kw, {}).get(start, [])
            return "".join(
                f'<li><div data-entity-urn="urn:li:jobPosting:{nr}"><a class="base-card__full-link" '
                f'href="https://www.linkedin.com/jobs/view/{nr}"></a>'
                f'<h3 class="base-search-card__title">{tytul}</h3>'
                f'<h4 class="base-search-card__subtitle">Spółka {nr}</h4>'
                f'<span class="job-search-card__location">Poland</span>'
                f'<time datetime="2026-11-06"></time></div></li>'
                for nr, tytul in pozycje
            )

        def trasy():
            return [
                (linkedin.BAZA_LISTING, lambda u, p, d: strona_html(p["keywords"], p["start"])),
                (linkedin.BAZA_OFERTA, lambda u, p, d: opis_html(u.rsplit("/", 1)[1])),
            ]

        ust = ust_linkedin(grupy)
        # 1. Referencja fraza po frazie przez `lista_grupy`
        http_seq = AtrapaHttp(trasy())
        k_seq = kontekst(ust, http_seq, stan={})
        w_seq = linkedin.Wynik("linkedin")
        widz_seq: set = set()
        karty_seq: list = []
        for g in ust["kolejnosc"]:
            karty_g, _, _ = linkedin.lista_grupy(k_seq, w_seq, g, 7200, ust["grupy"][g], widz_seq)
            karty_seq.extend(karty_g)
        ids_seq = {c["job_id"] for c in karty_seq}

        # 2. Nowy bieg rundami przez `zbierz`
        http_rnd = AtrapaHttp(trasy())
        k_rnd = kontekst(ust, http_rnd, stan={})
        w_rnd = linkedin.zbierz(k_rnd)
        ids_rnd = {o["job_id"] for o in w_rnd.oferty}

        self.assertFalse(w_rnd.przerwany)
        self.assertEqual(ids_rnd, ids_seq)
        self.assertEqual(w_rnd.pobrane, w_seq.pobrane)
        self.assertEqual(w_rnd.odrzucone, w_seq.odrzucone)
        # Kolejność zapytań jest rundami: najpierw wszystkie start=0, potem start=10, potem start=20
        zapytania_listy = [(p["keywords"], p["start"]) for u, p, _ in http_rnd.zapytania if u.startswith(linkedin.BAZA_LISTING)]
        self.assertEqual(zapytania_listy[:3], [("f1", 0), ("f2", 0), ("f3", 0)])
        self.assertEqual(zapytania_listy[3:6], [("f1", 10), ("f2", 10), ("f3", 10)])

    def test_przesuniecie_listy_o_trzy_oferty_miedzy_rundami_nie_gubi_zadnej(self):
        """3 nowe oferty dodane w trakcie biegu przesuwają listę: powtórzone nie liczą się drugi raz i żadna nie ginie."""
        # Wyjściowa lista 23 ofert (1001..1023)
        lista_poczatkowa = list(range(1001, 1024))
        # Po rundzie 1 na początek wskakują 3 nowe oferty (9001, 9002, 9003) -> przesuwają listę o 3 w dół
        lista_po_przesunieciu = [9001, 9002, 9003] + lista_poczatkowa
        runda_f1 = {"n": 0}

        def lista(url, p, d):
            start = p["start"]
            if p["keywords"] == "f1":
                if start == 0:
                    runda_f1["n"] = 1
                    zrodlo = lista_poczatkowa
                else:
                    runda_f1["n"] = 2
                    zrodlo = lista_po_przesunieciu
                wycinek = zrodlo[start : start + 10]
                return karty_html(wycinek) if wycinek else ""
            return ""

        http = AtrapaHttp([
            (linkedin.BAZA_LISTING, lista),
            (linkedin.BAZA_OFERTA, lambda u, p, d: opis_html(u.rsplit("/", 1)[1])),
        ])
        k = kontekst(ust_linkedin({"g": ["f1", "f2"]}), http, stan={})
        w = linkedin.zbierz(k)

        self.assertFalse(w.przerwany)
        zebrane_ids = [int(o["job_id"]) for o in w.oferty]
        # Każda z 23 wyjściowych ofert została zebrana dokładnie raz (żadna nie zginęła ani nie powtórzyła się)
        self.assertEqual(sorted(zebrane_ids), lista_poczatkowa)
        self.assertEqual(len(zebrane_ids), 23)
        self.assertEqual(w.pobrane, 23)
        opisy_urls = [u for u, _, _ in http.zapytania if u.startswith(linkedin.BAZA_OFERTA)]
        self.assertEqual(len(opisy_urls), 23)

    def test_okno_f_tpr_wydluza_sie_o_czas_ktory_uplynal_w_biegu(self):
        """f_TPR liczy się od stałej chwili startu: w trakcie długiego biegu rośnie o czas, który upłynął."""
        zegar = Zegar(start=100.0)
        zapisane_tpr: list[tuple[str, int, str]] = []

        def otworz(zapytanie, timeout=None):
            url = zapytanie.full_url
            if url.startswith(linkedin.BAZA_LISTING):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                kw, start, tpr = q["keywords"][0], int(q["start"][0]), q["f_TPR"][0]
                zapisane_tpr.append((kw, start, tpr))
                if start == 0:
                    # Symuluj 30 minut pracy między rundą 1 a rundą 2
                    zegar.przesun(900.0)
                    return Odp(karty_html([7001 if kw == "f1" else 7002]))
                return Odp("")
            if url.startswith(linkedin.BAZA_OFERTA):
                return Odp(opis_html("1"))
            raise AssertionError(url)

        # f1 miała znacznik sprzed 24h+ -> bazowe_tpr = sufit 86400; f2 bez znacznika -> zasiew 7200
        stan = {
            "linkedin": {
                "grupy": {"g": {"frazy": {"f1": (TERAZ - dt.timedelta(hours=30)).isoformat(timespec="seconds")}}},
                "cisza_biegi": 0,
            }
        }
        http = Http(odstep_s=0, otworz=otworz, spij=zegar.spij, zegar=zegar)
        k = kontekst(ust_linkedin({"g": ["f1", "f2"]}), http, stan=stan)
        w = linkedin.zbierz(k)

        self.assertFalse(w.przerwany)
        # f2 (bez wpisu) idzie pierwsza w rundzie 1 (t=0 -> r7200), f1 druga (t=900 -> r87300)
        # W rundzie 2: f2 ma t=1800 -> r9000, f1 ma t=1800 -> r88200 (nawet ponad sufit 86400, stała granica!)
        po_parze = {(kw, start): int(tpr[1:]) for kw, start, tpr in zapisane_tpr}
        self.assertEqual(po_parze[("f2", 0)], 7200)
        self.assertEqual(po_parze[("f1", 0)], 86400 + 900)
        self.assertEqual(po_parze[("f2", 10)], 7200 + 1800)
        self.assertEqual(po_parze[("f1", 10)], 86400 + 1800)

    def test_zepsuty_parser_niczego_nie_zapisuje_mimo_rund_i_zapisu_po_stronie(self):
        """Bezpiecznik parsera (min_probka, prog_pustych) działa przed zapisem na grupie fraz."""
        with tempfile.TemporaryDirectory() as kat:
            k_kat = Path(kat)
            cfg = toml_linkedin(k_kat, {"g": ["f1", "f2"]}, min_probka=5, prog_pustych=0.5)

            def otworz(zapytanie, timeout=None):
                url = zapytanie.full_url
                if url.startswith(linkedin.BAZA_LISTING):
                    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                    kw, start = q["keywords"][0], int(q["start"][0])
                    if start != 0:
                        return Odp("")
                    return Odp(karty_html([6001, 6002] if kw == "f1" else [6003, 6004, 6005, 6006]))
                if url.startswith(linkedin.BAZA_OFERTA):
                    nr = int(url.rsplit("/", 1)[1])
                    return Odp(opis_html(str(nr)) if nr in (6001, 6002) else "<html>pusto</html>")
                raise AssertionError(url)

            http = Http(odstep_s=0, otworz=otworz, spij=lambda s: None, zegar=Zegar())
            wy, bl = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(wy), contextlib.redirect_stderr(bl):
                kod = uruchom.main(["--config", str(cfg)], teraz=TERAZ, http=http)

            self.assertEqual(kod, 3)
            self.assertIn("parser pękł", bl.getvalue())
            self.assertEqual(wiersze_db(k_kat), [])
            stan = json.loads((k_kat / "stan.json").read_text(encoding="utf-8"))
            self.assertEqual(stan["linkedin"]["grupy"], {})

    def test_max_stron_na_fraze_ogranicza_liczbe_rund_i_stawia_znacznik(self):
        """max_stron_na_fraze dotyczy tej samej liczby stron co dotąd i kończy frazę na ostatniej dozwolonej stronie."""
        zapytane_starty: dict[str, list[int]] = {"f1": [], "f2": []}

        def lista(url, p, d):
            kw, start = p["keywords"], p["start"]
            zapytane_starty[kw].append(start)
            baza = 80000 if kw == "f1" else 90000
            return karty_html([baza + start + 1])

        http = AtrapaHttp([
            (linkedin.BAZA_LISTING, lista),
            (linkedin.BAZA_OFERTA, lambda u, p, d: opis_html("1")),
        ])
        k = kontekst(ust_linkedin({"g": ["f1", "f2"]}, max_stron_na_fraze=3), http, stan={})
        w = linkedin.zbierz(k)

        self.assertFalse(w.przerwany)
        self.assertEqual(zapytane_starty, {"f1": [0, 10, 20], "f2": [0, 10, 20]})
        self.assertEqual(len(w.oferty), 6)
        self.assertEqual(set(linkedin_frazy.wpisy_frazy(k.stan["linkedin"]["grupy"]["g"])), {"f1", "f2"})
        self.assertEqual(
            w.podsumowanie.split("; zapytań")[0],
            "LinkedIn: strona 1 z 2 fraz, strona 2 z 2, strona 3 z 2; przeczytane do końca: 2 frazy",
        )

    def test_dziennik_jedno_zdanie_wypisywane_przez_uruchom_i_format_przykladu(self):
        """Format zdania podsumowania rund odpowiada wymaganiu i trafia na wyjście `czujka.uruchom`."""
        self.assertEqual(
            linkedin_frazy.podsumowanie_rund([40, 40, 22], 31),
            "LinkedIn: strona 1 z 40 fraz, strona 2 z 40, strona 3 z 22; przeczytane do końca: 31 fraz",
        )
        self.assertEqual(
            linkedin_frazy.podsumowanie_rund([1], 1),
            "LinkedIn: strona 1 z 1 frazy; przeczytane do końca: 1 fraza",
        )
        self.assertEqual(
            linkedin_frazy.podsumowanie_rund([], 0),
            "LinkedIn: 0 stron; przeczytane do końca: 0 fraz",
        )
        with tempfile.TemporaryDirectory() as kat:
            k_kat = Path(kat)
            cfg = toml_linkedin(k_kat, {"g": ["f1", "f2"]}, min_probka=1)

            def otworz(zapytanie, timeout=None):
                url = zapytanie.full_url
                if url.startswith(linkedin.BAZA_LISTING):
                    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                    kw, start = q["keywords"][0], int(q["start"][0])
                    if start == 0:
                        return Odp(karty_html([5101 if kw == "f1" else 5201]))
                    if start == 10 and kw == "f2":
                        return Odp(karty_html([5202]))
                    return Odp("")
                return Odp(opis_html("1"))

            http = Http(odstep_s=0, otworz=otworz, spij=lambda s: None, zegar=Zegar())
            wy, bl = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(wy), contextlib.redirect_stderr(bl):
                kod = uruchom.main(["--config", str(cfg)], teraz=TERAZ, http=http)
            self.assertEqual(kod, 0)
            self.assertIn(
                "LinkedIn: strona 1 z 2 fraz, strona 2 z 2, strona 3 z 1; przeczytane do końca: 2 frazy",
                wy.getvalue(),
            )

    def test_opisy_pobieraja_sie_zaraz_po_kazdej_stronie_przed_kolejna_fraza(self):
        """Opisy nowych ofert pobierają się bezpośrednio po stronie, zanim pójdzie zapytanie o następną frazę."""
        kolejnosc: list[tuple[str, str]] = []

        def lista(url, p, d):
            kw, start = p["keywords"], p["start"]
            kolejnosc.append(("lista", f"{kw}:{start}"))
            if start == 0:
                return karty_html([1001 if kw == "f1" else 2001])
            return ""

        def oferta_odp(url, p, d):
            jid = url.rsplit("/", 1)[1]
            kolejnosc.append(("opis", jid))
            return opis_html(jid)

        http = AtrapaHttp([(linkedin.BAZA_LISTING, lista), (linkedin.BAZA_OFERTA, oferta_odp)])
        k = kontekst(ust_linkedin({"g": ["f1", "f2"]}), http, stan={})
        w = linkedin.zbierz(k)

        self.assertFalse(w.przerwany)
        self.assertEqual(
            kolejnosc,
            [
                ("lista", "f1:0"),
                ("opis", "1001"),
                ("lista", "f2:0"),
                ("opis", "2001"),
                ("lista", "f1:10"),
                ("lista", "f2:10"),
            ],
        )

    def test_rezerwa_obejmuje_najwyzej_jedna_strone(self):
        """Rezerwa na opisy dotyczy jednej strony, więc bieg z 3 stronami po 5 kart nie ucina się przedwcześnie."""
        zegar = Zegar()

        def otworz(zapytanie, timeout=None):
            zegar.przesun(4)  # samo zapytanie trwa 4 s zegara testu
            url = zapytanie.full_url
            if url.startswith(linkedin.BAZA_LISTING):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                start = int(q["start"][0])
                if start < 30:
                    return Odp(karty_html(list(range(4000 + start, 4000 + start + 5))))
                return Odp("")
            return Odp(opis_html("1"))

        # 3 strony x 5 kart = 15 kart; rezerwa dla 15 kart naraz to 15*3=45 s, a dla jednej strony 5*3=15 s;
        # rzeczywisty czas 3 stron to 18 zapytań * 4 s = 72 s (plus pusta 4. strona).
        # Przy budżecie 100 s bieg rundami kończy wszystkie 3 strony (i pustą 4.) bez przerwania!
        http = Http(odstep_s=0, otworz=otworz, spij=zegar.spij, zegar=zegar)
        http.ustaw_budzet(100.0)
        k = kontekst(ust_linkedin({"g": ["f1"]}), http, stan={})
        w = linkedin.zbierz(k)

        self.assertFalse(w.przerwany)
        self.assertEqual(len(w.oferty), 15)

    def test_powtorka_calej_strony_konczy_fraze_i_stawia_znacznik(self):
        """Strona bez żadnych nowych numerów (endpoint przewija w kółko) kończy frazę w tej rundzie."""
        def lista(url, p, d):
            # Na stronie 1 i 2 zwraca dokładnie te same 3 numery -> strona 2 kończy frazę
            return karty_html([3101, 3102, 3103])

        http = AtrapaHttp([
            (linkedin.BAZA_LISTING, lista),
            (linkedin.BAZA_OFERTA, lambda u, p, d: opis_html(u.rsplit("/", 1)[1])),
        ])
        k = kontekst(ust_linkedin({"g": ["f1"]}), http, stan={})
        w = linkedin.zbierz(k)

        self.assertFalse(w.przerwany)
        self.assertEqual(len(w.oferty), 3)
        self.assertEqual(w.pobrane, 3)
        self.assertIn("f1", linkedin_frazy.wpisy_frazy(k.stan["linkedin"]["grupy"]["g"]))
        self.assertEqual(
            w.podsumowanie.split("; zapytań")[0],
            "LinkedIn: strona 1 z 1 frazy, strona 2 z 1; przeczytane do końca: 1 fraza",
        )

    def test_podsumowanie_rund_trafia_do_raportu_i_uwag_cyklu(self):
        """Zdanie z podsumowaniem rund trafia zarówno do raportu powiadomień, jak i do uwag kroku czujki w cyklu."""
        from types import SimpleNamespace
        from automat import cykl_etap_czujka
        from czujka import powiadomienie

        w = linkedin.Wynik("linkedin", pobrane=10)
        w.podsumowanie = "LinkedIn: strona 1 z 40 fraz, strona 2 z 40, strona 3 z 22; przeczytane do końca: 31 fraz"
        raport = powiadomienie.raport_biegu([w], False)
        self.assertIn(w.podsumowanie, raport)

        zapisane_uwagi: list[str] = []

        class AtrapaKoord:
            zegar = staticmethod(lambda: 1.0)
            zamek_dziennika = contextlib.nullcontext()

            def rozpocznij_krok(self, _):
                pass

            def powiadom_nowe(self, *_a, **_kw):
                pass

            def zapisz_wynik_kroku(self, _cykl, _wyniki, _krok, _status, _kod, uwagi, *_reszta):
                zapisane_uwagi.append(uwagi)

        cykl = SimpleNamespace(
            id="2026-11-06T14:00:00",
            kon=SimpleNamespace(dane={"magazyn": "brak"}),
            a=SimpleNamespace(na_sucho=True, portal=[]),
            baza=SimpleNamespace(portale=lambda *_: None, ostatni_start=lambda *_: None),
            nowych_czujka=0,
            wynik_kodu=lambda _k, kod: ("ok", kod, ""),
        )
        ust_b = SimpleNamespace(czujka_fn=lambda _s, _k, _a, _z: ([w], 0))
        cykl_etap_czujka.watek_czujka(cykl, None, AtrapaKoord(), ust_b, {})

        self.assertEqual(len(zapisane_uwagi), 1)
        self.assertIn("nowych ofert: 0", zapisane_uwagi[0])
        self.assertIn(w.podsumowanie, zapisane_uwagi[0])


if __name__ == "__main__":
    unittest.main()
