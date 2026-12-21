"""Formularze, przyciski i obsługa kliknięć ręcznej ponownej oceny w panelu."""

from __future__ import annotations

import hmac
import json
import logging
from html import escape
from urllib.parse import parse_qs

from automat import odswiez, ponow_triaz, rama, stan as st, strona
from automat.ikony import ikona
from automat.oferty_magazyn import BladOdczytu


def _formularz_listy(w, identyfikator, wartosc, etykieta):
    cel = f"{identyfikator}-wynik"
    return (
        f'<form id="{identyfikator}" action="ponow-triaz" method="post" '
        f'data-bez-fragmentu="1" data-ponow-triaz data-ponow-wynik-cel="{cel}">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'{wartosc}<button class="btn btn-sm" type="submit">{etykieta}</button></form>'
        f'<div id="{cel}" data-ponow-wynik data-komunikat role="status" aria-live="polite" class="ponow-wynik"></div>'
    )


def przycisk_karty(w, o, stan=st.NOWA) -> str:
    """Przycisk „Oceń ponownie” w stylu pozostałych przycisków karty „Decyzja i wysyłka”."""
    if not w.aktywna or not ponow_triaz.kwalifikuje(o, stan):
        return ""
    aktywny = ponow_triaz.aktywny_dla_oferty(w.kon, o["tab"], o["id"])
    wyl = " disabled" if aktywny else ""
    tip = rama.atrybuty_podpowiedzi("Pobiera brakujący opis, sprawdza ustawienia, odczytuje wymogi i liczy dopasowanie.")
    return (
        '<form id="ponow-triaz-jedna" action="ponow-triaz" method="post" class="cv-act-form" '
        'data-bez-fragmentu="1" data-ponow-triaz data-ponow-wynik-cel="ponow-triaz-wynik">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<input type="hidden" name="oferta" value="{int(o["tab"])}/{int(o["id"])}">'
        f'<button class="cv-btn-outline cv-act-btn" type="submit"{wyl}{tip}>'
        f'{ikona("refresh", 15)}<span>Oceń ponownie</span></button></form>'
    )


def wynik_karty(w, o) -> str:
    """Pole statusu ponownej oceny wewnątrz karty „Decyzja i wysyłka” (puste jest ukryte przez CSS)."""
    if not w.aktywna or not o:
        return ""
    aktywny = ponow_triaz.aktywny_dla_oferty(w.kon, o["tab"], o["id"])
    tresc = escape(aktywny["komunikat"]) if aktywny else ""
    return (
        '<div id="ponow-triaz-wynik" data-ponow-wynik data-komunikat '
        f'role="status" aria-live="polite" class="ponow-wynik">{tresc}</div>'
    )


def pojedyncza(w, o, stan=st.NOWA) -> str:
    """Przycisk i pole statusu dla jednej oferty (zgodność ze starszymi wywołaniami)."""
    btn = przycisk_karty(w, o, stan)
    return btn + wynik_karty(w, o) if btn else ""


def zbiorcza(w, oferty) -> str:
    """Formularz zbiorczej ponownej oceny na liście ofert (ta sama funkcja kwalifikacji)."""
    if not w.aktywna:
        return ""
    if not any(ponow_triaz.kwalifikuje(o, o.get("stan") or st.NOWA) for o in oferty):
        return (
            '<div id="ponow-triaz-zaznaczone-wynik" data-ponow-wynik data-komunikat '
            'role="status" aria-live="polite" class="ponow-wynik"></div>'
        )
    return _formularz_listy(w, "ponow-triaz-zaznaczone", "", "Oceń ponownie zaznaczone")


def checkbox(w, o, stan) -> str:
    """Pole zaznaczenia wiersza na liście ofert dla każdej oferty kwalifikującej się do ponownej oceny."""
    if not w.aktywna or not ponow_triaz.kwalifikuje(o, stan):
        return ""
    opis = escape(f'Zaznacz ofertę {o.get("tytul") or o["id"]}', quote=True)
    return (
        f'<input type="checkbox" name="oferta" value="{int(o["tab"])}/{int(o["id"])}" '
        f'form="ponow-triaz-zaznaczone" aria-label="{opis}"> '
    )


def obsluz_post(handler, kon, token, cialo, tylko_odczyt):
    pola = parse_qs(cialo.decode("utf-8", "replace"))
    znacznik = (pola.get("znacznik") or [""])[0]
    if tylko_odczyt or not hmac.compare_digest(znacznik.encode(), strona.znacznik(token).encode()):
        kod, dane = 403, {"blad": "Ponowna ocena jest niedostępna."}
    else:
        s = handler._stan()
        try:
            oferty = []
            for wartosc in pola.get("oferta", []):
                tab, _, nr = wartosc.partition("/")
                oferty.append({"tab": int(tab), "wiersz": int(nr)})
            kod, dane = ponow_triaz.uruchom(kon, s, oferty)
        except ValueError:
            kod, dane = 400, {"blad": "Nieprawidłowy identyfikator oferty."}
        except (OSError, BladOdczytu):
            logging.exception("Błąd uruchamiania ręcznej ponownej oceny")
            kod, dane = 500, {"blad": "Nie udało się uruchomić ponownej oceny."}
        finally:
            s.zamknij()
    handler._odpowiedz(kod, json.dumps(dane, ensure_ascii=False), "application/json; charset=utf-8")


def postep(kon, bieg_id=None):
    dane = ponow_triaz.postep(kon, bieg_id)
    if dane is None:
        return None
    return {**dane, "html": escape(dane["komunikat"]), "dalej": dane["trwa"]}


def trwajaca(w) -> str:
    try:
        dane = postep(w.kon)
    except BladOdczytu:
        return ""
    if not dane or not dane["trwa"]:
        return ""
    adres = "fragment/ponow-triaz/" + dane["bieg_id"]
    atrybuty = odswiez.atrybuty(adres, odswiez.co_postep(w.kon))
    return f'<div role="status" aria-live="polite"{atrybuty}>{dane["html"]}</div>'
