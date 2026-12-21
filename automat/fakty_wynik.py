"""Cechy treści, które odróżniają wynik instalacji od innego twierdzenia."""

import re

_CEL = re.compile(r"\b(?:cel(?:em|u)?|plan(?:owano|owan[eyao]|em)?|zakladano|prognoz\w*|docelowo)\b")
_MIARA_INSTALACJI = r"\s+\d+(?:[.,]\d+)?\s+instalacji\b"
_INNE_TWIERDZENIA = (
    re.compile(r"\b(?:stracil|utracil)[aoy]?" + _MIARA_INSTALACJI),
    re.compile(r"\b(?:kupil|zakupil|oplacil)[aoy]?" + _MIARA_INSTALACJI),
    re.compile(r"\b(?:ponad|powyzej|wiecej niz|przekroczyl[aoy]?)" + _MIARA_INSTALACJI),
    re.compile(r"\b(?:co najmniej|minimum)" + _MIARA_INSTALACJI),
    re.compile(r"\b(?:okolo|blisko|prawie|ok\.?)" + _MIARA_INSTALACJI),
    re.compile(r"\b(?:do|ponizej|mniej niz|co najwyzej|maksymalnie)" + _MIARA_INSTALACJI),
)


def rozny_status_wyniku(a: str, b: str) -> bool:
    """Rozróżnia m.in. cel, utratę, zakup, przybliżenie i dokładny pomiar."""
    return any(bool(wzorzec.search(a)) != bool(wzorzec.search(b)) for wzorzec in (_CEL, *_INNE_TWIERDZENIA))
