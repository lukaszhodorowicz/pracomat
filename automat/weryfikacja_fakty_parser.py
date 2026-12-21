"""Parser odpowiedzi `cv-filtr-faktow`: listy numerowane, tabele Markdown, układ mieszany i podwójne werdykty."""

from __future__ import annotations

import re
from pathlib import Path

from automat import rozstrzygniecia as roz
from automat.weryfikacja_fakty_cytaty import dopasuj_cytat_teczki
from automat.weryfikacja_fakty_klauzule import (
    RX_STRZALKA_WERDYKTU,
    czyste_cytaty,
    zbuduj_rekord,
    zbuduj_z_klauzul,
)
from automat.weryfikacja_fakty_propozycja import dopasuj_propozycje
from automat.weryfikacja_fakty_tekst import (
    RX_POTWIERDZONE_KLAUZULA,
    RX_WIELE_MIEJSC,
    _RX_BLAD_WIELKIE,
    czy_linia_zarzutu as czy_linia_zarzutu,
    mapuj_dokument,
    oczysc_markdown as oczysc_markdown,
    podziel_komorki_tabeli,
    skroc_po_slowach as skroc_po_slowach,
    wszystkie_cytaty,
    wybierz_cytat,
    wyciagnij_plik_i_linie,
    wyciagnij_propozycje,
    wytnij_czesc_bledna,
    wytnij_czesc_potwierdzona,
)
from automat.weryfikacja_wzorce import (
    _RX_CYTAT_DOKUMENTU,
    _RX_NAGLOWEK_DOK,
    _RX_POZYCJA,
    _RX_PROPOZYCJA,
    _RX_WERDYKT_FAKT,
    _RX_WERDYKT_LINIA,
)

_RX_ZAPYTANIA_NAGL = re.compile(
    r"^(?:#+\s*)?\*{0,2}ZAPYTANIA\s+WYKONANE\*{0,2}(?:\s*(?:[:—–-].*|\([^)]*\)))?\s*\*{0,2}\s*$",
    re.IGNORECASE,
)
_RX_KONIEC_SEKCJI_LISTY = re.compile(
    r"^(?:```|---|[*]{2}Gdzie wracają|POPRAWKI WRACAJĄ|[*]{2}Czego nie|[*]{2}Poprawk[ia]\s|NIEZWERYFIKOWANE:|JAK-APLIKOWAC\.md:)",
    re.IGNORECASE,
)
_RX_PUNKT_NIEPONUMEROWANY = re.compile(r"^[-*•]\s+")


def _podziel_segmenty_bledow(tekst: str) -> list[str]:
    traf = list(_RX_BLAD_WIELKIE.finditer(tekst or ""))
    if len(traf) < 2:
        return []
    return [
        tekst[traf[i].start() : (traf[i + 1].start() if i + 1 < len(traf) else len(tekst))].strip()
        for i in range(len(traf))
    ]


def _zbuduj_z_tabeli(komorki: list[str], dok: str, plik_dok: str, dane: Path | None) -> list[dict]:
    start = 1 if len(komorki) >= 3 and re.fullmatch(r"\d+\.?", komorki[0]) else 0
    cytat_kol = komorki[start]
    werdykt_kol = " ".join(komorki[start + 1 :]).strip()
    if not cytat_kol.strip():
        return []
    cytaty_kol = czyste_cytaty(cytat_kol)
    if RX_STRZALKA_WERDYKTU.search(werdykt_kol):
        return zbuduj_z_klauzul(werdykt_kol, dok, plik_dok, dane, wczesniejsze_start=cytaty_kol)

    czesc_bledna = wytnij_czesc_bledna(werdykt_kol)
    if not czesc_bledna:
        return []
    ma_potw = "POTWIERDZONE" in werdykt_kol.upper()
    czesc_potw = wytnij_czesc_potwierdzona(werdykt_kol)

    if len(cytaty_kol) >= 2 and (segmenty := _podziel_segmenty_bledow(czesc_bledna)):
        dopasowania = [
            (wybierz_cytat(cytat_kol, seg, wyciagnij_propozycje(seg), czesc_potw), seg)
            for seg in segmenty
        ]
        if len({c for c, _ in dopasowania if c}) >= 2:
            wynik = []
            for cyt, seg in dopasowania:
                seg_cz = wytnij_czesc_bledna(seg) or seg
                prop = wyciagnij_propozycje(seg_cz)
                pb, lb = wyciagnij_plik_i_linie(seg_cz, dane)
                if not pb:
                    pb, lb = wyciagnij_plik_i_linie(werdykt_kol, dane)
                inne = [c for c in cytaty_kol if c != cyt]
                if rec := zbuduj_rekord(dok, plik_dok, cyt, seg_cz, prop, pb, lb, ma_potwierdzone=ma_potw, inne_cytaty=inne):
                    wynik.append(rec)
            return wynik

    prop_raw = wyciagnij_propozycje(czesc_bledna)
    pb, lb = wyciagnij_plik_i_linie(czesc_bledna, dane)
    if not pb:
        pb, lb = wyciagnij_plik_i_linie(werdykt_kol, dane)

    if len(cytaty_kol) >= 2 and not ma_potw and RX_WIELE_MIEJSC.search(werdykt_kol):
        return [
            rec for c in cytaty_kol
            if (rec := zbuduj_rekord(dok, plik_dok, c, czesc_bledna, prop_raw, pb, lb, ma_potwierdzone=False))
        ]

    sporna = wybierz_cytat(cytat_kol, czesc_bledna, prop_raw, czesc_potw)
    inne = [c for c in cytaty_kol if c != sporna]
    rec = zbuduj_rekord(dok, plik_dok, sporna, czesc_bledna, prop_raw, pb, lb, ma_potwierdzone=ma_potw, inne_cytaty=inne)
    return [rec] if rec else []


