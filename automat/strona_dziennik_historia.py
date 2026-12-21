"""Karta „Historia pracy” ekranu Automat: cykle szukania, kroki modeli i ostatnie wysyłki."""

from __future__ import annotations

import datetime
import sqlite3
from html import escape

from automat import rama, strona_szablon as sz
from automat.cykl import KROKI as KROKI_CYKLU
from automat.dziennik_slowa import (
    KROKI_SZUKANIA,
    STATUSY_SZUKANIA,
    TRYBY_WYSYLKI,
    WYNIKI_WYSYLKI,
    opis_bledu_kroku,
    opis_dziennika,
)
from automat.ikony import ikona
from automat.strona_dziennik_tabele import (
    adres_dziennika,
    komorki,
    naglowek_z_podpowiedzia,
    powod,
    pusto_karta,
    tabela,
    tabela_tokenow,
)
from automat.strona_widok import Widok
from odsiew.model_krok_stan import formatuj_podkrok

ZAKLADKI_HISTORII = (
    ("cykle", "Cykle szukania", "Status kroków cyklu: zielony = gotowe, żółty = uwaga, szary = pominięto, czerwony = błąd."),
    ("modele", "Kroki modeli", "Ostatnie 50 wywołań modeli AI z liczbą tokenów i odczytem z pamięci podręcznej."),
    ("wysylki", "Ostatnie wysyłki", "Ostatnie 30 zadań wysyłki zgłoszeń wraz ze statusem i powodem."),
)

# Krótkie etykiety kroków do kafelków historii.
KROKI_KROTKIE: dict[str, str] = {
    "czujka": "Czujka",
    "odsiew": "Odsiew",
    "pytania_trybu": "Tryb pracy",
    "kanal": "Kanał",
    "wymogi": "Wymogi",
    "ocena": "Dopasowanie",
    "wybor": "Wybór",
    "potok": "Pisanie CV",
    "audyt_formatu": "Format ofert",
    "strona": "Odświeżenie",
}


def _czas_trwania(sekundy: float) -> str:
    s = round(float(sekundy or 0.0))
    if s <= 0:
        return ""
    return f"{s} s" if s < 60 else f"{s // 60} min {s % 60} s"


def _ikona_kroku(stan: str) -> str:
    if stan == "ok":
        return ikona("check", 12, grubosc=3)
    if stan == "warn":
        return ikona("exclamation", 12, grubosc=2.6)
    if stan == "error":
        return ikona("x", 12, grubosc=2.8)
    if stan == "running":
        return '<svg width="11" height="11" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="12" cy="12" r="6" /></svg>'
    return ikona("minus", 12, grubosc=2.6)


def _stan_chipa(status: str | None, biezacy: bool = False) -> str:
    if biezacy:
        return "running"
    if status == "ok":
        return "ok"
    if status == "ostrzezenie":
        return "warn"
    if status == "blad":
        return "error"
    return "skip"


