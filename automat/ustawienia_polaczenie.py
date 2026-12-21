"""Sprawdzenie połączenia z dostawcą w tle i wynik dostępny jako fragment panelu."""

from dataclasses import dataclass
from threading import Lock, Thread
from time import monotonic
from uuid import uuid4

from automat import agent_ai_test, strona_agent_ai as sai
from automat import ustawienia_fragmenty as uf
from automat import ustawienia_klucze as uk
from automat import ustawienia_modele as um
from automat import ustawienia_schemat as us
from automat import ustawienia_agent_widok as uaw

LIMIT_POLACZENIA = 90
_blokada_prob = Lock()
_proby = {}


@dataclass
class ProbaPolaczenia:
    termin: float
    pola: dict
    wynik: tuple | None = None


def rozpocznij(w, pola, dane, fragment):
    identyfikator = uuid4().hex
    teraz = monotonic()
    proba = ProbaPolaczenia(teraz + LIMIT_POLACZENIA, pola)
    with _blokada_prob:
        for klucz in [k for k, p in _proby.items() if p.termin + LIMIT_POLACZENIA <= teraz]:
            del _proby[klucz]
        _proby[w.zn, identyfikator] = proba

    def sprawdz():
        try:
            wynik = um.sprawdz_polaczenie(w, pola, dane)
        except Exception as e:  # noqa: BLE001 — wynik panelu bez danych z wyjątku dostawcy
            wynik = (
                agent_ai_test.Wynik("blad", f"Sprawdzenie nie mogło się odbyć ({type(e).__name__})."),
                None,
            )
        with _blokada_prob:
            if monotonic() < proba.termin:
                proba.wynik = wynik

    Thread(target=sprawdz, daemon=True).start()
    return sai.oczekiwanie_na_polaczenie(identyfikator, LIMIT_POLACZENIA, fragment)


def _stan_sprawdzenia(znacznik, identyfikator):
    with _blokada_prob:
        proba = _proby.get((znacznik, identyfikator))
        if proba is None:
            return None
        return proba.pola, proba.wynik, monotonic() >= proba.termin


def fragment_odswiezania(w, identyfikator):
    stan = _stan_sprawdzenia(w.zn, identyfikator)
    if stan is None:
        return None
    pola, gotowe, po_terminie = stan
    if gotowe is None:
        if po_terminie:
            return {"html": sai.ponowienie_polaczenia(), "dalej": False}
        return {"dalej": True}
    wynik, dostepne = gotowe
    podmiany = ""
    if dostepne is not None:
        try:
            dane, _ = us.wczytaj(us.sciezki_plikow(w.kon)["M"])
        except (us.BrakPliku, us.BladPliku):
            pass
        else:
            klucze = tuple(
                k for k in uk.dla_zakladki("modele")
                if k.nazwa not in (sai.POLE, "model.wysilek", "agent_oferty.prompt")
            )
            klucze, wprowadzone = um.do_widoku(klucze, dane, pola, dostepne)
            html = uaw.modele(klucze, {"M": dane}, wprowadzone, {}, {}, komunikat_listy=dostepne.komunikat)
            podmiany = uf.po_sprawdzeniu_polaczenia(html)
    return {"html": sai.wynik_polaczenia(wynik), "podmiany": podmiany, "dalej": False}
