"""Wejście magazynu ofert na Baserow: odczyt kandydatów i wysłanych, zapis statusu, werdyktu i nowych ofert.

Odczyt jak bin/pula.py (stronicowanie `next`), zapis jak bin/ustaw-status.py (wsadowy PATCH
przez urllib z nagłówkiem User-Agent, bo pojedynczy PATCH pada na Cloudflare). Token z pliku
z konfiguracji, zapasowo z Keychain (Mac). Odczyt ma trzy próby z narastającą przerwą (04.11 bieg
wyboru padł raz na „timed out” przy przeciążeniu serwera); zapis idzie raz, bez ponowień, żeby
nie zapisać statusu dwa razy. Bramka zapisu statusu jest we wspólnej klasie bazowej.
"""

from __future__ import annotations

import datetime
import json
import logging
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

from automat import sekret
from automat.magazyn_wspolne import (
    POLA,
    POLA_ODSIEWU,
    POLA_PELNE,
    POLA_WSZYSTKIE,
    POLE_STATUSU,
    BazaMagazynu,
    BladMagazynu,
    klucz_oferty,
)

PRZERWY_ODCZYTU = (5, 15)  # s między trzema próbami odczytu
PARTIA_ZAPISU = 200  # limit jednego wsadowego POST w Baserow


def _otworz_http(metoda: str, url: str, dane: dict | None, naglowki: dict) -> dict:
    cialo = json.dumps(dane).encode() if dane is not None else None
    req = urllib.request.Request(url, data=cialo, method=metoda, headers=naglowki)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def _tekst(w) -> str:
    """Wartość pola Baserow jako tekst: lista wyboru (Work Mode) skleja się przecinkami."""
    if isinstance(w, list):
        return ", ".join(
            str(x.get("value", x) if isinstance(x, dict) else x) for x in w
        )
    if isinstance(w, dict):
        return str(w.get("value") or "")
    return str(w or "").strip()


