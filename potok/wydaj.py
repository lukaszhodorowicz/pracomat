"""Pobranie wydania na serwerze: przewija katalog wydania do gałęzi wydań z origin i zapisuje to w dzienniku.

Użycie: python3 potok/wydaj.py --wydanie KATALOG --dziennik PLIK [--galaz produkcja] [--blokada PLIK ...]
        [--po-wydaniu POLECENIE ARG ...]
Wszystko po --po-wydaniu to jedno polecenie (lista argumentów, bez powłoki), np. restart usługi.
--blokada można podać wiele razy; wydanie rusza dopiero po zajęciu wszystkich i zwalnia je przy każdym wyjściu.
Przewinięcie tylko do przodu. Dziennik dostaje `wdrozono <commit> <czas>` albo `blad <commit> <czas> <opis>`.
Kod 0: wdrożono albo nie było nic do zrobienia (także gdy któraś blokada jest zajęta); kod ≠ 0: odmowa albo błąd
(także blokada, której nie da się sprawdzić).
"""

from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automat import blokada

CZAS_POLECENIA = 600  # sekundy na polecenie po wydaniu


def _git(katalog, *argumenty: str) -> tuple[int, str]:
    try:
        w = subprocess.run(
            ["git", "-C", str(katalog), *argumenty],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)
    return w.returncode, (
        w.stdout if w.returncode == 0 else w.stderr or w.stdout
    ).strip()


def _linie(dziennik: Path) -> list[list[str]]:
    try:
        return [
            linia.split() for linia in dziennik.read_text(encoding="utf-8").splitlines()
        ]
    except OSError:
        return []


def _jest_wpis(dziennik: Path, slowo: str, commit: str) -> bool:
    return any(linia[:2] == [slowo, commit] for linia in _linie(dziennik))


def _dopisz(dziennik: Path, slowo: str, commit: str, opis: str = "") -> None:
    czas = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    dziennik.parent.mkdir(parents=True, exist_ok=True)
    urwana = dziennik.exists() and dziennik.read_bytes()[-1:] not in (b"", b"\n")
    with open(dziennik, "a", encoding="utf-8") as f:
        f.write(
            ("\n" if urwana else "")
            + " ".join(x for x in (slowo, commit, czas, opis) if x)
            + "\n"
        )


def _po_wydaniu(polecenie: list[str], katalog: Path) -> str:
    """Uruchamia polecenie po wydaniu bez powłoki; pusty tekst = udane, inaczej opis porażki."""
    if not polecenie:
        return ""
    try:
        kod = subprocess.run(
            polecenie, cwd=katalog, timeout=CZAS_POLECENIA, check=False
        ).returncode
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"polecenie po wydaniu nie ruszyło albo nie skończyło: {e}".replace(
            "\n", " "
        )
    return f"polecenie po wydaniu skończyło kodem {kod}" if kod else ""


def wydaj(a, stdout) -> int:
    katalog, dziennik = Path(a.wydanie).expanduser(), Path(a.dziennik).expanduser()

    def koniec(kod: int, wynik: str, commit: str = "") -> int:
        print(f"wydaj: {wynik}", file=sys.stderr)
        stdout.write(
            json.dumps({"wynik": wynik, "sha": commit}, ensure_ascii=False) + "\n"
        )
        return kod

    kod, glowa = (
        _git(katalog, "rev-parse", "--verify", "HEAD^{commit}")
        if katalog.is_dir()
        else (1, "")
    )
    if kod != 0:
        return koniec(1, f"{katalog} nie jest repozytorium git z commitem")
    kod, opis = _git(katalog, "fetch", "--quiet", "origin")
    if kod != 0:
        return koniec(1, f"pobranie z origin nieudane: {opis}", glowa)
    kod, cel = _git(
        katalog, "rev-parse", "--verify", f"refs/remotes/origin/{a.galaz}^{{commit}}"
    )
    if kod != 0:
        return koniec(1, f"origin nie ma gałęzi {a.galaz}", glowa)
    # HEAD = cel: praca jest tylko wtedy, gdy poprzednio padło polecenie po wydaniu (jest `blad`, nie ma `wdrozono`).
    dokonczenie = (
        glowa == cel
        and _jest_wpis(dziennik, "blad", cel)
        and not _jest_wpis(dziennik, "wdrozono", cel)
    )
    if glowa == cel and not dokonczenie:
        return koniec(
            0, "bez pracy: katalog wydania jest na commicie gałęzi wydań", glowa
        )
    if (
        glowa != cel
        and _git(katalog, "merge-base", "--is-ancestor", glowa, cel)[0] != 0
    ):
        return koniec(1, f"odmowa: {cel} nie jest potomkiem obecnego {glowa}", glowa)
    zamki = []
    try:
        for plik in a.blokada or []:
            try:
                zamek = blokada.zajmij(plik)
            except OSError as e:  # niesprawdzona blokada to błąd, nigdy „wolna”
                return koniec(1, f"blokady {plik} nie da się sprawdzić: {e}", glowa)
            if zamek is None:
                return koniec(
                    0,
                    f"bez pracy: blokada {plik} zajęta (trwa bieg automatu), spróbuję następnym razem",
                    glowa,
                )
            zamki.append(zamek)
        if glowa != cel:
            kod, zmiany = _git(katalog, "status", "--porcelain", "--untracked-files=no")
            if kod != 0 or zmiany:
                return koniec(
                    1,
                    "odmowa: śledzone pliki w katalogu wydania są zmienione ręcznie",
                    glowa,
                )
            kod, opis = _git(katalog, "merge", "--ff-only", "--quiet", cel)
            if kod != 0:
                return koniec(1, f"przewinięcie do {cel} nieudane: {opis}", glowa)
        porazka = _po_wydaniu(a.po_wydaniu or [], katalog)
        if porazka:
            _dopisz(dziennik, "blad", cel, porazka)
            return koniec(1, porazka, cel)
        _dopisz(dziennik, "wdrozono", cel)
        return koniec(0, "wdrozono", cel)
    finally:
        for zamek in zamki:
            zamek.close()


def main(argv=None, stdout=None) -> int:
    parser = argparse.ArgumentParser(
        description="Pobranie wydania: przewinięcie katalogu wydania do origin/<galaz>."
    )
    parser.add_argument("--wydanie", required=True, help="katalog z klonem wydania")
    parser.add_argument(
        "--dziennik", required=True, help="plik dziennika wydań (dopisywany)"
    )
    parser.add_argument("--galaz", default="produkcja", help="gałąź wydań w origin")
    parser.add_argument(
        "--blokada",
        action="append",
        help="plik blokady biegu automatu (można podać wiele razy); zajęta którakolwiek = bez pracy",
    )
    parser.add_argument(
        "--po-wydaniu",
        nargs=argparse.REMAINDER,
        help="polecenie po wydaniu (reszta wiersza)",
    )
    return wydaj(parser.parse_args(argv), stdout or sys.stdout)


if __name__ == "__main__":
    sys.exit(main())
