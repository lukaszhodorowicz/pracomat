"""Ustawienia transportu opisów (`[opisy]` z odsiew.toml) współdzielone przez odsiew i narzędzia porównania."""

from __future__ import annotations


def ustawienia_transportu(dane: dict) -> dict:
    """Normalizuje sekcję `[opisy]` z odsiew.toml do słownika oczyszczonych napisów."""
    return {k: str(v or "").strip() for k, v in (dane.get("opisy") or {}).items()}
