"""Ocena formy umowy i stawki z pól i treści oferty, bez modelu.

Wydzielone z `automat/kryteria.py`, żeby każdy moduł pozostał krótki i skupiony na jednym zadaniu.
"""

from __future__ import annotations

import re

from automat.polityka_stawki import kursy
from czujka.stawka import _js_round, stawka_miesieczna, stawka_z_opisu
from odsiew import tryb_pracy as tp
from odsiew.wzorce import RX_REKOMENDACJE, czysc

MAX_UZASADNIENIE = 60
BRAK_OPISU = "Ogłoszenie nie mówi"
BRAK_STAWKI = "Firma nie podała"

RX_UMOWY = (
    ("B2B", re.compile(r"\bb2b\b|kontrakt\s+b2b|dzia[łl]alno[śs][ćc]\s+gospodarcz|faktura\s+vat", re.I)),
    ("UoP", re.compile(r"\buop\b|umow[aęy]\s+o\s+prac[eę]|employment\s+contract|contract\s+of\s+employment", re.I)),
    ("UZ", re.compile(r"\buz\b|umow[aęy]\s+zleceni[ae]|contract\s+of\s+mandate", re.I)),
)
NAZWY_UMOW = {"B2B": "B2B", "UoP": "UoP", "UZ": "Umowa zlecenie"}
RX_NETTO = re.compile(r"\b(?:netto|net|na\s+r[ęe]k[ęe])\b|\+\s*vat\b", re.I)
RX_BRUTTO = re.compile(r"\b(?:brutto|gross)\b", re.I)


def skroc(tekst: str, limit: int = MAX_UZASADNIENIE) -> str:
    """Zbija białe znaki i przycina napis do `limit` znaków (domyślnie 60)."""
    t = " ".join(str(tekst or "").split())
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


def wiersz_trybu_z_magazynu(oferta):
    """Przekłada zapisany werdykt odsiewu na symbole używane w panelu."""
    from odsiew.skrypt_ocena import ODPADA, PRZECHODZI
    from odsiew.skrypt_zapis import ocena_trybu

    if w := tp.odczytaj(oferta):
        return {'klucz': 'tryb_pracy', 'nazwa': 'Tryb pracy',
                'werdykt': {tp.PASUJE: 'tak', tp.NIE_PASUJE: 'nie'}.get(w.get('werdykt'), 'brak'),
                'uzasadnienie': skroc(w.get('cytat') or 'Brak potwierdzenia trybu pracy')}

    if w := ocena_trybu(oferta):
        werdykt = {PRZECHODZI: 'tak', ODPADA: 'nie'}.get(w['decyzja'], 'brak')
        dowod = w['cytat'] if werdykt != 'brak' else ''
        return {'klucz': 'tryb_pracy', 'nazwa': 'Tryb pracy',
                'werdykt': werdykt, 'uzasadnienie': skroc(dowod or w['powod'])}


def _pole(oferta: dict, *nazwy: str) -> str:
    for n in nazwy:
        w = oferta.get(n)
        if w is not None and str(w).strip():
            return str(w).strip()
    return ""


def _liczba_dodatnia(wartosc) -> int | None:
    if isinstance(wartosc, bool) or wartosc is None:
        return None
    s = str(wartosc).strip().replace(" ", "")
    if not s:
        return None
    try:
        n = int(float(s))
    except ValueError:
        return None
    return n if n > 0 else None


def _utnij_rekomendacje(opis: str) -> str:
    m = RX_REKOMENDACJE.search(opis)
    return opis[: m.start()] if m else opis


def _formatuj_stawke(od: int | None, do: int | None) -> str:
    fmt = lambda n: f"{n:,}".replace(",", " ")
    if od is not None and do is not None and od != do:
        return f"{fmt(od)}–{fmt(do)} zł/mies."
    kw = od if od is not None else do
    return f"{fmt(kw)} zł/mies." if kw is not None else BRAK_STAWKI


