"""Sekcja „Do rozstrzygnięcia” na górze ekranu oferty oraz baner z licznikiem i linkiem na ekranie Dziś."""

from __future__ import annotations

import re
from html import escape
from pathlib import Path

from automat import ocena_pytania as op, oferta_agent_widok as oaw, oferta_rozstrzygniecia_pytania as orp
from automat import powrot
from automat import rozstrzygniecia as roz
from automat import stan as st
from automat import strona, teczka
from automat.ikony import ikona
from automat.oferta_kanal_karta import _porownanie_html
from automat.oferta_rozstrzygniecia_baza import opis_na_ekran as _opis_na_ekran, podobne_html, podobne_pytanie_html
from automat.oferta_rozstrzygniecia_baza import wpisy_ab_html as _wpisy_ab_html
from automat.stan_oferty_opis import PorownanieKanalu
from automat.strona_slowa import etykieta_powodu
from automat.strona_szablon import liczebnik
from automat.tekst_odwolania_bazy import cytat_na_ekran
from automat.weryfikacja_fakty_parser import oczysc_markdown

_ETYKIETY_RODZ = {
    "kanal": ("Co wymaga decyzji", ""),
    "tryb": ("Co wymaga decyzji", "Co mówi ogłoszenie"),
    "zywotnosc": ("Co wymaga decyzji", "Co sprawdził automat"),
    "sprzecznosc_triazu": ("Wpis w ustawieniach triażu", "Co mówi bazowe CV"),
    "sprzecznosc_bazy": ("Sprzeczność w bazie faktów", ""),
    "odrzucona_uwaga": ("Uwaga filtra", "Dlaczego piszący ją odrzucił"),
    "pytanie_oferty": ("Pytanie z oferty", ""),
    "ponowna_kontrola": ("Uwaga z kontroli dokumentów", ""),
}


def _opcja_html(rid: str, opcja: dict, wyl: str, wymagane: bool = True) -> str:
    dz = escape(opcja["dzialanie"], quote=True)
    et = escape(cytat_na_ekran(opcja["etykieta"]))
    sk = escape(oczysc_markdown(opcja["skutek"]))
    req = " required" if wymagane else ""
    wlasne_attr = ' data-wymaga-wlasne="1"' if (opcja.get("wymaga_wlasne") or opcja["dzialanie"] in roz.WYMAGAJACE_WLASNE) else ""
    powod_attr = ' data-wymaga-powodu="1"' if opcja.get("wymaga_powodu") else ""
    return (
        '<label class="cv-roz-opcja">'
        f'<input type="radio" name="odp_{escape(rid, quote=True)}" value="{dz}"{req}{wlasne_attr}{powod_attr}{wyl}>'
        '<span class="cv-roz-opcja-tresc">'
        f'<span class="cv-roz-opcja-et">{et}</span>'
        f'<small class="text-secondary cv-roz-opcja-skutek">{sk}</small>'
        "</span></label>"
    )


def _linki_html(r: dict) -> str:
    linki = r.get("linki")
    if not isinstance(linki, dict):
        return ""
    ogl = linki.get("ogloszenie") or {}
    str_ = linki.get("strona") or {}
    if r.get("rodzaj") == "kanal":
        por = PorownanieKanalu(
            str(ogl.get("url") or ""), str(ogl.get("tytul") or ""), str(ogl.get("firma") or ""),
            str(str_.get("url") or ""), str(str_.get("tytul") or ""), str(str_.get("firma") or ""),
        )
        return _porownanie_html(por)
    pozycje = []
    for et, dane in (("Otwórz ogłoszenie", ogl), ("Strona docelowa", str_)):
        u = str(dane.get("url") or "").strip()
        if u.startswith(("http://", "https://")):
            pozycje.append(
                f'<a href="{escape(u, quote=True)}" target="_blank" rel="noopener noreferrer" class="cv-kanal-url">'
                f'{escape(et)}: {escape(u)}{ikona("external-link", 14)}</a>'
            )
    return f'<div class="cv-roz-linki">{"".join(pozycje)}</div>' if pozycje else ""


