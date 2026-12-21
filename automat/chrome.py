"""Sterownik Chrome przez CDP (faza 1): te same metody co most Safari, ale po gołym protokole DevTools.

Chrome żyje osobno (start w `chrome_start.py`: własny profil, `--remote-debugging-port=0`), a każdy proces
agenta podłącza się do karty po identyfikatorze: `Chrome.polacz(port, okno)`. Transport da się podmienić
w testach: `http(metoda, sciezka)` (adresy `/json/...`) i `cdp(metoda, parametry)` (jedna komenda protokołu
na jednym gnieździe websocket, bez nagłówka Origin, który Chrome od wersji 111 odrzuca). Zamknąć Chrome
(`sprzatnij`) może tylko proces, który go uruchomił.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from automat import chrome_start as cs
from automat.chrome_start import BladChrome

# Chrome odkodowuje całe zapytanie `/json/new?<adres>` i tnie je na `&`, więc adres kodujemy w całości (pomiar 08.11:
# surowy adres z `&b=2#cz` dochodził jako `?a=1`; zakodowany wraca bit w bit, także `%20`, `+` i `#`).
BEZPIECZNE_W_ADRESIE = ":/"


def _http_na_porcie(port: int, limit: int):
    """Domyślny transport `/json/...`: żądanie HTTP do 127.0.0.1; odpowiedź JSON albo {"tekst": ...}."""

    def http(metoda: str, sciezka: str):
        zadanie = urllib.request.Request(
            f"http://127.0.0.1:{port}{sciezka}", method=metoda
        )
        try:
            with urllib.request.urlopen(zadanie, timeout=limit) as o:
                tekst = o.read().decode("utf-8", "replace")
        except (OSError, urllib.error.URLError) as e:
            raise BladChrome(f"Chrome nie odpowiada na porcie {port}: {e}") from e
        try:
            return json.loads(tekst)
        except ValueError:
            return {"tekst": tekst}

    return http


class Chrome:
    """Karta Chrome jednego biegu agenta; `okno` to identyfikator karty (id celu CDP)."""

    def __init__(
        self,
        port,
        okno=None,
        proces=None,
        http=None,
        cdp=None,
        limit=60,
        spij=time.sleep,
    ):
        self.port, self.okno, self.proces, self.limit, self.spij = (
            port,
            okno,
            proces,
            limit,
            spij,
        )
        self.http = http or _http_na_porcie(port, limit)
        self.cdp = cdp or self._cdp_websocket
        self._czeka_na_adres = False

    @classmethod
    def polacz(cls, port: int, okno: str | None = None, **kw) -> Chrome:
        """Podłączenie do Chrome uruchomionego przez inny proces (agent w osobnym poleceniu)."""
        return cls(port, okno, **kw)

    @property
    def polaczenie(self) -> dict:
        """Opis do `bieg.json`, z którego `przegladarka.z_biegu` odtwarza sterownik."""
        return {"rodzaj": "chrome", "port": self.port, "okno": self.okno}

    def _cdp_websocket(self, metoda: str, parametry: dict | None = None) -> dict:
        """Jedna komenda CDP: gniazdo do karty okna (do przeglądarki dla `Browser.*`), odpowiedź o tym samym id."""
        try:
            import websocket
        except ImportError as e:
            raise BladChrome(
                "brak biblioteki websocket-client (pip install websocket-client)"
            ) from e
        if metoda.startswith("Browser."):
            url = self.http("GET", "/json/version").get("webSocketDebuggerUrl", "")
        elif self.okno is None:
            raise BladChrome("okno biegu nie jest otwarte")
        else:
            url = f"ws://127.0.0.1:{self.port}/devtools/page/{self.okno}"
        try:
            gniazdo = websocket.create_connection(
                url, timeout=self.limit, suppress_origin=True
            )
            try:
                gniazdo.send(
                    json.dumps({"id": 1, "method": metoda, "params": parametry or {}})
                )
                while True:
                    odp = json.loads(gniazdo.recv())
                    if odp.get("id") == 1:
                        break
            finally:
                gniazdo.close()
        except websocket.WebSocketConnectionClosedException as e:
            if metoda == "Browser.close":  # Chrome zamyka gniazdo bez odpowiedzi
                return {}
            raise BladChrome(f"{metoda}: Chrome zamknął połączenie") from e
        except (OSError, ValueError, websocket.WebSocketException) as e:
            raise BladChrome(f"{metoda}: {e}") from e
        if "error" in odp:
            raise BladChrome(f"{metoda}: {str(odp['error'])[:200]}")
        return odp.get("result") or {}

    def _ewaluuj(self, wyrazenie: str):
        """`Runtime.evaluate` z `returnByValue`; wyjątek strony to BladChrome."""
        w = self.cdp(
            "Runtime.evaluate", {"expression": wyrazenie, "returnByValue": True}
        )
        if w.get("exceptionDetails"):
            e = w["exceptionDetails"]
            opis = (e.get("exception") or {}).get("description") or e.get("text") or "?"
            raise BladChrome(f"wyjątek strony: {opis[:200]}")
        return (w.get("result") or {}).get("value")

    def otworz(self, adres: str) -> str:
        """Nowa karta z adresem (PUT /json/new); inne karty strony zamykamy, w oknie biegu ma być jedna. Zwraca id."""
        nowa = self.http("PUT", "/json/new?" + quote(adres, safe=BEZPIECZNE_W_ADRESIE))
        if not isinstance(nowa, dict) or not nowa.get("id"):
            raise BladChrome(f"Chrome nie otworzył karty: {str(nowa)[:160]}")
        self.okno = nowa["id"]
        cel = adres.strip().lower()
        self._czeka_na_adres = bool(cel) and cel != "about:blank"
        karty = self.http("GET", "/json/list")
        for k in karty if isinstance(karty, list) else []:
            if k.get("type") == "page" and k.get("id") != self.okno:
                self.http("GET", "/json/close/" + k["id"])
        return self.okno

    def js(self, kod: str) -> dict:
        """Wykonuje JavaScript w karcie biegu; skrypt zwraca tekst JSON, tu wynik po `json.loads`."""
        surowy = self._ewaluuj(kod)
        if not isinstance(surowy, str):
            raise BladChrome(
                f"skrypt strony nie zwrócił tekstu JSON: {str(surowy)[:160]!r}"
            )
        try:
            return json.loads(surowy)
        except ValueError as e:
            raise BladChrome(f"skrypt strony nie zwrócił JSON: {surowy[:160]!r}") from e

    def adres(self) -> str:
        """Bieżący adres karty biegu."""
        return str(self._ewaluuj("location.href") or "")

    def idz(self, adres: str) -> None:
        """Przejście karty biegu pod adres; błąd nawigacji (np. brak DNS) to BladChrome."""
        w = self.cdp("Page.navigate", {"url": adres})
        if w.get("errorText"):
            raise BladChrome(f"nawigacja do {adres[:80]}: {w['errorText']}")
        self._czeka_na_adres = False

    def czy_laduje(self) -> bool:
        """Czy strona jeszcze się ładuje (document.readyState ≠ complete albo nowa karta stoi jeszcze na about:blank)."""
        w = self.js("JSON.stringify({s: document.readyState, a: location.href})")
        if self._czeka_na_adres:
            if w.get("a") in ("about:blank", ""):
                return True
            self._czeka_na_adres = False
        return w.get("s") != "complete"

    def granice(self) -> tuple:
        """(x, y, szerokość, wysokość) widocznej części karty."""
        w = self.js("JSON.stringify({w: innerWidth, h: innerHeight})")
        return 0, 0, int(w["w"]), int(w["h"])

    def zamknij(self) -> None:
        """Zamyka kartę biegu."""
        if self.okno is not None:
            okno, self.okno = self.okno, None
            self._czeka_na_adres = False
            self.http("GET", "/json/close/" + okno)

    def zrzut(self, plik: str) -> bool:
        """PNG całej strony (`captureBeyondViewport`); błąd to False, dowód tekstowy wystarcza."""
        try:
            w = self.cdp(
                "Page.captureScreenshot",
                {"format": "png", "captureBeyondViewport": True},
            )
            dane = base64.b64decode(w.get("data") or "")
            if not dane:
                return False
            Path(plik).write_bytes(dane)
        except (BladChrome, OSError, ValueError):
            return False
        return os.path.getsize(plik) > 0

    def sprzatnij(self) -> None:
        """Zamyka Chrome (Browser.close), czeka na wyjście procesu, po 10 s SIGTERM. Bez własnego procesu nic nie robi."""
        if self.proces is None:
            return
        try:
            self.cdp("Browser.close", {})
        except BladChrome:
            pass
        try:
            self.proces.wait(timeout=10)
        except subprocess.TimeoutExpired:
            cs.zabij(self.proces)
        self.proces = None

    def _sprawdz_adres(self, adres: str, oczekiwane: list) -> None:
        """Otwiera stronę z adresem wyjściowym; adres spoza listy to BladChrome."""
        self.otworz(adres)
        for _ in range(15):
            self.spij(1)
            if not self.czy_laduje():
                break
        tekst = str(
            self._ewaluuj("document.body ? document.body.innerText : ''") or ""
        ).strip()
        if tekst not in oczekiwane:
            raise BladChrome(
                f"proxy daje adres {tekst[:80]!r} spoza listy proxy_adres_oczekiwany"
            )

    @classmethod
    def uruchom(
        cls,
        ustawienia: dict,
        start=subprocess.Popen,
        srodowisko=None,
        http=None,
        cdp=None,
        pamiec=None,
        spij=time.sleep,
    ) -> Chrome:
        """Start Chrome według `[przegladarka]`: bezpiecznik pamięci, własny profil, port z DevToolsActivePort."""
        proces, plik_portu, dziennik, przed, u = cs.uruchom_proces(
            ustawienia, start, srodowisko, pamiec
        )
        limit = int(u["limit_startu_s"])

        def polacz(port: int):
            c = cls(port, None, proces, http, cdp, limit, spij)
            try:
                c.http("GET", "/json/version")
            except BladChrome:
                return None
            return c

        c = cs.czekaj_na_chrome(
            proces, plik_portu, dziennik, przed, limit, spij, polacz
        )
        if u.get("proxy_adres_oczekiwany"):
            try:
                c._sprawdz_adres(
                    u["adres_sprawdzenia_adresu"], list(u["proxy_adres_oczekiwany"])
                )
            except BladChrome:
                c.sprzatnij()
                raise
        return c
