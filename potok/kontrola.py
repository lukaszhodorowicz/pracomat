"""Kontrola działającej wersji dla wspólnego potoku kodu: mówi, który commit leży w katalogu wydania i czy jest czysty.

Użycie (z korzenia repozytorium): python3 potok/kontrola.py --wydanie KATALOG --podglad ID [--url ADRES]
Na stdout jeden obiekt JSON {"ok", "repo", "sha", "podglad", "powody"}. `ok` = true tylko, gdy KATALOG jest
repozytorium git tego samego repo co bieżący katalog, śledzone pliki są bez zmian, a przy --url odpowiedź to HTTP 200.
Kod 0, gdy JSON wypisany (także z ok = false); kod ≠ 0 tylko przy błędzie wewnętrznym albo braku argumentu.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path


def nazwa_repo(adres: str) -> str:
    """`właściciel/nazwa` z adresu origin (https, ssh albo ścieżka); pusty tekst, gdy adres nie ma dwóch członów."""
    czlony = [
        c
        for c in adres.strip()
        .rstrip("/")
        .removesuffix(".git")
        .replace(":", "/")
        .split("/")
        if c
    ]
    return "/".join(czlony[-2:]) if len(czlony) >= 2 else ""


def _git(katalog, *argumenty: str) -> tuple[int, str]:
    try:
        w = subprocess.run(
            ["git", "-C", str(katalog), *argumenty],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)
    return w.returncode, w.stdout.strip()


def _origin(katalog) -> str:
    kod, adres = _git(katalog, "remote", "get-url", "origin")
    return nazwa_repo(adres) if kod == 0 else ""


def _odpowiedz(url: str) -> str:
    """Pusty tekst, gdy adres odpowiada HTTP 200; inaczej powód."""
    if not url.lower().startswith(("http://", "https://")):
        return f"adres {url} nie jest adresem http(s)"
    try:
        with urllib.request.urlopen(url, timeout=15) as odpowiedz:
            status = odpowiedz.status
    except urllib.error.HTTPError as e:
        status = e.code
    except (OSError, ValueError) as e:
        return f"adres {url} nie odpowiada: {e}"
    return "" if status == 200 else f"adres {url} odpowiada HTTP {status}, nie 200"


def sprawdz(wydanie, podglad: str, url: str | None = None) -> dict:
    """Wynik kontroli katalogu wydania względem repozytorium z bieżącego katalogu."""
    powody: list[str] = []
    repo = sha = ""
    katalog = Path(wydanie).expanduser()
    kod, korzen = (
        _git(katalog, "rev-parse", "--show-toplevel") if katalog.is_dir() else (1, "")
    )
    if kod != 0 or Path(korzen).resolve() != katalog.resolve():
        powody.append(f"{katalog} nie jest katalogiem głównym repozytorium git")
    else:
        kod, glowa = _git(katalog, "rev-parse", "--verify", "HEAD^{commit}")
        if kod == 0 and len(glowa) == 40:
            sha = glowa
        else:
            powody.append(f"{katalog}: nie da się odczytać commita HEAD")
        repo = _origin(katalog)
        tutaj = _origin(".")
        if not repo:
            powody.append(f"{katalog}: brak origin")
        if not tutaj:
            powody.append(
                "bieżący katalog nie jest repozytorium git z origin, nie ma z czym porównać"
            )
        elif repo and repo != tutaj:
            powody.append(
                f"katalog wydania należy do {repo}, a bieżące repozytorium to {tutaj}"
            )
        kod, zmiany = _git(katalog, "status", "--porcelain", "--untracked-files=no")
        if kod != 0:
            powody.append(f"{katalog}: nie da się sprawdzić zmian w śledzonych plikach")
        elif zmiany:
            powody.append(
                f"{katalog}: zmienione śledzone pliki ({len(zmiany.splitlines())})"
            )
    if url:
        powod = _odpowiedz(url)
        if powod:
            powody.append(powod)
    return {
        "ok": not powody,
        "repo": repo,
        "sha": sha,
        "podglad": podglad,
        "powody": powody,
    }


def main(argv=None, stdout=None) -> int:
    parser = argparse.ArgumentParser(
        description="Kontrola działającej wersji w katalogu wydania."
    )
    parser.add_argument("--wydanie", required=True, help="katalog z klonem wydania")
    parser.add_argument(
        "--podglad",
        required=True,
        help="identyfikator podglądu, wraca w wyniku bez zmian",
    )
    parser.add_argument(
        "--url", help="adres działającej aplikacji; ma odpowiedzieć HTTP 200"
    )
    a = parser.parse_args(argv)
    try:
        wynik = sprawdz(a.wydanie, a.podglad, a.url)
    except Exception as e:  # noqa: BLE001 — błąd wewnętrzny: bez JSON-u, kod ≠ 0
        print(f"kontrola: błąd wewnętrzny: {e}", file=sys.stderr)
        return 1
    (stdout or sys.stdout).write(json.dumps(wynik, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
