"""Składanie fragmentów HTML dla żądań z nagłówkiem `X-Fragment: 1` (panel bez przeładowania strony).

Każdy fragment wycinany jest z tej samej funkcji renderującej co pełna strona, więc wygląd nigdy się nie rozjeżdża.
Elementy do podmiany dostają `data-podmien="<id>"`, a skrypt `panel.js` podmienia je w miejscu bez odświeżania strony.
"""

from __future__ import annotations

from html import escape
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from automat import (
    dzis_ekran, odrzuc_modal, oferta_ekran, oferty_ekran, postep_karta, serwer_trasy,
    strona_baza, strona_baza_edycja, strona_baza_pytania, strona_slowa, strona_start, wyslane_ekran,
)
from automat.strona_widok import Widok

NAGLOWEK = "X-Fragment"
NAGLOWEK_ADRES = "X-Adres"
NAGLOWEK_POLE = "X-Pole"
NAGLOWEK_NOWY_ADRES = "X-Adres-Nowy"


def _indeksy_linii(html: str) -> list[int]:
    off = [0]
    i = html.find("\n")
    while i != -1:
        off.append(i + 1)
        i = html.find("\n", i + 1)
    return off


class _Wycinacz(HTMLParser):
    """Wycina dokładny fragment HTML elementu o podanym `id` (z zachowaniem oryginalnego tekstu)."""

    def __init__(self, html: str, cel_id: str) -> None:
        super().__init__(convert_charrefs=False)
        self._html = html
        self._linie = _indeksy_linii(html)
        self._cel_id = cel_id
        self._tag = ""
        self._glebokosc = 0
        self._start: int | None = None
        self._koniec: int | None = None

    def _poz(self) -> int:
        linia, kol = self.getpos()
        return self._linie[linia - 1] + kol

    def handle_starttag(self, tag: str, attrs) -> None:
        if self._koniec is not None:
            return
        if self._start is None:
            for k, v in attrs:
                if k == "id" and v == self._cel_id:
                    self._tag = tag
                    self._glebokosc = 1
                    self._start = self._poz()
                    return
        elif tag == self._tag:
            self._glebokosc += 1

    def handle_startendtag(self, tag: str, attrs) -> None:
        if self._koniec is not None or self._start is not None:
            return
        for k, v in attrs:
            if k == "id" and v == self._cel_id:
                p = self._poz()
                self._start = p
                self._koniec = p + len(self.get_starttag_text() or "")
                return

    def handle_endtag(self, tag: str) -> None:
        if self._start is None or self._koniec is not None or tag != self._tag:
            return
        self._glebokosc -= 1
        if self._glebokosc == 0:
            p = self._poz()
            koniec = self._html.find(">", p)
            self._koniec = koniec + 1 if koniec != -1 else len(self._html)

    def wynik(self) -> str:
        if self._start is None or self._koniec is None:
            return ""
        raw = self._html[self._start : self._koniec]
        koniec_tagu = raw.find(">")
        if koniec_tagu == -1:
            return raw
        atryb = f' data-podmien="{escape(self._cel_id, quote=True)}"'
        if koniec_tagu > 0 and raw[koniec_tagu - 1] == "/":
            return raw[: koniec_tagu - 1] + atryb + raw[koniec_tagu - 1 :]
        return raw[:koniec_tagu] + atryb + raw[koniec_tagu:]


def wytnij_element(html: str, cel_id: str) -> str:
    """Zwraca element o podanym `id` z atrybutem `data-podmien="<id>"` albo pusty napis."""
    if not html or f'id="{cel_id}"' not in html:
        return ""
    p = _Wycinacz(html, cel_id)
    p.feed(html)
    p.close()
    return p.wynik()


def wytnij_wiele(html: str, *identyfikatory: str) -> str:
    """Złącza znalezione fragmenty dla podanych identyfikatorów."""
    return "".join(f for cel in identyfikatory if (f := wytnij_element(html, cel)))


def komunikat_blad(tekst: str, pole: str = "") -> str:
    """Fragment z komunikatem błędu pokazywanym przy polu albo przycisku."""
    atryb = f' data-pole="{escape(pole, quote=True)}"' if pole else ""
    return f'<p class="cv-inline-blad ust-blad" data-komunikat="blad"{atryb} role="alert">{escape(tekst)}</p>'


def komunikat_ok(tekst: str = "zapisane", pole: str = "") -> str:
    """Krótki fragment potwierdzenia pokazywany przy polu albo przycisku."""
    atryb = f' data-pole="{escape(pole, quote=True)}"' if pole else ""
    return f'<span class="cv-inline-ok ust-ok" data-komunikat="ok"{atryb} role="status">{escape(tekst)}</span>'


def _rozbij_adres(adres: str) -> tuple[list[str], dict]:
    """Rozbija względny adres (np. `oferty?zakladka=decyzja`) na (segmenty, zapytanie)."""
    cz = urlsplit((adres or "").split("#", 1)[0].strip().removeprefix("./"))
    seg = [c for c in cz.path.split("/") if c]
    return seg, parse_qs(cz.query)


