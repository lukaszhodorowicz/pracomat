"""Konfiguracja lokalnego pośrednika narzędzi dla sesji Claude."""

import json
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from model_narzedzia import sprawdz
from automat import slad

NAZWA = "cv_match_narzedzia"
USTAWIENIA = json.dumps({"disableAllHooks": True, "disableClaudeAiConnectors": True})
INSTRUKCJA = (
    "\n\nNARZĘDZIA: zamiast wbudowanych narzędzi używaj odpowiedników "
    "z serwera MCP cv_match_narzedzia (bash, read, write, glob, grep, jeśli przyznano)."
)
_SERWER = Path(__file__).resolve().with_name("codex_narzedzia_mcp.py")


@contextmanager
def sesja(narzedzia, dozwolone, katalog, env):
    """Polityka i katalog procesu istnieją tylko przez czas wywołania Claude."""
    lista = sprawdz(narzedzia, dozwolone)
    with tempfile.TemporaryDirectory(prefix="cv-match-claude-") as roboczy:
        serwery, zgody = {}, []
        if lista:
            polityka = Path(roboczy) / "polityka.json"
            polityka.write_text(json.dumps({
                "katalog": str(Path(katalog or tempfile.gettempdir()).resolve()),
                "narzedzia": narzedzia,
                "dozwolone": lista,
                "env": {str(k): str(v) for k, v in (env or {}).items()},
            }), encoding="utf-8")
            serwery[NAZWA] = {"command": sys.executable, "args": [str(_SERWER), str(polityka)]}
            zgody = [f"mcp__{NAZWA}__{n.strip().lower()}" for n in narzedzia.split(",")]
        yield roboczy, serwery, zgody



@slad.wezel("Narzędzie MCP", typ="tool", pomin=("env",))
def wywolaj(serwer, metoda, params, env, timeout):
    """Jedno wywołanie lokalnego MCP. Ten sam proces weryfikuje zgody i opakowuje wynik co w CLI."""
    wiadomosc = {"jsonrpc": "2.0", "id": 1, "method": metoda, "params": params}
    proces = subprocess.run(
        [serwer["command"], *serwer["args"]],
        input=json.dumps(wiadomosc, ensure_ascii=False) + "\n",
        capture_output=True, text=True, timeout=timeout, env=env, check=True,
    )
    return json.loads(proces.stdout)["result"]
