"""Klasy bazowe testów zapisu i renderowania kreatora nie otwierają portu HTTP (lekcja z odrzuceń w AGENTS.md).

Każdą klasę bazową uruchamiam z zablokowanym `socket.bind`: przygotowanie testu i żądanie przez obsługę tras
muszą przejść bez gniazda nasłuchującego. Kontrprzykład: zwykły `zrob_serwer` przy tej samej blokadzie pada.
"""

import socket
import unittest
from unittest import mock

import pytest
import test_kryteria_formularze as tkf
import test_strona_baza as tsb
import test_strona_start as tss

from automat import serwer_strony


class _Bind(Exception):
    pass


def _bez_bind(*_a, **_k):
    raise _Bind("test otworzył port HTTP")


def _uruchom(klasa, zadanie):
    class Proba(klasa):
        def runTest(self):
            pass

    t = Proba()
    try:
        t.setUp()
        return zadanie(t)
    finally:
        t.doCleanups()


@pytest.mark.parametrize(
    ("klasa", "zadanie"),
    [
        (tss.Podstawa, lambda t: t.get("start/4")),
        (tss.Podstawa, lambda t: t.wyslij(1, **tss.DANE_KROKU_1)),
        (tsb.Podstawa, lambda t: t.zadanie("GET", "start/5")),
        (tkf.TestKryteriaFormularze, lambda t: t.get("start/4?kryteria=1")),
    ],
    ids=["start-get", "start-post", "baza-get", "kryteria-get"],
)
def test_przygotowanie_i_zadanie_bez_portu(klasa, zadanie):
    with mock.patch.object(socket.socket, "bind", _bez_bind):
        kod = _uruchom(klasa, zadanie)[0]
    assert kod in (200, 303)


def test_kontrprzyklad_prawdziwy_serwer_przy_blokadzie_pada():
    with mock.patch.object(socket.socket, "bind", _bez_bind), pytest.raises(_Bind):
        _uruchom(tss.Podstawa, lambda t: serwer_strony.zrob_serwer(t.kon, mock.Mock(), False))


if __name__ == "__main__":
    unittest.main()
