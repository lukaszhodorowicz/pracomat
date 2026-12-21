"""Wspólne narzędzia testów automatu: ścieżka repozytorium, fabryki konfiguracji i ofert, atrapa HTTP."""

import datetime
import importlib
import itertools
import os
import sys
import tempfile
from pathlib import Path

KORZEN = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KORZEN))

from automat import chrome_start as _chrome_start  # noqa: E402
from automat import wybor  # noqa: E402
from automat.konfiguracja import Konfiguracja, System, sprawdz  # noqa: E402


def atrapa_startu_potoku(kon, tab, wiersz, popen=None) -> bool:
    """Zamiast procesu potoku w tle: nic nie startuje i mówi „wystartował”."""
    return True


# Testy nie startują prawdziwego potoku w tle: kliknięcie „Napisz CV” (`serwer_strony.obsluz_klik` woła
# `potok_w_tle.uruchom`) trafia w każdym teście do atrapy. Prawdziwą funkcję z atrapą `popen` sprawdza
# test_potok_po_kliku.py przez PRAWDZIWY_START_POTOKU (None, dopóki modułu nie ma).
PRAWDZIWY_START_POTOKU = None
try:
    potok_w_tle = importlib.import_module("automat.potok_w_tle")
except ModuleNotFoundError as e:
    if e.name != "automat.potok_w_tle":
        raise
else:
    PRAWDZIWY_START_POTOKU = getattr(
        potok_w_tle.uruchom, "prawdziwy", potok_w_tle.uruchom
    )  # drugi import pomocnika nie gubi oryginału
    atrapa_startu_potoku.prawdziwy = PRAWDZIWY_START_POTOKU
    potok_w_tle.uruchom = atrapa_startu_potoku

DZIS = datetime.date(2026, 11, 4)
_sciezka = str(Path(__file__).resolve().parent / "fixtures" / "baserow.token")
_licznik = itertools.count(1)


def kon(poziom: int = 1, **nadpisz) -> Konfiguracja:
    """Konfiguracja testowa z pięcioma systemami: lever (zaliczony), ashby, workable, greenhouse, sii (logowanie)."""
    dane = {
        "poziom": poziom,
        "zgoda_poziom_3": "zgoda testowa" if poziom == 3 else "",
        "magazyn": "baserow",  # testy adaptera Baserow; SQLite ma własne testy
        "limit_cv_dziennie": 50,
        "baserow": {
            "url": "https://baserow.example.test",
            "tabele": [625, 624],
            "token_plik": _sciezka,
        },
        "sciezki": {"wyniki": "/nie-istnieje", "stan_db": ":memory:", "dane": "dane/przyklad"},
        "strona": {"bind": "127.0.0.1", "port": 0, "token": "tajny-token-strony-testowy-01"},
    }
    dane.update(nadpisz)
    systemy = {
        "lever": System("lever", ("jobs.lever.co",), zaliczony=True),
        "ashby": System("ashby", ("jobs.ashbyhq.com",)),
        "workable": System("workable", ("workable.com",)),
        "greenhouse": System("greenhouse", ("greenhouse.io",)),
        "sii": System("sii", ("sii.pl",), wymaga_logowania=True),
    }
    return Konfiguracja(sprawdz(dane), systemy)


def oferta(**kw) -> dict:
    """Oferta w kształcie z adaptera magazynu; domyślnie unikalna firma i tytuł, ocena 90%, kanał Lever."""
    n = next(_licznik)
    o = {
        "tab": 625,
        "id": n,
        "firma": f"Firma{n} Alfa",
        "tytul": f"Rola{n} Marketing Specjalista",
        "url": f"https://oferty.example.test/{n}",
        "job_id": f"j{n}",
        "kanal": "lever",
        "kanal_url": f"https://jobs.lever.co/firma{n}/{n}",
        "triaz": "KANDYDAT",
        "ocena": "90% (mediana z 3, wstępna)",
        "posted": "2026-11-03",
        "pobrano": "2026-11-03T08:00:00Z",
        "lokalizacja": "Remote",
        "salary": "",
        "powod_odsiewu": "",
        "status": "",
    }
    o.update(kw)
    return o


class AtrapaHttp:
    """Zastępuje `Magazyn.otworz`: zapisuje wywołania, odpowiedź daje funkcja `odpowiedz(metoda, url, dane)`."""

    def __init__(self, odpowiedz):
        self.odpowiedz = odpowiedz
        self.wywolania = []

    def __call__(self, metoda, url, dane, naglowki):
        self.wywolania.append((metoda, url, dane, naglowki))
        return self.odpowiedz(metoda, url, dane)

    def zapisy(self) -> list:
        return [w for w in self.wywolania if w[0] != "GET"]


def uruchom(oferty, poziom=1, wyslane=(), katalogi=(), stany=None, zuzyte=0, **nad):
    return wybor.wybierz(
        list(oferty),
        list(wyslane),
        list(katalogi),
        kon(poziom, **nad),
        stany,
        DZIS,
        zuzyte,
    )


def ids(lista):
    return [o["id"] for o in lista]


def powod_dla(wynik, id_):
    return next(p["powod"] for p in wynik["pominiete"] if p["id"] == id_)


def katalog_tmp_chrome(prefix: str = "ch-") -> tempfile.TemporaryDirectory:
    """Krótki katalog tymczasowy dla Chrome/Chromium (gniazdo SingletonSocket w limicie POSIX, sprzątany po wyjściu)."""
    return tempfile.TemporaryDirectory(prefix=prefix, dir=_chrome_start.baza_tmp_chrome())


def env_chrome(kat_tmp: str | Path, baza: dict | None = None) -> dict[str, str]:
    """Środowisko procesu Chrome/Chromium z podanym krótkim katalogiem tymczasowym."""
    sciezka = str(kat_tmp)
    return {**(os.environ if baza is None else baza), "TMPDIR": sciezka, "TMP": sciezka, "TEMP": sciezka}
