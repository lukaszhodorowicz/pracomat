"""Wspólne elementy ekranów zbiorczego uzupełniania (wzór: `docs/wyglad-2026-12/zbiorcze-uzupelnianie.html`).

Nagłówek z odnośnikiem powrotu, karta postępu, opcje wyboru z opisem w `data-tooltip`, przełącznik, pole
„Tak to zapiszę”, przyciski, komunikat błędu, pasek kroków i karta końcowa. Moduł składa wyłącznie HTML (teksty
z danych przez `escape`), nie zna tras i nie używa skryptów: wybór opcji pokazuje CSS (`:has(input:checked)`),
opisy silnik podpowiedzi z ramy.
"""

from __future__ import annotations

from html import escape

from automat import strona_baza_wyciag as sbw
from automat.ikony import ikona
from automat.rama import atrybuty_podpowiedzi, ikona_podpowiedzi

POWROT = "baza"
SKONCZ = "baza?przerwano=1"


def ramka(tresc: str, id_: str = "cv-pytania") -> str:
    """Kontener ekranu: arkusz `.zb` i stały identyfikator, po którym panel podmienia fragment bez przeładowania."""
    return f'<div class="zb" id="{id_}">{tresc}</div>'


def ekran(naglowek: str, tresc: str, id_: str = "cv-pytania") -> str:
    """Cały ekran: nagłówek na pełną szerokość i wyśrodkowana kolumna z kartami pod nim."""
    return ramka(f'{naglowek}<div class="focus-column">{tresc}</div>', id_)


def naglowek_lewa(tytul: str, wroc: bool = True) -> str:
    """Lewa część górnego paska podwidoku: „← Wróć do: Moje CV”, czysty tytuł (bez ikony) i „Podwidok roboczy”."""
    powrot = (
        f'<div class="back-row"><a class="back-link" href="{POWROT}">'
        '<span aria-hidden="true">←</span><span>Wróć do: <strong>Moje CV</strong></span></a></div>'
        if wroc
        else ""
    )
    return (
        f'<div class="zb-title-stack">{powrot}<div class="page-title-row">'
        f'<h1 class="page-h1">{escape(tytul)}</h1>'
        '<span class="page-scope-tag">Podwidok roboczy</span></div></div>'
    )


def naglowek_prawa(skoncz: bool = True) -> str:
    """Prawa część górnego paska podwidoku: „Skończ na dziś” bez ikony `✕` (obok `+ Asystent`)."""
    if not skoncz:
        return ""
    return (
        f'<a class="cv-btn-outline" href="{SKONCZ}"'
        f'{atrybuty_podpowiedzi("Odpowiedzi zapisują się na bieżąco, a przy powrocie zaczniesz w tym samym miejscu.", "bottom")}>'
        "<span>Skończ na dziś</span></a>"
    )


def naglowek(tytul: str, wroc: bool = True, symbol: str = "message-question", skoncz: bool = True) -> str:
    """Pasek nad kolejką dla skupionego trybu kreatora (bez wspólnego `.cv-topbar`)."""
    del symbol
    prawa = f'<div class="top-bar-right">{naglowek_prawa(skoncz)}</div>' if skoncz else ""
    return f'<header class="zb-glowa"><div class="top-bar-left">{naglowek_lewa(tytul, wroc)}</div>{prawa}</header>'


def pytania_slowami(n: int) -> str:
    """„1 pytania”, „5 pytań” (po „z”)."""
    return "1 pytania" if n == 1 else f"{n} pytań"


def karta_postepu(zrobione: int, razem: int, procent: int, filtry: str = "", meta: str = "") -> str:
    """Karta „Ukończono X z Y pytań · P%” z paskiem postępu i (opcjonalnie) filtrami kolejki."""
    return (
        '<section class="cv-card progress-card" aria-label="Postęp i filtr kolejki">'
        '<div class="progress-top-row"><div class="progress-summary tabular">'
        f'Ukończono {zrobione} z {pytania_slowami(razem)}'
        f' · <span class="pct">{procent}%</span></div>{meta}</div>'
        f'<div class="progress-track" role="progressbar" aria-valuenow="{procent}" aria-valuemin="0" '
        f'aria-valuemax="100" aria-label="Postęp uzupełniania pytań"><div class="progress-fill" '
        f'style="width: {procent}%;"></div></div>{filtry}</section>'
    )


