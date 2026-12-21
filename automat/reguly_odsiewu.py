"""Renderowanie instrukcji reguł odsiewu konta dla agentów spoza automatu.

Czyta dosłownie szablon `automat/prompty/reguly-odsiewu.md` i podstawia markery `{{klucz}}`
bieżącymi wartościami ze schematu ustawień konta (`odsiew.toml`, `kandydat.toml`, `czujka.toml`),
tak żeby agenci ręczni stosowali dokładnie te same reguły co odsiew automatyczny.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from automat import firmy_konta, kryteria, preferencje_trybu
from automat import ustawienia_klucze as uk
from automat import ustawienia_schemat as us
from odsiew.skrypt_tryb_slowa import z_poczatkowymi
from odsiew.skrypt_umowa import z_poczatkowymi as z_poczatkowymi_umowy

SZABLON = Path(__file__).resolve().parent / "prompty" / "reguly-odsiewu.md"
_MARKER = re.compile(r"\{\{([a-z0-9_.]+)\}\}")

_OPIS_DO_POTWIERDZENIA = {
    "czeka": (
        "czeka — wynik do_potwierdzenia (Triaż: DO_POTWIERDZENIA_KRYTERIUM): "
        "oferta czeka na decyzję właściciela z nazwanym nierozstrzygniętym kryterium"
    ),
    "kolejka": (
        "kolejka — wynik w_grze (Triaż: KANDYDAT): "
        "oferta wchodzi od razu do kolejki jak pozostałe oferty w grze, "
        "a nierozstrzygnięte kryteria zostają zapisane przy ofercie"
    ),
}


def _formatuj_firme(wpis: str) -> str:
    if not wpis.startswith(firmy_konta.PREFIKS):
        return wpis
    try:
        dane = json.loads(wpis.removeprefix(firmy_konta.PREFIKS))
    except json.JSONDecodeError:
        return wpis
    nazwa = dane.get("nazwa") or dane.get("wzorzec") or wpis
    wzorzec = dane.get("wzorzec") or ""
    powod = dane.get("powod") or ""
    opis = f"{nazwa} (wzorzec: {wzorzec})" if wzorzec and wzorzec != nazwa else nazwa
    return f"{opis} — {powod}" if powod else opis


def _formatuj_liste(elementy, *, firmy: bool = False) -> str:
    wpisy = [_formatuj_firme(str(el)) if firmy else str(el) for el in (elementy or ())]
    if not wpisy:
        return "- (brak)"
    return "\n".join(f"- {el}" for el in wpisy)


def _wartosc_klucza(nazwa: str, klucze: dict, pliki: dict) -> str:
    k = klucze.get(nazwa)
    if k is None:
        raise ValueError(f"Nieznany klucz w szablonie reguł odsiewu: {nazwa}")
    wartosc = us.obecna(k, pliki.get(k.plik) or {})
    if nazwa == "preferencje.tryb_pracy":
        wartosc = preferencje_trybu.profil(pliki.get("K") or {})["tryby"]
        return _formatuj_liste(wartosc)
    if nazwa == "odsiew_skrypt.tryb.wartosci_pola_portalu":
        return _formatuj_liste(z_poczatkowymi(wartosc))
    if nazwa == "odsiew_skrypt.umowa.wartosci_pola":
        return _formatuj_liste(z_poczatkowymi_umowy(wartosc))
    if nazwa == "kraj_kod":
        return kryteria.kod_kraju(pliki.get("K") or {})
    if nazwa == "preferencje.miasto_pracy":
        tekst = str(wartosc or "").strip()
        return tekst if tekst else "brak (bez ograniczenia dojazdu)"
    if nazwa == "preferencje.prog_stawki":
        kwota = int(wartosc or 0)
        return "0 (kryterium wyłączone)" if kwota <= 0 else f"{kwota:,}".replace(",", " ")
    if nazwa == "odsiew.oferta_do_potwierdzenia":
        tryb = str(wartosc or "czeka")
        return _OPIS_DO_POTWIERDZENIA.get(tryb, tryb)
    if k.typ == "tak_nie":
        return "tak" if wartosc else "nie"
    if k.typ in ("lista", "podzbior"):
        return _formatuj_liste(wartosc, firmy=(nazwa == "wzorce.firmy_blokowane"))
    return str("" if wartosc is None else wartosc)


def renderuj(odsiew: dict, kandydat: dict | None = None, czujka: dict | None = None, *, szablon: str | None = None) -> str:
    """Podstawia w `reguly-odsiewu.md` bieżące wartości ustawień konta (bez pominiętych markerów)."""
    tekst = SZABLON.read_text(encoding="utf-8") if szablon is None else szablon
    klucze = uk.po_nazwie()
    pliki = {"O": odsiew or {}, "K": kandydat or {}, "C": czujka or {}}

    def podstaw(m: re.Match) -> str:
        return _wartosc_klucza(m.group(1), klucze, pliki)

    wynik = _MARKER.sub(podstaw, tekst)
    if "{{" in wynik:
        raise ValueError("Niepodstawiony marker w instrukcji reguł odsiewu")
    return wynik
