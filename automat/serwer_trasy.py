"""Tabela adresów strony panelu: po tokenie wybiera, który moduł składa stronę (pulpit, oferty, wysłane, oferta, dziennik).

`/oferty` i `/oferta/<tab>/<wiersz>` składa nowy wygląd (`oferty_ekran`, `oferta_ekran`); reszta ekranów jak dotąd.

Zwraca gotowy HTML albo None (wtedy serwer odpowie 404). Pliki teczki i API wysyłki obsługuje `serwer_strony.py`.
Ustawienia: `/ustawienia` (pierwsza zakładka), `/ustawienia/<zakładka>` (formularze i zapis) oraz `/zaawansowane`.
Kreator pierwszego uruchomienia: `/start` (pierwszy niezrobiony krok) i `/start/<n>`; krok 5 (`/start/5…`) to ekrany bazy faktów.
"""

from __future__ import annotations

import urllib.parse

from automat import (
    koszyki_panel,
    oferta_ekran,
    oferty_ekran,
    podglad_md,
    serwer_pliki,
    start_harmonogram,
    strona_baza,
    strona_baza_pytania,
    strona_dziennik,
    strona_oferty,
    strona_pulpit,
    strona_start,
    strona_ustawienia,
    strona_zaawansowane,
)
from automat.strona_widok import Widok


def strona(w: Widok, seg: list, zapytanie: dict) -> str | None:
    """HTML strony dla segmentów po tokenie (`[]` to pulpit) albo None, gdy takiej strony nie ma."""
    if seg == []:
        return strona_pulpit.strona_pulpit(w, zapytanie)
    if seg == ["oferty"]:  # nowy ekran z filtrami; `?dzien=dzis` to filtr dzisiejszego dnia
        return oferty_ekran.strona(w, zapytanie)
    if seg == ["wyslane"]:
        return strona_oferty.strona_wyslane(w, zapytanie)
    if seg == ["ustawienia"]:
        return strona_ustawienia.strona(w, "samodzielnosc", zapytanie)
    if len(seg) == 2 and seg[0] == "ustawienia":
        return strona_ustawienia.strona(w, seg[1], zapytanie)
    if seg == ["zaawansowane"]:
        return strona_zaawansowane.strona(w, zapytanie)
    if seg == ["start"]:
        return strona_start.strona(w, None)
    if len(seg) == 2 and seg[0] == "start" and seg[1].isdigit() and seg[1] != "5":
        return strona_start.strona(w, int(seg[1]), zapytanie)
    if seg == ["dziennik"]:
        w.okno = (zapytanie.get("okno") or ["7"])[0]
        return strona_dziennik.strona_dziennik(w, zapytanie)
    if seg == ["dziennik", "archiwum"]:
        w.okno = (zapytanie.get("okno") or ["dzis"])[0]
        return strona_dziennik.archiwum(w)
    if len(seg) == 3 and seg[0] == "oferta" and seg[1].isdigit() and seg[2].isdigit():
        return oferta_ekran.strona_oferta(
            w, int(seg[1]), int(seg[2]), (zapytanie.get("zakladka") or ["cv"])[0], (zapytanie.get("wroc") or [""])[0]
        )
    if seg[0] == "baza" and w.aktywna:
        koszyki_panel.po_zmianie_bazy(w.kon)
    if seg == ["baza", "pytania"]:
        return strona_baza_pytania.strona_pytania(w, zapytanie=zapytanie)
    return strona_baza.trasa(w, seg, zapytanie)


