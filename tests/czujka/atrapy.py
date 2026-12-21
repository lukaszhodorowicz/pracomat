"""Wspólne narzędzia testów czujki: zapisane odpowiedzi portali (fixtures), atrapa klienta HTTP i fabryka kontekstu.

Fixtures w `tests/czujka/fixtures/` to prawdziwe odpowiedzi portali z 6.11.2026 (przycięte); `justjoin-strona1.json`
i `rocketjobs-strona1.json` to prawdziwe odpowiedzi API kandydata z 20.11.2026, a `remoteok-2026-12.json` to prawdziwa
odpowiedź API RemoteOK z 1.12.2026 (przycięte do kilku ofert).
"""

import datetime as dt
import json
import sys
from pathlib import Path

KORZEN = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KORZEN))

from czujka.kontekst import Kontekst  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
TERAZ = dt.datetime(2026, 11, 6, 14, 0, tzinfo=dt.timezone.utc)


def fx(nazwa: str) -> str:
    return (FIXTURES / nazwa).read_text(encoding="utf-8")


def fxj(nazwa: str):
    return json.loads(fx(nazwa))


class AtrapaHttp:
    """Zamiast `Http`: trasy to (prefiks adresu, odpowiedź); odpowiedź to tekst, obiekt JSON, wyjątek do rzucenia albo
    funkcja `(url, parametry, dane) -> odpowiedź`. Pierwsza pasująca trasa wygrywa; zapytania zostają w `zapytania`."""

    def __init__(self, trasy: list):
        self.trasy = trasy
        self.zapytania = []
        self.licznik = {"zapytania": 0, "bledy_http": 0, "blokady": 0}

    def _odpowiedz(self, url, parametry, dane):
        self.zapytania.append((url, parametry, dane))
        self.licznik["zapytania"] += 1
        for prefiks, odp in self.trasy:
            if url.startswith(prefiks):
                if callable(odp):
                    odp = odp(url, parametry or {}, dane)
                if isinstance(odp, Exception):
                    raise odp
                return odp
        raise AssertionError(f"atrapa HTTP: brak trasy dla {url}")

    def tekst(self, url, *, parametry=None, dane=None, **_):
        o = self._odpowiedz(url, parametry, dane)
        return o if isinstance(o, str) else json.dumps(o)

    def json(self, url, *, parametry=None, dane_json=None, **_):
        o = self._odpowiedz(url, parametry, dane_json)
        return json.loads(o) if isinstance(o, str) else o


def kontekst(ust: dict, http, znane=None, teraz=TERAZ, **reszta) -> Kontekst:
    return Kontekst(http=http, ust=ust, znane=set(znane or ()), teraz=teraz, spij=lambda s: None, **reszta)
