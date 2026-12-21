"""Nagłówek, plakietka i pasek kroków teczki oferty według stanu wymogów (`ofertaDoPodgladu` z makiety).

Oferty sprzed zmiany formatu (bez kolumn „Wymogi” i „Dopasowanie wymogów”, z wyłączeniem zatrzymań „brak procentu”
i bliźniaków) zwracają `None` i zostają przy dotychczasowym nagłówku.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape

from automat import oferta_wymogi as ow
from automat import postep_pisania
from automat import stan as st
from automat.ikony import ikona

PODPIS_Z_WYMOGOW = "Z wymogów"
PODPIS_BRAK_PROCENTU = "Dopasowanie"
PLAKIETKA_ZATRZYMANA = "Zatrzymana na ocenie"
PLAKIETKA_ZLECONE = "CV zlecone"
KROK_CZEKA = "Czeka"

_PO_OCENIE = frozenset({
    st.CV_GOTOWE,
    st.CZEKA,
    st.DECYZJA,
    st.DO_WYSYLKI,
    st.W_WYSYLCE,
    st.PROBA,
    st.WYSLANA,
    st.WYSLANA_NIEPOTW,
    st.ODRZUCONA,
})


@dataclass(frozen=True)
class WidokNaglowka:
    """Dane nadpisania kafelka oceny, plakietki i paska kroków dla stanu wymogów."""

    widok: ow.Widok
    procent: float | None
    podpis: str
    ton_wyniku: str
    niegotowe: bool
    plakietka_napis: str = ""
    plakietka_ton: str = ""
    krok_oceny_stan: str = ""
    krok_oceny_meta: str = ""
    podsumowanie_krokow: str = ""
    podsumowanie_ton: str = ""


def czy_zlecone(w, o: dict, a: dict | None) -> bool:
    """Czy po zatrzymaniu na ocenie kliknięto „Pisz mimo to” i pisanie CV nadal trwa."""
    if not a or a.get("stan") not in postep_pisania.W_TOKU:
        return False
    if o.get("tab") is None or o.get("id") is None:
        return False
    return "ocena" in w.s.pominiete_kontrole(int(o["tab"]), int(o["id"]))


def czy_zatrzymana_bez_procentu(o: dict, a: dict | None, *, zlecone: bool = False) -> bool:
    """Czy oferta jest aktywnie zatrzymana na ocenie „brak procentu” (przycisk w karcie wymogów)."""
    v = ow.stan_karty(o, a, zlecone=zlecone)
    return bool(v and v.klucz == "zatrzymana" and not v.zlecone)


def stan_naglowka(o: dict, a: dict | None = None, *, zlecone: bool = False) -> WidokNaglowka | None:
    """Stan nagłówka według `ofertaDoPodgladu` albo `None` dla ofert sprzed zmiany formatu."""
    v = ow.stan_karty(o, a, zlecone=zlecone)
    if v is None or v.klucz == "starsza":
        return None

    procent = v.procent
    if procent is None:
        podpis, ton_wyniku = PODPIS_BRAK_PROCENTU, ""
    else:
        podpis = PODPIS_Z_WYMOGOW if v.ocenione else v.etykieta
        ton_wyniku = "fit"

    stan_a = (a or {}).get("stan") or ""
    inne_zatrzymanie = stan_a == st.ZATRZYMANA and v.klucz != "zatrzymana"
    niegotowe = (not v.ocenione) and (v.klucz == "zatrzymana" or (stan_a not in _PO_OCENIE and not inne_zatrzymanie))
    if niegotowe:
        if v.klucz == "zatrzymana":
            pl_napis = PLAKIETKA_ZLECONE if v.zlecone else PLAKIETKA_ZATRZYMANA
            pl_ton = "amber"
            meta = ow.NAPIS_ZLECONO if v.zlecone else v.etykieta
            krok_stan = "decyzja"
        else:
            pl_napis = v.etykieta
            pl_ton = "gray"
            meta = v.etykieta
            krok_stan = "blad" if v.klucz == "blad-oceny" else "czeka"
        return WidokNaglowka(
            widok=v,
            procent=procent,
            podpis=podpis,
            ton_wyniku=ton_wyniku,
            niegotowe=True,
            plakietka_napis=pl_napis,
            plakietka_ton=pl_ton,
            krok_oceny_stan=krok_stan,
            krok_oceny_meta=meta,
            podsumowanie_krokow=meta,
            podsumowanie_ton=pl_ton,
        )

    meta_gotowe = f"{round(procent)}%" if procent is not None else ""
    return WidokNaglowka(
        widok=v,
        procent=procent,
        podpis=podpis,
        ton_wyniku=ton_wyniku,
        niegotowe=False,
        krok_oceny_meta=meta_gotowe,
    )


def karta_oceny_mini(nag: WidokNaglowka) -> str:
    """Kafelek wyniku `.score-card` w nagłówku według `ofertaDoPodgladu`."""
    if nag.procent is None:
        return (
            f'<div class="score-card" aria-label="Ocena dopasowania: brak — {escape(nag.podpis, quote=True)}">'
            '<div class="score-card-top">'
            '<span class="score-card-val">—</span>'
            f'<span class="score-card-icon">{ikona("info-circle", 15)}</span></div>'
            f'<div class="score-card-label">{escape(nag.podpis)}</div>'
            "</div>"
        )
    proc_txt = f"{round(nag.procent)}%"
    szer = max(0, min(100, int(round(nag.procent))))
    klasa = f"score-card {nag.ton_wyniku}".strip()
    return (
        f'<div class="{klasa}" aria-label="Ocena dopasowania: {proc_txt} — {escape(nag.podpis, quote=True)}">'
        '<div class="score-card-top">'
        f'<span class="score-card-val">{proc_txt}</span>'
        f'<span class="score-card-icon">{ikona("check", 15)}</span></div>'
        f'<div class="score-card-label">{escape(nag.podpis)}</div>'
        f'<div class="score-card-bar"><div class="score-card-bar-fill" style="width:{szer}%;"></div></div>'
        "</div>"
    )


def plakietka(nag: WidokNaglowka | None) -> tuple[str, str] | None:
    """(HTML plakietki stanu, pusta linia stanu) dla niegotowego stanu wymogów albo `None`."""
    if not nag or not nag.niegotowe:
        return None
    return (
        f'<span class="static-badge {nag.plakietka_ton} cv-state-badge">{escape(nag.plakietka_napis)}</span>',
        "",
    )


def dopasuj_etapy(
    etapy: list[tuple[str, str]], nag: WidokNaglowka | None
) -> tuple[list[tuple[str, str, str]], tuple[str, str] | None]:
    """Zwraca `([(nazwa, stan, meta), ...], (podsumowanie, ton) | None)` dla paska 6 etapów."""
    wynik = [(nazwa, stan, "") for nazwa, stan in etapy]
    if not nag or len(wynik) < 6:
        return wynik, None
    if nag.niegotowe:
        wynik[2] = (wynik[2][0], nag.krok_oceny_stan, nag.krok_oceny_meta)
        for i in range(3, len(wynik)):
            wynik[i] = (wynik[i][0], "czeka", KROK_CZEKA)
        return wynik, (nag.podsumowanie_krokow, nag.podsumowanie_ton)
    if nag.krok_oceny_meta:
        wynik[2] = (wynik[2][0], wynik[2][1], nag.krok_oceny_meta)
    return wynik, None
