"""Szybkie pytania tak/nie na ekranie Do zrobienia (`/`): zwarte wiersze i pigułki „Nie, odrzuć” / „Tak, pisz CV”."""

from __future__ import annotations

import re

from automat import (
    dubel,
    dubel_teksty,
    dzis_karta as dk,
    dzis_szczegoly as ds,
    ogloszenie_wygaslo as ogw,
    powrot,
    strona_dubel as sd,
)
from automat.strona_widok import Widok

ID_SEKCJI = "cv-dzis-potwierdzenia"
POKAZ_DOMYSLNIE = 3
ZDANIA_BLOKAD = {
    "tryb": "Agent nie potwierdził, czy tryb pracy pasuje do Twojego Profilu.",
    "wymog": "Ogłoszenie wymaga czegoś, czego nie widać w Twojej bazie faktów.",
}
ZDANIE_OGOLNE = "Automat nie był pewien, czy ta oferta pasuje."
PREFIKS_TRIAZU = "DO_POTWIERDZENIA"
MAKS_POWODU = 240

_RX_NAWIAS_TECHNICZNY = re.compile(r"\s*\[[^\]]*\]")
_RX_ZADANIE = re.compile(r"^\s*zadanie\s*:\s*(.+)$", re.I | re.M)


def _blokada(triaz: str) -> str:
    """Rodzaj niepewności z kolumny `Triaż` (`DO_POTWIERDZENIA_TRYB` → `tryb`); stary, goły zapis to pusty tekst."""
    t = str(triaz or "").strip().upper()
    if t.startswith(PREFIKS_TRIAZU + "_"):
        return t[len(PREFIKS_TRIAZU) + 1 :].lower()
    return ""


def _zdanie(tekst: str) -> str:
    t = " ".join(tekst.split()).strip(" ;,")
    if not t:
        return ""
    return t if t[-1] in ".!?" else t + "."


def powod_zdaniem(o: dict) -> str:
    """Powód niepewności zwykłymi zdaniami: rodzaj niepewności, uzasadnienie odsiewu, co sprawdzić i tryb z ogłoszenia."""
    surowy = str(o.get("powod_odsiewu") or "")
    zadanie = _zdanie(m.group(1)) if (m := _RX_ZADANIE.search(surowy)) else ""
    uzasadnienie, _cytat = ds.rozdziel_powod_i_cytat(surowy)
    uzasadnienie = _zdanie(_RX_NAWIAS_TECHNICZNY.sub("", uzasadnienie.replace("\n", " ")))[:MAKS_POWODU]
    czesci = [ZDANIA_BLOKAD.get(_blokada(o.get("triaz")), ZDANIE_OGOLNE)]
    if uzasadnienie and uzasadnienie not in czesci:
        czesci.append(uzasadnienie)
    if zadanie:
        czesci.append(f"Co sprawdzić: {zadanie[:1].lower() + zadanie[1:]}")
    tryb = " · ".join(x for x in (str(o.get("work_mode") or "").strip(), str(o.get("lokalizacja") or "").strip()) if x)
    if tryb:
        czesci.append(f"W danych ogłoszenia stoi: „{tryb}”.")
    return " ".join(czesci)


def zdanie_potwierdzenia(o: dict) -> str:
    """Jedno zdanie po polsku dla pozycji w sekcji „Szybkie pytania tak/nie”."""
    if o.get("wygaslo"):
        return ogw.ZDANIE
    rodzaj = _blokada(o.get("triaz"))
    if rodzaj in ZDANIA_BLOKAD:
        return ZDANIA_BLOKAD[rodzaj] + " Pisać CV?"
    if "brak/za krótki opis" in str(o.get("powod_odsiewu") or "").lower():
        return "Ogłoszenie nie ma treści, więc automat nie umiał go ocenić. Zerknij i zdecyduj, czy pisać CV."
    return ZDANIE_OGOLNE + " Pisać CV?"


def sekcja(w: Widok, lista: list[dict], wybrana: str, buduj_pozycje) -> str:
    """Lista pierwszych 3 pytań tak/nie (albo wszystkich przy `wybrana == 'wszystkie'`) z kompaktowymi pigułkami."""
    if not lista:
        return ""
    pokaz_wszystkie = wybrana == "wszystkie"
    widoczne = lista if pokaz_wszystkie else lista[:POKAZ_DOMYSLNIE]
    wiersze = []
    for o in widoczne:
        oferta_url = powrot.do_oferty(o["tab"], o["id"], "./")
        poboczny = ds.formularz_klik(
            "odrzuc",
            o,
            w.zn,
            w.aktywna,
            etykieta="Nie, odrzuć",
            seria=True,
            z_ikona=False,
            klasa="btn-subtle cv-dzis-pob",
            klasa_form="cv-dzis-pob-form",
        )
        if o.get("wygaslo"):
            zdanie = ogw.ZDANIE
            glowny = dk.guzik_link(oferta_url, "Zobacz ofertę", "btn-primary cv-btn-primary", " data-glowny")
        else:
            t = sd.trafienie(w, o)
            if t is None or t.rodzaj == "podobne":
                zdanie = zdanie_potwierdzenia(o)
                glowny = ds.formularz_klik(
                    "napisz",
                    o,
                    w.zn,
                    w.aktywna,
                    etykieta="Tak, pisz CV",
                    seria=True,
                    z_ikona=False,
                    klasa="btn-primary cv-btn-primary",
                    klasa_form="cv-dzis-glowny-form",
                    atrybuty="data-glowny",
                )
            else:
                prog = w.kon.dane.get("dni_aktualizacji_cv", dubel.DNI_DOMYSLNIE)
                zdanie = dubel_teksty.opis(t, prog)
                glowny = dk.guzik_link(oferta_url, "Zobacz ofertę", "btn-primary cv-btn-primary", " data-glowny")
        wiersze.append(buduj_pozycje(o, zdanie, glowny, poboczny))

    wiecej = ""
    if not pokaz_wszystkie and len(lista) > POKAZ_DOMYSLNIE:
        reszta = len(lista) - POKAZ_DOMYSLNIE
        napis = f"Pokaż kolejne {reszta} z niepewnych"
        wiecej = (
            '<div class="quick-more-bar cv-dzis-wiecej">'
            + dk.guzik_link(f"./?potwierdz=wszystkie#{ID_SEKCJI}", napis, "btn-outline cv-btn-outline")
            + "</div>"
        )
    return f'<div class="quick-list-card" id="{ID_SEKCJI}">{"".join(wiersze)}{wiecej}</div>'
