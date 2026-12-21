"""Pytania z ofert do bazy faktów: zbiera `pytania.md` z teczek, trzyma stan odpowiedzi i zamienia je w fakty albo deklaracje.

Pytania pochodzą z teczek ofert w stanach CZEKA, CV_GOTOWE i ZATRZYMANA (pliki `pytania.md`, rodzaje z `teczka.RODZAJE`).
Rodzaj „uzupełnij bazę”: odpowiedź idzie przez model (`baza_odpowiedz`) do propozycji faktu, którą użytkownik zatwierdza
osobnym kliknięciem; „nie mam takiego doświadczenia” zapisuje granicę (⛔) z adnotacją `oferta <tab>/<wiersz>`.
Rodzaj „blokuje” (deklaracja pod jedną ofertę: kwota, start) nie trafia do bazy, tylko do `jak-aplikowac.md` tej teczki;
na życzenie także do stałych odpowiedzi kandydata (zapis robi funkcja podana przez wywołującego). Rodzaj „flaga” jest tylko
do odczytu. Stan każdego pytania leży w `<teczka>/odpowiedzi-bazy.json` (klucz: skrót z kroku i treści pytania).
Nic nie trafia do bazy bez kliknięcia użytkownika; ten moduł nie zna HTTP ani HTML.
"""

from __future__ import annotations

import functools
import threading
from pathlib import Path

from automat import baza_czytaj as bc
from automat import baza_odpowiedz as bo
from automat import baza_propozycja as bp
from automat import baza_zapis as bz
from automat import teczka
from automat.magazyn import ZRODLO_STRONA
from automat.baza_pytania_lista import (  # noqa: F401  # część wspólna, tu dostępna pod starymi nazwami
    PLIK_STANU,
    RODZAJE_OTWARTE,
    STANY_OFERT,
    czytaj_pytania,
    id_pytania,
    pytania_przeniesione,
    stan_odpowiedzi,
    zapisz_stan as _zapisz_stan,
    zbierz,
    znajdz_pytanie,
    o_doswiadczenie,
)

BRAKI = "00-rdzen/swiadome-braki.md"
SEKCJA_BRAKOW = "Z pytań w ofertach"
PLIK_FAKTOW = "10-umiejetnosci/odpowiedzi-z-ofert.md"
PLIK_DEKLARACJI = "jak-aplikowac.md"
NAGLOWEK_DEKLARACJI = "## Odpowiedzi na pytania z oferty"
MAKS_ODPOWIEDZ = 2000


_ZAMEK = threading.RLock()  # serwer obsługuje żądania w wątkach: zmiana stanu pytania i zapis do bazy idą pojedynczo


def pod_zamkiem(f):
    """Dekorator: funkcja zmieniająca stan pytania albo bazę nie biegnie równolegle z drugą taką samą."""

    @functools.wraps(f)
    def opakowana(*a, **kw):
        with _ZAMEK:
            return f(*a, **kw)

    return opakowana


class BladPytania(Exception):
    """Błąd do pokazania użytkownikowi: brak pytania, zły stan, pusta odpowiedź, brak asystenta."""


def _pytanie(kat: Path, id_: str, dozwolone=("nowe", "propozycja")) -> tuple[dict, str]:
    """Pytanie z formularzem o podanym identyfikatorze i jego stan; inaczej BladPytania."""
    if id_ in pytania_przeniesione(kat):
        raise BladPytania("Odpowiedz na to pytanie w sekcji „Do rozstrzygnięcia” na ekranie oferty.")
    p = znajdz_pytanie(kat, id_)
    if p is None:
        raise BladPytania("Nie ma takiego pytania (oferta mogła dostać nowy bieg).")
    if p["rodzaj"] not in RODZAJE_OTWARTE:
        raise BladPytania("Na to pytanie nie trzeba odpowiadać.")
    stan = stan_odpowiedzi(kat).get(id_, {}).get("stan", "nowe")
    if stan not in dozwolone:
        raise BladPytania("To pytanie ma już odpowiedź.")
    return p, stan


def _zrodlo(tab: int, wiersz: int) -> str:
    return f"oferta {tab}/{wiersz}"


def _czysc(tekst: str) -> str:
    """Treść pytania do pogrubionej nazwy linii: jedna linia, bez gwiazdek i adnotacji źródła."""
    t = " ".join(str(tekst).replace("*", "").replace("_(potw.", "(potw.").split())
    return t


