"""Obsługa świadomego ponowienia pracy nad ofertą odrzuconą przez właściciela."""

from automat import dubel_klik, oferty_magazyn, oferty_stan, potok_w_tle, serwer_klik, stan as st, wybor_trybu
from automat.magazyn import BladMagazynu, OdmowaZapisu, ZRODLO_STRONA

AKCJA = oferty_stan.AKCJA_PISZ_PO_ODRZUCENIU
POWOD = "Pisz mimo wcześniejszego odrzucenia"


def obsluz(kon, magazyn, stan, tab, wiersz, kto, dzis) -> tuple[int, str]:
    if kto != ZRODLO_STRONA:
        return 403, "Tę decyzję podejmuje właściciel w panelu."
    kod, odpowiedz = stan.w_zamku(lambda db: _w_transakcji(db, kon, magazyn, stan, tab, wiersz, kto, dzis))
    if kod == 303 and odpowiedz == "ok":
        potok_w_tle.uruchom(kon, tab, wiersz)
    return kod, odpowiedz


def _w_transakcji(db, kon, magazyn, stan, tab, wiersz, kto, dzis) -> tuple[int, str]:
    with db:
        # Zajmij blokadę zapisu przed sprawdzeniem stanu, również gdy drugi POST używa innego połączenia.
        db.execute("BEGIN IMMEDIATE")
        poprzedni = stan.stan_wiersza(tab, wiersz)
        oferta = oferty_magazyn.oferta(kon, tab, wiersz) or stan.aplikacja(tab, wiersz)
        if oferta is None:
            return 404, "Brak oferty w magazynie i w stanie automatu."
        if poprzedni != st.ODRZUCONA and (
            poprzedni != st.NOWA or oferty_magazyn.zajeta(oferta) != "Odrzucona przez Ciebie"
        ):
            return 409, "Oferta nie jest odrzucona przez Ciebie."
        odmowa, _ = dubel_klik.sprawdz(kon, stan, "mimo", tab, wiersz, oferta, dzis)
        if odmowa:
            return odmowa
        if poprzedni == st.ODRZUCONA:
            kod, odpowiedz = serwer_klik.obsluz_cofnij_odrzucenie(kon, magazyn, stan, tab, wiersz, do_pisania=True)
            if kod != 303:
                return kod, odpowiedz
        else:
            if magazyn is None:
                return 409, "Brak dostępu do zapisu w magazynie ofert."
            try:
                magazyn.cofnij_odrzucenie(tab, wiersz, kto)
            except OdmowaZapisu as blad:
                return 409, str(blad)
            except (BladMagazynu, OSError, ValueError) as blad:
                return 502, f"Magazyn nie odpowiada: {blad}"
        if wstrzymanie := wybor_trybu.przy_kliku(kon, magazyn, stan, oferta, tab, wiersz, kto, dzis, ""):
            return wstrzymanie
        stan.przejdz(tab, wiersz, st.WYBRANA, kto, POWOD, oferta)
    return 303, "ok"
