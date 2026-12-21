"""Klient HTTP czujki: nagłówki przeglądarki, odstęp między zapytaniami do jednego hosta, odczekania po błędach, wykrywanie blokad.

Wzór: engine/http.py z job-radar (kopia pomysłu, nie zależność). `Blokada` to 403/429 albo strona
logowania zamiast treści (po wyczerpaniu odczekań); `BladHttp` to każdy inny błąd po wyczerpaniu prób.
Atrapa `otworz` (jak `urllib.request.urlopen`) i atrapy `spij`/`zegar` służą testom.
Pośrednik sieciowy (`ustaw_posrednika`) obowiązuje kolejne zapytania, dopóki `uruchom` nie ustawi innego (każdy portal ma swój);
adresy `http://`/`https://` obsługuje `urllib`, `socks5h://` i pokrewne biblioteka PySocks (ładowana dopiero przy pierwszym użyciu).
"""

from __future__ import annotations

import errno
import http.client
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/151.0 Safari/537.36"
)
AGENT_CZUJKI = (
    "Mozilla/5.0 (cv-match czujka remote)"  # agregatory dostają ten sam podpis co w n8n
)
KODY_BLOKADY = (403, 429)


class Blokada(Exception):
    """Portal odmawia: 403, 429 albo ściana logowania mimo odczekań."""


class PrzekroczonyBudzet(Blokada):
    """Budżet czasu portalu wyczerpany: portal kończy bieg jako przerwany i oddaje to, co już zebrał.

    Dziedziczy po `Blokada`, więc każdy portal, który łapie blokadę (i zachowuje zebrane oferty), łapie też to.
    """


class BladHttp(Exception):
    """Zapytanie nie powiodło się mimo prób (sieć, 5xx, 4xx inne niż blokada)."""


class BladPrzejsciowy(BladHttp):
    """Odpowiedź 5xx albo błąd sieci: to samo zapytanie może się udać przy następnej próbie (pula LinkedIna ponawia je sama)."""


class NieWyslano(BladHttp):
    """Zapytanie nie wyszło w sieć, bo klientowi brakuje biblioteki; nie liczy się jako wysłane."""


class PosrednikNiedostepny(BladHttp):
    """Pośrednik portalu odmówił połączenia: ponawianie nic nie da, portal kończy z tym powodem."""


SCHEMATY_POSREDNIKA = ("http", "https", "socks5", "socks5h", "socks4", "socks4a")


def jawny_adres(adres: str) -> str:
    """Adres pośrednika bez hasła (do dziennika): schemat://host:port."""
    c = urllib.parse.urlsplit(adres)
    return f"{c.scheme}://{c.hostname}" + (f":{c.port}" if c.port else "")


def otwieracz_przez_posrednika(adres: str):
    """Funkcja `otworz(zapytanie, timeout=)` wysyłająca zapytania przez pośrednika `adres` (schemat://[użytkownik:hasło@]host:port)."""
    c = urllib.parse.urlsplit(adres)
    if c.scheme in ("http", "https"):
        uchwyt = [urllib.request.ProxyHandler({"http": adres, "https": adres})]
    else:
        try:
            import socks  # PySocks
            import sockshandler
        except ImportError as e:
            raise NieWyslano("pośrednik SOCKS wymaga biblioteki PySocks (pip install PySocks)") from e
        typ = socks.SOCKS5 if c.scheme.startswith("socks5") else socks.SOCKS4
        rdns = c.scheme in ("socks5h", "socks4a")  # nazwy hostów rozwiązuje pośrednik
        # pusty ProxyHandler zastępuje domyślny, który czytałby zmienne środowiska i kierował zapytania obok pośrednika
        uchwyt = [urllib.request.ProxyHandler({}), sockshandler.SocksiPyHandler(typ, c.hostname, c.port, rdns, c.username, c.password)]
    return urllib.request.build_opener(*uchwyt).open