def _powody_html(rid: str, powody: list[str], wyl: str) -> str:
    chipy = "".join(
        '<label class="btn btn-sm cv-reason-chip cv-roz-powod-chip">'
        f'<input type="radio" name="powod_{escape(rid, quote=True)}" value="{escape(p, quote=True)}" '
        f'data-roz-powod="{escape(rid, quote=True)}"{wyl}>'
        f'<span>{escape(etykieta_powodu(p))}</span></label>'
        for p in powody
    )
    return (
        f'<div class="cv-roz-powody" data-roz-powody="{escape(rid, quote=True)}">'
        '<div class="text-secondary cv-reject-label">Wybierz powód odrzucenia (dla opcji „Odrzuć ofertę”):</div>'
        f'<div class="cv-reason-list">{chipy}</div></div>'
    )


def _link_protokolu_html(r: dict, tab: int, wiersz: int) -> str:
    if not (tab and wiersz):
        return ""
    pokaz = bool(r.get("link_protokolu")) or (r.get("rodzaj") == "ponowna_kontrola" and r.get("zrodlo") == "cv-filtr-faktow")
    if not pokaz:
        return ""
    return (
        '<div class="cv-roz-linki">'
        f'<a class="protocol-link" href="teczka/{tab}/{wiersz}/weryfikacja.md">'
        f'{ikona("file-text", 14)}Pełny protokół kontroli</a></div>'
    )


def _ostrzezenie_cytatu_html(r: dict) -> str:
    dop = r.get("dopasowanie_cytatu")
    if dop == "wiele":
        kand = "".join(f"<li>{escape(cytat_na_ekran(z))}</li>" for z in (r.get("kandydaci_cytatu") or []))
        return (
            '<div class="cv-roz-ostrzezenie text-warning">'
            "Skrócony cytat pasuje do kilku zdań w dokumencie — automat nie wskaże zdania sam:"
            f"<ul>{kand}</ul></div>"
        )
    if dop == "brak":
        return (
            '<div class="cv-roz-ostrzezenie text-warning">'
            "Nie znaleziono w dokumencie zdania pasującego do tego skróconego cytatu."
            "</div>"
        )
    return ""


def _pozycja_html(nr: int, r: dict, aktywna: bool, powody: list[str], *, tab: int = 0, wiersz: int = 0) -> str:
    rid = str(r["id"])
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    rodzaj = str(r.get("rodzaj") or "fakt")
    lbl_sporna, lbl_baza = _ETYKIETY_RODZ.get(rodzaj, ("Sporne zdanie", "Co mówi baza"))
    kloci = r.get("z_czym_sie_kloci") or {}
    co_mowi = kloci.get("cytat_bazy") or kloci.get("cytat_strony") or kloci.get("uwaga_filtra") or ""
    wpisy = r.get("podobne_wpisy")
    opcje = podobne_html(rid, wpisy, wyl) if wpisy else "".join(_opcja_html(rid, opcja, wyl) for opcja in r.get("odpowiedzi", []))
    wlasne = ""
    if r.get("pole_wlasne"):
        pole_id = f"roz-wlasne-{escape(rid, quote=True)}"
        et_w = escape(str(r.get("etykieta_wlasne") or "Napiszę sam"))
        ph_w = escape(str(r.get("placeholder_wlasne") or "Wpisz własne brzmienie zdania…"), quote=True)
        typ_w = escape(str(r.get("typ_wlasne") or "text"), quote=True)
        wartosc = str(r.get("wartosc_wlasne") or "")
        wartosc_html = f' value="{escape(wartosc, quote=True)}"' if wartosc else ""
        dz_w = next((o["dzialanie"] for o in r.get("odpowiedzi", []) if o.get("wymaga_wlasne") or o["dzialanie"] in roz.WYMAGAJACE_WLASNE), "wlasne")
        wlasne = (
            '<div class="cv-roz-wlasne">'
            f'<label class="form-label" for="{pole_id}">{et_w}</label>'
            f'<input id="{pole_id}" type="{typ_w}" name="wlasne_{escape(rid, quote=True)}" '
            f'class="form-control" placeholder="{ph_w}"{wartosc_html}'
            f' data-roz-wlasne="{escape(rid, quote=True)}" data-roz-wlasne-dzialanie="{escape(dz_w, quote=True)}"{wyl}>'
            "</div>"
        )
    powody_blok = _powody_html(rid, powody, wyl) if r.get("wybor_powodu") else ""
    baza_blok = f'<div class="cv-roz-lbl">{escape(lbl_baza)}</div><p class="cv-roz-baza">{escape(_opis_na_ekran(co_mowi))}</p>' if (lbl_baza and co_mowi) else ""
    if rodzaj == "sprzecznosc_triazu" and kloci.get("cytat_strony"):
        baza_blok += '<div class="cv-roz-lbl">Co mówi ogłoszenie</div>'
        baza_blok += f'<p class="cv-roz-baza">{escape(oczysc_markdown(kloci["cytat_strony"]))}</p>'
    surowa_sprz = bool(r.get("surowa_pozycja_filtra"))
    cytat_z_dokumentu = rodzaj in ("fakt", "deklaracja", "odrzucona_uwaga")
    sporna = str(r.get("sporna_rzecz") or "")
    if surowa_sprz:  # automat nie wskazał wpisów sam: pozycja filtra w całości, z adresami wpisów do ręcznej poprawki
        cytat_txt = escape(sporna)
    else:
        cytat_txt = escape(cytat_na_ekran(sporna) if cytat_z_dokumentu else _opis_na_ekran(sporna))
    sporna_blok = f'<blockquote class="cv-roz-quote">„{cytat_txt}”</blockquote>' if cytat_z_dokumentu else f'<blockquote class="cv-roz-quote">{cytat_txt}</blockquote>'
    naglowek = f'<div class="cv-roz-lbl">{escape(lbl_sporna)}</div>'
    if wpisy:
        naglowek, sporna_blok, baza_blok = "", podobne_pytanie_html(r), ""
    return (
        f'<div class="cv-roz-item" data-roz-item="{escape(rid, quote=True)}">'
        '<div class="cv-roz-item-head">'
        f'<span class="cv-roz-nr">{nr}.</span>'
        f'<span class="badge bg-azure-lt">{escape(r.get("dokument", ""))}</span>'
        "</div>"
        f"{naglowek}{sporna_blok}{_ostrzezenie_cytatu_html(r)}{_linki_html(r)}{_link_protokolu_html(r, tab, wiersz)}{_wpisy_ab_html(r)}{baza_blok}"
        f'<div class="cv-roz-opcje">{opcje}</div>'
        f"{wlasne}{powody_blok}</div>"
    )


