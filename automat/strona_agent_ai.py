"""Sekcja „Czym zasilany jest automat” zakładki „Agent AI” w nowym wyglądzie (`docs/wyglad-2026-12/ustawienia.html`).

Karta wyboru to etykieta z ukrytym polem radio `model.dostawca` (zapis zwykłym „Zapisz”, bez JavaScriptu).
Opisy dostawców oraz podpowiedź przycisku „Sprawdź połączenie” siedzą w `data-tooltip` (bez widocznych podpisów).
"""

from __future__ import annotations

from html import escape

from automat import odswiez, rama, sekret, start_harmonogram
from automat import ustawienia_kontrolki as ctl
from automat import ustawienia_schemat as us
from automat.ikony import ikona
from automat.konfiguracja import modele_plik  # noqa: F401 — stawia katalog bramy na ścieżce importu
from automat.ustawienia_klucze_modele import DOSTAWCY_OPIS

POLE = "model.dostawca"
PRZYCISK = "sprawdz_polaczenie"
TYTUL = "Dostawca modeli AI"
OPIS = "Wybierz, kto odpowiada na pytania automatu, i kliknij „Zapisz”. Zmiana zadziała od następnego szukania."
PODPOWIEDZ = (
    "Sprawdza wybranego dostawcę bez zapisywania ustawień. Dla Konta ChatGPT sprawdza też odczyt przez MCP."
)
NA_SUCHO = "Panel działa w trybie na sucho: sprawdzanie połączenia jest wyłączone."
WYMAGA = {
    "program": "Wymaga programu claude zalogowanego na tym komputerze.",
    "klucz": "Wymaga wskazania klucza w polu „Skąd wziąć klucz API” niżej.",
    "codex": "Zaloguj się kodem w sekcji „Konto ChatGPT” niżej.",
}
KICKERY = {
    "program": "Abonament",
    "klucz": "API w chmurze",
    "codex": "Konto ChatGPT",
    "klucz_openai": "API w chmurze",
    "ollama": "Offline / Lokalnie",
}


def _program() -> tuple:
    """Czy program claude daje się znaleźć regułą bramy (zmienna CLAUDE_BIN, miejsce na serwerze, potem PATH)."""
    if start_harmonogram.katalog_claude():
        return True, "Program Claude jest dostępny na tym komputerze."
    return False, "Nie znalazłem programu Claude na tym komputerze."


def _klucz(wskazanie: str) -> tuple:
    """Czy wskazanie klucza z ustawień daje się odczytać; wartość klucza nie opuszcza tej funkcji."""
    if not wskazanie:
        return False, "Niegotowy: nie wskazano, skąd wziąć klucz."
    try:
        sekret.odczytaj(wskazanie)
    except Exception:  # noqa: BLE001  # komunikat błędu zawiera wskazanie, więc go nie pokazuję
        return False, "Niegotowy: klucza nie da się odczytać ze wskazanego miejsca."
    return True, "Gotowy: klucz daje się odczytać."


def gotowosc(wymaga: str, dane_m: dict, kon=None) -> tuple:
    """(gotowy, tekst) dla dostawcy o podanym wymaganiu, bez pytania modelu."""
    if wymaga == "program":
        return _program()
    if wymaga == "codex":
        try:
            import model_codex  # noqa: PLC0415 — moduł bramy, ładowany dopiero przy rysowaniu kafelka
        except Exception:  # noqa: BLE001
            return False, "Niegotowy: brak modułu dostawcy ChatGPT."
        return model_codex.gotowosc()
    if wymaga in ("klucz", "klucz_openai"):
        nazwa = "klucz_openai" if wymaga == "klucz_openai" else "klucz"
        return _klucz(str(us.pobierz(dane_m, ("model", nazwa)) or "").strip())
    if wymaga == "ollama":
        from automat import katalog_modeli
        gotowy = bool(katalog_modeli.KATALOG.pobierz(
            "ollama", us.pobierz(dane_m, ("model", "ollama_url")) or "", tylko_z_pamieci=True,
        ).opcje)
        return gotowy, "Połączenie z lokalnym serwerem Ollama."
    return False, "Gotowość pokaże dopiero „Sprawdź połączenie”."


