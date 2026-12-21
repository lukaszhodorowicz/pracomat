"""Jedno źródło liczenia ofert w stanach i wspólny katalog ofert dla menu, ekranu Dziś, kafelków i `/oferty`.

Łączy oferty z magazynu (`oferty.db`), aplikacje ze `stan.db` (stan ze `stan.db` zawsze ma pierwszeństwo przed
magazynem, także gdy wiersza nie ma w magazynie) oraz ostatni bieg wyboru. Licznik „Czeka na Twoje odpowiedzi”
obejmuje aktywne oferty z otwartymi pytaniami (`pytania.md`) albo
otwartymi rozstrzygnięciami (`rozstrzygniecia.json`).
"""

from __future__ import annotations

import re
from pathlib import Path

from automat import (
    dzis_zadania,
    odlozone,
    ogloszenie_wygaslo as ogw,
    oferty_filtry as of,
    oferty_magazyn as om,
    oferty_stan as ostan,
    rozstrzygniecia as roz,
    stan as st,
)
from odsiew.nieocenione import nieoceniona

STANY_WYSLANE = (st.WYSLANA, st.WYSLANA_NIEPOTW)
STANY_AKTYWNE_PYTANIA = tuple(
    s for s in st.PRZEJSCIA if s not in (st.NOWA, st.POMINIETA, st.ODRZUCONA, st.WYSLANA, st.WYSLANA_NIEPOTW)
)
RX_SCORE_MD = re.compile(r"\*\*Score:\s*(\d+(?:[.,]\d+)?)\s*%\*\*|\bScore:\s*(\d+(?:[.,]\d+)?)\s*%", re.I)
RX_DATA_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


def ocena_z_pliku(kat: Path | None) -> float:
    """Odczytuje wynik procentowy z `ocena.md` w teczce; brak pliku lub wyniku daje -1."""
    plik = kat / "ocena.md" if kat else None
    if not plik or not plik.is_file():
        return -1.0
    try:
        m = RX_SCORE_MD.search(plik.read_text(encoding="utf-8"))
    except OSError:
        return -1.0
    return float((m.group(1) or m.group(2)).replace(",", ".")) if m else -1.0


def _wynik_biegu(w) -> dict:
    bieg = w.s.ostatni_bieg()
    if bieg and isinstance(bieg.get("wynik"), dict):
        return bieg["wynik"]
    return {"kolejka": [], "pominiete": [], "do_potwierdzenia": [], "nieocenione": [], "data": "", "liczby": {}}


def _mapa_biegu(w) -> dict[tuple[int, int], dict]:
    wynik = _wynik_biegu(w)
    mapa: dict[tuple[int, int], dict] = {}
    for klucz in ("kolejka", "do_potwierdzenia", "pominiete", "nieocenione"):
        for o in wynik.get(klucz, []):
            mapa.setdefault((int(o["tab"]), int(o["id"])), o)
    return mapa


def otwarte_pytania_lub_rozstrzygniecia(w) -> frozenset[tuple[int, int]]:
    """Zbiór `(tab, wiersz)` ofert z otwartymi pytaniami (`pytania.md`) albo rozstrzygnięciami (`rozstrzygniecia.json`)."""
    zapisane = getattr(w, "_otwarte_pytania_oferty", None)
    if zapisane is not None:
        return zapisane
    zbior: set[tuple[int, int]] = set()
    apki = w.s.wszystkie_aplikacje()
    wyniki = w.wyniki
    if wyniki.is_dir():
        for o in w.pytania_ofert:
            if any(p["stan"] in ("nowe", "propozycja") for p in o["pytania"]):
                zbior.add((int(o["tab"]), int(o["wiersz"])))
        for a in apki:
            if a["stan"] not in STANY_AKTYWNE_PYTANIA:
                continue
            kl = (int(a["tab"]), int(a["wiersz"]))
            if kl in zbior:
                continue
            kat = w.teczki_ofert.get(kl)
            if kat and roz.policz_otwarte(kat) > 0:
                zbior.add(kl)
    w._otwarte_pytania_oferty = frozenset(zbior)
    return w._otwarte_pytania_oferty


_POLA_OFERTY = (
    "job_id", "lokalizacja", "salary", "work_mode", "triaz", "posted",
    "powod_odsiewu", "kanal_url", "zrodlo", "kryteria",
    "industry", "employment_type", "seniority",
)


