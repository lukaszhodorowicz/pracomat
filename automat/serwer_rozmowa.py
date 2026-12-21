"""POST-y ekranu rozmowy uzupełniającej dla serwera strony: „Dalej” (odpowiedzi → propozycje) i „Zapisz zaznaczone”.

Wywołuje je `serwer_baza.obsluz` (znacznik formularza sprawdzony wcześniej). Odpowiedzi tekstowe są krótkie, więc limit
treści to 64 kB, nie 8 kB (pięć odpowiedzi po kilkaset polskich liter ma po 6 bajtów na literę). Zwraca (kod, treść, adres).
"""

from __future__ import annotations

from automat import baza_akcje as ba
from automat import baza_rozmowa as br
from automat import baza_rozmowa_akcje as bra
from automat import koszyki_panel, strona
from automat import strona_baza_rozmowa as sbr
from automat.strona_widok import Widok

MAKS_CIALO_ROZMOWA = 64_000
TRASY = {
    ("start", "5", "rozmowa", "odpowiedz"): "odpowiedz",
    ("baza", "rozmowa", "odpowiedz"): "odpowiedz",
    ("start", "5", "rozmowa", "zapisz"): "zapisz",
    ("baza", "rozmowa", "zapisz"): "zapisz",
}


def _dalej(kon, kreator: bool) -> str:
    """Adres następnego pytania rozmowy (po zapisie albo pominięciu); gdy pytania się skończyły, ekran końcowy."""
    if not kreator:
        return "baza/rozmowa"
    r = br.wczytaj(ba.dane_kandydata(kon))
    idx = sbr.biezace_pytanie(r) if r else None
    return f"start/5/rozmowa/{(idx + 1) if idx is not None else 1}"


def obsluz(
    kon, stan, seg: list, pola: dict, aktywna: bool = True
) -> tuple[int, str, str]:
    odpowiedz = _obsluz(kon, stan, seg, pola, aktywna)
    if 200 <= odpowiedz[0] < 400:
        koszyki_panel.po_zmianie_bazy(kon)
    return odpowiedz


def _obsluz(kon, stan, seg, pola, aktywna):
    kreator = seg[0] == "start"
    try:
        if TRASY[tuple(seg)] == "odpowiedz":
            id_, propozycje = bra.odpowiedzi(kon, stan, pola)
            if id_ is None:
                return 303, "", _dalej(kon, kreator)
            w = Widok(kon, stan, strona.znacznik(kon["strona.token"]), aktywna)
            nr = int(pola["ekran"]) if bra.cyfry(pola.get("ekran", "")) else 1
            return (
                200,
                sbr.strona_propozycje(w, id_, propozycje, nr, kreator),
                "",
            )
        bra.zapisz(kon, pola)
        return 303, "", _dalej(kon, kreator)
    except bra.Odmowa as e:
        if e.kod in (502, 503) and pola.get("pytanie"):
            r = br.wczytaj(ba.dane_kandydata(kon))
            nr = next((i for i, p in enumerate((r or {}).get("pytania", []), 1)
                       if p["id"] == pola["pytanie"]), None)
            if nr is not None:
                w = Widok(kon, stan, strona.znacznik(kon["strona.token"]), aktywna)
                return 200, sbr.ekran_pytan(w, r, nr, kreator, pola, e.tekst), ""
        return e.kod, e.tekst, ""