def znaczek_gotowosci(gotowy: bool, tekst: str, opis: str = "") -> str:
    stan_klasa = "static-badge green ust-model-stan" if gotowy else "static-badge amber ust-model-stan"
    return (
        f'<span class="{stan_klasa}"{rama.atrybuty_podpowiedzi(opis) if opis else ""}>'
        '<span class="badge-dot" aria-hidden="true"></span>'
        f"<span>{escape(tekst)}</span></span>"
    )


def _kafelek(pozycja: tuple, zapisany: str, zaznaczony: str, dane_m: dict, kon=None, sprawdzam=False) -> str:
    dostawca, nazwa, zdanie, wymaga = pozycja[:4]
    if sprawdzam and wymaga in ("klucz", "klucz_openai"):
        gotowy, tekst = False, "Gotowość pokaże wynik sprawdzenia połączenia."
    else:
        gotowy, tekst = gotowosc(wymaga, dane_m, kon=kon)
    wybrany = dostawca == zapisany
    status = "Gotowy" if gotowy else "Wymaga klucza API" if wymaga in ("klucz", "klucz_openai") else "Niepołączony"
    pelny_opis = f"{zdanie} {WYMAGA.get(wymaga, '')}".strip()
    tip = rama.atrybuty_podpowiedzi(pelny_opis)
    kicker = KICKERY.get(wymaga, "Dostawca AI")
    return (
        f'<label class="ust-tile ust-tile-model choice-card" data-dostawca="{escape(dostawca, quote=True)}" '
        f'data-wybrany="{"tak" if wybrany else "nie"}" data-gotowy="{"tak" if gotowy else "nie"}"{tip}>'
        f'<input class="ust-sr-input" type="radio" name="{POLE}" value="{escape(dostawca, quote=True)}"'
        f'{" checked" if dostawca == zaznaczony else ""}>'
        '<div class="choice-card-top">'
        f'<span class="choice-kicker">{escape(kicker)}</span>'
        f'<span class="choice-check ust-tile-check" aria-hidden="true">{ikona("check", 13)}</span>'
        "</div>"
        f'<span class="choice-title"><span>{escape(nazwa)}</span>{rama.ikona_podpowiedzi()}</span>'
        '<div class="choice-footer">'
        f"{znaczek_gotowosci(gotowy, status, tekst)}"
        "</div></label>"
    )


def ponowienie_polaczenia():
    return (
        '<p class="alert alert-danger" role="alert">Sprawdzenie nie skończyło się w 90 s</p>'
        f'<button type="submit" class="cv-btn-outline cv-btn-sm" name="{PRZYCISK}" value="1">Sprawdź ponownie</button>'
    )


def oczekiwanie_na_polaczenie(identyfikator, limit, fragment):
    podmiana = ' data-podmien="ust-ai-wynik"' if fragment else ""
    odpytywanie = odswiez.atrybuty(f"fragment/polaczenie/{identyfikator}", 2)
    return (
        f'<div id="ust-ai-wynik"{podmiana}{odpytywanie} data-limit-polaczenia="{limit}">'
        '<p role="status">Sprawdzam połączenie…</p>'
        f'<template>{ponowienie_polaczenia()}</template></div>'
    )


def wynik_polaczenia(polaczenie) -> str:
    if polaczenie is None:
        return ""
    dobrze = polaczenie.stan == "dziala"
    klasa = "alert alert-success ust-ai-wynik" if dobrze else "alert alert-danger ust-ai-wynik"
    return (
        f'<div class="{klasa}" role="{"status" if dobrze else "alert"}">'
        f'{ikona("check" if dobrze else "alert-triangle", 18)}<span>{escape(polaczenie.zdanie)}</span></div>'
    )


