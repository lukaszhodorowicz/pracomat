#!/usr/bin/env python3
"""Serwer MCP dla dostawcy `chatgpt` (Codex): techniczne wymuszenie `narzedzia` i `dozwolone` w kodzie.

Codex CLI uruchamia się zawsze w piaskownicy `read-only` z wyłączoną powłoką (`--disable shell_tool`,
`--disable unified_exec`). Jedyną drogą do plików i skryptów dla agenta jest ten serwer stdio MCP,
który przed każdym odczytem, zapisem i uruchomieniem sprawdza reguły z `vps/model_narzedzia.py`
i uruchamia wyłącznie wskazany skrypt przez `subprocess.run(..., shell=False)` — bez powłoki.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from automat import slad_podproces  # noqa: E402
from model_narzedzia import sprawdz  # noqa: E402
from model_obca_tresc import opakuj  # noqa: E402

OPERATORY_POWLOKI = {";", "&", "&&", "|", "||", ">", ">>", "<", "<<", "(", ")"}
MAKS_WYNIK = 60000
TIMEOUT_SKRYPTU = 180


def _parsuj_reguly(dozwolone: list[str]) -> dict[str, list]:
    """Rozbija listę zgód Claude Code na mapę narzędzie → lista reguł (prefiks argv albo (Path, czy_katalog))."""
    reguly: dict[str, list] = {"Bash": [], "Read": [], "Write": [], "Glob": [], "Grep": []}
    for z in dozwolone:
        narz, sep, reszta = z.partition("(")
        narz = narz.strip()
        if not sep or not reszta.endswith(")") or narz not in reguly:
            continue
        wnetrze = reszta[:-1].strip()
        if narz == "Bash":
            if wnetrze.endswith(":*"):
                wnetrze = wnetrze[:-2].strip()
            prefiks = shlex.split(wnetrze)
            if prefiks:
                reguly["Bash"].append(prefiks)
        else:
            czy_kat = wnetrze.endswith("/**")
            sc = wnetrze[:-3] if czy_kat else wnetrze
            if sc.startswith("//"):
                sc = sc[1:]
            reguly[narz].append((Path(sc).expanduser().resolve(), czy_kat))
    return reguly


def _rozwin_sciezke(sciezka: str, katalog: Path) -> Path:
    p = Path(sciezka).expanduser()
    return (p if p.is_absolute() else katalog / p).resolve()


def _dozwolona_sciezka(cel: Path, reguly: list[tuple[Path, bool]]) -> bool:
    for baza, czy_kat in reguly:
        if czy_kat and (cel == baza or baza in cel.parents):
            return True
        if not czy_kat and cel == baza:
            return True
    return False


def _tokeny_bezpieczne(polecenie: str) -> list[str]:
    """Dzieli polecenie bez uruchamiania powłoki; odrzuca operatory łańcuchowania i podstawienia."""
    if not polecenie or any(z in polecenie for z in ("\n", "\r", "`", "$(")):
        raise PermissionError("niedozwolona składnia powłoki w poleceniu")
    lexer = shlex.shlex(polecenie, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    tokeny = list(lexer)
    if not tokeny or any(t in OPERATORY_POWLOKI for t in tokeny):
        raise PermissionError("operatory powłoki (;, &&, |, przekierowania) są zabronione")
    return tokeny


class Serwer:
    def __init__(self, polityka: dict):
        self.katalog = Path(polityka["katalog"]).expanduser().resolve()
        self.narzedzia = [n.strip() for n in (polityka.get("narzedzia") or "").split(",") if n.strip()]
        self.dozwolone = sprawdz(polityka.get("narzedzia") or "", polityka.get("dozwolone"))
        self.reguly = _parsuj_reguly(self.dozwolone)
        self.env = {**os.environ, **{str(k): str(v) for k, v in (polityka.get("env") or {}).items()}}

    def definicje(self) -> list[dict]:
        """Lista narzędzi MCP odpowiadająca wyłącznie narzędziom przyznanym w spisie."""
        dostepne = []
        if "Bash" in self.narzedzia and self.reguly["Bash"]:
            dostepne.append({
                "name": "bash",
                "description": "Uruchamia wyłącznie dozwolony skrypt ze spisu uprawnień (bez powłoki).",
                "inputSchema": {
                    "type": "object",
                    "properties": {"polecenie": {"type": "string"}},
                    "required": ["polecenie"],
                },
            })
        if "Read" in self.narzedzia and self.reguly["Read"]:
            dostepne.append({
                "name": "read",
                "description": "Czyta plik wyłącznie z dozwolonych katalogów (teczka/baza).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "sciezka": {"type": "string"},
                        "offset": {"type": "integer"},
                        "limit": {"type": "integer"},
                    },
                    "required": ["sciezka"],
                },
            })
        if "Write" in self.narzedzia and self.reguly["Write"]:
            dostepne.append({
                "name": "write",
                "description": "Zapisuje plik wyłącznie w dozwolonym katalogu teczki.",
                "inputSchema": {
                    "type": "object",
                    "properties": {"sciezka": {"type": "string"}, "tresc": {"type": "string"}},
                    "required": ["sciezka", "tresc"],
                },
            })
        if "Glob" in self.narzedzia and self.reguly["Glob"]:
            dostepne.append({
                "name": "glob",
                "description": "Wyszukuje pliki według wzorca wyłącznie w dozwolonych katalogach.",
                "inputSchema": {
                    "type": "object",
                    "properties": {"wzorzec": {"type": "string"}, "katalog": {"type": "string"}},
                    "required": ["wzorzec"],
                },
            })
        if "Grep" in self.narzedzia and self.reguly["Grep"]:
            dostepne.append({
                "name": "grep",
                "description": "Szuka wyrażenia regularnego wyłącznie w dozwolonych plikach/katalogach.",
                "inputSchema": {
                    "type": "object",
                    "properties": {"wzorzec": {"type": "string"}, "sciezka": {"type": "string"}},
                    "required": ["wzorzec"],
                },
            })
        return dostepne

    def wywolaj(self, nazwa: str, arg: dict) -> tuple[str, bool]:
        """(tekst, czy_blad) dla jednego wywołania narzędzia MCP."""
        try:
            if nazwa == "bash":
                return self._bash(str(arg.get("polecenie") or "")), False
            if nazwa == "read":
                return self._read(str(arg.get("sciezka") or ""), arg.get("offset"), arg.get("limit")), False
            if nazwa == "write":
                return self._write(str(arg.get("sciezka") or ""), str(arg.get("tresc") or "")), False
            if nazwa == "glob":
                return self._glob(str(arg.get("wzorzec") or ""), arg.get("katalog")), False
            if nazwa == "grep":
                return self._grep(str(arg.get("wzorzec") or ""), arg.get("sciezka")), False
            return f"ODMOWA: nieznane narzędzie {nazwa}", True
        except (PermissionError, ValueError, OSError, subprocess.TimeoutExpired) as e:
            return f"ODMOWA: {e}", True

    def _bash(self, polecenie: str) -> str:
        if "Bash" not in self.narzedzia or not self.reguly["Bash"]:
            raise PermissionError("narzędzie Bash nie jest przyznane")
        argv = _tokeny_bezpieczne(polecenie)
        if not any(len(argv) >= len(p) and argv[: len(p)] == p for p in self.reguly["Bash"]):
            raise PermissionError("polecenie spoza listy dozwolonych skryptów")
        w = subprocess.run(
            argv,
            shell=False,
            cwd=str(self.katalog),
            env=self.env,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SKRYPTU,
        )
        wy = (w.stdout or "") + (f"\n[stderr]\n{w.stderr}" if w.stderr else "")
        if w.returncode != 0:
            # Czytnik wielu stron może zwrócić pełne strony obok błędów pobrania.
            raise OSError(f"kod {w.returncode}: {wy}")
        return wy

    def _read(self, sciezka: str, offset=None, limit=None) -> str:
        if "Read" not in self.narzedzia or not self.reguly["Read"]:
            raise PermissionError("narzędzie Read nie jest przyznane")
        cel = _rozwin_sciezke(sciezka, self.katalog)
        if not _dozwolona_sciezka(cel, self.reguly["Read"]):
            raise PermissionError(f"odczyt poza dozwolonym katalogiem: {sciezka}")
        linie = cel.read_text(encoding="utf-8", errors="replace").splitlines()
        start = max(0, int(offset or 1) - 1)
        koniec = start + int(limit) if limit else len(linie)
        return "\n".join(linie[start:koniec])

    def _write(self, sciezka: str, tresc: str) -> str:
        if "Write" not in self.narzedzia or not self.reguly["Write"]:
            raise PermissionError("narzędzie Write nie jest przyznane")
        cel = _rozwin_sciezke(sciezka, self.katalog)
        if not _dozwolona_sciezka(cel, self.reguly["Write"]):
            raise PermissionError(f"zapis poza dozwolonym katalogiem: {sciezka}")
        cel.parent.mkdir(parents=True, exist_ok=True)
        cel.write_text(tresc, encoding="utf-8")
        return f"Zapisano {cel} ({len(tresc)} zn.)"

    def _glob(self, wzorzec: str, katalog=None) -> str:
        if "Glob" not in self.narzedzia or not self.reguly["Glob"]:
            raise PermissionError("narzędzie Glob nie jest przyznane")
        baza = _rozwin_sciezke(str(katalog or self.katalog), self.katalog)
        if not _dozwolona_sciezka(baza, self.reguly["Glob"]):
            raise PermissionError(f"katalog spoza dozwolonego zakresu: {katalog}")
        pliki = [
            str(p.resolve())
            for p in sorted(baza.glob(wzorzec))
            if _dozwolona_sciezka(p.resolve(), self.reguly["Glob"])
        ]
        return "\n".join(pliki)[:MAKS_WYNIK]

    def _grep(self, wzorzec: str, sciezka=None) -> str:
        if "Grep" not in self.narzedzia or not self.reguly["Grep"]:
            raise PermissionError("narzędzie Grep nie jest przyznane")
        cel = _rozwin_sciezke(str(sciezka or self.katalog), self.katalog)
        if not _dozwolona_sciezka(cel, self.reguly["Grep"]):
            raise PermissionError(f"ścieżka spoza dozwolonego zakresu: {sciezka}")
        rx = re.compile(wzorzec, re.IGNORECASE)
        pliki = [cel] if cel.is_file() else [p for p in sorted(cel.rglob("*")) if p.is_file()]
        trafienia = []
        for p in pliki:
            rp = p.resolve()
            if not _dozwolona_sciezka(rp, self.reguly["Grep"]):
                continue
            for nr, linia in enumerate(rp.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if rx.search(linia):
                    trafienia.append(f"{rp}:{nr}:{linia}")
                    if len(trafienia) >= 200:
                        return "\n".join(trafienia)
        return "\n".join(trafienia)


def _odpowiedz(id_zadania, wynik=None, blad=None) -> None:
    if id_zadania is None:
        return
    wiad = {"jsonrpc": "2.0", "id": id_zadania}
    if blad is not None:
        wiad["error"] = blad
    else:
        wiad["result"] = wynik
    print(json.dumps(wiad, ensure_ascii=False), flush=True)


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("użycie: codex_narzedzia_mcp.py <plik-polityki.json>", file=sys.stderr)
        return 2
    polityka = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    serwer = Serwer(polityka)
    for linia in sys.stdin:
        linia = linia.strip()
        if not linia:
            continue
        try:
            msg = json.loads(linia)
        except ValueError:
            continue
        mid = msg.get("id")
        metoda = msg.get("method")
        params = msg.get("params") or {}
        if metoda == "initialize":
            _odpowiedz(mid, {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "cv_match_narzedzia", "version": "1.0"},
            })
        elif metoda == "ping":
            _odpowiedz(mid, {})
        elif metoda == "tools/list":
            _odpowiedz(mid, {"tools": serwer.definicje()})
        elif metoda == "tools/call":
            nazwa = str(params.get("name") or "")
            argumenty = params.get("arguments") or {}
            tekst, czy_blad = serwer.wywolaj(nazwa, argumenty)
            # Wynik może zawierać tekst strony, pliku lub argumenty podane przez model.
            # Opakowanie po skróceniu wyniku zachowuje obie granice.
            tekst = opakuj(tekst, "wynik narzędzia MCP")
            wynik = {"content": [{"type": "text", "text": tekst}], "isError": czy_blad}
            slad_podproces.narzedzie(serwer.env, nazwa, argumenty, wynik)
            _odpowiedz(mid, wynik)
        elif mid is not None:
            _odpowiedz(mid, blad={"code": -32601, "message": f"nieznana metoda: {metoda}"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
