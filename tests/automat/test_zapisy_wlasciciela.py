"""Historyczne i bieżące zapisy decyzji mają ten sam widok i można je cofnąć."""

import datetime
import json
import shutil
from types import SimpleNamespace

import pytest

from pomoc import KORZEN, kon

from automat import baza_czytaj, baza_dziennik, baza_zapis, stan as st
from automat import odrzuc_modal
from automat.magazyn import ZRODLO_STRONA
from automat.magazyn_sqlite import MagazynSqlite
from automat.serwer_klik import obsluz_cofnij_odrzucenie
from automat.strona_slowa import odrzucenie_z_magazynu


@pytest.mark.parametrize("historyczny", [True, False])
def test_odrzucenie_wlasciciela(tmp_path, historyczny):
    if historyczny:
        dawne_imie = "Łu" + "kasz"
        zrodlo, autor = dawne_imie + ":strona", dawne_imie + "a"
    else:
        zrodlo, autor = ZRODLO_STRONA, "właściciela"
    stan = st.Stan(tmp_path / "stan.db")
    tab, wiersz = 625, 2
    stan.przejdz(tab, wiersz, st.ODRZUCONA, zrodlo, "testowa rekrutacja zakończona")
    konfiguracja = kon(sciezki={"wyniki": str(tmp_path)}, magazyn="sqlite", sqlite={"plik": ":memory:", "tabele": [tab]})
    magazyn = MagazynSqlite(konfiguracja)
    magazyn.wstaw(tab, [{"id": wiersz, "tytul": "Projektant", "firma": "Studio Żagiel"}], zachowaj_id=True)
    status = f"ODRZUCONE 2026-11-04 (decyzja {autor}: strona, testowa rekrutacja zakończona)"
    magazyn._zmien("UPDATE oferty SET status_aplikacji=?, status_zrodlo=? WHERE tab=? AND id=?",
                   (status, zrodlo, tab, wiersz))
    dzis = datetime.date(2026, 11, 4)
    assert odrzucenie_z_magazynu(status, dzis) == odrzucenie_z_magazynu(
        "ODRZUCONE 2026-11-04 (auto: testowa rekrutacja zakończona)", dzis
    )
    assert 'value="cofnij_odrzucenie"' in odrzuc_modal.baner_odrzucenia_oferty(
        SimpleNamespace(s=stan, zn="", aktywna=True), stan.aplikacja(tab, wiersz), "", tab, wiersz
    )
    assert obsluz_cofnij_odrzucenie(konfiguracja, magazyn, stan, tab, wiersz)[0] == 303
    assert magazyn.status(tab, wiersz) == ""
    assert stan.stan_wiersza(tab, wiersz) == st.NOWA
    magazyn.zamknij()
    stan.zamknij()


@pytest.mark.parametrize("historyczny", [True, False])
def test_historia_bazy_ma_jednego_autora_i_cofa_zmiane(tmp_path, historyczny):
    dane = tmp_path / "dane"
    shutil.copytree(KORZEN / "dane/przyklad", dane)
    fakt = next(w for w in baza_czytaj.wpisy(dane) if w["nazwa"] == "Polski")
    baza_zapis.zastap(dane, fakt["skrot"], "**Polski** — język ojczysty.", kto=ZRODLO_STRONA)
    if historyczny:
        plik = baza_dziennik.sciezka(dane)
        zapis = json.loads(plik.read_text(encoding="utf-8"))
        zapis["kto"] = "Łu" + "kasz:strona"
        plik.write_text(json.dumps(zapis) + "\n", encoding="utf-8")
    assert baza_dziennik.autorzy(dane) == [ZRODLO_STRONA]
    [pokazany] = baza_dziennik.czytaj(dane, kto=ZRODLO_STRONA)
    assert pokazany["kto"] == ZRODLO_STRONA
    cofniecie = baza_zapis.cofnij(dane, pokazany["id"], kto=ZRODLO_STRONA)
    assert cofniecie["cofnieto_id"] == pokazany["id"]
