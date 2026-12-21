"""Ponowienie niepodzielonej odpowiedzi `cv-filtr-faktow` oraz przeliczanie otwartych ogólnych uwag z `_filtry/`."""

from __future__ import annotations

import re
from pathlib import Path

from automat import (
    filtry_ustawienia as fu,
    rozstrzygniecia as roz,
    rozstrzygniecia_baza as rb,
    rozstrzygniecia_kroki as rk,
    weryfikacja_fakty_parser as wfp,
)
from automat.kroki_modelu import prefiks_oferty
from automat.narzedzia_agentow import uprawnienia
from automat.rozstrzygniecia_historia import nastepny_nr
from automat.weryfikacja_fakty_cytaty import pasuje_do_wielokropka
from model_prompt import ZadanieAgenta, opakuj_stale

NIEPODZIELONE_FAKTY = "Kontrola faktów zgłosiła uwagi, których automat nie umiał rozdzielić"
_RX_RUNDA = re.compile(r"^r(\d+)-")
_RX_MARKDOWN_SUROWY = re.compile(r"(?:\*\*|`|\|)")

_INSTRUKCJA_PONOWIENIA = (
    "Poprzedniej odpowiedzi filtra faktów automat nie umiał rozłożyć na osobne pozycje. "
    "Wypisz WYŁĄCZNIE sam spis zarzutów (`PRZEKŁAMANE` lub `BRAK POKRYCIA`), bez pozycji `POTWIERDZONE`, "
    "bez tabel Markdown (żadnych znaków `|`), w dokładnie takim układzie:\n\n"
    "TWIERDZENIA (CV):\n"
    "1. „pełny, dosłowny cytat z dokumentu bez wielokropka” → PRZEKŁAMANE — na czym polega błąd (`plik.md:linia`: co mówi baza)\n"
    "   - Propozycja: „wierne przeformułowanie”\n"
    "2. „pełny, dosłowny cytat z dokumentu bez wielokropka” → BRAK POKRYCIA — czego brakuje w bazie (`plik.md:linia`, jeśli dotyczy)\n"
    "   - Propozycja: „proponowane brzmienie”\n\n"
    "TWIERDZENIA (LIST):\n"
    "1. ...\n\n"
    "TWIERDZENIA (jak-aplikowac.md):\n"
    "1. ...\n\n"
    "Pomiń sekcje bez zarzutów. Jeśli są sprzeczności między dwoma wpisami bazy, zachowaj sekcję `SPRZECZNOŚCI BAZY:`. "
    "Zakończ linią `WERDYKT: POPRAW` — nie zmieniaj werdyktu na OK, przepisz wszystkie zarzuty z poprzedniej odpowiedzi.\n\n"
    "Poprzednia odpowiedź do rozłożenia:\n\n"
)


def czy_rozlozona_odpowiedz(tekst: str, dane: Path | None = None) -> bool:
    """Czy odpowiedź `cv-filtr-faktow` rozłożyła każdy zarzut na konkretne pozycje (albo ma same sprzeczności bazy)."""
    bez_sprz = rb.tekst_bez_sprzecznosci_bazy(tekst)
    pozycje, nierozlozone = wfp.analizuj_pozycje_faktow(bez_sprz, dane=dane)
    if nierozlozone:
        return False
    if pozycje:
        return True
    an = rb.analizuj_sprzecznosci_bazy(tekst, dane=dane, stosuj_rejestr=False)
    return bool(an["nowe"] or an["pominiete"] or an["niewskazane"])


