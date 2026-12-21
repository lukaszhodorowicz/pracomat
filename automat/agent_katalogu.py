"""Rozmowa o katalogu panelu. Model wybiera wyłącznie operacje odczytu."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import time
from pathlib import Path

from automat import agent_oferty as ao
from automat import agent_oferty_wiadomosci as aw
from automat import agent_panel_widok as apw
from automat import (
    harmonogram, obca_tresc, oferta_tresc, oferty_fts, oferty_liczniki,
    oferty_szukaj, postep_pisania, potok_wznowienie, strona_cykl,
)
from automat import oferty_filtry as filtry
from automat import oferty_magazyn as magazyn
from automat.oferty_stan import KLUCZE_STANOW
from automat import stan as st

LIMIT_WYNIKOW = 30
LIMIT_ZATRZYMAN = 5
PRZYKLAD = "Pokaż mi oferty z wczoraj z AI w roli."
ZASADY = (
    "Odpowiadasz krótko po polsku na pytania o katalog ofert i pracę automatu CV Match. "
    "Przy wyszukiwaniu użyj szukaj_ofert, dobierając filtry do pytania. Gdy słowo może być w tytule "
    "lub opisie, możesz wykonać dwa wyszukania. Oba filtry w jednym wywołaniu oznaczają koniunkcję. "
    "Jeśli w pytaniu jest numer konkretnej oferty, użyj pokaz_oferte z numerem podanym przez użytkownika "
    "(tabela/wiersz lub sam wiersz). Gdy po samym numerze wiersza nie uda się wskazać oferty, poproś o pełny numer. "
    "Przy pytaniu, czy coś się teraz pisze, co robi automat, co czeka lub dlaczego stoi, "
    "użyj praca_automatu_teraz. Rozróżniaj pracę w toku, kolejkę i historyczne zatrzymania. "
    "Czas bieżącego kroku jest szacowany. Przyczyny podawaj, gdy wynik je zawiera. "
    "Odwołuj się do wyników narzędzi. Pisz zwykły tekst bez adresów i linków. Panel sam doda linki z wyników. "
    "Gdy użytkownik prosi o zmianę stanu, odrzucenie lub napisanie CV, odeślij go do przycisku na stronie oferty. "
    + obca_tresc.REGULA
)


class NieznanyStan(ValueError):
    """Filtr stanu nie należy do opcji panelu."""


def _pasuje_zrodlo(portal: str, portale: set[str]) -> bool:
    return (
        portal.casefold() in portale
        or filtry.nazwa_portalu(portal).casefold() in portale
    )


def wiersz(o: dict) -> dict:
    tab, nr = int(o["tab"]), int(o["id"])
    return {
        "id": f"{tab}/{nr}",
        "tytul": str(o.get("tytul") or "")[:240],
        "firma": str(o.get("firma") or "")[:160],
        "zrodlo": str(o.get("portal") or "")[:100],
        "data": o.get("dzien", ""),
        "ocena": str(o.get("ocena") or "")[:120],
        "stan": o["stan_klucz"],
        "link": f"oferta/{tab}/{nr}",
    }


def szukaj_ofert(w, *, okres="wszystkie", zrodla=(), ocena_od=None, stany=(),
                 slowa_w_tytule="", slowa_w_opisie="", sortuj="data", limit=LIMIT_WYNIKOW):
    if okres not in {k for k, *_ in filtry.OKRESY} or sortuj not in {"data", "ocena"}:
        raise ValueError("Nieznany okres lub sposób sortowania.")
    if not all(isinstance(s, str) and len(s) <= 200 for s in (slowa_w_tytule, slowa_w_opisie)):
        raise ValueError("Słowa wyszukiwania muszą mieć najwyżej 200 znaków.")
    for lista in (zrodla, stany):
        if not isinstance(lista, (list, tuple)) or len(lista) > 30 or not all(isinstance(s, str) for s in lista):
            raise ValueError("Źródła i stany muszą być listami kluczy.")
    if set(stany).difference(KLUCZE_STANOW):
        raise NieznanyStan("Nieznany klucz stanu. Dozwolone klucze: " + ", ".join(KLUCZE_STANOW) + ".")
    portale = {zrodlo.strip().casefold() for zrodlo in zrodla}
    if type(limit) is not int or (ocena_od is not None and
                                 (type(ocena_od) not in (int, float) or not 0 <= ocena_od <= 100)):
        raise ValueError("Nieprawidłowy limit lub próg oceny.")

    od, do = filtry.zakres_okresu(okres, w.dzis_warszawa)
    opisy = oferty_fts.klucze(w.kon, slowa_w_opisie) if slowa_w_opisie.strip() else None
    tytul = set(filtry.slowa(slowa_w_tytule))
    wyniki = []
    for o in oferty_liczniki.katalog_ofert(w):
        if (
            (od and not od <= o["dzien"] <= do)
            or (portale and not _pasuje_zrodlo(o["portal"], portale))
            or (stany and o["stan_klucz"] not in stany)
            or (ocena_od is not None and filtry.ocena_procent(o) < ocena_od)
            or (opisy is not None and (o["tab"], o["id"]) not in opisy)
            or (tytul and not tytul <= set(filtry.slowa(o["tytul"])))
        ):
            continue
        wyniki.append(o)

    def klucz(o):
        data = (o["dzien"], str(o.get("pobrano") or ""), o["tab"], o["id"])
        return (filtry.ocena_procent(o), *data) if sortuj == "ocena" else data

    wyniki.sort(key=klucz, reverse=True)
    return [wiersz(o) for o in wyniki[:max(1, min(limit, LIMIT_WYNIKOW))]]


def pokaz_oferte(w, *, id: str) -> dict | None:
    numer = oferty_szukaj.numer_oferty(id.strip()) if isinstance(id, str) else None
    if numer is None:
        raise ValueError("Oczekiwano numeru tabeli i wiersza albo samego wiersza.")
    oferty = [o for o in oferty_liczniki.katalog_ofert(w) if oferty_szukaj.pasuje_numer(o, numer)]
    if len(oferty) != 1:
        return None
    o = oferty[0]
    tab, nr = o["tab"], o["id"]
    m = magazyn.oferta(w.kon, tab, nr)
    kat = w.teczki_ofert.get((tab, nr))
    _, opis = oferta_tresc.surowa_tresc_ogloszenia(m, o, kat)
    dane = wiersz(o)
    return {**dane, "opis": opis}


def _oferta_potoku(a):
    tab, nr = a["tab"], a["wiersz"]
    return {
        "id": f"{tab}/{nr}", "link": f"oferta/{tab}/{nr}",
        "tytul": (a["tytul"] or "")[:240], "firma": (a["firma"] or "")[:160],
    }


def _postep_oferty(s, a, teraz):
    kroki = postep_pisania.kroki(s, a["tab"], a["wiersz"])
    biezacy = next((k for k in kroki if k["stan"] == "trwa"), None)
    od = dt.datetime.fromisoformat(biezacy["od_kiedy"]) if biezacy else None
    return {
        **_oferta_potoku(a), "stan": a["stan"],
        "krok": biezacy["krok"] if biezacy else None,
        "nazwa_kroku": biezacy["nazwa"] if biezacy else None,
        "od": od.isoformat() if od else None,
        "podkroki": biezacy["podkroki"] if biezacy else [],
        "czas_s": max(0, int(teraz.timestamp() - od.timestamp())) if od else None,
        "gotowe": sum(k["stan"] == "gotowe" for k in kroki), "razem": len(kroki),
    }


def _zatrzymania(db):
    wpisy = db.execute(
        "SELECT d.tab, d.wiersz, a.tytul, a.firma, d.czas, d.do_stanu, d.powod "
        "FROM decyzje d JOIN aplikacje a ON a.tab=d.tab AND a.wiersz=d.wiersz "
        "WHERE d.akcja='przejscie' AND d.do_stanu IN (?, ?) ORDER BY d.id DESC LIMIT ?",
        (st.ZATRZYMANA, st.DECYZJA, LIMIT_ZATRZYMAN),
    )
    return [
        {**_oferta_potoku(r), "czas": r["czas"], "stan": r["do_stanu"], "powod": r["powod"][:500]}
        for r in wpisy
    ]


def praca_automatu_teraz(w):
    """Stan pisania, kolejka potoku i Dziennik w chwili wywołania."""
    katalog = Path(w.kon["sciezki.stan_db"]).expanduser().parent
    teraz = dt.datetime.fromisoformat(st.teraz())
    kolejka = list(potok_wznowienie.kolejka_potoku(w.s, None, None))
    oczekujace = set(kolejka)
    w_pracy = [
        _postep_oferty(w.s, a, teraz)
        for a in w.aplikacje((st.ZWIAD, st.CV_W_TOKU))
        if (a["tab"], a["wiersz"]) not in oczekujace
    ]
    cykl = w.s.w_zamku(lambda db: strona_cykl.wskaznik(db, katalog))
    ostatni = w.ostatni_cykl or {}
    return {
        "komunikat": "Potok pracuje nad ofertami." if w_pracy else "Teraz nic się nie pisze.",
        "w_pracy": w_pracy,
        "liczba_w_kolejce": len(kolejka),
        "kolejka": [
            {**_oferta_potoku(a), "od": a["zmieniono"], "powod": a["powod"][:500]}
            for tab, nr in kolejka[:LIMIT_WYNIKOW]
            if (a := w.s.aplikacja(tab, nr))
        ],
        "nastepne_szukanie": harmonogram.formatuj_nastepne(*w.nastepne_szukanie),
        "szukanie_w_toku": cykl.tekst if cykl and cykl.trwa else "",
        "bledy_ostatniego_szukania": [b[:500] for b in ostatni.get("bledy", [])],
        "zatrzymania": w.s.w_zamku(_zatrzymania),
    }


def _plik(w):
    return Path(w.kon["sciezki.stan_db"]).expanduser().parent / "agent-oferty" / "katalog.json"


def _historia(plik):
    try:
        dane = json.loads(plik.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return dane if isinstance(dane, list) else []


def _wiadomosci(rozmowa, pytanie):
    historia = [
        {"rola": m["rola"], "tekst": m["tekst"] + (
            "\nPokazane oferty: " + json.dumps(m["oferty"], ensure_ascii=False) if m.get("oferty") else ""
        )}
        for m in rozmowa
    ]
    return aw.do_modelu("", historia, pytanie, ao.LIMIT_HISTORII)[1:]


def _pytanie(w, rozmowa, pytanie):
    znalezione = {}
    poczatek, start = st.teraz(), time.monotonic()
    model = wysilek = powod = ""
    wynik, uzycie = "blad", {}

    def wykonaj(nazwa, argumenty):
        zrodlo = "oferty pracy z katalogu"
        try:
            if nazwa == "szukaj_ofert":
                dane = szukaj_ofert(w, **argumenty)
                for o in dane:
                    znalezione.setdefault(o["id"], o)
            elif nazwa == "pokaz_oferte":
                dane = pokaz_oferte(w, **argumenty)
                if dane:
                    znalezione.setdefault(dane["id"], {k: v for k, v in dane.items() if k != "opis"})
            elif nazwa == "praca_automatu_teraz":
                dane = praca_automatu_teraz(w, **argumenty)
                zrodlo = "bieżący stan i dziennik automatu"
                for sekcja in ("w_pracy", "kolejka", "zatrzymania"):
                    for o in dane[sekcja]:
                        znalezione.setdefault(o["id"], {k: o[k] for k in ("id", "tytul", "firma", "link")})
            else:
                return "Nieznane narzędzie."
        except NieznanyStan as e:
            return str(e)
        except (TypeError, ValueError):
            return "Nieprawidłowe argumenty narzędzia."
        except sqlite3.Error:
            return "Stan automatu jest niedostępny." if nazwa == "praca_automatu_teraz" else "Indeks opisów jest niedostępny."
        return obca_tresc.opakuj(json.dumps(dane, ensure_ascii=False), zrodlo)

    try:
        brama, model, wysilek = ao.bra.brama_etapu(w.kon, ao.ETAP)
        try:
            tekst, uzycie = brama.z_narzedziami(
                "agent_katalogu", ZASADY, _wiadomosci(rozmowa, pytanie),
                model, ao.LIMIT_S, wykonaj,
            )
        except brama.BladModelu as e:
            uzycie = getattr(e, "uzycie", {})
            powod = str(e)
            raise ao.Odmowa(503, ao.BLAD) from e
        if not tekst.strip():
            raise ao.Odmowa(503, "Agent odpowiedział pustą wiadomością.")
        rozmowa.extend((
            {"rola": "Ty", "tekst": pytanie},
            {"rola": "Agent", "tekst": tekst, "oferty": list(znalezione.values())},
        ))
        ao.zapisz_historie(_plik(w), rozmowa)
        wynik = "ok"
    except ao.Odmowa as e:
        powod = powod or e.tekst
        raise
    finally:
        w.s.zapisz_krok(0, 0, {
            "bieg": "agent", "krok": ao.ETAP, "poczatek": poczatek,
            "model": model, "wysilek": wysilek, "czas_s": time.monotonic() - start,
            "wynik": wynik, "powod": f"Katalog ofert {powod}".strip()[:200], "uzycie": uzycie,
        })


def obsluz(w, akcja, pytanie, *, oferta_kontekst: tuple[int, int] | None = None):
    plik = _plik(w)
    blokada = ao.BLOKADY[hash(plik) % len(ao.BLOKADY)]
    with blokada:
        if akcja == "reset":
            plik.unlink(missing_ok=True)
        rozmowa = _historia(plik)
        if akcja == "pytanie":
            if not pytanie or len(pytanie) > ao.LIMIT_PYTANIA:
                return 400, f"Wpisz pytanie o długości od 1 do {ao.LIMIT_PYTANIA} znaków."
            try:
                _pytanie(w, rozmowa, pytanie)
            except ao.Odmowa as e:
                return e.kod, e.tekst
        elif akcja not in ("otworz", "reset"):
            return 400, "Nieznana akcja rozmowy."
    o = (magazyn.oferta(w.kon, *oferta_kontekst) or w.s.aplikacja(*oferta_kontekst) or {}) if oferta_kontekst else {}
    oferta_id = str(int(oferta_kontekst[1])) if oferta_kontekst else ""
    liczba_ofert, chipy, przyklady = apw.dane_katalogu(w, oferta_kontekst)
    return 200, apw.zawartosc_panelu(
        str(o.get("tytul") or ""), rozmowa, chipy, firma=str(o.get("firma") or ""),
        id_tytulu="cv-agent-tytul" if oferta_kontekst else "cv-agent-katalog-tytul",
        pole="Zapytaj o oferty lub pracę automatu…", zakres="katalog", oferta_id=oferta_id,
        akcja_form="agent-katalogu", liczba_ofert=liczba_ofert, przyklady=przyklady,
    )
