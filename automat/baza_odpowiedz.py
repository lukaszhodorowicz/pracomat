"""Odpowiedź użytkownika na pytanie otwarte z rozmowy → propozycja faktu („nowy fakt” albo „stary → nowy”), bez zapisu.

Model (etap `baza_odpowiedz`, prompt `prompty/baza-odpowiedz.md`) dostaje pytanie, odpowiedź i ponumerowane
linie pliku, do którego fakt trafi, i oddaje `{tresc, znacznik, zastepuje}`. Kod sprawdza wynik: numer
`zastepuje` musi wskazywać istniejącą linię tego pliku, liczby w treści muszą paść w odpowiedzi, a treść nie
może brzmieć mocniej niż odpowiedź (wtedy propozycją jest sama odpowiedź użytkownika, z uwagą). Kandydaci do
zastąpienia (ta sama pogrubiona nazwa) liczy `baza_propozycja`, nie model. Pytanie o daty roli daje
propozycję zmiany nagłówka roli. Zapis robi dopiero `baza_propozycja.zapisz` po kliknięciu użytkownika.
"""

from __future__ import annotations

from automat import baza_czytaj as bc
from automat import baza_granice as bg
from automat import baza_model as bm
from automat import baza_propozycja as bp
from automat import obca_tresc as obca

ETAP = "baza_odpowiedz"
PROMPT = "baza-odpowiedz.md"
ZNACZNIKI = ("", "⚠", "⛔")
MAKS_ODPOWIEDZ = 2000
UWAGI = {
    "liczba": "Asystent dopisał liczbę, której nie było w odpowiedzi; zostawiamy Twoje słowa.",
    "ranga": "Asystent napisał to mocniej niż Ty; zostawiamy Twoje słowa.",
    "daty": "Nie udało się odczytać dat; wpisz je jak w przykładzie.",
}


def _linie_do_modelu(dane, kontekst: dict) -> list[dict]:
    """Linie pliku docelowego (w pliku doświadczenia tylko z tej roli), które model może wskazać w `zastepuje`."""
    ws = bp.wpisy_pliku(dane, kontekst["plik"])
    if kontekst["plik"] == bp.DOSWIADCZENIE:
        ws = [w for w in ws if w["sekcja"] == kontekst.get("sekcja", "")]
    return ws


def tresc_dla_modelu(pytanie: dict, odpowiedz: str, linie: list[dict]) -> str:
    """Wiadomość do modelu: pytanie, rodzaj, rola albo temat, ponumerowane linie i odpowiedź."""
    k = pytanie.get("kontekst", {})
    opis = ", ".join(
        f"{a}: {k[b]}"
        for a, b in (
            ("firma", "firma"),
            ("stanowisko", "stanowisko"),
            ("temat", "temat"),
        )
        if k.get(b)
    )
    ponumerowane = (
        "\n".join(
            f"{w['nr']}: {w['znacznik'] + ' ' if w['znacznik'] else ''}{w['tresc']}"
            for w in linie
        )
        or "(brak)"
    )
    tresc = (
        f"<pytanie>{pytanie['tresc']}</pytanie>\n<rodzaj>{pytanie['rodzaj']}</rodzaj>\n<kontekst>{opis or '(brak)'}</kontekst>\n"
        f"<linie>\n{ponumerowane}\n</linie>\n<odpowiedz>\n{odpowiedz}\n</odpowiedz>"
    )
    return obca.opakuj(tresc, "pytanie, odpowiedź i wpisy bazy faktów")


def _z_modelu(surowe: dict) -> tuple[str, str, int | None]:
    tresc = " ".join(str(surowe.get("tresc") or "").split()).lstrip("-").strip()
    znak = str(surowe.get("znacznik") or "").strip()
    if tresc[:1] in ("⛔", "⚠"):
        znak, tresc = tresc[0], tresc[1:].strip()
    nr = surowe.get("zastepuje")
    try:
        nr = int(nr) if nr not in (None, "", "null") else None
    except (TypeError, ValueError):
        nr = None
    return tresc.replace("_(potw.", "(potw."), znak if znak in ZNACZNIKI else "", nr


