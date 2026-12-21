"""Karta „Słownik portali” w Ustawieniach → Szukanie, 1:1 z makietą `cv-match-generator-fraz-2026-12-18/makieta-3-slownik.html`.

Tabela tylko do odczytu: portal, jak szuka, język fraz, podziały portalu z liczbą, najczęstsze nazwy stanowisk z 30 dni
oraz skąd i kiedy odświeżone; nad nią data ostatniego odświeżenia i przycisk „Odśwież podziały teraz” (pełne listy
podziałów z portali od razu, w tle, zamiast czekać na tygodniowe odświeżenie). Dane czyta `slownik_portali.odczyt_z_pliku`,
ten sam odczyt co narzędzie agenta i rozmowa „Czego szukasz” w kreatorze.
"""

from __future__ import annotations

import datetime
import threading
from html import escape

from automat import odswiez, slownik_portali as sp
from automat import ustawienia_klucze_szukanie as uks

SPOSOBY = {
    "stanowisko": "nazwa stanowiska",
    "fraza": "fraza",
    "podzial": "bez wyszukiwarki",
    "bez_wyszukiwania": "bez wyszukiwarki",
}
JEZYKI = {"en": "ang.", "pl": "pol."}
STANOWISK_W_WIDOKU = 3
CO_S = 5  # sekundy między odświeżeniami karty w otwartym panelu
AKCJA = "slownik_odswiez"
DNI = ("pon.", "wt.", "śr.", "czw.", "pt.", "sob.", "niedz.")
POMOC = (
    "Tylko do odczytu. Program uzupełnia słownik po każdym pobraniu ofert, a raz w tygodniu pobiera z portali pełne listy "
    "podziałów. Z tego słownika korzysta agent, gdy proponuje frazy w kroku „Czego szukasz”."
)
_TRWA: set = set()


def data(iso: str) -> str:
    """Czas zapisany w UTC pokazany w strefie komputera (`RRRR-MM-DD GG:MM`); pusty → „jeszcze nie”."""
    if not iso:
        return "jeszcze nie"
    try:
        return datetime.datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso


def kiedy(iso: str, teraz: datetime.datetime | None = None) -> str:
    """Krótko: „dziś 06:00”, „wczoraj 06:00”, dzień tygodnia w ostatnim tygodniu („pon. 06:00”), dalej pełna data."""
    try:
        t = datetime.datetime.fromisoformat(iso).astimezone()
    except ValueError:
        return data(iso)
    dzis = (teraz or datetime.datetime.now().astimezone()).date()
    dni = (dzis - t.date()).days
    godz = t.strftime("%H:%M")
    if dni == 0:
        return f"dziś {godz}"
    if dni == 1:
        return f"wczoraj {godz}"
    if 1 < dni < 7:
        return f"{DNI[t.weekday()]} {godz}"
    return data(iso)