class MagazynBaserow(BazaMagazynu):
    """Baserow: `kandydaci()`, `wyslane()`, `ustaw_status()` i reszta interfejsu. `otworz` podmieniany w testach."""

    def __init__(self, kon, tylko_odczyt: bool = False, otworz=None):
        super().__init__(kon, tylko_odczyt)
        self._ostrzezenia_kolumn: set[str] = set()
        self.otworz = otworz or _otworz_http
        self.czekaj = time.sleep  # podmieniane w testach
        self._token_cache = None

    def _token(self) -> str:
        if self._token_cache:
            return self._token_cache
        baserow = self.kon.dane["baserow"]
        plik = baserow.get("token_plik")
        if baserow.get("token"):  # wskazanie keychain:/plik:/env: (wzory: domyślnie plik:)
            try:
                tok = sekret.odczytaj(baserow["token"])
            except sekret.BladSekretu as e:
                raise BladMagazynu(f"token Baserow: {e}") from None
        elif plik and Path(plik).expanduser().is_file():
            tok = Path(plik).expanduser().read_text(encoding="utf-8").strip()
        elif baserow.get("token_keychain"):
            nazwa = baserow["token_keychain"]
            p = subprocess.run(
                ["security", "find-generic-password", "-s", nazwa, "-w"],
                capture_output=True,
                text=True,
                check=False,
            )
            tok = p.stdout.strip() if p.returncode == 0 else ""
        else:
            tok = ""
        if not tok:
            raise BladMagazynu(
                "brak tokenu Baserow: ustaw baserow.token (keychain:/plik:/env:), token_plik albo token_keychain"
            )
        self._token_cache = tok
        return tok

    def _naglowki(self) -> dict:
        return {
            "Authorization": f"Token {self._token()}",
            "User-Agent": "cv-match/automat",
            "Content-Type": "application/json",
        }

    def _odczyt(self, url: str) -> dict:
        """GET z trzema próbami i przerwą 5 s, potem 15 s; po ostatniej porażce wyjątek dalej."""
        for przerwa in (*PRZERWY_ODCZYTU, None):
            try:
                return self.otworz("GET", url, None, self._naglowki())
            except (OSError, ValueError):
                if przerwa is None:
                    raise
                self.czekaj(przerwa)
        raise AssertionError("nieosiągalne")

    def _adres(self, tab: int, koniec: str = "") -> str:
        baza = str(self.kon.dane["baserow"]["url"]).rstrip("/")
        return f"{baza}/api/database/rows/table/{tab}/{koniec}"

    def strony(self, tab: int, parametry: str = ""):
        """Kolejne strony wierszy tabeli (po 200), z parametrami zapytania; błąd odczytu to BladMagazynu."""
        url = self._adres(tab) + f"?user_field_names=true&size=200&{parametry}"
        while url:
            try:
                d = self._odczyt(url)
            except (OSError, ValueError) as e:
                raise BladMagazynu(f"odczyt tabeli {tab} nie powiódł się: {e}") from e
            yield d
            url = d.get("next")

    def _pobierz(self, tab: int, filtr: str) -> list:
        """Wszystkie wiersze tabeli spełniające filtr po stronie serwera (stronicowanie jak pula.py)."""
        return [w for d in self.strony(tab, filtr) for w in d["results"]]

    @staticmethod
    def _oferta(tab: int, wiersz: dict) -> dict:
        o = {k: str(wiersz.get(p) or "").strip() for k, p in POLA.items()}
        o.update(
            tab=tab,
            id=int(wiersz["id"]),
            status=str(wiersz.get(POLE_STATUSU) or "").strip(),
        )
        return o

    def _oferty_z_filtrem(self, filtr: str, warunek) -> list:
        wynik = []
        for tab in self.kon.tabele:
            wynik += [
                self._oferta(tab, w)
                for w in self._pobierz(tab, filtr)
                if warunek(str(w.get(POLE_STATUSU) or "").strip())
            ]
        return wynik

    def kandydaci(self) -> list:
        """Wiersze z pustym `Status aplikacji` ze wszystkich tabel, z polami potrzebnymi do kolejki."""
        filtr = "filter__" + urllib.parse.quote_plus(POLE_STATUSU) + "__empty="
        return self._oferty_z_filtrem(filtr, lambda s: not s)

    def wyslane(self) -> list:
        """Wszystkie WYSŁANE ze wszystkich tabel (do wykrywania dubli); łapie też pisownię bez ogonka."""
        filtr = "filter__" + urllib.parse.quote_plus(POLE_STATUSU) + "__contains=WYS"
        return self._oferty_z_filtrem(filtr, lambda s: s.casefold().startswith("wys"))

    def status(self, tab: int, wiersz: int) -> str:
        """Bieżący `Status aplikacji` jednego wiersza (pusty tekst, gdy brak)."""
        try:
            d = self._odczyt(self._adres(tab, f"{wiersz}/?user_field_names=true"))
        except (OSError, ValueError) as e:  # sieć, HTTP, zły JSON
            raise BladMagazynu(
                f"odczyt statusu {tab}/{wiersz} nie powiódł się: {e}"
            ) from e
        return str(d.get(POLE_STATUSU) or "").strip()

    def wiersz(self, tab: int, wiersz: int) -> dict:
        """Pełny wiersz oferty dla potoku: pola kolejki plus opis, szkic researchu i tryb (624)."""
        if tab not in self.kon.tabele:
            raise BladMagazynu(f"tabela {tab} nie jest na liście baserow.tabele")
        try:
            d = self._odczyt(self._adres(tab, f"{wiersz}/?user_field_names=true"))
        except (OSError, ValueError) as e:
            raise BladMagazynu(
                f"odczyt wiersza {tab}/{wiersz} nie powiódł się: {e}"
            ) from e
        o = {k: _tekst(d.get(p)) for k, p in POLA_PELNE.items()}
        o.update(
            tab=tab, id=int(d.get("id") or wiersz), status=_tekst(d.get(POLE_STATUSU))
        )
        return o

    def znane_klucze(self) -> set:
        """Klucze ofert ze wszystkich tabel; serwer oddaje tylko Job ID i Job URL (bez opisów)."""
        parametry = "include=" + urllib.parse.quote_plus(
            f"{POLA_WSZYSTKIE['job_id']},{POLA_WSZYSTKIE['url']}"
        )
        klucze = set()
        for tab in self.kon.tabele:
            for d in self.strony(tab, parametry):
                for w in d["results"]:
                    k = klucz_oferty(
                        {
                            "job_id": _tekst(w.get("Job ID")),
                            "url": _tekst(w.get("Job URL")),
                        }
                    )
                    if k:
                        klucze.add(k)
        return klucze

    def _wyslij(self, metoda: str, tab: int, items: list, opis: str) -> list:
        """Jeden wsadowy zapis (bez ponowień); błąd sieci albo odpowiedź bez wszystkich wierszy to BladMagazynu."""
        url = self._adres(tab, "batch/?user_field_names=true")
        try:
            d = self.otworz(metoda, url, {"items": items}, self._naglowki())
        except (OSError, ValueError) as e:
            raise BladMagazynu(f"zapis {opis} nie powiódł się: {e}") from e
        if len(d.get("items") or []) != len(items):
            raise BladMagazynu(f"Baserow nie potwierdził zapisu {opis}")
        return d["items"]

    def _zapisz_status(self, tab: int, wiersz: int, status: str, zrodlo: str) -> None:
        wynik = self._wyslij(
            "PATCH",
            tab,
            [{"id": wiersz, POLE_STATUSU: status}],
            f"statusu {tab}/{wiersz}",
        )
        if wynik[0].get(POLE_STATUSU) != status:
            raise BladMagazynu(f"Baserow nie potwierdził statusu dla {tab}/{wiersz}")

    def _wyczysc_status(self, tab: int, wiersz: int, obecny: str) -> None:
        wynik = self._wyslij(
            "PATCH",
            tab,
            [{"id": wiersz, POLE_STATUSU: ""}],
            f"zdjęcia statusu {tab}/{wiersz}",
        )
        if wynik[0].get(POLE_STATUSU):
            raise BladMagazynu(f"Baserow nie potwierdził zdjęcia statusu dla {tab}/{wiersz}")

    def _zapisz_werdykt(self, tab: int, wiersz: int, pola: dict) -> None:
        wpis = {"id": wiersz, **{POLA_ODSIEWU[k]: v for k, v in pola.items()}}
        self._wyslij("PATCH", tab, [wpis], f"werdyktu {tab}/{wiersz}")

    def _wiersze_odsiewu(self, tab: int, wyslane: bool) -> list:
        """Surowe wiersze Baserow (jak w starym odsiewie): pusty status albo zawierające „WYS” i zaczynające się od WYSŁANE."""
        if not wyslane:
            return self._pobierz(
                tab, "filter__" + urllib.parse.quote_plus(POLE_STATUSU) + "__empty"
            )
        filtr = (
            "filter__"
            + urllib.parse.quote_plus(POLE_STATUSU)
            + "__contains=WYS%C5%81ANE"
        )
        return [
            w
            for w in self._pobierz(tab, filtr)
            if str(w.get(POLE_STATUSU) or "").strip().upper().startswith("WYSŁANE")
        ]

    def _zapisz_odsiew(self, tab: int, wpisy: list) -> int:
        """Wsadowy PATCH po 50 wierszy; tuż przed zapisem odczyt statusu każdego wiersza, niepusty = wpis pominięty.

        Baserow nie ma zapisu warunkowego, więc między odczytem a PATCH zostaje okno sekund (przy starym
        skrypcie było to okno całego biegu, nawet kilkudziesięciu minut).
        """
        kolumny = {POLA_ODSIEWU[k] for k in ("wymogi", "dopasowanie")}
        do_ostrzezenia = kolumny.intersection(k for w in wpisy for k in w) - self._ostrzezenia_kolumn
        if do_ostrzezenia:
            logging.getLogger(__name__).warning("Baserow pomija zapis kolumny %s", ", ".join(sorted(do_ostrzezenia)))
            self._ostrzezenia_kolumn.update(do_ostrzezenia)
        aktualne = []
        for w in wpisy:
            pola = {k: v for k, v in w.items() if k not in kolumny}
            if len(pola) > 1 and not self.status(tab, int(w["id"])):
                aktualne.append(pola)
        for i in range(0, len(aktualne), 50):
            self._wyslij("PATCH", tab, aktualne[i : i + 50], f"odsiewu w tabeli {tab}")
        return len(wpisy) - len(aktualne)

    def _dodaj(self, tab: int, oferty: list) -> None:
        teraz = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )
        wiersze = [
            {
                nazwa: str(o.get(k) or "")
                for k, nazwa in POLA_WSZYSTKIE.items()
                if k not in ("wymogi", "dopasowanie") and o.get(k)
            }
            | {"Pobrano": o.get("pobrano") or teraz}
            for o in oferty
        ]
        for i in range(0, len(wiersze), PARTIA_ZAPISU):
            czesc = wiersze[i : i + PARTIA_ZAPISU]
            self._wyslij(
                "POST", tab, czesc, f"nowych ofert ({len(czesc)}) w tabeli {tab}"
            )