def fragment_get(seg: list[str], html: str, *, na_zywo: bool = False) -> str:
    """Wybiera właściwe fragmenty HTML ze złożonej strony GET dla żądania `X-Fragment: 1`."""
    if na_zywo:
        return wytnij_wiele(html, "cv-nav", "cv-topbar", "cv-main", "dzis-asystent-kontekst", "dzis-asystent-chipy")
    if seg == []:
        return wytnij_wiele(html, "cv-nav", "filterPills", "cv-dzis") or wytnij_wiele(html, "cv-main")
    if seg == ["oferty"]:
        return wytnij_wiele(html, "cv-oferty-head", "cv-oferty-tabs", "cv-oferty-filters", "wszystkie")
    if seg == ["wyslane"]:
        return wytnij_wiele(html, "cv-wyslane", "mailStatusPill")
    if seg == ["baza", "koszyki"]:
        return wytnij_wiele(html, "cv-koszyki")
    if (len(seg) == 3 and seg[:2] == ["baza", "fakty"]) or seg in (["baza", "popraw"], ["baza", "usun"]):
        return wytnij_wiele(html, "cv-fakty-uklad")
    return wytnij_wiele(html, "cv-nav", "cv-main")


def fragment_pytania_o_tryb(w: Widok, pola: dict) -> tuple[int, str, dict]:
    """Po wyborze przenieś użytkownika prosto do przycisków rozstrzygnięcia."""
    tab, wiersz = int(pola["tab"]), int(pola["wiersz"])
    html = oferta_ekran.strona_oferta(w, tab, wiersz)
    return 200, wytnij_wiele(html, "cv-nav", "cv-main"), {NAGLOWEK_NOWY_ADRES: f"oferta/{tab}/{wiersz}"}


def fragment_po_kliku(w: Widok, pola: dict, adres_ekranu: str = "") -> str:
    """Fragment HTML zwracany po udanym POST `/klik` z `X-Fragment: 1`, dobrany do bieżącego ekranu."""
    akcja = pola.get("akcja", "")
    tab, wiersz = int(pola["tab"]), int(pola["wiersz"])
    # Rozróżniamy jawny ekran Dziś (`X-Adres: ""` lub `?oferta=...`) od braku nagłówka (`__brak__`).
    seg, zap = _rozbij_adres(adres_ekranu)

    if adres_ekranu == "__brak__":
        html = oferta_ekran.strona_oferta(w, tab, wiersz)
        if html:
            cele = ("agent", "cv-nav") if akcja == "zapytaj" else ("cv-oferta", "cv-nav")
            return wytnij_wiele(html, *cele)
        return komunikat_ok("Zapisane.")

    if seg == []:
        w_toku = (tab, wiersz) if akcja in postep_karta.AKCJE_PISANIA and pola.get("seria") != "1" else None
        baner = ""
        if akcja == "odrzuc" and (a := w.s.aplikacja(tab, wiersz)):
            opis_o = strona_slowa.zdanie_odrzucenia(
                str(a.get("powod") or ""), str(a.get("zmieniono") or ""), w.dzis_warszawa
            )
            baner = odrzuc_modal.baner_cofnij(tab, wiersz, w.zn, w.aktywna, opis_o, tytul=str(a.get("tytul") or ""))
        html = dzis_ekran.strona(w, zap, pokaz_w_toku=w_toku, baner_html=baner)
        return wytnij_wiele(html, "cv-nav", "filterPills", "cv-dzis")

    if seg == ["oferty"]:
        html = oferty_ekran.strona(w, zap)
        if akcja in postep_karta.AKCJE_PISANIA:
            return wytnij_wiele(html, "cv-nav", "cv-oferty-tabs", "wszystkie") + (
                f'<div id="cv-oferty-postep" data-podmien="cv-oferty-postep">{postep_karta.blok_postepu(w, tab, wiersz)}</div>'
            )
        return wytnij_wiele(html, "cv-nav", "cv-oferty-tabs", "wszystkie", "cv-oferty-postep")

    if seg == ["wyslane"]:
        html = wyslane_ekran.strona(w, zap)
        return wytnij_wiele(html, "cv-nav", "cv-wyslane", "mailStatusPill")

    if seg == ["baza", "pytania"]:
        html = strona_baza_pytania.strona_pytania(w, zapytanie=zap)
        return wytnij_wiele(html, "cv-nav", "cv-pytania")

    if seg == ["baza"]:
        html = strona_baza.strona_przeglad(w, zap)
        return wytnij_wiele(html, "cv-nav", "cv-main")

    if len(seg) == 3 and seg[0] == "oferta" and seg[1].isdigit() and seg[2].isdigit():
        t_ekr, w_ekr = int(seg[1]), int(seg[2])
        zak = (zap.get("zakladka") or ["cv"])[0]
        html = oferta_ekran.strona_oferta(w, t_ekr, w_ekr, zak, (zap.get("wroc") or [""])[0])
        if html:
            cele = ("agent", "cv-nav") if akcja == "zapytaj" else ("cv-oferta", "cv-nav")
            return wytnij_wiele(html, *cele)

    html = oferta_ekran.strona_oferta(w, tab, wiersz)
    if html:
        cele = ("agent", "cv-nav") if akcja == "zapytaj" else ("cv-oferta", "cv-nav")
        return wytnij_wiele(html, *cele)
    return komunikat_ok("Zapisane.")


