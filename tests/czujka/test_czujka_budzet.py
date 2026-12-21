"""Budżet czasu czujki: klient HTTP, limity z argumentów harmonogramu, brak limitu bez argumentów i rotacja grup LinkedIna.

Czas jest fałszywy (zegar i `spij` przesuwają jedną zmienną), więc testy nie czekają, a pomiar „≤ limit + jedno tempo”
jest dokładny.
"""

import contextlib
import datetime as dt
import io
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from atrapy import TERAZ, fx
from czujka import uruchom
from czujka.http import Blokada, Http, PrzekroczonyBudzet
from czujka.konfiguracja import DOMYSLNE
from pomoc_frazy import sprawdz
from czujka.oferta import Wynik, oferta
from czujka.zrodla import linkedin
from test_czujka_http import Odp, blad

TEMPO = 8.0


class Zegar:
    """Fałszywy czas: `spij` przesuwa go, wywołanie odczytuje."""

    def __init__(self):
        self.t = 0.0

    def spij(self, s):
        self.t += s

    def __call__(self):
        return self.t


def http_z(otworz, zegar: Zegar, odstep=0.0) -> Http:
    return Http(odstep_s=odstep, otworz=otworz, spij=zegar.spij, zegar=zegar)


def ustawienia(czujka=None, **portale):
    """Tylko wskazane portale włączone; reszta wyłączona (LinkedIn bez grup wymaga wyłączenia)."""
    surowe = {n: {"wlaczony": False} for n in DOMYSLNE} | portale
    return sprawdz({"portale": surowe, **({"czujka": czujka} if czujka else {})})


def zawsze_429(zapytanie, timeout=None):
    raise blad(429)


class TestBudzetHttp(unittest.TestCase):
    def test_bez_budzetu_nic_sie_nie_zmienia(self):
        http = http_z(lambda zap, timeout=None: Odp("ok"), Zegar())
        self.assertIsNone(http.zostalo_s())
        self.assertEqual(http.tekst("https://x.test/a"), "ok")

    def test_odczekanie_dluzsze_niz_zostalo_nie_zaczyna_sie(self):
        z = Zegar()
        http = http_z(zawsze_429, z)
        http.ustaw_budzet(50)
        with self.assertRaises(PrzekroczonyBudzet):
            http.tekst("https://x.test/a", odczekania=(30, 60, 120))
        self.assertEqual(
            z.t, 30
        )  # pierwsze odczekanie się zmieściło, drugie (60 s przy 20 s zapasu) już nie
        self.assertEqual(http.licznik["zapytania"], 2)

    def test_wyczerpany_budzet_nie_wysyla_zapytania(self):
        http = http_z(lambda zap, timeout=None: Odp("ok"), Zegar())
        http.ustaw_budzet(0)
        with self.assertRaises(PrzekroczonyBudzet):
            http.tekst("https://x.test/a")
        self.assertEqual(http.licznik["zapytania"], 0)

    def test_przekroczony_budzet_to_blokada_i_zdjecie_limitu(self):
        self.assertTrue(issubclass(PrzekroczonyBudzet, Blokada))
        z = Zegar()
        http = http_z(lambda zap, timeout=None: Odp("ok"), z)
        http.ustaw_budzet(1)
        http.ustaw_budzet(None)
        z.t = 99
        self.assertEqual(http.tekst("https://x.test/a"), "ok")

    def test_odstep_miedzy_zapytaniami_tez_liczy_sie_do_budzetu(self):
        z = Zegar()
        http = http_z(lambda zap, timeout=None: Odp("ok"), z, odstep=10.0)
        http.ustaw_budzet(15)
        http.tekst("https://x.test/a")
        http.tekst("https://x.test/b")  # trzeba odczekać 10 s z 15: mieści się
        self.assertEqual(z.t, 10)
        with self.assertRaises(PrzekroczonyBudzet):
            http.tekst(
                "https://x.test/c"
            )  # kolejne 10 s przy 5 s zapasu: nie czeka na próżno
        self.assertEqual(z.t, 10)


