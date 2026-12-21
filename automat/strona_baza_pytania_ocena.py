"""Obsługa POST zbiorczych pytań „uzupełnij bazę” z ocen ofert dla `/baza/pytania` (kartę składa `zbiorcze_ekran`)."""

from __future__ import annotations

from automat import baza_rozmowa as br
from automat import baza_zapis as bz
from automat import dane as katalog_danych
from automat import rozstrzygniecia as roz
from automat.magazyn import ZRODLO_STRONA
from automat.strona_widok import Widok


def obsluz_ocena(w: Widok, pola: dict, dane=None) -> str:
    """Obsługuje POST `rozstrzygnij_ocena`; zwraca pusty tekst po sukcesie albo treść ostrzeżenia."""
    kon = w.kon
    dane = dane if dane is not None else katalog_danych.katalog(kon["sciezki"], kon["sciezki.repo"])
    szczegoly = str(pola.get("szczegoly") or "")
    odp = str(pola.get("odpowiedz") or "").strip() or ("tak" if szczegoly.strip() else "")
    if odp not in ("tak", "nie", "pomin"):
        return "Wybierz odpowiedź: Tak albo Nie, albo kliknij „Pomiń”."
    try:
        br.odpowiedz_pytanie_oceny(
            w.s,
            dane,
            w.wyniki,
            str(pola.get("klucz") or "").strip(),
            odp,
            szczegoly,
            kto=ZRODLO_STRONA,
            teczki=w.teczki_ofert,
        )
    except (roz.BladRozstrzygniecia, bz.BladZapisu) as e:
        return str(e)
    return ""
