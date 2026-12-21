"""Strony kreatora pierwszego uruchomienia `/start` i `/start/<n>` (powitanie 0, kroki 1-4, 6, 7; krok 5 to ekran bazy faktów).

Kolejność kroków w pasku: dane, model (3), CV (5), „Czego szukasz” (2, rozmowa z asystentem `start_krok2`), narzędzia (4),
samodzielność (6), próba (7); numer kroku to adres, miejsce w pasku daje `start_stan.pozycja`.

Wspólne kontrolki z ustawieniami (`ustawienia_kontrolki`) ostylowane w `start.css` i wspólny zapis przez schemat
(`start_zapis`). `/start` wraca do ostatnio otwartego kroku (przed zaliczeniem sprawdzeń: do powitania). POST kroku
zapisuje go od razu i odsyła do następnego; zły formularz wraca z błędami przy polach, a „Wstecz” zachowuje wpisane
pola jako szkic. Krok 3 przepuszcza po udanej próbnej odpowiedzi modelu (`start_krok3`), krok 2 po zapisie ustawień
w rozmowie (przyciski i pole rozmowy wysyłają ten sam formularz), krok 4 można pominąć, krok 6
sam rejestruje usługę harmonogramu (`start_krok6`), krok 7 prowadzi od próby na sucho do pierwszego CV (`start_krok7`).
"""

from __future__ import annotations

import hmac
from html import escape

from automat import cv_plik
from automat import model_lokalny_panel as mlp
from automat import start_cykl as cykl
from automat import start_krok2 as k2
from automat import start_krok3 as k3
from automat import start_krok5 as k5
from automat import start_krok6 as k6
from automat import start_krok7 as k7
from automat import start_podpowiedzi as sp
from automat import start_powitanie as pow0
from automat import start_proba as proba
from automat import start_rozmowa as sr
from automat import start_stan as ss
from automat import start_usluga
from automat import start_widok as sw
from automat import start_zapis as sz
from automat import strona_baza_edycja as ed
from automat import ustawienia_kontrolki as ctl
from automat import ustawienia_schemat as us
from automat.start_widok import pasek  # noqa: F401 — publiczny interfejs kreatora
from automat.strona_ustawienia import Odp, _baner
from automat.strona_widok import Widok

PLIKI_KROKU = {1: ("K",), 3: ("M",), 4: ("A", "C", "O"), 6: ("A",)}
OPISY = {
    1: "Te dane trafiają do formularzy i do stopki listu motywacyjnego. Zostają na tym komputerze.",
    2: "Po tych nazwach szukam ofert i dopytuję o Twoje doświadczenie.",
    3: "Wybierz, czym płacisz za pracę modelu AI, i kliknij „Połącz”. Zmienisz to w każdej chwili w ustawieniach.",
    4: "Przeglądanie ofert odrzuca te, w których wymagane jest narzędzie, którego nie znasz. Zaznacz lub dopisz narzędzia, których brak u Ciebie nie ma być powodem odrzucenia. Ten krok możesz pominąć.",
    6: "Na początek wystarczy poziom 1: szukam i pokazuję oferty. Poziom 2 dopisuje CV, ale kosztuje (model AI).",
    7: "Najpierw sprawdzę na sucho, czy wszystko jest połączone. Potem ocenię kilka świeżych ofert i pokażę pierwszy procent.",
}
PODPOWIEDZI_NARZEDZI = (
    "Salesforce", "HubSpot", "Power BI", "Tableau", "Jira", "Figma", "Python", "SQL", "Looker",
)
OPIS_KRYTERIOW = "Zaawansowane kryteria ofert (filtry, progi, wzorce) mają dobre wartości na start. Zmienisz je tutaj albo później w Ustawieniach."


def _krok1(w, wprowadzone, bledy: dict, _zap=None) -> str:
    dane, _, _ = sz.wczytaj(w.kon, "K")
    pola = "".join(
        sp.pole_z_tooltipem(ctl.pole(k, us.obecna(k, dane.get("K", {})), wprowadzone, bledy.get(k.nazwa, "")))
        for k in sz.klucze(1)
    )
    return f'<div class="cv-card"><div class="ust-grid-kontakt">{pola}</div></div>'