def _oferta_z_aplikacji(w, a: dict, b: dict) -> dict:
    """Buduje słownik oferty dla wiersza ze `stan.db`, którego nie ma w magazynie `oferty.db`."""
    tab, wid = int(a["tab"]), int(a["wiersz"])
    pobrano = str(b.get("pobrano") or a.get("utworzono") or a.get("zmieniono") or "")
    kat = w.teczki_ofert.get((tab, wid)) if a["stan"] in STANY_AKTYWNE_PYTANIA else None
    ocena = b.get("ocena", "")
    if not ocena and kat and (oc_n := ocena_z_pliku(kat)) >= 0:
        ocena = f"{round(oc_n)}%"
    o = {
        "tab": tab, "id": wid, "pobrano": pobrano, "ocena": ocena, "status": "",
        "tytul": a.get("tytul") or b.get("tytul", ""),
        "firma": a.get("firma") or b.get("firma", ""),
        "url": a.get("url") or b.get("url", ""),
        **{p: b.get(p, "") for p in _POLA_OFERTY},
    }
    o["portal"], o["dzien"] = of.portal(o), of.dzien_znalezienia(pobrano)
    return o


def _oferta_z_biegu(surowa: dict, domyslny_triaz: str) -> dict:
    pobrano = str(surowa.get("pobrano") or surowa.get("posted") or "")
    o = {
        "tab": int(surowa["tab"]), "id": int(surowa["id"]), "pobrano": pobrano,
        "tytul": surowa.get("tytul", ""), "firma": surowa.get("firma", ""), "url": surowa.get("url", ""),
        "ocena": surowa.get("ocena", ""), "status": surowa.get("status", ""),
        **{p: surowa.get(p, "") for p in _POLA_OFERTY},
        "triaz": surowa.get("triaz") or domyslny_triaz,
    }
    o["portal"], o["dzien"] = of.portal(o), of.dzien_znalezienia(pobrano)
    return o


def katalog_ofert(w) -> list[dict]:
    """Wspólna lista wszystkich ofert (`oferty.db` ∪ `stan.db` ∪ `ostatni_bieg`); `stan.db` ma pierwszeństwo."""
    zapisane = getattr(w, "_katalog_ofert", None)
    if zapisane is not None:
        return zapisane
    apki_lista = w.s.wszystkie_aplikacje()
    apki = {(int(a["tab"]), int(a["wiersz"])): a for a in apki_lista}
    otwarte_pyt = otwarte_pytania_lub_rozstrzygniecia(w)
    bieg_mapa = _mapa_biegu(w)
    bieg = _wynik_biegu(w)
    domyslne_triaze = {
        (int(o["tab"]), int(o["id"])): dom
        for klucz, dom in (
            ("do_potwierdzenia", "DO_POTWIERDZENIA"), ("kolejka", "KANDYDAT"), ("pominiete", "KANDYDAT"),
        )
        for o in bieg.get(klucz, [])
        if klucz != "do_potwierdzenia" or not nieoceniona(o.get("triaz"), o.get("powod_odsiewu"))
    }
    widziane: set[tuple[int, int]] = set()
    wynik: list[dict] = []

    for o in om.oferty_widoku(w):
        kl = (int(o["tab"]), int(o["id"]))
        widziane.add(kl)
        a = apki.get(kl)
        stan = a["stan"] if a else st.NOWA
        if a and not o.get("dzien"):
            o = {**o, "dzien": of.dzien_znalezienia(a["utworzono"])}
        if kl in domyslne_triaze:
            z_biegu = _oferta_z_biegu(bieg_mapa[kl], domyslne_triaze[kl])
            o = {**z_biegu, **{k: v for k, v in o.items() if v is not None and v != ""}}
        wynik.append(ostan.ze_stanem(o, stan, ma_pytania=kl in otwarte_pyt, powod=(a or {}).get("powod", "")))

    for a in sorted(apki_lista, key=lambda x: str(x.get("zmieniono") or ""), reverse=True):
        kl = (int(a["tab"]), int(a["wiersz"]))
        if kl in widziane:
            continue
        widziane.add(kl)
        o = _oferta_z_aplikacji(w, a, bieg_mapa.get(kl, {}))
        wynik.append(ostan.ze_stanem(o, a["stan"], ma_pytania=kl in otwarte_pyt, powod=a.get("powod", "")))

    for klucz_biegu, dom_triaz, dom_stan in (
        ("kolejka", "KANDYDAT", st.NOWA),
        ("do_potwierdzenia", "DO_POTWIERDZENIA", st.NOWA),
        ("pominiete", "KANDYDAT", st.POMINIETA),
    ):
        for surowa in bieg.get(klucz_biegu, []):
            if klucz_biegu == "do_potwierdzenia" and nieoceniona(surowa.get("triaz"), surowa.get("powod_odsiewu")):
                continue
            if klucz_biegu == "pominiete" and str(surowa.get("powod") or "").startswith("już w toku"):
                continue
            kl = (int(surowa["tab"]), int(surowa["id"]))
            if kl in widziane:
                continue
            widziane.add(kl)
            o = _oferta_z_biegu(surowa, dom_triaz)
            wynik.append(ostan.ze_stanem(o, dom_stan, ma_pytania=kl in otwarte_pyt))

    odlozone_wpisy = odlozone.wpisy(w.s)
    migawki = odlozone.migawki(w.s)
    for kl, migawka in migawki.items():
        if kl not in widziane:
            wynik.append(ostan.ze_stanem(migawka, st.NOWA))
    for o in wynik:
        kl = (o["tab"], o["id"])
        o["ocena_klucz"] = om.KLUCZ_OCENY[om.ocena_oferty(o, w.kon)]
        czeka_na_wybor = (
            o["stan"] in (st.NOWA, st.POMINIETA)
            and ("decyzja" in o["zakladki"] or dzis_zadania.moze_byc_nowa(o))
        )
        if odlozone_wpisy.get(kl) and czeka_na_wybor:
            o.update(zakladka="odlozone", zakladki=frozenset({"odlozone"}), stan_klucz="odlozona")
        o["zalegla"] = czeka_na_wybor and not odlozone_wpisy.get(kl) and dzis_zadania.starsza(w, o)
        o["lejek"] = dzis_zadania.grupa_lejka(o)
    w._katalog_ofert = wynik
    return wynik


