"""Klient HTTP dla API zewnętrznego agenta (`/<token-panelu>/api/agent/…`).

Używa wyłącznie biblioteki standardowej Pythona (`urllib.request`, `http.client`), bez bezpośredniego
dostępu do plików, bazy faktów ani `stan.db`. Błędy HTTP i sieciowe zamienia na czytelne komunikaty
po polsku bez śladu stosu i bez ujawniania tokenów w treści błędu.
"""

from __future__ import annotations

import http.client
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from automat.czeka_jedno import JednoNaraz

ZMIENNA_PANEL_URL = "CV_MATCH_PANEL_URL"
ZMIENNA_AGENT_TOKEN = "CV_MATCH_AGENT_TOKEN"
DOMYSLNY_TIMEOUT_S = 30.0
DOMYSLNY_TIMEOUT_SSE_S = 70.0

_OPISY_KODOW = {
    400: "Błąd żądania",
    403: "Brak dostępu",
    404: "Nie znaleziono",
    405: "Niedozwolona metoda",
    409: "Konflikt stanu",
    429: "Przekroczono limit",
    500: "Błąd serwera panelu",
    502: "Błąd magazynu ofert",
    503: "Serwer panelu chwilowo niedostępny",
}


class BladKonfiguracjiMCP(ValueError):
    """Brak lub niepoprawne zmienne środowiskowe serwera MCP."""


def normalizuj_adres_panelu(adres: str) -> str:
    """Usuwa końcowe ukośniki oraz ewentualny dopisek `/api/agent` i sprawdza schemat http(s)."""
    czysty = (adres or "").strip().rstrip("/")
    if czysty.endswith("/api/agent"):
        czysty = czysty[: -len("/api/agent")].rstrip("/")
    czesci = urllib.parse.urlsplit(czysty)
    if czesci.scheme not in ("http", "https") or not czesci.netloc:
        raise BladKonfiguracjiMCP(
            f"Niepoprawny adres w {ZMIENNA_PANEL_URL}: podaj pełny adres http(s) panelu z tokenem w ścieżce."
        )
    if not czesci.path or czesci.path == "/":
        raise BladKonfiguracjiMCP(
            f"Brak tokena panelu w ścieżce {ZMIENNA_PANEL_URL} (oczekiwano np. http://127.0.0.1:8898/<token-panelu>)."
        )
    return czysty


def konfiguracja_ze_srodowiska(env: dict[str, str] | None = None) -> tuple[str, str]:
    """Odczytuje `(panel_url, agent_token)` ze zmiennych środowiskowych."""
    zrodlo = os.environ if env is None else env
    panel_url = (zrodlo.get(ZMIENNA_PANEL_URL) or "").strip()
    agent_token = (zrodlo.get(ZMIENNA_AGENT_TOKEN) or "").strip()
    braki = []
    if not panel_url:
        braki.append(ZMIENNA_PANEL_URL)
    if not agent_token:
        braki.append(ZMIENNA_AGENT_TOKEN)
    if braki:
        raise BladKonfiguracjiMCP(
            f"Brak wymaganych zmiennych środowiskowych: {', '.join(braki)}. "
            f"Ustaw {ZMIENNA_PANEL_URL} (adres panelu z tokenem w ścieżce) oraz {ZMIENNA_AGENT_TOKEN} (token agenta)."
        )
    return normalizuj_adres_panelu(panel_url), agent_token


def _opis_bledu_http(kod: int, cialo: bytes) -> str:
    prefiks = _OPISY_KODOW.get(kod, "Błąd API")
    opis = ""
    if cialo:
        try:
            dane = json.loads(cialo.decode("utf-8", "replace"))
            if isinstance(dane, dict) and dane.get("blad"):
                opis = str(dane["blad"]).strip()
        except ValueError:
            opis = ""
    if not opis:
        if kod == 403:
            opis = "sprawdź token agenta i jego zakres uprawnień"
        elif kod == 404:
            opis = "sprawdź adres panelu lub numer oferty"
        elif kod == 409:
            opis = "stan oferty albo bazy zmienił się w międzyczasie; odśwież dane i spróbuj ponownie"
        elif kod == 429:
            opis = "wyczerpano dzienny limit cykli agenta"
        else:
            opis = "serwer panelu odrzucił żądanie"
    return f"{prefiks} ({kod}): {opis}"


