"""Ponowne pisanie CV i listu w istniejącej teczce."""

from pathlib import Path
from threading import Lock

from automat import rozstrzygniecia as roz, stan as st, teczka

AKCJA = "popraw_cv_fakty"
POWOD = "popraw CV"
STANY = (st.CV_GOTOWE, st.DECYZJA, st.ZATRZYMANA)
KLUCZ = "wznowienie_poprawy_cv"
POWOD_ZASTAPIENIA = "Popraw CV: nowe CV sprawdzane od początku"
zamek_poprawy = Lock()


def kwalifikuje_sie(stan: str, kat: Path | None) -> bool:
    from automat.stan_oferty_opis import ma_cv

    return stan in STANY and ma_cv(kat)


def sprawdz(stan, tab: int, wiersz: int, kat: Path | None) -> tuple[int, str] | None:
    if kat is None:
        return 404, "nie znaleziono teczki tej oferty"
    if not kwalifikuje_sie(stan.stan_wiersza(tab, wiersz), kat):
        return 409, "poprawa CV wymaga istniejącego CV i zakończonego pisania"
    zablokowane = {
        r.get("krok") for r in roz.otwarte(kat, wstrzymuje=True)
    }.difference(("cv", "list", "weryfikacja"))
    if zablokowane:
        kroki = ", ".join(sorted(krok or "nieznany krok" for krok in zablokowane))
        return 409, f"przed poprawą CV zamknij blokujące rozstrzygnięcia ({kroki})"
    return None


def obsluz(kon, stan, tab: int, wiersz: int, oferta: dict, *, kto: str, uzasadnienie: str) -> tuple[int, str]:
    from automat import potok_w_tle, potok_wznowienie as pw, weryfikacja_styl as styl

    with zamek_poprawy:
        kat = teczka.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz)
        if blad := sprawdz(stan, tab, wiersz, kat):
            return blad
        stare_pytania = {r["id"] for r in roz.otwarte(kat, "weryfikacja")}
        znak = teczka.czytaj_znacznik(kat)
        dane = dict(znak.get("dane_biegu") or {})
        for klucz in ("spor_stylu", "niewskazane_sprzecznosci", styl.DODATKOWA, styl.PDF_PO_STYLU):
            dane.pop(klucz, None)
        dane[KLUCZ] = True
        pw.ustaw_wznowienie_od_kroku(kat, "cv", dane_biegu=dane)
        try:
            stan.przejdz(tab, wiersz, st.WYBRANA, kto, POWOD, oferta, uzasadnienie=uzasadnienie)
        except st.PrzejscieZabronione as e:
            return 409, str(e)
        if stare_pytania:
            _zastap_pytania(kat, stare_pytania)
    potok_w_tle.uruchom(kon, tab, wiersz)
    return 303, "ok"


def _zastap_pytania(kat: Path, ids: set[str]) -> None:
    lista = roz.wczytaj(kat)
    stare = [r for r in roz.otwarte(lista, "weryfikacja") if r["id"] in ids]
    for r in stare:
        r.update(odpowiedz="zastąpione", zastosowano=True, zastapione_przez=POWOD_ZASTAPIENIA)
    if stare:
        roz.zapisz(kat, lista)


def czekaj_na_rozstrzygniecia(k, krok: str) -> None:
    if KLUCZ in k.dane and (otwarte := roz.otwarte(k.kat, krok, wstrzymuje=True)):
        raise roz.OczekujeNaDecyzje(krok, len(otwarte))