def sekcja(
    klucz,
    dane_m: dict,
    wprowadzone: dict | None,
    blad: str,
    polaczenie="",
    aktywna: bool = True,
    kon=None,
    konfiguracja: str = "",
) -> str:
    """Sekcja kart wyboru dostawców oraz przycisk „Sprawdź połączenie”."""
    zapisany = str(us.obecna(klucz, dane_m) or klucz.domyslna)
    zaznaczony = (ctl.teksty(klucz, zapisany, wprowadzone) or [""])[-1] or klucz.domyslna
    nowe = ("api", "openai", "ollama")
    kafle = "".join(
        _kafelek(
            (p[0], "Anthropic (Claude)", *p[2:]) if p[0] == "api" else p,
            zapisany, zaznaczony, dane_m, kon=kon, sprawdzam=bool(polaczenie),
        ) for p in DOSTAWCY_OPIS if p[0] in nowe
    )
    pozostale = "".join(
        _kafelek(p, zapisany, zaznaczony, dane_m, kon=kon) for p in DOSTAWCY_OPIS if p[0] not in nowe
    )
    obcy = ""
    if zaznaczony and zaznaczony not in [p[0] for p in DOSTAWCY_OPIS]:
        obcy = (
            f'<label class="ust-obcy"><input type="radio" name="{POLE}" value="{escape(zaznaczony, quote=True)}" checked>'
            f"<span>„{escape(zaznaczony)}” (ustawione poza tym ekranem). Automat nie zna takiego dostawcy: "
            "wybierz jeden z kafelków i zapisz.</span></label>"
        )
    komunikat = f'<p class="blad ust-blad" role="alert">{escape(blad)}</p>' if blad else ""
    btn_tip = rama.atrybuty_podpowiedzi(PODPOWIEDZ if aktywna else NA_SUCHO)
    przycisk = (
        f'<button class="cv-btn-outline cv-btn-sm ust-sprawdz-btn" type="submit" name="{PRZYCISK}" value="1"'
        f"{btn_tip}{'' if aktywna else ' disabled'}>{ikona('refresh', 16)}<span>Sprawdź połączenie</span>"
        f"{rama.ikona_podpowiedzi()}</button>"
    )
    sprawdz_box = f'<div class="ust-sprawdz-box">{przycisk}</div>'
    wynik = polaczenie or '<div id="ust-ai-wynik"></div>'
    nazwa = next((p[1] for p in DOSTAWCY_OPIS if p[0] == zaznaczony), zaznaczony)
    if zaznaczony == "api":
        nazwa = "Anthropic (Claude)"
    abonament = f"Abonamenty · {nazwa}" if zaznaczony not in nowe else "Abonamenty"
    abonament_aktywny = any(p[0] == zaznaczony and p[0] not in nowe for p in DOSTAWCY_OPIS)
    h2_tip = rama.atrybuty_podpowiedzi(f"{OPIS} {klucz.opis}".strip(), kotwica=".ust-sec-h2")
    return (
        '<section class="ust-sec">'
        '<div class="cv-card ust-card">'
        '<div class="ust-card-head">'
        f'<h2 class="ust-sec-h2"{h2_tip}><span>{escape(TYTUL)}</span>{rama.ikona_podpowiedzi()}</h2>'
        "</div>"
        f'<div id="ust-ai-dostawcy" data-pole="{POLE}" role="radiogroup" aria-label="Wybierz dostawcę AI">'
        f'<div class="ust-grid-model choice-grid-3">{kafle}</div>'
        f'<details class="ust-ai-abonamenty"{" open" if abonament_aktywny else ""}><summary>{escape(abonament)}</summary>'
        f'<div class="ust-ai-abonamenty-karty">{pozostale}</div></details></div>'
        f'{obcy}{komunikat}<div class="conditional-block">'
        f'<span class="conditional-block-title">Połączenie dla: <span data-ust-ai-nazwa>{escape(nazwa)}</span></span>'
        f'<div class="ust-ai-polaczenie">{konfiguracja}{sprawdz_box}</div>{wynik}<!-- konto-chatgpt --></div></div></section>'
    )
