"""Oferta nieoceniona: model nie dał werdyktu triażu (awaria, limit konta), więc oferta czeka na ponowienie, nie na człowieka.

Nowe wiersze dostają `Triaż` = NIEOCENIONA i powód zaczynający się od „bezpiecznik:”. Wiersze sprzed tej zmiany
mają `Triaż` = DO_POTWIERDZENIA z tym samym powodem (805 ofert z 14-17.11.2026, gdy konto API odpowiadało 429);
`nieoceniona` rozpoznaje oba zapisy, więc stare wiersze nie udają oferty, którą model uznał za niepewną.
"""

from __future__ import annotations

NIEOCENIONA = "NIEOCENIONA"
PREFIKS_POWODU = "bezpiecznik:"
POWOD = "bezpiecznik: brak werdyktu triażu po 3 próbach"
POWOD_MODEL_NIEDOSTEPNY = "bezpiecznik: model lokalny niedostępny"


def nieoceniona(triaz, powod="") -> bool:
    """Czy wiersz nie ma werdyktu modelu: `Triaż` NIEOCENIONA albo DO_POTWIERDZENIA z powodem „bezpiecznik:”."""
    t = str(triaz or "").strip().upper()
    if t == NIEOCENIONA:
        return True
    return t.startswith("DO_POTWIERDZENIA") and str(
        powod or ""
    ).strip().lower().startswith(PREFIKS_POWODU)
