"""Wspólna obsługa odpowiedzi HTTP panelu i serwera zamykającego strumienie SSE."""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from automat import agent_zdarzenia


class SerwerPanelu(ThreadingHTTPServer):
    """Wielowątkowy serwer panelu z czystym zamykaniem otwartych strumieni SSE."""

    daemon_threads = True

    def __init__(self, *a, nadzor_krokow=None, **kw):
        self._stop_sse = threading.Event()
        self._nadzor_krokow = nadzor_krokow
        self._nastepna_kontrola = 0.0
        super().__init__(*a, **kw)

    def service_actions(self) -> None:
        teraz = time.monotonic()
        if self._nadzor_krokow is not None and teraz >= self._nastepna_kontrola:
            self._nastepna_kontrola = teraz + 5.0
            self._nadzor_krokow()

    def shutdown(self) -> None:
        self._stop_sse.set()
        agent_zdarzenia.powiadom()
        super().shutdown()


class ObslugaHTTP(BaseHTTPRequestHandler):
    """Wysyła odpowiedzi panelu i chroni token w adresie przed zapisem do logów."""

    def _odpowiedz(self, kod: int, tresc: str | bytes, typ: str = "text/plain; charset=utf-8", naglowki=None) -> None:
        dane = tresc if isinstance(tresc, bytes) else tresc.encode()
        self.send_response(kod)
        for n, w in (("Content-Type", typ), ("Content-Length", str(len(dane))), ("Cache-Control", "no-store"),
                     ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer")):
            self.send_header(n, w)
        for n, w in (naglowki or {}).items():
            if n.lower() != "content-length":
                self.send_header(n, w)
        self.end_headers()
        self.wfile.write(dane)

    def log_message(self, *a):
        """Bez logów dostępu: ścieżka zawiera token."""
