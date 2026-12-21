"""Strony GET ekranu Moje CV: przegląd bazy, fakty działu i rozdzielnia adresów `/baza…` oraz `/start/5`.

Zakładki to osobne adresy (`/baza`, `/baza/fakty/<temat>`, `/baza/cv`, `/baza/pytania`, `/baza/rozmowa`,
`/baza/wklej`, `/baza/historia`); formularze wysyłają POST obsługiwany w `serwer_baza.py`.
Temat to nazwa pliku bazy bez rozszerzenia; użytkownik widzi etykiety, nigdy nazw plików ani znaków ⛔/⚠.
"""

from __future__ import annotations

from html import escape

from automat import baza_akcje as ba
from automat import baza_dzialy as dz
from automat import rama
from automat import strona_baza_czesci as cz
from automat import strona_baza_edycja as ed
from automat import strona_baza_fakty as sbf
from automat import strona_baza_formularze as sbform
from automat import strona_baza_historia as sbh
from automat import strona_baza_koszyki as sbk
from automat import strona_baza_rozmowa as sbr
from automat import strona_szablon as sz
from automat.ikony import ikona
from automat.strona_widok import Widok


def _karta_nowy_temat(w: Widok, *, otwarta: bool = False) -> str:
    """Formularz „Nowy temat umiejętności” (POST `baza/dodaj` z polem `nowy_temat`)."""
    wyl = "" if w.aktywna else ' disabled title="podgląd bez zapisu"'
    tip = "Dodaj pierwszy fakt do nowego działu umiejętności, którego jeszcze nie ma w bazie."
    formularz = (
        '<form method="post" action="baza/dodaj" class="cv-fact-form">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        '<div class="field">'
        f'<label for="nt" class="field-label"{rama.atrybuty_podpowiedzi(tip)}>'
        f'<span>Nazwa nowego tematu umiejętności</span>{rama.ikona_podpowiedzi()}</label>'
        '<input id="nt" name="nowy_temat" required maxlength="60" class="text-input" '
        'placeholder="Np. Automatyzacje AI, Wystąpienia publiczne…"></div>'
        '<div class="field">'
        '<label for="nf" class="field-label">Pierwszy fakt</label>'
        f'<textarea id="nf" name="tresc" required maxlength="{ba.MAKS_TRESC}" rows="2" class="text-area" '
        'placeholder="Wpisz pierwszy potwierdzony fakt…"></textarea></div>'
        '<div class="cv-fact-form-bar">'
        '<span class="cv-fact-spacer"></span>'
        f'<button class="cv-btn-primary" type="submit"{wyl}>{ikona("plus", 15)}<span>Dodaj temat</span></button>'
        "</div></form>"
    )
    if otwarta:
        return (
            '<section id="nowy-temat" class="cv-card">'
            f'<h2 class="cv-fact-form-title">{ikona("sparkles", 17)}<span>Nowy temat umiejętności</span></h2>'
            f"{formularz}</section>"
        )
    return (
        '<details id="nowy-temat" class="cv-card cv-baza-details">'
        '<summary>'
        f'<span class="cv-fact-form-title">{ikona("sparkles", 17)}<span>Nowy temat umiejętności</span></span>'
        f'{ikona("chevron-down", 18)}</summary>'
        f"{formularz}</details>"
    )


def _karta_dodaj_fakt(w: Widok, pliki: list[dict], otwarta: bool) -> str:
    """Rozwijany formularz „Dodaj fakt” na `/baza`: wybór działu kliknięciem (bez `<select>`), treść i rodzaj."""
    if not pliki:
        return ""
    wyl = "" if w.aktywna else ' disabled title="podgląd bez zapisu"'
    opcje = []
    for idx, (slug, nazwa) in enumerate(dz.NAZWY.items()):
        opcje.append(
            '<label class="cv-radio-pill">'
            f'<input type="radio" name="temat" value="{escape(slug, quote=True)}"{" checked" if idx == 0 else ""}>'
            f"<span>{escape(nazwa)}</span></label>"
        )
    return (
        f'<details id="dodaj-fakt" class="cv-card cv-baza-details"{" open" if otwarta else ""}>'
        '<summary>'
        f'<span class="cv-fact-form-title">{ikona("plus", 17)}<span>Dodaj fakt</span></span>'
        f'{ikona("chevron-down", 18)}</summary>'
        '<form method="post" action="baza/dodaj" class="cv-fact-form">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        '<div class="field"><span class="field-label">Dział bazy</span>'
        f'<div class="cv-radio-group" role="radiogroup" aria-label="Dział bazy">{"".join(opcje)}</div></div>'
        '<div class="field"><label for="df-tresc" class="field-label">Treść faktu</label>'
        f'<textarea id="df-tresc" name="tresc" class="text-area" required maxlength="{ba.MAKS_TRESC}" rows="2" '
        'placeholder="Wpisz nowy fakt, granicę albo zakaz…"></textarea></div>'
        '<div class="cv-fact-form-bar">'
        f'{sbf._wybor_rodzaju("")}'
        '<span class="cv-fact-spacer"></span>'
        f'<button type="submit" class="cv-btn-primary"{wyl}>{ikona("plus", 15)}<span>Dodaj fakt</span></button>'
        "</div></form></details>"
    )


def _stan_pusty_bazy() -> str:
    """Widok pustej bazy w zakładce „Fakty i granice” (z `id="tematy"` dla kotwicy i fragmentów)."""
    return (
        '<div class="empty-state" id="tematy">'
        f'<div class="empty-icon" aria-hidden="true">{ikona("file-cv", 24)}</div>'
        '<h2 class="empty-title">Baza jest jeszcze pusta.</h2>'
        '<p class="empty-desc">Dodaj swoje CV, a wypiszę z niego fakty do zatwierdzenia.</p>'
        '<div class="empty-actions">'
        f'<a class="cv-btn-primary" href="baza/wklej">{ikona("clipboard", 15)}<span>Wklej CV</span></a>'
        f'<a class="cv-btn-outline" href="baza#nowy-temat">{ikona("plus", 15)}<span>Dodaj pierwszy fakt</span></a>'
        "</div></div>"
    )


