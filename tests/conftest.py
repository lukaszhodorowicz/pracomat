"""Izolacja katalogów logowania i strażnik katalogu tymczasowego sesji pytest.

Na starcie sesji ustawia własny TMPDIR w nowym katalogu, śledzi, które testy
tworzą w nim wpisy, na końcu sesji kończy ją błędem, jeśli cokolwiek zostało,
wypisując winne testy, i kasuje ten katalog.
"""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
import types
from collections import defaultdict
from pathlib import Path

import pytest


def _kopia_stanu(wartosc):
    if isinstance(wartosc, (str, int, float, bool, bytes, type(None))):
        return wartosc
    if isinstance(wartosc, list):
        return [_kopia_stanu(x) for x in wartosc]
    if isinstance(wartosc, dict):
        return {k: _kopia_stanu(v) for k, v in wartosc.items()}
    if isinstance(wartosc, set):
        return set(wartosc)
    if isinstance(wartosc, types.SimpleNamespace):
        return types.SimpleNamespace(**{k: _kopia_stanu(v) for k, v in vars(wartosc).items()})
    return wartosc


def _zapisz_stan_odsiewu() -> dict:
    """Migawka globalnego stanu modułów odsiewu i ustawień modelu, jeśli są już załadowane."""
    migawka: dict = {}
    wiersze = sys.modules.get("odsiew.wiersze")
    if wiersze is not None:
        migawka["wiersze"] = {
            "MAG": wiersze.MAG,
            "NA_SUCHO": wiersze.NA_SUCHO,
            "TYLKO_ID": _kopia_stanu(wiersze.TYLKO_ID),
            "SCISLE_ID": wiersze.SCISLE_ID,
            "ZAREZERWOWANE_DLA_PYTAN": (wiersze.ZAREZERWOWANE_DLA_PYTAN, set(wiersze.ZAREZERWOWANE_DLA_PYTAN)),
            "PLANOWANE": (wiersze.PLANOWANE, _kopia_stanu(wiersze.PLANOWANE)),
            "WYCZYSZCZONE": (wiersze.WYCZYSZCZONE, _kopia_stanu(wiersze.WYCZYSZCZONE)),
        }
    ust = sys.modules.get("odsiew.ustawienia")
    if ust is not None:
        migawka["ustawienia"] = {
            nazwa: _kopia_stanu(wartosc)
            for nazwa, wartosc in list(vars(ust).items())
            if nazwa.isupper() and not callable(wartosc) and not isinstance(wartosc, types.ModuleType)
        }
    raport = sys.modules.get("odsiew.raport")
    if raport is not None:
        migawka["raport"] = (raport.ALARM_AI, list(raport.ALARM_AI))
    for nazwa in ("model_ustawienia", "vps.model_ustawienia"):
        mu = sys.modules.get(nazwa)
        if mu is not None:
            migawka[nazwa] = (dict(mu.USTAWIENIA), mu.PLIK_MODELI)
    return migawka


def _przywroc_stan_odsiewu(migawka: dict) -> None:
    """Przywraca globalny stan modułów odsiewu i ustawień modelu oraz zamyka otwarty magazyn."""
    wiersze = sys.modules.get("odsiew.wiersze")
    if wiersze is not None:
        if "wiersze" in migawka:
            dane = migawka["wiersze"]
            stary_mag = dane["MAG"]
            if wiersze.MAG is not None and wiersze.MAG is not stary_mag:
                zamknij = getattr(wiersze.MAG, "zamknij", None)
                if callable(zamknij):
                    zamknij()
            wiersze.MAG = stary_mag
            wiersze.NA_SUCHO = dane["NA_SUCHO"]
            wiersze.TYLKO_ID = dane["TYLKO_ID"]
            wiersze.SCISLE_ID = dane["SCISLE_ID"]
            zbior_ref, zbior_wart = dane["ZAREZERWOWANE_DLA_PYTAN"]
            zbior_ref.clear()
            zbior_ref.update(zbior_wart)
            wiersze.ZAREZERWOWANE_DLA_PYTAN = zbior_ref
            lista_ref, lista_wart = dane["PLANOWANE"]
            lista_ref[:] = lista_wart
            wiersze.PLANOWANE = lista_ref
            slownik_ref, slownik_wart = dane["WYCZYSZCZONE"]
            slownik_ref.clear()
            slownik_ref.update(slownik_wart)
            wiersze.WYCZYSZCZONE = slownik_ref
        else:
            wiersze.wyzeruj()
    ust = sys.modules.get("odsiew.ustawienia")
    if ust is not None and "ustawienia" in migawka:
        for nazwa, wartosc in migawka["ustawienia"].items():
            setattr(ust, nazwa, wartosc)
    raport = sys.modules.get("odsiew.raport")
    if raport is not None:
        if "raport" in migawka:
            lista_ref, lista_wart = migawka["raport"]
            lista_ref[:] = lista_wart
            raport.ALARM_AI = lista_ref
        else:
            raport.ALARM_AI.clear()
    for nazwa in ("model_ustawienia", "vps.model_ustawienia"):
        mu = sys.modules.get(nazwa)
        if mu is not None and nazwa in migawka:
            stare_ust, stary_plik = migawka[nazwa]
            mu.USTAWIENIA.clear()
            mu.USTAWIENIA.update(stare_ust)
            mu.PLIK_MODELI = stary_plik


