"""Wspólne narzędzia testów pakietu `potok/`: uruchamianie `main` modułów, stanowisko kolejki i prawdziwe repozytoria git.

UMOWA DLA KODERA (wspólna dla trzech modułów, szczegóły w nagłówkach plików testów i w `atrapa_gh.py`):
- `potok/kolejka.py`:  `main(argv, wykonaj=..., stdin=..., stdout=...) -> int`
- `potok/kontrola.py`: `main(argv, stdout=...) -> int`
- `potok/wydaj.py`:    `main(argv, stdout=...) -> int`
`argv` to lista bez nazwy programu. Wynik dla maszyny idzie na podany `stdout`, komunikaty dla człowieka na stderr.
Zły zestaw argumentów może skończyć się `SystemExit` z argparse; testy liczą to jako kod wyjścia.
Moduły ładują się zarówno importem (`potok.kolejka`), jak i jako program (`python3 potok/kolejka.py ...` z korzenia repo).
"""

import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

KORZEN = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KORZEN))

from atrapa_gh import AtrapaGh  # noqa: E402

KONCOWE = {"MERGED", "FAIL", "BLOCKED", "CANCELLED", "INFRA"}
# Testowe wywołania gita nie czytają ustawień ani zaczepów użytkownika (globalne hooksPath, podpisy, szablony).
GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_TERMINAL_PROMPT": "0",
}


def modul(nazwa: str):
    """Ładuje `potok.<nazwa>` dopiero w teście: brak modułu daje czerwony test, a nie błąd zbierania pliku."""
    return importlib.import_module(f"potok.{nazwa}")


def uruchom(nazwa: str, argv, **kw) -> tuple[int, str]:
    """Woła `main` modułu z własnym stdout; zwraca (kod wyjścia, tekst ze stdout)."""
    wyjscie = io.StringIO()
    main = modul(nazwa).main
    try:
        kod = main([str(a) for a in argv], stdout=wyjscie, **kw)
    except SystemExit as e:  # argparse
        kod = e.code if isinstance(e.code, int) else 1
    return (0 if kod is None else kod), wyjscie.getvalue()


def katalog_tymczasowy(test: unittest.TestCase) -> Path:
    kat = Path(tempfile.mkdtemp(prefix="potok-test-")).resolve()
    test.addCleanup(shutil.rmtree, kat, True)
    return kat


class Stanowisko:
    """Kolejka w tymczasowym katalogu stanu, podpięta do atrapy GitHuba."""

    def __init__(self, test: unittest.TestCase, gh: AtrapaGh | None = None):
        self.test = test
        self.gh = gh or AtrapaGh()
        self.stan = katalog_tymczasowy(test) / "stan"
        test.addCleanup(self._bez_nieznanych)

    def _bez_nieznanych(self):
        self.test.assertEqual(
            self.gh.nieznane,
            [],
            "kolejka zawołała coś, czego atrapa nie rozumie (umowa: atrapa_gh.py)",
        )

    def polecenie(
        self, *argv, wejscie: str = "", gh: AtrapaGh | None = None
    ) -> tuple[int, str]:
        return uruchom(
            "kolejka",
            ["--stan", self.stan, *argv],
            wykonaj=gh or self.gh,
            stdin=io.StringIO(wejscie),
        )

    def zglos(self, nr: int, head: str | None = None, repo: str | None = None) -> int:
        dane = {
            "repo": repo or self.gh.repo,
            "pr": nr,
            "head": head or self.gh.pr[nr]["head"],
            "review": f"https://github.com/{self.gh.repo}/pull/{nr}#issuecomment-1",
            "authorization": f"https://github.com/{self.gh.repo}/pull/{nr}#issuecomment-2",
            "requested_by": "druzyna-testowa",
        }
        return self.polecenie("submit", wejscie=json.dumps(dane))[0]

    def lista(self) -> list[dict]:
        kod, tekst = self.polecenie("list")
        self.test.assertEqual(kod, 0, "list ma kończyć się kodem 0")
        dane = json.loads(tekst)
        self.test.assertIsInstance(dane, list, "list wypisuje listę JSON")
        return dane

    def wiersz(self, nr: int) -> dict:
        pasujace = [z for z in self.lista() if z.get("pr") == nr]
        self.test.assertEqual(
            len(pasujace), 1, f"oczekiwano jednego zgłoszenia PR {nr}"
        )
        return pasujace[0]

    def obroty(self, ile: int = 1) -> None:
        for _ in range(ile):
            kod, _ = self.polecenie("przetworz")
            self.test.assertEqual(
                kod,
                0,
                "przetworz kończy się kodem 0 także wtedy, gdy zgłoszenie nie przeszło",
            )

    def obracaj_do(self, nr: int, stany, limit: int = 8) -> dict:
        """Obraca kolejkę, aż zgłoszenie dojdzie do jednego ze stanów; liczba kroków na obrót jest sprawą kodera."""
        stany = {stany} if isinstance(stany, str) else set(stany)
        for _ in range(limit):
            self.obroty(1)
            w = self.wiersz(nr)
            if w["state"] in stany:
                return w
            if w["state"] in KONCOWE:
                break
        self.test.fail(
            f"PR {nr}: stan {self.wiersz(nr)['state']}, oczekiwano {sorted(stany)} w {limit} obrotach"
        )


