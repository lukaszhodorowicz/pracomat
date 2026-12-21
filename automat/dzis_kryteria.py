"""Kryteria z bieżącego profilu i ich ocena w podglądzie oferty na ekranie Dziś."""

from html import escape

from automat import kryteria, ustawienia_schemat as us
from automat.ikony import ikona
from automat.polityka_stawki import ustawienia_konta
from automat.strona_widok import Widok


def _kandydat(w: Widok) -> dict:
    if getattr(w, "_kandydat_dane", None) is None:
        try:
            w._kandydat_dane = kryteria.wczytaj_kandydata(us.sciezki_plikow(w.kon).get("K"))
        except (AttributeError, TypeError, KeyError):
            w._kandydat_dane = {}
    return w._kandydat_dane


_ZNAK_KRYTERIUM = {
    "tak": ('#eaf6ec', '#2b7a3b', 'spełnia', '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" style="width:14px;height:14px" aria-hidden="true"><path d="M5 12l5 5l10 -10"/></svg>'),
    "nie": ('#fbebea', '#b42318', 'nie spełnia', '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" style="width:14px;height:14px" aria-hidden="true"><path d="M18 6l-12 12"/><path d="M6 6l12 12"/></svg>'),
    "brak": ('#f1f2f4', '#49566c', 'ogłoszenie nie mówi', '?'),
}


def lista_kryteriow(w: Widok, o: dict) -> list[dict]:
    """Kryteria aktywne w profilu, uzupełnione o zapisane wyniki oceny."""
    profil = kryteria.zloz(o, _kandydat(w), stawka=ustawienia_konta(o, w.kon))
    zapisane = {k["klucz"]: k for k in kryteria.z_oferty(o)}
    return [{**zapisane.get(k["klucz"], k), "nazwa": k["nazwa"]} for k in profil]


def sekcja(w: Widok, o: dict) -> str:
    lista = lista_kryteriow(w, o)
    if lista:
        wiersze = []
        for k in lista:
            bg, fg, label, zaw = _ZNAK_KRYTERIUM.get(k.get("werdykt", "brak"), _ZNAK_KRYTERIUM["brak"])
            znaczek = (
                f'<span class="avatar avatar-xs rounded-circle cv-dzis-kryt-ico" '
                f'style="background:{bg};color:{fg}" role="img" aria-label="{label}">{zaw}</span>'
            )
            wiersze.append(
                f'<div class="cv-dzis-kryt">{znaczek}<span class="cv-dzis-kryt-txt">'
                f'<span style="font-size:14px;font-weight:500">{escape(k.get("nazwa", ""))}</span>'
                f'<span class="text-secondary" style="font-size:13px">{escape(k.get("uzasadnienie", ""))}</span>'
                "</span></div>"
            )
        tresc = f'<div class="cv-dzis-kryt-grid">{"".join(wiersze)}</div>'
    else:
        tresc = (
            '<p class="text-secondary" style="margin:0;font-size:14px">'
            'Nie ustawiłeś jeszcze żadnych kryteriów. '
            '<a href="ustawienia/profil">Ustaw je w profilu</a>, żeby widzieć je przy każdej ofercie.</p>'
        )
    return (
        '<div class="cv-dzis-sec">'
        f'<div class="cv-dzis-sec-head"><h3>{ikona("list-check", 18)}Twoje kryteria</h3>'
        '<a href="ustawienia/profil" style="font-size:13px">Zmień w ustawieniach</a></div>'
        f"{tresc}</div>"
    )