@pytest.fixture(autouse=True)
def izoluj_stan_odsiewu():
    """Izoluje globalny stan odsiewu między testami w jednym procesie pytest."""
    migawka = _zapisz_stan_odsiewu()
    try:
        yield
    finally:
        _przywroc_stan_odsiewu(migawka)


@pytest.fixture(autouse=True)
def bez_sieci_strony_pracodawcy(monkeypatch: pytest.MonkeyPatch):
    """Czytanie trybu ze strony pracodawcy nie wychodzi do sieci: testy podają atrapę pobierania jawnie."""
    tryb_strony = sys.modules.get("automat.tryb_strony")
    if tryb_strony is not None:
        monkeypatch.setattr(tryb_strony, "pobierz_http", lambda url, naglowki=None, timeout=0: (0, "", url))
    tryb_pracodawcy = sys.modules.get("odsiew.tryb_pracodawcy")
    if tryb_pracodawcy is not None:
        monkeypatch.setattr(tryb_pracodawcy, "_domyslny_crawl4ai", lambda: None)
    yield


@pytest.fixture(autouse=True)
def bez_prawdziwego_modelu_lokalnego(monkeypatch: pytest.MonkeyPatch):
    """Karta „Model lokalny” nie pyta prawdziwego serwera modelu i nie startuje instalacji: test podaje atrapy jawnie."""
    model_lokalny = sys.modules.get("automat.model_lokalny")
    if model_lokalny is not None:

        def bez_instalacji(*a, **k):
            raise AssertionError("test uruchomił prawdziwą instalację modelu lokalnego; podaj atrapę")

        monkeypatch.setattr(model_lokalny, "zdrowie", lambda adres, limit_s=0: model_lokalny.BRAK)
        monkeypatch.setattr(model_lokalny, "_popen", bez_instalacji)
    yield