def otworz_429_potem_ok():
    """Każdy adres: pierwsza próba 429, druga ok (jedno odczekanie 30 s na zapytanie)."""
    proby: dict = {}

    def otworz(zapytanie, timeout=None):
        n = proby[zapytanie.full_url] = proby.get(zapytanie.full_url, 0) + 1
        if n == 1:
            raise blad(429)
        return Odp("ok")

    return otworz


class AtrapaPortalu:
    """Portal jak prawdziwe: zapytanie po zapytaniu, blokadę (także budżetu) łapie i oddaje to, co zebrał."""

    @staticmethod
    def zbierz(k) -> Wynik:
        w = Wynik("pracuj", tabela=624)
        try:
            for i in range(10000):
                k.http.tekst(f"https://x.test/{i}", odczekania=(30, 60, 120))
                w.oferty.append(
                    oferta("pracuj", tytul=f"Oferta {i}", url=f"https://x.test/{i}")
                )
                w.pobrane += 1
                k.pauza(6.0)
        except Blokada as e:
            w.bledy.append(f"blokada: {e}")
            w.przerwany = True
        return w


class AtrapaLinkedin:
    """Atrapa LinkedIna do sprawdzenia podziału limitu między LinkedIna a pozostałe portale."""

    @staticmethod
    def zbierz(k) -> Wynik:
        w = Wynik("linkedin", tabela=625)
        try:
            for i in range(10000):
                k.http.tekst(f"https://li.test/{i}", odczekania=(30, 60, 120))
                w.oferty.append(
                    oferta("linkedin", tytul=f"Oferta LI {i}", url=f"https://li.test/{i}")
                )
                w.pobrane += 1
                k.pauza(6.0)
        except Blokada as e:
            w.bledy.append(f"blokada: {e}")
            w.przerwany = True
        return w


class TestPortalSpiacyDluzejNizLimit(unittest.TestCase):
    def bieg(self, *, limit_linkedin_s=None, limit_calosci_s=None, **ust_portalu):
        z = Zegar()
        http = http_z(otworz_429_potem_ok(), z)
        ust = ustawienia(pracuj={"wlaczony": True, **ust_portalu})
        with mock.patch.dict(uruchom.PORTALE, {"pracuj": AtrapaPortalu}):
            wyniki = uruchom.zbierz_portale(
                ust, set(), {}, TERAZ, http,
                limit_linkedin_s=limit_linkedin_s,
                limit_calosci_s=limit_calosci_s,
            )
        return wyniki[0], z, http

    def test_bieg_konczy_sie_jako_przerwany_w_limicie_i_oddaje_zebrane(self):
        w, z, http = self.bieg(limit_calosci_s=100)
        self.assertTrue(w.przerwany)
        self.assertFalse(w.wstrzymany)
        self.assertLessEqual(
            z.t, 100 + TEMPO
        )  # kryterium: limit + jedno tempo
        self.assertEqual(
            len(w.oferty), 2
        )  # oferta kosztuje 30 s odczekania + 6 s tempa: 36 s i 72 s, trzecia się nie zmieści
        self.assertTrue(any("budżet czasu 100 s wyczerpany" in b for b in w.bledy))
        self.assertIsNone(http.zostalo_s())  # po portalu limit zdjęty

    def test_wynik_idzie_do_json_jako_przerwany(self):
        w, _, _ = self.bieg(limit_calosci_s=100)
        liczby = uruchom.liczby_portali([w])[0]
        self.assertTrue(liczby["przerwany"])
        self.assertEqual(
            liczby["po_filtrach"], 2
        )  # `nowe` liczy dopiero porównanie z magazynem

    def test_linkedin_dostaje_limit_z_harmonogramu_a_pozostale_portale_maja_swoje_minuty(self):
        http = http_z(otworz_429_potem_ok(), Zegar())
        ust = ustawienia(
            linkedin={"wlaczony": True, "kolejnosc": ["g"], "grupy": {"g": ["x"]}},
            pracuj={"wlaczony": True},
            nofluffjobs={"wlaczony": True},
        )
        zapamietane = {}

        def szybki_portal(nazwa, koszt_s):
            def _zbierz(k):
                zapamietane[nazwa] = k.http.zostalo_s()
                k.pauza(koszt_s)
                return Wynik(nazwa, tabela=625)

            return mock.Mock(zbierz=_zbierz)

        with mock.patch.dict(
            uruchom.PORTALE,
            {
                "linkedin": AtrapaLinkedin,
                "pracuj": szybki_portal("pracuj", 10.0),
                "nofluffjobs": szybki_portal("nofluffjobs", 5.0),
            },
        ):
            wyniki = uruchom.zbierz_portale(
                ust, set(), {}, TERAZ, http,
                limit_linkedin_s=80,
                limit_calosci_s=380,
                fabryka_http=lambda _: http_z(otworz_429_potem_ok(), Zegar()),
            )
        self.assertEqual([w.portal for w in wyniki], ["linkedin", "pracuj", "nofluffjobs"])
        self.assertTrue(wyniki[0].przerwany)
        self.assertEqual(len(wyniki[0].oferty), 2)  # 36 s i 72 s, trzecia przekroczyłaby limit LinkedIna 80 s
        self.assertFalse(wyniki[1].przerwany)
        self.assertFalse(wyniki[2].przerwany)
        # Pozostałe portale idą równolegle z LinkedInem i dostają pełny limit całości (ponad dawne 180 s!)
        self.assertEqual(zapamietane["pracuj"], 380)
        self.assertEqual(zapamietane["nofluffjobs"], 380 - 10)


