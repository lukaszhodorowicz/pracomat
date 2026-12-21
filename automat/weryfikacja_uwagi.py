"""Zamiana uwag filtrów faktów (`cv-filtr-faktow`) i deklaracji (`cv-filtr-deklaracji`) na rozstrzygnięcia."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from automat import (
    rozstrzygniecia as roz,
    rozstrzygniecia_baza as rb,
    rozstrzygniecia_kroki as rk,
    weryfikacja_fakty_parser as wfp,
    weryfikacja_fakty_ponow as wpon,
)
from automat.rozstrzygniecia_historia import nastepny_nr
from automat.weryfikacja_zastosuj import zaktualizuj_protokol, zastosuj_rozstrzygniecia, znajdz_plik_bazy  # noqa: F401

from automat.weryfikacja_wzorce import (  # noqa: F401
    _RX_NAGLOWEK_DOK,
    _RX_POZYCJA,
    _RX_CYTAT_DOKUMENTU,
    _RX_CYTAT,
    _RX_PLIK_LINIA,
    _RX_PROPOZYCJA,
    _ZERO_OBIEKT,
    _ZERO_TRESC,
    _RX_WERDYKT_FAKT,
    _RX_WERDYKT_LINIA,
    _RX_ZARZUT_STRZALKA,
    _RX_ZARZUT_ETYKIETA,
    _RX_ZERO_ZARZUTU,
    _RX_DEKL_DOK,
)


def _mapuj_dokument(etykieta: str) -> tuple[str, str]:
    low = (etykieta or "").strip().lower()
    if low.startswith("cv"):
        return "CV", "cv-dopasowane.md"
    if "list" in low:
        return "list", "list-motywacyjny.md"
    bez_akcentow = "".join(c for c in unicodedata.normalize("NFD", low) if not unicodedata.combining(c))
    if re.search(r"\bjak[\s-]*aplikowac\b", bez_akcentow):
        return "odpowiedzi", "jak-aplikowac.md"
    if "formularz" in low or "odpowiedzi" in low:
        return "odpowiedzi", ""
    return "CV", "cv-dopasowane.md"


def _pierwszy_cytat(tekst: str) -> str:
    m = _RX_CYTAT.search(tekst or "")
    return (m.group(1) or m.group(2) or "").strip() if m else ""


def _ostatni_cytat(tekst: str) -> str:
    trafienia = list(_RX_CYTAT.finditer(tekst or ""))
    if not trafienia:
        return ""
    m = trafienia[-1]
    return (m.group(1) or m.group(2) or "").strip()


def _wyciagnij_baze_i_propozycje(linie: list[str], dane: Path | None) -> tuple[str, str, int | None, str]:
    baza_linie, propozycja = [], ""
    plik_bazy, linia_bazy = "", None
    for l in linie[1:]:
        s = l.strip()
        if not s or s.upper().startswith("ZAPYTANIA WYKONANE") or s.startswith("- Zapytania:"):
            continue
        if m_p := _RX_PROPOZYCJA.search(s):
            propozycja = _ostatni_cytat(m_p.group(1)) or _ostatni_cytat(s) or m_p.group(1).strip().strip("„”\"")
            continue
        cz = re.sub(r"^(?:[-•→]\s*)?(?:Kandydaci odrzuceni:\s*)?", "", s).strip()
        cz = cz[1:-1].strip() if cz.startswith("(") and cz.endswith(")") else cz
        cz = re.sub(r"\s*Pozostali kandydaci dotyczą innych tematów\.?", "", cz).strip()
        if cz:
            baza_linie.append(cz)
        if not plik_bazy and (m_f := _RX_PLIK_LINIA.search(s)):
            plik_bazy = znajdz_plik_bazy(dane, m_f.group(1)) or m_f.group(1)
            linia_bazy = int(m_f.group(2))
    cytat_bazy = " ".join(baza_linie).strip()
    if not plik_bazy and (m_f := _RX_PLIK_LINIA.search(cytat_bazy)):
        plik_bazy = znajdz_plik_bazy(dane, m_f.group(1)) or m_f.group(1)
        linia_bazy = int(m_f.group(2))
    return cytat_bazy, plik_bazy, linia_bazy, propozycja


def parsuj_filtr_faktow(
    tekst: str,
    *,
    krok: str = "weryfikacja",
    dane: Path | None = None,
    istniejace: list[dict] = (),
    start_nr: int = 1,
    kat: Path | None = None,
) -> list[dict]:
    """Wyciąga z odpowiedzi `cv-filtr-faktow` pozycje PRZEKŁAMANE i BRAK POKRYCIA jako listę rozstrzygnięć."""
    return wfp.parsuj_pozycje_faktow(tekst, krok=krok, dane=dane, istniejace=istniejace, start_nr=start_nr, kat=kat)


def parsuj_filtr_deklaracji(tekst: str, *, krok: str = "weryfikacja", istniejace: list[dict] = (), start_nr: int = 1) -> list[dict]:
    """Wyciąga niepotwierdzone deklaracje z odpowiedzi `cv-filtr-deklaracji` jako rozstrzygnięcia (2 przyciski)."""
    wynik, widziane, nr = [], set(), start_nr
    for linia in roz.usun_wstep_procedury(tekst).splitlines():
        if "NIEPOTWIERDZON" not in linia.upper():
            continue
        sporna = _pierwszy_cytat(linia)
        if not sporna:
            continue
        m_d = _RX_DEKL_DOK.search(linia)
        dok, plik_dok = _mapuj_dokument(m_d.group(1) if m_d else "list")
        klucz = (plik_dok, roz.normalizuj_tekst(sporna))
        if klucz in widziane or roz.czy_rozstrzygniete_zdanie(list(istniejace), dok, sporna, plik=plik_dok):
            continue
        widziane.add(klucz)
        wynik.append(
            roz.utworz(
                id=f"{krok}-d{nr}",
                krok=krok,
                zrodlo="cv-filtr-deklaracji",
                rodzaj="deklaracja",
                dokument=dok,
                plik=plik_dok,
                sporna_rzecz=sporna,
                z_czym_sie_kloci={
                    "cytat_bazy": "Brak potwierdzenia tej deklaracji w bazie (deklaracje-ogolne.md).",
                    "plik_bazy": "00-rdzen/deklaracje-ogolne.md",
                    "linia_bazy": None,
                    "uwaga_filtra": "NIEPOTWIERDZONA deklaracja w imieniu kandydata",
                },
                odpowiedzi=roz.odpowiedzi_dla_deklaracji(),
                pole_wlasne=False,
            )
        )
        nr += 1
    return wynik


def spor_stylu_z_protokolu(kat: Path, filtry_stylu: tuple[str, ...], sedno_fn) -> tuple[list[str], str]:
    """Odczytuje nierozwiązane filtry stylu z `weryfikacja.md` (ostatni wynik różny od `—` to POPRAW) i sedno uwag."""
    plik = kat / "weryfikacja.md"
    if not plik.is_file():
        return [], ""
    tekst = plik.read_text(encoding="utf-8")
    spor = []
    for n in filtry_stylu:
        m = re.search(rf"^\|\s*`{re.escape(n)}`\s*\|([^\n]+)\|\s*$", tekst, re.MULTILINE)
        if not m:
            continue
        komorki = [c.strip() for c in m.group(1).split("|") if c.strip() and c.strip() != "—"]
        if komorki and komorki[-1].upper() == "POPRAW":
            spor.append(n)
    if not spor:
        return [], ""
    cytat = ""
    pliki_f = sorted((kat / "_filtry").glob(f"r*-{spor[0]}.md")) if (kat / "_filtry").is_dir() else []
    if pliki_f:
        ostatni = max(pliki_f, key=lambda p: int(m.group(1)) if (m := re.match(r"r(\d+)-", p.name)) else 0)
        cytat = sedno_fn(ostatni.read_text(encoding="utf-8", errors="replace"))
    return spor, cytat


def odczytaj_spor_stylu(k, filtry_stylu: tuple[str, ...], sedno_fn) -> tuple[list[str], str]:
    """Zwraca (filtry, cytat) nierozwiązanego sporu stylu z `k.dane` albo z protokołu `weryfikacja.md`."""
    zapisany = k.dane.get("spor_stylu")
    if isinstance(zapisany, dict):
        filtry = [str(f) for f in (zapisany.get("filtry") or []) if f]
        if filtry:
            return filtry, str(zapisany.get("cytat") or "")
    return spor_stylu_z_protokolu(k.kat, filtry_stylu, sedno_fn)


def czy_linia_werdyktu(linia: str) -> bool:
    return bool(_RX_WERDYKT_LINIA.match(str(linia or "").strip()))


def _po_potwierdzone(s: str, poz: int) -> bool:
    idx = s[:poz].upper().rfind("POTWIERDZONE")
    return idx != -1 and not re.search(r"[.!?]\s+", s[idx:poz])


def czy_linia_zarzutu_faktu(linia: str) -> bool:
    """Czy linia odpowiedzi filtra faktów zawiera rzeczywisty zarzut PRZEKŁAMANE albo BRAK POKRYCIA."""
    return wfp.czy_linia_zarzutu(linia)


def zbierz_rozstrzygniecia(
    wyniki_dec: dict, dane: Path | None, istniejace: list[dict], dodatkowe: list[dict] = (), niewskazane_dod: list[str] = (),
    *, fakty_nazwa: str, sedno_fn, oferta: str = "", kat: Path | None = None,
) -> tuple[list[dict], list[str], bool]:
    """Zamienia uwagi filtrów faktów, deklaracji, sprzeczności bazy i odrzucone uwagi na rozstrzygnięcia."""
    nowe, niewskazane, fakty_tylko_pominiete = list(dodatkowe), list(niewskazane_dod), False
    if w_f := wyniki_dec.get(fakty_nazwa):
        an = rb.analizuj_sprzecznosci_bazy(w_f[1], dane=dane, istniejace=istniejace + nowe, start_nr=nastepny_nr(istniejace + nowe), oferta=oferta)
        sprz, sprz_pom, sprz_niewsk = an["nowe"], an["pominiete"], an["niewskazane"]
        if w_f[0] == "POPRAW":
            niewskazane.extend(sprz_niewsk)
        bez_sprz = rb.tekst_bez_sprzecznosci_bazy(w_f[1])
        wszystkie_poz, nierozlozone = wfp.analizuj_pozycje_faktow(bez_sprz, dane=dane) if w_f[0] == "POPRAW" else ([], [])
        parsowane = parsuj_filtr_faktow(bez_sprz, dane=dane, istniejace=istniejace + nowe, start_nr=nastepny_nr(istniejace + nowe), kat=kat) if w_f[0] == "POPRAW" else []
        potrzebna_ogolna = w_f[0] == "POPRAW" and (
            bool(nierozlozone) or (not wszystkie_poz and not sprz and not (sprz_pom or sprz_niewsk))
        )
        if potrzebna_ogolna:
            uwaga = wpon.NIEPODZIELONE_FAKTY
            skrot = rk.skrot_odpowiedzi(bez_sprz or w_f[1])
            if rk.czy_zaakceptowana_uwaga(istniejace + nowe, fakty_nazwa, uwaga, skrot_odpowiedzi=skrot, staly_tekst=True):
                if not parsowane and not sprz:
                    fakty_tylko_pominiete = not sprz_niewsk
            else:
                nr = nastepny_nr(istniejace + nowe + parsowane)
                parsowane.append(
                    rk.rozstrzygniecie_ponownej_kontroli(
                        fakty_nazwa, uwaga, nr, link_protokolu=True, skrot_odpowiedzi=skrot
                    )
                )
        elif w_f[0] == "POPRAW" and not parsowane and not sprz:
            if wszystkie_poz or (sprz_pom and not sprz_niewsk):
                fakty_tylko_pominiete = not sprz_niewsk
        nowe.extend(parsowane)
        nowe.extend(sprz)
    if (w_d := wyniki_dec.get("cv-filtr-deklaracji")) and w_d[0] == "POPRAW":
        nr = nastepny_nr(istniejace + nowe)
        uwagi = parsuj_filtr_deklaracji(w_d[1], istniejace=istniejace + nowe, start_nr=nr)
        if uwagi:
            nowe.extend(uwagi)
        elif not parsuj_filtr_deklaracji(w_d[1]):
            uwaga = sedno_fn(roz.usun_wstep_procedury(w_d[1]))
            skrot_d = rk.skrot_odpowiedzi(w_d[1])
            if not rk.czy_zaakceptowana_uwaga(istniejace + nowe, "cv-filtr-deklaracji", uwaga, skrot_odpowiedzi=skrot_d):
                nowe.append(rk.rozstrzygniecie_ponownej_kontroli("cv-filtr-deklaracji", uwaga, nr, skrot_odpowiedzi=skrot_d))
    return nowe, niewskazane, fakty_tylko_pominiete