def fragment_po_bazie(
    w: Widok, seg: list[str], pola: dict, kod: int, tresc: str, adres: str, adres_ekranu: str = ""
) -> tuple[int, str, dict]:
    """(kod, fragment HTML, dodatkowe nagłówki) dla POST-ów bazy faktów, rozmowy i pytań z ofert."""
    if seg == ["baza", "pytania"] and kod == 200:
        # Błąd walidacji/modelu z `strona_baza_pytania.obsluz`: wyciągamy treść ostrzeżenia bez przeładowania.
        blad = _wytnij_tekst_alertu(tresc) or "Nie udało się zapisać odpowiedzi."
        return 400, komunikat_blad(blad), {}

    if seg == ["baza", "historia", "cofnij"] and kod == 409:
        blad = _wytnij_tekst_alertu(tresc) or tresc or "Ta linia zmieniła się od tamtej pory — nic nie nadpisano."
        return 409, komunikat_blad(blad), {}

    if kod == 200:
        frag = wytnij_wiele(tresc, "cv-main")
        return 200, frag or tresc, {}

    if kod != 303:
        return kod, komunikat_blad(tresc), {}

    if seg == ["baza", "cv"]:
        html = strona_baza_edycja.strona_cv(w)
        return 200, wytnij_wiele(html, "cv-baza-cv") + komunikat_ok("Złożono na nowo."), {}

    if seg == ["baza", "pytania"]:
        _, zap_po = _rozbij_adres(adres)
        html = strona_baza_pytania.strona_pytania(w, zapytanie=zap_po)
        nowy = adres.split("#", 1)[0]
        nag = {NAGLOWEK_NOWY_ADRES: nowy} if (zap_po or "?" in adres_ekranu) else {}
        return 200, wytnij_wiele(html, "cv-nav", "cv-pytania"), nag

    if seg == ["baza", "koszyki"]:
        html = strona_baza.trasa(w, seg, {})
        return 200, wytnij_wiele(html, "cv-koszyki"), {}

    ekr_seg, _ = _rozbij_adres(adres_ekranu)
    cel_seg, cel_zap = _rozbij_adres(adres)
    html = serwer_trasy.strona(w, cel_seg, cel_zap)
    if html:
        cel = "cv-main"
        dopisek = ""
        if seg in (["baza", "popraw"], ["baza", "usun"]):
            cel = "cv-fakty-uklad"
        if seg == ["baza", "dodaj"]:
            if ekr_seg != ["baza"]:
                cel = "cv-fakty-uklad"
            dopisek = komunikat_ok("Dodano temat." if "nowy_temat" in pola else "Dodano fakt.")
        return 200, wytnij_wiele(html, cel) + dopisek, {NAGLOWEK_NOWY_ADRES: adres}
    return 200, komunikat_ok("Zapisane."), {}


def fragment_po_starcie(w: Widok, seg: list[str], o) -> tuple[int, str, dict]:
    """(kod, fragment HTML, dodatkowe nagłówki) dla POST-ów kreatora `/start/<n>` i `/start/7/cykl`."""
    if o.location:
        rel = o.location.split(f"/{w.token}/", 1)[-1]
        if seg == ["7"] or seg == ["7", "cykl"]:
            html = strona_start.strona(w, 7) or ""
            return 200, wytnij_wiele(html, "kr-k7-cialo"), {}
        cel_seg, cel_zap = _rozbij_adres(rel)
        html = serwer_trasy.strona(w, cel_seg, cel_zap) or ""
        return 200, wytnij_wiele(html, "cv-main"), {NAGLOWEK_NOWY_ADRES: rel}
    if o.html:
        return o.kod, wytnij_wiele(o.tresc, "cv-main") or komunikat_blad("Popraw zaznaczone pola."), {}
    return o.kod, komunikat_blad(o.tresc), {}


def _wytnij_tekst_alertu(html: str) -> str:
    """Wyciąga czysty tekst z alertu walidacji albo ostrzeżenia w widoku bazy."""
    pos = html.find('class="validation-alert visible"')
    if pos == -1:
        pos = html.find("alert-warning")
    zamkniecie = "</div>"
    if pos == -1:
        pos = html.find('<section class="alert-banner" role="alert"')
        zamkniecie = "</section>"
    if pos == -1:
        return ""
    start = html.find(">", pos)
    end = html.find(zamkniecie, start)
    if start == -1 or end == -1:
        return ""
    bez_tagow, w_tagu = [], False
    for ch in html[start + 1 : end]:
        w_tagu = True if ch == "<" else (False if ch == ">" else w_tagu)
        if not w_tagu and ch != ">":
            bez_tagow.append(ch)
    return " ".join("".join(bez_tagow).split())
