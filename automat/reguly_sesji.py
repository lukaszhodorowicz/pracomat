"""Eksport bieżących reguł odsiewu, polecenia oceny wymogów w koszykach oraz ustawień konta."""

import argparse
import json
from pathlib import Path

from automat import konfiguracja, reguly_odsiewu, ustawienia_schemat as us
from automat.ustawienia_klucze import KLUCZE

KORZEN = Path(__file__).resolve().parents[1]
PROMPT_OCENY = Path(__file__).resolve().parent / "prompty" / "ocena-wymogow.md"
SEKCJE = {
    "A": {"kolejka", "potok", "progi_kolejki", "okno_dni", "prog_masowy"},
    "O": {"odsiew_skrypt", "ocena", "wzorce", "wzorce_portali", "progi", "progi_portali", "stawka", "kanal", "odsiew"},
    "K": {"preferencje", "kraj", "kraj_kod"},
}
_DOPISEK_OCENY = (
    "\n\n## Procent dopasowania\n"
    "Agent tylko stawia znaki (✅, ⚠️, ❌ albo ➖) dla każdego wymogu. "
    "Procent dopasowania liczy wyłącznie kod na podstawie wag konta "
    "(`automat/dopasowanie_wymogow.py` i `python3 bin/ocena-wymogow.py przelicz`), "
    "a nie agent ani model."
)


def _w_eksporcie(k) -> bool:
    return k.plik in SEKCJE and (
        k.sciezka[0] in SEKCJE[k.plik]
        or (k.plik == "O" and k.sciezka[:2] == ("triaz", "jezyk"))
    )


def _polecenie_oceny() -> str:
    return PROMPT_OCENY.read_text(encoding="utf-8").rstrip() + _DOPISEK_OCENY


def eksport(kon):
    """Czyta tylko pola związane z ofertami, bez danych połączeń ani sekretów."""
    sciezki = us.sciezki_plikow(kon)
    dane = {litera: us.wczytaj(sciezki[litera])[0] for litera in SEKCJE}
    czujka = us.wczytaj(sciezki["C"])[0] if sciezki["C"].is_file() else {}
    return {
        "odsiew": reguly_odsiewu.renderuj(dane["O"], dane["K"], czujka),
        "ocena": _polecenie_oceny(),
        "ustawienia": {
            k.nazwa: us.obecna(k, dane[k.plik])
            for k in KLUCZE if _w_eksporcie(k)
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="Ścieżka do automat.toml konta")
    args = parser.parse_args()
    print(json.dumps(eksport(konfiguracja.wczytaj(args.config)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