def notatka_zapisu() -> str:
    return (
        '<div class="autosave-note"><span class="autosave-dot" aria-hidden="true"></span>'
        "<span>Odpowiedzi zapisują się na bieżąco</span></div>"
    )


def plakietka(klasa: str, tekst: str, opis: str = "") -> str:
    return f'<span class="static-badge {klasa}"{atrybuty_podpowiedzi(opis, "bottom")}>{escape(tekst)}</span>'


def opcja(
    nazwa: str,
    wartosc: str,
    etykieta: str,
    *,
    opis: str = "",
    zaznaczona: bool = False,
    wyl: str = "",
    typ: str = "radio",
    id_: str = "",
    wymagane: bool = False,
) -> str:
    """Kafelek wyboru (radio albo pole wyboru); opis opcji tylko w `data-tooltip`, nigdy pod etykietą."""
    ident = f' id="{escape(id_, quote=True)}"' if id_ else ""
    req = " required" if wymagane else ""
    return (
        '<div class="radio-option-wrap">'
        f'<label class="radio-option"{atrybuty_podpowiedzi(opis)}>'
        f'<input type="{typ}" name="{escape(nazwa, quote=True)}" value="{escape(wartosc, quote=True)}"'
        f'{ident}{" checked" if zaznaczona else ""}{req}{wyl}>'
        f'<span class="radio-option-content"><span class="radio-option-label">{escape(etykieta)}</span></span>'
        f'{ikona_podpowiedzi() if opis else ""}</label></div>'
    )


def grupa_opcji(opcje: str, etykieta: str = "Wybierz odpowiedź", rola: str = "group") -> str:
    return (
        '<fieldset class="radio-fieldset"><legend class="answer-label">'
        f'{escape(etykieta)}</legend><div class="radio-stack" role="{rola}">{opcje}</div></fieldset>'
    )


def przelacznik(nazwa: str, etykieta: str, wyl: str = "", opis: str = "", wartosc: str = "1") -> str:
    """Przełącznik tak/nie jako pole wyboru z rolą `switch` (wysyła `nazwa=wartosc` tylko po włączeniu)."""
    return (
        f'<label class="zb-przelacznik"{atrybuty_podpowiedzi(opis)}>'
        f'<span class="zb-przelacznik-etykieta"><span>{escape(etykieta)}</span>{ikona_podpowiedzi() if opis else ""}</span>'
        f'<input type="checkbox" role="switch" name="{escape(nazwa, quote=True)}" value="{escape(wartosc, quote=True)}"{wyl}>'
        '<span class="zb-tor" aria-hidden="true"></span></label>'
    )


def podglad(cel: str, tekst: str, pusty: bool = True, stopka: str = "", tresc_html: str = "") -> str:
    """Pole „Tak to zapiszę”: gotowa treść wpisu (`tresc_html`) albo wyjaśnienie, co się stanie po zapisie."""
    zawartosc = tresc_html or f'<p class="save-preview-text">{escape(tekst)}</p>'
    foot = f'<div class="save-preview-foot">{escape(stopka)}</div>' if stopka else ""
    return (
        f'<div class="save-preview-box{" is-empty" if pusty else ""}" aria-live="polite">'
        '<div class="save-preview-head"><span class="save-preview-label">'
        f'{ikona("check", 14)}<span>Tak to zapiszę</span></span>'
        f'<span class="save-preview-dest">{escape(cel)}</span></div>{zawartosc}{foot}</div>'
    )