class TestBudzetBiegu(unittest.TestCase):
    def test_bez_argumentow_nie_ma_limitu(self):
        self.assertIsNone(uruchom.budzet_biegu("linkedin", 0))
        self.assertIsNone(uruchom.budzet_biegu("pracuj", 5000))

    def test_linkedin_dostaje_mniejszy_z_wlasnego_i_reszty_calosci(self):
        self.assertEqual(uruchom.budzet_biegu("linkedin", 0, limit_linkedin_s=3000, limit_calosci_s=3300), 3000)
        self.assertEqual(uruchom.budzet_biegu("linkedin", 500, limit_linkedin_s=3000, limit_calosci_s=3300), 2800)
        self.assertEqual(uruchom.budzet_biegu("linkedin", 4000, limit_linkedin_s=3000, limit_calosci_s=3300), 0)

    def test_pozostale_portale_nie_maja_limitu_180_s_obowiazuje_je_limit_calosci(self):
        self.assertEqual(uruchom.budzet_biegu("pracuj", 0, limit_linkedin_s=3000, limit_calosci_s=3300), 3300)
        self.assertEqual(uruchom.budzet_biegu("pracuj", 3000, limit_linkedin_s=3000, limit_calosci_s=3300), 300)
        self.assertEqual(uruchom.budzet_biegu("pracuj", 3500, limit_linkedin_s=3000, limit_calosci_s=3300), 0)

    def test_czujka_bez_argumentu_w_main_nie_ma_limitu_i_ignoruje_stary_budzet_s(self):
        with tempfile.TemporaryDirectory() as kat:
            p = Path(kat)
            cfg = p / "czujka.toml"
            cfg.write_text(
                f'[magazyn]\ntyp = "sqlite"\nplik = "{p / "oferty.db"}"\ntabele = [625, 624]\n'
                f'[stan]\nplik = "{p / "stan.json"}"\n'
                '[czujka]\nbudzet_s = 10\n'
                '[portale.pracuj]\nwlaczony = true\nbudzet_s = 5\nfrazy = ["księgowa"]\n'
                + "".join(
                    f'[portale.{n}]\nwlaczony = false\n'
                    for n in DOMYSLNE
                    if n != "pracuj"
                ),
                encoding="utf-8",
            )
            z = Zegar()
            http = http_z(lambda zap, timeout=None: Odp("ok"), z)
            zostalo_bez_arg = []

            def sprawdz_portal(k):
                zostalo_bez_arg.append(k.http.zostalo_s())
                k.pauza(200.0)
                return Wynik("pracuj", tabela=624)

            with (
                mock.patch.dict(uruchom.PORTALE, {"pracuj": mock.Mock(zbierz=sprawdz_portal)}),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                kod1 = uruchom.main(["--config", str(cfg), "--na-sucho"], teraz=TERAZ, http=http)
                kod2 = uruchom.main(
                    ["--config", str(cfg), "--na-sucho", "--limit-linkedin-s", "3000", "--limit-calosci-s", "3300"],
                    teraz=TERAZ,
                    http=http,
                )
            self.assertEqual((kod1, kod2), (0, 0))
            self.assertEqual(zostalo_bez_arg, [None, 3300.0])


def lista_stron(fraza: str, bieg: int) -> str:
    """Trzy nowe karty na frazę w każdym biegu (numer z litery frazy i numeru biegu): grupy się nie nakładają."""
    baza = 100000 * (1 + ord(fraza[-1]) % 50) + 100 * bieg
    return "".join(
        f'<li><div data-entity-urn="urn:li:jobPosting:{baza + i}"><a class="base-card__full-link" '
        f'href="https://www.linkedin.com/jobs/view/{baza + i}"></a>'
        f'<h3 class="base-search-card__title">AI Consultant {fraza}{i}</h3>'
        f'<h4 class="base-search-card__subtitle">Firma {fraza}</h4>'
        f'<span class="job-search-card__location">Poland</span><time datetime="2026-11-06"></time></div></li>'
        for i in range(3)
    )


class TestRotacjaGrup(unittest.TestCase):
    """Trzy grupy po ok. 20 s pracy (każde zapytanie trwa 5 s zegara testu) przy budżecie 30 s: jeden bieg ich nie obsłuży, kolejne mają brać inne."""

    def setUp(self):
        self.z = Zegar()
        self.frazy = []  # kolejność zapytań o pierwszą stronę listy: która grupa była brana jako pierwsza
        self.nr = 0

        def otworz(zapytanie, timeout=None):
            self.z.spij(5)  # czas samego zapytania (bez przerw między zapytaniami, D-2026-12-17-02)
            adres = urllib.parse.urlparse(zapytanie.full_url)
            if adres.path.startswith("/jobs-guest/jobs/api/jobPosting/"):
                return Odp(fx("li-oferta.html"))
            q = urllib.parse.parse_qs(adres.query)
            fraza, start = q["keywords"][0], int(q["start"][0])
            if start == 0:
                self.frazy.append(fraza)
            return Odp(lista_stron(fraza, self.nr) if start == 0 else "")

        self.http = http_z(otworz, self.z)
        self.ust = ustawienia(
            linkedin={
                "kolejnosc": ["a", "b", "c"],
                "grupy": {"a": ["fraza A"], "b": ["fraza B"], "c": ["fraza C"]},
                "zapytan_naraz": 1,
                "odmow_pod_rzad": 1,
                "max_stron_na_fraze": 1,
            }
        )

    def bieg(self, stan, znane):
        """Jeden cykl godzinę po poprzednim; zegar fałszywy biegnie dalej (jak `time.monotonic` na serwerze)."""
        self.nr += 1
        self.frazy.clear()
        t0 = self.z.t
        teraz = TERAZ + dt.timedelta(hours=self.nr)
        wyniki = uruchom.zbierz_portale(
            self.ust, znane, stan, teraz, self.http,
            limit_linkedin_s=30, limit_calosci_s=60,
        )
        uruchom.zapis.wybierz_nowe(wyniki, znane)
        self.zuzyto = self.z.t - t0
        return wyniki[0], list(self.frazy)

    def test_drugi_bieg_bierze_inna_grupe_niz_pierwszy_przerwany(self):
        stan, znane = {}, set()
        w1, frazy1 = self.bieg(stan, znane)
        self.assertTrue(w1.przerwany)
        self.assertLessEqual(self.zuzyto, 30 + 5)
        self.assertEqual(frazy1, ["fraza A", "fraza B"])  # budżet starczył na grupę a i część b, na c nie
        # do zapisu idą tylko oferty z pobranym opisem: grupa a ma 3 z opisami, z przerwanej b tylko ta 1, dla której starczyło budżetu na opis
        self.assertEqual(len(w1.oferty), 4)
        self.assertTrue(all(o["opis"] for o in w1.oferty))
        self.assertEqual(set(stan["linkedin"]["grupy"]), {"a"})  # znacznik sukcesu tylko udanej grupy
        w2, frazy2 = self.bieg(stan, znane)
        self.assertEqual(frazy2[0], "fraza B")  # przerwana wraca pierwsza i dostaje pełny budżet
        self.assertNotEqual(frazy1[0], frazy2[0])
        self.assertGreater(len(w2.oferty), 0)

    def test_kazda_grupa_konczy_bieg_w_cztery_biegi(self):
        """Grupa przerwana nie może być głodzona: pełne trzy grupy kosztują 60 s, budżet to 30 s, a każda ma sukces."""
        stan, znane = {}, set()
        for _ in range(4):
            self.bieg(stan, znane)
        self.assertEqual(set(stan["linkedin"]["grupy"]), {"a", "b", "c"})

    def test_sukces_w_kazdym_kolejnym_biegu_przesuwa_najdawniejsza_na_czolo(self):
        stan, znane, pierwsze = {}, set(), []
        for _ in range(6):
            _, frazy = self.bieg(stan, znane)
            pierwsze.append(frazy[0])
        self.assertEqual(pierwsze[:4], ["fraza A", "fraza B", "fraza C", "fraza A"])

    def test_bez_sukcesu_zostaje_kolejnosc_z_konfiguracji(self):
        self.assertEqual(linkedin.kolejnosc_grup(self.ust.portale["linkedin"], {}), ["a", "b", "c"])

    def test_najstarszy_sukces_idzie_pierwszy_a_brak_sukcesu_przed_kazdym(self):
        stan = {
            "grupy": {
                "a": {"ostatni_sukces": "2026-11-06T15:00:00+00:00"},
                "c": {"ostatni_sukces": "2026-11-06T14:00:00+00:00"},
            }
        }
        self.assertEqual(linkedin.kolejnosc_grup(self.ust.portale["linkedin"], stan), ["b", "c", "a"])


class TestBlokadaPrzyBudzecie(unittest.TestCase):
    def test_429_wyczerpujace_budzet_zostaje_nazwane(self):
        http = http_z(zawsze_429, Zegar())
        http.ustaw_budzet(50)
        with self.assertRaises(PrzekroczonyBudzet) as cm:
            http.tekst("https://x.test/a", odczekania=(30, 60, 120))
        self.assertIn("429", str(cm.exception))


class TestStaryBudzetWKonfiguracji(unittest.TestCase):
    def test_stary_wpis_budzet_s_nie_zatrzymuje_konfiguracji_i_niczego_nie_ogranicza(self):
        for stary in (3000, 0, -5, "stare"):
            with self.subTest(stary=stary):
                ust = ustawienia(
                    pracuj={"wlaczony": True, "budzet_s": stary},
                    czujka={"budzet_s": stary},
                )
                self.assertIn("pracuj", ust.portale)
                self.assertFalse(hasattr(ust, "budzet_s"))
                self.assertFalse(hasattr(ust, "budzet_portalu"))


if __name__ == "__main__":
    unittest.main()
