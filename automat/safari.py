"""Most do Safari przez `osascript` (faza 3): jedno własne okno biegu, szukane po `id of window` przy każdym wywołaniu.

Zasady z pamięci projektu: nigdy `front document` (karta właściciela), skrypty AppleScript i JavaScript
podawane plikiem, nie w wierszu poleceń. Okno ma mieć dokładnie jedną kartę; więcej kart albo brak okna
to `BladSafari` (agent nie dotyka kart, których bieg sam nie otworzył). Wykonawcę `osascript` da się
podmienić w testach (atrapa nagrywa skrypty i zwraca przygotowane odpowiedzi).
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile

from automat.przegladarka import BladPrzegladarki

BLAD = "CVM_BLAD:"


class BladSafari(BladPrzegladarki):
    """Safari nie wykonało polecenia albo okno biegu zniknęło lub ma obce karty."""


def _as_tekst(t: str) -> str:
    """Literał tekstowy AppleScriptu."""
    return '"' + str(t).replace("\\", "\\\\").replace('"', '\\"') + '"'


def osascript_systemowy(plik_skryptu: str, limit: int) -> str:
    """Domyślny wykonawca: `osascript <plik>`; błąd procesu to BladSafari."""
    try:
        w = subprocess.run(
            ["osascript", plik_skryptu], capture_output=True, text=True, timeout=limit, check=False
        )
    except subprocess.TimeoutExpired as e:
        raise BladSafari(f"osascript przekroczył {limit} s") from e
    if w.returncode != 0:
        raise BladSafari(
            f"osascript kod {w.returncode}: {(w.stderr or '').strip()[:200]}"
        )
    return (w.stdout or "").rstrip("\n")


class Safari:
    """Okno Safari jednego biegu agenta. `wykonawca(plik_skryptu, limit)` zwraca stdout osascript."""

    def __init__(
        self, okno: int | None = None, wykonawca=osascript_systemowy, limit: int = 60
    ):
        self.okno = okno
        self.wykonawca = wykonawca
        self.limit = limit

    @property
    def polaczenie(self) -> dict:
        """Opis do `bieg.json` (okno Safari zapisuje się osobno jako `okno`)."""
        return {"rodzaj": "safari"}

    def sprzatnij(self) -> None:
        """Safari nie ma nic do sprzątnięcia po biegu (wspólny interfejs ze sterownikiem Chrome)."""

    def _uruchom(self, skrypt: str, js: str | None = None) -> str:
        pliki = []
        try:
            if js is not None:
                with tempfile.NamedTemporaryFile(
                    "w", suffix=".js", delete=False, encoding="utf-8"
                ) as f:
                    f.write(js)
                pliki.append(f.name)
                skrypt = (
                    f"set js to (read POSIX file {_as_tekst(f.name)} as «class utf8»)\n"
                    + skrypt
                )
            with tempfile.NamedTemporaryFile(
                "w", suffix=".applescript", delete=False, encoding="utf-8"
            ) as f:
                f.write(skrypt)
            pliki.append(f.name)
            wynik = self.wykonawca(f.name, self.limit)
        finally:
            for p in pliki:
                try:
                    os.unlink(p)
                except OSError:
                    pass
        if wynik.startswith(BLAD):
            raise BladSafari(wynik[len(BLAD) :])
        return wynik

    def _w_oknie(self, cialo: str) -> str:
        """Szablon: okno po id w tym samym przebiegu, dokładnie jedna karta, potem `cialo` na karcie `t`."""
        if self.okno is None:
            raise BladSafari("okno biegu nie jest otwarte")
        return (
            'tell application "Safari"\n'
            f"  set ws to (every window whose id is {int(self.okno)})\n"
            f'  if (count of ws) is 0 then return "{BLAD}okno biegu zamknięte"\n'
            "  set w to item 1 of ws\n"
            f'  if (count of tabs of w) is not 1 then return "{BLAD}w oknie biegu są obce karty"\n'
            "  set t to tab 1 of w\n"
            f"  {cialo}\n"
            "end tell\n"
        )

    def otworz(self, adres: str) -> int:
        """Nowe okno z adresem; zwraca jego id (nowe id spośród okien po otwarciu).

        Safari otwiera czasem okno z kopią karty z przodu przed kartą agenta, dlatego w nowym oknie zamykamy karty poza ostatnią.
        """
        skrypt = (
            'tell application "Safari"\n'
            "  set przed to id of every window\n"
            f"  make new document with properties {{URL:{_as_tekst(adres)}}}\n"
            "  delay 1\n"
            "  set nowe to {}\n"
            "  repeat with w in (every window)\n"
            "    if przed does not contain (id of w) then set end of nowe to (id of w)\n"
            "  end repeat\n"
            "  if (count of nowe) is 1 then\n"
            "    set w to (first window whose id is (item 1 of nowe))\n"
            "    repeat with i from ((count of tabs of w) - 1) to 1 by -1\n"
            "      close tab i of w\n"
            "    end repeat\n"
            f'    if (count of tabs of w) is not 1 then return "{BLAD}nowe okno ma karty: " & (count of tabs of w)\n'
            "    return (item 1 of nowe) as text\n"
            "  end if\n"
            f'  return "{BLAD}nowych okien: " & (count of nowe) & " (otwarte też przez kogoś innego)"\n'
            "end tell\n"
        )
        self.okno = int(self._uruchom(skrypt))
        return self.okno

    def js(self, kod: str) -> dict:
        """Wykonuje JavaScript w karcie okna biegu; wynik to JSON zwrócony przez skrypt."""
        surowy = self._uruchom(self._w_oknie("return do JavaScript js in t"), js=kod)
        try:
            return json.loads(surowy)
        except ValueError as e:
            raise BladSafari(f"skrypt strony nie zwrócił JSON: {surowy[:160]!r}") from e

    def adres(self) -> str:
        """Bieżący adres karty okna biegu."""
        return self._uruchom(self._w_oknie("return (URL of t) as text"))

    def idz(self, adres: str) -> None:
        """Przejście karty okna biegu pod adres."""
        self._uruchom(
            self._w_oknie(f'set URL of t to {_as_tekst(adres)}\n  return "ok"')
        )

    def czy_laduje(self) -> bool:
        """Czy strona jeszcze się ładuje (document.readyState różny od complete)."""
        return (
            self.js("JSON.stringify({s: document.readyState})").get("s") != "complete"
        )

    def granice(self) -> tuple:
        """(x, y, szerokość, wysokość) okna biegu, do zrzutu ekranu."""
        t = self._uruchom(
            self._w_oknie(
                'set b to bounds of w\n  return (item 1 of b as text) & "," & '
                '(item 2 of b as text) & "," & (item 3 of b as text) & "," & '
                "(item 4 of b as text)"
            )
        )
        x1, y1, x2, y2 = (int(float(v)) for v in t.split(","))
        return x1, y1, x2 - x1, y2 - y1

    def zamknij(self) -> None:
        """Zamyka okno biegu (tylko gdy nadal ma jedną kartę)."""
        if self.okno is not None:
            self._uruchom(self._w_oknie('close w\n  return "ok"'))
            self.okno = None


def zrzut(safari: Safari, plik: str) -> bool:
    """Zrzut okna biegu do PNG przez `screencapture`; brak uprawnienia albo błąd = False (dowód tekstowy wystarcza)."""
    try:
        x, y, s, w = safari.granice()
        r = subprocess.run(
            ["screencapture", "-x", f"-R{x},{y},{s},{w}", plik],
            capture_output=True,
            timeout=30,
        )
    except (BladSafari, OSError, subprocess.TimeoutExpired, ValueError):
        return False
    return r.returncode == 0 and os.path.isfile(plik) and os.path.getsize(plik) > 0
