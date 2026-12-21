"""Przypadki logiki API i MCP mają działać bez otwierania gniazd sieciowych."""

from unittest import mock

import pytest

import test_api_agenta
import test_mcp_agenta


@pytest.mark.parametrize(
    ("klasa", "metoda"),
    [
        (test_api_agenta.TestOdczytIZapisBazy, "test_odczyt_oferty_rozstrzygniec_bazy_i_do_wyboru"),
        (test_api_agenta.TestOdczytIZapisBazy, "test_zapis_bazy_przez_api_dziennik_i_podglad_cv"),
        (test_mcp_agenta.TestNarzedziaMCP, "test_lista_12_narzedzi_z_polskimi_nazwami_i_opisami"),
        (test_mcp_agenta.TestNarzedziaMCP, "test_kazde_narzedzie_wywoluje_wlasciwy_adres_api_z_tokenem_i_zwraca_wynik"),
        (test_mcp_agenta.TestNarzedziaMCP, "test_initialize_deklaruje_claude_channel_i_klient_bez_kanalu_korzysta_z_co_czeka"),
    ],
    ids=["odczyt-api", "zapis-api", "lista-mcp", "wywolania-mcp", "initialize-mcp"],
)
def test_logika_agenta_bez_sieci(klasa, metoda):
    przypadek = klasa(metoda)
    with mock.patch("socket.socket", side_effect=AssertionError("Test logiki otwiera gniazdo sieciowe")):
        wynik = przypadek.run()
    assert wynik.wasSuccessful(), wynik.errors + wynik.failures
