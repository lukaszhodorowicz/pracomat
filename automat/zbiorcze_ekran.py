"""Karty ekranu `/baza/pytania` w nowym wyglądzie (wzór: `docs/wyglad-2026-12/zbiorcze-uzupelnianie.html`).

Moduł składa HTML bieżącego pytania z kolejki (`zbiorcze_kolejka`): formularz odpowiedzi z oferty (tekst albo opcje),
propozycję „Tak to zapiszę” do zatwierdzenia i zbiorcze pytanie z ocen (Tak/Nie). Nie zna tras ani zapisu: nazwy pól
i akcji formularzy są te same co w `strona_baza_pytania.obsluz`. Opisy opcji i przycisków siedzą w `data-tooltip`,
a „Tak to zapiszę” dla wyboru opcji pokazuje CSS (`:has(input:checked)`), więc ekran nie używa skryptów.
"""

from __future__ import annotations

import re
from html import escape

from automat import baza_pytania as bq
from automat import zbiorcze_czesci as zc
from automat import zbiorcze_lista as zl
from automat.ikony import ikona
from automat.zbiorcze_kolejka import BAZA, BLOKUJE, WSZYSTKIE

ADRES = "baza/pytania"
ETYKIETY = {
    BLOKUJE: ("Wstrzymuje CV", "blocking", "Bez tej odpowiedzi nie dokończę CV do tej oferty."),
    BAZA: ("Dla bazy faktów", "facts", "Odpowiedź trafi do faktów, z których piszę każde CV."),
}
ETYKIETY_OFERT = {
    BLOKUJE: "Jedna odpowiedź odblokuje te oferty",
    BAZA: "Ta odpowiedź uzupełni kontekst dla tych ofert",
}
CELE = {BLOKUJE: "Trafi do działu: Dane do formularzy", BAZA: "Trafi do działu: Baza faktów"}
PODPOWIEDZ_WYBORU = "Kliknij jedną z opcji powyżej, aby zobaczyć gotową deklarację, która trafi do Twoich formularzy."
STOPKA_PROPOZYCJI = (
    "Wpis trafi do bazy w „Moje CV” dopiero po kliknięciu „Zapisz w mojej bazie”. "
    "Zawsze możesz go potem cofnąć lub poprawić."
)
ZNACZNIKI = {
    "⛔": "Zapiszę to jako rzecz, której nie wolno pisać.",
    "⚠": "Zapiszę to z ograniczeniem, żeby dokumenty nie brzmiały mocniej niż Ty.",
}
OPCJE_OCENY = (
    ("tak", "Tak", "Dopiszę do Twojej bazy faktów to, co wpiszesz w szczegółach."),
    ("nie", "Nie", "Zapiszę, że tego nie robiłeś, i nie będę tego sugerować w dokumentach."),
)
PODGLAD_OCENY = {
    "tak": "Dopiszę do Twojej bazy faktów to, co wpiszesz w szczegółach.",
    "nie": "Zapiszę jako rzecz, której nie wolno sugerować w dokumentach.",
}


def ukryte(zn: str, filtr: str = WSZYSTKIE, **pola) -> str:
    """Ukryte pola formularza: znacznik, wskazane pola i (poza filtrem „wszystkie”) bieżący filtr kolejki."""
    wszystkie = {"znacznik": zn, **pola}
    if filtr and filtr != WSZYSTKIE:
        wszystkie["filtr"] = filtr
    return "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(v), quote=True)}">' for n, v in wszystkie.items()
    )


def _naglowek(poz: dict, nr: int, razem: int, ludzki) -> str:
    etykieta, klasa, opis = ETYKIETY[poz["rodzaj"]]
    kontekst = ludzki((poz.get("g") or {}).get("kontekst") or "")
    skutek = (
        "Bez tej odpowiedzi nie dokończę CV do powiązanych ofert."
        if poz["rodzaj"] == BLOKUJE else
        "Jedna odpowiedź uzupełni bazę faktów i da mi kontekst przy przygotowaniu CV do powiązanych ofert."
    )
    wyjasnienie = f'<p class="q-why">{escape(" ".join(filter(None, (skutek, kontekst))))}</p>'
    return (
        '<div class="q-meta-row"><div class="q-badges-left">'
        f'{zc.plakietka(klasa, etykieta, opis)}'
        f'{zc.plakietka("impact tabular", f"Dotyczy {zl.oferty_slowami(len(poz["oferty"]))}")}</div>'
        f'<span class="q-counter tabular">Pytanie {nr} z {razem} w kolejce</span></div>'
        f'<div class="q-header-block"><h2 class="q-title">{escape(ludzki(poz["pytanie"]))}</h2>{wyjasnienie}</div>'
        + zl.lista_ofert(poz["oferty"], f"{ETYKIETY_OFERT[poz['rodzaj']]} ({len(poz['oferty'])}):")
    )