def _polacz_sprzecznosci(oryginal: str, poprawiona: str) -> str:
    """Zachowuje sekcję `SPRZECZNOŚCI BAZY` z pierwotnej odpowiedzi, jeśli ponowienie jej nie powtórzyło."""
    an_oryg = rb.analizuj_sprzecznosci_bazy(oryginal, stosuj_rejestr=False)
    if not (an_oryg["nowe"] or an_oryg["pominiete"] or an_oryg["niewskazane"]):
        return poprawiona
    an_nowe = rb.analizuj_sprzecznosci_bazy(poprawiona, stosuj_rejestr=False)
    if an_nowe["nowe"] or an_nowe["pominiete"] or an_nowe["niewskazane"]:
        return poprawiona
    bez = set(rb.tekst_bez_sprzecznosci_bazy(oryginal).splitlines())
    linie_sprz = [l for l in oryginal.splitlines() if l not in bez and l.strip()]
    return ("\n".join(linie_sprz) + "\n\n" + poprawiona.lstrip()) if linie_sprz else poprawiona


def _klucz_pozycji(poz: dict) -> tuple[str, str]:
    return poz.get("dokument", ""), roz.normalizuj_tekst(poz.get("sporna_rzecz", "")).rstrip(".!?;:, ")


def _pozycja_pokryta(cel: dict, kandydaci: list[dict], uzyte: set[int]) -> int | None:
    dok_c, norm_c = _klucz_pozycji(cel)
    surowy_c = cel.get("sporna_rzecz", "")
    for idx, kand in enumerate(kandydaci):
        if idx in uzyte:
            continue
        dok_k, norm_k = _klucz_pozycji(kand)
        if dok_c != dok_k:
            continue
        if norm_c and norm_k and (
            norm_c == norm_k
            or (min(len(norm_c), len(norm_k)) >= 12 and (norm_c in norm_k or norm_k in norm_c))
            or pasuje_do_wielokropka(surowy_c, kand.get("sporna_rzecz", ""))
        ):
            return idx
    return None


def _ponowienie_kompletne(oryginal: str, poprawiona: str, dane: Path | None) -> bool:
    """Sprawdza, czy ponowiona odpowiedź zachowała wszystkie odczytane zarzuty i pełną liczbę linii zarzutu."""
    bez1 = rb.tekst_bez_sprzecznosci_bazy(oryginal)
    bez2 = rb.tekst_bez_sprzecznosci_bazy(poprawiona)
    poz1, nieroz1 = wfp.analizuj_pozycje_faktow(bez1, dane=dane)
    poz2, nieroz2 = wfp.analizuj_pozycje_faktow(bez2, dane=dane)
    if nieroz2:
        return False
    unikalne1 = list({_klucz_pozycji(p): p for p in poz1}.values())
    unikalne2 = list({_klucz_pozycji(p): p for p in poz2}.values())
    if not unikalne2:
        an2 = rb.analizuj_sprzecznosci_bazy(poprawiona, dane=dane, stosuj_rejestr=False)
        return not unikalne1 and not nieroz1 and bool(an2["nowe"] or an2["pominiete"] or an2["niewskazane"])
    uzyte: set[int] = set()
    for p1 in unikalne1:
        traf = _pozycja_pokryta(p1, unikalne2, uzyte)
        if traf is None:
            return False
        uzyte.add(traf)
    wymagane = max(len(unikalne1) + len(nieroz1), wfp.policz_linie_zarzutu(bez1))
    return len(unikalne2) >= wymagane


def ponow_niepodzielone_fakty(
    k, tekst: str, model: str, repo: Path, srod: dict | None, dane: Path | None, dolicz, werdykt_fn
) -> tuple[str, str]:
    """Gdy odpowiedzi `cv-filtr-faktow` nie da się rozłożyć na pozycje, raz prosi filtr o sam spis zarzutów."""
    if czy_rozlozona_odpowiedz(tekst, dane):
        return "POPRAW", tekst
    from automat.weryfikacja_styl import dokumenty

    narz = uprawnienia(f"filtr-{fu.FAKTY}", repo, k.kat, dane)
    dok = "\n\n".join(f"## Plik {n}\n\n{(k.kat / n).read_text(encoding='utf-8')}" for n in dokumenty(k))
    blok_dok = f"\n\n# Dokumenty do sprawdzenia\n\n{opakuj_stale(dok, 'dokumenty aplikacji')}" if dok else ""
    zadanie = ZadanieAgenta(prefiks_oferty(k, z_baza=True), _INSTRUKCJA_PONOWIENIA + tekst + blok_dok)
    try:
        tekst2, uz2 = k.brama.agent(
            f"filtr-{fu.FAKTY}", zadanie, narz.narzedzia, model, k.kat, None, dozwolone=narz.dozwolone, env=srod
        )
    except k.brama.BladModelu as e:
        dolicz(getattr(e, "uzycie", None))
        return "POPRAW", tekst
    dolicz(uz2)
    w2 = werdykt_fn(tekst2)
    if w2 == "OK":
        return "POPRAW", tekst
    if czy_rozlozona_odpowiedz(tekst2, dane) and _ponowienie_kompletne(tekst, tekst2, dane):
        return "POPRAW", _polacz_sprzecznosci(tekst, tekst2)
    return "POPRAW", tekst


