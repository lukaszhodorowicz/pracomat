"""Pulpit panelu: kafelki „dziś w liczbach”, oferty czekające na decyzję, wysłane, pominięte i „Skąd są oferty” per portal.

Liczby dnia biorą się z tabel `portale_biegi` (znalezione, skąd) i `aplikacje` (przygotowane, wysłane, czekają) w stan.db;
strona niczego nie liczy sama poza sumami i paskami. Bez JavaScriptu: kafelek „czekają” to zwykły link do `#czekaja` na Pulpicie.
"""

from __future__ import annotations

import sqlite3
from html import escape

from automat import dziennik
from automat import stan as st
from automat import strona_oferty as so
from automat import strona_szablon as sz
from automat.strona_karty import NAZWY_PORTALI
from automat.strona_widok import STANY_CZEKA, STANY_WYSLANE, Widok

PRZYGOTOWANE = (
    st.CV_GOTOWE,
    st.DO_WYSYLKI,
    st.W_WYSYLCE,
    st.PROBA,
    st.WYSLANA,
    st.WYSLANA_NIEPOTW,
)
TOP_PORTALI = 4
KROKI = (
    ("Szukam", "nowych ofert regularnie, o stałych porach."),
    ("Wybieram", "te, które pasują do Twojego CV."),
    ("Piszę", "CV i list pod każdą z nich."),
    ("Ty decydujesz", ", co wysłać."),
)


def _podpis_pasowaly(pominiete: int) -> str:
    """Podpis kafelka „Pasowały do Ciebie” z poprawną odmianą liczby pominiętych ofert."""
    if not pominiete:
        return "Tyle ofert uznałem dziś za pasujące."
    oferta = sz.liczebnik(pominiete, "ofertę", "oferty", "ofert")
    return f"Tyle ofert uznałem dziś za pasujące. {pominiete} {oferta} pominąłem."


def portale_dzis(w: Widok) -> list:
    """[(nazwa portalu po ludzku, nowe dziś)] od największej; pusta lista przy braku tabel dziennika."""
    try:
        wynik = w.s.w_zamku(
            lambda db: dziennik.nowe_per_portal(db, w.dzis.isoformat())
        )
        return [(NAZWY_PORTALI.get(p, p), n) for p, n in wynik]
    except sqlite3.OperationalError:
        return []


def zbior_dnia(w: Widok) -> list:
    """Aplikacje „na dziś”: ruszone dziś albo czekające na decyzję (bez NOWA, pominiętych i odrzuconych).

    Wszystkie kafelki liczą z tego jednego zbioru, więc „pasowały” nigdy nie jest mniejsze niż „przygotowane”,
    „wysłane” i „czekają”.
    """
    stany = tuple(x for x in st.PRZEJSCIA if x not in (st.NOWA, st.POMINIETA, st.ODRZUCONA))
    return [a for a in w.aplikacje(stany) if w.dzisiaj(a) or a["stan"] in STANY_CZEKA]


def liczby_dnia(w: Widok) -> dict:
    """Liczby kafelków i sumy do zdania powitalnego ze wspólnego licznika ofert (`oferty_liczniki.policz`)."""
    from automat import oferty_liczniki as ol  # noqa: PLC0415

    bieg = w.s.ostatni_bieg()
    liczby = (bieg["wynik"].get("liczby") or {}) if bieg else {}
    dzien = zbior_dnia(w)
    pol = ol.policz(w)

    def ile(stany: tuple) -> int:
        return sum(1 for a in dzien if a["stan"] in stany)

    return {
        "znalezione": sum(n for _, n in portale_dzis(w)),
        "pasowaly": len(dzien) + len(so.kolejka_wolna(w)),
        "pominiete": int(liczby.get("pominiete", 0)),
        "przygotowane": ile(PRZYGOTOWANE),
        "cv_gotowe": pol["cv_gotowe"],
        "wyslane": pol["wyslane_dzis"],
        "czekaja": ile(STANY_CZEKA),
        "do_decyzji": pol["do_decyzji_dzis"],
    }


def _kafelek(ik: str, tytul: str, liczba: int, opis: str, link: str = "") -> str:
    glowa = f'<div class="stat-top"><span class="stat-ico">{sz.ikona(ik)}</span>{escape(tytul)}</div>'
    cialo = f'<div class="stat-num">{liczba}</div><div class="stat-sub">{escape(opis)}</div>'
    if link:
        return (
            f'<a class="stat hot" href="{link}">{glowa}{cialo}<span class="stat-go">Przejdź do nich '
            f"{sz.ikona('arrow', 'i-xs')}</span></a>"
        )
    return f'<div class="stat">{glowa}{cialo}</div>'