def _wyciagnij_baze_listy(linie: list[str], dane: Path | None) -> tuple[str, str, int | None, str]:
    baza_linie, propozycja = [], ""
    plik_bazy, linia_bazy = "", None
    for l in linie[1:]:
        s = l.strip()
        if not s or s.upper().startswith("ZAPYTANIA WYKONANE") or s.startswith("- Zapytania:"):
            continue
        if m_p := _RX_PROPOZYCJA.search(s):
            cyt = wszystkie_cytaty(m_p.group(1)) or wszystkie_cytaty(s)
            propozycja = oczysc_markdown(cyt[-1] if cyt else m_p.group(1).strip().strip("„”\""), zamien_kreske=True)
            continue
        cz = re.sub(r"^(?:[-•→]\s*)?(?:Kandydaci odrzuceni:\s*)?", "", s).strip()
        cz = cz[1:-1].strip() if cz.startswith("(") and cz.endswith(")") else cz
        cz = re.sub(r"\s*Pozostali kandydaci dotyczą innych tematów\.?", "", cz).strip()
        if cz:
            baza_linie.append(oczysc_markdown(cz, zamien_kreske=True))
        if not plik_bazy:
            plik_bazy, linia_bazy = wyciagnij_plik_i_linie(s, dane)
    cytat_bazy = " ".join(baza_linie).strip()
    if not plik_bazy:
        plik_bazy, linia_bazy = wyciagnij_plik_i_linie(cytat_bazy, dane)
    return cytat_bazy, plik_bazy, linia_bazy, propozycja


def _zbuduj_z_listy(linie: list[str], dok: str, plik_dok: str, dane: Path | None) -> list[dict]:
    calosc = "\n".join(linie)
    bez_nr = re.sub(r"^\s*(?:\*{1,2})?\d+\.\s*", "", calosc)
    if not _RX_CYTAT_DOKUMENTU.search(calosc) and RX_STRZALKA_WERDYKTU.search(bez_nr):
        return zbuduj_z_klauzul(bez_nr, dok, plik_dok, dane, baza_fn=lambda: _wyciagnij_baze_listy(linie, dane))

    m_w = _RX_WERDYKT_FAKT.search(calosc)
    if not m_w:
        return []
    przed = calosc[: m_w.start()]
    dokument = _RX_CYTAT_DOKUMENTU.search(przed)
    cytaty = wszystkie_cytaty(dokument.group(1) if dokument else przed)
    sporna = oczysc_markdown(cytaty[0], zamien_kreske=False) if cytaty else oczysc_markdown(
        re.sub(r"^\s*(?:\*{1,2})?\d+\.\s*", "", przed).strip(" *—–-"), zamien_kreske=False
    )
    if not sporna:
        return []
    uwaga_raw = f"{m_w.group(1).upper()}{m_w.group(2).rstrip('.* ')}".strip()
    uwaga = oczysc_markdown(RX_POTWIERDZONE_KLAUZULA.sub("", uwaga_raw), zamien_kreske=True)
    cytat_bazy, plik_bazy, linia_bazy, prop_raw = _wyciagnij_baze_listy(linie, dane)
    if not prop_raw:
        prop_raw = wyciagnij_propozycje(calosc[m_w.start() :])
    if not plik_bazy:
        plik_bazy, linia_bazy = wyciagnij_plik_i_linie(calosc[m_w.start() :], dane)
    rec = zbuduj_rekord(
        dok, plik_dok, sporna, uwaga, prop_raw, plik_bazy, linia_bazy,
        uwaga_filtra=uwaga, cytat_bazy=cytat_bazy or uwaga, ma_potwierdzone="POTWIERDZONE" in calosc.upper(),
    )
    return [rec] if rec else []


