"""Widok wysuwanego panelu Asystenta (makieta docs/wyglad-2026-12/asystent.html)."""

from __future__ import annotations

import sqlite3
from html import escape

from automat import agent_oferty_wiadomosci as aw
from automat.ikony import ikona

OPIS_TYLKO_ODCZYT = (
    "Tryb tylko do odczytu. Asystent odpowiada na pytania, ale nie zmienia stanów ofert i nie wysyła zgłoszeń."
)
OPIS_SKROTY = "Enter — wyślij · Shift+Enter — nowa linia"
PRZYKLADY_OFERTY = (
    "„Czego brakuje w moim CV do tej oferty?”",
    "„Podsumuj najważniejsze wymagania i widełki.”",
    "„Na co uważać przed wysłaniem zgłoszenia?”",
)
PRZYKLADY_KATALOGU = (
    "„Co teraz robi automat i czy coś go blokuje?”",
    "„Pokaż zdalne oferty powyżej 24 000 zł.”",
    "„Porównaj dwie najlepiej dopasowane oferty.”",
)


def _status_watku(n: int) -> str:
    if n <= 0:
        return "Nowy wątek"
    if n == 1:
        return "Wątek: 1 wiadomość"
    return f"Wątek: {n} wiadomości"


def _odmiana_stoja(n: int) -> str:
    return "stoją" if (n % 10 in (2, 3, 4) and not 12 <= n % 100 <= 14) else "stoi"


def propozycje_oferty(lista: list[str], oferta_id: str, firma: str) -> list[tuple[str, str]]:
    """Opisy podpowiedzi dla szybkich pytań oferty; domyślne „Ryzyka w tej ofercie” dostaje numer oferty."""
    cel_firmy = firma or "firma"
    wynik: list[tuple[str, str]] = []
    for tekst in lista:
        if tekst == "Podsumuj wymagania":
            wynik.append((tekst, "Wypisz najważniejsze wymagania z ogłoszenia i ich pokrycie w CV"))
        elif tekst == "Ryzyka w tej ofercie":
            etykieta = f"Ryzyka w ofercie #{oferta_id}" if oferta_id else tekst
            wynik.append((etykieta, "Sprawdź potencjalne ryzyka i na co uważać przed decyzją"))
        elif tekst == "Pytania na rozmowę":
            wynik.append((tekst, f"Zobacz tematy, o które najpewniej zapyta {cel_firmy}"))
        else:
            wynik.append((tekst, tekst if len(tekst) > 28 else "Wyślij to szybkie pytanie"))
    return wynik


