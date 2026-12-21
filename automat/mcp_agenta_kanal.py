"""Kanał Claude Code (`claude/channel`): strumień SSE `zdarzenia` i synchronizacja `czeka`.

Po starcie oraz po każdym ponownym połączeniu najpierw przekazuje pozycje czekające z `GET /czeka`,
a potem otwiera strumień SSE `GET /zdarzenia` z nagłówkiem `Last-Event-ID`. Każde zdarzenie wysyła
do sesji jako powiadomienie `notifications/claude/channel`. Zerwane połączenie wznawia sam
z rosnącą przerwą między próbami.
"""

from __future__ import annotations

import http.client
import socket
import sys
import threading
import time
from typing import Any, Callable, Iterator

from automat.mcp_agenta_format import (  # noqa: F401 — reeksport dla wygody i testów
    formatuj_pozycje_czeka,
    formatuj_zdarzenie_sse,
    parsuj_strumien_sse,
)
from automat.mcp_agenta_klient import KlientAPI

METODA_KANALU = "notifications/claude/channel"
PRZERWA_START_S = 1.0
PRZERWA_MAKS_S = 60.0


class KanalZdarzen:
    """Wątek w tle przekazujący `czeka` i zdarzenia SSE jako `notifications/claude/channel`."""

    def __init__(
        self,
        klient: KlientAPI,
        wyslij: Callable[[dict[str, Any]], None],
        *,
        przerwa_start_s: float = PRZERWA_START_S,
        przerwa_maks_s: float = PRZERWA_MAKS_S,
        log_blad: Callable[[str], None] | None = None,
    ) -> None:
        self._klient = klient
        self._wyslij = wyslij
        self._przerwa_start_s = float(przerwa_start_s)
        self._przerwa_maks_s = float(przerwa_maks_s)
        self._log = log_blad or (lambda msg: print(f"[cv-match mcp] {msg}", file=sys.stderr, flush=True))
        self._stop = threading.Event()
        self._zamek_pol = threading.Lock()
        self._polaczenie: http.client.HTTPConnection | None = None
        self._watek: threading.Thread | None = None
        self.last_event_id: int | None = None

    def uruchom(self) -> None:
        if self._watek is not None and self._watek.is_alive():
            return
        self._stop.clear()
        self._watek = threading.Thread(target=self._petla, name="cv-match-mcp-kanal", daemon=True)
        self._watek.start()

    def zatrzymaj(self, timeout_s: float = 2.0) -> None:
        self._stop.set()
        self._zamknij_biezace_polaczenie()
        if self._watek is not None and self._watek.is_alive() and threading.current_thread() is not self._watek:
            self._watek.join(timeout=timeout_s)

    def _ustaw_polaczenie(self, conn: http.client.HTTPConnection | None) -> None:
        with self._zamek_pol:
            self._polaczenie = conn

    def _zamknij_biezace_polaczenie(self) -> None:
        with self._zamek_pol:
            conn = self._polaczenie
            self._polaczenie = None
        if conn is None:
            return
        sock = getattr(conn, "sock", None)
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        try:
            conn.close()
        except OSError:
            pass

    def _czekaj(self, sekundy: float) -> bool:
        return self._stop.wait(timeout=sekundy)

    def _wyslij_kanal(self, params: dict[str, Any]) -> None:
        if self._stop.is_set():
            return
        self._wyslij({"jsonrpc": "2.0", "method": METODA_KANALU, "params": params})

    def _przekaz_czeka(self) -> bool:
        """Pobiera `GET /czeka`, wysyła każdą oczekującą pozycję i inicjalizuje `last_event_id` przy pierwszym starcie."""
        ok, dane = self._klient.wywolaj("GET", "czeka")
        if not ok or not isinstance(dane, dict):
            self._log(f"nie udało się pobrać /czeka: {dane}")
            return False
        if self.last_event_id is None and dane.get("ostatnie_zdarzenie_id") is not None:
            try:
                self.last_event_id = int(dane["ostatnie_zdarzenie_id"])
            except (TypeError, ValueError):
                pass
        for poz in dane.get("pozycje") or ():
            if self._stop.is_set():
                break
            if isinstance(poz, dict):
                self._wyslij_kanal(formatuj_pozycje_czeka(poz))
        return True

    def _czytaj_linie_sse(self, resp: http.client.HTTPResponse) -> Iterator[bytes]:
        while not self._stop.is_set():
            linia = resp.readline()
            if not linia:
                break
            yield linia

    def _jedna_sesja_kanalu(self) -> bool:
        """Wykonuje cykl: najpierw `czeka`, potem strumień SSE `zdarzenia`. Zwraca True, jeśli strumień działał zdrowo."""
        if not self._przekaz_czeka():
            return False
        if self._stop.is_set():
            return True

        start_sesji = time.monotonic()
        otrzymano_zdarzenie = False
        conn: http.client.HTTPConnection | None = None
        try:
            conn, resp = self._klient.otworz_sse(last_event_id=self.last_event_id)
            self._ustaw_polaczenie(conn)
            if resp.status != 200:
                self._log(f"strumień /zdarzenia zwrócił HTTP {resp.status}")
                return False
            for ev_id, ev_typ, dane in parsuj_strumien_sse(self._czytaj_linie_sse(resp)):
                if self._stop.is_set():
                    break
                if ev_id is not None:
                    self.last_event_id = ev_id
                if "rodzaj" not in dane and ev_typ:
                    dane = {**dane, "rodzaj": ev_typ}
                self._wyslij_kanal(formatuj_zdarzenie_sse(dane))
                otrzymano_zdarzenie = True
        except (OSError, http.client.HTTPException) as e:
            if not self._stop.is_set():
                self._log(f"przerwane połączenie SSE: {type(e).__name__}")
            return otrzymano_zdarzenie or (time.monotonic() - start_sesji >= max(5.0, self._przerwa_start_s))
        finally:
            self._ustaw_polaczenie(None)
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass
        return otrzymano_zdarzenie or (time.monotonic() - start_sesji >= max(5.0, self._przerwa_start_s))

    def _petla(self) -> None:
        przerwa = self._przerwa_start_s
        while not self._stop.is_set():
            zdrowa = self._jedna_sesja_kanalu()
            if self._stop.is_set():
                break
            if zdrowa:
                przerwa = self._przerwa_start_s
            if self._czekaj(przerwa):
                break
            przerwa = min(przerwa * 2.0, self._przerwa_maks_s)
