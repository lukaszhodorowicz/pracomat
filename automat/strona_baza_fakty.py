"""Ekran faktów bazy wiedzy (E07/E08/E12/E13) w nowym wyglądzie `moje-cv.html`.

Dwukolumnowy układ: po lewej lista działów bazy pogrupowana na Rdzeń profilu, Umiejętności oraz Granice i zasady;
po prawej wpisy pogrupowane według ról/sekcji z przyciskami „Popraw” i „Usuń” oraz edycją i potwierdzeniem usunięcia
w miejscu (`strona_baza_fakty_formy`). Opisy opcji siedzą w atrybutach `data-tooltip`.
"""

from __future__ import annotations

from collections import Counter
from html import escape
from pathlib import Path

from automat import baza_akcje as ba
from automat import baza_czytaj as bc
from automat import baza_dzialy as dz
from automat import baza_gotowosc as bg
from automat import rama
from automat import strona_baza_czesci as cz
from automat import strona_baza_fakty_formy as formy
from automat import strona_baza_filtry as filtry
from automat import strona_baza_wyciag as sbw
from automat import strona_szablon as sz
from automat.ikony import ikona
from automat.strona_widok import Widok

_wybor_rodzaju = formy.wybor_rodzaju


def _konflikty_bazy(w: Widok) -> tuple[set[str], set[str]]:
    """Zwraca `(skroty_sprzecznych_wpisow, slugi_dzialow_ze_sprzecznoscia)` z `baza_gotowosc`."""
    g = bg.gotowosc(bg.dane_z_konfiguracji(w.kon))
    skroty: set[str] = set()
    tematy: set[str] = set()
    for s in g["sprzecznosci"]:
        for klucz in ("fakt", "zakaz"):
            wpis = s[klucz]
            skroty.add(wpis["skrot"])
            tematy.add(dz.dzial(wpis))
    return skroty, tematy


def lista_dzialow(
    pliki: list[dict], aktywny_slug: str, konflikt_tematy: set[str] | None = None
) -> str:
    """Lewa kolumna działów bazy pogrupowana na Rdzeń profilu, Umiejętności i Granice i zasady (`id="tematy"`)."""
    konflikty = konflikt_tematy or set()
    wpisy = dz.wpisy(pliki)
    razem = len(wpisy)
    liczniki = Counter(dz.dzial(x) for x in wpisy)
    wszystkie_akt = aktywny_slug == ""
    wszystkie = (
        '<div class="kb-group">'
        f'<a class="kb-section-btn{" active" if wszystkie_akt else ""}" href="baza?dzial=wszystkie"'
        f'{" aria-current=\"page\"" if wszystkie_akt else ""}'
        f'{rama.atrybuty_podpowiedzi("Pełna lista potwierdzonych faktów, granic i zakazów ze wszystkich działów.", "right")}>'
        '<span class="kb-section-left"><span class="kb-section-name">Wszystkie działy</span></span>'
        f'<span class="kb-section-count{" zero" if razem == 0 else ""}">{razem}</span></a></div>'
    )
    grupy_html = []
    for nazwa_grupy, pozycje in dz.GRUPY:
        linki = []
        for t_slug, t_nazwa in pozycje:
            t_ile = liczniki[t_slug]
            jest_akt = t_slug == aktywny_slug
            konflikt_tag = '<span class="kb-conflict-tag">Konflikt</span>' if t_slug in konflikty else ""
            tip = cz.opis_tematu(t_slug)
            linki.append(
                f'<a class="kb-section-btn{" active" if jest_akt else ""}" '
                f'href="baza/fakty/{escape(t_slug, quote=True)}"'
                f'{" aria-current=\"page\"" if jest_akt else ""}{rama.atrybuty_podpowiedzi(tip, "right")}>'
                f'<span class="kb-section-left"><span class="kb-section-name">{escape(t_nazwa)}</span>{konflikt_tag}</span>'
                f'<span class="kb-section-count{" zero" if t_ile == 0 else ""}">{t_ile}</span></a>'
            )
        grupy_html.append(
            f'<div class="kb-group"><div class="kb-group-label">{escape(nazwa_grupy)}</div>{"".join(linki)}</div>'
        )
    return (
        '<nav class="kb-sidebar" id="tematy" aria-label="Działy bazy">'
        '<div class="kb-sidebar-head"><span class="kb-sidebar-title">Działy bazy</span></div>'
        f"{wszystkie}{''.join(grupy_html)}</nav>"
    )


