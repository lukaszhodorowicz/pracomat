"""cv-match-228 + D-2026-12-17-02: pisanie CV obok cyklu bierze miejsce w tej samej puli LinkedIna; bez odstępu po zapytaniu."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat import blokada, cykl_linkedin
from automat.cykl_kolejka import KoordynatorCyklu
from czujka.pula_linkedin import LinkedinZatrzymany


def _kon(tmp_path, naraz=None):
    kon = {"sciezki": {"stan_db": str(tmp_path / "stan.db")}}
    if naraz is not None:
        (tmp_path / "czujka.toml").write_text(f"[portale.linkedin]\nzapytan_naraz = {naraz}\n", encoding="utf-8")
        kon["sciezki"]["czujka"] = str(tmp_path / "czujka.toml")
    return _Kon(kon)


class _Kon(dict):
    def __getitem__(self, klucz):
        d = dict(self)
        for k in klucz.split("."):
            d = d[k]
        return d


def test_po_zapytaniu_nie_ma_odstepu_miedzy_procesami(tmp_path):
    spania = []
    for _ in range(3):
        with cykl_linkedin.miejsce_miedzy_procesami(tmp_path, lambda: 1, spij=spania.append):
            assert blokada.zajeta(cykl_linkedin.plik_miejsca(tmp_path, 0))
    assert spania == []
    assert not blokada.zajeta(cykl_linkedin.plik_miejsca(tmp_path, 0))


def test_czeka_tylko_gdy_wszystkie_miejsca_zajete(tmp_path):
    obce = [blokada.zajmij(cykl_linkedin.plik_miejsca(tmp_path, i)) for i in range(2)]
    spania = []

    def spij(s):
        spania.append(s)
        if len(spania) == 3:
            obce[1].close()

    with cykl_linkedin.miejsce_miedzy_procesami(tmp_path, lambda: 2, spij=spij):
        assert blokada.zajeta(cykl_linkedin.plik_miejsca(tmp_path, 1))
    assert spania == [cykl_linkedin.CO_ILE_S] * 3
    obce[0].close()


def test_zatrzymanie_puli_konczy_czekanie_bez_zapytania(tmp_path):
    obcy = blokada.zajmij(cykl_linkedin.plik_miejsca(tmp_path, 0))
    powod = []
    with pytest.raises(LinkedinZatrzymany, match="limit odmów"):
        with cykl_linkedin.miejsce_miedzy_procesami(tmp_path, lambda: 1, spij=lambda _s: powod.append("limit odmów"),
                                                    stop=lambda: powod[0] if powod else ""):
            pytest.fail("zapytanie nie może wyjść po zatrzymaniu puli")
    obcy.close()


@pytest.mark.parametrize(("url", "wspolna"), [
    ("https://www.linkedin.com/jobs/view/1", True), ("https://pl.linkedin.com/jobs/view/1", True),
    ("https://jobs.example.test/linkedin.com", False), ("", False),
])
def test_tylko_adresy_linkedina_biora_miejsce(tmp_path, url, wspolna):
    with cykl_linkedin.dla_adresu(url, _kon(tmp_path)):
        assert blokada.zajeta(cykl_linkedin.plik_miejsca(tmp_path, 0)) is wspolna


@pytest.mark.parametrize(("naraz", "czeka"), [(1, True), (2, False)])
def test_pisanie_cv_bierze_liczbe_miejsc_z_czujka_toml(tmp_path, naraz, czeka):
    obcy = blokada.zajmij(cykl_linkedin.plik_miejsca(tmp_path, 0))  # zapytanie cyklu w toku
    spania = []

    def spij(s):
        spania.append(s)
        obcy.close()

    with cykl_linkedin.dla_adresu("https://www.linkedin.com/jobs/view/1", _kon(tmp_path, naraz), spij=spij):
        pass
    assert bool(spania) is czeka
    obcy.close()


def test_pula_cyklu_zajmuje_wspolne_miejsce_najwyzej_n(tmp_path):
    pula = KoordynatorCyklu("c-test", katalog_postepu=tmp_path).zamek_linkedin
    pula.ustaw(2, 3, 20)
    with pula.miejsce(), pula.miejsce():
        assert [blokada.zajeta(cykl_linkedin.plik_miejsca(tmp_path, i)) for i in range(3)] == [True, True, False]
    assert not blokada.zajeta(cykl_linkedin.plik_miejsca(tmp_path, 0))


def test_pula_na_sucho_nie_tworzy_plikow(tmp_path):
    pula = KoordynatorCyklu("c-test", katalog_postepu=tmp_path, na_sucho=True).zamek_linkedin
    with pula.miejsce():
        pass
    assert not list(tmp_path.glob("linkedin-*.lock"))


def test_sprawdzenie_zywotnosci_w_pisaniu_bierze_miejsce(tmp_path, monkeypatch):
    from automat import kroki_bramki

    plik = cykl_linkedin.plik_miejsca(tmp_path, 0)
    monkeypatch.setattr(kroki_bramki, "_modul", lambda *_a: SimpleNamespace(sprawdz=lambda _u: {"pod_blokada": blokada.zajeta(plik)}))
    n = kroki_bramki.Narzedzia(tmp_path, kon=_kon(tmp_path))
    assert n.zywotnosc("https://www.linkedin.com/jobs/view/1")["pod_blokada"] is True
    assert n.zywotnosc("https://jobs.example.test/1")["pod_blokada"] is False
