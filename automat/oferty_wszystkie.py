"""Lista wszystkich ofert na ekranie `/oferty` (sortowanie, liczniki zakładek i sekcja tabeli).

Kolejność wybiera człowiek kliknięciem nagłówka dowolnej kolumny (`?sort=…&kierunek=rosnaco|malejaco`, drugi klik odwraca
kierunek): domyślnie najnowsze znalezione pierwsze; „ocena” to werdykt automatu, w nim ocena wstępna w procentach
malejąco; „stawka” to dolna kwota przeliczona na miesiąc; kolumny z napisami idą alfabetycznie. Oferty bez wartości
w kolumnie są zawsze na końcu. Renderowanie wierszy, kart oceny i stronicowania leży w `automat/oferty_tabela.py`.
"""

from __future__ import annotations

from dataclasses import replace
from html import escape

from automat import agent_oferty, oferty_pusto, ponow_triaz_panel
from automat import oferty_filtry as f
from automat import oferty_karta as k
from automat import oferty_liczniki as ol
from automat import oferty_magazyn as om
from automat import oferty_sort as osort
from automat import oferty_stan as ostan
from automat import stan as st
from automat.ikony import ikona as ikona_tabler
from automat.oferty_tabela import WOLNE as WOLNE
from automat.oferty_tabela import czas as czas
from automat.oferty_tabela import wiersz as wiersz
from automat.oferty_tabela import znacznik_oceny as znacznik_oceny
from automat.strona_szablon import liczebnik

# kolejność werdyktów na liście: najlepiej ocenione na górze
KOLEJNOSC_OCEN = {"Pasuje": 0, "Do potwierdzenia": 1, "Bez oceny": 2, "Nie pasuje": 3}

# 6 sortowalnych kolumn (+ 7. kolumna Akcje = 7 kolumn z makiety); stanowisko, firma i źródło stoją razem w kolumnie 2.
NAGLOWKI = (("ocena",), ("stanowisko", "firma", "zrodlo"), ("miejsce",), ("stawka",), ("stan",), ("data",))


def liczba_fmt(n: int) -> str:
    """Liczba ze spacją co trzy cyfry: 11412 → „11 412”."""
    return f"{int(n):,}".replace(",", " ")


def _klucz_oceny(o: dict, rosnaco: bool) -> tuple | None:
    """Klucz kolumny „Ocena”: werdykt + procent (brak procentu za ofertami z procentem), całkowicie nieocenione na końcu."""
    slowo = om.ocena_slowem(o.get("triaz", ""), o.get("powod_odsiewu", ""))
    proc = f.ocena_procent(o)
    if slowo == "Bez oceny" and proc < 0:
        return None
    ranga = KOLEJNOSC_OCEN.get(slowo, len(KOLEJNOSC_OCEN))
    return (-ranga if rosnaco else ranga, 1 if proc < 0 else 0, proc if rosnaco else -proc)


def _napis(wartosc) -> str | None:
    """Napis do porównań alfabetycznych (bez wielkości liter i polskich znaków); pusty to brak wartości."""
    return f.normuj(str(wartosc or "").strip()) or None


def _klucz_stanu(w):
    """Klucz kolumny „Stan”: ten sam napis plakietki, który pokazuje wiersz tabeli."""
    apki = {(a["tab"], a["wiersz"]): a for a in w.s.wszystkie_aplikacje()}

    def klucz(o: dict):
        a = apki.get((o["tab"], o["id"])) or {}
        return _napis(ostan.plakietka_stanu(o, a.get("stan") or st.NOWA, a.get("powod") or "")[0])

    return klucz


KLUCZE_SORTU = {
    "stanowisko": lambda o: _napis(o.get("tytul")),
    "firma": lambda o: _napis(o.get("firma")),
    "zrodlo": lambda o: _napis(f.nazwa_portalu(o.get("portal", ""))),
    "miejsce": lambda o: _napis(k.miejsce(o)),
    "stawka": osort.stawka_liczba,
    "data": lambda o: osort.czas_sortu(o.get("pobrano")),
}


def podpis_sortu(filtry: f.Filtry) -> str:
    """Zdanie o bieżącej kolejności listy."""
    return osort.podpis(filtry.sort_kolumna, filtry.sort_rosnaco, f.KOLUMNY_SORTU)


def posortuj(lista: list, filtry: f.Filtry, w=None) -> list:
    """Lista (najnowsze pierwsze) w kolejności z adresu; sortowanie jest stabilne, więc remis zostaje najnowszy pierwszy."""
    kolumna, rosnaco = filtry.sort_kolumna, filtry.sort_rosnaco
    if kolumna == "ocena":
        return osort.uloz(lista, lambda o: _klucz_oceny(o, rosnaco), True)
    if kolumna == "stan":
        return osort.uloz(lista, _klucz_stanu(w), rosnaco) if w is not None else lista
    return osort.uloz(lista, KLUCZE_SORTU[kolumna], rosnaco)


