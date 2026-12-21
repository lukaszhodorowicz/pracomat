"""Adapter kolejki scaleń dla wspólnego potoku kodu: przyjmuje zgłoszenia PR, pokazuje je i obraca kolejkę.

Użycie (z korzenia repozytorium): python3 potok/kolejka.py --stan KATALOG projekt|list|submit|przetworz
- projekt:   JSON {"repo": "właściciel/nazwa"} z origin, także przy pustej kolejce.
- list:      lista JSON zgłoszeń (pr, head zgłoszony, state i pola dodatkowe).
- submit:    czyta ze stdin JSON {repo, pr, head, review, authorization, requested_by}; nie rozmawia z GitHubem.
- przetworz: jeden obrót pracy (woła go timer); drugi obrót naraz kończy od razu kodem 0.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automat import blokada
from potok import kolejka_obrot
from potok.kolejka_gh import repo_z_origin, wykonaj_program
from potok.kolejka_magazyn import Magazyn

RX_COMMIT = re.compile(r"[0-9a-f]{40}")


def _blad(tekst: str) -> int:
    print(f"kolejka: {tekst}", file=sys.stderr)
    return 1


def _wypisz(stdout, dane) -> int:
    stdout.write(json.dumps(dane, ensure_ascii=False) + "\n")
    return 0


def _zgloszenie(tekst: str, repo: str) -> dict | str:
    """Sprawdzone zgłoszenie ze stdin albo tekst odmowy."""
    try:
        dane = json.loads(tekst)
    except ValueError:
        return "wejście nie jest JSON-em"
    if not isinstance(dane, dict):
        return "wejście nie jest obiektem JSON"
    if str(dane.get("repo") or "").lower() != repo.lower():
        return f"zgłoszenie dla repozytorium {dane.get('repo')!r}, a ta kolejka obsługuje {repo}"
    pr, head = dane.get("pr"), dane.get("head")
    if isinstance(pr, str) and pr.isdigit():
        pr = int(pr)
    if type(pr) is not int or pr <= 0:
        return "brak numeru PR (pole pr)"
    if not isinstance(head, str) or not RX_COMMIT.fullmatch(head):
        return "brak pełnego commita głowy (pole head, 40 znaków)"
    reszta = {
        pole: str(dane.get(pole) or "")
        for pole in ("review", "authorization", "requested_by")
    }
    return {"repo": repo, "pr": pr, "head": head, **reszta}


def _submit(stan: str, wykonaj, stdin, stdout) -> int:
    repo = repo_z_origin(wykonaj)
    if not repo:
        return _blad("git nie zna origin, nie wiem, którą kolejkę obsługuję")
    z = _zgloszenie(stdin.read(), repo)
    if isinstance(z, str):
        return _blad(z)
    magazyn = Magazyn(stan)
    try:
        nowe = magazyn.dodaj(z)
    finally:
        magazyn.zamknij()
    return _wypisz(
        stdout, {"repo": repo, "pr": z["pr"], "head": z["head"], "nowe": nowe}
    )


def _przetworz(stan: str, wykonaj) -> int:
    zamek = blokada.zajmij(Path(stan).expanduser() / "przetworz.lock")
    if zamek is None:
        print("kolejka: inny obrót trwa, kończę bez pracy", file=sys.stderr)
        return 0
    try:
        magazyn = Magazyn(stan)
        try:
            kolejka_obrot.obrot(magazyn, wykonaj)
        finally:
            magazyn.zamknij()
    finally:
        zamek.close()
    return 0


def main(argv=None, wykonaj=None, stdin=None, stdout=None) -> int:
    parser = argparse.ArgumentParser(
        description="Adapter kolejki scaleń (stan w SQLite w katalogu --stan)."
    )
    parser.add_argument(
        "--stan", required=True, help="katalog stanu kolejki, poza repozytorium"
    )
    parser.add_argument("polecenie", choices=("projekt", "list", "submit", "przetworz"))
    a = parser.parse_args(argv)
    wykonaj = wykonaj or wykonaj_program
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    if a.polecenie == "projekt":
        repo = repo_z_origin(wykonaj)
        return _wypisz(stdout, {"repo": repo}) if repo else _blad("git nie zna origin")
    if a.polecenie == "list":
        magazyn = Magazyn(a.stan)
        try:
            return _wypisz(stdout, magazyn.lista())
        finally:
            magazyn.zamknij()
    if a.polecenie == "submit":
        return _submit(a.stan, wykonaj, stdin, stdout)
    return _przetworz(a.stan, wykonaj)


if __name__ == "__main__":
    sys.exit(main())
