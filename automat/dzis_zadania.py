"""Przydział ofert do sekcji Dziś i zliczanie wyników odsiewu."""

from datetime import timedelta

from automat import oferty_filtry as of, oferty_magazyn as om, stan as st

STANY_BLOKAD = (st.ZATRZYMANA, st.CZEKA, st.DECYZJA)


def starsza(w, o):
    return (o.get("dzien") or "") < (w.dzis_warszawa - timedelta(days=1)).isoformat()


def moze_byc_nowa(o):
    return (
        o["stan"] in (st.NOWA, st.POMINIETA)
        and o["ocena_klucz"] == "pasuje"
        and of.ocena_procent(o) >= 0
        and not om.zajeta(o)
        and o["zakladka"] != "odlozone"
    )


def zadania(w, katalog, karty) -> dict:
    """Przydziel każdą ofertę do najwyżej jednej sekcji listy zadań."""
    wynik = {k: [] for k in ("gotowe", "blokady", "nowe", "potwierdzenia", "starsze")}
    dzis = w.dzis_warszawa.isoformat()
    for o in katalog:
        stany = o["zakladki"]
        if o["stan"] in (st.CV_GOTOWE, st.PROBA):
            wynik["gotowe"].append(o)
        elif "pytania" in stany or o["stan"] in STANY_BLOKAD:
            wynik["blokady"].append(o)
        elif o["zalegla"]:
            wynik["starsze"].append(o)
        elif ("decyzja" in stany or moze_byc_nowa(o)) and not starsza(w, o) and o.get("dzien", "") <= dzis:
            karta = karty[(o["tab"], o["id"])]
            if o["ocena_klucz"] == "do-potwierdzenia":
                wynik["potwierdzenia"].append(karta)
            elif o["ocena_klucz"] == "pasuje" and of.ocena_procent(o) >= 0:
                wynik["nowe"].append(karta)
    return wynik


def grupa_lejka(o) -> str:
    ocena = o["ocena_klucz"]
    if ocena in ("nie-pasuje", "do-potwierdzenia"):
        return ocena
    if of.ocena_procent(o) >= 0:
        return "ocenione"
    return ""


def lejek(w, katalog) -> dict:
    dzis = w.dzis_warszawa.isoformat()
    prog = of.progi_oceny(w.kon)[1]
    wynik = dict(odpadlo=0, potwierdzenia=0, ocenione=0, ponad=0)
    klucze = {"nie-pasuje": "odpadlo", "do-potwierdzenia": "potwierdzenia", "ocenione": "ocenione"}
    for o in katalog:
        if o["dzien"] == dzis and (grupa := o["lejek"]):
            wynik[klucze[grupa]] += 1
            wynik["ponad"] += grupa == "ocenione" and of.ocena_procent(o) >= prog
    return wynik
