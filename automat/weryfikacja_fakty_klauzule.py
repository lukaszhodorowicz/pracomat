"""Podział pozycji `cv-filtr-faktow` na klauzule werdyktowe (`cytat → WERDYKT`) i budowanie rekordów zarzutów."""

from __future__ import annotations

import re
from pathlib import Path

from automat.weryfikacja_fakty_propozycja import dopasuj_propozycje, zawez_do_blednego_zdania
from automat.weryfikacja_fakty_tekst import (
    RX_WIELE_MIEJSC,
    _RX_CYTAT_ROZSZERZONY,
    oczysc_markdown,
    wszystkie_cytaty,
    wybierz_cytat,
    wyciagnij_plik_i_linie,
    wyciagnij_propozycje,
    wytnij_czesc_bledna,
    wytnij_czesc_potwierdzona,
)

_SKROTY = {
    "np.", "m.in.", "itp.", "itd.", "ok.", "dr.", "r.", "sp.", "o.o.", "ul.",
    "tys.", "mln.", "vs.", "etc.", "e.g.", "i.e.", "mr.", "ms.", "inc.", "ltd.",
}
RX_STRZALKA_WERDYKTU = re.compile(
    r"(?:→|->)\s*\*{0,2}(POTWIERDZONE|PRZEKŁAMANE|BRAK POKRYCIA|NIEZWERYFIKOWANE|SPRZECZNOŚĆ BAZY)\b",
    re.IGNORECASE,
)


def pierwsze_zdanie(tekst: str) -> str:
    """Zwraca pierwsze zdanie z opisu uwagi (do skróconego pola `uwaga_filtra`)."""
    m = re.match(r"^([^.\n]+(?:\.)?)", tekst.strip())
    return (m.group(1) if m else tekst).strip()


def czyste_cytaty(tekst: str) -> list[str]:
    """Zwraca wszystkie cytaty z tekstu po zdjęciu Markdowna bez ruszania znaku `|` wewnątrz cytatu."""
    return [c for c in (oczysc_markdown(x, zamien_kreske=False) for x in wszystkie_cytaty(tekst)) if c]


def _podziel_ogon_i_podmiot(mid: str) -> tuple[str, str]:
    """Rozdziela tekst między dwoma strzałkami werdyktu na ogon poprzedniego opisu i podmiot kolejnego werdyktu."""
    granice: list[int] = []
    w_pl, w_en = False, False
    n = len(mid)
    for i, ch in enumerate(mid):
        if ch in "„“":
            w_pl = True
        elif ch == "”" and w_pl:
            w_pl = False
        elif ch == '"' and not w_pl:
            w_en = not w_en
        elif not w_pl and not w_en:
            if ch == "\n":
                granice.append(i + 1)
            elif ch in ".!?" and (i + 1 == n or mid[i + 1].isspace()):
                pref = mid[: i + 1].rstrip()
                ost = pref.rsplit(" ", 1)[-1].casefold()
                if ost not in _SKROTY and not pref.casefold().endswith(".md"):
                    granice.append(i + 1)
    for g in reversed(granice):
        if mid[g:].strip():
            return mid[:g].strip(), mid[g:].strip()
    if m_q := _RX_CYTAT_ROZSZERZONY.search(mid):
        return mid[: m_q.start()].strip(), mid[m_q.start() :].strip()
    return "", mid.strip()


def podziel_klauzule_werdyktu(tekst: str) -> list[tuple[str, str, str]]:
    """Dzieli tekst z wieloma strzałkami werdyktów na listę `(podmiot, etykieta_werdyktu, cialo_od_werdyktu)`."""
    traf = list(RX_STRZALKA_WERDYKTU.finditer(tekst or ""))
    if not traf:
        return []
    podmioty = [tekst[: traf[0].start()].strip()]
    ogony: list[str] = []
    for i in range(len(traf) - 1):
        ogon, podm = _podziel_ogon_i_podmiot(tekst[traf[i].end() : traf[i + 1].start()])
        ogony.append(ogon)
        podmioty.append(podm)
    ogony.append(tekst[traf[-1].end() :].strip())
    return [
        (podmioty[i], m.group(1).upper(), f"{m.group(1).upper()} {ogony[i]}".strip() if ogony[i] else m.group(1).upper())
        for i, m in enumerate(traf)
    ]


def _rozwin_cytat_ze_wczesniejszych(cytat: str, wczesniejsze: list[str]) -> tuple[str, list[str]]:
    """Gdy cytat przy błędzie to słowo/fraza będąca częścią jednego z wcześniejszych cytatów, zwraca ten cytat."""
    wzor = re.compile(rf"(?<!\w){re.escape(cytat)}(?!\w)", re.IGNORECASE)
    pasujace = [c for c in wczesniejsze if c.casefold() != cytat.casefold() and wzor.search(c)]
    if len(pasujace) == 1:
        wybrany = pasujace[0]
        return wybrany, [c for c in wczesniejsze if c != wybrany]
    return cytat, list(wczesniejsze)