def wiersz_czytaj(
    w_: dict, *, konflikt_skroty: set[str] | None = None, sekcja_etykieta: str = ""
) -> str:
    """Wiersz wpisu w trybie odczytu: plakietki tylko dla granicy/zakazu/sprzeczności, treść, źródło, Popraw i Usuń."""
    skrot = escape(w_["skrot"], quote=True)
    znak = w_["znacznik"]
    jest_konflikt = w_["skrot"] in (konflikt_skroty or set())
    plakietki = []
    if znak == bc.GRANICA:
        plakietki.append(
            '<span class="entry-badge boundary" tabindex="0"'
            f'{rama.atrybuty_podpowiedzi("Granica zakresu — automat nie może wyolbrzymiać tego doświadczenia.")}>Granica</span>'
        )
    elif znak == bc.ZAKAZ:
        plakietki.append(
            '<span class="entry-badge ban" tabindex="0"'
            f'{rama.atrybuty_podpowiedzi("Zakaz — automat nigdy nie użyje tego tematu w CV.")}>Zakaz</span>'
        )
    if jest_konflikt:
        plakietki.append(
            '<span class="entry-badge conflict" tabindex="0"'
            f'{rama.atrybuty_podpowiedzi("Ten wpis jest sprzeczny z innym wpisem w bazie. Popraw lub usuń jeden z wpisów.")}>Sprzeczność</span>'
        )
    if sekcja_etykieta:
        plakietki.append(f'<span class="entry-section-pill">{escape(sekcja_etykieta)}</span>')
    linia_plakietek = f'<div class="fact-badges-line">{"".join(plakietki)}</div>' if plakietki else ""
    zrodlo = escape(w_.get("zrodlo") or "baza")
    data = cz.po_polsku(w_.get("data", ""))
    meta_czesci = [f"<span>Źródło: {zrodlo}</span>"]
    if data:
        meta_czesci.extend(('<span class="fact-meta-sep" aria-hidden="true">·</span>', f"<span>potwierdzono {data}</span>"))
    if jest_konflikt:
        if meta_czesci:
            meta_czesci.append('<span class="fact-meta-sep" aria-hidden="true">·</span>')
        meta_czesci.append('<a class="fact-conflict-link" href="baza#sprzecznosci">Zobacz sprzeczność</a>')
    meta = f'<div class="fact-meta">{"".join(meta_czesci)}</div>'
    rodzaje = " ".join(filtry.rodzaje(w_))
    szukaj = escape(" ".join((w_["tresc"], w_["sekcja"], sekcja_etykieta, w_.get("zrodlo") or "")), quote=True)
    return (
        f'<div class="fact-row{" is-conflict" if jest_konflikt else ""}" id="fakt-{skrot}" data-fact-types="{rodzaje}" data-fact-text="{szukaj}">'
        f'<div class="fact-main">{linia_plakietek}<div class="fact-text">{sbw.tekst_faktu(w_["tresc"])}</div>{meta}</div>'
        '<div class="fact-actions">'
        f'<a class="btn-fact-edit" href="baza/popraw?skrot={skrot}#fakt-{skrot}" aria-label="Popraw fakt"'
        f'{rama.atrybuty_podpowiedzi("Popraw wpis w bazie. Zmiany nie nadpisują wcześniej wysłanych plików PDF.")}>'
        '<span>Popraw</span></a>'
        f'<a class="btn-fact-delete" href="baza/usun?skrot={skrot}#fakt-{skrot}" aria-label="Usuń fakt"'
        f'{rama.atrybuty_podpowiedzi("Usuń wpis z bazy. Wcześniej wysłane pliki PDF pozostają bez zmian.")}>'
        '<span>Usuń</span></a></div></div>'
    )