def git(kat, *argumenty: str) -> str:
    wynik = subprocess.run(
        ["git", "-C", str(kat), *argumenty],
        capture_output=True,
        text=True,
        env={**os.environ, **GIT_ENV},
        check=False,
    )
    if wynik.returncode:
        raise AssertionError(f"git {' '.join(argumenty)}: {wynik.stderr}")
    return wynik.stdout.strip()


def glowa(kat) -> str:
    return git(kat, "rev-parse", "HEAD")


def commit(kat, plik: str = "plik.txt", tresc: str = "tresc\n") -> str:
    (Path(kat) / plik).write_text(tresc, encoding="utf-8")
    git(kat, "add", plik)
    git(kat, "commit", "-q", "-m", f"zmiana {plik}")
    return glowa(kat)


class Repozytoria:
    """Lokalny „origin” (katalog bare `<wlasciciel>/<nazwa>.git`), klon roboczy i klon wydania na gałęzi `produkcja`."""

    def __init__(self, test: unittest.TestCase, nazwa: str = "przyklad/aplikacja"):
        self.nazwa = nazwa
        self.baza = katalog_tymczasowy(test)
        self.origin = self.baza / f"{nazwa}.git"
        self.origin.parent.mkdir(parents=True)
        git(
            self.baza, "init", "-q", "--bare", "--initial-branch=main", str(self.origin)
        )
        self.robocze = self.baza / "robocze"
        git(self.baza, "init", "-q", "--initial-branch=main", str(self.robocze))
        git(self.robocze, "remote", "add", "origin", str(self.origin))
        commit(self.robocze, "plik.txt", "wersja 1\n")
        git(self.robocze, "push", "-q", "origin", "HEAD:main", "HEAD:produkcja", "HEAD:wydania")
        self.wydanie = self.klon("wydanie", "produkcja")

    def klon(self, katalog: str, galaz: str) -> Path:
        cel = self.baza / katalog
        git(self.baza, "clone", "-q", "--branch", galaz, str(self.origin), str(cel))
        return cel

    def wydaj_nowa_wersje(
        self, galaz: str = "produkcja", tresc: str = "wersja 2\n"
    ) -> str:
        """Nowy commit na main i przesunięcie gałęzi wydań w origin (to robi wspólny proces `wypusc`)."""
        nowy = commit(self.robocze, "plik.txt", tresc)
        git(self.robocze, "push", "-q", "origin", "HEAD:main", f"HEAD:{galaz}")
        return nowy


class TestZGitem(unittest.TestCase):
    """Podstawa testów na prawdziwych repozytoriach: git kodu pod testem też nie czyta ustawień użytkownika."""

    def setUp(self):
        latka = mock.patch.dict(os.environ, GIT_ENV)
        latka.start()
        self.addCleanup(latka.stop)

    def w_katalogu(self, kat) -> None:
        stary = os.getcwd()
        os.chdir(kat)
        self.addCleanup(os.chdir, stary)