def _wiersz_cyklu(c: dict, formatuj_kiedy, *, aktywny: dict | None = None) -> str:
    trwa = aktywny is not None
    ma_blad = bool(c.get("bledy"))
    klasy = "cycle-row" + (" is-running" if trwa else "") + (" has-error" if ma_blad else "")
    kiedy_txt = f"Teraz · start {aktywny['od']}" if (trwa and aktywny.get("od")) else formatuj_kiedy(c)
    podkrok_txt = formatuj_podkrok(aktywny["podkrok"]) if (trwa and aktywny.get("podkrok")) else ""
    opis_liczb = (aktywny.get("opis_liczb") or "") if trwa else ""
    trwanie = (
        _czas_trwania(c.get("czas_s", 0.0))
        if not trwa
        else (opis_liczb or f"krok {aktywny['krok_nr']}/{len(KROKI_CYKLU)}") + (f" · {podkrok_txt}" if podkrok_txt else "")
    )
    dane = c.get("podsumowanie", {})
    nowe, cv = dane.get("nowe"), dane.get("cv")
    wynik_czesci = [
        f"{nowe} {sz.liczebnik(nowe, 'nowa', 'nowe', 'nowych')}" if nowe is not None else "— nowych",
        f"{cv if cv is not None else '—'} CV",
    ]
    if dane.get("uwagi"):
        n = dane["uwagi"]
        wynik_czesci.append(f"{n} {sz.liczebnik(n, 'uwaga portalu', 'uwagi portali', 'uwag portali')}")
    elif dane.get("portale"):
        n = dane["portale"]
        wynik_czesci.append(f"{n}/{n} OK")
    wynik_txt = " · ".join(wynik_czesci)
    numer = f"Cykl #{c['numer']}" if c.get("numer") else "Cykl w toku"

    badge = ""
    if trwa:
        tip_trwa = f"Cykl działa teraz w tle — {opis_liczb}." if opis_liczb else "Cykl działa teraz w tle."
        badge = f'<span class="static-badge blue" tabindex="0"{rama.atrybuty_podpowiedzi(tip_trwa)}><span class="badge-dot" aria-hidden="true"></span>W trakcie</span>'
    elif ma_blad:
        badge = f'<span class="static-badge red" tabindex="0"{rama.atrybuty_podpowiedzi("Cykl zakończył się błędem kroku.")}><span class="badge-dot" aria-hidden="true"></span>Błąd</span>'

    uwagi_map = c.get("uwagi_krokow") or {}
    aktywne_set = set(aktywny.get("aktywne_kroki") or ([aktywny["krok_klucz"]] if aktywny else ())) if trwa else set()
    postep_kroki = ((aktywny.get("postep") or {}).get("kroki") or {}) if trwa else {}
    chipy = []
    for k in KROKI_CYKLU:
        pelna = KROKI_SZUKANIA.get(k, k)
        krotka = KROKI_KROTKIE.get(k, pelna)
        biez = trwa and k in aktywne_set
        st = c["kroki"].get(k)
        chip_cls = _stan_chipa(st, biez)
        postep_k = postep_kroki.get(k) if isinstance(postep_kroki.get(k), dict) else {}
        ile_w_toku = int(postep_k.get("liczba") or 0)
        if biez:
            if postep_k.get("czeka"):
                stan_slow = str(postep_k["czeka"])
            elif podkrok_txt and k == "odsiew":
                stan_slow = f"w trakcie: {podkrok_txt}"
            elif ile_w_toku:
                stan_slow = f"w trakcie ({ile_w_toku})"
            else:
                stan_slow = "w trakcie"
        else:
            stan_slow = STATUSY_SZUKANIA.get(st, "nie uruchomiono")
        uw = opis_dziennika(uwagi_map.get(k, ""))
        tip = f"{pelna}: {stan_slow}" + (f" — {uw}" if uw else ".")
        chipy.append(
            f'<div class="step-chip {chip_cls}" role="listitem" tabindex="0"{rama.atrybuty_podpowiedzi(tip)}>'
            f'{_ikona_kroku(chip_cls)}<span class="step-chip-label">{escape(krotka)}</span></div>'
        )

    bledy_html = ""
    if ma_blad or c.get("blad_ustawien"):
        cz = []
        if ma_blad:
            cz.append(powod("\n".join(map(opis_bledu_kroku, c["bledy"])), f"Błędy: {len(c['bledy'])}"))
        if c.get("blad_ustawien"):
            cz.append('<a class="cv-btn-outline cv-btn-sm" href="start">Kreator ustawień</a>')
        bledy_html = f'<div class="cv-dz-cycle-err">{"".join(cz)}</div>'

    ostrzezenie = uwagi_map.get("limit_modelu")
    limit_html = f'<p class="cv-dz-cycle-err" role="status">{escape(ostrzezenie)}</p>' if ostrzezenie else ""
    czas_html = f'<span class="cycle-time">{escape(kiedy_txt)}{f" · {escape(trwanie)}" if trwanie else ""}</span>'
    return (
        f'<article class="{klasy}">'
        '<div class="cycle-row-top"><div class="cycle-id-group">'
        f'<span class="cycle-id tip-inline" tabindex="0"{rama.atrybuty_podpowiedzi(f"{kiedy_txt} · {wynik_txt}")}>{numer}</span>'
        f"{czas_html}{badge}</div>"
        f'<span class="cycle-outcome">{escape(wynik_txt)}</span></div>'
        f'<div class="step-markers" role="list" aria-label="Status kroków cyklu">{"".join(chipy)}</div>'
        f"{limit_html}{bledy_html}</article>"
    )


