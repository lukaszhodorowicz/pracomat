"""Testy pośrednika sieciowego portali czujki: ustawienie `posrednik` w konfiguracji, wybór drogi zapytania, odmowa pośrednika, prawdziwy SOCKS5."""

import datetime as dt
import http.server
import io
import socket
import socketserver
import threading
import unittest
import urllib.error

from atrapy import KORZEN  # noqa: F401 — ustawia ścieżkę

from czujka import uruchom
from czujka.http import BladHttp, Http, PosrednikNiedostepny, jawny_adres
from czujka.konfiguracja import DOMYSLNE, BladKonfiguracji
from pomoc_frazy import sprawdz
from czujka.zrodla import himalayas, jobicy

TERAZ = dt.datetime(2026, 11, 6, 14, 0, tzinfo=dt.timezone.utc)
ADRES = "socks5h://127.0.0.1:1080"  # adres wymyślony do testów


class Odp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def geturl(self):
        return "https://x.test/"


def jako_json(tekst='{"jobs": []}'):
    return Odp(tekst.encode())


class Droga:
    """Atrapa drogi zapytania: zapisuje adresy, które nią poszły, i oddaje odpowiedź JSON (albo rzuca podany wyjątek)."""

    def __init__(self, wyjatek=None, tresc='{"jobs": []}'):
        self.adresy = []
        self.wyjatek = wyjatek
        self.tresc = tresc

    def __call__(self, zapytanie, timeout=None):
        self.adresy.append(zapytanie.full_url)
        if self.wyjatek:
            raise self.wyjatek
        return jako_json(self.tresc)


def klient(bezposrednio, przez):
    """`Http` z atrapami: `bezposrednio` to połączenie bez pośrednika, `przez[adres]` droga przez danego pośrednika."""
    zbudowane = []

    def fabryka(adres):
        zbudowane.append(adres)
        return przez[adres]

    return Http(odstep_s=0, otworz=bezposrednio, otworz_przez=fabryka, spij=lambda s: None, zegar=lambda: 0.0), zbudowane


def ustawienia(**portale):
    wylaczone = {n: {"wlaczony": False} for n in DOMYSLNE if n not in portale}
    return sprawdz({"portale": wylaczone | portale, "agregatory": {"frazy": ["automation"]}})


class TestKonfiguracjaPosrednika(unittest.TestCase):
    def test_domyslnie_pusty_dla_kazdego_portalu_takze_linkedina(self):
        u = sprawdz({"portale": {"linkedin": {"kolejnosc": ["g"], "grupy": {"g": ["x"]}}}})
        self.assertEqual(set(u.portale), set(DOMYSLNE))
        self.assertTrue(all(ust["posrednik"] == "" for ust in u.portale.values()))

    def test_wpis_portalu_trafia_tylko_do_tego_portalu(self):
        u = sprawdz({"portale": {"linkedin": {"wlaczony": False}, "remoterocketship": {"posrednik": ADRES}}})
        self.assertEqual(u.portale["remoterocketship"]["posrednik"], ADRES)
        self.assertEqual(u.portale["jobicy"]["posrednik"], "")

    def test_zle_adresy_zatrzymuja_czujke_z_czytelnym_powodem(self):
        for zly in ("127.0.0.1:1080", "ftp://127.0.0.1:1080", "socks5h://127.0.0.1", "socks5h://:1080", 5):
            with self.subTest(zly=zly), self.assertRaisesRegex(BladKonfiguracji, "portale.jobicy.posrednik"):
                sprawdz({"portale": {"linkedin": {"wlaczony": False}, "jobicy": {"posrednik": zly}}})

    def test_linkedin_moze_miec_posrednika_jak_kazdy_portal(self):
        u = sprawdz({"portale": {"linkedin": {"kolejnosc": ["g"], "grupy": {"g": ["x"]}, "posrednik": ADRES}}})
        self.assertEqual(u.portale["linkedin"]["posrednik"], ADRES)
        self.assertEqual(u.portale["jobicy"]["posrednik"], "")
        with self.assertRaisesRegex(BladKonfiguracji, "portale.linkedin.posrednik"):
            sprawdz({"portale": {"linkedin": {"kolejnosc": ["g"], "grupy": {"g": ["x"]}, "posrednik": "bez-schematu"}}})

    def test_jawny_adres_nie_pokazuje_hasla(self):
        self.assertEqual(jawny_adres("socks5h://uzytkownik:tajne@127.0.0.1:1080"), "socks5h://127.0.0.1:1080")


