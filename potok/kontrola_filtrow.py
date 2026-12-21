"""Kontrola filtrów panelu i prywatności paczki, osobno od testów blokujących scalanie.

Użycie: python3 potok/kontrola_filtrow.py --wydanie KATALOG --stan PLIK [--produkcja KATALOG] [--baza-stanu PLIK]
        [--python PYTHON] [--zglos POLECENIE ARG ...]
Puszcza próbę `tests/automat/test_filtry_na_produkcji.py` z kodem wydania na danych produkcji (tylko odczyt).
Sprawdza też paczkę na nazwach z oferty.db obok bazy stanu i z kandydat.toml w katalogu config.
Ścieżki tych dwóch plików można zmienić przez CV_MATCH_KOPIA_OFERT i CV_MATCH_KOPIA_KANDYDATA.
Pozostałości (nazwy plików, numery wierszy, urwane zdania na ekranie) zgłasza poleceniem z `--zglos`: wszystko po nim
to jedno polecenie bez powłoki, a zdanie sprawy dochodzi jako ostatni argument (np. `dyspozytor zgloszenia dodaj
--projekt cv-match --zdanie`). Ta sama lista padających prób nie jest zgłaszana drugi raz, dopóki kontrola nie
przejdzie czysto; pamięta ją plik `--stan`. Uruchamiają ją jednostki `vps/cv-match-kontrola-filtrow.*` po każdym
wydaniu i raz na dobę. Kod 0: czysto albo zgłoszone; kod ≠ 0: próba nie przeszła do końca albo zgłoszenie padło.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PROBA = "tests/automat/test_filtry_na_produkcji.py"
PROBA_PACZKI = "tests/automat/test_paczka_dane_produkcji.py::test_paczka_nie_ujawnia_nazw_z_produkcji"
CZAS_PROBY = 1800  # sekundy
_RX_PADLO = re.compile(r"^FAILED (\S+?)(?: - (.*))?$")


def _padle(wydruk: str) -> list[tuple[str, str]]:
    """(nazwa próby, opis) z podsumowania pytest `-rf`; opis ma położenia zdań, bez ich treści."""
    wynik = []
    for linia in wydruk.splitlines():
        m = _RX_PADLO.match(linia.strip())
        if m:
            wynik.append((m[1].split("::", 1)[-1], (m[2] or "").strip()))
    return wynik


def zdanie_sprawy(padle: list[tuple[str, str]]) -> str:
    nazwy = ", ".join(nazwa for nazwa, _ in padle)
    if any(nazwa == PROBA_PACZKI.split("::", 1)[1] for nazwa, _ in padle):
        return (
            f"Kontrola produkcyjna zgłosiła błąd prywatności paczki wydania "
            f"({nazwy}). Szczegóły są w dzienniku kontroli."
        )
    return (
        f"Kontrola filtrów panelu na teczkach produkcji znalazła pozostałości w {len(padle)} "
        f"{'próbie' if len(padle) == 1 else 'próbach'} ({nazwy}): popraw filtr tekstu i dopisz te postacie "
        "do testów jako zdania zmyślone."
    )


def _czytaj_stan(plik: Path) -> dict:
    try:
        return json.loads(plik.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _zapisz_stan(plik: Path, zgloszone: list[str]) -> None:
    plik.parent.mkdir(parents=True, exist_ok=True)
    czas = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    plik.write_text(json.dumps({"zgloszone": zgloszone, "czas": czas}, ensure_ascii=False) + "\n", encoding="utf-8")


def kontroluj(a, stdout, uruchom=subprocess.run) -> int:
    wydanie = Path(a.wydanie).expanduser()
    stan = Path(a.stan).expanduser()

    def koniec(kod: int, wynik: str, **dane) -> int:
        stdout.write(json.dumps({"wynik": wynik, **dane}, ensure_ascii=False) + "\n")
        return kod

    srodowisko = {**os.environ, "CV_MATCH_KONTROLA_PRODUKCJI": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    srodowisko["COLUMNS"] = "4000"  # podsumowanie `-rf` z opisem, a nie ucięte do szerokości terminala
    srodowisko["CV_MATCH_KOPIA_PRODUKCJI"] = str(Path(a.produkcja or wydanie).expanduser())
    if a.baza_stanu:
        srodowisko["CV_MATCH_KOPIA_STANU"] = str(Path(a.baza_stanu).expanduser())
    polecenie = [a.python or sys.executable, "-m", "pytest", PROBA, PROBA_PACZKI, "-q", "-rf", "-p", "no:cacheprovider"]
    try:
        bieg = uruchom(polecenie, cwd=wydanie, env=srodowisko, capture_output=True, text=True, timeout=CZAS_PROBY, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        return koniec(1, f"próba nie ruszyła albo nie skończyła: {e}")
    print(bieg.stdout[-20000:], bieg.stderr[-5000:], sep="\n", file=sys.stderr)  # pełny wydruk do dziennika usługi
    padle = _padle(bieg.stdout)
    if bieg.returncode == 0:
        if _czytaj_stan(stan).get("zgloszone"):
            _zapisz_stan(stan, [])
        return koniec(0, "czysto")
    if bieg.returncode != 1 or not padle:
        return koniec(1, f"próba nie przeszła do końca (kod pytest {bieg.returncode})")
    nazwy = sorted(nazwa for nazwa, _ in padle)
    if _czytaj_stan(stan).get("zgloszone") == nazwy:
        return koniec(0, "pozostałości już zgłoszone", proby=nazwy)
    if not a.zglos:
        return koniec(1, "pozostałości bez polecenia zgłoszenia", proby=nazwy)
    zdanie = zdanie_sprawy(padle)
    try:
        kod = uruchom([*a.zglos, zdanie], cwd=wydanie, timeout=300, check=False).returncode
    except (OSError, subprocess.TimeoutExpired) as e:
        return koniec(1, f"zgłoszenie nie ruszyło: {e}", proby=nazwy)
    if kod:
        return koniec(1, f"zgłoszenie skończyło kodem {kod}", proby=nazwy)
    _zapisz_stan(stan, nazwy)
    return koniec(0, "zgłoszono", proby=nazwy, opisy=[opis for _, opis in padle])


def main(argv=None, stdout=None, uruchom=subprocess.run) -> int:
    parser = argparse.ArgumentParser(description="Kontrola filtrów tekstu panelu na teczkach produkcji.")
    parser.add_argument("--wydanie", required=True, help="katalog z kodem wydania (tu biegnie próba)")
    parser.add_argument("--stan", required=True, help="plik z ostatnio zgłoszonymi próbami (poza repozytorium)")
    parser.add_argument("--produkcja", help="katalog danych produkcji z `wyniki/` i `dane/` (domyślnie --wydanie)")
    parser.add_argument("--baza-stanu", help="baza stanu automatu stan.db (czytana tylko do odczytu)")
    parser.add_argument("--python", help="Python z pytest (requirements-dev.txt); domyślnie ten sam")
    parser.add_argument("--zglos", nargs=argparse.REMAINDER, help="polecenie zgłoszenia sprawy; zdanie dochodzi na końcu")
    return kontroluj(parser.parse_args(argv), stdout or sys.stdout, uruchom)


if __name__ == "__main__":
    sys.exit(main())
