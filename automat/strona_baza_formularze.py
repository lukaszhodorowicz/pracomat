"""Zakładka „Dane do formularzy”, zapisująca wartości używane przez krok formularza."""

import datetime
import os
import re
from html import escape
from urllib.parse import urlsplit

from automat import baza_akcje as ba
from automat import baza_czytaj as bc
from automat import dane_formularzy as df
from automat import rama
from automat import strona_baza_czesci as cz
from automat import ustawienia_schemat as us
from automat import ustawienia_zapis as uz

ADRES = "baza/formularze"
GRUPY = (
    ("Dane kontaktowe", (
        ("imie_nazwisko", "Imię i nazwisko"), ("email", "Adres e-mail do zgłoszeń"),
        ("telefon", "Telefon"), ("lokalizacja", "Miasto i kraj"),
    )),
    ("Linki zawodowe", (
        ("linkedin", "Profil LinkedIn"), ("portfolio", "Strona z portfolio"),
        ("link", "Dodatkowy link (Dribbble / GitHub / Behance)"),
    )),
    ("Stałe deklaracje w formularzach", (
        ("tryb", "Preferowany tryb pracy"), ("umowa", "Forma współpracy"),
        ("pensja_b2b", "Oczekiwane widełki (B2B)"), ("pensja_uop", "Oczekiwane widełki (UoP)"),
        ("dostepnosc", "Okres wypowiedzenia / dostępność"),
        ("rodo", "Klauzula RODO do CV i formularzy"),
    )),
)
KONTAKT = {"email", "telefon", "linkedin"}
LINKI = {"linkedin", "portfolio", "link"}


def _imie(k: dict) -> str:
    return " ".join(str(k.get(p) or "") for p in ("imie", "nazwisko")).strip()


def _wartosci_kandydata(k: dict) -> dict[str, str]:
    sekcja = k.get(df.SEKCJA) or {}
    dane = {p: str(v or "") for p, v in sekcja.items()}
    for p in KONTAKT:
        if p in k:
            dane[p] = str(k.get(p) or "")
    imie = _imie(k)
    if imie or "imie" in k or "nazwisko" in k:
        dane["imie_nazwisko"] = imie
    return dane


def _wartosci(k: dict, pliki: list[dict] | None = None) -> dict[str, str]:
    dane = _wartosci_kandydata(k)
    z_bazy = df.z_bazy_kontaktu(pliki or [])
    wynik: dict[str, str] = {}
    for _, pola in GRUPY:
        for klucz, _ in pola:
            if klucz in dane:
                wynik[klucz] = dane[klucz]
            elif klucz in z_bazy:
                wynik[klucz] = z_bazy[klucz]
            elif klucz == "lokalizacja":
                wynik[klucz] = str(k.get("kraj") or "")
            else:
                wynik[klucz] = ""
    return wynik


def _ostatni_zapis(czas_ns: int) -> str:
    if not czas_ns:
        return "—"
    dt = datetime.datetime.fromtimestamp(czas_ns / 1e9).astimezone()
    return f"{cz.po_polsku(dt.date().isoformat())}, {dt:%H:%M}"


def _pole(klucz: str, tekst: str, dane: dict) -> str:
    wartosc = escape(dane.get(klucz, ""), quote=True)
    pelna = " full" if klucz in ("link", "dostepnosc", "rodo") else ""
    atrybuty = f'id="fd-{klucz}" name="{klucz}"'
    if klucz == "rodo":
        pole = f'<textarea class="field-textarea" {atrybuty} maxlength="1200">{wartosc}</textarea>'
    else:
        typ = "email" if klucz == "email" else "url" if klucz in LINKI else "text"
        wymagane = " required" if klucz in ("email", "imie_nazwisko") else ""
        pole = f'<input class="field-input" type="{typ}" {atrybuty} value="{wartosc}" maxlength="240"{wymagane}>'
    return (
        f'<div class="field-group{pelna}">'
        f'<label class="field-label" for="fd-{klucz}">{tekst}</label>{pole}</div>'
    )