def _zbierz_elementy(tekst: str) -> tuple[list[tuple[str, str, str, list[str], list[int]]], list[tuple[int, str]]]:
    czysty = roz.usun_wstep_procedury(tekst)
    dok, plik_dok = "CV", "cv-dopasowane.md"
    elementy: list[tuple[str, str, str, list[str], list[int]]] = []
    biez: list[str] | None = None
    biez_idx: list[int] = []
    biez_dok, biez_plik = dok, plik_dok
    w_zapytaniach = False
    poza_zapytaniami: list[tuple[int, str]] = []

    def zamknij():
        nonlocal biez, biez_idx
        if biez:
            elementy.append(("lista", biez_dok, biez_plik, biez, biez_idx))
            biez, biez_idx = None, []

    linie = czysty.splitlines()
    for i, linia in enumerate(linie):
        s = linia.strip()
        if not s:
            continue
        if _RX_WERDYKT_LINIA.match(s) or _RX_KONIEC_SEKCJI_LISTY.match(s):
            zamknij()
            continue
        if not linia[:1].isspace() and _RX_ZAPYTANIA_NAGL.match(s):
            zamknij()
            w_zapytaniach = True
            continue
        if m_d := _RX_NAGLOWEK_DOK.match(s):
            zamknij()
            w_zapytaniach = False
            dok, plik_dok = mapuj_dokument(m_d.group(1) or m_d.group(2) or "")
            continue
        if w_zapytaniach:
            continue
        poza_zapytaniami.append((i, linia))
        if (kom := podziel_komorki_tabeli(s)) is not None:
            zamknij()
            nast = linie[i + 1].strip() if i + 1 < len(linie) else ""
            if kom and podziel_komorki_tabeli(nast) != []:
                elementy.append(("tabela", dok, plik_dok, kom, [i]))
            continue
        if _RX_POZYCJA.match(linia):
            zamknij()
            biez, biez_idx, biez_dok, biez_plik = [linia], [i], dok, plik_dok
        elif biez is not None:
            if _RX_PUNKT_NIEPONUMEROWANY.match(linia) and czy_linia_zarzutu(linia) and any(czy_linia_zarzutu(x) for x in biez):
                zamknij()
                continue
            biez.append(linia)
            biez_idx.append(i)
    zamknij()
    return elementy, poza_zapytaniami


def policz_linie_zarzutu(tekst: str) -> int:
    """Liczy linie zarzutu poza sekcją `ZAPYTANIA WYKONANE` (do kontroli kompletności ponowienia)."""
    _, poza_zapytaniami = _zbierz_elementy(tekst)
    return sum(1 for _, linia in poza_zapytaniami if czy_linia_zarzutu(linia))


def analizuj_pozycje_faktow(tekst: str, *, dane: Path | None = None) -> tuple[list[dict], list[str]]:
    """Rozkłada odpowiedź filtra na surowe pozycje i zwraca linie zarzutu, których parser nie pokrył żadną pozycją."""
    elementy, poza_zapytaniami = _zbierz_elementy(tekst)
    pozycje: list[dict] = []
    pokryte_idx: set[int] = set()
    for rodzaj_el, dok_b, plik_b, dane_el, indeksy in elementy:
        poz_el = (
            _zbuduj_z_tabeli(dane_el, dok_b, plik_b, dane)
            if rodzaj_el == "tabela"
            else _zbuduj_z_listy(dane_el, dok_b, plik_b, dane)
        )
        if poz_el:
            pozycje.extend(poz_el)
            pokryte_idx.update(indeksy)
    nierozlozone = [linia for idx, linia in poza_zapytaniami if idx not in pokryte_idx and czy_linia_zarzutu(linia)]
    return pozycje, nierozlozone


def parsuj_pozycje_faktow(
    tekst: str,
    *,
    krok: str = "weryfikacja",
    dane: Path | None = None,
    istniejace: list[dict] = (),
    start_nr: int = 1,
    kat: Path | None = None,
) -> list[dict]:
    """Wyciąga z odpowiedzi `cv-filtr-faktow` (lista, tabela lub układ mieszany) pozycje PRZEKŁAMANE i BRAK POKRYCIA."""
    surowe, _ = analizuj_pozycje_faktow(tekst, dane=dane)
    wynik, widziane, nr = [], set(), start_nr
    for poz in surowe:
        sporna, prop, cytat_bazy, uwaga, dod = dopasuj_cytat_teczki(poz, kat, dopasuj_propozycje)
        klucz = (poz["plik"], roz.normalizuj_tekst(sporna))
        if klucz in widziane or roz.czy_rozstrzygniete_zdanie(list(istniejace), poz["dokument"], sporna, plik=poz["plik"]):
            continue
        widziane.add(klucz)
        wynik.append(
            roz.utworz(
                id=f"{krok}-{nr}",
                krok=krok,
                zrodlo="cv-filtr-faktow",
                rodzaj="fakt",
                dokument=poz["dokument"],
                plik=poz["plik"],
                sporna_rzecz=sporna,
                z_czym_sie_kloci={
                    "cytat_bazy": cytat_bazy,
                    "plik_bazy": poz["plik_bazy"],
                    "linia_bazy": poz["linia_bazy"],
                    "uwaga_filtra": uwaga,
                },
                propozycja=prop,
                odpowiedzi=roz.odpowiedzi_dla_faktu(prop),
                pole_wlasne=True,
                dodatkowe=dod or None,
            )
        )
        nr += 1
    return wynik
