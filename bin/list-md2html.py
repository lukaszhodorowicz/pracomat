#!/usr/bin/env python3
"""Konwertuje list motywacyjny z Markdown na semantyczny HTML gotowy pod `zrob-pdf.py`.

Krok `cv-napisz-list` zapisuje `list-motywacyjny.md`. PDF do wysyłki powstaje z HTML-a,
więc każdy pakiet potrzebuje tej samej konwersji — wcześniej robionej ręcznie przy
każdej aplikacji. Skrypt dokłada stopkę kontaktową i nagłówek z nazwą roli i firmy.
HTML kończy się na podpisie: sekcje robocze pod listem (wersja krótka, tłumaczenie, źródła
faktów) zostają tylko w pliku `.md`.

Użycie:
  python3 bin/list-md2html.py wyniki/<katalog>/list-motywacyjny.md --naglowek "Rola — Firma"
  python3 bin/list-md2html.py wyniki/<katalog>/list-motywacyjny-en.md --jezyk en -o /sciezka/list.html
"""

from __future__ import annotations

import argparse
import html
import pathlib
import sys
import tomllib

_KORZEN = str(pathlib.Path(__file__).resolve().parents[1])
if _KORZEN not in sys.path:
    sys.path.insert(0, _KORZEN)

from automat.list_tekst import (  # noqa: E402,F401 — wspólna reguła granicy listu dla PDF i podglądu
    RX_KRESKA,
    RX_NAGLOWEK,
    RX_POZEGNANIE,
    RX_ROBOCZA,
    bloki_listu_html,
    inline,
    linie_listu,
)

TYTUL = {"pl": "List motywacyjny", "en": "Cover Letter"}


def stopka(kandydat: pathlib.Path | None, jezyk: str) -> str:
    """Stopka kontaktowa z kandydat.toml: gotowy HTML z `[stopka] pl|en`, inaczej złożona z imienia, e-maila, telefonu i kraju; bez pliku pusta."""
    kandydat = kandydat.expanduser() if kandydat else None
    if not kandydat or not kandydat.is_file():
        return ""
    with open(kandydat, "rb") as f:
        d = tomllib.load(f)
    gotowa = (d.get("stopka") or {}).get(jezyk)
    if gotowa:
        return gotowa
    nazwa = " ".join(x for x in (d.get("imie"), d.get("nazwisko")) if x)
    linie = [f"<strong>{html.escape(nazwa)}</strong>" if nazwa else "",
             html.escape(" · ".join(x for x in (d.get("email"), d.get("telefon")) if x)),
             html.escape(" · ".join(x for x in (d.get("kraj"), d.get("linkedin")) if x))]
    linie = [x for x in linie if x]
    return "<p>" + "<br>".join(linie) + "</p>" if linie else ""


def konwertuj(zrodlo: pathlib.Path, jezyk: str, naglowek: str, kandydat: pathlib.Path | None = None) -> str:
    bloki = [f"<h1>{TYTUL[jezyk]}</h1>"]
    if stopka(kandydat, jezyk):
        bloki.append(stopka(kandydat, jezyk))
    if naglowek:
        bloki.append(f"<h2>{inline(naglowek)}</h2>")
    bloki.extend(bloki_listu_html(zrodlo.read_text(encoding="utf-8")))
    return "\n".join(bloki) + "\n"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("plik", type=pathlib.Path, help="ścieżka do list-motywacyjny*.md")
    p.add_argument("-o", "--wyjscie", type=pathlib.Path, help="plik wynikowy (domyślnie ten sam .html)")
    p.add_argument("--jezyk", choices=("pl", "en"), default="pl", help="język stopki i tytułu")
    p.add_argument("--naglowek", default="", help="nagłówek h2, np. „Marketing Automation Specialist — Acme\"")
    p.add_argument("--kandydat", type=pathlib.Path, help="kandydat.toml: dane do stopki (imie, nazwisko, email, telefon, kraj albo [stopka] pl/en)")
    a = p.parse_args()

    if not a.plik.exists():
        raise SystemExit(f"Nie ma pliku: {a.plik}")
    if not stopka(a.kandydat, a.jezyk):
        print("UWAGA: brak stopki kontaktu (podaj --kandydat z danymi kandydata albo [stopka] w kandydat.toml)", file=sys.stderr)
    cel = a.wyjscie or a.plik.with_suffix(".html")
    cel.write_text(konwertuj(a.plik, a.jezyk, a.naglowek, a.kandydat), encoding="utf-8")
    print(f"zapisano {cel}")


if __name__ == "__main__":
    main()
