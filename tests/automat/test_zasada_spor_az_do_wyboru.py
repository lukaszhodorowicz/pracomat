"""Zasada z AGENTS.md (Lekcje z odrzuceń, Testy): spór dla właściciela sprawdzany od zapisu wyniku do pytania przy wyborze.

Każdy rodzaj sporu, który odsiew zapisuje w wyniku oferty, a który rozstrzyga właściciel, przechodzi tu całą drogę:
wynik zapisany kodem odsiewu (bez modelu) → wybór oferty na stronie (`wybor_trybu.przy_kliku`) i w biegu automatu
(`uruchom.zapisz_wynik`) → rozstrzygnięcie z przyciskami i dowodami obu stron w teczce oferty. Bez odpowiedzi kolejny
wybór dalej stoi na tym samym pytaniu, a oferta nie staje się WYBRANA; dopiero zgoda właściciela ją przepuszcza.

Lista do wyboru nie niesie wyniku odsiewu, więc wybór musi czytać zapisaną ofertę z magazynu. Nowy rodzaj sporu
zapisywanego dla właściciela dopisuje się do `SPORY`; test pilnuje też, że AGENTS.md wskazuje ten plik.
Dane zmyślone; bazy w pamięci i katalog tymczasowy, bez serwera, modelu i podprocesów.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

import pomoc
import test_spor_trybu_przy_wyborze as portal
from test_tryb_pracodawcy import konto, wiersz_oferty  # noqa: F401  konto: fixture

from automat import rozstrzygniecia as roz, stan as st, teczka, uruchom, wybor, wybor_trybu
from odsiew import skrypt_ocena as so, tryb_pracodawcy

KORZEN = Path(__file__).resolve().parents[2]
TEN_PLIK = "tests/automat/test_zasada_spor_az_do_wyboru.py"
TAB, NR = 625, 77
ADRES_PRACODAWCY = "https://careers.example.test/jobs/77"


def _portal_kontra_opis():
    """Portal podaje „hybrid”, a opis mówi o pracy w pełni zdalnej: przeliczenie odsiewu zapisuje „nie wiem”."""
    return portal.oferta(), ("hybrid", "w pełni zdalnie")


def _ogloszenie_kontra_pracodawca():
    """Pole portalu „remote”, a strona pracodawcy podaje hybrydę: odczyt pracodawcy zapisuje spór z oboma adresami."""
    w = wiersz_oferty(id_=NR, work_mode="remote", decyzja_trybu=so.PRZECHODZI, triaz="KANDYDAT")
    tp = {"tryb": "hybrydowa", "zrodlo": "strona pracodawcy", "cytat": "2 dni zdalnie, 3 z biura", "adres": ADRES_PRACODAWCY}
    wynik = tryb_pracodawcy.zastosuj_na_wierszu(w, TAB, tp, dzis=pomoc.DZIS.isoformat())
    assert wynik["spor"], "odczyt pracodawcy nie zapisał sporu"
    po = {**w, **wynik["wpis"]}
    o = pomoc.oferta(**{**po, "id": NR, "url": po["Job URL"], "firma": po["Company"], "tytul": po["Job Title"],
                        "opis": po["Job Description"], "work_mode": po["Work Mode"], "triaz": po["Triaż"],
                        "powod_odsiewu": po["Powód odsiewu"], "status": "", "pobrano": pomoc.DZIS.isoformat()})
    return o, ("remote", "2 dni zdalnie, 3 z biura")


# (zapis sporu, czy bieg automatu sam pyta o ofertę do potwierdzenia). Spór z pracodawcą przy ofercie do potwierdzenia
# zgłasza krok kanału w cyklu (`tryb_spor.zglos`); bieg automatu takiej oferty nie bierze, a pyta wybór na stronie.
SPORY = [
    pytest.param(_portal_kontra_opis, True, id="portal kontra opis"),
    pytest.param(_ogloszenie_kontra_pracodawca, False, id="ogłoszenie kontra strona pracodawcy"),
]


@pytest.fixture
def swiat(konto, tmp_path):  # noqa: F811
    s = st.Stan(":memory:", 2, wyniki=tmp_path)
    yield SimpleNamespace(stan=s, wyniki=tmp_path,
                          kon=pomoc.kon(2, sciezki={"wyniki": str(tmp_path), "dane": "dane/przyklad", "stan_db": ":memory:"}))
    s.zamknij()


def _magazyn(zapisana: dict):
    """Magazyn oddaje zapisaną ofertę z wynikiem odsiewu, tak jak po biegu odsiewu."""
    return SimpleNamespace(wiersz=lambda tab, nr: {**zapisana, "tab": tab, "id": nr})


def _z_listy(zapisana: dict) -> dict:
    """Oferta tak, jak przychodzi z listy do wyboru: bez zapisanego wyniku odsiewu."""
    return {k: v for k, v in zapisana.items() if k != "odsiew_skryptem"}


def _klik(swiat, oferta: dict, magazyn):
    return wybor_trybu.przy_kliku(swiat.kon, magazyn, swiat.stan, oferta, TAB, NR, "strona", pomoc.DZIS, "")


def _pytania(swiat) -> list[dict]:
    kat = teczka.znajdz(swiat.wyniki, TAB, NR)
    assert kat is not None, "wybór nie założył teczki z pytaniem"
    return roz.otwarte(roz.wczytaj(kat), wstrzymuje=True)


def _sprawdz_pytanie(swiat, dowody) -> dict:
    """Jedno wstrzymujące rozstrzygnięcie z przyciskami i cytatami obu stron sporu."""
    r, = _pytania(swiat)
    assert r["krok"] == "tryb"
    assert r["sporna_rzecz"].strip().endswith("?")
    przyciski = r["odpowiedzi"]
    assert len(przyciski) >= 2 and all(p.get("dzialanie") and p.get("etykieta") and p.get("skutek") for p in przyciski)
    assert {p["dzialanie"] for p in przyciski} >= {"zdalna", "nie_zdalna"}  # przepuść albo odrzuć
    cytat = r["z_czym_sie_kloci"]["cytat_strony"]
    for dowod in dowody:
        assert dowod in cytat, f"rozstrzygnięcie bez dowodu „{dowod}”: {cytat}"
    return r


def _stoi(swiat, r):
    assert swiat.stan.stan_wiersza(TAB, NR) == st.DECYZJA
    assert _pytania(swiat) == [r], "bez odpowiedzi nie powstaje drugie pytanie, a pierwsze zostaje otwarte"


@pytest.mark.parametrize(("spor", "_"), SPORY)
def test_wybor_na_stronie_pyta_z_dowodami_i_czeka_na_odpowiedz(swiat, spor, _):
    zapisana, dowody = spor()
    magazyn = _magazyn(zapisana)
    assert _klik(swiat, _z_listy(zapisana), magazyn) == (303, wybor_trybu.PYTANIE)
    r = _sprawdz_pytanie(swiat, dowody)
    _stoi(swiat, r)
    # Bez odpowiedzi ponowny wybór dalej stoi na tym samym pytaniu.
    assert _klik(swiat, _z_listy(zapisana), magazyn) == (303, wybor_trybu.PYTANIE)
    _stoi(swiat, r)
    # Zgoda właściciela, i tylko ona, przepuszcza ofertę dalej.
    kat = teczka.znajdz(swiat.wyniki, TAB, NR)
    lista = roz.wczytaj(kat)
    next(x for x in lista if x["id"] == r["id"])["odpowiedz"] = "zdalna"
    roz.zapisz(kat, lista)
    assert _klik(swiat, _z_listy(zapisana), magazyn) is None


@pytest.mark.parametrize("w_kolejce", [False, True], ids=["do potwierdzenia", "w kolejce dnia"])
@pytest.mark.parametrize(("spor", "pyta_bieg"), SPORY)
def test_bieg_automatu_pyta_zamiast_wybierac(swiat, spor, pyta_bieg, w_kolejce):
    zapisana, dowody = spor()
    assert zapisana["triaz"].startswith(wybor.PREFIKS_WORKA)
    if w_kolejce:
        zapisana["triaz"] = "KANDYDAT"
    magazyn = _magazyn(zapisana)
    for _ in range(2):  # drugi bieg bez odpowiedzi niczego nie zmienia
        wynik = wybor.wybierz([_z_listy(zapisana)], [], [], swiat.kon, swiat.stan.stany(), pomoc.DZIS)  # jak uruchom.policz
        uruchom.zapisz_wynik(swiat.stan, wynik, kon=swiat.kon, magazyn=magazyn)
        assert swiat.stan.stan_wiersza(TAB, NR) != st.WYBRANA
        if w_kolejce or pyta_bieg:
            _stoi(swiat, _sprawdz_pytanie(swiat, dowody))
        else:
            assert teczka.znajdz(swiat.wyniki, TAB, NR) is None


def test_agents_md_wskazuje_ten_test():
    for nazwa in ("AGENTS.md", "CLAUDE.md"):
        tresc = (KORZEN / nazwa).read_text(encoding="utf-8")
        m = re.search(r"^### Testy\n([\s\S]*?)(?=^##)", tresc, re.MULTILINE)
        assert m, f"{nazwa}: brak podsekcji Testy"
        punkt = re.search(r"^- Gdy spór ma rozstrzygnąć właściciel, .+\n((?:  .+\n?)*)", m.group(1), re.MULTILINE)
        assert punkt, f"{nazwa}: brak punktu zasady o sporze aż do wyboru oferty"
        assert "Sprawdzenie:" in punkt.group(0)
        assert re.findall(r"^  Test: (\S+)$", punkt.group(1), re.MULTILINE) == [TEN_PLIK]