def pole_tekstowe(id_: str, nazwa: str, etykieta: str, wskazowka: str, tekst: str,
                  limit: int, blokada: str, blad: str) -> str:
    klasa = "answer-textarea has-error" if blad else "answer-textarea"
    return (
        f'<div class="answer-section"><label for="{id_}" class="answer-label">{escape(etykieta)}</label>'
        f'<textarea id="{id_}" class="{klasa}" name="{nazwa}" rows="4" maxlength="{limit}"'
        f' data-zb-odpowiedz aria-describedby="{id_}-hint"{blokada}>{escape(tekst)}</textarea>'
        f'<p id="{id_}-hint" class="answer-hint">{escape(wskazowka)}</p></div>'
    )


def podglad_tekstu(cel: str, tekst: str, stopka: str) -> str:
    pusty = "Gdy wpiszesz odpowiedź powyżej, pokażę tu gotową treść wpisu przed zapisaniem jej w bazie faktów."
    szkic = tekst.strip()
    tresc = (
        f'<p class="save-preview-text" data-zb-pusty{" hidden" if szkic else ""}>{pusty}</p>'
        f'<p class="save-preview-text" data-zb-szkic{" hidden" if not szkic else ""}>{escape(szkic)}</p>'
        f'<div class="save-preview-foot" data-zb-stopka{" hidden" if not szkic else ""}>{escape(stopka)}</div>'
    )
    return podglad(cel, "", not szkic, tresc_html=tresc)


def podglad_opcji(cel: str, teksty: list[str], pusty_tekst: str) -> str:
    """Pole „Tak to zapiszę” przełączane w CSS (`:has(input:checked)`) według zaznaczonego kafelka radio."""
    pody = "".join(f'<p class="save-preview-text zb-pod">{escape(t)}</p>' for t in teksty)
    return podglad(
        cel, "", True, tresc_html=f'<p class="zb-pod-pusty">{escape(pusty_tekst)}</p><div class="zb-pody">{pody}</div>'
    )


def przycisk(
    wartosc: str,
    tekst: str,
    klasa: str,
    symbol: str,
    wyl: str = "",
    *,
    nazwa: str = "akcja",
    dodatki: str = "",
    opis: str = "",
    strzalka: bool = False,
) -> str:
    koniec = '<span aria-hidden="true">→</span>' if strzalka else ""
    return (
        f'<button type="submit" name="{nazwa}" value="{escape(wartosc, quote=True)}" class="{klasa}"'
        f'{wyl}{dodatki}{atrybuty_podpowiedzi(opis)}>{ikona(symbol, 16) if symbol else ""}<span>{escape(tekst)}</span>{koniec}</button>'
    )


def alarm(komunikat: str) -> str:
    """Komunikat błędu użytkownika nad przyciskami (np. pusta odpowiedź, asystent nie odpowiedział)."""
    if not komunikat:
        return ""
    return (
        f'<div class="validation-alert visible" role="alert">{ikona("alert-circle", 16)}'
        f"<span>{escape(komunikat)}</span></div>"
    )


def pasek_akcji(glowne: str, wykluczenie: str = "") -> str:
    prawa = f'<div class="q-actions-exclude-group">{wykluczenie}</div>' if wykluczenie else ""
    return f'<div class="q-actions-bar"><div class="q-actions-primary-group">{glowne}</div>{prawa}</div>'


def _porownanie(stara: str, nowa: str) -> str:
    return (
        '<div class="zb-porownanie"><div class="zb-bylo"><span class="zb-etykieta">Było:</span>'
        f'<span class="zb-stara">{stara}</span></div>'
        f'<span class="zb-strzalka" aria-hidden="true">{ikona("chevron-right", 20)}</span>'
        f'<div class="zb-bedzie"><span class="zb-etykieta">Będzie:</span><span>{nowa}</span></div></div>'
    )