def _krok2(w, _wprowadzone, _bledy: dict, _zap=None) -> str:
    return k2.render(w)


def _krok3(w, wprowadzone, bledy: dict, _zap=None) -> str:
    return k3.render(w, wprowadzone, bledy)


def _krok4(w, wprowadzone, bledy: dict, zap=None) -> str:
    """Lista narzędzi; setki pól zaawansowanych kryteriów ładują się dopiero po `?kryteria=1` (strona kroku ma być lekka)."""
    z_kryteriami = (zap or {}).get("kryteria") == ["1"] or any(k.nazwa in bledy for k in sz.kryteria_ofert())
    dane, _, _ = sz.wczytaj(w.kon, *(PLIKI_KROKU[4] if z_kryteriami else ("O",)))
    k_narz = sz.klucze(4)[0]
    chipy = sp.pole_z_tooltipem(
        ctl.chipy_lista(
            k_narz, us.obecna(k_narz, dane.get("O", {})), wprowadzone, bledy.get(k_narz.nazwa, ""), podpowiedzi=PODPOWIEDZI_NARZEDZI
        )
    )
    if not z_kryteriami:
        kryteria = (
            f'<p class="meta-note m-0 kr-kryteria-link">{escape(OPIS_KRYTERIOW)} '
            '<a href="start/4?kryteria=1">Pokaż kryteria ofert</a></p>'
        )
        return f'<div class="cv-card">{chipy}{kryteria}</div>'
    grupy = {}
    for k in sz.kryteria_ofert():
        if k.plik in dane:
            grupy.setdefault(k.sekcja, []).append(
                sp.pole_z_tooltipem(ctl.pole(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, "")))
            )
    sekcje = "".join(
        f'<details><summary>{escape(nazwa)}</summary><div class="ust-grid-kontakt">{"".join(pola)}</div></details>'
        for nazwa, pola in grupy.items()
    )
    return f'<div class="cv-card">{chipy}<details open><summary>Kryteria ofert</summary>{sekcje}</details></div>'


def _krok6(w, wprowadzone, bledy: dict, _zap=None) -> str:
    return k6.render(w, wprowadzone, bledy)


RENDER = {1: _krok1, 2: _krok2, 3: _krok3, 4: _krok4, 6: _krok6}


def _czasy_plikow(kon, n: int) -> str:
    """Ukryte pola z czasami plików kroku w chwili pokazania formularza: zapis odmówi, gdy plik zmienił się w międzyczasie."""
    pliki, pola = us.sciezki_plikow(kon), []
    for litera in PLIKI_KROKU.get(n, ()):
        try:
            czas = us.wczytaj(pliki[litera])[1]
        except us.BladPliku:
            continue
        pola.append(f'<input type="hidden" name="mt.{litera}" value="{czas}">')
    return "".join(pola)


def _formularz(w: Widok, n: int, wprowadzone=None, bledy: dict | None = None, zap=None) -> str:
    bledy = bledy or {}
    if n == 7:
        gotowe = 7 in ss.zrobione(w.kon) and not k7.trwa(w.kon)
        odsw = sw.odswiezanie(k7.ADRES_FRAGMENTU, k7.CO_S) if k7.trwa(w.kon) else ""
        return (
            f'<div class="cv-card"><div id="kr-k7-cialo"{odsw}>{k7.formularz(w)}</div></div>'
            + sw.stopka(7, z_submit=False, gotowe=gotowe)
        )
    if wprowadzone is None:
        wprowadzone = ss.szkic(w.kon, n)  # pola zachowane przy „Wstecz”
    pola = RENDER[n](w, wprowadzone, bledy, zap)
    ukryte = f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">' + _czasy_plikow(w.kon, n)
    ukryte += sw.DOMYSLNY_PRZYCISK  # Enter w polu zapisuje krok, a nie „Wstecz” ani „Połącz”
    return (
        f'<form method="post" action="start/{n}" class="kr-form" novalidate>'
        f"{ukryte}{pola}{sw.stopka(n, z_bledem=bool(bledy), pomin=n == 4, dalej_wylaczone=n == 2 and not sr.zapisano(w.kon))}</form>"
    )