def _bloki_wpisow_tematu(
    w: Widok, slug: str, wpisy: list[dict], tryb: str, aktywny_skrot: str, konflikt_skroty: set[str]
) -> str:
    """Grupuje kolejne wpisy tematu po nagłówku sekcji w `.role-group` lub `.flat-facts-box`."""
    grupy: dict[tuple[str, str], list[dict]] = {}
    for x in wpisy:
        klucz = (x["plik"], x["sekcja"]) if slug == "doswiadczenie" and x["sekcja"] else ("", "")
        grupy.setdefault(klucz, []).append(x)
    bloki = []
    for (_, sek), lista in grupy.items():
        wiersze = [
            formy.wiersz_popraw(w, slug, x)
            if tryb == "popraw" and x["skrot"] == aktywny_skrot
            else formy.wiersz_usun(w, slug, x)
            if tryb == "usun" and x["skrot"] == aktywny_skrot
            else wiersz_czytaj(x, konflikt_skroty=konflikt_skroty)
            for x in lista
        ]
        if slug == "doswiadczenie":
            ile = len(lista)
            stanowiska = {
                x["tresc"].partition(" — ")[2].rstrip(".") for x in lista
                if sek and not x["znacznik"] and x["nazwa"] == "Stanowisko"
            } - {""}
            rola = next(iter(stanowiska)) if len(stanowiska) == 1 else ""
            tytul_roli = rola or sek or "Pozostałe wpisy z doświadczenia"
            metadane = f'<span class="role-group-meta">{escape(sek)}</span>' if rola else ""
            bloki.append(
                '<div class="role-group"><div class="role-group-header">'
                f'<div class="role-group-title-wrap"><span class="role-group-title">{escape(tytul_roli)}</span>{metadane}</div>'
                f'<span class="role-group-count">{ile} {sz.liczebnik(ile, "wpis", "wpisy", "wpisów")}</span>'
                f'</div><div>{"".join(wiersze)}</div></div>'
            )
        else:
            bloki.append(f'<div class="flat-facts-box">{"".join(wiersze)}</div>')
    return "".join(bloki)


def widok_wszystkich_dzialow(w: Widok, pliki: list[dict]) -> str:
    """Wnętrze zakładki „Fakty i granice” na `/baza`: po lewej działy bazy, po prawej wpisy z Popraw i Usuń."""
    konflikt_skroty, konflikt_tematy = _konflikty_bazy(w)
    wpisy = dz.wpisy(pliki)
    wiersze = "".join(
        wiersz_czytaj(x, konflikt_skroty=konflikt_skroty, sekcja_etykieta=dz.NAZWY[dz.dzial(x)])
        for x in wpisy
    )
    prawa = (
        '<div class="kb-content"><div class="kb-content-head"><div class="kb-section-header-row">'
        '<h2 class="kb-section-h2" tabindex="0"'
        f'{rama.atrybuty_podpowiedzi("Pełna lista potwierdzonych faktów, granic i zakazów ze wszystkich działów.")}>'
        f'<span>Wszystkie działy bazy</span>{rama.ikona_informacji()}</h2>'
        '<a class="cv-btn-subtle kb-add-entry" href="baza/fakty/doswiadczenie?dodaj=1#dodaj-fakt"'
        f'{rama.atrybuty_podpowiedzi("Dodaj nowy fakt, granicę zakresu lub zakaz do wybranego działu.")}>'
        f'+ Dodaj wpis tutaj</a></div>{filtry.pasek(wpisy)}</div>'
        f'<div class="facts-list-wrap"><div class="flat-facts-box">{wiersze}</div>{_brak_wynikow()}{filtry.stronicowanie()}</div></div>'
    )
    return f'<div class="kb-split" id="cv-fakty-uklad">{lista_dzialow(pliki, "", konflikt_tematy)}{prawa}</div>'


def _brak_wynikow() -> str:
    return (
        '<div class="empty-state" data-fact-empty hidden>'
        f'<div class="empty-icon neutral" aria-hidden="true">{ikona("search", 22)}</div>'
        '<h3 class="empty-title">Brak wpisów dla wybranego filtra</h3>'
        '<div class="empty-actions"><button type="button" class="cv-btn-outline" data-fact-reset>Wyczyść filtry</button>'
        '</div></div>'
    )


