"""Przenoszenie starszych list firm do istniejących pól konta."""

import json
import re
from pathlib import Path

from automat.ustawienia_typy import USUN

PREFIKS = "regex:"
ZRODLA_CZUJKI = ("linkedin", "pracuj", "remoterocketship")


def kompiluj(wpis):
    """Przywraca wyrażenie i uzasadnienie zaimportowane z JSON-u."""
    dane = json.loads(wpis.removeprefix(PREFIKS))
    wzorzec = dane["wzorzec"]
    return re.compile(wzorzec, re.I), dane.get("nazwa") or wzorzec, dane.get("powod") or ""


def importuj(dane, litera):
    """Zwraca atomową zmianę TOML przenoszącą listę i wyłączającą stary odczyt."""
    if litera == "C":
        sciezka = (dane.get("firmy_blokowane") or {}).get("plik")
    else:
        sciezka = (dane.get("sciezki") or {}).get("firmy_blokowane")
    if not sciezka:
        return {}
    wpisy = json.loads(Path(sciezka).expanduser().read_text(encoding="utf-8"))["firmy"]
    wiersze = []
    for wpis in wpisy:
        tekst = PREFIKS + json.dumps(wpis, ensure_ascii=False, separators=(",", ":"))
        kompiluj(tekst)
        wiersze.append(tekst)
    if litera == "O":
        wspolne = dane.get("wzorce", {}).get("firmy_blokowane", [])
        return {
            ("sciezki", "firmy_blokowane"): "",
            ("wzorce", "firmy_blokowane"): list(dict.fromkeys([*wspolne, *wiersze])),
        }
    zmiany = {("firmy_blokowane", "plik"): USUN}
    for portal in ZRODLA_CZUJKI:
        lista = dane.get("portale", {}).get(portal, {}).get("filtry", {}).get("firmy_blokowane", [])
        zmiany["portale", portal, "filtry", "firmy_blokowane"] = list(dict.fromkeys([*lista, *wiersze]))
    return zmiany