def krok(w: Widok, n: int, wprowadzone=None, bledy: dict | None = None, baner=None, zap=None) -> str:
    """Pełna strona kroku `n` (1-4, 6, 7); `bledy` i `wprowadzone` pochodzą z odrzuconego formularza."""
    tytul = next(t for k, t, _ in ss.KROKI if k == n)
    ogolny = (bledy or {}).get("")
    if bledy:
        baner = ("blad", ogolny or "Nic nie zapisałem. Popraw zaznaczone pola.")
    scena = (
        '<section class="step-stage">'
        + sw.naglowek_kroku(n, OPISY[n])
        + _baner(baner, tabler=True)
        + _formularz(w, n, wprowadzone, bledy, zap)
        + (mlp.sekcja(w, "start/3") if n == 3 else "")
        + "</section>"
    )
    return sw.zloz_strone(
        w, f"Pierwsze uruchomienie: {tytul}", sw.pasek(n, ss.zrobione(w.kon), z_bledem=bool(bledy)) + scena,
    )


def powitanie(w: Widok, baner=None) -> str:
    """Strona powitalna `/start/0`: lista sprawdzeń instalacji przed paskiem siedmiu kroków."""
    scena = (
        '<section class="step-stage">'
        + sw.naglowek_kroku(0, pow0.OPIS)
        + _baner(baner, tabler=True)
        + pow0.karta(w)
        + "</section>"
    )
    return sw.zloz_strone(w, "Pierwsze uruchomienie: sprawdzenie instalacji", scena)


def _plik_z_bledem(w: Widok, n: int, e: Exception) -> str:
    """Strona kroku, gdy któryś plik ustawień ma błąd składni: komunikat zamiast zerwanego połączenia."""
    tytul = next(t for k, t, _ in ss.KROKI if k == n)
    komunikat = f"Plik z ustawieniami tego kroku ma błąd i nie mogę go pokazać: {e}. Popraw go albo usuń i uruchom instalację jeszcze raz."
    scena = (
        '<section class="step-stage">'
        + sw.naglowek_kroku(n, OPISY[n])
        + '<div class="cv-card">'
        + _baner(("blad", komunikat), tabler=True)
        + "</div>"
        + sw.stopka(n, z_submit=False, z_bledem=True)
        + "</section>"
    )
    return sw.zloz_strone(
        w, f"Pierwsze uruchomienie: {tytul}", sw.pasek(n, ss.zrobione(w.kon), z_bledem=True) + scena
    )


def strona(w: Widok, n: int | None, zapytanie: dict | None = None) -> str | None:
    """HTML `/start` (n=None: krok powrotu) albo `/start/<n>`; None, gdy takiego kroku nie ma."""
    if n is None:
        n = ss.krok_powrotu(w.kon)
    if n == ss.POWITANIE:
        return powitanie(w)
    if n == 5:
        return ed.strona_kroku5(w, zapytanie or {})
    if n not in OPISY:
        return None
    if w.aktywna:
        ss.zapamietaj_krok(w.kon, n)
    try:
        return krok(w, n, zap=zapytanie)
    except us.BladPliku as e:
        return _plik_z_bledem(w, n, e)


def fragment(w: Widok, seg: list) -> dict | None:
    """JSON dla `fragment/start/<n>`: żywa część kroku 0 (sprawdzenia), 2 (rozmowa), 3 (połączenie) i 7 (próba, mini-cykl)."""
    zrodla = {"0": pow0.fragment, "2": k2.fragment, "3": k3.fragment, "7": k7.fragment}
    return zrodla[seg[0]](w) if len(seg) == 1 and seg[0] in zrodla else None


def _odp_bledu(w: Widok, n: int, pola: dict, bledy: dict) -> Odp:
    try:
        return Odp(400, krok(w, n, pola, bledy), True)
    except us.BladPliku as e:
        return Odp(400, _plik_z_bledem(w, n, e), True)


def _tu(w: Widok, adres) -> Odp:
    return Odp(303, location=f"/{w.token}/start/{adres}")


