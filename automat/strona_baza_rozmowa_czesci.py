"""Elementy HTML ekranów rozmowy uzupełniającej w nowym wyglądzie (`zbiorcze.css`, bez JavaScriptu).

Moduł pomocniczy dla `automat/strona_baza_rozmowa.py` — nie zna tras ani serwera, składa wyłącznie bezpieczny HTML
(wszystkie teksty z danych przechodzą przez `escape` albo `strona_baza_wyciag.tekst_faktu`). Opcje odpowiedzi i decyzji
korzystają ze wspólnych kafelków `zbiorcze_czesci`, a wszystkie opisy siedzą w `data-tooltip`.
"""

from __future__ import annotations

from html import escape
from urllib.parse import urlencode

from automat import zbiorcze_czesci as zc
from automat import zbiorcze_lista as zl
from automat.ikony import ikona

CEL_BAZY = "Trafi do działu: Baza faktów"
RODZAJE = {
    "⛔": ("zakaz", "red", "Zapiszę to jako rzecz, której nie wolno wpisywać w CV."),
    "⚠": ("granica", "amber", "Zapiszę to jako granicę, żeby CV nie brzmiało mocniej niż Twoje doświadczenie."),
}
TEMATY_KATEGORII = {
    "stanowisko": "Stanowiska",
    "branza": "Branże",
    "ai": "AI i narzędzia",
    "jezyk": "Języki",
    "kod": "Kod i technologia",
    "forma": "Forma współpracy",
    "godziny": "Godziny pracy",
    "relokacja": "Relokacja",
}
WSKAZOWKI_TEKSTU = {
    "daty": ("Podaj daty, które mam uwzględnić", "Podaj miesiąc i rok. Przykład: od marca 2021 do czerwca 2023."),
    "liczby": ("Opisz wynik i podaj liczby", "Podaj skalę i okres. Przykład: Zespół obsłużył 40 zgłoszeń w ciągu miesiąca."),
    "zakres": (
        "Opisz krótko swój zakres odpowiedzialności",
        "Napisz, za co odpowiadałeś samodzielnie. Przykład: Prowadziłem warsztaty, a wdrożeniem zajmował się inny zespół.",
    ),
    "deklaracja": (
        "Podaj swoje warunki współpracy",
        "Napisz, na co możesz się zgodzić. Przykład: Mogę pracować w biurze dwa dni w tygodniu.",
    ),
}
WSKAZOWKA_PRAKTYKI = (
    "Opisz krótko swoją praktykę w tym obszarze",
    "Napisz konkretnie, co robiłeś i czego temat nie obejmował. Przykład: Przygotowywałem raporty dla jednego zespołu.",
)
STOPKA_TEKSTU = "Przed zapisem w „Moje CV” pokażę Ci wpis do zatwierdzenia. Zawsze możesz go potem cofnąć lub poprawić."

PODPOWIEDZ_WYBORU = "Kliknij jedną z opcji powyżej, aby zobaczyć podgląd. Dokładny wpis pokażę Ci jeszcze przed zapisem."
PODPOWIEDZ_WIELU = "Zaznacz dowolną liczbę opcji powyżej. Zanim cokolwiek zapiszę, pokażę Ci gotowe wpisy do zatwierdzenia."
OPISY_DECYZJI = {
    "zapisz_zmiane": "Zastąpię stary wpis w bazie tą nową wersją.",
    "zapisz": "Dopiszę ten wpis do Twojej bazy faktów w „Moje CV”.",
    "nowy": "Zostawię stary wpis bez zmian i dopiszę ten jako osobny fakt.",
    "nie": "Pominę tę propozycję i niczego nie zmienię w bazie.",
}


def temat_pytania(p: dict) -> str:
    """Krótka, ludzka etykieta tematu na plakietce karty pytania (bez nazw plików i znaków systemu)."""
    rodzaj = p.get("rodzaj", "")
    k = p.get("kontekst") or {}
    if rodzaj in ("daty", "zakres"):
        return "Doświadczenie"
    if rodzaj == "liczby":
        return "Wyniki i liczby"
    if rodzaj == "granica":
        return TEMATY_KATEGORII.get(k.get("kategoria", ""), "Granice")
    if rodzaj == "deklaracja":
        return TEMATY_KATEGORII.get(k.get("kategoria", ""), "Warunki pracy")
    if rodzaj == "umiejetnosci":
        temat = str(k.get("temat") or "").replace(".md", "").strip()
        return temat[:1].upper() + temat[1:] if temat else "Umiejętności"
    return "Pytanie"


