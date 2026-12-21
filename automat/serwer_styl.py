"""Kliknięcie dodatkowej rundy stylu w istniejącej teczce gotowego CV."""

from pathlib import Path

from automat import baza_pytania_lista, potok_w_tle, potok_wznowienie as pw, rozstrzygniecia as roz, stan as st, teczka, weryfikacja_styl as styl
from automat.poprawa_cv import zamek_poprawy


def obsluz(kon, stan, tab, wiersz, oferta, *, kto, uzasadnienie=""):
    with zamek_poprawy:
        if stan.stan_wiersza(tab, wiersz) != st.CV_GOTOWE:
            return 409, "poprawa stylu działa tylko przy gotowym CV"
        kat = teczka.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz)
        if kat is None:
            return 404, "nie znaleziono teczki tej oferty"
        znak = teczka.czytaj_znacznik(kat)
        dane = dict(znak.get("dane_biegu") or {})
        if not dane.get(styl.UWAGI) or roz.otwarte(kat, wstrzymuje=True) or not (kat / "weryfikacja.md").is_file():
            return 409, "brak uwag stylu gotowych do poprawy"
        dane[styl.DODATKOWA] = {"runda": styl.kolejna_runda(kat)}
        dane[styl.PDF_PO_STYLU] = True
        pytania = baza_pytania_lista.czytaj_pytania(kat)
        kroki_ok = [k for k in (znak.get("kroki_ok") or pw.KROKI_KOLEJNOSC) if k not in ("weryfikacja", "pdf", "wyjscie")]
        teczka.zapisz_stan_biegu(kat, kroki_ok, "weryfikacja", dane, pytania)
        try:
            stan.przejdz(tab, wiersz, st.WYBRANA, kto, styl.ETYKIETA, oferta, uzasadnienie=uzasadnienie)
        except st.PrzejscieZabronione as e:
            teczka.zapisz_stan_biegu(kat, znak.get("kroki_ok", []), znak.get("wstrzymany_krok", ""), znak.get("dane_biegu"), znak.get("pytania_lista") or [])
            return 409, str(e)
    potok_w_tle.uruchom(kon, tab, wiersz)
    return 303, "ok"