class TestDrogaZapytania(unittest.TestCase):
    def test_zapytanie_idzie_przez_posrednika_a_po_wyczyszczeniu_bezposrednio(self):
        bezp, przez = Droga(), Droga()
        http, zbudowane = klient(bezp, {ADRES: przez})
        http.ustaw_posrednika(ADRES)
        http.tekst("https://x.test/a")
        http.ustaw_posrednika("")
        http.tekst("https://x.test/b")
        self.assertEqual(przez.adresy, ["https://x.test/a"])
        self.assertEqual(bezp.adresy, ["https://x.test/b"])
        self.assertEqual(zbudowane, [ADRES])

    def test_posrednik_tylko_dla_portalu_ktory_go_ma_a_nastepny_idzie_bezposrednio(self):
        bezp, przez = Droga(), Droga()
        http, _ = klient(bezp, {ADRES: przez})
        u = ustawienia(himalayas={"frazy": ["a", "b"], "posrednik": ADRES}, jobicy={"frazy": ["c"]})
        wyniki = uruchom.zbierz_portale(u, set(), {}, TERAZ, http)
        self.assertEqual([w.portal for w in wyniki], ["himalayas", "jobicy"])
        self.assertEqual(len(przez.adresy), 2)
        self.assertTrue(all(a.startswith(himalayas.URL) for a in przez.adresy))
        self.assertEqual(len(bezp.adresy), 1)
        self.assertTrue(bezp.adresy[0].startswith(jobicy.URL))
        self.assertEqual(http.posrednik, "")  # po biegu klient wraca do połączenia bezpośredniego

    def test_odmowa_posrednika_to_blad_tego_portalu_a_nastepny_portal_dziala(self):
        odmowa = urllib.error.URLError(ConnectionRefusedError(61, "Connection refused"))
        bezp = Droga(tresc='{"jobs": [{"id": "1", "jobTitle": "AI Operations"}]}')
        przez = Droga(wyjatek=odmowa)
        http, _ = klient(bezp, {ADRES: przez})
        u = ustawienia(himalayas={"frazy": ["a"], "posrednik": ADRES}, jobicy={"frazy": ["c"]})
        himalayas_w, jobicy_w = uruchom.zbierz_portale(u, set(), {}, TERAZ, http)
        self.assertEqual(len(przez.adresy), 1)  # bez ponawiania: odmowa pośrednika nie mija sama
        self.assertTrue(any("pośrednik niedostępny: socks5h://127.0.0.1:1080" in b for b in himalayas_w.bledy), himalayas_w.bledy)
        self.assertEqual(jobicy_w.bledy, [])
        self.assertEqual(len(bezp.adresy), 1)

    def test_odmowa_bez_posrednika_nie_jest_odmowa_posrednika(self):
        bezp = Droga(wyjatek=urllib.error.URLError(ConnectionRefusedError(61, "Connection refused")))
        http, _ = klient(bezp, {})
        with self.assertRaises(Exception) as c:
            http.tekst("https://x.test/a", odczekania=(1,))
        self.assertNotIsInstance(c.exception, PosrednikNiedostepny)
        self.assertEqual(len(bezp.adresy), 2)  # zwykłe ponowienie

    def test_kazdy_niedostepny_posrednik_to_jedno_zapytanie_bez_ponawiania(self):
        # limit czasu na połączenie (adres bez odpowiedzi, 2 s), nazwa nie do rozwiązania i obie na każdy schemat
        for adres in ("http://10.255.255.1:3128", "http://nieistnieje.invalid:3128", "socks5h://nieistnieje.invalid:1080"):
            with self.subTest(adres=adres):
                http = Http(odstep_s=0, spij=lambda s: None)
                http.ustaw_posrednika(adres)
                with self.assertRaisesRegex(PosrednikNiedostepny, f"pośrednik niedostępny: {adres}$"):
                    http.tekst("https://przyklad.test/a", odczekania=(1,), timeout=2)
                self.assertEqual(http.licznik["zapytania"], 1)

    def test_limit_czasu_na_odczyt_odpowiedzi_to_zwykly_blad_sieci_z_ponowieniem(self):
        bezp = Droga(wyjatek=TimeoutError("timed out"))
        http, _ = klient(Droga(), {ADRES: bezp})
        http.ustaw_posrednika(ADRES)
        with self.assertRaises(BladHttp) as c:
            http.tekst("https://x.test/a", odczekania=(1,))
        self.assertNotIsInstance(c.exception, PosrednikNiedostepny)
        self.assertEqual(len(bezp.adresy), 2)

    def test_martwy_posrednik_konczy_portal_po_pierwszym_zapytaniu_a_nastepny_ma_pelny_budzet(self):
        zegar = [0.0]

        def martwy(zapytanie, timeout=None):  # łączenie z pośrednikiem czeka do limitu czasu
            zegar[0] += 30
            raise urllib.error.URLError(TimeoutError("timed out"))

        bezp = Droga()
        http = Http(odstep_s=0, otworz=bezp, otworz_przez=lambda a: martwy, spij=lambda s: zegar.__setitem__(0, zegar[0] + s), zegar=lambda: zegar[0])
        u = ustawienia(jobicy={"posrednik": ADRES, "frazy": [f"fraza{i}" for i in range(11)]}, remoteok={"frazy": ["a"]})
        budzety = []
        ustaw = http.ustaw_budzet
        http.ustaw_budzet = lambda s: (budzety.append(s), ustaw(s))[1]
        jobicy_w, remoteok_w = uruchom.zbierz_portale(u, set(), {}, TERAZ, http, limit_calosci_s=300)
        self.assertEqual(jobicy_w.zapytania, 1)
        self.assertTrue(jobicy_w.przerwany)
        self.assertEqual(zegar[0], 30.0)  # czas całego biegu = jedno czekanie martwego pośrednika; reszta fraz nie czekała
        self.assertEqual(budzety[:2], [300.0, 270.0])  # następny portal dostaje cały pozostały czas biegu (nie spalony na 11 frazach)
        self.assertEqual(remoteok_w.zapytania, 1)
        self.assertEqual(len(bezp.adresy), 1)

    def test_prawdziwa_odmowa_socks_na_zamknietym_porcie(self):
        try:
            import socks  # noqa: F401
        except ImportError:
            self.skipTest("brak PySocks")
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        http = Http(odstep_s=0)
        http.ustaw_posrednika(f"socks5h://127.0.0.1:{port}")
        with self.assertRaisesRegex(PosrednikNiedostepny, f"pośrednik niedostępny: socks5h://127.0.0.1:{port}"):
            http.tekst("http://cel.test/a", timeout=5)


