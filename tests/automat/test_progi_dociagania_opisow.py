"""Progi dociągania opisów w potoku, odsiewie i samodzielnym CLI."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from automat.konfiguracja import Konfiguracja
from automat.kroki_bramki import Narzedzia, Zatrzymanie, krok_wiersz
from odsiew import opisy, ustawienia as ust

REPO = Path(__file__).resolve().parents[2]
URL_PRACUJ = "https://www.pracuj.pl/praca/rola,1"


@pytest.fixture
def ekstraktor(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    narzedzia = Narzedzia(REPO, kon=Konfiguracja({}, katalog=tmp_path))
    import dociagnij_opisy

    return narzedzia, dociagnij_opisy


@pytest.mark.parametrize(("minimum", "dlugosc"), [(100, 125), (100, 200), (300, 200)])
def test_pracuj_minimum_konta_w_potoku_odsiewie_i_cli(
    minimum, dlugosc, ekstraktor, monkeypatch, tmp_path
):
    narzedzia, cli = ekstraktor
    opis = "x" * dlugosc
    dane = {"progi": {"min_pobrany_opis": minimum}}
    plik = tmp_path / "odsiew.toml"
    plik.write_text(f"[progi]\nmin_pobrany_opis = {minimum}\n")
    monkeypatch.delenv("CV_MATCH_CONFIG", raising=False)
    monkeypatch.setenv("CV_MATCH_ODSIEW", str(plik))
    monkeypatch.setattr(ust, "DANE", dane)
    monkeypatch.setattr(ust, "PROGI", {**ust.PROGI, **dane["progi"]})
    monkeypatch.setattr(cli, "fetch_crawl4ai", lambda url: opis)
    monkeypatch.setattr(cli, "ekstr_pracuj", lambda strona: strona)
    monkeypatch.setattr(opisy, "pobierz_strone", lambda url: opis)
    monkeypatch.setattr(opisy, "ekstr_pracuj", lambda strona: strona)
    row = {"id": 1, "Job URL": URL_PRACUJ}
    zapisz = Mock()
    monkeypatch.setattr(cli, "pobierz_pule", lambda tab: [row])
    monkeypatch.setattr(cli, "zapisz", zapisz)
    monkeypatch.setattr(sys, "argv", ["dociagnij-opisy.py"])

    przyjety = dlugosc >= minimum
    oczekiwany = (opis, "opis") if przyjety else (None, f"ekstrakcja za krótka|{dlugosc}")
    wiersz = {"tab": 624, "id": 1, "url": URL_PRACUJ, "opis": "", "status": ""}
    kontekst = SimpleNamespace(
        kon={"potok": {"min_dlugosc_opisu": 400, "min_opis_potoku": 1}},
        magazyn=Mock(), pytania=Mock(), narzedzia=narzedzia, oferta=wiersz.copy(),
        kat=tmp_path, dane={},
    )
    kontekst.magazyn.wiersz.return_value = wiersz
    if przyjety:
        krok_wiersz(kontekst)
        assert kontekst.dane["opis"] == opis
    else:
        with pytest.raises(Zatrzymanie, match="opis oferty za krótki"):
            krok_wiersz(kontekst)
        assert f"ekstrakcja za krótka|{dlugosc}" in kontekst.pytania.dodaj.call_args.args[1]
    assert opisy.opis_dla(row) == oczekiwany
    assert cli.main() == 0
    if przyjety:
        zapisz.assert_called_once_with(625, [{"id": 1, "Job Description": opis}])
    else:
        zapisz.assert_not_called()


@pytest.mark.parametrize("minimum", [100, 300])
def test_nofluff_odsiew_uzywa_progu_do_ekstrakcji_zapasowej(minimum, monkeypatch):
    glowny, dodatkowy = "x" * 125, "y" * 180
    dane = {"title": glowny, "custom": dodatkowy}
    monkeypatch.setattr(opisy._d, "fetch_json", lambda url: dane)
    monkeypatch.setattr(ust, "DANE", {"progi_portali": {"nofluffjobs": {"min_pobrany_opis": minimum}}})
    row = {"Job ID": "nofluff_1", "zrodlo": "nofluffjobs"}

    assert opisy.opis_dla(row) == (
        glowny if minimum == 100 else f"{glowny} {dodatkowy}", "opis"
    )


def test_cli_uzywa_konta_do_kwalifikacji_bez_przycinania_oraz_parametru_minimum(
    ekstraktor, monkeypatch, tmp_path
):
    _, cli = ekstraktor
    plik = tmp_path / "progi.toml"
    plik.write_text(
        "[progi]\ndociagnij_opis_ponizej = 12\nmin_pobrany_opis = 300\n"
        "limit_zapisanego_opisu = 175\n"
    )
    automat = tmp_path / "automat.toml"
    automat.write_text(f'[sciezki]\nodsiew = "{plik}"\n')
    monkeypatch.delenv("CV_MATCH_ODSIEW", raising=False)
    monkeypatch.delenv("CV_MATCH_CONFIG", raising=False)
    rows = [{"id": i, "Job URL": URL_PRACUJ, "Job Description": "a" * i} for i in (12, 13)]
    pobierz = Mock(return_value="x" * 200)
    zapisz = Mock()
    monkeypatch.setattr(cli, "fetch_crawl4ai", pobierz)
    monkeypatch.setattr(cli, "ekstr_pracuj", lambda strona: strona)
    monkeypatch.setattr(cli, "pobierz_pule", lambda tab: rows)
    monkeypatch.setattr(cli, "zapisz", zapisz)
    monkeypatch.setattr(sys, "argv", ["dociagnij-opisy.py", "--config", str(automat)])

    assert cli.main() == 0
    pobierz.assert_called_once_with(URL_PRACUJ)
    zapisz.assert_not_called()

    sys.argv.extend(["--min-opis", "100"])
    pobierz.reset_mock()
    assert cli.main() == 0
    pobierz.assert_called_once_with(URL_PRACUJ)
    zapisz.assert_called_once_with(625, [{"id": 12, "Job Description": "x" * 200}])
