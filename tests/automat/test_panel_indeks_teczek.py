"""Każde żądanie panelu korzysta z najwyżej jednego przeglądu katalogu teczek."""

import http.client
import os
import threading
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

import pytest

import pomoc_panel
from automat import agent_tokeny, baza_pytania, ocena_pytania, rozstrzygniecia, serwer_strony, strona, teczka
from pomoc_serwer import AtrapaMagazynu


@pytest.mark.parametrize("sciezka", (
    "", "oferty", "wyslane", "oferta/625/103", "oferta/625/104",
    "baza", "baza/cv", "baza/formularze", "baza/pytania", "teczka/625/103/ocena.md", "api/agent/czeka",
))
def test_najwyzej_jeden_przeglad_teczek_na_zapytanie(tmp_path, sciezka):
    _sprawdz_zapytanie(tmp_path, sciezka)


@pytest.mark.parametrize(("akcja", "fragment", "oczekiwany_tekst"), (
    ("pomin", True, 'data-podmien="cv-pytania"'),
    ("odpowiedz", False, "Wpisz odpowiedź"),
    ("pomin_ocena", True, 'data-podmien="cv-pytania"'),
))
def test_post_pytania_przeglada_teczki_najwyzej_raz(tmp_path, akcja, fragment, oczekiwany_tekst):
    assert oczekiwany_tekst in _sprawdz_zapytanie(tmp_path, "baza/pytania", akcja, fragment)


def _sprawdz_zapytanie(tmp_path, sciezka, akcja=None, fragment=False):
    kon, stan, _ = pomoc_panel.swiat(tmp_path, zdjecia=())
    try:
        _, token_agenta = agent_tokeny.utworz(stan, "czytelnik", ["odczyt"])
    finally:
        stan.zamknij()

    serwer = serwer_strony.zrob_serwer(kon, AtrapaMagazynu())
    naglowki = {"Authorization": f"Bearer {token_agenta}"} if sciezka.startswith("api/") else {}
    metoda, cialo = "GET", None
    if akcja:
        metoda = "POST"
        kat = teczka.znajdz(Path(kon["sciezki.wyniki"]), 625, 101)
        p = teczka.Pytania(kat)
        p.dodaj("list", "Od kiedy możesz zacząć?", rodzaj="blokuje")
        p.zapisz()
        luka = "Czy prowadziłeś warsztaty?"
        rozstrzygniecia.zapisz(kat, [ocena_pytania.utworz_luke(1, luka)])
        cialo = urlencode({
            "akcja": akcja, "tab": 625, "wiersz": 101,
            "znacznik": strona.znacznik(kon["strona.token"]),
            "id": baza_pytania.czytaj_pytania(kat)[0]["id"],
            "klucz": ocena_pytania.id_grupy(luka),
        })
        naglowki["Content-Type"] = "application/x-www-form-urlencoded"
        if fragment:
            naglowki["X-Fragment"] = "1"
    polaczenie = http.client.HTTPConnection(*serwer.server_address, timeout=5)
    wyniki = os.path.abspath(kon["sciezki.wyniki"])
    przeglady = 0

    def licz_przeglady(odczytaj):
        def odczytaj_z_licznikiem(sciezka="."):
            nonlocal przeglady
            if not isinstance(sciezka, int) and sciezka is not None:
                if os.path.abspath(os.fsdecode(sciezka)) == wyniki:
                    przeglady += 1
            return odczytaj(sciezka)

        return odczytaj_z_licznikiem

    watek = threading.Thread(target=serwer.serve_forever, kwargs={"poll_interval": 0.05})
    watek.start()
    try:
        # pathlib używa listdir lub scandir zależnie od operacji i wersji Pythona.
        with (
            patch.object(os, "listdir", licz_przeglady(os.listdir)),
            patch.object(os, "scandir", licz_przeglady(os.scandir)),
        ):
            polaczenie.request(metoda, f"/{kon['strona.token']}/{sciezka}", cialo, naglowki)
            odpowiedz = polaczenie.getresponse()
            tresc = odpowiedz.read().decode("utf-8")
            assert odpowiedz.status == 200, tresc
            assert przeglady <= 1, f"{metoda} /{sciezka}: {przeglady} odczytów katalogu teczek"
            return tresc
    finally:
        polaczenie.close()
        serwer.shutdown()
        serwer.server_close()
        watek.join()