def pasujace(w, filtry: f.Filtry) -> list:
    """Oferty z katalogu (`stan.db` ∪ `oferty.db`) pasujące do filtrów, w kolejności z nagłówka (domyślnie najnowsze)."""
    return posortuj([o for o in ol.katalog_ofert(w) if filtry.pasuje(o)], filtry, w)


def liczby_zakladek(w, filtry: f.Filtry) -> dict[str, int]:
    """Liczniki zakładek stanu ze wspólnego licznika (bez filtrów z `oferty_liczniki.policz`, z filtrami z katalogu)."""
    bazowe = replace(filtry, zakladka="", stan="", strona=1)
    if not bazowe.aktywne:
        return dict(ol.policz(w)["zakladki"])
    liczniki = {kl: 0 for kl, _ in ostan.ZAKLADKI}
    for z in ol.katalog_ofert(w):
        if not bazowe.pasuje(z):
            continue
        liczniki[""] += 1
        for kl in z["zakladki"]:
            if kl in liczniki:
                liczniki[kl] += 1
    return liczniki


def _stopka_licznik(ile: int, widoczne: int, nr: int, rozmiar: int) -> str:
    od_w = (nr - 1) * rozmiar + 1
    zakres = f"{liczba_fmt(od_w)}–{liczba_fmt(od_w + widoczne - 1)}" if widoczne else "0"
    odmiana = liczebnik(ile, "oferty", "ofert", "ofert")
    return (
        f'<span class="cv-count" data-count="{ile}">'
        f'<strong>{zakres}</strong> z <strong>{liczba_fmt(ile)}</strong> {odmiana}</span>'
    )


def naglowki(filtry: f.Filtry) -> str:
    kol, aktywna, rosnaco = f.KOLUMNY_SORTU, filtry.sort_kolumna, filtry.sort_rosnaco
    naglowki = []
    for klucze in NAGLOWKI:
        klucz = aktywna if aktywna in klucze else klucze[0]
        napis = "Stanowisko i firma" if len(klucze) > 1 else kol[klucz].napis
        nowy = osort.po_kliku(klucz, aktywna, rosnaco, kol)
        adres = escape(filtry.adres_sortu(klucz, nowy), quote=True)
        aktywny = klucz == aktywna
        nazwa_ikony = ("sort-asc" if rosnaco else "sort-desc") if aktywny else "sort-neutral"
        strzalka = ikona_tabler(nazwa_ikony, 14 if aktywny else 13, grubosc=2.6 if aktywny else 2.2)
        tip = escape(osort.podpis(klucz, nowy, kol), quote=True)
        naglowki.append(
            f'<th{osort.aria(klucze, aktywna, rosnaco)}><a class="cv-sort" href="{adres}" '
            f'data-sort="{klucz}" data-tooltip="{tip}">{napis} '
            f'<span class="cv-sort-strzalka" aria-hidden="true">{strzalka}</span></a></th>'
        )
    return "".join(naglowki)


def _rozmiary_strony(filtry: f.Filtry) -> str:
    opcje = []
    for rozmiar in f.ROZMIARY_STRONY:
        if rozmiar == filtry.na_stronie:
            opcje.append(f'<span class="size-btn active" aria-current="true">{rozmiar}</span>')
        else:
            adres = escape(filtry.adres(strona=1, na_stronie=rozmiar), quote=True)
            opcje.append(f'<a class="size-btn" href="{adres}">{rozmiar}</a>')
    return f'<div class="page-size-group" aria-label="Liczba wierszy na stronie"><span>Na stronie:</span>{"".join(opcje)}</div>'


def _pasek_kontekstu(filtry: f.Filtry, ile: int) -> str:
    if filtry.zakladka == "pominieta":
        return (
            '<div class="context-strip">'
            '<span>Najedź na wybraną ofertę lub ikonę ⓘ przy jej stanie, aby zobaczyć <strong>powód decyzji automatu</strong>. Jeśli któraś Cię zaciekawi, kliknij „Pisz mimo to”.</span>'
            f'<span class="context-strip-meta tabular">{liczba_fmt(ile)} pominiętych</span>'
            "</div>"
        )
    if filtry.zakladka in ("pytania", "zatrzymane", "pytania-blokady"):
        return (
            '<div class="context-strip amber">'
            '<span>Te oferty czekają na krótką odpowiedź lub wybór linku. Najedź na ofertę lub jej stan, aby zobaczyć <strong>powód zatrzymania</strong>.</span>'
            f'<span class="context-strip-meta tabular">{liczba_fmt(ile)} do odblokowania</span>'
            "</div>"
        )
    return ""


