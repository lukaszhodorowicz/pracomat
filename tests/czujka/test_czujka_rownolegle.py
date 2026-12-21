"""Testy równoległego pobierania i zapisu na bieżąco czujki: szybkie portale obok LinkedIna, zapis po portalu i frazie,
chronione powtórki, bezpiecznik parsera przed zapisem, osobne limity i pośredniki oraz równość z biegiem po kolei."""

import contextlib
import io
import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from atrapy import TERAZ, fx, fxj
from czujka import filtry, uruchom, zapis
from czujka.http import BladHttp, Http
from czujka.konfiguracja import DOMYSLNE
from pomoc_frazy import sprawdz
from czujka.oferta import Wynik, oferta
from czujka.zrodla import himalayas, jobicy, linkedin, linkedin_frazy, pracuj
from test_czujka_http import Odp, blad
from test_czujka_uruchom import himalayas_swieza, jobicy_swieza


class Zegar:
    """Fałszywy zegar testowy: `spij` przesuwa czas bez prawdziwego czekania."""

    def __init__(self):
        self.t = 0.0

    def spij(self, s):
        self.t += s

    def __call__(self):
        return self.t


class ZabityBieg(BaseException):
    """Symulacja nagłego przerwania procesu w trakcie biegu (omija zwykłe `except Exception`)."""


def karty_linkedin(numery: list[int], tytul: str = "AI Consultant") -> str:
    """Syntetyczny HTML listingu LinkedIna z podanymi numerami kart."""
    return "".join(
        f'<li><div data-entity-urn="urn:li:jobPosting:{nr}"><a class="base-card__full-link" '
        f'href="https://www.linkedin.com/jobs/view/{nr}"></a>'
        f'<h3 class="base-search-card__title">{tytul} {nr}</h3>'
        f'<h4 class="base-search-card__subtitle">FirmaTest {nr}</h4>'
        f'<span class="job-search-card__location">Poland</span><time datetime="2026-11-06"></time></div></li>'
        for nr in numery
    )


def oferta_linkedin_html(opis: str = "Opis stanowiska automatyzacji AI.") -> str:
    return f'<div class="show-more-less-html__markup">{opis}</div>'


def toml_konfig(
    katalog: Path,
    wlaczone: tuple[str, ...],
    *,
    frazy_li: dict[str, list[str]] | None = None,
    min_probka: int = 5,
    extra: str = "",
) -> Path:
    frazy_li = frazy_li or {"g": ["f1"]}
    kolejnosc = json.dumps(list(frazy_li))
    grupy_toml = "".join(f"{g} = {json.dumps(lst)}\n" for g, lst in frazy_li.items())
    sekcje = "".join(
        f"[portale.{n}]\nwlaczony = {str(n in wlaczone).lower()}\n" + ('frazy = ["księgowa"]\n' if n == "pracuj" else "")
        for n in DOMYSLNE
        if n != "linkedin"
    )
    if "linkedin" in wlaczone:
        li_sekcja = (
            f"[portale.linkedin]\nwlaczony = true\nkolejnosc = {kolejnosc}\n"
            f"zapytan_naraz = 1\nodmow_pod_rzad = 1\nmin_probka = {min_probka}\n"
            f"[portale.linkedin.grupy]\n{grupy_toml}"
        )
    else:
        li_sekcja = "[portale.linkedin]\nwlaczony = false\n"
    plik = katalog / "czujka.toml"
    plik.write_text(
        f'[magazyn]\nplik = "{katalog}/oferty.db"\n[stan]\nplik = "{katalog}/stan.json"\n'
        f'[powiadomienie]\nplik = "{katalog}/powiadomienia.txt"\n'
        f'[agregatory]\nokno_h = 24000\nfrazy = ["automation"]\n'
        f"{li_sekcja}{sekcje}{extra}",
        encoding="utf-8",
    )
    return plik