def strona(w) -> str:
    plik = us.sciezki_plikow(w.kon)["K"]
    blad = ""
    try:
        kandydat, czas = us.wczytaj(plik)
    except us.BrakPliku:
        kandydat, czas = {}, 0
    except us.BladPliku as e:
        kandydat, czas, blad = {}, 0, str(e)
    pliki = cz.pliki(w)
    wartosci = _wartosci(kandydat, pliki)
    zapis = _ostatni_zapis(czas)
    wyl = " disabled" if blad or not w.aktywna else ""
    grupy = "".join(
        f'<section class="form-block"><h2 class="form-block-title">{nazwa}</h2><div class="form-grid-2">'
        + "".join(_pole(klucz, tekst, wartosci) for klucz, tekst in pola) + "</div></section>"
        for nazwa, pola in GRUPY
    )
    tip = rama.atrybuty_podpowiedzi("Automat używa tych wartości w rozpoznanych polach tekstowych. Pytania o brakujące deklaracje trafiają do rozstrzygnięcia.")
    ostrzezenie = f'<p role="alert">{escape(blad)}</p>' if blad else ""
    html = (
        f'<form class="tab-pane-pad cv-form-data" method="post" action="{ADRES}" data-bez-fragmentu="1">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<input type="hidden" name="czas" value="{czas}">'
        '<div class="pane-toolbar"><div class="pane-toolbar-info">'
        f'<div class="pane-toolbar-title" tabindex="0"{tip}>'
        f'<span>Stałe dane wpisywane w formularzach rekrutacyjnych</span>{rama.ikona_podpowiedzi()}</div></div>'
        f'<span class="form-data-date tabular">Ostatni zapis: <strong>{zapis}</strong></span></div>'
        f'{ostrzezenie}<div class="form-sections-stack">{grupy}</div>'
        '<div class="form-data-actions">'
        f'<button type="submit" class="cv-btn-primary"{wyl}>Zapisz dane do formularzy</button>'
        '</div></form>'
    )
    return cz.rama_moje_cv(w, "Dane do formularzy", ADRES, html, lista_plikow=pliki)


def _pliki_bazy(kon) -> list[dict]:
    try:
        return bc.czytaj(ba.dane_kandydata(kon))
    except bc.BladBazy:
        return []


def zapisz(kon, pola: dict) -> None:
    plik = us.sciezki_plikow(kon)["K"]
    try:
        oczekiwany_czas = int(pola.get("czas", ""))
    except ValueError as e:
        raise ba.Odmowa(400, "Nie można odczytać danych do formularzy.") from e
    istnial = True
    try:
        kandydat, czas = us.wczytaj(plik)
    except us.BrakPliku:
        kandydat, czas, istnial = {}, 0, False
    except us.BladPliku as e:
        raise ba.Odmowa(400, "Nie można odczytać danych do formularzy.") from e
    if oczekiwany_czas != czas:
        raise ba.Odmowa(409, "Dane zmieniły się od otwarcia formularza. Otwórz zakładkę ponownie.")
    przed = _wartosci_kandydata(kandydat)
    z_bazy = df.z_bazy_kontaktu(_pliki_bazy(kon))
    zmiany = {}
    for _, grupa in GRUPY:
        for klucz, etykieta in grupa:
            if klucz not in pola:
                raise ba.Odmowa(400, f"Brakuje pola „{etykieta}”.")
            tekst = pola[klucz].strip() if klucz == "rodo" else " ".join(pola[klucz].split())
            if len(tekst) > (1200 if klucz == "rodo" else 240):
                raise ba.Odmowa(400, f"Za długa wartość w polu „{etykieta}”.")
            if klucz in przed and tekst == przed[klucz]:
                continue
            if klucz not in przed and not tekst and klucz not in z_bazy and klucz not in ("imie_nazwisko", "email"):
                continue
            if klucz == "imie_nazwisko":
                imie, _, nazwisko = tekst.partition(" ")
                if not nazwisko:
                    raise ba.Odmowa(400, "Podaj imię i nazwisko.")
                zmiany.update({("imie",): imie, ("nazwisko",): nazwisko})
            else:
                if klucz == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", tekst):
                    raise ba.Odmowa(400, "Podaj poprawny adres e-mail.")
                if klucz in LINKI and tekst:
                    try:
                        url = urlsplit(tekst)
                        if url.scheme not in ("http", "https") or not url.hostname:
                            raise ValueError
                    except ValueError as e:
                        raise ba.Odmowa(400, f"Podaj adres HTTP lub HTTPS w polu „{etykieta}”.") from e
                sciezka = (klucz,) if klucz in KONTAKT else (df.SEKCJA, klucz)
                zmiany[sciezka] = tekst
    try:
        if not istnial:
            nowy = uz.zloz("", zmiany)
            plik.parent.mkdir(parents=True, exist_ok=True)
            try:
                fd = os.open(plik, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError as e:
                raise ba.Odmowa(409, "Dane zmieniły się od otwarcia formularza. Otwórz zakładkę ponownie.") from e
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(nowy)
        elif zmiany:
            uz.zapisz(plik, zmiany, czas, "K")
    except uz.KonfliktCzasu as e:
        raise ba.Odmowa(409, str(e)) from e
    except (uz.BladZapisu, OSError) as e:
        raise ba.Odmowa(400, str(e)) from e
