"""Znacznik frazy i `ostatni_sukces` grupy po przerwanym biegu LinkedIna (przegląd 0f3bd9e cv-match-246, punkt 1).

Gdy bieg staje (limit odmów czujki albo pula zatrzymana przez odsiew), a którejś wcześniejszej stronie brakuje opisu,
żadna dalsza strona nie może przesunąć znacznika frazy ani grupy: następne `f_TPR` zawęziłoby się i zgubiło oferty.
Przy N = 1 po takiej stronie nic już nie przychodzi; przy N > 1 następna strona frazy (pusta, bez nowych numerów albo
ostatnia dozwolona) bywa już przyjęta. Atrapa wstrzymuje opis z A1, aż A2 skończy się w sieci; limit czasu wykrywa
tylko zakleszczenie. Oferty z gotowym opisem zostają zapisane.
"""

from __future__ import annotations

import pytest

from czujka.pula_linkedin import PulaLinkedin
from test_czujka_http import blad
from test_czujka_linkedin_rundy import karty_html
from test_czujka_pula_reguly import Siec, bieg, nazwa

DRUGA_STRONA = {
    "pusta": ({"A2": ""}, {}),
    "bez nowych numerów": ({"A2": karty_html([1, 2])}, {}),
    "ostatnia dozwolona": ({"A2": karty_html([3])}, {"max_stron_na_fraze": 2}),
}


class SiecZeStopem(Siec):
    """Jak `Siec`, ale odpowiedź może być funkcją wołaną w chwili zapytania (np. odsiew zatrzymuje wspólną pulę)."""

    def __call__(self, zapytanie, timeout=None):
        odp = super().__call__(zapytanie, timeout)
        funkcja = self.funkcje.get(nazwa(zapytanie.full_url))
        if funkcja is not None:
            raise funkcja()
        return odp


def _uruchom(naraz: int, sprawca: str, przypadek: str):
    druga, ust = DRUGA_STRONA[przypadek]
    pula = PulaLinkedin(naraz=naraz, przerwa_po_odmowie_s=3, odmow_pod_rzad=4)

    def stop_z_odsiewu():
        pula.zatrzymaj("LinkedIn: 4 odmowy pod rząd w odsiewie")
        return blad(429)

    czeka = {"2": lambda s: "A2" in s.skonczone} if naraz > 1 else {}
    siec = SiecZeStopem({"A1": karty_html([1, 2]), "2": "", **druga}, czeka)
    siec.funkcje = {"2": (lambda: blad(429)) if sprawca == "limit odmów czujki" else stop_z_odsiewu}
    w, k, _ = bieg(siec, {"g": ["A"]}, naraz, pula=pula, **ust)
    return w, k, siec


@pytest.mark.parametrize("przypadek", DRUGA_STRONA)
@pytest.mark.parametrize("sprawca", ["limit odmów czujki", "stop puli z odsiewu"])
@pytest.mark.parametrize("naraz", [1, 2, 3])
def test_brak_opisu_wczesniejszej_strony_nie_przesuwa_znacznikow(naraz, sprawca, przypadek):
    w, k, siec = _uruchom(naraz, sprawca, przypadek)
    assert w.przerwany and w.bledy, w.bledy
    if naraz > 1:
        assert "A2" in siec.wyslane  # następna strona frazy naprawdę przyszła przed zatrzymaniem
    assert "g" not in k.stan["linkedin"]["grupy"], k.stan["linkedin"]["grupy"]  # ani fraza A, ani ostatni_sukces grupy
    zapisane = [o["job_id"] for o in w.oferty]
    assert "1" in zapisane and "2" not in zapisane  # oferty z gotowym opisem zostają zapisane, bez opisu wracają


def test_strona_pelna_przed_luka_zachowuje_znacznik():
    """Fraza B skończona w całości przed stroną z luką dostaje znacznik; fraza A z luką nie."""
    odp = {"B1": "", "A1": karty_html([1, 2]), "2": blad(429), "A2": ""}
    w, k, _ = bieg(Siec(odp), {"g": ["B", "A"]}, 1, odmow_pod_rzad=4)
    assert w.przerwany
    assert sorted(k.stan["linkedin"]["grupy"]["g"]["frazy"]) == ["B"]
    assert "ostatni_sukces" not in k.stan["linkedin"]["grupy"]["g"]