def _liczba(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _rzeczownik(p: dict, n: int) -> str:
    """„kategorii”, „branż”, „kanałów” albo „podziałów” po opisie listy portalu, odmienione przez liczbę."""
    lista = p["lista_podzialow"]
    formy = next(
        (f for klucz, f in (("branż", ("branża", "branże", "branż")), ("kanał", ("kanał", "kanały", "kanałów")),
                            ("kategor", ("kategoria", "kategorie", "kategorii"))) if klucz in lista),
        ("podział", "podziały", "podziałów"),
    )
    if n == 1:
        return formy[0]
    return formy[1] if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else formy[2]


def _podzialy(p: dict) -> str:
    if not p["podzialy"]:
        return "—"
    najczestszy = max(p["podzialy"], key=lambda d: d["liczba_ofert"])
    nawias = f' ({escape(najczestszy["nazwa"])}: {_liczba(najczestszy["liczba_ofert"])})' if najczestszy["liczba_ofert"] else ""
    n = len(p["podzialy"])
    return f"{n} {_rzeczownik(p, n)}{'' if p['lista_podzialow'] else ' z ofert'}{nawias}"


def _stanowiska(p: dict) -> str:
    return ", ".join(f'{escape(s["nazwa"])} {_liczba(s["liczba"])}' for s in p["stanowiska"][:STANOWISK_W_WIDOKU]) or "—"


def _jezyk(p: dict) -> str:
    if p["sposob"] in ("podzial", "bez_wyszukiwania"):
        return "—"
    return ", ".join(JEZYKI.get(j.strip(), j.strip()) for j in (p["jezyk"] or "").split(",") if j.strip()) or "—"


def _skad(p: dict) -> str:
    """Skąd lista podziałów i kiedy: „z portalu · pon. 06:00” albo „z ofert”; błąd ostatniego pobrania pod spodem."""
    tekst = f'z portalu · {escape(kiedy(p["odswiezono_z_portalu"]))}' if p["odswiezono_z_portalu"] else "z ofert"
    if p["blad_z_portalu"]:
        tekst += (
            ' <span class="static-badge red">błąd pobrania listy</span>'
            f'<br><span class="text-secondary">Ostatnie pobranie listy nie udało się: {escape(p["blad_z_portalu"])}</span>'
        )
    return tekst


def _wiersz(p: dict) -> str:
    nazwa = uks.NAZWY_PORTALI.get(p["portal"], p["portal"])
    return (
        f'<tr id="ust-slownik-{escape(p["portal"], quote=True)}" data-portal="{escape(p["portal"], quote=True)}">'
        f"<td><strong>{escape(nazwa)}</strong></td><td>{escape(SPOSOBY.get(p['sposob'], p['sposob'] or '—'))}</td>"
        f"<td>{_jezyk(p)}</td><td>{_podzialy(p)}</td><td>{_stanowiska(p)}</td><td>{_skad(p)}</td></tr>"
    )


def _znaczek(slownik: dict, trwa: bool) -> str:
    if trwa:
        return '<span class="static-badge amber"><span class="badge-dot" aria-hidden="true"></span><span>odświeżam podziały…</span></span>'
    if not slownik["odswiezono"]:
        return '<span class="static-badge gray"><span class="badge-dot" aria-hidden="true"></span><span>jeszcze nie odświeżony</span></span>'
    return (
        '<span class="static-badge green"><span class="badge-dot" aria-hidden="true"></span>'
        f'<span>odświeżony {escape(kiedy(slownik["odswiezono"]))}</span></span>'
    )


def wnetrze(slownik: dict, *, zn: str = "", trwa: bool = False) -> str:
    """Zawartość karty: ta sama dla pełnej strony i dla odświeżanego fragmentu (`zn` = znacznik formularza przycisku)."""
    wyl = " disabled" if trwa or not zn else ""
    przycisk = (
        f'<form method="post" action="ustawienia/szukanie" class="ust-slownik-form"><input type="hidden" name="znacznik" value="{escape(zn, quote=True)}">'
        f'<button type="submit" class="cv-btn-outline cv-btn-sm" name="{AKCJA}" value="1"{wyl}>Odśwież podziały teraz</button></form>'
    )
    wiersze = "".join(_wiersz(p) for p in slownik["portale"])
    tabela = (
        '<table class="ust-slownik-tab"><thead><tr><th>Portal</th><th>Jak szuka</th><th>Język fraz</th><th>Podziały portalu</th>'
        f'<th>Najczęstsze nazwy stanowisk ({slownik["okno_dni"]} dni)</th><th>Skąd i kiedy</th></tr></thead><tbody>{wiersze}</tbody></table>'
        if wiersze else '<p class="ust-slownik-pomoc">Słownik powstanie po pierwszym szukaniu ofert albo po „Odśwież podziały teraz”.</p>'
    )
    return (
        f'<div class="ust-slownik-gora"><h3 class="ust-sec-h2" style="margin:0">Słownik portali</h3>{_znaczek(slownik, trwa)}{przycisk}</div>'
        f'<p class="ust-slownik-pomoc">{escape(POMOC)}</p>'
        f'<p class="sr-only">Ostatnie odświeżenie: {escape(data(slownik["odswiezono"]))}.</p>{tabela}'
    )


def _odczyt(w) -> dict:
    return sp.odczyt_z_pliku(sp.plik_slownika(w.kon.dane), stanowisk=STANOWISK_W_WIDOKU)


def trwa(w) -> bool:
    return str(sp.plik_slownika(w.kon.dane)) in _TRWA


def sekcja(w=None, *, slownik: dict | None = None) -> str:
    """Karta tylko do odczytu; `slownik` podaje test, inaczej odczyt z bazy instalacji (`w.kon`).

    Karta odświeża się sama co `CO_S` sekund (`fragment/slownik-portali`), więc data, błąd pobrania listy i jego
    zniknięcie po udanym pobraniu widać bez przeładowania strony.
    """
    slownik = _odczyt(w) if slownik is None else slownik
    return (
        f'<section class="cv-card ust-card" id="ust-slownik-portali"{odswiez.atrybuty("fragment/slownik-portali", CO_S)} data-zachowaj-otwarte>'
        f"{wnetrze(slownik, zn=getattr(w, 'zn', '') or '', trwa=bool(w) and trwa(w))}</section>"
    )


def fragment_odswiezania(w) -> dict:
    """JSON dla `fragment/slownik-portali`: bieżąca zawartość karty; odświeżanie trwa, póki karta jest otwarta."""
    return {"html": wnetrze(_odczyt(w), zn=getattr(w, "zn", "") or "", trwa=trwa(w)), "dalej": True}


def odswiez_teraz(w, *, http=None, pobierz: dict | None = None, w_tle: bool = True) -> bool:
    """„Odśwież podziały teraz”: opisy portali i pełne listy podziałów od razu (w tle); False, gdy już trwa albo brak bazy."""
    from automat import slownik_portali_cykl as spc, slownik_portali_tydzien as spt  # noqa: PLC0415
    from czujka.http import Http  # noqa: PLC0415

    plik = sp.plik_slownika(w.kon.dane)
    if not plik or str(plik) in _TRWA:
        return False
    _TRWA.add(str(plik))

    def bieg():
        try:
            if sp.magazyn_w_pliku(w.kon.dane) and not plik.is_file():
                spc._zaloz_magazyn(plik)
            db = sp.otworz(plik)
            try:
                sp.zapisz_opisy(db, spc.opisy())
                spt.odswiez(db, http or Http(), wymus=True, pobierz=pobierz)
            finally:
                db.close()
        except Exception:  # noqa: BLE001 — błąd sieci zapisuje się przy portalu; tu tylko kłopot z plikiem bazy
            pass
        finally:
            _TRWA.discard(str(plik))

    if w_tle:
        threading.Thread(target=bieg, daemon=True, name="slownik-odswiez").start()
    else:
        bieg()
    return True


def obsluz(w, adres: str, pola: dict, odpowiedz, fragment: bool = False):
    """POST „Odśwież podziały teraz” z karty w zakładce Szukanie; wraca na tę samą zakładkę.

    Z `fragment=True` (żądanie `X-Fragment: 1` z panelu) zwraca samą kartę z `data-podmien`, więc przeglądarka podmienia
    tylko kartę słownika, a nie cały ekran.
    """
    if adres != "szukanie":
        return odpowiedz(400, "Słownik portali odświeżasz w zakładce Szukanie.", fragment)
    odswiez_teraz(w)
    if fragment:
        karta = sekcja(w).replace('id="ust-slownik-portali"', 'id="ust-slownik-portali" data-podmien="ust-slownik-portali"', 1)
        return odpowiedz(200, karta, True)
    return odpowiedz(303, location=f"/{w.token}/ustawienia/szukanie")
