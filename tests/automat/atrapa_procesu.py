"""Atrapa procesu cyklu i próby dla testów: „działa”, dopóki test go nie zakończy, bez uruchamiania czegokolwiek."""

import contextlib
import subprocess
import threading
from types import SimpleNamespace
from unittest import mock


class Atrapa:
    """Zastępuje moduł `subprocess` w `start_cykl` albo `start_proba`; zapamiętuje opcje każdego wywołania."""

    def __init__(self, kod: int = 0, blad: Exception | None = None):
        self.kod, self.blad = kod, blad
        self.wywolania: list[dict] = []
        self._koniec = threading.Event()

    def run(self, polecenie, **opcje):
        self.wywolania.append(opcje)
        if self.blad is not None:
            raise self.blad
        if not self._koniec.wait(10):
            raise AssertionError("test nie zakończył atrapy procesu")
        return SimpleNamespace(returncode=self.kod)

    def zakoncz(self, modul, kon) -> None:
        """Kończy proces i czeka, aż wątek strony zapisze wynik."""
        self._koniec.set()
        watek = modul._WATKI.get(modul._katalog(kon))
        if watek is not None:
            watek.join(10)


@contextlib.contextmanager
def proces(modul, kon, **opcje):
    """Podmienia proces w `modul` na atrapę i sprząta po teście, także nieudanym."""
    atrapa = Atrapa(**opcje)
    podmiana = SimpleNamespace(
        run=atrapa.run, STDOUT=subprocess.STDOUT, TimeoutExpired=subprocess.TimeoutExpired
    )
    with mock.patch.object(modul, "subprocess", podmiana):
        try:
            yield atrapa
        finally:
            atrapa.zakoncz(modul, kon)
