"""„Wyślę sam” w panelu, gdy program wysyłki nie wyśle oferty (`wysylka_obsluga`).

Teczka oferty: główny przycisk otwiera formularz pracodawcy w nowej karcie, pod nim pliki do pobrania z teczki
i jedno zdanie dlaczego. Zlecenie, którego nikt nie przyjął, ma przycisk POST, który je zamyka i wraca do gotowego CV.
Listy ofert i Do zrobienia prowadzą „Wyślę sam” do tej karty w Teczce oferty.
"""

from __future__ import annotations

from html import escape
from urllib.parse import quote

from automat import powrot, rama
from automat import wysylka_obsluga as wo
from automat.ikony import ikona

KOTWICA = "#oferta-decyzja"
_BEZPIECZNE = ("http://", "https://", "mailto:")


def _dlaczego(powod: str) -> str:
    return f'<p class="cv-act-why">{escape(powod)}</p>' if powod else ""


def _pliki(o: dict, pliki: list) -> str:
    linki = "".join(
        f'<a class="cv-btn-outline cv-act-btn" href="teczka/{int(o["tab"])}/{int(o["id"])}/{quote(n, safe="")}" '
        f'download="{escape(n, quote=True)}">{ikona("download", 15)}<span>{escape(n)}</span></a>'
        for n in pliki
    )
    return f'<div class="cv-act-files" aria-label="Pliki do wysłania">{linki}</div>' if linki else ""


def przycisk_nieprzyjete(o: dict, zn: str, aktywna: bool, powod: str) -> str:
    """POST „Wyślę sam” przy zleceniu, którego nikt nie przyjął: zamyka zlecenie i pokazuje formularz z plikami."""
    pola = "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(v), quote=True)}">'
        for n, v in (("akcja", wo.AKCJA), ("tab", o["tab"]), ("wiersz", o["id"]), ("znacznik", zn))
    )
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    tip = rama.atrybuty_podpowiedzi("Zamyka zlecenie, którego nikt nie przyjął; potem otworzysz formularz i pobierzesz pliki.")
    return (
        f'<form method="post" action="klik" class="cv-act-form">{pola}'
        f'<button type="submit" class="cv-btn-primary hero cv-act-main"{wyl}{tip}>'
        f'{ikona("user-check", 16)}<span>Wyślę sam</span></button></form>{_dlaczego(powod)}'
    )


def blok_teczki(w, o: dict, kat, powod: str) -> str:
    """Teczka oferty: „Wyślę sam” otwiera formularz pracodawcy w nowej karcie, pod nim zdanie dlaczego i pliki."""
    r = wo.ocena(w.kon, w.s, int(o["tab"]), int(o["id"]), kat)
    adres = r.adres if r.adres.startswith(_BEZPIECZNE) else str(o.get("url") or "")
    tip = rama.atrybuty_podpowiedzi("Otwiera formularz pracodawcy w nowej karcie; pliki pobierzesz poniżej.")
    glowny = (
        f'<a class="cv-btn-primary hero cv-act-main" href="{escape(adres, quote=True)}" target="_blank" '
        f'rel="noopener noreferrer"{tip}>{ikona("user-check", 16)}<span>Wyślę sam</span></a>'
        if adres.startswith(_BEZPIECZNE) else
        f'<button type="button" class="cv-btn-primary hero cv-act-main" disabled>{ikona("user-check", 16)}'
        "<span>Wyślę sam</span></button>"
    )
    return glowny + _dlaczego(powod or r.powod) + _pliki(o, r.pliki)


def przycisk(w, o: dict, kat, akcja: str, powod: str) -> str:
    """Główny przycisk „Wyślę sam” karty „Decyzja i wysyłka” dla akcji z `wysylka_obsluga`."""
    if akcja == wo.AKCJA:
        return przycisk_nieprzyjete(o, w.zn, w.aktywna, powod)
    return blok_teczki(w, o, kat, powod)


def odnosnik(o: dict, klasa: str = "btn btn-primary", wroc: str = "./") -> str:
    """Listy i Do zrobienia: „Wyślę sam” prowadzi do karty wysyłki w Teczce oferty (formularz i pliki)."""
    adres = powrot.do_oferty(o["tab"], o["id"], wroc, KOTWICA)
    return f'<a class="{escape(klasa, quote=True)}" href="{escape(adres, quote=True)}">Wyślę sam</a>'