def _wysylki_html(w: Widok, formatuj_czas) -> str:
    try:
        lista = w.s.w_zamku(lambda db: db.execute("SELECT * FROM wysylki ORDER BY id DESC LIMIT 30").fetchall())
    except sqlite3.OperationalError:
        lista = []
    if not lista:
        return pusto_karta("Brak zadań wysyłki.")
    wiersze = []
    for r in lista:
        wynik = r["wynik"] or ""
        et_wynik = WYNIKI_WYSYLKI.get(wynik, "W toku" if not wynik else "Nieznany")
        ton = "green" if wynik == "WYSLANA" else ("amber" if wynik in ("WYSLANA_NIEPOTWIERDZONA", "ZATRZYMANA") else "gray")
        wiersze.append(
            "<tr>" + komorki(
                escape(formatuj_czas(r["zlecono"], w.dzis)),
                f'<a href="oferta/{r["tab"]}/{r["wiersz"]}">{r["tab"]}/{r["wiersz"]}</a>',
                escape(TRYBY_WYSYLKI.get(r["tryb"], "Nieznany")),
                escape(r["system"] or "—"),
                f'<span class="static-badge {ton}"><span class="badge-dot" aria-hidden="true"></span>{escape(et_wynik)}</span>',
                powod(r["powod"]),
            ) + "</tr>"
        )
    return tabela(("Kiedy", "Oferta", "Tryb", "System", "Wynik", "Powód"), wiersze)


def karta_historia(
    w: Widok,
    dane_cykli: list[dict],
    aktywny: dict | None,
    zakladka: str,
    filtr: str,
    rozwin: bool,
    formatuj_kiedy,
    formatuj_czas,
) -> str:
    """Prawa karta dolnej sekcji: 3 zakładki (Cykle szukania, Kroki modeli, Ostatnie wysyłki)."""
    nag = naglowek_z_podpowiedzia(
        "h2", "cv-card-title", "", "Historia pracy",
        "Dziennik cykli szukania, wywołań modeli AI i wysłanych aplikacji. Najedź na kroki po szczegóły.",
    )
    przyciski = []
    for kl, et, tip in ZAKLADKI_HISTORII:
        akt = kl == zakladka
        href = adres_dziennika(w.okno, filtr, "wszystkie" if rozwin else "", kl, "historia")
        przyciski.append(
            f'<a class="history-tab{" active" if akt else ""}" role="tab" href="{href}" '
            f'aria-selected="{"true" if akt else "false"}"'
            f'{rama.atrybuty_podpowiedzi(tip)}>{et}</a>'
        )
    zakladki_html = f'<div class="history-tabs" role="tablist" aria-label="Zakładki historii pracy">{"".join(przyciski)}</div>'

    wiersze_cykli = []
    if aktywny:
        c_akt = {
            "cykl": aktywny["cykl"], "kroki": aktywny["kroki"],
            "uwagi_krokow": aktywny.get("uwagi") or {},
        }
        zapisany = next((c for c in dane_cykli if c["cykl"] == aktywny["cykl"]), None)
        if zapisany:
            c_akt.update(
                numer=zapisany["numer"],
                podsumowanie=zapisany["podsumowanie"],
                bledy=zapisany.get("bledy") or [],
                blad_ustawien=bool(zapisany.get("blad_ustawien")),
            )
        wiersze_cykli.append(_wiersz_cyklu(c_akt, formatuj_kiedy, aktywny=aktywny))
    for c in dane_cykli:
        if len(wiersze_cykli) >= 5:
            break
        if aktywny and c["cykl"] == aktywny["cykl"]:
            continue
        wiersze_cykli.append(_wiersz_cyklu(c, formatuj_kiedy))
    panel_cykle = f'<div class="cycle-list">{"".join(wiersze_cykli)}</div>' if wiersze_cykli else pusto_karta("Brak zapisanych cykli szukania.")

    try:
        tab_tok = tabela_tokenow(w.s, lambda iso: formatuj_czas(iso, w.dzis))
    except sqlite3.OperationalError:
        tab_tok = ""
    panel_modele = tab_tok or pusto_karta("Brak zarejestrowanych wywołań modeli.")
    panel_wysylki = _wysylki_html(w, formatuj_czas)

    panele = "".join(
        f'<div class="cv-dz-panel" data-dz-panel="{kl}" role="tabpanel"{"" if kl == zakladka else " hidden"}>{tresc}</div>'
        for kl, tresc in (("cykle", panel_cykle), ("modele", panel_modele), ("wysylki", panel_wysylki))
    )
    return (
        '<section class="cv-card" id="historia" aria-label="Historia pracy">'
        f'<div class="card-head">{nag}{zakladki_html}</div>{panele}</section>'
    )