def kontekst_proxy(headers, domyslny_host: str, adres_klienta: str = "") -> tuple[str, str, str]:
    """Zwraca `(schemat, host, klient)` z nagłówków żądania HTTP, z uwzględnieniem pośredników HTTPS (`X-Forwarded-*`, `Forwarded`)."""
    def _nag(nazwa: str) -> str:
        return (headers.get(nazwa) or "").strip() if headers else ""

    host = _nag("X-Forwarded-Host").split(",")[0].strip() or _nag("Host")
    klient = _nag("X-Forwarded-For").split(",")[0].strip() or adres_klienta
    schemat = ""

    if fwd_proto := _nag("X-Forwarded-Proto").split(",")[0].strip().lower():
        if fwd_proto in ("http", "https"):
            schemat = fwd_proto
    if not schemat and (fwd := _nag("Forwarded")):
        pierwszy = fwd.split(",")[0]
        for para in pierwszy.split(";"):
            k, _, w = para.partition("=")
            klucz = k.strip().lower()
            wart = w.strip().strip('"').strip("'")
            if klucz == "proto" and wart.lower() in ("http", "https"):
                schemat = wart.lower()
            elif klucz == "host" and wart and not _nag("X-Forwarded-Host"):
                host = wart
    if not schemat and (_nag("X-Forwarded-Ssl").lower() == "on" or _nag("Front-End-Https").lower() == "on"):
        schemat = "https"
    if not schemat:
        for nag_url in ("Origin", "Referer"):
            if raw_u := _nag(nag_url):
                u = urllib.parse.urlsplit(raw_u)
                if u.scheme in ("http", "https") and u.netloc and host and u.netloc.lower() == host.lower():
                    schemat = u.scheme
                    break
    return (schemat or "http"), (host or domyslny_host), klient


def odpowiedz_harmonogramu(kon, nazwa: str) -> tuple[int, str | bytes, str, dict | None]:
    """`(kod, treść, typ, nagłówki)` dla pliku harmonogramu kroku 6; nazwa spoza listy daje 404."""
    try:
        tresc = start_harmonogram.plik(kon, nazwa)
    except (ValueError, OSError):
        return 500, "nie mogę zbudować pliku harmonogramu", "text/plain; charset=utf-8", None
    if tresc is None:
        return 404, "nie ma takiej strony", "text/plain; charset=utf-8", None
    return (
        200,
        tresc,
        "application/octet-stream",
        {"Content-Disposition": f'attachment; filename="{nazwa}"'},
    )


def odpowiedz_teczki(
    wyniki_katalog: str, seg: list, zapytanie: dict, zrob_stan, zrob_widok, csp: str
) -> tuple[int, str | bytes, str, dict]:
    """`(kod, treść, typ, nagłówki)` dla pliku teczki (`.md` bez `?pobierz=1` jako podgląd HTML)."""
    pobierz = bool(zapytanie.get("pobierz"))
    if pobierz or not podglad_md.czy_podglad(seg) or not all(n.isdigit() for n in seg[:2]):
        kod, typ, tresc, naglowki = serwer_pliki.plik_teczki(wyniki_katalog, seg, pobierz)
        return kod, tresc, typ, naglowki
    s = zrob_stan()
    try:
        w = zrob_widok(s)
        kod, typ, tresc, naglowki = serwer_pliki.plik_teczki(wyniki_katalog, seg, teczki=w.teczki_ofert)
        if kod != 200:
            return kod, tresc, typ, naglowki
        html = podglad_md.strona(w, seg, tresc)
        return 200, html, "text/html; charset=utf-8", {"Content-Security-Policy": csp}
    finally:
        s.zamknij()


def czytaj_cialo(handler, maks: int, maks_odrzut: int) -> bytes | None:
    """Czyta treść żądania do Content-Length przed odpowiedzią (chroni przed zerwaniem połączenia)."""
    try:
        dlugosc = int(handler.headers.get("Content-Length") or 0)
    except ValueError:
        dlugosc = -1
    if dlugosc < 0 or dlugosc > maks:
        handler.close_connection = True
        zostalo = min(max(dlugosc, 0), maks_odrzut)
        while zostalo > 0:
            zostalo -= len(handler.rfile.read(min(zostalo, 65536)))
        return None
    return handler.rfile.read(dlugosc)
