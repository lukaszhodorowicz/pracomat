"""Rozmowa z Codex App Server przez rury stdio z limitem czasu.

Linux i macOS czekają na gotowość rur przez `selectors`. Na Windowsie `select` działa tylko z gniazdami,
więc odpowiedź czyta wątek do kolejki, a zapis idzie w wątku, na który czekamy najwyżej do terminu.
"""

import os
import queue
import selectors
import threading
import time

from model_api import BladModelu


class Rury:
    """Linie z stdout i zapis do stdin; po terminie `blad_limitu()` zamiast czekania bez końca."""

    def __init__(self, proces, termin, blad_limitu, watki):
        self.proces, self.termin, self.blad_limitu = proces, termin, blad_limitu
        self.watki = watki
        if watki:
            self._kolejka = queue.Queue()
            threading.Thread(target=self._czytaj, args=(proces.stdout,), daemon=True).start()
        else:
            os.set_blocking(proces.stdin.fileno(), False)

    def _pozostalo(self):
        pozostalo = self.termin - time.monotonic()
        if pozostalo <= 0:
            raise BladModelu(self.blad_limitu)
        return pozostalo

    def _czekaj(self, potok, zdarzenie):
        with selectors.DefaultSelector() as gotowosc:
            gotowosc.register(potok, zdarzenie)
            if not gotowosc.select(self._pozostalo()):
                raise BladModelu(self.blad_limitu)

    def _czytaj(self, stdout):
        try:
            while dane := os.read(stdout.fileno(), 65536):
                self._kolejka.put(dane)
        except (OSError, ValueError):
            pass
        self._kolejka.put(b"")

    def _porcja(self, stdout):
        if self.watki:
            try:
                return self._kolejka.get(timeout=self._pozostalo())
            except queue.Empty:
                raise BladModelu(self.blad_limitu) from None
        self._czekaj(stdout, selectors.EVENT_READ)
        return os.read(stdout.fileno(), 65536)

    def linie(self):
        bufor = bytearray()
        while dane := self._porcja(self.proces.stdout):
            bufor.extend(dane)
            while (koniec := bufor.find(b"\n")) >= 0:
                yield bytes(bufor[:koniec])
                del bufor[:koniec + 1]

    def wyslij(self, dane):
        stdin = self.proces.stdin
        if self.watki:
            bledy = []

            def zapisz():
                try:
                    reszta = memoryview(dane)
                    while reszta:
                        reszta = reszta[os.write(stdin.fileno(), reszta):]
                except (OSError, ValueError) as e:
                    bledy.append(e)

            watek = threading.Thread(target=zapisz, daemon=True)
            watek.start()
            watek.join(self._pozostalo())
            if watek.is_alive():
                raise BladModelu(self.blad_limitu)
            if bledy:
                raise bledy[0]
            return
        dane = memoryview(dane)
        while dane:
            self._czekaj(stdin, selectors.EVENT_WRITE)
            try:
                dane = dane[os.write(stdin.fileno(), dane):]
            except BlockingIOError:
                continue
