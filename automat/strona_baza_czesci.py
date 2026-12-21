"""Wspólne części stron ekranu Moje CV: etykiety i opisy tematów, nagłówek, zakładki, ramka strony i odczyt bazy.

Stała `ZAKLADKI` to adresy względne do `<base href="/<token>/">`. Etykiety słowne („fakt”, „zakaz”, „granica”) zastępują
znaki ⛔/⚠, których użytkownik nie widzi. Opisy opcji i sekcji siedzą w atrybutach `data-tooltip`, a nie jako podpisy pod
opcjami. Teksty z danych przechodzą przez `escape` w wywołującym.
"""

from __future__ import annotations

import datetime
from html import escape
from pathlib import Path

from automat import agent_propozycje
from automat import baza_akcje as ba
from automat import baza_czytaj as bc
from automat import baza_dzialy as dz
from automat import baza_rozmowa as br
from automat import oferta_agent_widok as oaw
from automat import rama
from automat import strona_baza_wyciag as sbw
from automat import strona_gotowosc as sg
from automat import strona_szablon as sz
from automat.ikony import ikona
from automat.strona_widok import Widok

CSS = (
    (Path(__file__).parent / "moje_cv.css").read_text(encoding="utf-8")
    + "\n"
    + (Path(__file__).parent / "koszyki.css").read_text(encoding="utf-8")
)

ETYKIETY = {
    "dane-kontaktowe": "Dane kontaktowe",
    "profil": "Profil",
    "doswiadczenie": "Doświadczenie",
    "edukacja-certyfikaty": "Wykształcenie i certyfikaty",
    "publikacje-media": "Publikacje i media",
    "jezyki": "Języki",
    "swiadome-braki": "Granice i zakazy",
    "deklaracje-ogolne": "Deklaracje ogólne",
    "zasady-pisania": "Zasady pisania",
}
OPISY_TEMATOW = {
    "dane-kontaktowe": "Dane kontaktowe i linki wykorzystywane w nagłówku CV.",
    "profil": "Krótkie tezy o Twojej specjalizacji i tym, jakich ról szukasz.",
    "doswiadczenie": "Potwierdzone role, daty, wyniki z liczbami oraz granice odpowiedzialności.",
    "edukacja-certyfikaty": "Ukończone studia, kursy zawodowe i potwierdzone certyfikaty.",
    "publikacje-media": "Artykuły, wystąpienia, publikacje i materiały zewnętrzne.",
    "jezyki": "Poziomy znajomości języków używanych w pracy.",
    "kompetencje-metody": "Procesy, metody pracy i współpraca z zespołem.",
    "narzedzia-technologie": "Programy i technologie używane w projektach.",
    "branze-produkty": "Obszary biznesowe i typy produktów.",
    "granice-zakresu": "Rzeczy, których automat nie może wyolbrzymiać.",
    "zakazy": "Tematy całkowicie wykluczone ze wszystkich CV.",
    "swiadome-braki": "Granice zakresu i zakazy — tematy, których automat nie wyolbrzymia albo nigdy nie wpisuje.",
    "deklaracje-ogolne": "Forma zatrudnienia, tryb pracy i stałe deklaracje zawodowe.",
    "zasady-pisania": "Stałe wskazówki dotyczące języka, tonu i sposobu pisania CV.",
}
RODZAJE = {bc.ZAKAZ: "zakaz", bc.GRANICA: "granica", "": "fakt"}
ZAKLADKI = (
    ("baza", "Fakty i granice", "checkbox", "Potwierdzone fakty, granice zakresu i zakazy. Zwykłe fakty pozostają bez etykiety."),
    ("baza/cv", "Bazowe CV", "file-lines", "Automatycznie złożone CV z potwierdzonych faktów do wstępnej oceny ofert. Granice i zakazy są tu pomijane."),
    ("baza/pytania", "Pytania z ofert", "help-circle", "Pytania z ofert o rzeczy, których nie ma w bazie. Jedna odpowiedź działa dla kolejnych ofert."),
    ("baza/rozmowa", "Dopytaj mnie", "message", "Krótkie rundy pytań uzupełniających brakujące liczby, daty i granice ról."),
    ("baza/formularze", "Dane do formularzy", "form-card", "Stałe dane wpisywane w formularzach rekrutacyjnych."),
    ("baza/koszyki", "Koszyki umiejętności", "basket", "Zgrupowane zdania z Twojego CV, z których automat dopasowuje treść do wymagań ofert."),
)


def etykieta(stem: str, tytul: str = "") -> str:
    return dz.NAZWY.get(stem) or ETYKIETY.get(stem) or tytul or bc.nazwa_tematu(stem)


def opis_tematu(stem: str) -> str:
    return OPISY_TEMATOW.get(stem, "Potwierdzone fakty i granice w tym dziale umiejętności.")


