"""Reguła dubli przy kliknięciu „napisz”, „mimo” i „aktualizuj” w panelu oraz przy poleceniu `napisz` (faza 5).

`sprawdz` zwraca (odmowa, powód): odmowa to (kod 409, zdanie) i wpis `dubel-odmowa` w dzienniku decyzji,
powód to tekst przejścia dla `aktualizuj`. `napisz` i `mimo` przy trafieniu innym niż `podobne` są odmowa,
`aktualizuj` przechodzi przy istniejącym CV bliźniaka. Nie używa magazynu, więc działa przy magazynie None.
"""

from __future__ import annotations

import datetime

from automat import agent_tokeny, dubel, dubel_teksty
from automat import stan as st
from automat.magazyn import ZRODLO_STRONA

AKCJE = ("napisz", "mimo", "aktualizuj")
BRAK_AKTUALIZACJI = "Nie ma wcześniejszego CV do tej samej oferty."


def trafienie(
    kon, stan, tab: int, wiersz: int, o: dict, dzis: datetime.date | None = None
):
    """Trafienie reguły dla oferty `o` (firma, tytuł, adres, numer) z wiersza `tab/wiersz` albo None."""
    oferta = {
        "tab": tab,
        "id": wiersz,
        "job_id": o.get("job_id", ""),
        **{n: o.get(n, "") for n in ("firma", "tytul", "url")},
    }
    return dubel.rejestr_z_konfiguracji(stan, kon, dzis).szukaj(oferta)


def _prog(kon) -> int:
    return kon.dane.get("dni_aktualizacji_cv", dubel.DNI_DOMYSLNIE)


def _wpis(stan, tab, wiersz, powod, zrodlo) -> None:
    stan.dziennik(
        "dubel-odmowa", tab, wiersz, stan.stan_wiersza(tab, wiersz), "", powod, zrodlo
    )


def _powod_aktualizacji(t) -> str:
    return f"{dubel.POWOD_AKTUALIZACJI}poprzednie: {t.data.isoformat()}, oferta {dubel_teksty.numer(t)})"


def _w_aktualizacji(stan, tab: int, wiersz: int) -> bool:
    """Wiersz zatrzymany w trakcie aktualizacji (CZEKA albo ZATRZYMANA), zleconej przez właściciela przyciskiem „Zaktualizuj CV”."""
    if stan.stan_wiersza(tab, wiersz) not in (st.DECYZJA, st.CZEKA, st.ZATRZYMANA):
        return False
    r = stan.ostatnie_przejscie(tab, wiersz, st.WYBRANA)
    return bool(r) and agent_tokeny.czy_decyzja_wlasciciela(r["zrodlo"], stan) and r["powod"].startswith(dubel.POWOD_AKTUALIZACJI)


def _ponowienie(stan, t, tab: int, wiersz: int, zrodlo: str) -> bool:
    """Czy „napisz jeszcze raz” przechodzi mimo CV do aktualizacji: wiersz sam jest w trakcie aktualizacji (jak `wolno_pisac`)."""
    return bool(t and dubel.wolno_pisac(t, zrodlo, stan, aktualizacja=True) and _w_aktualizacji(stan, tab, wiersz))


def sprawdz(
    kon,
    stan,
    akcja: str,
    tab: int,
    wiersz: int,
    o: dict,
    dzis: datetime.date | None = None,
) -> tuple:
    """(odmowa albo None, powód przejścia albo None) dla kliknięcia `akcja` w ofertę `o`."""
    if akcja not in AKCJE:
        return None, None
    t = trafienie(kon, stan, tab, wiersz, o, dzis)
    if akcja == "aktualizuj":
        if t is None or t.rodzaj != "cv_napisane":
            _wpis(
                stan,
                tab,
                wiersz,
                t.powod if t else "aktualizacja bez CV do aktualizacji",
                ZRODLO_STRONA,
            )
            return (
                409,
                (dubel_teksty.opis(t) + " " if t else "")
                + BRAK_AKTUALIZACJI,
            ), None
        return None, _powod_aktualizacji(t)
    if t is None or t.rodzaj == "podobne":
        return None, None
    if akcja == "napisz" and _ponowienie(stan, t, tab, wiersz, ZRODLO_STRONA):
        return None, _powod_aktualizacji(t)  # ciąg aktualizacji trwa: kolejne ponowienia też przejdą
    _wpis(stan, tab, wiersz, t.powod, ZRODLO_STRONA)
    return (409, dubel_teksty.odmowa(t, _prog(kon))), None


def odmowa_polecenia(
    kon,
    stan,
    tab: int,
    wiersz: int,
    o: dict,
    zrodlo: str,
    dzis: datetime.date | None = None,
) -> tuple:
    """(zdanie odmowy albo None, powód przejścia albo None) dla polecenia `napisz`.

    Odmowa przy każdym trafieniu poza `podobne`, także przy CV do aktualizacji, chyba że wiersz sam jest w trakcie aktualizacji.
    """
    t = trafienie(kon, stan, tab, wiersz, o, dzis)
    if t is None or t.rodzaj == "podobne":
        return None, None
    if _ponowienie(stan, t, tab, wiersz, zrodlo):
        return None, _powod_aktualizacji(t)
    _wpis(stan, tab, wiersz, t.powod, zrodlo)
    return dubel_teksty.odmowa(t, _prog(kon)), None
