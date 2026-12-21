"""Akcje kanału aplikowania wykonywane z panelu i API agenta."""

from pathlib import Path

from automat import (
    kontrole_pominiecia as kp, oferta_brak_linku as obl, potok_w_tle, potok_wznowienie as pw,
    stan as st, stan_oferty_opis as opis, teczka, wybor_trybu,
)
from automat.magazyn import ZRODLO_STRONA

AKCJE_PISANIA = ("pisz_mimo_to", "pisz_z_linkiem")
AKCJE = (*AKCJE_PISANIA, obl.AKCJA_ZAPISZ_LINK)


def obsluz(
    kon, stan: st.Stan, akcja: str, tab: int, wiersz: int, pola: dict, oferta: dict,
    *, magazyn=None, dzis=None, kto: str = ZRODLO_STRONA, uzasadnienie: str = "",
) -> tuple[int, str]:
    """Zapisuje decyzję o kanale i przekazuje ofertę do potoku po potwierdzeniu trybu pracy."""
    if akcja == obl.AKCJA_ZAPISZ_LINK:
        return obl.zapisz_link(kon, stan, tab, wiersz, pola.get("kanal_url", ""), oferta, kto=kto, uzasadnienie=uzasadnienie)
    teraz = stan.stan_wiersza(tab, wiersz)
    if not stan.mozna(tab, wiersz, st.WYBRANA):
        return 409, f"przejście ze stanu {teraz} do {st.WYBRANA} jest zabronione"

    kontrola, kroki, kanal_url = "", [], ""
    if akcja == "pisz_mimo_to":
        if teraz != st.ZATRZYMANA:
            return 409, f"przejście ze stanu {teraz} do {st.WYBRANA} jest zabronione"
        stary = (stan.aplikacja(tab, wiersz) or {}).get("powod", "")
        kroki = stan.kroki_oferty(tab, wiersz)
        if pw.czy_blad_techniczny(stary, kroki):
            return 409, "Tego zatrzymania nie można pominąć."
        kontrola = opis.kontrola_do_pominiecia(stary)
        if not kontrola:
            if not opis.czy_krok_kanal(teraz, stary, kroki):
                return 409, "Tego zatrzymania nie można pominąć."
            kontrola = "kanal"
        akcja_dziennika, szczegol = "pomin-kontrole", kontrola
    else:
        kanal_url = str(pola.get("kanal_url") or "").strip()
        if not kanal_url.startswith(("http://", "https://")) or len(kanal_url) > 2000 or any(ch.isspace() for ch in kanal_url):
            return 400, "podaj poprawny adres http(s) formularza"
        akcja_dziennika, szczegol = "kanal-url", kanal_url

    wyniki = Path(kon["sciezki.wyniki"]).expanduser()

    def przygotuj(kat):
        if kontrola:
            krok = kp.krok_wznowienia(kontrola)
            wznowione = kat is not None and pw.ustaw_wznowienie_po_kontroli(kat, kp.krok_kontroli(kontrola), krok, kroki)
            return f"wznów: {krok}, pisz mimo to ({kontrola})" if wznowione else f"pisz mimo to ({kontrola})"
        return f"właściwy link: {kanal_url}"

    def zapisz(do):
        stan.dziennik(akcja_dziennika, tab, wiersz, teraz, do, szczegol, kto, uzasadnienie=uzasadnienie)

    def przed_pytaniem(kat):
        if kontrola:
            przygotuj(kat)
        elif not teczka.czytaj_znacznik(kat).get("wstrzymany_krok"):
            punkt = pw.punkt_wznowienia_z_linkiem(wyniki, stan, tab, wiersz, przygotowanie=True)
            if punkt:
                _, znak = punkt
                teczka.zapisz_stan_biegu(kat, znak["kroki_ok"], znak["wstrzymany_krok"])
        zapisz(st.DECYZJA)

    if wstrzymanie := wybor_trybu.przy_kliku(
        kon, magazyn, stan, oferta, tab, wiersz, kto, dzis, uzasadnienie, przed_pytaniem=przed_pytaniem, pomin_tryb=kontrola == 'tryb',
    ):
        return wstrzymanie
    try:
        powod = przygotuj(teczka.znajdz(wyniki, tab, wiersz) if kontrola else None)
        stan.przejdz(tab, wiersz, st.WYBRANA, kto, powod, oferta, uzasadnienie=uzasadnienie)
        zapisz(st.WYBRANA)
    except st.PrzejscieZabronione as e:
        return 409, str(e)
    potok_w_tle.uruchom(kon, tab, wiersz)
    return 303, "ok"