@pytest.fixture(autouse=True)
def izoluj_katalogi_logowania(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dom = tmp_path / "home"
    codex = tmp_path / "codex"
    for zmienna, katalog in {
        "HOME": dom,
        "CODEX_HOME": codex,
        "CV_MATCH_CODEX_HOME": codex,
        "CV_MATCH_CHATGPT_PLAN_DIR": tmp_path / "chatgpt-plan",
        "CLAUDE_CONFIG_DIR": dom / ".claude",
    }.items():
        katalog.mkdir(exist_ok=True)
        monkeypatch.setenv(zmienna, str(katalog))
    for zmienna in ("ODSIEW_CLAUDE_TOKEN_PLIK", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        monkeypatch.delenv(zmienna, raising=False)


@pytest.fixture(autouse=True)
def izoluj_obciazenie_serwera(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bezpiecznik widzi w testach wolny serwer: wynik testu nie zależy od tego, co jeszcze działa na maszynie.

    Test bezpiecznika podaje odczyty sam (`pamiec`, `load`, własny plik meminfo albo `mock.patch`).
    """
    from automat import bezpiecznik

    prawdziwa = bezpiecznik.wolna_pamiec_mb

    def wolna_pamiec_mb(meminfo: Path = bezpiecznik.MEMINFO) -> int | None:
        return 1_000_000_000 if meminfo == bezpiecznik.MEMINFO else prawdziwa(meminfo)

    monkeypatch.setattr(os, "getloadavg", lambda: (0.0, 0.0, 0.0), raising=False)
    monkeypatch.setattr(bezpiecznik, "wolna_pamiec_mb", wolna_pamiec_mb)


class _StraznikTmp:
    def __init__(self) -> None:
        self.stare_env = {k: os.environ.get(k) for k in ("TMPDIR", "TEMP", "TMP")}
        self.stary_tempdir = tempfile.tempdir
        self.katalog = Path(tempfile.mkdtemp(prefix="pt-")).resolve()
        os.environ["TMPDIR"] = str(self.katalog)
        for klucz in ("TEMP", "TMP"):
            if self.stare_env[klucz] is not None:
                os.environ[klucz] = str(self.katalog)
        tempfile.tempdir = None
        self.pochodzenie: dict[str, str] = {}
        self.pozostale: list[tuple[str, str]] = []
        atexit.register(shutil.rmtree, self.katalog, True)

    def wlasny_pytest(self, config: pytest.Config) -> set[str]:
        fabryka = getattr(config, "_tmp_path_factory", None)
        baza = getattr(fabryka, "_basetemp", None)
        if baza is None:
            return set()
        try:
            rel = Path(baza).resolve().relative_to(self.katalog)
        except ValueError:
            return set()
        return {rel.parts[0]} if rel.parts else set()

    def wpisy(self, config: pytest.Config) -> set[str]:
        if not self.katalog.exists():
            return set()
        pomin = self.wlasny_pytest(config)
        return {p.name for p in self.katalog.iterdir() if p.name not in pomin}

    def posprzataj(self) -> None:
        for klucz, wartosc in self.stare_env.items():
            if wartosc is None:
                os.environ.pop(klucz, None)
            else:
                os.environ[klucz] = wartosc
        tempfile.tempdir = self.stary_tempdir
        shutil.rmtree(self.katalog, ignore_errors=True)


def pytest_configure(config: pytest.Config) -> None:
    config._straznik_tmp = _StraznikTmp()
    # Kopia samego conftest.py (test_straznik_tmp.py) działa bez strażnika portu.
    if Path(__file__).with_name("straznik_portu.py").is_file():
        from straznik_portu import StraznikPortu

        config.pluginmanager.register(StraznikPortu())


def pytest_collection_finish(session: pytest.Session) -> None:
    straznik: _StraznikTmp | None = getattr(session.config, "_straznik_tmp", None)
    if straznik is None:
        return
    for nazwa in sorted(straznik.wpisy(session.config)):
        straznik.pochodzenie.setdefault(nazwa, "<import / zbieranie testów>")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None):
    straznik: _StraznikTmp | None = getattr(item.config, "_straznik_tmp", None)
    if straznik is None:
        yield
        return
    przed = straznik.wpisy(item.config)
    yield
    po = straznik.wpisy(item.config)
    for nazwa in przed - po:
        straznik.pochodzenie.pop(nazwa, None)
    for nazwa in sorted(po - przed):
        straznik.pochodzenie.setdefault(nazwa, item.nodeid)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    straznik: _StraznikTmp | None = getattr(session.config, "_straznik_tmp", None)
    if straznik is None or exitstatus == pytest.ExitCode.INTERRUPTED:
        return
    pozostale = sorted(straznik.wpisy(session.config))
    if not pozostale:
        return
    straznik.pozostale = [
        (straznik.pochodzenie.get(nazwa, "<poza testem>"), nazwa) for nazwa in pozostale
    ]
    if session.exitstatus == pytest.ExitCode.OK:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(
    terminalreporter, exitstatus: int, config: pytest.Config
) -> None:
    straznik: _StraznikTmp | None = getattr(config, "_straznik_tmp", None)
    if straznik is None or not straznik.pozostale:
        return
    terminalreporter.write_sep(
        "=", "STRAŻNIK TMPDIR: testy zostawiły pliki tymczasowe", red=True
    )
    wg_testu: dict[str, list[str]] = defaultdict(list)
    for zrodlo, nazwa in straznik.pozostale:
        wg_testu[zrodlo].append(nazwa)
    for zrodlo, nazwy in wg_testu.items():
        terminalreporter.write_line(f"  {zrodlo}: {', '.join(nazwy)}", red=True)


def pytest_unconfigure(config: pytest.Config) -> None:
    straznik: _StraznikTmp | None = getattr(config, "_straznik_tmp", None)
    if straznik is not None:
        straznik.posprzataj()


@pytest.fixture(autouse=True)
def bez_terminu_limitu_konta(monkeypatch: pytest.MonkeyPatch):
    """Termin limitu konta modelu z jednego testu nie blokuje wywołań w następnych (pamięć procesu i `CV_MATCH_STAN_DB`)."""
    monkeypatch.delenv("CV_MATCH_STAN_DB", raising=False)
    limit = sys.modules.get("automat.limit_konta")
    if limit is not None:
        limit.wyczysc_pamiec()
    yield
    limit = sys.modules.get("automat.limit_konta")
    if limit is not None:
        limit.wyczysc_pamiec()
