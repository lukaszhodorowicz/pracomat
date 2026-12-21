"""Stan oferty na ekranie „Oferty”: napis kolumny „Stan” i klucz filtra „Stan” (aplikacja w potoku albo zapis w magazynie).

Oferta z aplikacją w potoku ma napis stanu aplikacji (`oferty_karta.STAN_KROTKO`). Oferta bez aplikacji ma napis z magazynu
(`oferty_magazyn.stan_wolnej`: „Wysłane”, „Odrzucona przez Ciebie”, „Nieoceniona”) albo pustą kolumnę („Bez stanu” w filtrze).
Klucz to krótki napis do adresu (`?stan=odrzucona`); dwie drogi do tego samego napisu („Wysłane”) mają jeden klucz.
"""

from __future__ import annotations

from automat import oferta_brak_linku as obl, oferty_magazyn as om
from automat import stan as st
from automat import stan_oferty_opis as opis

WOLNE = (st.NOWA,)  # tylko NOWA dziedziczy stan z magazynu; każdy inny stan ze stan.db ma pierwszeństwo
WOLNE_DO_NAPISANIA = (st.NOWA, st.POMINIETA)  # stany, w których można kliknąć „Napisz CV” na liście
BEZ_STANU = "bez-stanu"
AKCJA_PISZ_PO_ODRZUCENIU = "pisz_po_odrzuceniu"
KLUCZE_POTOKU = {
    st.WYBRANA: "wybrana",
    st.ZWIAD: "zwiad",
    st.CV_W_TOKU: "cv-w-toku",
    st.CV_GOTOWE: "cv-gotowe",
    st.ZATRZYMANA: "zatrzymana",
    st.DECYZJA: "decyzja",
    st.CZEKA: "pytania",
    st.DO_WYSYLKI: "do-wysylki",
    st.W_WYSYLCE: "w-wysylce",
    st.PROBA: "proba",
    st.WYSLANA: "wyslane",
    st.WYSLANA_NIEPOTW: "wyslane-bez-potwierdzenia",
    st.POMINIETA: "pominieta",
    st.ODRZUCONA: "odrzucona",
}
KLUCZE_MAGAZYNU = {
    opis.NAZWY_STANOW[st.WYSLANA]: "wyslane",
    opis.NAZWY_STANOW[st.ODRZUCONA]: "odrzucona",
    opis.NAZWY_STANOW[st.POMINIETA]: "pominieta",
    "Nieoceniona": "nieoceniona",
}
STAN_ALIASY = {"odrzucona-przez-ciebie": "odrzucona"}
# lista wyboru filtra: (klucz, napis) w kolejności na ekranie — napisy z jednego źródła (`stan_oferty_opis`)
OPCJE = (
    (BEZ_STANU, opis.NAZWY_STANOW[st.NOWA]),
    ("nieoceniona", "Nieoceniona"),
    ("odlozona", "Odłożona"),
    *(
        (v, opis.opisz(s).znaczek)
        for s, v in KLUCZE_POTOKU.items()
    ),
)
KLUCZE_STANOW = tuple(klucz for klucz, _ in OPCJE)


# Zakładki stanów u góry ekranu „Wszystkie oferty” — te same nazwy co znaczki w `stan_oferty_opis`
ZAKLADKI = (*opis.ZAKLADKI, ("odlozone", "Odłożone"), ("w-trakcie", "W trakcie"), ("pytania-blokady", "Pytania i blokady"))
STANY_W_TRAKCIE = (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.DO_WYSYLKI, st.W_WYSYLCE)
KLUCZE_ZAKLADEK = frozenset(kl for kl, _ in ZAKLADKI if kl)
KLASY_PLAKIETKI_STANU = {
    "wyslane": "badge bg-purple-lt",
    "wyslane-bez-potwierdzenia": "badge bg-purple-lt",
    "cv-gotowe": "badge bg-green-lt",
    "proba": "badge bg-green-lt",
    "do-wysylki": "badge bg-green-lt",
    "w-wysylce": "badge bg-green-lt",
    "pytania": "badge bg-yellow-lt",
    "decyzja": "badge bg-yellow-lt",
    "zatrzymana": "badge bg-yellow-lt",
    "nieoceniona": "badge bg-yellow-lt",
    "wybrana": "badge bg-azure-lt",
    "zwiad": "badge bg-azure-lt",
    "cv-w-toku": "badge bg-azure-lt",
    "pominieta": "badge bg-secondary-lt",
    "odrzucona": "badge bg-secondary-lt",
    "bez-stanu": "badge bg-blue-lt",
}


