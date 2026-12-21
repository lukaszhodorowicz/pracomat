"""Tworzy katalog obszarów umiejętności ze zdań bazy faktów i pokazuje treść zapytania."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

from automat import baza_czytaj, baza_koszyki_zdania, baza_model
from automat.baza_akcje import dane_kandydata
from automat.baza_rozmowa_akcje import brama_etapu
from automat.baza_koszyki_proby import z_ponowieniem
from automat.brama import BladOdpowiedzi
from model_prompt import opakuj_stale

ETAP = "baza_koszyki"
PROMPT = "koszyki-katalog.md"
MAKS_KOSZYKOW = 20
RODZAJE_STALYCH = ("doswiadczenie", "osiagniecia", "wyksztalcenie")


def _tresc(zdania) -> str:
    tekst = "".join(f"{z['nr']}. {z['tekst']}\n" for z in zdania)
    return opakuj_stale(tekst, "zdania z CV")


def zatwierdzony(katalog) -> bool:
    """Katalog jest zatwierdzony tylko z prawdziwą datą w postaci RRRR-MM-DD."""
    wartosc = katalog.get("zatwierdzony") if isinstance(katalog, dict) else None
    if not isinstance(wartosc, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", wartosc):
        return False
    try:
        date.fromisoformat(wartosc)
    except ValueError:
        return False
    return True


def _sprawdz(odpowiedz: dict) -> None:
    if set(odpowiedz) != {"katalog"}:
        raise BladOdpowiedzi("katalog: odpowiedź może mieć tylko pole „katalog”")
    katalog = odpowiedz["katalog"]
    if not isinstance(katalog, list) or not 1 <= len(katalog) <= MAKS_KOSZYKOW:
        raise BladOdpowiedzi(f"katalog musi zawierać od 1 do {MAKS_KOSZYKOW} pozycji")

    nazwy = set()
    for nr, pozycja in enumerate(katalog, start=1):
        if not isinstance(pozycja, dict) or any(
            not isinstance(pozycja.get(pole), str) or not pozycja[pole].strip()
            for pole in ("nazwa", "opis")
        ):
            raise BladOdpowiedzi(f"katalog: pozycja {nr} musi mieć niepustą nazwę i opis")
        if set(pozycja) != {"nazwa", "opis"}:
            raise BladOdpowiedzi(f"katalog: pozycja {nr} może mieć tylko pola „nazwa” i „opis”")
        for pole in ("nazwa", "opis"):
            if len(pozycja[pole].splitlines()) != 1:
                raise BladOdpowiedzi(f"katalog: pozycja {nr}, pole {pole} musi być jedną linią tekstu")
        for pole in ("nazwa", "opis"):
            try:
                pozycja[pole].encode("utf-8")
            except UnicodeEncodeError as exc:
                raise BladOdpowiedzi(f"katalog: pozycja {nr}, pole {pole} zawiera tekst spoza UTF-8") from exc
        nazwa = pozycja["nazwa"].strip().casefold()
        if nazwa in nazwy:
            raise BladOdpowiedzi(f"katalog: pozycja {nr} powtarza nazwę wcześniejszego koszyka")
        nazwy.add(nazwa)


def _odczytaj(tekst: str) -> dict:
    odpowiedz = baza_model.odczytaj_scisly_json(tekst)
    if not isinstance(odpowiedz, dict):
        raise BladOdpowiedzi("odpowiedź modelu nie jest obiektem JSON")
    _sprawdz(odpowiedz)
    return odpowiedz


def dopisz_stale(pozycje: list[dict]) -> list[dict]:
    """Zwraca pozycje tematyczne z trzema stałymi koszykami na końcu."""
    stale = json.loads((baza_model.PROMPTY / "koszyki-stale.json").read_text(encoding="utf-8"))
    return pozycje + [
        {"nr": nr, **wpis, "rodzaj": rodzaj}
        for nr, (wpis, rodzaj) in enumerate(zip(stale, RODZAJE_STALYCH, strict=True), start=len(pozycje) + 1)
    ]


def zbuduj(kon, zdania, *, dane=None, stan=None, brama=None, model="", wysilek="", postep=None, fabryka=None) -> dict:
    """Zapisuje katalog do zatwierdzenia. Po dwóch błędnych odpowiedziach zgłasza powód."""
    cel = Path(dane).expanduser() if dane is not None else dane_kandydata(kon)
    plik = cel / "koszyki" / "wyniki" / "k2.json"
    if postep and plik.exists():
        odpowiedz = baza_model.odczytaj_scisly_json(plik.read_text(encoding="utf-8"))
        _sprawdz(odpowiedz)
    else:
        if brama is None:
            brama, model, wysilek = (fabryka or brama_etapu)(kon, ETAP)
        tresc = _tresc(zdania)

        def zapytaj():
            return baza_model.wywolaj(
                brama, ETAP, PROMPT, tresc, model, stan, wysilek,
                sprawdz=_sprawdz, odczytaj_json=baza_model.odczytaj_scisly_json,
            )[0]

        odpowiedz = z_ponowieniem("K2", zapytaj, _odczytaj, postep)
        if postep:
            baza_koszyki_zdania.zapisz_atomowo(
                plik, json.dumps(odpowiedz, ensure_ascii=False, indent=2) + "\n"
            )
            postep("K2")
    katalog = {"zatwierdzony": None, "pozycje": [
        {"nr": nr, "nazwa": wpis["nazwa"], "opis": wpis["opis"], "rodzaj": "tematyczny"}
        for nr, wpis in enumerate(odpowiedz["katalog"], start=1)
    ]}
    baza_koszyki_zdania.zapisz_atomowo(
        cel / "koszyki" / "katalog.json", json.dumps(katalog, ensure_ascii=False, indent=2) + "\n"
    )
    return katalog


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dane", type=Path, help="katalog danych z podkatalogiem baza-nowa/")
    parser.add_argument("--na-sucho", action="store_true", required=True, help="wypisz system i treść zapytania")
    args = parser.parse_args(argv)
    try:
        system = baza_model.system_prompt(PROMPT)
        tresc = _tresc(baza_koszyki_zdania.zdania(args.dane.expanduser()))
    except (baza_czytaj.BladBazy, OSError) as exc:
        print(f"błąd: {exc}", file=sys.stderr)
        return 1
    print(f"{system}\n{tresc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