def _klucz_sortu_dzis(o: dict) -> tuple:
    dzien = o.get("dzien") or ""
    dzien_num = int(dzien.replace("-", "")) if RX_DATA_ISO.fullmatch(dzien) else 0
    return (o["wygaslo"], -o["ocena_num"], -dzien_num, -o["tab"], -o["id"])


def oferty_dzis(w, *, z_pominietymi=False) -> list[dict]:
    """Pozycje zakładki „Do decyzji” w formacie kart ekranu Dziś."""
    aplikacje = {
        (a["tab"], a["wiersz"]): a for a in w.s.wszystkie_aplikacje()
        if a["stan"] in (st.DECYZJA, st.PROBA)
    }
    bieg = _mapa_biegu(w)
    lista = []
    for o in katalog_ofert(w):
        if "decyzja" not in o["zakladki"] and not (z_pominietymi and dzis_zadania.moze_byc_nowa(o)):
            continue
        tab, wid = o["tab"], o["id"]
        a = aplikacje.get((tab, wid))
        kat = w.teczki_ofert.get((tab, wid))
        oc = of.ocena_procent(o)
        karta = {
            **bieg.get((tab, wid), {}),
            **o,
            "ocena_num": oc if oc >= 0 or not a else ocena_z_pliku(kat),
            "rodzaj": (
                "aplikacja" if a else
                "do_potwierdzenia" if o["ocena_klucz"] == "do-potwierdzenia" else "kolejka"
            ),
            "aplikacja": a,
            "teczka": kat,
            "klucz_id": f"{tab}-{wid}",
        }
        karta["wygaslo"] = ogw.wygaslo(karta)
        lista.append(karta)
    return sorted(lista, key=_klucz_sortu_dzis)


def zadania_dzis(w) -> dict:
    if getattr(w, "_zadania_dzis", None) is None:
        karty = {(o["tab"], o["id"]): o for o in oferty_dzis(w, z_pominietymi=True)}
        wynik = dzis_zadania.zadania(w, katalog_ofert(w), karty)
        for klucz in ("nowe", "potwierdzenia"):
            wynik[klucz].sort(key=_klucz_sortu_dzis)
        w._zadania_dzis = wynik
    return w._zadania_dzis


def lejek_dzis(w) -> dict:
    return dzis_zadania.lejek(w, katalog_ofert(w))


def policz(w) -> dict:
    """Jedna funkcja liczenia ofert w stanach dla menu, nagłówka Dziś, kafelków i zakładek `/oferty`."""
    zapisane = getattr(w, "_liczniki_ofert", None)
    if zapisane is not None:
        return zapisane
    katalog = katalog_ofert(w)
    zakladki = {kl: 0 for kl, _ in ostan.ZAKLADKI}
    for z in katalog:
        zakladki[""] += 1
        for kl in z["zakladki"]:
            if kl in zakladki:
                zakladki[kl] += 1
    apki = w.s.wszystkie_aplikacje()
    stany = {s: 0 for s in st.PRZEJSCIA}
    for a in apki:
        stany[a["stan"]] = stany.get(a["stan"], 0) + 1
    wyslane_dzis = sum(1 for a in apki if a["stan"] in STANY_WYSLANE and w.dzisiaj(a))
    wynik = {
        "wszystkie": len(katalog),
        "nieocenione": sum(o["stan_klucz"] == "nieoceniona" for o in katalog),
        "stany": stany,
        "zakladki": zakladki,
        "do_decyzji_dzis": sum(len(lista) for kl, lista in zadania_dzis(w).items() if kl != "starsze"),
        "cv_gotowe": zakladki["gotowe"],
        "wyslane": stany[st.WYSLANA] + stany[st.WYSLANA_NIEPOTW],
        "wyslane_dzis": wyslane_dzis,
    }
    w._liczniki_ofert = wynik
    return wynik