def adres_granic_bazy(lista_plikow: list[dict]) -> str:
    """Dokąd prowadzi skrót do granic: do tematu z granicami, a bez niego do sekcji tematów."""
    if any(dz.dzial(x) == "granice-zakresu" for x in dz.wpisy(lista_plikow)):
        return "baza/fakty/granice-zakresu"
    return "baza#tematy"


def podpis_tresci_tematu(wpisy: list[dict]) -> str:
    fakty = sum(1 for wpis in wpisy if not wpis["znacznik"])
    granice = len(wpisy) - fakty
    podpis = sz.odmiana(fakty, "fakt")
    if granice:
        podpis += f" · {sz.odmiana(granice, 'granica')}"
    return podpis


def liczniki_zakladek(w: Widok, lista_plikow: list[dict]) -> dict[str, int | str]:
    """Liczniki dla zakładek „Fakty i granice” (wszystkie wpisy) oraz „Pytania z ofert” (otwarte pytania)."""
    try:
        rozmowa = br.wczytaj(ba.dane_kandydata(w.kon))
    except (OSError, ValueError):
        rozmowa = None
    rundy = "—"
    if rozmowa and isinstance(rozmowa.get("pytania"), list):
        ekran = br.biezacy_ekran(rozmowa)
        rundy = "Gotowe" if ekran is None else f"{ekran + 1}/{br.liczba_ekranow(rozmowa)}"
    return {
        "wpisy": len(dz.wpisy(lista_plikow)),
        "rundy": rundy,
        "pytania": w.dane_ramy()["pytania"],
    }


def zakladki(aktywna: str, *, tabler: bool = False, liczniki: dict[str, int | str] | None = None) -> str:
    """Pasek zakładek ekranu Moje CV z ikonami, licznikami i podpowiedziami w `data-tooltip`."""
    del tabler  # zachowany dla zgodności wywołań z nieprzeniesionych podstron rozmowy
    licz = liczniki or {}
    elementy = []
    for adres, nazwa, symbol, opis in ZAKLADKI:
        jest_aktywna = adres == aktywna
        klasa = "profile-tab active" if jest_aktywna else "profile-tab"
        biezaca = ' aria-current="page"' if jest_aktywna else ""
        czekam = ' data-czekam="Układam pytania…"' if adres == "baza/rozmowa" and not jest_aktywna else ""
        licznik_html = ""
        if adres == "baza" and "wpisy" in licz:
            licznik_html = f'<span class="profile-tab-count">{licz["wpisy"]}</span>'
        elif adres == "baza/pytania" and "pytania" in licz:
            kl_licz = "profile-tab-count attention" if licz["pytania"] > 0 else "profile-tab-count"
            licznik_html = f'<span class="{kl_licz}">{licz["pytania"]}</span>'
        elif adres == "baza/rozmowa" and licz.get("rundy"):
            licznik_html = f'<span class="profile-tab-count rounds">{licz["rundy"]}</span>'
        elementy.append(
            f'<a class="{klasa}" href="{adres}"{biezaca}{czekam}'
            f'{rama.atrybuty_podpowiedzi(opis, "bottom")}>'
            f"{ikona(symbol, 15)}<span>{nazwa}</span>{licznik_html}</a>"
        )
    return f'<nav class="profile-tabs-bar" aria-label="Zakładki Moje CV">{"".join(elementy)}</nav>'


def naglowek_lewa_moje_cv() -> str:
    """Lewa część górnego paska ekranu Moje CV: tytuł z plakietką zakresu i podpowiedzią."""
    return rama.pasek_tytul(
        "Moje CV", "Profil i baza wiedzy",
        "Z tej bazy automat pisze każde Twoje CV. Nie dopisuje niczego, czego tu nie potwierdzisz.",
        ikona_svg=True,
    )


def naglowek_prawa_moje_cv(lista_plikow: list[dict], *, adres_dodania: str = "") -> str:
    """Prawa część górnego paska ekranu Moje CV: akcje „Wklej CV” i „Dodaj fakt” obok Asystenta."""
    cel_dodania = adres_dodania or ("baza?dodaj=1#dodaj-fakt" if lista_plikow else "baza#nowy-temat")
    return (
        '<a class="cv-btn-outline" href="baza/wklej"'
        f'{rama.atrybuty_podpowiedzi("Wklej tekst obecnego CV — wyciągniemy propozycje faktów z cytatami do Twojego potwierdzenia.", "bottom")}>'
        f'{ikona("clipboard", 14)}<span>Wklej CV</span></a>'
        f'<a class="cv-btn-primary" href="{escape(cel_dodania, quote=True)}"'
        f'{rama.atrybuty_podpowiedzi("Dodaj ręcznie potwierdzony fakt, granicę zakresu lub zakaz.", "bottom")}>'
        f'{ikona("plus", 14)}<span>Dodaj fakt</span></a>'
    )