def kafelki(w: Widok, l: dict) -> str:
    wiersze = (
        _kafelek(
            "search",
            "Znalezione oferty",
            l["znalezione"],
            "Tyle nowych ogłoszeń przejrzałem dziś.",
        ),
        _kafelek(
            "target",
            "Pasowały do Ciebie",
            l["pasowaly"],
            _podpis_pasowaly(l["pominiete"]),
        ),
        _kafelek(
            "doc",
            "Przygotowane CV",
            l["przygotowane"],
            "Do pasujących ofert napisałem CV i list.",
        ),
        _kafelek(
            "send",
            "Wysłane",
            l["wyslane"],
            "Tyle zgłoszeń poszło dziś do firm, po Twojej zgodzie.",
        ),
        _kafelek(
            "clock",
            "Czekają na Twoją akceptację",
            l["czekaja"],
            "Tyle ofert czeka, aż zdecydujesz.",
            link="#czekaja",  # sekcja na tym samym Pulpicie; ekran Oferty nie ma kart (D-2026-11-18-01)
        ),
    )
    return sz.sekcja(
        "chart",
        "Dziś w liczbach",
        None,
        "Co zrobiłem od rana. Liczby dotyczą tylko dzisiejszego dnia.",
        f'<div class="stats">{"".join(wiersze)}</div>',
    )


def skad_oferty(w: Widok, l: dict) -> str:
    """Panel z paskami: portale od największego (cztery pierwsze osobno, reszta jako „Inne strony”)."""
    lista = portale_dzis(w)
    if not lista:
        return sz.panel_boczny(
            "map",
            "Skąd są oferty",
            "Dziś jeszcze nie szukałem.",
            '<p class="state-sub">Gdy znajdę nowe ogłoszenia, zobaczysz tu, z jakich stron.</p>',
        )
    glowne, inne = lista[:TOP_PORTALI], sum(n for _, n in lista[TOP_PORTALI:])
    wiersze = glowne + ([("Inne strony", inne)] if inne else [])
    maks = max(n for _, n in wiersze)
    paski = "".join(
        f'<div class="src"><span>{escape(p)}</span><span class="src-bar"><i style="width: {n / maks * 100:.1f}%"></i></span><b>{n}</b></div>'
        for p, n in wiersze
    )
    razem = (
        f'<div class="src-total"><span>Razem dziś</span><b>{l["znalezione"]}</b></div>'
    )
    return sz.panel_boczny(
        "map",
        "Skąd są oferty",
        f"Gdzie dziś znalazłem {l['znalezione']} {sz.liczebnik(l['znalezione'], 'nowe ogłoszenie', 'nowe ogłoszenia', 'nowych ogłoszeń')}.",
        paski + razem,
    )


def jak_to_dziala() -> str:
    kroki = "".join(
        f'<li><span class="step-n">{i}</span><span><b>{escape(a)}</b> {escape(b)}</span></li>'
        for i, (a, b) in enumerate(KROKI, 1)
    )
    return sz.panel_boczny(
        "help", "Jak to działa", "", f'<ol class="steps">{kroki}</ol>'
    )


def powitanie(l: dict) -> str:
    """Zdanie pod nagłówkiem: ile przejrzałem, ile pasowało i ile czeka."""
    if l["znalezione"]:
        a = f"Dziś przejrzałem <strong>{l['znalezione']} {sz.liczebnik(l['znalezione'], 'nową ofertę', 'nowe oferty', 'nowych ofert')}</strong>. "
    else:
        a = "Dziś jeszcze nie przejrzałem nowych ofert. "
    b = (
        f"Do Ciebie {sz.liczebnik(l['pasowaly'], 'pasowała', 'pasowały', 'pasowało')} {l['pasowaly']}. "
        if l["pasowaly"]
        else ""
    )
    c = (
        f"<strong>{l['czekaja']} {sz.liczebnik(l['czekaja'], 'czeka', 'czekają', 'czeka')} na Twoją decyzję</strong>."
        if l["czekaja"]
        else "Nic nie czeka na Twoją decyzję."
    )
    return a + b + c


def strona_pulpit(w: Widok, zapytanie: dict | None = None) -> str:
    """Ekran Do zrobienia (`/`)."""
    from automat import dzis_ekran  # noqa: PLC0415 — dzis_ekran używa liczb i portali z tego modułu

    return dzis_ekran.strona(w, zapytanie)