def _strony(adres, nr: int, stron: int) -> str:
    numery = sorted({1, stron, *range(max(1, nr - 2), min(stron, nr + 2) + 1)})
    czesci, poprzedni = [], 0
    czesci.append(
        f'<a class="page-btn" href="{escape(adres(nr - 1), quote=True)}">‹ Poprzednia</a>'
        if nr > 1
        else '<span class="page-btn is-disabled" aria-disabled="true">‹ Poprzednia</span>'
    )
    for n in numery:
        if n - poprzedni > 1:
            czesci.append('<span class="page-ellipsis" aria-hidden="true">…</span>')
        czesci.append(
            f'<span class="page-btn active" aria-current="page">{n}</span>'
            if n == nr
            else f'<a class="page-btn" href="{escape(adres(n), quote=True)}">{n}</a>'
        )
        poprzedni = n
    czesci.append(
        f'<a class="page-btn" href="{escape(adres(nr + 1), quote=True)}">Następna ›</a>'
        if nr < stron
        else '<span class="page-btn is-disabled" aria-disabled="true">Następna ›</span>'
    )
    return f'<nav class="pagination" aria-label="Stronicowanie katalogu">{"".join(czesci)}</nav>'


def sekcja(w, filtry: f.Filtry, lista: list) -> str:
    """Karta z tabelą jednej strony listy i stopką stronicowania; pusta lista daje komunikat z `oferty_pusto`."""
    blad = getattr(w, "blad_magazynu", "")
    ostrzezenie = (
        '<div class="cv-oferty-alert" role="alert">'
        f"Nie udało się odczytać magazynu ofert ({escape(blad)}). Lista pokaże się w pełni po naprawie pliku."
        "</div>"
        if blad
        else ""
    )
    if not lista:
        tekst = oferty_pusto.tekst(filtry, blad)
        stopka = _stopka_licznik(0, 0, 1, filtry.na_stronie)
        ik_pusto = ikona_tabler("briefcase" if (not filtry.aktywne and not blad) else "search", 24)
        kl_ik = "empty-icon mint" if (not filtry.aktywne and not blad) else "empty-icon"
        return (
            '<section class="table-card" id="wszystkie" aria-label="Lista ofert">'
            f'<div class="empty-box"><div class="{kl_ik}">{ik_pusto}</div>'
            f'<p class="empty-msg">{escape(tekst)}</p></div>'
            f'<div class="table-footer cv-table-foot"><div class="footer-info tabular">{stopka}</div>{_rozmiary_strony(filtry)}</div>'
            "</section>"
        )
    strona, stron = f.strona_listy(lista, filtry.strona, filtry.na_stronie)
    nr = min(filtry.strona, stron)
    stany = {(a["tab"], a["wiersz"]): a for a in w.s.wszystkie_aplikacje()}
    glowa = naglowki(filtry) + '<th class="col-actions"><span class="th-static">Akcje</span></th>'
    wroc = filtry.adres()
    tabela = (
        '<div class="table-scroll cv-oferty-tabela">'
        f'<table class="offers-table"><thead><tr>{glowa}</tr></thead><tbody>'
        + "".join(wiersz(w, o, stany, wroc) for o in strona)
        + "</tbody></table></div>"
    )
    kol_sort = f.KOLUMNY_SORTU[filtry.sort_kolumna]
    sort_info = (
        '<span class="footer-sep" aria-hidden="true">•</span>'
        f'<span>Sortowanie: <strong>{escape(kol_sort.napis)} {osort.STRZALKI[filtry.sort_rosnaco]}</strong></span>'
    )
    stopka_lewo = _stopka_licznik(len(lista), len(strona), nr, filtry.na_stronie) + sort_info
    paginacja = _strony(lambda numer: filtry.adres(strona=numer), nr, stron)
    return (
        f'<section class="table-card" id="wszystkie" aria-label="Lista ofert">'
        f"{ostrzezenie}{_pasek_kontekstu(filtry, len(lista))}{ponow_triaz_panel.zbiorcza(w, strona)}{tabela}"
        f'<div class="table-footer cv-table-foot">'
        f'<div class="footer-info tabular">{stopka_lewo}</div><div class="footer-controls">{_rozmiary_strony(filtry)}{paginacja}</div></div>'
        f"{agent_oferty.okno()}</section>"
    )
