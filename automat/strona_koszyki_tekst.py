"""Ukrywa techniczne odwołania do plików i wierszy w wyniku koszyków."""

import re

from automat.tekst_odsylacze import NUMERY, bez_numeru_przy_slowie

_ROZSZERZENIE = r"\.(?:md|json|py|txt|pdf|docx?)\b"
_NAZWA_WIERSZA = r"(?:lini(?:a|i|e|ę|ą|ach|om|ami)|wiersz(?:a|u|e|y|em|ach|om|ami|ów)?)"
_WIERSZ = rf"\b(?:{_NAZWA_WIERSZA}\s+|[lw]\.\s*){NUMERY}"
_POZYCJA = rf"(?::|#L){NUMERY}"
_PLIK = rf"[^\s`<>()[\],;]+{_ROZSZERZENIE}"
_PRZY_PLIKU = rf"(?:{_POZYCJA}|,\s*{_WIERSZ})?"
_SCIEZKA = rf"(?:`[^`\n]+?{_ROZSZERZENIE}{_PRZY_PLIKU}`|<[^(<>\n]+?{_ROZSZERZENIE}{_PRZY_PLIKU}>|{_PLIK}{_PRZY_PLIKU})"
_CEL = rf"(?:\bw\s+{_SCIEZKA}|{_SCIEZKA}|(?:\b(?:z|w)\s+)?{_WIERSZ}|(?<![\w:]){_POZYCJA}(?!:\d))"
_WSKAZOWKA = r"\bzob\.\s*"
_LISTA = rf"{_CEL}(?:[,;]\s*{_CEL})*"
_ODWOLANIE = re.compile(
    rf"\(\s*(?:(?:źródło|plik):\s*|{_WSKAZOWKA})?{_LISTA}\s*\)"
    rf"|(?<=\()\s*(?:{_WSKAZOWKA}(?:{_LISTA})?|{_LISTA})\s*[,;]\s*"
    rf"|(?:[,;]\s*)?(?:{_WSKAZOWKA})?{_LISTA}"
    rf"|{_WSKAZOWKA}(?=[,;)])",
    re.IGNORECASE,
)


def bez_odwolan(tresc: str) -> str:
    """Zachowuje treść zdania i usuwa odsyłacze oraz puste nawiasy po odsyłaczach."""
    tekst = tresc.replace("⛔", "").replace("⚠", "")
    tekst = _ODWOLANIE.sub("", bez_numeru_przy_slowie(tekst))
    tekst = re.sub(r"\(\s*\)", "", tekst)
    tekst = re.sub(r"[ \t]+(?=[.,;:)])|(?<=\()[ \t]+", "", tekst)
    return re.sub(r"[ \t]{2,}", " ", tekst).strip()
