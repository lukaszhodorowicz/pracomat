"""Widok „Dziś” na `/oferty?dzien=dzis`: oferty znalezione dziś we wszystkich grupach, także pominięte, z powodem.

Przełącznik „Wszystkie / Dziś” (zwykłe linki, bez JavaScriptu) leży pod nagłówkiem obu widoków, przy „Dziś” z liczbą.
Dzień znalezienia to `pobrano` oferty z ostatniego biegu, a gdy go brak (aplikacja z własnym stanem spoza ostatniego
biegu), czas założenia aplikacji; obie daty liczone w strefie Europe/Warsaw. „Dziś” to `Widok.dzis_warszawa`,
bo `Widok.dzis` to data systemu (na serwerze w UTC rozjeżdża się z Warszawą po północy).
"""

from __future__ import annotations

import datetime

from automat import strona_oferty as so
from automat import strona_szablon as sz
from automat.strona_cykl import STREFA
from automat.strona_widok import (
    STANY_CZEKA,
    STANY_W_PRACY,
    STANY_W_WYSYLCE,
    STANY_WYSLANE,
    Widok,
)

LISTY_BIEGU = ("kolejka", "pominiete", "do_potwierdzenia")


def dzien_znalezienia(czas) -> str:
    """RRRR-MM-DD w Europe/Warsaw z czasu ISO (z `Z`, z przesunięciem albo bez); pusty tekst, gdy zapis jest zepsuty."""
    try:
        t = datetime.datetime.fromisoformat(str(czas))
    except ValueError:
        return ""
    if STREFA is not None and t.tzinfo is not None:
        t = t.astimezone(STREFA)
    return t.date().isoformat()


def _pobrano_z_biegu(w: Widok) -> dict:
    """{(tab, numer): czas pobrania} ze wszystkich list ostatniego biegu."""
    wynik = so.wynik_biegu(w)
    return {
        (o["tab"], o["id"]): o["pobrano"]
        for klucz in LISTY_BIEGU
        for o in wynik[klucz]
        if o.get("pobrano")
    }


def dzisiejsze(w: Widok) -> dict:
    """Oferty znalezione dziś, po grupach: aplikacje z potoku (czekaja, w_pracy, w_wysylce, wyslane) i oferty
    z ostatniego biegu bez własnego stanu (nowe, do_potwierdzenia, pominiete)."""
    dzis = w.dzis_warszawa.isoformat()
    pobrano = _pobrano_z_biegu(w)

    def aplikacje(stany: tuple) -> list:
        return [
            a
            for a in w.aplikacje(stany)
            if dzien_znalezienia(pobrano.get((a["tab"], a["wiersz"])) or a["utworzono"])
            == dzis
        ]

    def z_biegu(klucz: str) -> list:
        return [
            o
            for o in so.kolejka_wolna(w, klucz)
            if dzien_znalezienia(o.get("pobrano")) == dzis
        ]

    return {
        "czekaja": aplikacje(STANY_CZEKA),
        "nowe": z_biegu("kolejka"),
        "w_pracy": aplikacje(STANY_W_PRACY),
        "w_wysylce": aplikacje(STANY_W_WYSYLCE),
        "do_potwierdzenia": z_biegu("do_potwierdzenia"),
        "wyslane": aplikacje(STANY_WYSLANE),
        "pominiete": z_biegu("pominiete"),
    }


def ile_dzisiaj(oferty: dict) -> int:
    return sum(len(lista) for lista in oferty.values())


def przelacznik(aktywny: str, ile: int) -> str:
    """Dwa linki: wszystkie oferty i tylko dzisiejsze (z liczbą)."""
    linki = (
        ("", "oferty", "Wszystkie"),
        ("dzis", "oferty?dzien=dzis", f"Dziś <b>{ile}</b>"),
    )
    return (
        '<div class="tabs">'
        + "".join(
            f'<a class="{"tab on" if klucz == aktywny else "tab"}" href="{adres}">{napis}</a>'
            for klucz, adres, napis in linki
        )
        + "</div>"
    )


def _sekcja_aplikacji(w: Widok, ik: str, tytul: str, opis: str, lista: list) -> str:
    if not lista:
        return ""
    return sz.sekcja(
        ik,
        tytul,
        len(lista),
        opis,
        "".join(so.karta_aplikacji(w, a, tytul != "Wysłane") for a in lista),
    )


def _pominiete(w: Widok, lista: list) -> str:
    """Pominięte dziś oferty jedna pod drugą, każda z powodem w jednym zdaniu i z „napisz mimo to”."""
    if not lista:
        return ""
    wiersze = "".join(so._wiersz_pominietej(w, o, "Powód: ") for o in lista)
    return sz.sekcja(
        "ban",
        "Nie pasowały",
        len(lista),
        "Dzisiejsze oferty, które pominąłem, z powodem przy każdej.",
        f'<div class="skip-list">{wiersze}</div>',
    )


def strona_dzis(w: Widok) -> str:
    oferty = dzisiejsze(w)
    ile = ile_dzisiaj(oferty)
    nowe = (
        sz.sekcja(
            "sparkle",
            "Nowe oferty do oceny",
            len(oferty["nowe"]),
            "Napisz CV albo odrzuć.",
            "".join(so.karta_kolejki(w, o) for o in oferty["nowe"]),
        )
        if oferty["nowe"]
        else ""
    )
    tresc = (
        sz.naglowek("Oferty", "Oferty znalezione dziś, także te, które pominąłem.")
        + przelacznik("dzis", ile)
        + (
            _sekcja_aplikacji(
                w,
                "clock",
                "Czekają na Twoją decyzję",
                "Zajrzyj do CV i listu, a potem zdecyduj. Bez Twojego kliknięcia nic nie wyjdzie.",
                oferty["czekaja"],
            )
            + nowe
            + _sekcja_aplikacji(
                w,
                "doc",
                "W przygotowaniu",
                "Piszę CV i listy do tych ofert.",
                oferty["w_pracy"],
            )
            + _sekcja_aplikacji(
                w,
                "send",
                "W wysyłce",
                "Te zgłoszenia są w drodze do firm.",
                oferty["w_wysylce"],
            )
            + so.grupa_do_potwierdzenia(w, oferty["do_potwierdzenia"])
            + _sekcja_aplikacji(
                w,
                "send",
                "Wysłane",
                "Co się dzieje z tymi zgłoszeniami.",
                oferty["wyslane"],
            )
            + _pominiete(w, oferty["pominiete"])
            if ile
            else sz.pusto("Dziś nie znalazłem jeszcze żadnej oferty.")
        )
    )
    return w.zloz("Oferty", "oferty", tresc)


def strona(w: Widok) -> str:
    """`/oferty` w wersji z przełącznikiem: `?dzien=dzis` daje widok „Dziś”, każdy inny zapis zwykłą listę."""
    if w.dzien == "dzis":
        return strona_dzis(w)
    return so.strona_oferty(w, przelacznik("", ile_dzisiaj(dzisiejsze(w))))