def widok_tematu(
    w: Widok, pliki: list[dict], slug: str, tryb: str = "", aktywny_skrot: str = "", *,
    dodaj_otwarte: bool = False, formularz: bool = True,
) -> tuple[str, str, str] | None:
    """Układ działu, jego nazwa i adres dodawania wpisu."""
    plik = next((p for p in pliki if Path(p["plik"]).stem == slug), None)
    if slug in dz.NAZWY and not tryb:
        plik = {
            "nazwa": dz.NAZWY[slug],
            "plik": plik["plik"] if plik else "",
            "wpisy": [x for x in dz.wpisy(pliki) if dz.dzial(x) == slug],
        }
    if plik is None:
        return None
    konflikt_skroty, konflikt_tematy = _konflikty_bazy(w)
    nazwa = cz.etykieta(slug, plik["nazwa"])
    sekcje = list(dict.fromkeys(x["sekcja"] for x in plik["wpisy"] if x["sekcja"] and x["plik"] == plik["plik"]))
    opis_sekcji = f"{cz.opis_tematu(slug)} ({cz.podpis_tresci_tematu(plik['wpisy'])})"
    adres_dodaj = f"baza/fakty/{escape(slug, quote=True)}?dodaj=1#dodaj-fakt"
    if plik["wpisy"]:
        lista_html = _bloki_wpisow_tematu(w, slug, plik["wpisy"], tryb, aktywny_skrot, konflikt_skroty)
    else:
        usun_btn = formy.usun_pusty_temat(w, slug, plik["plik"]) if plik["plik"] and slug not in dz.NAZWY else ""
        tytul_pusty = (
            f'Dział „{escape(nazwa)}” jest jeszcze pusty'
            if slug in dz.NAZWY else "Ten temat nie ma jeszcze faktów."
        )
        lista_html = (
            f'<div class="empty-state" data-fact-section-empty><div class="empty-icon neutral" aria-hidden="true">{ikona("pencil", 22)}</div>'
            f'<h3 class="empty-title">{tytul_pusty}</h3>'
            '<div class="empty-actions">'
            f'<a class="cv-btn-primary" href="{adres_dodaj}">{ikona("plus", 14)}<span>Dodaj pierwszy wpis do tego działu</span></a>'
            f'{usun_btn}</div></div>'
        )
    dodaj_html = formy.karta_dodaj(w, slug, sekcje, otwarta=dodaj_otwarte) if formularz else ""
    prawa = (
        '<div class="kb-content"><div class="kb-content-head"><div class="kb-section-header-row">'
        f'<h2 class="kb-section-h2" tabindex="0"{rama.atrybuty_podpowiedzi(opis_sekcji)}>'
        f'<span>{escape(nazwa)}</span>{rama.ikona_informacji()}</h2>'
        f'<a class="cv-btn-subtle kb-add-entry" href="{adres_dodaj}"'
        f'{rama.atrybuty_podpowiedzi("Dodaj nowy fakt, granicę zakresu lub zakaz bezpośrednio do tego działu.")}>'
        f'+ Dodaj wpis tutaj</a></div>{filtry.pasek(plik["wpisy"])}</div>'
        f'<div class="facts-list-wrap">{lista_html}{_brak_wynikow()}{filtry.stronicowanie()}{dodaj_html}</div></div>'
    )
    wnetrze = f'<div class="kb-split" id="cv-fakty-uklad">{lista_dzialow(pliki, slug, konflikt_tematy)}{prawa}</div>'
    return wnetrze, nazwa, adres_dodaj


def strona_temat(
    w: Widok, slug: str, tryb: str = "", aktywny_skrot: str = "", *, dodaj_otwarte: bool = False
) -> str | None:
    pliki = cz.pliki(w)
    widok = widok_tematu(w, pliki, slug, tryb, aktywny_skrot, dodaj_otwarte=dodaj_otwarte)
    if widok is None:
        return None
    wnetrze, nazwa, adres_dodaj = widok
    tytul = f"{nazwa} · Popraw fakt" if tryb == "popraw" else (f"{nazwa} · Usuń fakt" if tryb == "usun" else nazwa)
    return cz.rama_moje_cv(w, tytul, "baza", wnetrze, lista_plikow=pliki, adres_dodania=adres_dodaj)


def strona_popraw(w: Widok, skrot: str) -> str | None:
    """`/baza/popraw?skrot=…`: otwiera ekran faktów tematu z wybranym faktem w trybie poprawy w miejscu."""
    x = cz.wpis(w, skrot) if ba.RX_SKROT.match(skrot) else None
    return strona_temat(w, Path(x["plik"]).stem, tryb="popraw", aktywny_skrot=x["skrot"]) if x else None


def strona_usun(w: Widok, skrot: str) -> str | None:
    """`/baza/usun?skrot=…`: otwiera ekran faktów tematu z potwierdzeniem usunięcia w miejscu faktu."""
    x = cz.wpis(w, skrot) if ba.RX_SKROT.match(skrot) else None
    return strona_temat(w, Path(x["plik"]).stem, tryb="usun", aktywny_skrot=x["skrot"]) if x else None