def propozycja_z_modelu(
    dane, pytanie: dict, odpowiedz: str, surowe: dict, linie: list[dict] | None = None
) -> dict | None:
    """Propozycja z odpowiedzi modelu po bramkach kodu; None = w odpowiedzi nie było faktu do zapisania."""
    k = pytanie["kontekst"]
    linie = _linie_do_modelu(dane, k) if linie is None else linie
    tresc, znak, nr = _z_modelu(surowe)
    if not tresc:
        return None
    if pytanie["rodzaj"] == "daty":
        if not bm.liczby(tresc) or bm.blad_tresci(tresc, odpowiedz):
            return {
                **bp.nowa(pytanie.get("id", ""), k["plik"], k["sekcja"], odpowiedz, ""),
                "rodzaj": "naglowek",
                "stara": k["sekcja"],
                "tresc": "",
                "uwaga": UWAGI["daty"],
            }
        p = bp.nowa(
            pytanie.get("id", ""), k["plik"], k["sekcja"], f"{k['firma']} · {tresc}", ""
        )
        return {**p, "rodzaj": "naglowek", "stara": k["sekcja"]}
    blad = bm.blad_tresci(tresc, odpowiedz)
    if blad:
        tresc, znak = " ".join(odpowiedz.split()), ""
    p = bp.nowa(
        pytanie.get("id", ""),
        k["plik"],
        k.get("sekcja", ""),
        tresc,
        znak,
        dane,
        UWAGI.get(blad, ""),
    )
    wskazana = next((w for w in linie if w["nr"] == nr), None)
    if wskazana is not None and not blad:
        bp.ustaw_zastapienie(p, wskazana)
    return p


def mozna_wykluczyc_doswiadczenie(pytanie: dict) -> bool:
    return pytanie["typ"] == "tekst" and pytanie.get("rodzaj") in ("zakres", "umiejetnosci")


def propozycja_braku_doswiadczenia(dane, pytanie: dict) -> dict:
    temat = pytanie["tresc"].replace("*", "").replace("_(potw.", "(potw.")
    tresc = f"**{temat}** — kandydat nie ma takiego doświadczenia. Nie sugeruj tego w CV."
    return bp.nowa(pytanie["id"], bg.BRAKI, "Z rozmowy uzupełniającej", tresc, bc.ZAKAZ, dane)


def propozycja_reczna(dane, pytanie: dict, odpowiedz: str) -> dict | None:
    """Przygotowuje odpowiedź do zatwierdzenia we własnych słowach użytkownika."""
    k = pytanie["kontekst"]
    tekst = " ".join(odpowiedz.split()).replace("_(potw.", "(potw.")
    if not tekst:
        return None
    if pytanie["rodzaj"] == "daty":
        return propozycja_z_modelu(dane, pytanie, odpowiedz, {"tresc": tekst}, [])
    sekcja = k.get("sekcja", "")
    if k["plik"] == bp.DOSWIADCZENIE:
        sekcja = bp.sekcja_roli(dane, sekcja)
    return bp.nowa(pytanie["id"], k["plik"], sekcja, tekst, "", dane)


def zaproponuj(
    dane, pytanie: dict, odpowiedz: str, brama, model: str, stan=None, wysilek: str = ""
) -> dict | None:
    """Jedno wywołanie modelu → propozycja (bez zapisu); pusta odpowiedź = None bez wywołania. BladModelu idzie dalej."""
    odpowiedz = str(odpowiedz or "").strip()[:MAKS_ODPOWIEDZ]
    if not odpowiedz:
        return None
    k = pytanie["kontekst"]
    if k.get("plik") == bp.DOSWIADCZENIE and pytanie["rodzaj"] != "daty":
        pytanie = {
            **pytanie,
            "kontekst": {**k, "sekcja": bp.sekcja_roli(dane, k.get("sekcja", ""))},
        }
    linie = _linie_do_modelu(dane, pytanie["kontekst"])
    surowe, _ = bm.wywolaj(
        brama,
        ETAP,
        PROMPT,
        tresc_dla_modelu(pytanie, odpowiedz, linie),
        model,
        stan,
        wysilek,
    )
    return propozycja_z_modelu(dane, pytanie, odpowiedz, surowe, linie)