def _szczegoly_techniczne(otwarte: list[dict], powod: str) -> str:
    wiersze = []
    czysty_powod = roz.usun_wstep_procedury(powod)
    if czysty_powod:
        wiersze.append(f"<li><strong>Stan:</strong> {escape(czysty_powod)}</li>")
    for r in otwarte:
        kl = r.get("z_czym_sie_kloci") or {}
        zrodlo_bazy = kl.get("plik_bazy") or ""
        if zrodlo_bazy and kl.get("linia_bazy"):
            zrodlo_bazy = f"{zrodlo_bazy}:{kl['linia_bazy']}"
        czesci = [
            f"krok: {r.get('krok', '')}",
            f"źródło: {r.get('zrodlo', '')}" if r.get("zrodlo") else "",
            f"dokument: {r.get('dokument', '')}",
            f"baza: {zrodlo_bazy}" if zrodlo_bazy else "",
            oczysc_markdown(kl.get("uwaga_filtra") or ""),
        ]
        opis = " · ".join(c for c in czesci if c)
        wiersze.append(f"<li><code>{escape(r.get('id', ''))}</code> — {escape(opis)}</li>")
    return (
        '<details class="r-raw cv-roz-tech">'
        "<summary>Szczegóły techniczne</summary>"
        f'<ul class="cv-roz-tech-list">{"".join(wiersze)}</ul>'
        "</details>"
    )


