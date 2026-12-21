"""Odczyt wyniku researchu i obsługa blokad zgłoszonych przez agenta."""

from automat import migracja_research
from automat.brama import BladOdpowiedzi, wyciag_json
from automat.kroki_bramki import Zatrzymanie


def sprawdz(k, tekst: str, odmowa: Exception | None) -> None:
    zapisano = (k.kat / "research-firmy.md").is_file()
    try:
        blokada = _blokada(tekst)
    except Zatrzymanie:
        if zapisano and odmowa is None:
            raise
        blokada = None
    if migracja_research.wycofana(blokada):
        if k.stan is not None:
            k.stan.dziennik(
                migracja_research.WPIS_POMINIECIA, k.oferta["tab"], k.oferta["id"],
                powod=f"Pominięto wycofaną blokadę „{migracja_research.RODZAJ}”.", zrodlo="automat",
            )
        if odmowa:
            raise odmowa
        return
    if blokada and "research" not in (k.dane.get("pomin_kontrole") or set()):
        raise Zatrzymanie(
            f"research: {blokada.get('rodzaj', 'blokada')}",
            f"{blokada.get('cytat', '')} — {blokada.get('url', '')}".strip(" —"),
        )
    if odmowa:
        raise odmowa
    if not zapisano:
        raise Zatrzymanie(migracja_research.BRAK_PLIKU, tekst[-300:])


def _blokada(tekst: str):
    """Pole `blokada` z ostatniego obiektu JSON odpowiedzi (także w bloku z wcięciami); brak pola = Zatrzymanie."""
    i = tekst.rfind('"blokada"')
    if i < 0 or (start := tekst.rfind("{", 0, i)) < 0:
        raise Zatrzymanie("research: odpowiedź bez pola „blokada”", tekst[-300:])
    try:
        blokada = wyciag_json(tekst[start:]).get("blokada")
    except BladOdpowiedzi as e:
        raise Zatrzymanie("research: nieczytelne pole „blokada”", tekst[-300:]) from e
    if blokada is not None and not isinstance(blokada, dict):
        raise Zatrzymanie("research: nieczytelne pole „blokada”", tekst[-300:])
    return blokada