def zapisz_deklaracje(
    kat: Path, pytanie: str, odpowiedz: str, data: str | None = None
) -> None:
    """Dopisuje odpowiedź do `jak-aplikowac.md` teczki w sekcji „Odpowiedzi na pytania z oferty” (dopisek na końcu sekcji)."""
    plik = Path(kat) / PLIK_DEKLARACJI
    linie = plik.read_text(encoding="utf-8").splitlines() if plik.is_file() else []
    nowa = f"- **{_czysc(pytanie)}** — {' '.join(odpowiedz.split())} _(odp. {data or bz.dzis()})_"
    if nowa in linie:
        return
    if NAGLOWEK_DEKLARACJI not in linie:
        linie += ([""] if linie and linie[-1].strip() else []) + [
            NAGLOWEK_DEKLARACJI,
            "",
            nowa,
        ]
    else:
        i = linie.index(NAGLOWEK_DEKLARACJI) + 1
        while i < len(linie) and not linie[i].startswith("## "):
            i += 1
        while linie[i - 1].strip() == "":
            i -= 1
        linie.insert(i, nowa)
    teczka.zapisz(Path(kat), PLIK_DEKLARACJI, "\n".join(linie))


def odpowiedz(
    dane,
    kat: Path,
    id_: str,
    tekst: str,
    brama=None,
    model: str = "",
    stan=None,
    wysilek: str = "",
    stala: bool = False,
    zapis_stalej=None,
    recznie: bool = False,
) -> str:
    """Przyjmuje odpowiedź na pytanie z formularzem; zwraca nowy stan pytania („propozycja” albo „zapisane”).

    „blokuje”: odpowiedź idzie słowo w słowo do teczki (i do stałych odpowiedzi, gdy `stala` i podano `zapis_stalej`).
    „uzupełnij bazę”: model układa propozycję faktu, zapis dopiero po `zatwierdz`. Błędy to BladPytania.
    """
    kat = Path(kat)
    p, _ = _pytanie(kat, id_)
    tekst = str(tekst or "").strip()
    if len(tekst) > MAKS_ODPOWIEDZ:
        raise BladPytania(f"Odpowiedź może mieć do {MAKS_ODPOWIEDZ} znaków.")
    if not tekst:
        raise BladPytania("Wpisz odpowiedź albo wybierz „Pomiń”.")
    if p["rodzaj"] == "blokuje":
        with _ZAMEK:
            _pytanie(kat, id_)
            if stala:
                if zapis_stalej is None:
                    raise BladPytania("Stałe odpowiedzi nie są jeszcze dostępne.")
                zapis_stalej(p["pytanie"], tekst)
            zapisz_deklaracje(kat, p["pytanie"], tekst)
            _zapisz_stan(
                kat, id_, stan="zapisane", odpowiedz=tekst, gdzie="oferta", propozycja=None
            )
        return "zapisane"
    if brama is None and not recznie:
        raise BladPytania("Asystent chwilowo nie odpowiada. Możesz zapisać odpowiedź własnymi słowami.")
    pytanie = {
        "id": id_,
        "rodzaj": "umiejetnosci",
        "tresc": p["pytanie"],
        "kontekst": {"plik": PLIK_FAKTOW, "temat": "pytanie z oferty"},
    }
    prop = (
        bo.propozycja_reczna(dane, pytanie, tekst)
        if recznie else bo.zaproponuj(dane, pytanie, tekst, brama, model, stan, wysilek)
    )
    if prop is None:
        raise BladPytania(
            "W tej odpowiedzi nie ma faktu do zapisania. Napisz konkretniej albo wybierz „Pomiń”."
        )
    with _ZAMEK:
        _pytanie(kat, id_)
        _zapisz_stan(kat, id_, stan="propozycja", odpowiedz=tekst, propozycja=prop)
    return "propozycja"