def _podpowiedz_tekstowa(p: dict) -> tuple[str, str]:
    pytanie = p["pytanie"]
    if re.search(r"\b(?:wideo|video|tutorial\w*|portfolio|link\w*)\b", pytanie, re.IGNORECASE):
        return (
            "Podaj przykłady, o które pyta pracodawca",
            "Dodaj link i opisz swój wkład. Przykład: „Nagrałem i zmontowałem tutorial [link do filmu].”",
        )
    if bq.o_doswiadczenie(p) or re.search(r"\b(?:KYC|3DS|experience)\b", pytanie, re.IGNORECASE):
        przyklad = (
            "Projektowałem ekrany autoryzacji 3DS w PayFlow (spadek porzuceń o 14%), "
            "ale bez pełnego KYC przy otwieraniu konta."
            if re.search(r"\b(?:KYC|3DS)\b", pytanie, re.IGNORECASE) else
            "Prowadziłem warsztaty z zespołem, a wdrożeniem zajmował się ktoś inny."
        )
        return (
            "Opisz krótko swoją praktykę w tym obszarze",
            f"Napisz konkretnie, co robiłeś i czego temat nie obejmował. Przykład: „{przyklad}”",
        )
    if re.search(r"\b(?:zacząć|rozpoczęci\w* pracy|start date|notice period)\b", pytanie, re.IGNORECASE):
        return (
            "Podaj możliwy termin rozpoczęcia pracy",
            "Podaj datę albo czas potrzebny na zmianę pracy. Przykład: „Mogę zacząć miesiąc po podpisaniu umowy.”",
        )
    return (
        "Wpisz krótką odpowiedź na pytanie",
        "Podaj konkretną informację w formacie wymaganym w pytaniu. "
        "Przykład odpowiedzi o warunkach współpracy: „Mogę pracować w biurze dwa dni w tygodniu.”",
    )


def _pole_oferty(poz: dict, wl: str, blad: str = "") -> tuple[str, str]:
    """(pole odpowiedzi, „Tak to zapiszę”): kafelki opcji albo pole tekstu."""
    p = poz["p"]
    opcje, wybrana = p.get("opcje") or [], p.get("odpowiedz", "")
    cel = CELE[poz["rodzaj"]]
    if opcje:
        kafelki = "".join(
            zc.opcja("odpowiedz", o, o, zaznaczona=wybrana == o, wyl=wl) for o in opcje
        )
        return (
            zc.grupa_opcji(kafelki, rola="radiogroup"),
            zc.podglad_opcji(cel, [f"Zapiszę odpowiedź: {o}." for o in opcje], PODPOWIEDZ_WYBORU),
        )
    etykieta, wskazowka = _podpowiedz_tekstowa(p)
    pole = zc.pole_tekstowe("odpowiedz-pole", "odpowiedz", etykieta, wskazowka, wybrana, bq.MAKS_ODPOWIEDZ, wl, blad)
    stopka = (
        "Odpowiedź zapiszę przy tej ofercie po kliknięciu zapisu."
        if poz["rodzaj"] == BLOKUJE else "Przed zapisem w „Moje CV” pokażę Ci wpis do zatwierdzenia."
    )
    return pole, zc.podglad_tekstu(cel, wybrana, stopka)


def formularz_oferty(zn: str, poz: dict, aktywna: bool, filtr: str, stale: bool, blad: str) -> str:
    """Formularz odpowiedzi na pytanie z oferty (stan „nowe”): pole, „Tak to zapiszę” i przyciski akcji."""
    wl = "" if aktywna else " disabled"
    o, p = poz["oferta"], poz["p"]
    pole, podglad = _pole_oferty(poz, wl, blad)
    przelacznik = (
        zc.przelacznik("stala", "Odpowiadaj tak zawsze", wl, "Zapamiętam tę odpowiedź na przyszłość.")
        if p["rodzaj"] == "blokuje" and stale
        else ""
    )
    glowne = zc.przycisk(
        "odpowiedz", "Zapisz i przejdź dalej", "cv-btn-primary", "", wl, strzalka=True, dodatki=' data-zaczynam="Czytam odpowiedź…"'
    )
    if poz["rodzaj"] == BAZA and blad:
        glowne += zc.przycisk(
            "recznie", "Zapisz moje słowa", "cv-btn-outline", "pencil", wl,
            opis="Zapiszę dokładnie to, co wpisałeś, bez poprawiania przez asystenta.",
        )
    glowne += zc.przycisk(
        "pomin", "Pomiń na później", "cv-btn-outline", "", wl,
        opis="Zostawiam to pytanie bez odpowiedzi i przechodzę do następnego.",
    )
    brak = (
        zc.przycisk(
            "brak", "Nie mam takiego doświadczenia", "btn-exclude", "", wl,
            opis=(
                "Zapiszę ten temat jako granicę w bazie faktów."
                if bq.o_doswiadczenie(p) else "Zapiszę odpowiedź „Nie mam” przy tej ofercie."
            ),
        )
        if not p.get("opcje")
        else ""
    )
    return (
        f'<form method="post" action="{ADRES}" class="pytanie-form">'
        f'{ukryte(zn, filtr, tab=o["tab"], wiersz=o["wiersz"], id=p["id"])}'
        f'{pole}{przelacznik}{zc.alarm(blad)}{podglad}{zc.pasek_akcji(glowne, brak)}</form>'
    )