def _post_powitania(w: Widok, pola: dict) -> Odp:
    if "napraw" in pola:
        blad = pow0.napraw(w, pola["napraw"][-1])
        return Odp(409, powitanie(w, ("blad", blad)), True) if blad else _tu(w, 0)
    if not pow0.zalicz(w):
        return Odp(409, powitanie(w, ("blad", "Najpierw napraw pozycje, które nie są zielone.")), True)
    return _tu(w, 1)


def _post_pliku(w: Widok, pola: dict) -> Odp:
    try:
        tekst, nazwa = k5.tekst_z_formularza(pola)
    except cv_plik.BladPliku as e:
        return Odp(400, ed.strona_wklej(w, "start/5", kreator=True, blad=str(e)), True)
    return Odp(200, ed.strona_wklej(w, "start/5", kreator=True, tekst=tekst, z_pliku=nazwa or "CV"), True)


def _post_kroku(w: Widok, n: int, pola: dict) -> Odp:
    kon = w.kon
    if "wstecz" in pola:  # wpisane pola zostają jako szkic; nic nie waliduję i niczego nie gubię
        if n != 2:  # rozmowa kroku 2 jest zapisana w swoim pliku
            ss.zapisz_szkic(kon, n, pola)
        return _tu(w, ss.poprzedni(n))
    if n == 2:  # ruch w rozmowie wraca na jej koniec; „Dalej” tylko po zapisie ustawień
        blad, adres = k2.post(w, pola)
        return Odp(409, krok(w, 2, baner=("blad", blad)), True) if blad else _tu(w, adres)
    if n == 3 and "polacz" in pola:
        bledy = k3.polacz(w, pola)
        return _odp_bledu(w, 3, pola, bledy) if bledy else _tu(w, 3)
    if n == 4 and "pomin" in pola:
        ss.oznacz(kon, 4)
        return _tu(w, ss.nastepny(4))
    usluga = (pola.get(k6.POLE) or [""])[-1] if n == 6 else ""
    if usluga == "wlacz":
        pola = {**pola, **start_usluga.RYTM_CO_GODZINE}
    bledy = (k3.blad_dalej(kon, pola) if n == 3 else {}) or sz.zapisz(kon, n, pola)
    if not bledy and usluga and (blad := k6.obsluz(kon, usluga)):
        bledy = {"": blad, k6.POLE: blad}
    if bledy:
        return _odp_bledu(w, n, pola, bledy)
    ss.zapisz_szkic(kon, n, None)
    if usluga:
        return _tu(w, 6)
    ss.oznacz(kon, n)
    ss.zapamietaj_krok(kon, ss.nastepny(n))
    return _tu(w, ss.nastepny(n))



def obsluz_post(w: Widok, seg: list, pola: dict) -> Odp:
    """POST `/start/<n>`: `pola` to {nazwa: [wartości]}; zapis kroku, naprawa, połączenie, plik CV, próba albo cykl."""
    bieg = seg in (["7", "cykl"], ["7", "mini"])
    znane = bieg or seg in (["0"], ["5", "plik"]) or (len(seg) == 1 and seg[0].isdigit() and int(seg[0]) in OPISY)
    if not znane:
        return Odp(404, "nie ma takiej strony")
    if not hmac.compare_digest(str((pola.get("znacznik") or [""])[-1]), w.zn):
        return Odp(403, "zły znacznik formularza")
    if (bieg or seg == ["7"]) and 2 not in ss.zrobione(w.kon):  # bez fraz z rozmowy nie ma czego szukać
        return Odp(409, krok(w, 7, baner=("blad", k2.BEZ_SZUKANIA)), True)
    if bieg:
        if proba.trwa(w.kon) or not cykl.uruchom(w.kon, mini=seg[1] == "mini"):
            return Odp(409, "próba albo cykl już trwa")
        return _tu(w, 7)
    if seg == ["0"]:
        return _post_powitania(w, pola)
    if seg == ["5", "plik"]:
        return _post_pliku(w, pola)
    n = int(seg[0])
    if n == 7:
        if not proba.uruchom(w.kon, lambda: ss.oznacz(w.kon, 7)):
            return Odp(409, "próba już trwa")
        return _tu(w, 7)
    return _post_kroku(w, n, pola)
