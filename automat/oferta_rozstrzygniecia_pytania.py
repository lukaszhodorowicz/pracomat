"""Nieblokujące pytania z oceny („Pytania o Ciebie”) i pasek „Popraw CV o nowe fakty” na ekranie oferty."""

from __future__ import annotations

from html import escape

from automat.ikony import ikona


def _pozycja_pytania_html(nr: int, r: dict, aktywna: bool, opcja_html) -> str:
    rid = str(r["id"])
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    kloci = r.get("z_czym_sie_kloci") or {}
    kontekst = kloci.get("uwaga_filtra") or kloci.get("cytat_bazy") or ""
    opcje = "".join(opcja_html(rid, o, wyl, wymagane=False) for o in r.get("odpowiedzi", []))
    pole_id = f"roz-tak-{escape(rid, quote=True)}"
    szczegoly = (
        '<div class="cv-roz-wlasne">'
        f'<label class="form-label" for="{pole_id}">Tak: szczegóły do bazy (opcjonalnie)</label>'
        f'<input id="{pole_id}" type="text" name="wlasne_{escape(rid, quote=True)}" '
        'class="form-control" placeholder="Tak: wpisz szczegóły (np. narzędzia, skala, projekty)…"'
        f' data-roz-tak="{escape(rid, quote=True)}"{wyl}>'
        "</div>"
    )
    opis_k = f'<p class="cv-roz-baza">{escape(kontekst)}</p>' if kontekst else ""
    return (
        f'<div class="cv-roz-item" data-roz-item="{escape(rid, quote=True)}">'
        '<div class="cv-roz-item-head">'
        f'<span class="cv-roz-nr">{nr}.</span>'
        '<span class="badge bg-blue-lt">Dla Twojej bazy</span>'
        "</div>"
        f'<div class="cv-roz-pytanie">{escape(r.get("sporna_rzecz", ""))}</div>'
        f"{opis_k}"
        f'<div class="cv-roz-opcje">{opcje}</div>'
        f"{szczegoly}</div>"
    )


def blok_pytan_oceny(pytania: list[dict], tab: int, wiersz: int, zn: str, aktywna: bool, opcja_html) -> str:
    """Sekcja nieblokujących pytań z oceny (Tak/Nie/Pomiń), która nie wstrzymuje pisania CV."""
    if not pytania:
        return ""
    ile = len(pytania)
    ukryte = "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(v), quote=True)}">'
        for n, v in (("akcja", "rozstrzygnij_pytania"), ("tab", tab), ("wiersz", wiersz), ("znacznik", zn))
    )
    pozycje = "".join(_pozycja_pytania_html(i, r, aktywna, opcja_html) for i, r in enumerate(pytania, 1))
    podpis = ' title="podgląd bez zapisu (--na-sucho)"' if not aktywna else ""
    return (
        '<div class="cv-roz-sekcja">'
        '<h3 class="cv-roz-subhead">Pytania o Ciebie (nie wstrzymują pisania)</h3>'
        '<p class="text-secondary small mb-3">Oferta idzie dalej bez czekania. Odpowiedź „Tak” dopisze fakt do Twojej bazy, a „Nie” zapisze zakaz.</p>'
        f'<form method="post" action="klik" class="cv-roz-form" data-roz-form="1" data-roz-czesciowy="1" data-roz-ile="{ile}">'
        f"{ukryte}"
        f'<div class="cv-roz-lista">{pozycje}</div>'
        '<div class="cv-roz-foot">'
        f'<button type="submit" class="btn btn-primary" data-roz-zapisz="1" disabled{podpis}>'
        f'{ikona("check", 18)}Zapisz odpowiedzi</button>'
        '<span class="text-secondary cv-roz-hint" data-roz-postep="1">'
        "Wybierz odpowiedź przynajmniej przy jednym pytaniu."
        "</span></div></form></div>"
    )


def pasek_popraw_cv(tab: int, wiersz: int, zn: str, aktywna: bool) -> str:
    """Pasek z przyciskiem „Popraw CV o nowe fakty”, gdy oferta ma gotowe CV i nowe fakty z odpowiedzi „Tak”."""
    ukryte = "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(v), quote=True)}">'
        for n, v in (("akcja", "popraw_cv_fakty"), ("tab", tab), ("wiersz", wiersz), ("znacznik", zn))
    )
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    return (
        '<div class="cv-roz-fakty-bar">'
        '<div class="cv-roz-fakty-tekst">'
        '<strong>Masz nowe fakty w bazie z odpowiedzi „Tak”.</strong>'
        '<span class="text-secondary small">Możesz poprawić CV od kroku pisania CV w tej samej teczce bez powtarzania oceny.</span>'
        "</div>"
        f'<form method="post" action="klik">{ukryte}'
        f'<button type="submit" class="btn btn-primary" data-zaczynam="Zaczynam…"{wyl}>'
        f'{ikona("refresh", 18)}Popraw CV o nowe fakty</button></form></div>'
    )