def _tresc_propozycji(prop: dict) -> str:
    notatki = "".join(
        f'<p class="zb-uwaga">{escape(t)}</p>' for t in (ZNACZNIKI.get(prop.get("znacznik", "")),) if t
    )
    if prop.get("uwaga"):
        notatki += (
            f'<div class="zb-ostrzezenie">{ikona("info-circle", 16)}<span>{escape(prop["uwaga"])}</span></div>'
        )
    return zc.tresc_propozycji(prop) + notatki


def formularz_propozycji(zn: str, poz: dict, aktywna: bool, filtr: str, blad: str) -> str:
    """Propozycja zapisu od asystenta: „Tak to zapiszę” z treścią wpisu i przyciski zatwierdzenia albo poprawy."""
    wl = "" if aktywna else " disabled"
    o, p = poz["oferta"], poz["p"]
    glowne = zc.przycisk("zapisz", "Zapisz w mojej bazie", "cv-btn-primary", "check", wl) + zc.przycisk(
        "odrzuc", "Poprawię odpowiedź", "cv-btn-outline", "pencil", wl
    )
    box = zc.podglad(CELE[poz["rodzaj"]], "", False, STOPKA_PROPOZYCJI, _tresc_propozycji(p["propozycja"]))
    return (
        f'<form method="post" action="{ADRES}" class="pytanie-form">'
        f'{ukryte(zn, filtr, tab=o["tab"], wiersz=o["wiersz"], id=p["id"])}'
        f"{zc.alarm(blad)}{box}{zc.pasek_akcji(glowne)}</form>"
    )


def formularz_grupy(zn: str, poz: dict, aktywna: bool, filtr: str, blad: str) -> str:
    """Zbiorcze pytanie z ocen: kafelki Tak/Nie, szczegóły dla „Tak” i „Tak to zapiszę” dla zaznaczonej opcji."""
    wl = "" if aktywna else " disabled"
    klucz = poz["g"]["klucz"]
    kafelki = "".join(zc.opcja("odpowiedz", dz, et, opis=op, wyl=wl) for dz, et, op in OPCJE_OCENY)
    szczegoly = (
        '<input type="text" class="answer-input" name="szczegoly" data-roz-tak-pole="1" '
        f'placeholder="Tak: wpisz szczegóły (np. narzędzia, skala, projekty)…" aria-label="Szczegóły"{wl}>'
    )
    glowne = zc.przycisk("rozstrzygnij_ocena", "Zapisz i przejdź dalej", "cv-btn-primary", "", wl, strzalka=True) + zc.przycisk(
        "pomin_ocena", "Pomiń na później", "cv-btn-outline", "", wl,
        opis="Zostawiam to pytanie bez odpowiedzi i przechodzę do następnego.",
    )
    podglad = zc.podglad_opcji(CELE[BAZA], [PODGLAD_OCENY[dz] for dz, _, _ in OPCJE_OCENY], "Kliknij jedną z opcji powyżej, aby zobaczyć, co zapiszę.")
    return (
        f'<form method="post" action="{ADRES}" class="cv-ocena-form" data-roz-ocena-item="{escape(klucz, quote=True)}">'
        f'{ukryte(zn, filtr, klucz=klucz)}{zc.grupa_opcji(kafelki, rola="radiogroup")}{szczegoly}'
        f"{zc.alarm(blad)}{podglad}{zc.pasek_akcji(glowne)}</form>"
    )


def karta_pytania(
    zn: str, poz: dict, nr: int, razem: int, aktywna: bool, filtr: str, stale: bool, blad: str, ludzki
) -> str:
    """Karta bieżącego pytania: plakietki, treść, oferty, na które wpływa, i formularz zależny od stanu pytania."""
    if poz["zrodlo"] == "ocena":
        formularz = formularz_grupy(zn, poz, aktywna, filtr, blad)
    elif poz["stan"] == "propozycja":
        formularz = formularz_propozycji(zn, poz, aktywna, filtr, blad)
    else:
        formularz = formularz_oferty(zn, poz, aktywna, filtr, stale, blad)
    return (
        '<article class="cv-card active-question-card" aria-label="Bieżące pytanie">'
        f"{_naglowek(poz, nr, razem, ludzki)}{formularz}</article>"
    )