def zbuduj_rekord(
    dok: str,
    plik_dok: str,
    sporna_raw: str,
    czesc_bledna: str,
    propozycja_raw: str,
    plik_bazy: str,
    linia_bazy: int | None,
    *,
    uwaga_filtra: str = "",
    cytat_bazy: str = "",
    ma_potwierdzone: bool = False,
    inne_cytaty: list[str] | tuple[str, ...] = (),
) -> dict | None:
    """Buduje pojedynczy słownik pozycji zarzutu po zawężeniu wielozdaniowego cytatu i walidacji propozycji."""
    sporna = zawez_do_blednego_zdania(sporna_raw, czesc_bledna, propozycja_raw, ma_potwierdzone=ma_potwierdzone)
    if not sporna:
        return None
    propozycja = dopasuj_propozycje(sporna, propozycja_raw, inne_cytaty=inne_cytaty)
    return {
        "dokument": dok,
        "plik": plik_dok,
        "sporna_rzecz": sporna,
        "cytat_bazy": cytat_bazy or czesc_bledna,
        "plik_bazy": plik_bazy,
        "linia_bazy": linia_bazy,
        "uwaga_filtra": uwaga_filtra or pierwsze_zdanie(czesc_bledna),
        "propozycja": propozycja,
        "propozycja_raw": propozycja_raw,
        "inne_cytaty": tuple(inne_cytaty),
    }


def zbuduj_z_klauzul(
    tekst: str,
    dok: str,
    plik_dok: str,
    dane: Path | None,
    *,
    wczesniejsze_start: list[str] | tuple[str, ...] = (),
    baza_fn=None,
) -> list[dict]:
    """Buduje pozycje dla każdego błędnego werdyktu w tekście zawierającym strzałki werdyktowe."""
    klauzule = podziel_klauzule_werdyktu(tekst)
    if not klauzule:
        return []
    wczesniejsze = list(wczesniejsze_start)
    wynik: list[dict] = []
    jedno_baza = baza_fn is not None and len(klauzule) == 1
    for podmiot, etykieta, cialo in klauzule:
        cyt_podmiotu = czyste_cytaty(podmiot)
        czesc_bledna = wytnij_czesc_bledna(cialo)
        if not czesc_bledna:
            wczesniejsze.extend(cyt_podmiotu)
            continue
        ma_potw = etykieta == "POTWIERDZONE" or "POTWIERDZONE" in cialo.upper()
        czesc_potw = wytnij_czesc_potwierdzona(cialo)
        if jedno_baza:
            baza_txt, plik_bazy, linia_bazy, prop_raw = baza_fn()
            prop_raw = prop_raw or wyciagnij_propozycje(czesc_bledna)
        else:
            baza_txt, plik_bazy, linia_bazy = "", "", None
            prop_raw = wyciagnij_propozycje(czesc_bledna)
        if not plik_bazy:
            plik_bazy, linia_bazy = wyciagnij_plik_i_linie(czesc_bledna, dane)
        if not plik_bazy:
            plik_bazy, linia_bazy = wyciagnij_plik_i_linie(cialo, dane)

        if len(cyt_podmiotu) == 1:
            sporna, inne = _rozwin_cytat_ze_wczesniejszych(cyt_podmiotu[0], wczesniejsze)
        elif len(cyt_podmiotu) >= 2:
            if not ma_potw and RX_WIELE_MIEJSC.search(cialo):
                for c in cyt_podmiotu:
                    if rec := zbuduj_rekord(dok, plik_dok, c, czesc_bledna, prop_raw, plik_bazy, linia_bazy, cytat_bazy=baza_txt):
                        wynik.append(rec)
                wczesniejsze.extend(cyt_podmiotu)
                continue
            sporna = wybierz_cytat(podmiot, czesc_bledna, prop_raw, czesc_potw)
            inne = [c for c in (wczesniejsze + cyt_podmiotu) if c != sporna]
        elif podmiot.strip(" *—–-"):
            sporna = oczysc_markdown(podmiot.strip(" *—–-"), zamien_kreske=False)
            inne = list(wczesniejsze)
        elif wczesniejsze:
            sporna = wybierz_cytat(" ; ".join(f"„{c}”" for c in wczesniejsze), czesc_bledna, prop_raw, czesc_potw)
            inne = [c for c in wczesniejsze if c != sporna]
        else:
            sporna, inne = "", []

        if rec := zbuduj_rekord(
            dok, plik_dok, sporna, czesc_bledna, prop_raw, plik_bazy, linia_bazy,
            cytat_bazy=baza_txt, ma_potwierdzone=ma_potw, inne_cytaty=inne,
        ):
            wynik.append(rec)
        wczesniejsze.extend(cyt_podmiotu)
    return wynik
