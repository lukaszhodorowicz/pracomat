"""Pomoc testów strony „Agent AI”: atrapa fabryki bramy, zegar, kafelki z HTML-a, zmiana modele.toml w katalogu testu.

Atrapa nie sięga do sieci ani do programu `claude`: zwraca tekst albo rzuca zaprogramowany wyjątek. Argumenty
`zapytaj` dopasowuje do podpisu prawdziwej `automat.brama.Brama.zapytaj`, więc wywołanie, którego prawdziwa brama
by nie przyjęła, kładzie test.
"""

import importlib
import inspect
import json
import os
import re
import threading
import time
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

import pomoc_ustawienia as pu
from atrapa_bramy import UZYCIE, BladModelu

from automat import ustawienia_klucze as uk
from automat.brama import Brama

STANY = {"dziala", "limit", "logowanie", "czas", "blad", "zajete", "na_sucho"}
TAJNY = "sk-ant-TAJNY-KLUCZ-9876543210"
LIMIT = "API 429: You have reached your API usage limits: your organization has crossed its monthly API usage threshold"
BRAK_PROGRAMU = (
    "nie znaleziono polecenia `claude` (ani ~/.local/bin/claude, ani w PATH)"
)
PRZYCISK = "sprawdz_polaczenie"
_BEZ_ZAMKNIECIA = {"input", "br", "img", "hr", "meta", "link"}


def czekaj_na_wynik(odpowiedz, get):
    kod, html, nag = odpowiedz
    cel = re.search(r'data-odswiez="(fragment/polaczenie/[^"]+)"', html)
    if cel:
        termin = time.monotonic() + 3
        while time.monotonic() < termin:
            status, body, _ = get(cel[1])
            assert status == 200
            dane = json.loads(body)
            if not dane["dalej"]:
                return kod, html + dane["html"] + dane.get("podmiany", ""), nag
            time.sleep(0.01)
        raise AssertionError("Fragment nie zwrócił wyniku sprawdzenia połączenia")
    return odpowiedz


def modul():
    """Moduł sprawdzania połączenia; dopóki kodu nie ma, test pada tu błędem importu."""
    return importlib.import_module("automat.agent_ai_test")


def opisy() -> dict:
    """{identyfikator: (nazwa, zdanie opisu)} z `DOSTAWCY_OPIS` (pierwsze trzy pola każdej pozycji)."""
    from automat import ustawienia_klucze_modele as ukm  # noqa: PLC0415

    return {p[0]: (p[1], p[2]) for p in ukm.DOSTAWCY_OPIS}


class AtrapaFabryki:
    """`brama_fabryka`: zapamiętuje konfiguracje i pytania; `odpowiedz` to tekst albo wyjątek do rzucenia.

    `czekaj=True`: `zapytaj` ustawia `wszedl` i stoi, aż test ustawi `puszczam` (sprawdzenie „w trakcie”).
    `blad_fabryki`: wyjątek rzucany już przy tworzeniu bramy (brama nie dała się ustawić).
    """

    BladModelu = BladModelu

    def __init__(self, odpowiedz="OK", czekaj=False, blad_fabryki=None):
        self.odpowiedz, self.czekaj, self.blad_fabryki = odpowiedz, czekaj, blad_fabryki
        self.konfiguracje, self.wywolania = [], []
        self.wszedl, self.puszczam = threading.Event(), threading.Event()

    def __call__(self, modele):
        self.konfiguracje.append(dict(modele))
        if self.blad_fabryki is not None:
            raise self.blad_fabryki
        return self

    def zapytaj(self, *a, **kw):
        arg = inspect.signature(Brama.zapytaj).bind(self, *a, **kw)
        arg.apply_defaults()
        self.wywolania.append(dict(arg.arguments))
        if self.czekaj:
            self.wszedl.set()
            self.puszczam.wait(10)
        if isinstance(self.odpowiedz, BaseException):
            raise self.odpowiedz
        return self.odpowiedz, dict(UZYCIE)


def zegar(atrapa: AtrapaFabryki, przed: float = 100.0, po: float = 103.0):
    """Zegar w sekundach: `przed` do chwili pytania, `po` od pytania (odpowiedź „po 3 s”), ile razy by go nie wołać."""
    return lambda: po if atrapa.wywolania else przed