def etykieta(o: dict, stan: str, powod: str = "") -> str:
    """Napis kolumny „Stan”; dla NOWA bez zapisu w magazynie pusty (w tabeli: „Do decyzji”)."""
    return opis.opisz(stan, powod, o=o).znaczek if stan not in WOLNE else om.stan_wolnej(o)


def klucz(o: dict, stan: str) -> str:
    """Klucz filtra „Stan” dla oferty o stanie automatu `stan`; pusta kolumna to `bez-stanu`."""
    if stan not in WOLNE:
        return KLUCZE_POTOKU.get(stan, str(stan).lower())
    return KLUCZE_MAGAZYNU.get(om.stan_wolnej(o), BEZ_STANU)


def zakladka(o: dict, stan: str) -> str:
    """Klucz zakładki stanu na `/oferty`: decyzja, pytania, zatrzymane, gotowe, wyslana, pominieta, odrzucona albo pusty."""
    if stan in (st.WYSLANA, st.WYSLANA_NIEPOTW):
        return "wyslana"
    if stan == st.CV_GOTOWE:
        return "gotowe"
    if stan in (st.DO_WYSYLKI, st.W_WYSYLCE):
        return KLUCZE_POTOKU[stan]
    if stan in (st.DECYZJA, st.PROBA):
        return "decyzja"
    if stan == st.CZEKA:
        return "pytania"
    if stan == st.ZATRZYMANA:
        return "zatrzymane"
    if stan == st.POMINIETA:
        return "pominieta"
    if stan == st.ODRZUCONA:
        return "odrzucona"
    if stan in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU):
        return ""
    zaj = om.zajeta(o)
    if zaj == "Wysłane":
        return "wyslana"
    if zaj == "Odrzucona przez Ciebie":
        return "odrzucona"
    if om.pominieta_w_magazynie(o):
        return "pominieta"
    if o and om.ocena_slowem(o.get("triaz", ""), o.get("powod_odsiewu", "")) == "Bez oceny":
        return ""
    return "decyzja"


def plakietka_stanu(o: dict, stan: str, powod: str = "") -> tuple[str, str]:
    """(tekst, klasa Tablera) plakietki kolumny „Stan” w tabeli ofert."""
    if stan not in WOLNE:
        d = opis.opisz(stan, powod, o=o)
        return d.znaczek, f"badge {d.klasa_znaczka}"
    et = om.stan_wolnej(o)
    if et:
        return et, KLASY_PLAKIETKI_STANU.get(klucz(o, stan), "badge bg-secondary-lt")
    d = opis.opisz(stan, powod, o=o)
    return d.znaczek, f"badge {d.klasa_znaczka}"


def ze_stanem(o: dict, stan: str, *, ma_pytania: bool = False, powod: str = "") -> dict:
    """Oferta z kluczem stanu (`stan_klucz`), zakładki (`zakladka`, `zakladki`) i oceny (`ocena_klucz`) do `Filtry.pasuje`."""
    slowo = om.ocena_slowem(o.get("triaz", ""), o.get("powod_odsiewu", ""))
    zak = zakladka(o, stan)
    zbior = {zak} - {"", "pytania"}
    if ma_pytania:
        zbior.add("pytania")
    if ma_pytania or stan in (st.CZEKA, st.ZATRZYMANA) or (
        stan == st.CV_GOTOWE and obl.odczytaj(None, powod)
    ):
        zbior.add("pytania-blokady")
    if stan in STANY_W_TRAKCIE:
        zbior.add("w-trakcie")
    return {
        **o,
        "stan": stan,
        "stan_klucz": klucz(o, stan),
        "zakladka": zak,
        "zakladki": frozenset(zbior),
        "ocena_klucz": om.KLUCZ_OCENY[slowo],
    }