def dane_katalogu(w, oferta_kontekst: tuple[int, int] | None = None) -> tuple[int, tuple[tuple[str, str], ...], tuple[str, ...]]:
    """Zwraca (liczbę ofert, 3 zwięzłe szybkie pytania katalogu, 3 przykłady pustego stanu) na podstawie żywych danych."""
    from automat import oferty_filtry as filtry, oferty_liczniki, stan as st

    try:
        katalog = oferty_liczniki.katalog_ofert(w)
    except (sqlite3.Error, OSError):
        katalog = []
    try:
        wstrzymane = len(w.aplikacje((st.CZEKA, st.ZATRZYMANA, st.DECYZJA)))
    except (sqlite3.Error, OSError):
        wstrzymane = 0

    if wstrzymane == 1:
        chip_cv = ("Czemu 1 CV stoi?", "Wyjaśnij, dlaczego automat wstrzymał generowanie 1 CV")
    elif wstrzymane > 1:
        chip_cv = (
            f"Czemu {wstrzymane} CV {_odmiana_stoja(wstrzymane)}?",
            f"Wyjaśnij, dlaczego automat wstrzymał generowanie {wstrzymane} CV",
        )
    else:
        chip_cv = ("Czy jakieś CV stoją?", "Sprawdź, czy automat wstrzymał generowanie jakiegoś CV")

    posortowane = sorted(
        katalog,
        key=lambda o: (filtry.ocena_procent(o), str(o.get("dzien") or ""), int(o["tab"]), int(o["id"])),
        reverse=True,
    )
    wybrane: list[dict] = []
    if oferta_kontekst:
        cel = next((o for o in posortowane if (int(o["tab"]), int(o["id"])) == oferta_kontekst), None)
        if cel:
            wybrane.append(cel)
    for o in posortowane:
        if len(wybrane) >= 2:
            break
        if all((int(o["tab"]), int(o["id"])) != (int(x["tab"]), int(x["id"])) for x in wybrane):
            wybrane.append(o)

    if len(wybrane) >= 2:
        o1, o2 = wybrane[0], wybrane[1]
        id1, id2 = f'{int(o1["tab"])}/{int(o1["id"])}', f'{int(o2["tab"])}/{int(o2["id"])}'
        f1, f2 = str(o1.get("firma") or "").strip(), str(o2.get("firma") or "").strip()
        tip_por = (
            f"Porównaj widełki, tryb pracy i dopasowanie {f1} i {f2}"
            if f1 and f2
            else f"Porównaj widełki, tryb pracy i dopasowanie ofert #{id1} i #{id2}"
        )
        chip_por = (f"Porównaj #{id1} i #{id2}", tip_por)
        przyklad_por = (
            f"„Porównaj oferty {f1} #{id1} i {f2} #{id2}.”"
            if f1 and f2
            else f"„Porównaj oferty #{id1} i #{id2}.”"
        )
    else:
        chip_por = ("Najlepiej dopasowane oferty", "Wyszukaj najlepiej dopasowane oferty w katalogu")
        przyklad_por = PRZYKLADY_KATALOGU[2]

    chipy = (
        ("Status automatu i kolejki", "Sprawdź ostatni cykl automatu i oferty czekające na decyzję"),
        chip_cv,
        chip_por,
    )
    przyklady = (PRZYKLADY_KATALOGU[0], PRZYKLADY_KATALOGU[1], przyklad_por)
    return len(katalog), chipy, przyklady


def _puste_tlo(zakres: str, oferta_id: str, firma: str, przyklady: tuple[str, ...] = ()) -> str:
    if zakres == "oferta":
        if oferta_id and firma:
            tytul = f"Zadaj pytanie o ofertę #{oferta_id} ({firma})"
        elif oferta_id:
            tytul = f"Zadaj pytanie o ofertę #{oferta_id}"
        else:
            tytul = "Zadaj pytanie o tę ofertę"
        opis = (
            "Pomogę Ci przejrzeć wymagania, wyłapać braki w CV oraz ocenić warunki ogłoszenia "
            "bez wychodzenia z Teczki oferty."
        )
        punkty = przyklady or PRZYKLADY_OFERTY
    else:
        tytul = "Zapytaj o cały katalog ofert i pracę automatu"
        opis = (
            "Sprawdzę, co automat właśnie przetwarza, które oferty czekają na Twoje odpowiedzi "
            "i wyszukam najlepsze dopasowania."
        )
        punkty = przyklady or PRZYKLADY_KATALOGU
    lista_html = "".join(f"<li>{escape(pt)}</li>" for pt in punkty)
    return (
        '<div class="cv-agent-empty">'
        f'<h3 class="cv-agent-empty-title">{escape(tytul)}</h3>'
        f'<p class="cv-agent-empty-desc">{escape(opis)}</p>'
        f'<ul class="cv-agent-empty-list">{lista_html}</ul></div>'
    )


def _naglowek_html(id_tytulu: str) -> str:
    from automat import rama

    return (
        '<header class="cv-agent-head">'
        '<div class="cv-agent-identity">'
        f'<div class="cv-agent-icon-badge" aria-hidden="true">{ikona("assistant-bubble", 20, grubosc=2.1)}</div>'
        '<div class="cv-agent-title-wrap">'
        f'<h2 class="cv-agent-title" id="{escape(id_tytulu, quote=True)}">Asystent</h2>'
        f'<span class="cv-agent-readonly" tabindex="0" role="note"{rama.atrybuty_podpowiedzi(OPIS_TYLKO_ODCZYT, "bottom")}>'
        f'{ikona("info-circle", 12, grubosc=2.2)}<span>Tylko do odczytu</span></span>'
        "</div></div>"
        f'<button type="button" class="cv-agent-close" data-agent-zamknij{rama.atrybuty_podpowiedzi("Zamknij panel (Esc)", "bottom")}>'
        f'{ikona("x", 14, grubosc=2.4)}<span>Zamknij</span></button></header>'
    )