def adres_granic_bazy(pliki: list[dict]) -> str:
    """Dokąd prowadzi skrót do granic: do tematu z granicami, a bez niego do listy działów."""
    return cz.adres_granic_bazy(pliki)


def strona_przeglad(w: Widok, zapytanie: dict) -> str:
    """`/baza`: gotowość bazy, banery blokady i sprzeczności, zakładki, działy bazy po lewej i wpisy z Popraw/Usuń."""
    komunikat = ""
    zapisano = (zapytanie.get("zapisano") or [""])[0]
    if zapisano.isascii() and zapisano.isdigit():
        n = int(zapisano)
        komunikat = (
            '<section class="alert-banner success" role="status">'
            '<div class="alert-left">'
            f'<div class="alert-icon" aria-hidden="true">{ikona("check", 18)}</div>'
            f'<div class="alert-text"><div class="alert-title">Zapisano {sz.odmiana(n, "fakt")} do Twojej bazy.</div></div>'
            "</div>"
            '<div class="alert-actions">'
            '<a class="btn-banner-green" href="start/5/rozmowa/1" data-czekam="Układam pytania…">'
            f'{ikona("chevron-right", 15)}<span>Dalej: kilka pytań o to, czego w CV nie ma</span></a>'
            "</div></section>"
        )
    if (zapytanie.get("przerwano") or [""])[0] == "1":
        komunikat = (
            '<section class="alert-banner info" role="status">'
            '<div class="alert-left">'
            f'<div class="alert-icon" aria-hidden="true">{ikona("info-circle", 18)}</div>'
            '<div class="alert-text"><div class="alert-title">'
            "Zapamiętałem, na czym stanęło. Wrócisz do pytań w zakładce „Dopytaj mnie”."
            "</div></div></div></section>"
        )

    pliki = cz.pliki(w)
    dodaj_otwarte = (zapytanie.get("dodaj") or [""])[0] == "1"
    wszystkie = zapytanie.get("dzial") == ["wszystkie"] or zapytanie.get("filtr") == ["numeric"]
    if not pliki:
        wnetrze = _stan_pusty_bazy()
    elif wszystkie:
        wnetrze = sbf.widok_wszystkich_dzialow(w, pliki)
    else:
        wnetrze, _, _ = sbf.widok_tematu(w, pliki, "doswiadczenie", formularz=False)
    pod_karta = (
        '<div class="cv-baza-add-forms">'
        + _karta_dodaj_fakt(w, pliki, dodaj_otwarte)
        + _karta_nowy_temat(w, otwarta=not pliki)
        + "</div>"
    )
    return cz.rama_moje_cv(
        w,
        "Moje CV",
        "baza",
        wnetrze,
        lista_plikow=pliki,
        komunikaty=komunikat,
        pod_karta=pod_karta,
        pokaz_propozycje_agenta=True,
    )


def strona_temat(w: Widok, slug: str, zapytanie: dict | None = None) -> str | None:
    """`/baza/fakty/<temat>`: lista działów po lewej, fakty działu po prawej, poprawianie i usuwanie w miejscu."""
    zap = zapytanie or {}
    popraw = (zap.get("popraw") or [""])[0]
    usun = (zap.get("usun") or [""])[0]
    if ba.RX_SKROT.match(popraw):
        return sbf.strona_temat(w, slug, tryb="popraw", aktywny_skrot=popraw)
    if ba.RX_SKROT.match(usun):
        return sbf.strona_temat(w, slug, tryb="usun", aktywny_skrot=usun)
    return sbf.strona_temat(w, slug, dodaj_otwarte=(zap.get("dodaj") or [""])[0] == "1")


def trasa(w: Widok, seg: list, zapytanie: dict) -> str | None:
    """HTML dla adresów `/baza…` i `/start/5`; None, gdy to nie ta strona."""
    if seg[:3] == ["start", "5", "rozmowa"] or seg[:2] == ["baza", "rozmowa"]:
        return sbr.trasa(w, seg, zapytanie)
    if seg == ["start", "5"]:
        return ed.strona_kroku5(w, zapytanie)
    id_wyciagu = (zapytanie.get("id") or [""])[0]
    if seg == ["start", "5", "fakty"]:
        return ed.strona_sprawdz(w, id_wyciagu, kreator=True)
    if not seg or seg[0] != "baza":
        return None
    if seg == ["baza", "wyciag"]:
        return ed.strona_sprawdz(w, id_wyciagu)
    arg = (zapytanie.get("skrot") or [""])[0]
    if seg == ["baza"]:
        return strona_przeglad(w, zapytanie)
    if seg == ["baza", "formularze"]:
        return sbform.strona(w)
    if seg == ["baza", "koszyki"]:
        return sbk.strona(w)
    if seg == ["baza", "wklej"]:
        return ed.strona_wklej(w)
    if seg == ["baza", "cv"]:
        return ed.strona_cv(w)
    if seg == ["baza", "historia"]:
        return sbh.strona_historia(w, zapytanie)
    if seg == ["baza", "popraw"]:
        return ed.strona_popraw(w, arg)
    if seg == ["baza", "usun"]:
        return ed.strona_usun(w, arg)
    if len(seg) == 3 and seg[1] == "fakty":
        return strona_temat(w, seg[2], zapytanie)
    return None