def ocen_forme_umowy(oferta: dict, formy: list[str], nazwa: str = "") -> dict:
    """Ocenia formę umowy oferty wobec listy akceptowanych form (B2B, UoP, UZ) — kodem, bez modelu."""
    naglowek = " ".join(filter(None, (_pole(oferta, "employment_type", "Employment Type"), _pole(oferta, "salary", "Salary"))))
    znalezione = [kod for kod, rx in RX_UMOWY if naglowek and rx.search(naglowek)]
    if not znalezione:
        opis = _utnij_rekomendacje(czysc(_pole(oferta, "_pelny", "opis", "Job Description", "desc")))
        znalezione = [kod for kod, rx in RX_UMOWY if opis and rx.search(opis)]
    tytul = nazwa or skroc(f"Umowa: {', '.join(formy)}")
    if not znalezione:
        return {"klucz": "forma_umowy", "nazwa": tytul, "werdykt": "brak", "uzasadnienie": BRAK_OPISU}
    akceptowane = set(formy)
    return {
        "klucz": "forma_umowy",
        "nazwa": tytul,
        "werdykt": "tak" if any(f in akceptowane for f in znalezione) else "nie",
        "uzasadnienie": skroc(" / ".join(NAZWY_UMOW.get(f, f) for f in znalezione)),
    }


def ocen_stawke(
    oferta: dict,
    prog: int,
    nazwa: str = "Stawka od Twojego progu",
    *,
    waluta: str = "PLN",
    rozliczenie: str = "",
    normalizacja=None,
    porownanie=None,
) -> dict:
    """Ocenia stawkę oferty wobec progu miesięcznego z profilu (kodem, bez modelu)."""
    od = _liczba_dodatnia(oferta.get("stawka_od") or oferta.get("Stawka od") or oferta.get("_stawka_od"))
    do = _liczba_dodatnia(oferta.get("stawka_do") or oferta.get("Stawka do") or oferta.get("_stawka_do"))
    salary = _pole(oferta, "salary", "Salary")

    if salary:
        przeliczona = stawka_miesieczna(re.sub(r"\bb2b\b", "", salary, flags=re.I), normalizacja)
        if przeliczona != (None, None):
            od, do = przeliczona
    if od is None and do is None:
        opis = czysc(_pole(oferta, "_pelny", "opis", "Job Description", "desc"))
        cyt = stawka_z_opisu(opis)
        if cyt:
            od, do = stawka_miesieczna(re.sub(r"\bb2b\b", "", cyt, flags=re.I), normalizacja)
            if od is not None and not salary:
                salary = cyt

    if od is None and do is None:
        return {
            "klucz": "stawka",
            "nazwa": nazwa,
            "werdykt": "brak",
            "uzasadnienie": skroc(salary) if salary else BRAK_STAWKI,
        }

    kurs = kursy(normalizacja or {}).get(str(waluta or "PLN").strip().lower(), 1)
    prog_pln = _js_round(prog * kurs) if kurs != 1 else prog
    glowna, rezerwa = (od, do) if porownanie == "dolna" else (do, od)
    kwota = glowna if glowna is not None else rezerwa
    uzas = skroc(salary) if salary else _formatuj_stawke(od, do)
    roz = str(rozliczenie or "").strip().lower()
    ma_net = bool(salary and RX_NETTO.search(salary))
    ma_brut = bool(salary and RX_BRUTTO.search(salary))
    baza_oferty = "netto" if (ma_net and not ma_brut) else ("brutto" if (ma_brut and not ma_net) else "")
    if roz == "netto" and baza_oferty == "brutto":
        werdykt = "nie" if kwota < prog_pln else "brak"
        if werdykt == "brak":
            uzas = f"{uzas} (brutto vs próg netto)"
    elif roz == "brutto" and baza_oferty == "netto":
        werdykt = "tak" if kwota >= prog_pln else "brak"
        if werdykt == "brak":
            uzas = f"{uzas} (netto vs próg brutto)"
    else:
        werdykt = "tak" if kwota >= prog_pln else "nie"
    return {
        "klucz": "stawka",
        "nazwa": nazwa,
        "werdykt": werdykt,
        "uzasadnienie": skroc(uzas),
    }