def _szablon_js() -> str:
    """Inertny szablon dla `panel_agent_oferty.js` ze wspólnymi ikonami z `automat/ikony.py`."""
    return (
        '<template id="cv-agent-szablon">'
        f'<div data-agent-wzor="ai">{aw.awatar(False)}</div>'
        f'<div data-agent-wzor="user">{aw.awatar(True)}</div>'
        f'<span data-agent-wzor="dymek">{ikona("assistant-bubble", 20, grubosc=2.1)}</span>'
        f'<span data-agent-wzor="info">{ikona("info-circle", 12, grubosc=2.2)}</span>'
        f'<span data-agent-wzor="zamknij">{ikona("x", 14, grubosc=2.4)}</span>'
        "</template>"
    )


def okno(srodek: str = "", *, id_: str = "agent", id_tytulu: str = "cv-agent-tytul") -> str:
    return f'<dialog id="{id_}" class="cv-agent" aria-labelledby="{id_tytulu}">{srodek}</dialog>'


def elementy_ramy(
    zn: str, agent_aktywny: bool, *, otwarty: bool = False, ikona_przycisku: str = "plus"
) -> tuple[str, str]:
    """Przycisk „Asystent” w górnym pasku oraz okno katalogu i szablon ikon dla wspólnej ramy."""
    from automat import rama

    wylaczony = "" if agent_aktywny else " disabled"
    klasa = "cv-btn-outline cv-asystent-btn active" if otwarty else "cv-btn-outline cv-asystent-btn"
    rozwin = "true" if otwarty else "false"
    tip = "Widzi Twoją kolejkę „Do zrobienia”" if otwarty else "Otwórz panel Asystenta (tryb tylko do odczytu)"
    rozmiar, etykieta = (16, "+ Asystent") if ikona_przycisku == "message-circle-question" else (14 if ikona_przycisku == "plus" else 15, "Asystent")
    przycisk = (
        f'<button type="button" class="{klasa}" aria-haspopup="dialog" aria-controls="agent-katalog"'
        f' aria-expanded="{rozwin}" data-agent-katalog data-znacznik="{escape(zn, quote=True)}"'
        f'{rama.atrybuty_podpowiedzi(tip, "bottom")}{wylaczony}>'
        f'{ikona(ikona_przycisku, rozmiar)}<span>{etykieta}</span></button>'
    )
    okno_html = okno(id_="agent-katalog", id_tytulu="cv-agent-katalog-tytul") + _szablon_js()
    return przycisk, okno_html