def tresc_propozycji(p: dict) -> str:
    """Propozycja faktu do zatwierdzenia: „Było → Będzie” (zastąpienie, daty roli) albo „Nowy fakt”."""
    if p.get("rodzaj") == "zastap":
        return _porownanie(sbw.tekst_faktu(p["stara"]), sbw.tekst_faktu(p["tresc"]))
    if p.get("rodzaj") == "naglowek":
        return (
            '<div class="zb-karta-propozycji"><span class="zb-etykieta">Daty tej pracy</span>'
            f'{_porownanie(escape(p["stara"]), f"<strong>{escape(p["tresc"])}</strong>")}</div>'
        )
    return (
        '<p class="save-preview-text"><span class="zb-etykieta">Nowy fakt:</span> '
        f'<span>{sbw.tekst_faktu(p["tresc"])}</span></p>'
    )


def karta_koncowa(tytul: str, opis: str, akcje: str, statystyki: str = "", ikona_pliku: str = "check") -> str:
    """Karta „wszystko ukończone” (albo koniec filtra): ikona, tytuł, opis, liczniki i przyciski."""
    return (
        '<section class="cv-card completion-card" aria-label="Koniec kolejki">'
        f'<div class="completion-icon">{ikona(ikona_pliku, 26)}</div>'
        f'<h2 class="completion-title">{escape(tytul)}</h2><p class="completion-desc">{escape(opis)}</p>'
        f'{statystyki}<div class="completion-actions">{akcje}</div></section>'
    )


def statystyki(pozycje: list[tuple[int, str]]) -> str:
    """Liczniki na karcie końcowej: pary (liczba, podpis)."""
    return '<div class="completion-stats">' + "".join(
        f'<div class="completion-stat"><span class="completion-stat-val">{n}</span>'
        f'<span class="completion-stat-label">{escape(podpis)}</span></div>'
        for n, podpis in pozycje
    ) + "</div>"


def odnosnik(href: str, tekst: str, symbol: str = "chevron-right", glowny: bool = True) -> str:
    """Odnośnik wyglądający jak przycisk (główny) albo jak zwykły odnośnik tekstowy."""
    if glowny:
        return (
            f'<a class="cv-btn-primary" href="{escape(href, quote=True)}"><span>{escape(tekst)}</span>'
            f"{ikona(symbol, 16)}</a>"
        )
    return f'<a class="text-link-btn" href="{escape(href, quote=True)}">{escape(tekst)}</a>'


def kroki(aktywny: int) -> str:
    """Pasek trzech kroków kreatora; podpisy kroków siedzą w `data-tooltip`, nie pod nazwami."""
    opisy = (
        ("Twoje CV", "Wklejone."),
        ("Sprawdź fakty", "Zatwierdź te, które się zgadzają."),
        ("Kilka pytań", "O to, czego w CV nie ma."),
    )
    elementy = []
    for nr, (nazwa, opis) in enumerate(opisy, 1):
        klasa = "zb-krok done" if nr < aktywny else "zb-krok active" if nr == aktywny else "zb-krok"
        znak = ikona("check", 14) if nr < aktywny else str(nr)
        elementy.append(
            f'<div class="{klasa}"{atrybuty_podpowiedzi(opis, "bottom")}><span class="zb-krok-nr">{znak}</span>'
            f"<strong>{escape(nazwa)}</strong></div>"
        )
    return '<nav class="zb-kroki" aria-label="Kroki">' + "".join(elementy) + "</nav>"


def szczegoly(id_: str, tekst: str = "", wyl: str = "") -> str:
    """Zwijane pole „Dopisz szczegóły” pod odpowiedziami rozmowy."""
    return (
        f'<details class="zb-szczegoly"{" open" if tekst else ""}>'
        f'<summary>{ikona("plus", 16)}<span>Dopisz szczegóły</span></summary>'
        f'<textarea class="answer-textarea" name="d_{escape(id_, quote=True)}" rows="2" maxlength="500" '
        f'placeholder="Na przykład liczby, nazwy narzędzi, okres" aria-label="Szczegóły"{wyl}>'
        f"{escape(tekst)}</textarea></details>"
    )
