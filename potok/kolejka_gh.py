"""Rozmowa kolejki scaleń z GitHubem: wszystkie wywołania `gh` i `git` idą przez jedną wstrzykiwaną funkcję `wykonaj`.

`wykonaj(lista_argumentów) -> (kod, stdout, stderr)`. Kod ≠ 0 z `gh` to błąd przejściowy (`BladPrzejsciowy`),
poza `gh pr merge`: o scaleniu rozstrzyga odczyt stanu PR, nie kod polecenia. Filtrów (`--jq`) nie używamy.
"""

from __future__ import annotations

import json
import subprocess

TESTY = "testy / testy"  # nazwa sprawdzenia, które jako jedyne decyduje o zieleni
# Wyniki przebiegu, które są wynikiem testów; pominięty, anulowany i neutralny niczego nie rozstrzygają.
ROZSTRZYGAJACE = ("success", "failure", "timed_out")
POLA_PR = "number,state,isDraft,headRefOid,baseRefName,mergeCommit"


class BladPrzejsciowy(Exception):
    """Wywołanie `gh` nie powiodło się albo oddało coś nieczytelnego; obrót kończy się bez zmiany stanu."""


def wykonaj_program(argv) -> tuple[int, str, str]:
    """Prawdziwe uruchomienie `gh` albo `git` (bez powłoki); brak programu i przekroczony czas to kod ≠ 0."""
    try:
        w = subprocess.run(
            list(argv), capture_output=True, text=True, timeout=120, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, "", str(e)
    return w.returncode, w.stdout, w.stderr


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


def repo_z_origin(wykonaj) -> str:
    """Repozytorium z `git remote get-url origin`; pusty tekst, gdy git nie zna origin."""
    kod, wyjscie, _ = wykonaj(["git", "remote", "get-url", "origin"])
    return nazwa_repo(wyjscie) if kod == 0 else ""


class Gh:
    """Odczyty i polecenia GitHuba dla jednego repozytorium."""

    def __init__(self, wykonaj, repo: str):
        self.wykonaj = wykonaj
        self.repo = repo

    def _gh(self, *argumenty: str) -> str:
        kod, wyjscie, blad = self.wykonaj(["gh", *argumenty])
        if kod != 0:
            raise BladPrzejsciowy(
                f"gh {' '.join(argumenty[:3])}: kod {kod}: {(blad or wyjscie).strip()[:300]}"
            )
        return wyjscie

    def _json(self, *argumenty: str):
        tekst = self._gh(*argumenty)
        try:
            return json.loads(tekst)
        except ValueError as e:
            raise BladPrzejsciowy(
                f"gh {' '.join(argumenty[:3])}: odpowiedź nie jest JSON-em"
            ) from e

    def _api(self, sciezka: str) -> dict:
        dane = self._json("api", f"repos/{self.repo}/{sciezka}")
        if not isinstance(dane, dict):
            raise BladPrzejsciowy(f"gh api {sciezka}: odpowiedź nie jest obiektem")
        return dane

    def pr(self, nr: int) -> dict:
        """Stan PR: `state` (OPEN/CLOSED/MERGED), `isDraft`, `headRefOid`, `baseRefName`, `mergeCommit`."""
        dane = self._json("pr", "view", str(nr), "--repo", self.repo, "--json", POLA_PR)
        if (
            not isinstance(dane, dict)
            or not dane.get("headRefOid")
            or not dane.get("state")
        ):
            raise BladPrzejsciowy(
                f"gh pr view {nr}: brak stanu albo głowy w odpowiedzi"
            )
        return dane

    def testy(self, commit: str) -> str:
        """Wynik sprawdzenia „testy / testy” na commicie: `zielone`, `czerwone`, `w toku` albo `brak`.

        Liczy się wyłącznie to jedno sprawdzenie, a w nim najnowszy ROZSTRZYGNIĘTY przebieg (`ROZSTRZYGAJACE`);
        o tym, który jest najnowszy, mówi `completed_at` (kolejność na liście i `id` nic nie znaczą). Przebiegi
        pominięte, anulowane, neutralne i trwające nie są wynikiem: głowa PR, który był szkicem, ma pominięte
        „testy / testy”, a właściwy przebieg dochodzi później. Bez rozstrzygniętego wynik to `w toku` albo `brak`.
        """
        dane = self._api(f"commits/{commit}/check-runs?per_page=100")
        przebiegi = [
            s
            for s in dane.get("check_runs") or []
            if isinstance(s, dict) and s.get("name") == TESTY
        ]
        rozstrzygniete = [
            s
            for s in przebiegi
            if s.get("status") == "completed" and s.get("conclusion") in ROZSTRZYGAJACE
        ]
        if not rozstrzygniete:
            trwa = any(s.get("status") != "completed" for s in przebiegi)
            return "w toku" if trwa else "brak"
        # Przy tym samym czasie zakończenia wygrywa przebieg czerwony (ostrożniej).
        ostatni = max(
            rozstrzygniete,
            key=lambda s: (
                str(s.get("completed_at") or ""),
                s.get("conclusion") != "success",
            ),
        )
        return "zielone" if ostatni.get("conclusion") == "success" else "czerwone"

    def rodzice(self, commit: str) -> list[str]:
        return [
            r.get("sha", "")
            for r in self._api(f"commits/{commit}").get("parents") or []
        ]

    def czubek_main(self) -> str:
        czubek = (self._api("branches/main").get("commit") or {}).get("sha")
        if not czubek:
            raise BladPrzejsciowy("gh api branches/main: brak commita w odpowiedzi")
        return czubek

    def aktualna(self, czubek_main: str, glowa: str) -> bool:
        """Czy `glowa` zawiera podany czubek main (nie jest za nim ani o jeden commit)."""
        dane = self._api(f"compare/{czubek_main}...{glowa}")
        if not isinstance(dane.get("behind_by"), int):
            raise BladPrzejsciowy("gh api compare: brak behind_by w odpowiedzi")
        return dane["behind_by"] == 0

    def aktualizuj_galaz(self, nr: int, glowa: str) -> None:
        """Prosi GitHuba o wciągnięcie main do gałęzi PR; `expected_head_sha` odmawia, gdy głowa jest już inna."""
        self._gh(
            "api",
            "-X",
            "PUT",
            f"repos/{self.repo}/pulls/{nr}/update-branch",
            "-f",
            f"expected_head_sha={glowa}",
        )

    def scal(self, nr: int, glowa: str) -> tuple[bool, str]:
        """Scala PR zwykłym scaleniem, tylko gdy jego głową jest `glowa`; zwraca (czy kod 0, opis błędu)."""
        kod, wyjscie, blad = self.wykonaj(
            [
                "gh",
                "pr",
                "merge",
                str(nr),
                "--repo",
                self.repo,
                "--merge",
                "--match-head-commit",
                glowa,
            ]
        )
        return kod == 0, (blad or wyjscie).strip()[:300]

    def zlec_wydanie(self, commit: str) -> None:
        self._gh(
            "workflow",
            "run",
            "wypusc.yml",
            "--repo",
            self.repo,
            "--ref",
            "main",
            "-f",
            f"commit={commit}",
        )