def _czy_otwarta_ogolna_fakty(r: dict) -> bool:
    return (
        isinstance(r, dict)
        and not r.get("odpowiedz")
        and not r.get("zastosowano")
        and r.get("rodzaj") == "ponowna_kontrola"
        and r.get("zrodlo") == fu.FAKTY
    )


def _ostatni_plik_faktow(kat: Path) -> Path | None:
    filtry_kat = kat / "_filtry"
    if not filtry_kat.is_dir():
        return None
    pliki = sorted(filtry_kat.glob(f"r*-{fu.FAKTY}.md"))
    if not pliki:
        return None
    return max(pliki, key=lambda p: int(m.group(1)) if (m := _RX_RUNDA.match(p.name)) else 0)


def przelicz_ogolne_fakty(kat: Path, lista: list[dict], *, dane: Path | None = None, zapisz: bool = True) -> list[dict]:
    """Przelicza otwartą ogólną uwagę filtra faktów z zapisanego pliku `_filtry/…`, bez wołania modelu i bez ruszania odpowiedzi."""
    if not lista or not any(_czy_otwarta_ogolna_fakty(r) for r in lista):
        return lista
    plik = _ostatni_plik_faktow(kat)
    if not plik:
        return lista
    try:
        tekst = plik.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return lista

    pozostale = [r for r in lista if not _czy_otwarta_ogolna_fakty(r)]
    nr = nastepny_nr(lista)
    bez_sprz = rb.tekst_bez_sprzecznosci_bazy(tekst)
    _, nierozlozone = wfp.analizuj_pozycje_faktow(bez_sprz, dane=dane)
    nowe_fakty = wfp.parsuj_pozycje_faktow(bez_sprz, dane=dane, istniejace=pozostale, start_nr=nr, kat=kat)
    an = rb.analizuj_sprzecznosci_bazy(
        tekst, dane=dane, istniejace=pozostale + nowe_fakty, start_nr=nr + len(nowe_fakty), stosuj_rejestr=zapisz
    )
    nowe = nowe_fakty + an["nowe"]
    skrot = rk.skrot_odpowiedzi(bez_sprz or tekst)
    if nowe:
        if nierozlozone:
            nowe.append(
                rk.rozstrzygniecie_ponownej_kontroli(
                    fu.FAKTY, NIEPODZIELONE_FAKTY, nr + len(nowe), link_protokolu=True, skrot_odpowiedzi=skrot
                )
            )
        wynik = pozostale + nowe
        if zapisz:
            roz.zapisz(kat, wynik)
        return wynik

    # Odpowiedź nadal niepodzielna: wyczyść surowy Markdown ze starej ogólnej uwagi, jeśli tam był
    zmieniono = False
    wynik = []
    for r in lista:
        if _czy_otwarta_ogolna_fakty(r) and _RX_MARKDOWN_SUROWY.search(str(r.get("sporna_rzecz") or "")):
            nowy = dict(r, sporna_rzecz=NIEPODZIELONE_FAKTY, link_protokolu=True, skrot_odpowiedzi=skrot)
            wynik.append(nowy)
            zmieniono = True
        else:
            wynik.append(r)
    if zmieniono and zapisz:
        roz.zapisz(kat, wynik)
    return wynik