def ustaw_modele(
    katalog: Path, dostawca=None, klucz=None, model=None, nadpisz_cv=False
) -> None:
    """Zmienia wartości w kopii modele.toml (jak ręczna edycja pliku przy działającym panelu)."""
    p = Path(katalog) / "modele.toml"
    t = p.read_text(encoding="utf-8")
    zamiany = []
    if dostawca is not None:
        zamiany.append((r'dostawca = "', dostawca))
    if klucz is not None:
        zamiany.append((r'klucz = "', klucz))
    if model is not None:
        zamiany.append((r'model = "', model))
    linie = t.splitlines()
    for poczatek, wartosc in zamiany:
        trafione = [i for i, l in enumerate(linie) if l.startswith(poczatek)]
        assert len(trafione) == 1, f"wzór modele.toml zmienił się: {poczatek}"
        linie[trafione[0]] = f'{poczatek}{wartosc}"'
    t = "\n".join(linie) + "\n"
    if nadpisz_cv:
        assert '# cv = "claude-opus-5-5"' in t, (
            "wzór modele.toml zmienił się: nadpisania"
        )
        t = t.replace('# cv = "claude-opus-5-5"', 'cv = "claude-opus-5-5"')
    p.write_text(t, encoding="utf-8")


def plik_klucza(katalog: Path) -> Path:
    """Plik z próbnym kluczem w katalogu testu; wskazanie to `plik:<ścieżka>`."""
    p = Path(katalog) / "klucz-api"
    p.write_text(TAJNY + "\n", encoding="utf-8")
    return p


def odcisk(katalog: Path) -> dict:
    """Treść i czas modyfikacji wszystkich plików konfiguracji oraz lista kopii zapasowych ekranu ustawień."""
    wynik = {}
    for nazwa in uk.PLIKI_NAZWY.values():
        p = Path(katalog) / nazwa
        wynik[nazwa] = (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else None
    wynik["kopie"] = sorted(p.name for p in Path(katalog).glob("*.bak-ui-*"))
    return wynik


def bez_programu(test, katalog: Path) -> None:
    """Na czas testu program `claude` jest nie do znalezienia: brak CLAUDE_BIN, pusty PATH, ukryta ścieżka serwera."""
    pusty = Path(katalog) / "pusty-path"
    pusty.mkdir(exist_ok=True)
    os.environ.pop("CLAUDE_BIN", None)  # środowisko przywraca `pu.izoluj_srodowisko`
    os.environ["PATH"] = str(pusty)
    prawdziwe = os.path.exists
    p = mock.patch(
        "os.path.exists",
        lambda s: False if str(s).endswith("/.local/bin/claude") else prawdziwe(s),
    )
    p.start()
    test.addCleanup(p.stop)


def z_programem(katalog: Path) -> Path:
    """CLAUDE_BIN wskazuje istniejący plik w katalogu testu (nikt go nie uruchamia)."""
    p = Path(katalog) / "claude"
    p.write_text("", encoding="utf-8")
    os.environ["CLAUDE_BIN"] = str(p)
    return p


class _Kafelki(HTMLParser):
    """Zbiera elementy z atrybutem `data-dostawca`: atrybuty znacznika otwierającego i cały tekst w środku."""

    def __init__(self):
        super().__init__()
        self.kafelki: list = []
        self._glebia = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self._glebia == 0 and "data-dostawca" in a:
            self.kafelki.append({"id": a["data-dostawca"], "atrybuty": a, "tekst": ""})
            self._glebia = 1
        elif self._glebia and tag not in _BEZ_ZAMKNIECIA:
            self._glebia += 1

    def handle_endtag(self, tag):
        if self._glebia and tag not in _BEZ_ZAMKNIECIA:
            self._glebia -= 1

    def handle_data(self, data):
        if self._glebia:
            self.kafelki[-1]["tekst"] += data


def kafelki(html: str) -> list:
    """Kafelki dostawców ze strony w kolejności wystąpienia: [{id, atrybuty, tekst}]."""
    k = _Kafelki()
    k.feed(html)
    for x in k.kafelki:
        x["tekst"] = " ".join(x["tekst"].split())
    return k.kafelki


def kafelek(html: str, dostawca: str) -> dict:
    pasujace = [k for k in kafelki(html) if k["id"] == dostawca]
    assert len(pasujace) == 1, (
        f"kafelków dostawcy {dostawca}: {len(pasujace)}, ma być jeden"
    )
    return pasujace[0]


def przygotuj(test) -> None:
    """Wspólny początek testów bez serwera: odizolowane środowisko, kopia wzorów i konfiguracja w `test.kon`."""
    import tempfile  # noqa: PLC0415

    from automat import konfiguracja  # noqa: PLC0415

    pu.izoluj_srodowisko(test)
    t = tempfile.TemporaryDirectory()
    test.addCleanup(t.cleanup)
    test.dir = Path(t.name)
    test.kon = konfiguracja.wczytaj(str(pu.kopia_wzorow(test.dir)))
