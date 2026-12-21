"""Kierowanie ofert po skrypcie i kroku lokalnego modelu."""

import datetime

import pomoc
import pytest

from automat import oferty_magazyn, ustawienia_klucze, ustawienia_odsiew_widok, wybor
from odsiew import worek

KLUCZ = "odsiew.oferta_do_potwierdzenia"
DP_KRYTERIUM = "DO_POTWIERDZENIA_KRYTERIUM"


@pytest.mark.parametrize(("ustawienie", "otwarty_werdykt"), [
    ({}, DP_KRYTERIUM),
    ({"odsiew": {"oferta_do_potwierdzenia": "czeka"}}, DP_KRYTERIUM),
    ({"odsiew": {"oferta_do_potwierdzenia": "kolejka"}}, "KANDYDAT"),
])
def test_ostatnia_ocena_kryterium(ustawienie, otwarty_werdykt):
    from odsiew.po_odsiewie import powod_odsiewu, triaz_po_odsiewie

    oceny = [
        {"kryterium": "tryb", "decyzja": "nie wiem", "powod": "stara ocena", "cytat": ""},
        {"kryterium": "umowa", "decyzja": "do weryfikacji", "powod": "kilka form", "cytat": "Opcje umowy"},
        {"kryterium": "tryb", "decyzja": "przechodzi", "powod": "potwierdzony", "cytat": "Praca zdalna"},
        {"kryterium": "kraj", "decyzja": "nie wiem", "powod": "brak danych", "cytat": ""},
    ]
    stan = {"status": "w grze", "odsiew": oceny}
    assert triaz_po_odsiewie(stan, ustawienie) == otwarty_werdykt
    assert powod_odsiewu(stan) == (
        "do potwierdzenia: umowa: kilka form\ndo potwierdzenia: kraj: brak danych\n"
        "CYTAT: Praca zdalna\nCYTAT: Opcje umowy"
    )
    stan["odsiew"] = [oceny[0], oceny[2]]
    assert triaz_po_odsiewie(stan, ustawienie) == "KANDYDAT"
    assert powod_odsiewu(stan) == "odsiew: kryteria z ustawień konta przeszły\nCYTAT: Praca zdalna"


def test_panel_opisuje_skutki_wyboru():
    pole = ustawienia_klucze.po_nazwie()[KLUCZ]
    assert pole.domyslna == "czeka"
    assert "wymogi i procent" in pole.opis
    assert "Do potwierdzenia" in pole.opis and "kolejki" in pole.opis
    opcje = dict(pole.opcje)
    assert "Do potwierdzenia" in opcje["czeka"] and "kolejki" in opcje["czeka"]
    assert "kolejki" in opcje["kolejka"] and "procent" in opcje["kolejka"]
    html = ustawienia_odsiew_widok.widok_odsiew([pole], {"O": {}}, {}, {}, {}, sekcja="potwierdzenie")
    assert 'data-ust-odsiew-grupa="potwierdzenie">' in html
    assert f'name="{KLUCZ}"' in html
    assert 'value="czeka"' in html and 'value="kolejka"' in html


def test_worek_w_kolejce_i_wygaszaniu(monkeypatch):
    dzis = datetime.date.today()
    oferta = {"id": 1, "triaz": DP_KRYTERIUM, "ocena": 95, "posted": dzis.isoformat()}
    wynik = wybor.wybierz([oferta], [], [], pomoc.kon(), dzis=dzis)
    assert not wynik["kolejka"]
    assert [w["id"] for w in wynik["do_potwierdzenia"]] == [oferta["id"]]
    assert oferty_magazyn.ocena_slowem(DP_KRYTERIUM) == "Do potwierdzenia"

    zapis = []
    monkeypatch.setattr(worek, "wiek_dni", lambda _: worek.ust.DNI_WYGASZENIA + 1)
    monkeypatch.setattr(worek, "zapisz", lambda tab, wpisy, **_: zapis.extend(wpisy))
    assert worek.wygaszanie(625, [{"id": 1, "Triaż": DP_KRYTERIUM}], False) == 1
    assert zapis[0]["id"] == 1
    assert "wygasło bez rozstrzygnięcia" in zapis[0]["Status aplikacji"]
