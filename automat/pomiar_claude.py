"""Przechwytuje rzeczywisty ładunek CLI na lokalnej atrapie Anthropic Messages."""

import json
import os
import tempfile
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch


@contextmanager
def przechwytuj():
    import model

    class Atrapa(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path.partition("?")[0] == "/v1/messages":
                cialo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.server.zapytanie = cialo
            odp = b'{"type":"error","error":{"type":"invalid_request_error","message":"lokalny pomiar"}}'
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(odp)))
            self.end_headers()
            self.wfile.write(odp)

        def log_message(self, *_):
            pass

    with tempfile.TemporaryDirectory(prefix="cv-match-pomiar-cli-") as katalog:
        with ThreadingHTTPServer(("127.0.0.1", 0), Atrapa) as serwer:
            env = {
                "PATH": os.environ.get("PATH", ""),
                "HOME": katalog,
                "CLAUDE_CONFIG_DIR": katalog,
                "ANTHROPIC_API_KEY": "lokalna-atrapa",
                "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{serwer.server_port}",
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                "IS_SANDBOX": "1",
            }

            def zmierz(funkcja, *args, **kwargs):
                serwer.zapytanie = None
                with suppress(model.BladModelu):
                    funkcja(*args, **kwargs)
                if serwer.zapytanie is None:
                    raise RuntimeError("Claude CLI nie wysłał zapytania do lokalnej atrapy")
                return serwer.zapytanie

            watek = Thread(target=serwer.serve_forever, daemon=True)
            watek.start()
            try:
                with patch.object(model, "_srodowisko_cli", return_value=env), patch.object(model, "_zapisz"):
                    yield zmierz
            finally:
                serwer.shutdown()
                watek.join()


def tresc_zapytania(cialo):
    """Zachowuje granice ról i bloków oraz definicje narzędzi poprzedzające system."""
    czesci = []
    punkty = {}
    dlugosc = 0

    def dodaj(tekst, punkt):
        nonlocal dlugosc
        dlugosc += bool(czesci) + len(tekst)
        czesci.append(tekst)
        if punkt:
            punkty[dlugosc] = 3600 if punkt.get("ttl") == "1h" else 300

    for narzedzie in cialo.get("tools") or []:
        definicja = {k: v for k, v in narzedzie.items() if k != "cache_control"}
        dodaj(json.dumps(definicja, ensure_ascii=False, sort_keys=True), narzedzie.get("cache_control"))
    for rola, bloki in [("system", cialo.get("system") or [])] + [
        (m["role"], m["content"]) for m in cialo["messages"]
    ]:
        for blok in ([{"text": bloki}] if isinstance(bloki, str) else bloki):
            if "text" in blok:
                tekst = blok["text"]
            else:
                tekst = json.dumps({k: v for k, v in blok.items() if k != "cache_control"},
                                   ensure_ascii=False, sort_keys=True)
            dodaj(f"<{rola}>\n{tekst}", blok.get("cache_control"))
    konfiguracja = json.dumps(
        {klucz: cialo.get(klucz) for klucz in ("model", "output_config", "thinking", "speed")},
        sort_keys=True,
    )
    return "\n".join(czesci), punkty, konfiguracja