class Socks5(socketserver.ThreadingTCPServer):
    """Minimalny pośrednik SOCKS5 (bez uwierzytelniania) łączący z celem na lokalnym porcie; zapisuje nazwy hostów z żądań."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, cel_port):
        super().__init__(("127.0.0.1", 0), Socks5.Obsluga)
        self.cel_port = cel_port
        self.hosty = []

    class Obsluga(socketserver.BaseRequestHandler):
        def handle(self):
            k = self.request
            k.recv(262)  # powitanie: wersja, liczba metod, metody
            k.sendall(b"\x05\x00")
            typ = k.recv(4)[3]
            assert typ == 3, "oczekuję nazwy hosta (socks5h)"
            dl = k.recv(1)[0]
            self.server.hosty.append(k.recv(dl).decode())
            k.recv(2)  # port celu
            cel = socket.create_connection(("127.0.0.1", self.server.cel_port))
            k.sendall(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")

            def przekaz(a, b):
                try:
                    while d := a.recv(65536):
                        b.sendall(d)
                except OSError:
                    pass
                finally:
                    try:
                        b.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass

            w = threading.Thread(target=przekaz, args=(cel, k))
            w.start()
            przekaz(k, cel)
            w.join()
            cel.close()


class TestPrawdziwySocks(unittest.TestCase):
    def test_zapytanie_przechodzi_przez_socks5h_a_nazwe_hosta_rozwiazuje_posrednik(self):
        try:
            import socks  # noqa: F401
        except ImportError:
            self.skipTest("brak PySocks")

        class Cel(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                tresc = b'{"jobs": [], "ok": true}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(tresc)))
                self.end_headers()
                self.wfile.write(tresc)

            def log_message(self, *a):
                pass

        cel = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Cel)
        posrednik = Socks5(cel.server_address[1])
        watki = [threading.Thread(target=s.serve_forever, daemon=True) for s in (cel, posrednik)]
        for w in watki:
            w.start()
        self.addCleanup(lambda: [s.shutdown() or s.server_close() for s in (cel, posrednik)])
        http_klient = Http(odstep_s=0)
        http_klient.ustaw_posrednika(f"socks5h://127.0.0.1:{posrednik.server_address[1]}")
        odp = http_klient.json("http://cel.test/lista", timeout=10)  # nazwa `cel.test` nie istnieje w DNS: działa tylko przez pośrednika
        self.assertEqual(odp, {"jobs": [], "ok": True})
        self.assertEqual(posrednik.hosty, ["cel.test"])


if __name__ == "__main__":
    unittest.main()