def _odmowa_posrednika(e: BaseException) -> bool:
    """Prawda, gdy błąd znaczy, że z pośrednikiem nie da się połączyć: odmowa, czekanie do limitu czasu na połączenie, brak trasy
    albo nazwa, której nie da się rozwiązać (dla każdego schematu). Odmowa celu przy pośredniku wraca jako odpowiedź HTTP, nie jako błąd gniazda;
    limit czasu na odczyt odpowiedzi (już po połączeniu) to zwykły błąd sieci, nie wina pośrednika."""
    powod = getattr(e, "reason", e)
    if isinstance(powod, (ConnectionRefusedError, socket.gaierror)) or getattr(powod, "errno", None) in (errno.ENETUNREACH, errno.EHOSTUNREACH):
        return True
    if any(k.__name__ == "ProxyConnectionError" for k in type(powod).__mro__):  # PySocks: nie udało się połączyć z pośrednikiem SOCKS
        return True
    return isinstance(e, urllib.error.URLError) and isinstance(powod, TimeoutError)  # urllib opakowuje w URLError tylko fazę łączenia


class Http:
    """GET i POST z odstępem między zapytaniami do jednego hosta; liczniki w `licznik`."""

    def __init__(
        self, odstep_s: float = 1.0, otworz=None, spij=time.sleep, zegar=time.monotonic, otworz_przez=None
    ):
        self.odstep_s = odstep_s
        self._otworz = otworz or urllib.request.urlopen
        self._otworz_przez = otworz_przez or otwieracz_przez_posrednika  # adres pośrednika → funkcja jak `otworz` (atrapa w testach)
        self._otwieracze: dict = {}
        self.posrednik = ""  # pusty = połączenie bezpośrednie
        self._spij = spij
        self._zegar = zegar
        self._ostatnio: dict = {}
        self.termin: float | None = None  # chwila (wg `zegar`), po której portal nie zaczyna kolejnych zapytań ani odczekań
        self.limit_s: float = 0.0
        self.licznik = {"zapytania": 0, "bledy_http": 0, "blokady": 0}

    def kopia(self, *, spij=None, zegar=None) -> Http:
        """Niezależny klient dla osobnego wątku: własny budżet, pośrednik, licznik i odstępy."""
        return Http(
            odstep_s=self.odstep_s,
            otworz=self._otworz,
            spij=self._spij if spij is None else spij,
            zegar=self._zegar if zegar is None else zegar,
            otworz_przez=self._otworz_przez,
        )

    def ustaw_posrednika(self, adres: str | None) -> None:
        """Pośrednik dla kolejnych zapytań (np. jednego portalu); puste albo `None` = połączenie bezpośrednie."""
        self.posrednik = (adres or "").strip()

    def _otwieracz(self):
        """Funkcja otwierająca połączenie: bezpośrednia albo przez bieżącego pośrednika (zapamiętana na adres)."""
        if not self.posrednik:
            return self._otworz
        if self.posrednik not in self._otwieracze:
            self._otwieracze[self.posrednik] = self._otworz_przez(self.posrednik)
        return self._otwieracze[self.posrednik]

    def czas_s(self) -> float:
        """Bieżący czas zegara klienta (sekundy); `uruchom` mierzy nim budżet całej czujki."""
        return self._zegar()

    def ustaw_budzet(self, sekundy: float | None) -> None:
        """Budżet czasu na kolejne zapytania (np. jednego portalu); `None` zdejmuje limit. Liczy się od teraz."""
        self.limit_s = float(sekundy or 0.0)
        self.termin = None if sekundy is None else self._zegar() + float(sekundy)

    def zostalo_s(self) -> float | None:
        """Ile sekund budżetu zostało (może być ujemne); `None` bez limitu."""
        return None if self.termin is None else self.termin - self._zegar()

    def sprawdz_budzet(self, pauza: float = 0.0, ostatnia: str = "") -> None:
        """Rzuca `PrzekroczonyBudzet`, gdy budżet się skończył albo zaplanowana pauza by go przekroczyła (nie czeka na próżno)."""
        zostalo = self.zostalo_s()
        if zostalo is not None and (zostalo <= 0 or pauza > zostalo):
            raise PrzekroczonyBudzet(f"budżet czasu {self.limit_s:g} s wyczerpany" + (f" (ostatnia odpowiedź: {ostatnia})" if ostatnia else ""))

    def pauza(self, sekundy: float) -> None:
        """Tempo portalu: pauza przez ten sam `spij` co odczekania, ale po sprawdzeniu budżetu (nie czeka na próżno)."""
        self.sprawdz_budzet(sekundy)
        self._spij(sekundy)

    def _odstep(self, host: str, odstep_s: float) -> None:
        pauza = self._ostatnio.get(host, float("-inf")) + odstep_s - self._zegar()
        self.sprawdz_budzet(max(pauza, 0.0))
        if pauza > 0:
            self._spij(pauza)
        self._ostatnio[host] = self._zegar()

    def tekst(
        self,
        url: str,
        *,
        parametry: dict | None = None,
        naglowki: dict | None = None,
        dane: bytes | str | None = None,
        odczekania: tuple = (),
        puste_404: bool = False,
        odrzuc=None,
        odstep_s: float | None = None,
        timeout: int = 30,
        blokada_od_razu: bool = False,
    ) -> str:
        """Treść odpowiedzi. `odczekania` to sekundy przed kolejnymi próbami (ponawiane są tylko 403, 429, 5xx, ściana
        logowania i błędy sieci; trwałe 4xx jak 400/404/410 kończą się od razu); `puste_404` zamienia 404 w pusty tekst
        (oferta zdjęta to nie blokada); `odrzuc(adres, treść)` prawdziwe = blokada (np. ściana logowania). `blokada_od_razu`
        rzuca `Blokada` po pierwszej odmowie bez odczekań (ponawia ją wołający, np. pula LinkedIna), a `odczekania` zostają
        tylko dla 5xx i błędów sieci."""
        if parametry:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(parametry)
        cialo = dane.encode("utf-8") if isinstance(dane, str) else dane
        host = urllib.parse.urlparse(url).netloc
        blokada = przejsciowy = False
        otworz = self._otwieracz()
        ostatnia = ""  # ostatnia odpowiedź portalu: budżet wyczerpany po 429 ma to powiedzieć, a nie udawać zwykły brak czasu
        for czekaj in (0, *odczekania):
            self.sprawdz_budzet(czekaj, ostatnia)
            if czekaj:
                self._spij(czekaj)
            self._odstep(host, self.odstep_s if odstep_s is None else odstep_s)
            self.licznik["zapytania"] += 1
            zapytanie = urllib.request.Request(
                url, data=cialo, headers={"User-Agent": AGENT, **(naglowki or {})}
            )
            try:
                with otworz(zapytanie, timeout=timeout) as o:
                    tresc = o.read().decode("utf-8", "replace")
                    adres = o.geturl() if hasattr(o, "geturl") else url
            except urllib.error.HTTPError as e:
                self.licznik["bledy_http"] += 1
                ostatnia = f"HTTP {e.code}"
                if e.code == 404 and puste_404:
                    return ""
                blokada, przejsciowy = e.code in KODY_BLOKADY, 500 <= e.code < 600
                if (blokada and blokada_od_razu) or (not blokada and not przejsciowy):
                    break
                continue
            except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as e:  # także IncompleteRead, BadStatusLine
                self.licznik["bledy_http"] += 1
                if self.posrednik and _odmowa_posrednika(e):
                    raise PosrednikNiedostepny(f"pośrednik niedostępny: {jawny_adres(self.posrednik)}") from e
                blokada, przejsciowy = False, True
                ostatnia = "błąd sieci"
                continue
            if odrzuc and odrzuc(adres, tresc):
                self.licznik["blokady"] += 1
                blokada, przejsciowy = True, False
                ostatnia = "ściana logowania"
                if blokada_od_razu:
                    break
                continue
            return tresc
        raise (Blokada if blokada else BladPrzejsciowy if przejsciowy else BladHttp)(url)

    def json(self, url: str, *, dane_json=None, naglowki: dict | None = None, **reszta):
        """Odpowiedź jako JSON; `dane_json` wysyła jako POST z nagłówkiem JSON."""
        glowne = {"Accept": "application/json", **(naglowki or {})}
        cialo = None
        if dane_json is not None:
            glowne["Content-Type"] = "application/json"
            cialo = json.dumps(dane_json)
        tresc = self.tekst(url, naglowki=glowne, dane=cialo, **reszta)
        try:
            return json.loads(tresc)
        except ValueError as e:
            raise BladHttp(f"odpowiedź nie jest JSON-em: {url}") from e
