"""Sprawdza powiązania przełączników, akcji i stanów w makiecie koszyków."""

from html.parser import HTMLParser

import pytest

from pomoc import KORZEN


class Elementy(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elementy = []

    def handle_starttag(self, tag, attrs):
        self.elementy.append((tag, dict(attrs)))


@pytest.fixture(scope="module")
def makieta():
    parser = Elementy()
    plik = KORZEN / "docs" / "wyglad-2026-12" / "koszyki-umiejetnosci.html"
    parser.feed(plik.read_text(encoding="utf-8"))
    return parser.elementy


@pytest.mark.parametrize(
    "stan, akcje",
    [
        ("brak", {"start"}),
        ("katalog", set()),
        ("zatwierdzenie", {"zatwierdz", "od-nowa"}),
        ("ukladanie", set()),
        ("dopisywanie", set()),
        ("gotowe", set()),
        ("zatrzymane", {"ponow"}),
    ],
)
def test_stan_ma_przelacznik_i_wlasciwe_akcje(makieta, stan, akcje):
    panele = [attrs for tag, attrs in makieta if tag == "section" and attrs.get("data-stan") == stan]
    assert len(panele) == 1
    assert ("hidden" in panele[0]) == (stan != "gotowe")
    assert sum(tag == "button" and attrs.get("data-podglad") == stan for tag, attrs in makieta) == 1
    assert {attrs["data-akcja"] for tag, attrs in makieta
            if tag == "button" and attrs.get("data-w-stanie") == stan} == akcje


def test_przyklady_wyniku_sa_rozwijane(makieta):
    szczegoly = [attrs for tag, attrs in makieta if tag == "details"]
    assert any("data-koszyk" in attrs for attrs in szczegoly)
    assert any(attrs.get("id") == "bez-koszyka" for attrs in szczegoly)
    assert sum(tag == "progress" for tag, _ in makieta) == 2
    assert any(tag == "a" and attrs.get("data-adres-panelu") == "/ustawienia/modele"
               for tag, attrs in makieta)
