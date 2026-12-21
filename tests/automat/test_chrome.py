"""Sterownik Chrome (faza 1) na atrapie transportu: karta po id, JavaScript z returnByValue, zrzut, start procesu i jego sprzątanie."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

import pomoc  # noqa: F401 — ścieżka repozytorium
from automat import safari_js as sj
from automat.chrome import Chrome
from automat.chrome_start import BladChrome
from automat.przegladarka import BladPrzegladarki

PNG = b"\x89PNG\r\n\x1a\n atrapa zrzutu"


class AtrapaHttp:
    """`http(metoda, sciezka)`: zapisuje wywołania; karty `/json/list` ustawiane w teście."""

    def __init__(self, karty=None):
        self.wywolania = []
        self.karty = karty if karty is not None else [{"id": "stara", "type": "page"}, {"id": "usluga", "type": "service_worker"}]

    def __call__(self, metoda, sciezka):
        self.wywolania.append((metoda, sciezka))
        if sciezka.startswith("/json/new"):
            return {"id": "KARTA1", "type": "page"}
        if sciezka == "/json/list":
            return [{"id": "KARTA1", "type": "page"}, *self.karty]
        if sciezka == "/json/version":
            return {"Browser": "Chrome/155", "webSocketDebuggerUrl": "ws://127.0.0.1:1/devtools/browser/x"}
        return {"tekst": "ok"}


class AtrapaCdp:
    """`cdp(metoda, parametry)`: odpowiedzi z gotowego słownika (wartość może być wyjątkiem)."""

    def __init__(self, **odpowiedzi):
        self.odpowiedzi, self.wywolania = odpowiedzi, []

    def __call__(self, metoda, parametry=None):
        self.wywolania.append((metoda, parametry))
        w = self.odpowiedzi.get(metoda, {})
        if isinstance(w, Exception):
            raise w
        return w


def wartosc(v):
    return {"result": {"type": "string", "value": v}}


def chrome(cdp=None, http=None, okno="KARTA1", **kw):
    return Chrome(4321, okno, http=http or AtrapaHttp(), cdp=cdp or AtrapaCdp(), spij=lambda _s: None, **kw)


class TestKarta(unittest.TestCase):
    def test_otworz_robi_put_i_zamyka_obce_karty_strony(self):
        h = AtrapaHttp()
        c = chrome(http=h, okno=None)
        self.assertEqual(c.otworz("https://jobs.example.test/a b?x=1&y=2#cz"), "KARTA1")
        put = h.wywolania[0]
        self.assertEqual(put[0], "PUT")
        zakodowany = put[1].split("?", 1)[1]
        self.assertFalse(set("&#?+ ") & set(zakodowany), zakodowany)  # Chrome tnie surowe zapytanie na &
        self.assertEqual(unquote(zakodowany), "https://jobs.example.test/a b?x=1&y=2#cz")
        self.assertEqual(zakodowany, "https://jobs.example.test/a%20b%3Fx%3D1%26y%3D2%23cz")
        zamkniete = [s for m, s in h.wywolania if s.startswith("/json/close/")]
        self.assertEqual(zamkniete, ["/json/close/stara"])  # usługi tła i nowa karta zostają
        self.assertEqual(c.polaczenie, {"rodzaj": "chrome", "port": 4321, "okno": "KARTA1"})

    def test_otworz_bez_id_to_blad(self):
        c = chrome(http=lambda m, s: {"blad": "x"}, okno=None)
        with self.assertRaises(BladChrome):
            c.otworz("https://jobs.example.test/")

    def test_js_wysyla_evaluate_z_returnbyvalue_i_zwraca_json(self):
        cdp = AtrapaCdp(**{"Runtime.evaluate": wartosc(json.dumps({"ok": True, "n": 3}))})
        self.assertEqual(chrome(cdp).js(sj.TEKST), {"ok": True, "n": 3})
        metoda, parametry = cdp.wywolania[0]
        self.assertEqual(metoda, "Runtime.evaluate")
        self.assertEqual(parametry, {"expression": sj.TEKST, "returnByValue": True})

    def test_wyjatek_strony_to_blad(self):
        cdp = AtrapaCdp(**{"Runtime.evaluate": {"exceptionDetails": {"exception": {"description": "ReferenceError: x"}}}})
        with self.assertRaisesRegex(BladChrome, "ReferenceError"):
            chrome(cdp).js("x")

    def test_brak_json_i_nie_tekst_to_blad(self):
        with self.assertRaises(BladChrome):
            chrome(AtrapaCdp(**{"Runtime.evaluate": wartosc("nie json")})).js("x")
        with self.assertRaises(BladChrome):
            chrome(AtrapaCdp(**{"Runtime.evaluate": {"result": {"type": "undefined"}}})).js("x")

    def test_blad_chrome_to_blad_przegladarki(self):
        self.assertTrue(issubclass(BladChrome, BladPrzegladarki))

    def test_adres_idz_czy_laduje_granice(self):
        cdp = AtrapaCdp(**{"Runtime.evaluate": wartosc("https://jobs.example.test/x")})
        c = chrome(cdp)
        self.assertEqual(c.adres(), "https://jobs.example.test/x")
        c.idz("https://jobs.example.test/y")
        self.assertEqual(cdp.wywolania[-1], ("Page.navigate", {"url": "https://jobs.example.test/y"}))
        cdp.odpowiedzi["Runtime.evaluate"] = wartosc('{"s": "loading"}')
        self.assertTrue(c.czy_laduje())
        cdp.odpowiedzi["Runtime.evaluate"] = wartosc('{"s": "complete"}')
        self.assertFalse(c.czy_laduje())
        cdp.odpowiedzi["Runtime.evaluate"] = wartosc('{"w": 1440, "h": 900}')
        self.assertEqual(c.granice(), (0, 0, 1440, 900))

    def test_czy_laduje_po_otworz_traktuje_about_blank_jako_ladowanie(self):
        """Nowa karta z PUT /json/new?<adres> zaczyna na about:blank (readyState=complete) zanim nawigacja się zacznie."""
        cdp = AtrapaCdp(**{"Runtime.evaluate": wartosc('{"s": "complete", "a": "about:blank"}')})
        c = chrome(cdp, okno=None)
        c.otworz("https://jobs.example.test/x")
        self.assertTrue(c.czy_laduje())
        cdp.odpowiedzi["Runtime.evaluate"] = wartosc('{"s": "loading", "a": "https://jobs.example.test/x"}')
        self.assertTrue(c.czy_laduje())
        cdp.odpowiedzi["Runtime.evaluate"] = wartosc('{"s": "complete", "a": "https://jobs.example.test/x"}')
        self.assertFalse(c.czy_laduje())
        # Po zejściu z pierwszego about:blank późniejsze about:blank nie blokuje czy_laduje.
        cdp.odpowiedzi["Runtime.evaluate"] = wartosc('{"s": "complete", "a": "about:blank"}')
        self.assertFalse(c.czy_laduje())

    def test_czy_laduje_po_otworz_about_blank_nie_czeka(self):
        cdp = AtrapaCdp(**{"Runtime.evaluate": wartosc('{"s": "complete", "a": "about:blank"}')})
        c = chrome(cdp, okno=None)
        for adres in ("about:blank", ""):
            c.otworz(adres)
            self.assertFalse(c.czy_laduje())

    def test_idz_zeruje_czekanie_na_adres_z_otworz(self):
        cdp = AtrapaCdp(**{"Runtime.evaluate": wartosc('{"s": "complete", "a": "about:blank"}')})
        c = chrome(cdp, okno=None)
        c.otworz("https://jobs.example.test/x")
        c.idz("about:blank")
        self.assertFalse(c.czy_laduje())

    def test_blad_nawigacji_to_blad(self):
        with self.assertRaisesRegex(BladChrome, "ERR_NAME_NOT_RESOLVED"):
            chrome(AtrapaCdp(**{"Page.navigate": {"errorText": "net::ERR_NAME_NOT_RESOLVED"}})).idz("https://nie.example.test/")

    def test_zrzut_zapisuje_png_calej_strony(self):
        import base64

        cdp = AtrapaCdp(**{"Page.captureScreenshot": {"data": base64.b64encode(PNG).decode()}})
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "z.png"
            self.assertTrue(chrome(cdp).zrzut(str(plik)))
            self.assertEqual(plik.read_bytes(), PNG)
        self.assertEqual(cdp.wywolania[0], ("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True}))

    def test_zrzut_przy_bledzie_to_false(self):
        with tempfile.TemporaryDirectory() as t:
            plik = Path(t) / "z.png"
            self.assertFalse(chrome(AtrapaCdp(**{"Page.captureScreenshot": BladChrome("padło")})).zrzut(str(plik)))
            self.assertFalse(chrome(AtrapaCdp(**{"Page.captureScreenshot": {"data": ""}})).zrzut(str(plik)))
            self.assertFalse(plik.exists())

    def test_zamknij_zamyka_karte(self):
        h = AtrapaHttp()
        c = chrome(http=h)
        c.zamknij()
        self.assertEqual(h.wywolania, [("GET", "/json/close/KARTA1")])
        self.assertIsNone(c.okno)


class TestTransportWebsocket(unittest.TestCase):
    """Domyślny transport na atrapie modułu `websocket`: adres karty, brak nagłówka Origin, odpowiedź o tym samym id."""

    def atrapa_modulu(self, odpowiedzi):
        wywolania = []

        class Gniazdo:
            def send(self, tekst):
                wywolania.append(("send", json.loads(tekst)))

            def recv(self):
                return json.dumps(odpowiedzi.pop(0))

            def close(self):
                wywolania.append(("close",))

        class WebSocketException(Exception):
            pass

        class Zamkniete(WebSocketException):
            pass

        def create_connection(url, **kw):
            wywolania.append(("polacz", url, kw))
            return Gniazdo()

        modul = mock.Mock(create_connection=create_connection, WebSocketException=WebSocketException, WebSocketConnectionClosedException=Zamkniete)
        return modul, wywolania

    def test_komenda_idzie_do_karty_bez_origin(self):
        modul, w = self.atrapa_modulu([{"id": 7, "result": {"x": 1}}, {"id": 1, "result": {"ok": 1}}])
        c = Chrome(4321, "KARTA1", http=AtrapaHttp(), limit=9)
        with mock.patch.dict(sys.modules, {"websocket": modul}):
            self.assertEqual(c.cdp("Page.navigate", {"url": "u"}), {"ok": 1})  # obce id jest pomijane
        self.assertEqual(w[0], ("polacz", "ws://127.0.0.1:4321/devtools/page/KARTA1", {"timeout": 9, "suppress_origin": True}))
        self.assertEqual(w[1], ("send", {"id": 1, "method": "Page.navigate", "params": {"url": "u"}}))
        self.assertEqual(w[-1], ("close",))

    def test_browser_close_idzie_do_gniazda_przegladarki_i_zamkniecie_to_sukces(self):
        modul, w = self.atrapa_modulu([])
        gniazdo_ok = modul.create_connection

        def create(url, **kw):
            g = gniazdo_ok(url, **kw)
            g.recv = mock.Mock(side_effect=modul.WebSocketConnectionClosedException("zamknięte"))
            return g

        modul.create_connection = create
        c = Chrome(4321, "KARTA1", http=AtrapaHttp())
        with mock.patch.dict(sys.modules, {"websocket": modul}):
            self.assertEqual(c.cdp("Browser.close", {}), {})
        self.assertEqual(w[0][1], "ws://127.0.0.1:1/devtools/browser/x")

    def test_blad_protokolu_to_blad_chrome(self):
        modul, _ = self.atrapa_modulu([{"id": 1, "error": {"message": "zła komenda"}}])
        with mock.patch.dict(sys.modules, {"websocket": modul}), self.assertRaisesRegex(BladChrome, "zła komenda"):
            Chrome(4321, "KARTA1", http=AtrapaHttp()).cdp("X.y", {})

    def test_brak_okna_to_blad(self):
        modul, _ = self.atrapa_modulu([])
        with mock.patch.dict(sys.modules, {"websocket": modul}), self.assertRaisesRegex(BladChrome, "nie jest otwarte"):
            Chrome(4321, None, http=AtrapaHttp()).cdp("Page.navigate", {})


class AtrapaProcesu:
    """Proces Chrome: żyje do `zakoncz`; `czeka` mówi, czy `wait` ma przekroczyć czas (proces nie wychodzi sam)."""

    def __init__(self, kod=None, czeka=False):
        self.kod, self.czeka, self.ruchy = kod, czeka, []

    def poll(self):
        return self.kod

    def wait(self, timeout=None):
        if self.czeka and "terminate" not in self.ruchy:
            self.ruchy.append("wait-przekroczony")
            raise subprocess.TimeoutExpired("chrome", timeout)
        self.ruchy.append("wait")
        return 0

    def terminate(self):
        self.ruchy.append("terminate")
        self.kod = -15

    def kill(self):
        self.ruchy.append("kill")


class Start:
    """Atrapa `subprocess.Popen`: zapamiętuje wiersz poleceń i środowisko, zapisuje DevToolsActivePort jak Chrome."""

    def __init__(self, proces=None, port="4321", log="", zapisz_port=True):
        self.proces, self.port, self.log, self.zapisz_port = proces or AtrapaProcesu(), port, log, zapisz_port
        self.polecenie = self.env = None

    def __call__(self, polecenie, env=None, stdout=None, stderr=None):
        self.polecenie, self.env = polecenie, env
        profil = Path(next(a for a in polecenie if a.startswith("--user-data-dir=")).split("=", 1)[1])
        if self.log:
            stdout.write(self.log.encode())
            stdout.flush()
        if self.zapisz_port:
            (profil / "DevToolsActivePort").write_text(f"{self.port}\n/devtools/browser/x\n", encoding="utf-8")
        return self.proces


def uruchom(u, start=None, **kw):
    start = start or Start()
    kw.setdefault("srodowisko", {"PATH": "/usr/bin"})
    kw.setdefault("http", AtrapaHttp())
    kw.setdefault("cdp", AtrapaCdp())
    kw.setdefault("pamiec", None)
    return Chrome.uruchom(u, start=start, spij=lambda _s: None, **kw), start


class TestStart(unittest.TestCase):
    def ustawienia(self, **nadpisz):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        return {"program": "/opt/chrome/chrome", "profil": t.name, "limit_startu_s": 2, **nadpisz}

    def test_flagi_startu_i_port_z_pliku(self):
        u = self.ustawienia()
        c, start = uruchom(u)
        self.assertEqual(c.port, 4321)
        p = start.polecenie
        self.assertEqual(p[0], "/opt/chrome/chrome")
        for flaga in (f"--user-data-dir={u['profil']}", "--remote-debugging-port=0", "--disable-blink-features=AutomationControlled", "--no-first-run", "--disable-gpu"):
            self.assertIn(flaga, p)
        self.assertEqual(p[-1], "about:blank")
        self.assertFalse([a for a in p if a.startswith("--proxy-server")])
        self.assertNotIn("--no-sandbox", p)
        self.assertNotIn("DISPLAY", start.env)

    def test_ekran_i_proxy_tylko_gdy_podane(self):
        _, start = uruchom(self.ustawienia(ekran=":98", proxy="socks5://127.0.0.1:1080"))
        self.assertEqual(start.env["DISPLAY"], ":98")
        self.assertIn("--proxy-server=socks5://127.0.0.1:1080", start.polecenie)

    def test_piaskownica_wylaczana_tylko_na_jawne_true(self):
        _, a = uruchom(self.ustawienia(bez_piaskownicy=True))
        self.assertIn("--no-sandbox", a.polecenie)
        _, b = uruchom(self.ustawienia(bez_piaskownicy="tak"))  # tylko prawdziwe true, nie dowolny tekst
        self.assertNotIn("--no-sandbox", b.polecenie)

    def test_bez_programu_albo_profilu_to_blad(self):
        for brak in ("program", "profil"):
            u = self.ustawienia()
            u[brak] = ""
            with self.assertRaises(BladChrome):
                uruchom(u)

    def test_bezpiecznik_pamieci_blokuje_start(self):
        start = Start()
        with self.assertRaisesRegex(BladChrome, "za mało pamięci"):
            uruchom(self.ustawienia(min_wolna_pamiec_mb=1500), start, pamiec=800)
        self.assertIsNone(start.polecenie)  # Chrome nie ruszył
        c, _ = uruchom(self.ustawienia(min_wolna_pamiec_mb=1500), pamiec=2000)
        self.assertEqual(c.port, 4321)
        c, _ = uruchom(self.ustawienia(min_wolna_pamiec_mb=0), pamiec=10)  # 0 = wyłączony
        self.assertEqual(c.port, 4321)

    def test_profil_zajety_przez_inny_chrome(self):
        u = self.ustawienia()
        (Path(u["profil"]) / "DevToolsActivePort").write_text("999\n/x\n", encoding="utf-8")
        with self.assertRaisesRegex(BladChrome, "profil zajęty"):
            uruchom(u, Start(AtrapaProcesu(kod=0), zapisz_port=False))

    def test_chrome_padl_od_razu_z_podpowiedzia_o_piaskownicy(self):
        log = "Running as root without --no-sandbox is not supported."
        with self.assertRaisesRegex(BladChrome, "bez_piaskownicy"):
            uruchom(self.ustawienia(), Start(AtrapaProcesu(kod=1), zapisz_port=False, log=log))

    def test_brak_portu_w_limicie_konczy_proces(self):
        proces = AtrapaProcesu()
        with mock.patch("automat.chrome_start.time.monotonic", side_effect=[0, 1, 5]):
            with self.assertRaisesRegex(BladChrome, "nie wystartował"):
                uruchom(self.ustawienia(), Start(proces, zapisz_port=False))
        self.assertIn("terminate", proces.ruchy)

    def test_pusty_i_niepelny_plik_portu_czeka_na_pelna_linie_z_portem(self):
        """Chrome najpierw tworzy pusty DevToolsActivePort, a dopiero potem dopisuje numer portu i ścieżkę."""
        u = self.ustawienia()
        plik = Path(u["profil"]) / "DevToolsActivePort"
        kolejne = iter(["", "432", "\n", "abc\n", "0\n", "70000\n", "4321\n/devtools/browser/x\n"])

        class StartZPustymPlikiem(Start):
            def __call__(self, polecenie, env=None, stdout=None, stderr=None):
                proces = super().__call__(polecenie, env=env, stdout=stdout, stderr=stderr)
                plik.write_text(next(kolejne), encoding="utf-8")
                return proces

        def dopisz(_s):
            plik.write_text(next(kolejne), encoding="utf-8")

        c = Chrome.uruchom(
            u,
            start=StartZPustymPlikiem(zapisz_port=False),
            srodowisko={"PATH": "/usr/bin"},
            http=AtrapaHttp(),
            cdp=AtrapaCdp(),
            pamiec=None,
            spij=dopisz,
        )
        self.assertEqual(c.port, 4321)

    def test_pusty_plik_portu_do_konca_limitu_zabija_proces_bez_indexerror(self):
        u = self.ustawienia()
        plik = Path(u["profil"]) / "DevToolsActivePort"
        proces = AtrapaProcesu()

        class StartZPustym(Start):
            def __call__(self, polecenie, env=None, stdout=None, stderr=None):
                p = super().__call__(polecenie, env=env, stdout=stdout, stderr=stderr)
                plik.write_text("", encoding="utf-8")
                return p

        with mock.patch("automat.chrome_start.time.monotonic", side_effect=[0, 1, 5]):
            with self.assertRaisesRegex(BladChrome, "nie wystartował"):
                uruchom(u, StartZPustym(proces, zapisz_port=False))
        self.assertIn("terminate", proces.ruchy)

    def test_nieoczekiwany_wyjatek_przy_czekaniu_zabija_proces(self):
        proces = AtrapaProcesu()

        def wyjatek(_s):
            raise RuntimeError("przerwano")

        with self.assertRaisesRegex(RuntimeError, "przerwano"):
            Chrome.uruchom(
                self.ustawienia(),
                start=Start(proces, zapisz_port=False),
                srodowisko={"PATH": "/usr/bin"},
                http=AtrapaHttp(),
                cdp=AtrapaCdp(),
                pamiec=None,
                spij=wyjatek,
            )
        self.assertIn("terminate", proces.ruchy)

    def test_pusta_lista_adresow_nie_sprawdza_adresu(self):
        h = AtrapaHttp()
        uruchom(self.ustawienia(proxy_adres_oczekiwany=[]), http=h)
        self.assertFalse([s for m, s in h.wywolania if s.startswith("/json/new")])

    def test_adres_spoza_listy_konczy_chrome_i_zglasza_blad(self):
        cdp = AtrapaCdp(**{"Runtime.evaluate": wartosc('{"s": "complete"}')})
        proces = AtrapaProcesu()
        with self.assertRaisesRegex(BladChrome, "spoza listy"):
            uruchom(self.ustawienia(proxy_adres_oczekiwany=["203.0.113.5"]), Start(proces), cdp=cdp)
        self.assertIn(("Browser.close", {}), cdp.wywolania)
        self.assertIn("wait", proces.ruchy)

    def test_adres_z_listy_przechodzi(self):
        class Cdp(AtrapaCdp):
            def __call__(self, metoda, parametry=None):
                super().__call__(metoda, parametry)
                if metoda == "Runtime.evaluate" and "innerText" in parametry["expression"]:
                    return wartosc("203.0.113.5\n")
                return wartosc('{"s": "complete"}')

        c, _ = uruchom(self.ustawienia(proxy_adres_oczekiwany=["203.0.113.5"]), cdp=Cdp())
        self.assertEqual(c.port, 4321)

    def test_sprawdz_adres_czeka_az_karta_zejdzie_z_about_blank(self):
        stany = iter([
            '{"s": "complete", "a": "about:blank"}',
            '{"s": "complete", "a": "about:blank"}',
            '{"s": "complete", "a": "https://ifconfig.me/ip"}',
        ])

        class Cdp(AtrapaCdp):
            def __init__(self):
                super().__init__()
                self.odczyt_body = 0

            def __call__(self, metoda, parametry=None):
                super().__call__(metoda, parametry)
                if metoda == "Runtime.evaluate" and "innerText" in parametry["expression"]:
                    self.odczyt_body += 1
                    return wartosc("203.0.113.5\n" if self.odczyt_body and len(self.wywolania) >= 4 else "")
                return wartosc(next(stany))

        cdp = Cdp()
        c, _ = uruchom(self.ustawienia(proxy_adres_oczekiwany=["203.0.113.5"]), cdp=cdp)
        self.assertEqual(c.port, 4321)
        self.assertEqual(cdp.odczyt_body, 1)


class TestSprzatanie(unittest.TestCase):
    def test_sprzatnij_zamyka_przegladarke_i_czeka_na_proces(self):
        proces, cdp = AtrapaProcesu(), AtrapaCdp()
        c = Chrome(1, "K", proces, AtrapaHttp(), cdp)
        c.sprzatnij()
        self.assertEqual(cdp.wywolania, [("Browser.close", {})])
        self.assertEqual(proces.ruchy, ["wait"])
        c.sprzatnij()  # drugi raz nic nie robi
        self.assertEqual(len(cdp.wywolania), 1)

    def test_po_10_s_sigterm(self):
        proces = AtrapaProcesu(czeka=True)
        Chrome(1, "K", proces, AtrapaHttp(), AtrapaCdp()).sprzatnij()
        self.assertEqual(proces.ruchy[:2], ["wait-przekroczony", "terminate"])

    def test_blad_browser_close_nie_przerywa_sprzatania(self):
        proces = AtrapaProcesu()
        Chrome(1, "K", proces, AtrapaHttp(), AtrapaCdp(**{"Browser.close": BladChrome("padło")})).sprzatnij()
        self.assertIn("wait", proces.ruchy)

    def test_podlaczony_agent_nie_zamyka_cudzego_chrome(self):
        cdp = AtrapaCdp()
        Chrome.polacz(4321, "K", http=AtrapaHttp(), cdp=cdp).sprzatnij()
        self.assertEqual(cdp.wywolania, [])


if __name__ == "__main__":
    unittest.main()