def zawartosc_panelu(
    tytul,
    rozmowa,
    pytania,
    *,
    firma="",
    id_tytulu="cv-agent-tytul",
    pole="Wpisz pytanie…",
    zakres="oferta",
    oferta_id="",
    akcja_form="agent-oferty",
    limit_pytania=2000,
    liczba_ofert: int | None = None,
    przyklady: tuple[str, ...] = (),
) -> str:
    from automat import rama

    jest_oferta = zakres == "oferta"
    ma_oferte = bool(oferta_id) or jest_oferta
    tip_katalog = (
        f"Katalog {liczba_ofert} ofert i status automatu — kolejka, porównania i wstrzymane CV"
        if liczba_ofert
        else "Katalog ofert i status automatu — kolejka, porównania i wstrzymane CV"
    )
    if ma_oferte:
        etykieta_oferty = f"Ta oferta (#{oferta_id})" if oferta_id else "Ta oferta"
        opis_cz = [c for c in (f"#{oferta_id}" if oferta_id else "", firma, tytul) if c]
        tip_oferta = (
            f"Rozmowa o ofercie {' · '.join(opis_cz)} — wymagania, widełki i braki w CV"
            if opis_cz
            else "Rozmowa o bieżącej ofercie — wymagania, widełki i braki w CV"
        )
        zakladka_oferta = (
            f'<button type="button" class="cv-agent-tab" role="tab" data-agent-zakres="oferta"'
            f' aria-selected="{"true" if jest_oferta else "false"}"'
            f'{rama.atrybuty_podpowiedzi(tip_oferta, "bottom")}>'
            f'<span class="cv-agent-tab-dot" aria-hidden="true"></span><span>{escape(etykieta_oferty)}</span></button>'
        )
    else:
        zakladka_oferta = (
            '<button type="button" class="cv-agent-tab" role="tab" data-agent-zakres="oferta"'
            ' aria-selected="false" aria-disabled="true"'
            f'{rama.atrybuty_podpowiedzi("Otwórz konkretną ofertę, aby pytać o nią w tym trybie", "bottom")}>'
            '<span class="cv-agent-tab-dot" aria-hidden="true"></span><span>Ta oferta</span></button>'
        )
    zakladka_katalog = (
        f'<button type="button" class="cv-agent-tab" role="tab" data-agent-zakres="katalog"'
        f' aria-selected="{"false" if jest_oferta else "true"}"'
        f'{rama.atrybuty_podpowiedzi(tip_katalog, "bottom")}>'
        '<span class="cv-agent-tab-dot" aria-hidden="true"></span><span>Wszystkie oferty i automat</span></button>'
    )

    puste = not rozmowa
    tip_nowa = "Wątek jest już pusty" if puste else "Wyczyść ten wątek i zacznij nową rozmowę"
    tresc_logu = aw.dymki(rozmowa) if rozmowa else _puste_tlo(zakres, oferta_id, firma, przyklady)

    chipy = []
    for p in pytania:
        tekst_p, tip_p = p if isinstance(p, tuple) else (str(p), "Wyślij to szybkie pytanie")
        chipy.append(
            f'<button type="button" class="cv-agent-chip" data-agent-propozycja'
            f'{rama.atrybuty_podpowiedzi(tip_p, "top")}>{escape(tekst_p)}</button>'
        )
    propozycje_html = (
        '<div class="cv-agent-propozycje-wrap">'
        '<span class="cv-agent-prompts-label">Szybkie pytania</span>'
        f'<div class="cv-agent-propozycje">{"".join(chipy)}</div></div>'
        if chipy
        else ""
    )
    id_pola = f"{id_tytulu}-pole"
    return (
        '<div class="cv-agent-shell">'
        f"{_naglowek_html(id_tytulu)}"
        '<div class="cv-agent-scope">'
        '<div class="cv-agent-segmented" role="tablist" aria-label="Zakres rozmowy z Asystentem">'
        f"{zakladka_oferta}{zakladka_katalog}</div></div>"
        '<div class="cv-agent-thread-bar">'
        f'<span class="cv-agent-thread-status tabular">{_status_watku(len(rozmowa))}</span>'
        f'<button type="button" class="cv-agent-new-chat" data-agent-reset'
        f' aria-disabled="{"true" if puste else "false"}"{rama.atrybuty_podpowiedzi(tip_nowa, "bottom")}>'
        f'{ikona("rotate-ccw", 13, grubosc=2.2)}<span>Nowa rozmowa</span></button></div>'
        f'<div class="cv-agent-log" role="log" aria-live="polite" aria-label="Historia rozmowy z Asystentem">{tresc_logu}</div>'
        '<div class="cv-agent-footer">'
        f"{propozycje_html}"
        f'<form class="cv-agent-composer" method="post" action="{escape(akcja_form, quote=True)}" data-agent-pytanie>'
        f'<label for="{escape(id_pola, quote=True)}" class="sr-only">Wpisz pytanie do Asystenta</label>'
        f'<textarea id="{escape(id_pola, quote=True)}" class="cv-agent-textarea" name="pytanie" rows="1"'
        f' aria-label="Wpisz pytanie do Asystenta" placeholder="{escape(pole, quote=True)}" maxlength="{limit_pytania}"'
        f'{rama.atrybuty_podpowiedzi(OPIS_SKROTY, "top")} data-tooltip-hide-on-focus="true" required></textarea>'
        f'<button type="submit" class="cv-agent-send"{rama.atrybuty_podpowiedzi(OPIS_SKROTY, "top")}>'
        f'<span>Wyślij</span>{ikona("send", 14, grubosc=2.4)}</button></form>'
        "</div></div>"
    )