def karta_rozstrzygniec(
    kat: Path | None,
    tab: int,
    wiersz: int,
    zn: str,
    aktywna: bool,
    *,
    powod: str = "",
    powody: list[str] | None = None,
    stan_oferty: str = "",
    lista: list[dict] | None = None,
    propozycje: list[dict] | None = None,
) -> str:
    """Karta „Do rozstrzygnięcia” na górze strony oferty: blokujące decyzje, pytania o Ciebie oraz „Popraw CV o nowe fakty”."""
    zrodlo_listy = kat if lista is None else lista
    blokujace = [r for r in roz.otwarte(zrodlo_listy, wstrzymuje=True) if r.get("rodzaj") != "kanal"]
    pytania_oceny = roz.otwarte(zrodlo_listy, wstrzymuje=False)
    nowe_fakty = stan_oferty == st.CV_GOTOWE and op.ma_nowe_fakty_do_cv(kat)
    if not (blokujace or pytania_oceny or nowe_fakty):
        return ""
    cialo = oaw.blok_podpowiedzi_rozstrzygniec(propozycje or [], tab, wiersz, zn, aktywna)
    if blokujace:
        ile = len(blokujace)
        lista_powodow = list(powody) if powody else list(strona.POWODY_ODRZUTU)
        ukryte = "".join(
            f'<input type="hidden" name="{n}" value="{escape(str(v), quote=True)}">'
            for n, v in (("akcja", "rozstrzygnij"), ("tab", tab), ("wiersz", wiersz), ("znacznik", zn), ("bez_kanalu", "1"))
        )
        pozycje = "".join(_pozycja_html(i, r, aktywna, lista_powodow, tab=tab, wiersz=wiersz) for i, r in enumerate(blokujace, 1))
        podpis_przycisku = ' title="podgląd bez zapisu (--na-sucho)"' if not aktywna else ""
        cialo += (
            f'<form method="post" action="klik" class="cv-roz-form" data-roz-form="1" data-roz-ile="{ile}">'
            f"{ukryte}"
            f'<div class="cv-roz-lista">{pozycje}</div>'
            '<div class="cv-roz-foot">'
            f'<button type="submit" class="btn btn-primary" data-roz-zapisz="1" disabled{podpis_przycisku}>'
            f'{ikona("check", 18)}Zapisz i dokończ</button>'
            f'<span class="text-secondary cv-roz-hint" data-roz-postep="1">'
            f"Odpowiedz na wszystkie {ile} {liczebnik(ile, 'pozycję', 'pozycje', 'pozycji')}, aby dokończyć dokumenty."
            "</span></div></form>"
            f"{_szczegoly_techniczne(blokujace, powod)}"
        )
    if nowe_fakty:
        cialo += orp.pasek_popraw_cv(tab, wiersz, zn, aktywna)
    if pytania_oceny:
        cialo += orp.blok_pytan_oceny(pytania_oceny, tab, wiersz, zn, aktywna, _opcja_html)
    if blokujace:
        plakietka = f'<span class="badge bg-yellow-lt">Czeka na Twoją decyzję: {len(blokujace)}</span>'
    elif pytania_oceny:
        plakietka = f'<span class="badge bg-blue-lt">Pytania o Ciebie: {len(pytania_oceny)}</span>'
    else:
        plakietka = '<span class="badge bg-green-lt">Nowe fakty w bazie</span>'
    return (
        '<section class="card cv-roz-card" id="cv-rozstrzygniecia">'
        '<div class="card-header cv-card-head">'
        f'<h2 class="card-title cv-card-title">{ikona("alert-circle", 20)}Do rozstrzygnięcia</h2>'
        f"{plakietka}"
        "</div>"
        f'<div class="card-body">{cialo}</div></section>'
    )


def _ile_otwartych_oferty(wyniki: Path, a: dict) -> int:
    kat = teczka.znajdz(wyniki, int(a["tab"]), int(a["wiersz"]))
    n = roz.policz_otwarte(kat, wstrzymuje=True)
    if n:
        return n
    if m := re.search(r":\s*(\d+)", str(a.get("powod") or "")):
        return int(m.group(1))
    return 1


def baner_dzis(w) -> str:
    """Karta na ekranie Dziś z licznikiem otwartych rozstrzygnięć i bezpośrednim linkiem do każdej oferty w DECYZJA."""
    apki = w.s.aplikacje(st.DECYZJA)
    if not apki:
        return ""
    wiersze, suma = [], 0
    for a in apki:
        ile = _ile_otwartych_oferty(w.wyniki, a)
        suma += ile
        tytul = escape(a.get("tytul") or "(bez tytułu)")
        firma = escape(a.get("firma") or "")
        etykieta = f"{firma} — {tytul}" if firma else tytul
        wiersze.append(
            f'<a class="cv-roz-dzis-link" href="{powrot.do_oferty(a["tab"], a["wiersz"], "./")}">'
            f'<span>{etykieta}</span>'
            f'<span class="badge bg-yellow-lt">Czeka na Twoją decyzję: {ile}</span></a>'
        )
    return (
        '<section class="card cv-roz-dzis" id="cv-dzis-decyzje">'
        '<div class="card-body cv-roz-dzis-body">'
        f'<div class="cv-roz-dzis-head">{ikona("alert-circle", 20)}'
        f'<strong>Do rozstrzygnięcia: {suma}</strong></div>'
        f'<div class="cv-roz-dzis-links">{"".join(wiersze)}</div>'
        "</div></section>"
    )