def naglowek_moje_cv(lista_plikow: list[dict], *, adres_dodania: str = "") -> str:
    """Złożony nagłówek ekranu Moje CV (zostawiony dla zgodności wywołań)."""
    return (
        f'<header class="cv-baza-head">{naglowek_lewa_moje_cv()}'
        f'<div class="cv-baza-head-actions">{naglowek_prawa_moje_cv(lista_plikow, adres_dodania=adres_dodania)}</div></header>'
    )


def rama_moje_cv(
    w: Widok,
    tytul: str,
    aktywna_zakladka: str,
    wnetrze_zakladki: str,
    *,
    lista_plikow: list[dict] | None = None,
    komunikaty: str = "",
    pod_karta: str = "",
    adres_dodania: str = "",
    pokaz_gotowosc: bool = True,
    pokaz_propozycje_agenta: bool = False,
) -> str:
    """Wspólny układ ekranów Moje CV: górny pasek ramy, karta gotowości i banery, karta robocza z zakładkami."""
    pl = pliki(w) if lista_plikow is None else lista_plikow
    licz = liczniki_zakladek(w, pl)
    propozycje = (
        oaw.karta_propozycji_bazy(agent_propozycje.oczekujace(w.s, tylko_baza=True), w.zn, w.aktywna)
        if pokaz_propozycje_agenta
        else ""
    )
    gotowosc = sg.karty_z_ramka(w, adres_granic_bazy(pl)) if pokaz_gotowosc else ""
    karta_robocza = (
        '<section class="cv-card cv-baza-workspace" aria-label="Obszar profilu i bazy wiedzy">'
        f"{zakladki(aktywna_zakladka, liczniki=licz)}"
        f"{wnetrze_zakladki}</section>"
    )
    tresc = komunikaty + propozycje + gotowosc + karta_robocza + pod_karta
    return strona_tabler(
        w,
        tytul,
        tresc,
        pasek_lewa=naglowek_lewa_moje_cv(),
        pasek_prawa=naglowek_prawa_moje_cv(pl, adres_dodania=adres_dodania),
    )


def naglowek(tytul: str, opis: str, akcje: str) -> str:
    """Zachowane dla podstron rozmowy uzupełniającej (osobne zadanie `zbiorcze-uzupelnianie.html`)."""
    tip = rama.atrybuty_podpowiedzi(opis, "bottom") if opis else ""
    wskaznik = rama.ikona_podpowiedzi() if opis else ""
    return (
        '<header class="cv-baza-head">'
        f'<div class="page-title-row"><h1 class="page-h1" tabindex="0"{tip}>'
        f'<span>{escape(tytul)}</span>{wskaznik}</h1></div>{akcje}</header>'
    )


def strona_ramka(w: Widok, tytul: str, tresc: str) -> str:
    return w.zloz(tytul, "baza", f"<style>{sbw.CSS}</style>{tresc}")


def strona_tabler(w: Widok, tytul: str, tresc: str, *, pasek_lewa: str = "", pasek_prawa: str = "") -> str:
    return rama.zloz(w, tytul, "baza", f'<div class="cv-baza">{tresc}</div>', CSS, pasek_lewa=pasek_lewa, pasek_prawa=pasek_prawa)


def formularz(
    akcja: str, zn: str, pola: str, przycisk: str, klasa: str = "btn-send"
) -> str:
    return (
        f'<form method="post" action="{akcja}"><input type="hidden" name="znacznik" value="{escape(zn, quote=True)}">'
        f'{pola}<div class="next-row"><button class="btn {klasa}" type="submit">{przycisk}</button></div></form>'
    )


def wybor_rodzaju(aktualny: str) -> str:
    opcje = "".join(
        f'<label class="fbtn"><input type="radio" name="rodzaj" value="{nazwa}"{" checked" if znak == aktualny else ""}>{nazwa.capitalize()}</label>'
        for znak, nazwa in (
            (("", "fakt")),
            (bc.GRANICA, "granica"),
            (bc.ZAKAZ, "zakaz"),
        )
    )
    return f'<div class="fact-btns" role="radiogroup">{opcje}</div>'


def wpis(w: Widok, skrot: str) -> dict | None:
    try:
        return next(
            (x for x in bc.wpisy(ba.dane_kandydata(w.kon)) if x["skrot"] == skrot), None
        )
    except bc.BladBazy:
        return None


def pliki(w: Widok) -> list[dict]:
    try:
        return bc.czytaj(ba.dane_kandydata(w.kon))
    except bc.BladBazy:
        return []


def po_polsku(data: str) -> str:
    try:
        d = datetime.date.fromisoformat(data)
    except ValueError:
        return ""
    miesiace = ("sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru")
    return f"{d.day} {miesiace[d.month - 1]} {d.year}"
