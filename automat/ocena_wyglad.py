"""Wygląd oceny oferty w panelu: kolor plakietki z progów `progi_kolejki` oraz delegacja „Dlaczego pasuje” do `oferta_tresc`."""

from __future__ import annotations

from automat.oferta_tresc import formatuj_dlaczego  # noqa: F401 — wspólna logika bez duplikacji


def progi_oceny(kon=None) -> tuple[float, float]:
    """(próg górny, próg dolny) z ustawienia `progi_kolejki` (domyślnie z `konfiguracja.DOMYSLNE`)."""
    if isinstance(kon, (list, tuple)) and len(kon) >= 2:
        surowe = kon
    else:
        dane = getattr(kon, "dane", kon) if kon is not None else None
        surowe = dane.get("progi_kolejki") if isinstance(dane, dict) else None
    if not isinstance(surowe, (list, tuple)) or len(surowe) < 2:
        from automat.konfiguracja import DOMYSLNE

        surowe = DOMYSLNE["progi_kolejki"]
    gorny, dolny = float(surowe[0]), float(surowe[1])
    return (gorny, dolny) if gorny >= dolny else (dolny, gorny)


def klasa_oceny(ocena: float, progi=None) -> str:
    """Klasa plakietki Tablera dla oceny wg `progi_kolejki`: >= górny zielona, między progami żółta, < dolny czerwona."""
    if ocena < 0:
        return "badge bg-secondary-lt"
    gorny, dolny = progi_oceny(progi)
    if ocena >= gorny:
        return "badge bg-green-lt"
    if ocena >= dolny:
        return "badge bg-yellow-lt"
    return "badge bg-red-lt"