class KlientAPI:
    """Wykonuje żądania JSON oraz otwiera strumień SSE względem API zewnętrznego agenta."""

    def __init__(
        self,
        panel_url: str,
        agent_token: str,
        *,
        timeout_s: float = DOMYSLNY_TIMEOUT_S,
        timeout_sse_s: float = DOMYSLNY_TIMEOUT_SSE_S,
    ) -> None:
        self.panel_url = normalizuj_adres_panelu(panel_url)
        self.agent_token = str(agent_token or "").strip()
        if not self.agent_token:
            raise BladKonfiguracjiMCP(f"Pusty token agenta ({ZMIENNA_AGENT_TOKEN}).")
        self.timeout_s = float(timeout_s)
        self.timeout_sse_s = float(timeout_sse_s)
        czesci = urllib.parse.urlsplit(self.panel_url)
        self._schemat = czesci.scheme
        self._host = czesci.hostname or ""
        self._port = czesci.port or (443 if czesci.scheme == "https" else 80)
        self._prefiks_sciezki = f"{czesci.path.rstrip('/')}/api/agent"
        self._sekrety = tuple(s for s in (self.agent_token, czesci.path.strip("/").split("/")[0]) if len(s) >= 8)
        self._czeka_jedno = JednoNaraz()

    def _oczyszczony_opis(self, tekst: str) -> str:
        wynik = str(tekst or "").strip()
        for sekret in self._sekrety:
            if sekret in wynik:
                wynik = wynik.replace(sekret, "<ukryty>")
        return wynik

    def _adres(self, sciezka: str, zapytanie: dict[str, Any] | None = None) -> str:
        cel = f"{self.panel_url}/api/agent/{sciezka.lstrip('/')}"
        if zapytanie:
            q = urllib.parse.urlencode(
                {k: v for k, v in zapytanie.items() if v is not None and v != ""},
                doseq=True,
            )
            if q:
                cel = f"{cel}?{q}"
        return cel

    def wywolaj(
        self,
        metoda: str,
        sciezka: str,
        *,
        zapytanie: dict[str, Any] | None = None,
        cialo: dict[str, Any] | None = None,
    ) -> tuple[bool, Any]:
        """Wykonuje jedno żądanie HTTP do API agenta; zwraca `(True, dane_json)` albo `(False, komunikat_pl)`.

        `GET czeka` idzie najwyżej jedno naraz: kto zapyta, gdy poprzednie trwa (kanał po ponownym połączeniu,
        narzędzie `co_czeka`), dostaje wynik trwającego zamiast wysyłać drugie zapytanie do panelu.
        """
        if metoda.upper() == "GET" and sciezka.strip("/") == "czeka" and not zapytanie and cialo is None:
            return self._czeka_jedno.wynik("czeka", lambda: self._wyslij_zadanie("GET", "czeka", None, None))
        return self._wyslij_zadanie(metoda, sciezka, zapytanie, cialo)

    def _wyslij_zadanie(
        self, metoda: str, sciezka: str, zapytanie: dict[str, Any] | None, cialo: dict[str, Any] | None
    ) -> tuple[bool, Any]:
        naglowki = {
            "Authorization": f"Bearer {self.agent_token}",
            "Accept": "application/json",
        }
        dane_b: bytes | None = None
        if cialo is not None:
            dane_b = json.dumps(cialo, ensure_ascii=False).encode("utf-8")
            naglowki["Content-Type"] = "application/json; charset=utf-8"

        req = urllib.request.Request(
            self._adres(sciezka, zapytanie),
            data=dane_b,
            headers=naglowki,
            method=metoda.upper(),
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as odp:  # noqa: S310 — adres z konfiguracji
                surowe = odp.read()
        except urllib.error.HTTPError as e:
            try:
                tresc_bledu = e.read()
            except OSError:
                tresc_bledu = b""
            return False, self._oczyszczony_opis(_opis_bledu_http(int(e.code), tresc_bledu))
        except urllib.error.URLError as e:
            powod = self._oczyszczony_opis(str(getattr(e, "reason", e)))
            return False, f"Nie udało się połączyć z panelem cv-match: {powod or 'brak odpowiedzi serwera'}"
        except TimeoutError:
            return False, "Przekroczono czas oczekiwania na odpowiedź panelu cv-match."
        except OSError as e:
            return False, f"Błąd połączenia z panelem cv-match: {self._oczyszczony_opis(str(e))}"

        if not surowe:
            return True, {}
        try:
            return True, json.loads(surowe.decode("utf-8", "replace"))
        except ValueError:
            return False, "Panel cv-match zwrócił odpowiedź w niepoprawnym formacie JSON."

    def otworz_sse(self, last_event_id: int | None = None) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        """Otwiera połączenie HTTP(S) do strumienia `GET /api/agent/zdarzenia` z opcjonalnym `Last-Event-ID`."""
        cls = http.client.HTTPSConnection if self._schemat == "https" else http.client.HTTPConnection
        conn = cls(self._host, self._port, timeout=self.timeout_sse_s)
        naglowki = {
            "Authorization": f"Bearer {self.agent_token}",
            "Accept": "text/event-stream",
            "Cache-Control": "no-cache",
        }
        if last_event_id is not None:
            naglowki["Last-Event-ID"] = str(int(last_event_id))
        try:
            conn.request("GET", f"{self._prefiks_sciezki}/zdarzenia", headers=naglowki)
            resp = conn.getresponse()
        except Exception:
            conn.close()
            raise
        return conn, resp