def pole_i_podglad(p: dict, tekst: str = "", blokada: str = "", blad: str = "") -> tuple[str, str]:
    """(pole odpowiedzi, „Tak to zapiszę”): kafelki wyboru bez podpisów pod opcjami albo pole tekstu."""
    id_, opcje = p["id"], p.get("opcje", [])
    if p["typ"] == "tekst":
        etykieta, wskazowka = WSKAZOWKI_TEKSTU.get(p.get("rodzaj"), WSKAZOWKA_PRAKTYKI)
        ident = f"o_{escape(id_, quote=True)}"
        pole = zc.pole_tekstowe(ident, ident, etykieta, wskazowka, tekst, 2000, blokada, blad)
        return pole, zc.podglad_tekstu(CEL_BAZY, tekst, STOPKA_TEKSTU)

    if p["typ"] == "wybor_wiele":
        kafelki = "".join(
            zc.opcja(f"o_{id_}_{k}", "1", o, typ="checkbox", id_=f"o_{id_}_{k}", wyl=blokada)
            for k, o in enumerate(opcje)
        )
        return (
            zc.grupa_opcji(kafelki, "Wybierz jedną lub więcej odpowiedzi", rola="group"),
            zc.podglad(CEL_BAZY, PODPOWIEDZ_WIELU, True),
        )

    kafelki = "".join(
        zc.opcja(f"o_{id_}", str(k), o, id_=f"o_{id_}_{k}", wyl=blokada)
        for k, o in enumerate(opcje)
    )
    etykieta = "Wybierz poziom" if p["typ"] == "jezyk" else "Wybierz odpowiedź"
    wybor = zc.grupa_opcji(kafelki, etykieta, rola="radiogroup")
    if p["typ"] == "jezyk":
        wybor += zc.przelacznik(
            f"c_{id_}",
            "Używam go na co dzień w pracy",
            blokada,
            "Dopiszę przy tym języku, że używasz go codziennie w pracy.",
        )
    podglad = zc.podglad_opcji(CEL_BAZY, [f"Wybrana odpowiedź: {o}." for o in opcje], PODPOWIEDZ_WYBORU)
    return wybor, podglad


def przyciski_propozycji(i: int, p: dict, bezposrednie: bool, blokada: str) -> str:
    """Przyciski decyzji dla propozycji: bezpośredni submit dla jednej, kafelki radio z `data-tooltip` dla wielu."""
    zastap = p.get("rodzaj") == "zastap"
    opcje = [
        (
            "zapisz",
            "Zapisz zmianę" if zastap else "Zapisz",
            "cv-btn-primary",
            "check",
            OPISY_DECYZJI["zapisz_zmiane" if zastap else "zapisz"],
        ),
        *(
            [("nowy", "Dopisz jako nowy", "cv-btn-outline", "plus", OPISY_DECYZJI["nowy"])]
            if zastap
            else []
        ),
        ("nie", "Nie zapisuj", "cv-btn-outline", "x", OPISY_DECYZJI["nie"]),
    ]
    if bezposrednie:
        przyciski = "".join(
            zc.przycisk(wartosc, etykieta, klasa, sym, blokada, nazwa=f"w{i}", opis=opis)
            for wartosc, etykieta, klasa, sym, opis in opcje
        )
        return zc.pasek_akcji(przyciski)

    domyslny = "" if p.get("uwaga") else "zapisz"
    kafelki = "".join(
        zc.opcja(
            f"w{i}",
            wartosc,
            etykieta,
            opis=opis,
            zaznaczona=wartosc == domyslny,
            wyl=blokada,
            id_=f"w{i}_{wartosc}",
            wymagane=True,
        )
        for wartosc, etykieta, _, _, opis in opcje
    )
    return zc.grupa_opcji(kafelki, "Wybierz decyzję", rola="radiogroup")


def karty_kolejki(pytania: list[dict], biezace: str) -> str:
    otwarte, gotowe = [], []
    for p in pytania:
        if p["id"] == biezace:
            continue
        if p["stan"] == "nowe":
            adres = "baza/rozmowa?" + urlencode({"pytanie": p["id"]})
            otwarte.append(zl.wiersz_nastepnego(
                adres, p["tresc"], ("facts", "Dla bazy faktów"), None,
                zl.typ_odpowiedzi(len(p.get("opcje") or [])),
            ))
        else:
            zapisane = p["stan"] == "zapisane"
            opis = "Zapisane w Twojej bazie faktów." if zapisane else "Pominięte."
            gotowe.append(zl.pozycja_ukonczona(p["tresc"], opis, "Baza faktów" if zapisane else "Pominięte"))
    return (zl.karta_nastepnych(otwarte) if otwarte else "") + zl.karta_ukonczonych("".join(gotowe), len(gotowe))