def wiersze_db(katalog: Path) -> list[tuple]:
    sciezka = katalog / "oferty.db"
    if not sciezka.is_file():
        return []
    try:
        with sqlite3.connect(sciezka, timeout=5) as db:
            return db.execute(
                "SELECT tab, job_id, url, tytul, firma, zrodlo FROM oferty ORDER BY tab, id"
            ).fetchall()
    except sqlite3.OperationalError:
        return []


def uruchom_main(argv: list[str], *, http=None, fabryka_http=None) -> tuple[int, str, str]:
    wy, bl = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(wy), contextlib.redirect_stderr(bl):
        kod = uruchom.main(argv, teraz=TERAZ, http=http, fabryka_http=fabryka_http)
    return kod, wy.getvalue(), bl.getvalue()


class TestRownoleglePobieranie(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.k = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_oferta_z_szybkiego_portalu_jest_w_bazie_zanim_linkedin_skonczy_pierwsza_fraze(self):
        """Szybki portal zapisuje swoją ofertę do SQLite w trakcie pierwszej frazy LinkedIna.

        Powrót z rzeczywistego zapisu paczki sygnalizuje zdarzenie; LinkedIn czeka na nie przy stronie ogłoszenia i raz
        czyta bazę (limit czasu służy tylko do wykrycia zakleszczenia).
        """
        linkedin_w_trakcie = threading.Event()
        szybki_zapisal = threading.Event()
        wiersze_przed_koncem_frazy = []
        prawdziwy_zapis = zapis.zapisz_paczke

        def zapisz_i_zglos(magazyn, tabela, portal, oferty):
            ile = prawdziwy_zapis(magazyn, tabela, portal, oferty)
            if portal == "himalayas":
                szybki_zapisal.set()
            return ile

        def otworz(zapytanie, timeout=None):
            url = zapytanie.full_url
            if url.startswith(himalayas.URL):
                self.assertTrue(linkedin_w_trakcie.wait(timeout=5.0), "LinkedIn nie wystartował równolegle")
                return Odp(json.dumps(himalayas_swieza(guid="szybka_1")))
            if url.startswith(linkedin.BAZA_LISTING):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                if int(q["start"][0]) == 0:
                    linkedin_w_trakcie.set()
                    return Odp(karty_linkedin([900001]))
                return Odp("")
            if url.startswith(linkedin.BAZA_OFERTA):
                if szybki_zapisal.wait(timeout=5.0):
                    wiersze_przed_koncem_frazy.extend(wiersze_db(self.k))
                return Odp(oferta_linkedin_html())
            raise AssertionError(f"nieznany adres: {url}")

        cfg = toml_konfig(self.k, ("linkedin", "himalayas"), frazy_li={"g": ["f1"]}, min_probka=1)
        http = Http(odstep_s=0, otworz=otworz, spij=lambda s: None, zegar=Zegar())
        with mock.patch("czujka.zapis.zapisz_paczke", side_effect=zapisz_i_zglos):
            kod, _, _ = uruchom_main(["--config", str(cfg)], http=http)

        self.assertEqual(kod, 0)
        self.assertTrue(szybki_zapisal.is_set(), "oferta z szybkiego portalu nie pojawiła się przed końcem 1. frazy LinkedIna")
        self.assertEqual([r[5] for r in wiersze_przed_koncem_frazy], ["czujka:himalayas"])
        zrodla = {r[5] for r in wiersze_db(self.k)}
        self.assertEqual(zrodla, {"czujka:himalayas", "czujka:linkedin"})

    def test_zabicie_biegu_po_dwoch_frazach_zostawia_ich_oferty_i_znaczniki_a_trzeciej_nie(self):
        """Nagłe przerwanie w 3. frazie: oferty i znaczniki f1 i f2 są na dysku, a f3 nie."""
        frazy_numery = {"f1": [1001, 1002, 1003], "f2": [2001, 2002, 2003], "f3": [3001, 3002, 3003]}

        def otworz(zapytanie, timeout=None):
            url = zapytanie.full_url
            if url.startswith(linkedin.BAZA_LISTING):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                fraza = q["keywords"][0]
                if fraza == "f3":
                    raise ZabityBieg("kill na f3")
                return Odp(karty_linkedin(frazy_numery[fraza]) if int(q["start"][0]) == 0 else "")
            if url.startswith(linkedin.BAZA_OFERTA):
                return Odp(oferta_linkedin_html())
            raise AssertionError(f"nieznany adres: {url}")

        cfg = toml_konfig(
            self.k, ("linkedin",), frazy_li={"g": ["f1", "f2", "f3"]}, min_probka=5,
            extra="",
        )
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("min_probka = 5\n", "min_probka = 5\nmax_stron_na_fraze = 1\n"), encoding="utf-8")
        http = Http(odstep_s=0, otworz=otworz, spij=lambda s: None, zegar=Zegar())
        with self.assertRaises(ZabityBieg):
            uruchom_main(["--config", str(cfg)], http=http)

        ids = {r[1] for r in wiersze_db(self.k)}
        self.assertEqual(ids, {"1001", "1002", "1003", "2001", "2002", "2003"})
        stan = json.loads((self.k / "stan.json").read_text(encoding="utf-8"))
        self.assertEqual(set(stan["linkedin"]["grupy"]["g"]["frazy"]), {"f1", "f2"})

    def test_blad_zapisu_do_bazy_nie_zostawia_znacznika_frazy_w_stanie(self):
        """Znacznik frazy nie może trafić do czujka-stan.json, jeśli zapis ofert do bazy się nie powiódł."""
        from automat.magazyn import BladMagazynu

        def otworz(zapytanie, timeout=None):
            url = zapytanie.full_url
            if url.startswith(linkedin.BAZA_LISTING):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                return Odp(karty_linkedin([4001, 4002]) if int(q["start"][0]) == 0 else "")
            if url.startswith(linkedin.BAZA_OFERTA):
                return Odp(oferta_linkedin_html())
            raise AssertionError(f"nieznany adres: {url}")

        cfg = toml_konfig(self.k, ("linkedin",), frazy_li={"g": ["f1"]}, min_probka=1)
        http = Http(odstep_s=0, otworz=otworz, spij=lambda s: None, zegar=Zegar())
        with mock.patch("czujka.zapis.zapisz_paczke", side_effect=BladMagazynu("dysk pełny")):
            kod, _, bl = uruchom_main(["--config", str(cfg)], http=http)

        self.assertEqual(kod, 1)
        self.assertIn("BŁĄD zapisu do magazynu", bl)
        stan = json.loads((self.k / "stan.json").read_text(encoding="utf-8"))
        self.assertEqual(linkedin_frazy.wpisy_frazy(stan["linkedin"]["grupy"].get("g")), {})

    def test_dwa_portale_z_ta_sama_oferta_daja_jeden_wiersz(self):
        """Ta sama oferta (ten sam klucz) z LinkedIna i drugiego portalu zapisywana równolegle daje jeden wiersz."""
        wspolny_id = "777888"
        bariera = threading.Barrier(2, timeout=2.0)

        class PortalZDuplikatem:
            @staticmethod
            def zbierz(k):
                bariera.wait()
                return Wynik(
                    "pracuj",
                    oferty=[
                        oferta(
                            "pracuj",
                            tytul="AI Consultant",
                            firma="FirmaA",
                            url=f"https://example.test/{wspolny_id}",
                            job_id=wspolny_id,
                            opis="Opis z portalu",
                        )
                    ],
                    pobrane=1,
                    tabela=624,
                )

        def otworz(zapytanie, timeout=None):
            url = zapytanie.full_url
            if url.startswith(linkedin.BAZA_LISTING):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                return Odp(karty_linkedin([int(wspolny_id)]) if int(q["start"][0]) == 0 else "")
            if url.startswith(linkedin.BAZA_OFERTA):
                bariera.wait()
                return Odp(oferta_linkedin_html())
            raise AssertionError(f"nieznany adres: {url}")

        cfg = toml_konfig(self.k, ("linkedin", "pracuj"), frazy_li={"g": ["f1"]}, min_probka=1)
        http = Http(odstep_s=0, otworz=otworz, spij=lambda s: None, zegar=Zegar())
        with mock.patch.dict(uruchom.PORTALE, {"pracuj": PortalZDuplikatem}):
            kod, _, _ = uruchom_main(
                ["--config", str(cfg), "--portale-json", str(self.k / "p.json")],
                http=http,
            )

        self.assertEqual(kod, 0)
        wiersze = wiersze_db(self.k)
        self.assertEqual(len(wiersze), 1)
        self.assertEqual(wiersze[0][1], wspolny_id)
        portale = json.loads((self.k / "p.json").read_text(encoding="utf-8"))
        self.assertEqual(sum(p["nowe"] for p in portale), 1)

    def test_powtorka_tytul_i_firma_miedzy_agregatorami_wobec_wczesniej_zapisanych(self):
        """Drugi agregator widzi duplikat (tytuł+firma) oferty już zapisanej do bazy przez pierwszy agregator."""
        zapisane_przed_jobicy = []

        def otworz(zapytanie, timeout=None):
            url = zapytanie.full_url
            if url.startswith(himalayas.URL):
                return Odp(json.dumps(himalayas_swieza(tytul="AI Automation Manager", firma="Acme", guid="h1")))
            if url.startswith(jobicy.URL):
                zapisane_przed_jobicy.extend(wiersze_db(self.k))
                return Odp(json.dumps(jobicy_swieza(tytul="AI Automation Manager", firma="Acme", jid="j1")))
            raise AssertionError(f"nieznany adres: {url}")

        cfg = toml_konfig(self.k, ("himalayas", "jobicy"))
        http = Http(odstep_s=0, otworz=otworz, spij=lambda s: None, zegar=Zegar())
        kod, wy, _ = uruchom_main(
            ["--config", str(cfg), "--portale-json", str(self.k / "p.json")],
            http=http,
        )

        self.assertEqual(kod, 0)
        self.assertEqual(len(zapisane_przed_jobicy), 1)
        self.assertEqual(zapisane_przed_jobicy[0][5], "czujka:himalayas")
        self.assertEqual(len(wiersze_db(self.k)), 1)
        portale = {p["portal"]: p for p in json.loads((self.k / "p.json").read_text(encoding="utf-8"))}
        self.assertEqual(portale["himalayas"]["nowe"], 1)
        self.assertEqual(portale["jobicy"]["nowe"], 0)
        self.assertEqual(portale["jobicy"]["odrzucone"].get("duplikat tytuł+firma"), 1)
        self.assertIn("duplikat tytuł+firma=1", wy)

    def test_zepsuty_parser_nie_zapisuje_niczego_z_grupy_mimo_wielu_fraz(self):
        """Oferty frazy czekają na min_probka grupy: przy zepsutym parserze nic z tej grupy nie trafia do bazy."""
        frazy_numery = {"f1": [5001, 5002], "f2": [5003, 5004, 5005, 5006]}
        stan_bazy_po_f1 = []

        def otworz(zapytanie, timeout=None):
            url = zapytanie.full_url
            if url.startswith(linkedin.BAZA_LISTING):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                fraza = q["keywords"][0]
                if fraza == "f2" and int(q["start"][0]) == 0:
                    stan_bazy_po_f1.extend(wiersze_db(self.k))
                return Odp(karty_linkedin(frazy_numery[fraza]) if int(q["start"][0]) == 0 else "")
            if url.startswith(linkedin.BAZA_OFERTA):
                # f1 ma 2 poprawne opisy (< min_probka=5), f2 ma 4 puste -> 4/6 > 0.5 -> bezpiecznik wstrzymuje grupę
                nr = int(url.rsplit("/", 1)[1])
                return Odp(oferta_linkedin_html() if nr in (5001, 5002) else "<html>pusto</html>")
            raise AssertionError(f"nieznany adres: {url}")

        cfg = toml_konfig(self.k, ("linkedin",), frazy_li={"g": ["f1", "f2"]}, min_probka=5)
        http = Http(odstep_s=0, otworz=otworz, spij=lambda s: None, zegar=Zegar())
        kod, _, bl = uruchom_main(["--config", str(cfg)], http=http)

        self.assertEqual(kod, 3)
        self.assertIn("parser pękł", bl)
        self.assertEqual(stan_bazy_po_f1, [])  # f1 czekała na min_probka zanim cokolwiek zapisano
        self.assertEqual(wiersze_db(self.k), [])
        stan = json.loads((self.k / "stan.json").read_text(encoding="utf-8"))
        self.assertEqual(stan["linkedin"]["grupy"], {})

    def test_limit_czasu_jednego_watku_nie_ucina_drugiego_i_posredniki_sa_osobne(self):
        """Wyczerpanie limitu LinkedIna nie przerywa szybkich portali, a pośredniki wątków się nie nadpisują."""
        adres_li = "socks5h://127.0.0.1:1081"
        adres_him = "socks5h://127.0.0.1:1082"
        bariera = threading.Barrier(2, timeout=2.0)
        uzyte_drogi: dict[str, list[str]] = {"li": [], "him": [], "bezp": []}
        zegary = {"linkedin": Zegar(), "portale": Zegar()}

        def droga_li(zapytanie, timeout=None):
            uzyte_drogi["li"].append(zapytanie.full_url)
            if len(uzyte_drogi["li"]) == 1:
                bariera.wait()
            raise blad(429)

        def droga_him(zapytanie, timeout=None):
            uzyte_drogi["him"].append(zapytanie.full_url)
            bariera.wait()
            return Odp(json.dumps(himalayas_swieza(guid="h_proxy")))

        def droga_bezp(zapytanie, timeout=None):
            uzyte_drogi["bezp"].append(zapytanie.full_url)
            return Odp(json.dumps(jobicy_swieza(jid="j_bezp")))

        def fabryka(rola: str) -> Http:
            z = zegary[rola]
            return Http(
                odstep_s=0,
                otworz=droga_bezp,
                otworz_przez=lambda a: {adres_li: droga_li, adres_him: droga_him}[a],
                spij=z.spij,
                zegar=z,
            )

        extra = (
            f'[portale.linkedin]\nposrednik = "{adres_li}"\nprzerwa_po_odmowie_s = 30\nodmow_pod_rzad = 3\n'
            f'[portale.himalayas]\nposrednik = "{adres_him}"\n'
        )
        # Budujemy konfigurację bezpośrednio, bez duplikacji sekcji TOML
        ust = sprawdz(
            {
                "magazyn": {"plik": str(self.k / "oferty.db")},
                "stan": {"plik": str(self.k / "stan.json")},
                "agregatory": {"okno_h": 24000, "frazy": ["automation"]},
                "portale": {
                    **{n: {"wlaczony": False} for n in DOMYSLNE},
                    "linkedin": {
                        "wlaczony": True,
                        "kolejnosc": ["g"],
                        "grupy": {"g": ["f1"]},
                        "zapytan_naraz": 1,
                        "przerwa_po_odmowie_s": 30, "odmow_pod_rzad": 3,
                        "posrednik": adres_li,
                    },
                    "himalayas": {"wlaczony": True, "posrednik": adres_him},
                    "jobicy": {"wlaczony": True},
                },
            }
        )
        wyniki = uruchom.zbierz_portale(
            ust,
            set(),
            {},
            TERAZ,
            Http(odstep_s=0),
            limit_linkedin_s=45,
            limit_calosci_s=300,
            fabryka_http=fabryka,
        )
        po_nazwie = {w.portal: w for w in wyniki}
        self.assertTrue(po_nazwie["linkedin"].przerwany)
        self.assertTrue(any("budżet czasu 45 s wyczerpany" in b for b in po_nazwie["linkedin"].bledy))
        self.assertFalse(po_nazwie["himalayas"].przerwany)
        self.assertFalse(po_nazwie["jobicy"].przerwany)
        self.assertEqual(len(po_nazwie["himalayas"].oferty), 1)
        self.assertEqual(len(po_nazwie["jobicy"].oferty), 1)
        self.assertTrue(all(u.startswith(linkedin.BAZA_LISTING) for u in uzyte_drogi["li"]))
        self.assertTrue(all(u.startswith(himalayas.URL) for u in uzyte_drogi["him"]))
        self.assertTrue(all(u.startswith(jobicy.URL) for u in uzyte_drogi["bezp"]))
        self.assertGreater(zegary["linkedin"].t, 0)
        self.assertEqual(zegary["portale"].t, 0)

    def test_suma_nowych_ofert_i_odrzucen_identyczna_jak_w_wersji_po_kolei(self):
        """Porównanie na tym samym zestawie danych (LinkedIn + pracuj + himalayas + jobicy): po kolei vs równolegle."""
        def otworz_zestaw(zapytanie, timeout=None):
            url = zapytanie.full_url
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            if url.startswith(pracuj.API):
                return Odp(json.dumps(fxj("pracuj.json") if int(q["pn"][0]) == 1 else {"groupedOffers": []}))
            if url.startswith(himalayas.URL):
                dane = {
                    "jobs": [
                        *himalayas_swieza(tytul="AI Automation Manager", firma="FirmaAlpha", guid="h1")["jobs"],
                        *himalayas_swieza(tytul="Junior Intern Helper", firma="FirmaBeta", guid="h2")["jobs"],
                    ]
                }
                return Odp(json.dumps(dane))
            if url.startswith(jobicy.URL):
                dane = {
                    "jobs": [
                        # Duplikat tytuł+firma wobec himalayas
                        *jobicy_swieza(tytul="AI Automation Manager", firma="FirmaAlpha", jid="j_dup")["jobs"],
                        # Unikalna świeża oferta
                        *jobicy_swieza(tytul="Marketing Operations Lead", firma="FirmaGamma", jid="j_ok")["jobs"],
                    ]
                }
                return Odp(json.dumps(dane))
            if url.startswith(linkedin.BAZA_LISTING):
                fraza = q["keywords"][0]
                if int(q["start"][0]) != 0:
                    return Odp("")
                if fraza == "f1":
                    return Odp(fx("li-listing.html"))
                return Odp(karty_linkedin([91001, 91002]))
            if url.startswith(linkedin.BAZA_OFERTA):
                return Odp(fx("li-oferta.html"))
            raise AssertionError(f"nieznany adres: {url}")

        wlaczone = ("linkedin", "pracuj", "himalayas", "jobicy")

        # 1. Wersja referencyjna: po kolei (dokładnie stary przepływ: portale jeden po drugim -> filtruj_agregatory -> wybierz_nowe)
        k_seq = self.k / "seq"
        k_seq.mkdir()
        cfg_seq = toml_konfig(k_seq, wlaczone, frazy_li={"g": ["f1", "f2"]}, min_probka=5)
        ust_seq = uruchom.wczytaj(cfg_seq)
        http_seq = Http(odstep_s=0, otworz=otworz_zestaw, spij=lambda s: None, zegar=Zegar())
        znane_seq: set = set()
        stan_seq: dict = {}
        wyniki_seq = []
        for nazwa, ust_p in ust_seq.portale.items():
            k = uruchom.Kontekst(http=http_seq, ust=ust_p, znane=znane_seq, teraz=TERAZ, stan=stan_seq)
            w = uruchom.PORTALE[nazwa].zbierz(k)
            w.tabela = int(ust_p["tabela"])
            wyniki_seq.append(w)
        filtry_p = {n: u.get("filtry") for n, u in ust_seq.portale.items()}
        ranking = {n: i for i, n in enumerate(ust_seq.kolejnosc_zrodel)}
        agregatory_seq = sorted(
            (w for w in wyniki_seq if w.portal in uruchom.AGREGATORY),
            key=lambda w: ranking.get(w.portal, len(ranking)),
        )
        filtry.filtruj_agregatory(agregatory_seq, int(TERAZ.timestamp() * 1000), filtry_p, klucze=ust_seq.klucze_duplikatu)
        zapis.wybierz_nowe(wyniki_seq, znane_seq)
        liczby_seq = {
            w.portal: (w.pobrane, len(w.oferty), len(w.nowe), dict(w.odrzucone))
            for w in wyniki_seq
        }

        # 2. Wersja równoległa z zapisem na bieżąco przez `uruchom.main`
        k_par = self.k / "par"
        k_par.mkdir()
        cfg_par = toml_konfig(k_par, wlaczone, frazy_li={"g": ["f1", "f2"]}, min_probka=5)
        http_par = Http(odstep_s=0, otworz=otworz_zestaw, spij=lambda s: None, zegar=Zegar())
        kod, _, _ = uruchom_main(
            ["--config", str(cfg_par), "--portale-json", str(k_par / "p.json"), "--wynik-json", str(k_par / "w.json")],
            http=http_par,
        )
        self.assertEqual(kod, 0)
        portale_par = json.loads((k_par / "p.json").read_text(encoding="utf-8"))
        liczby_par = {
            p["portal"]: (p["pobrane"], p["po_filtrach"], p["nowe"], dict(p["odrzucone"]))
            for p in portale_par
        }

        self.assertEqual(liczby_par, liczby_seq)
        self.assertEqual(sum(x[2] for x in liczby_par.values()), sum(x[2] for x in liczby_seq.values()))
        self.assertEqual(len(wiersze_db(k_par)), sum(x[2] for x in liczby_seq.values()))
        self.assertEqual(len(json.loads((k_par / "w.json").read_text(encoding="utf-8"))), sum(x[2] for x in liczby_seq.values()))
        self.assertEqual(sum(p["zapytania"] for p in portale_par), http_par.licznik["zapytania"])

    def test_limit_szybkich_portali_nie_ucina_linkedina_a_blad_jednego_nie_zatrzymuje_reszty(self):
        """Wyczerpanie limitu albo błąd w wątku szybkich portali nie przerywa LinkedIna ani kolejnego portalu."""
        zegary = {"linkedin": Zegar(), "portale": Zegar()}

        def otworz_li(zapytanie, timeout=None):
            url = zapytanie.full_url
            if url.startswith(linkedin.BAZA_LISTING):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                return Odp(karty_linkedin([81001, 81002]) if int(q["start"][0]) == 0 else "")
            if url.startswith(linkedin.BAZA_OFERTA):
                return Odp(oferta_linkedin_html())
            raise AssertionError(f"nieznany adres: {url}")

        def otworz_szybkie(zapytanie, timeout=None):
            url = zapytanie.full_url
            if url.startswith(himalayas.URL):
                raise blad(429)
            if url.startswith(jobicy.URL):
                return Odp(json.dumps(jobicy_swieza(jid="j_ok")))
            raise AssertionError(f"nieznany adres: {url}")

        def fabryka(rola: str) -> Http:
            z = zegary[rola]
            return Http(odstep_s=0, otworz=otworz_li if rola == "linkedin" else otworz_szybkie, spij=z.spij, zegar=z)

        cfg = toml_konfig(self.k, ("linkedin", "himalayas", "jobicy"), frazy_li={"g": ["f1"]}, min_probka=1)
        # Szybki portal dostaje 429 z odczekaniem, LinkedIn kończy bez błędu w swoim wątku
        kod, _, _ = uruchom_main(
            ["--config", str(cfg), "--limit-linkedin-s", "300", "--limit-calosci-s", "45", "--portale-json", str(self.k / "p.json")],
            fabryka_http=fabryka,
        )
        self.assertEqual(kod, 2)
        portale = {p["portal"]: p for p in json.loads((self.k / "p.json").read_text(encoding="utf-8"))}
        self.assertFalse(portale["linkedin"]["przerwany"])
        self.assertEqual(portale["linkedin"]["nowe"], 2)
        self.assertTrue(portale["himalayas"]["bledy"] or portale["himalayas"]["przerwany"])
        self.assertEqual(portale["jobicy"]["nowe"], 1)
        self.assertEqual(len(wiersze_db(self.k)), 3)


if __name__ == "__main__":
    unittest.main()