@pod_zamkiem
def zatwierdz(
    dane,
    kat: Path,
    tab: int,
    wiersz: int,
    id_: str,
    *,
    kto: str = ZRODLO_STRONA,
    uzasadnienie: str = "",
) -> str:
    """Zapisuje do bazy propozycję pokazaną użytkownikowi (adnotacja `oferta <tab>/<wiersz>`); zwraca skrót nowej linii.

    Wyjątki z `baza_zapis`: KonfliktZapisu (linia zmieniła się od pokazania), BladZapisu (zła treść).
    """
    kat = Path(kat)
    p, _ = _pytanie(kat, id_, ("propozycja",))
    prop = stan_odpowiedzi(kat)[id_].get("propozycja")
    if not prop:
        raise BladPytania("Nie ma propozycji do zapisania.")
    uzas = uzasadnienie or f"odpowiedź na pytanie z oferty: {p['pytanie'][:160]}"
    skrot = bp.zapisz(
        dane,
        prop,
        _zrodlo(tab, wiersz),
        kto=kto,
        uzasadnienie=uzas,
        decyzja_id=id_,
        oferta=f"{tab}/{wiersz}",
    )
    _zapisz_stan(kat, id_, stan="zapisane", gdzie="baza", propozycja=None)
    return skrot


@pod_zamkiem
def odrzuc(kat: Path, id_: str) -> None:
    """Odrzuca propozycję: pytanie wraca do „nowe”, odpowiedź do poprawienia."""
    _pytanie(Path(kat), id_, ("propozycja",))
    _zapisz_stan(Path(kat), id_, stan="nowe", propozycja=None)


@pod_zamkiem
def brak_doswiadczenia(
    dane,
    kat: Path,
    tab: int,
    wiersz: int,
    id_: str,
    *,
    kto: str = ZRODLO_STRONA,
    uzasadnienie: str = "",
) -> None:
    """„Nie mam takiego doświadczenia”: granica ⛔ z treścią pytania i adnotacją oferty; to samo pytanie nie dubluje linii."""
    kat = Path(kat)
    p, _ = _pytanie(kat, id_)
    if not o_doswiadczenie(p):
        raise BladPytania("Ta odpowiedź jest dostępna przy pytaniach o doświadczenie.")
    tresc = (
        f"**{_czysc(p['pytanie'])}** — kandydat nie ma takiego doświadczenia; "
        "nie sugeruj go w CV ani w liście."
    )
    if not bp.kandydaci(dane, BRAKI, tresc):
        uzas = uzasadnienie or f"brak doświadczenia na pytanie z oferty: {p['pytanie'][:160]}"
        bz.dodaj(
            dane,
            BRAKI,
            tresc,
            bc.ZAKAZ,
            _zrodlo(tab, wiersz),
            SEKCJA_BRAKOW,
            kto=kto,
            uzasadnienie=uzas,
            decyzja_id=id_,
            oferta=f"{tab}/{wiersz}",
        )
    _zapisz_stan(kat, id_, stan="zapisane", odpowiedz="Nie mam.", gdzie="granica", propozycja=None)


@pod_zamkiem
def odpowiedz_brak(dane, kat: Path, tab: int, wiersz: int, id_: str) -> None:
    """Zapisuje „Nie mam” dla pytania tekstowego z kolejki zbiorczej."""
    p, _ = _pytanie(kat, id_, dozwolone=("nowe",))
    if p.get("opcje"):
        raise BladPytania("Wybierz jedną z dostępnych odpowiedzi.")
    if o_doswiadczenie(p):
        brak_doswiadczenia(dane, kat, tab, wiersz, id_)
        return
    tekst = "Nie mam."
    zapisz_deklaracje(kat, p["pytanie"], tekst)
    _zapisz_stan(kat, id_, stan="zapisane", odpowiedz=tekst, gdzie="oferta", propozycja=None)


@pod_zamkiem
def pomin(kat: Path, id_: str) -> None:
    """„Pomiń”: pytanie zostaje bez odpowiedzi i nie wraca na ekranie."""
    _pytanie(Path(kat), id_)
    _zapisz_stan(Path(kat), id_, stan="pominiete", propozycja=None)


def odpowiedz_pytania_oferty(r: dict) -> str:
    """Treść wybranej albo wpisanej odpowiedzi dla rozstrzygnięcia `pytanie_oferty` z `pytania.md`."""
    dz = str(r.get("odpowiedz") or "").strip()
    if dz == "deklaracja_wlasne":
        return str(r.get("wlasne_brzmienie") or "").strip()
    for opcja in r.get("odpowiedzi") or ():
        if opcja.get("dzialanie") == dz:
            return str(opcja.get("wartosc") or opcja.get("etykieta") or "").strip()
    return ""
