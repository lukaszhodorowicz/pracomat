"""Sprawdza numerację kart przez kontrolę HTML używaną na kopii produkcji."""

import pytest

from automat import oferta_rozstrzygniecia
from tests.automat.test_filtry_na_produkcji import pozostalosci_ekranu_rozstrzygniecia


@pytest.mark.parametrize("nr", [1, 5, 83])
def test_kontrola_ekranu_odroznia_numer_karty_od_odsylacza(nr, monkeypatch):
    opis = f"Baza zabrania takiego nagłówka (oferta.md:{nr})."
    r = {
        "id": "zasada-nr",
        "rodzaj": "fakt",
        "sporna_rzecz": "Konsultant",
        "z_czym_sie_kloci": {"cytat_bazy": opis},
    }
    renderuj = oferta_rozstrzygniecia._pozycja_html
    strona = renderuj(nr, r, True, ["powód"])
    assert f'<span class="cv-roz-nr">{nr}.</span>' in strona
    assert pozostalosci_ekranu_rozstrzygniecia(r, nr) == []

    with monkeypatch.context() as zmiana:
        zmiana.setattr(
            oferta_rozstrzygniecia, "_opis_na_ekran", lambda _t: f"Baza zabrania takiego nagłówka, {nr}."
        )
        assert pozostalosci_ekranu_rozstrzygniecia(r, nr) == ["resztka_listy"]

    def renderuj_bez_oznaczenia_numeru(*args, **kwargs):
        return renderuj(*args, **kwargs).replace('class="cv-roz-nr"', 'class="cv-roz-numer"')

    monkeypatch.setattr(oferta_rozstrzygniecia, "_pozycja_html", renderuj_bez_oznaczenia_numeru)
    assert pozostalosci_ekranu_rozstrzygniecia(r, nr) == ["resztka_listy"]
