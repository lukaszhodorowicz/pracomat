"""Limit konta dostawcy modelu: termin odnowienia w `stan.db`, brama przed każdym wywołaniem i zdanie dla panelu.

Termin czyta `cykl_pula_modelu.opoznienie` z komunikatu dostawcy, a `sprawdz_odmowe` zapisuje go tutaj dla pary
(dostawca, konto) z ustawień. Zmiana dostawcy albo konta (inny klucz, inne logowanie ChatGPT) znosi termin bez osobnego
kroku, bo zapis dotyczy tylko tej pary. Do terminu żadna ścieżka nie woła tego dostawcy: brama `przed_wywolaniem`
odczekuje termin krótszy niż horyzont (60 s poza cyklem, do następnego budzenia w cyklu), a dłuższy kończy wywołanie
wyjątkiem `CzekaNaLimit` (to `BladModelu`, więc wołający traktują go jak niedostępny model). Krok cyklu, który dostał
taką odmowę, zapisuje stan „czeka na limit” (`wynik_kroku`), a oferty czekają na następny cykl po terminie.
Ścieżka bazy idzie zmienną `CV_MATCH_STAN_DB` (`ustaw_baze`), więc podprocesy cyklu i potoku widzą ten sam termin.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import sqlite3
import threading
import time
from contextvars import ContextVar
from pathlib import Path

from automat import konfiguracja  # noqa: F401 — dodaje katalog bramy modelu (vps) do ścieżki importu
from model_api import BladModelu, CzekaNaLimit  # noqa: E402

ZMIENNA = "CV_MATCH_STAN_DB"
STATUS = "czeka_na_limit"
POWOD = "Oferta czeka na wznowienie po limicie konta modelu."
ZNACZNIK = "(limit konta)"
CZEKAJ_POZA_CYKLEM_S = 60.0  # odstęp z dzisiejszego zachowania przy nieczytelnym terminie
BEZ_LIMITU_KONTA = ("ollama",)  # model na tym komputerze nie ma konta z limitem
SCHEMAT = (
    "CREATE TABLE IF NOT EXISTS limit_konta (dostawca TEXT NOT NULL, konto TEXT NOT NULL, "
    "termin REAL NOT NULL, zapisano REAL NOT NULL, PRIMARY KEY (dostawca, konto))"
)
NAZWY = {"chatgpt": "ChatGPT", "claude-cli": "Claude", "api": "Claude", "openai": "OpenAI"}

zegar = time.time  # testy podmieniają zegar tego modułu
spij = time.sleep
_pamiec: dict[tuple[str, str, str], float] = {}
_zamek = threading.Lock()
_czekanie: ContextVar = ContextVar("czekanie_limitu", default=(CZEKAJ_POZA_CYKLEM_S, lambda: False))
_odmowy: ContextVar = ContextVar("odmowy_kroku", default=None)


def ustaw_baze(zrodlo) -> None:
    """Wskazuje `stan.db` (ścieżka albo konfiguracja automatu) temu procesowi i jego podprocesom."""
    sciezka = zrodlo if isinstance(zrodlo, (str, Path)) else zrodlo["sciezki.stan_db"]
    os.environ[ZMIENNA] = str(Path(sciezka).expanduser())


def baza() -> Path | None:
    s = os.environ.get(ZMIENNA, "").strip()
    return Path(s) if s else None


def wyczysc_pamiec() -> None:
    with _zamek:
        _pamiec.clear()


def _konto_chatgpt() -> str:
    import model_codex  # noqa: PLC0415 — model_codex importuje ten moduł

    katalog = model_codex.katalog_logowania()
    try:
        dane = json.loads((katalog / "auth.json").read_text(encoding="utf-8"))
        konto = str(((dane.get("tokens") or {}).get("account_id")) or "")
    except (OSError, ValueError, AttributeError):
        konto = ""
    return konto or str(katalog.expanduser())


def tozsamosc(dostawca: str | None = None, klucz: str | None = None) -> tuple[str, str]:
    """(dostawca, skrót konta) z ustawień bramy; skrót nie ujawnia klucza ani identyfikatora konta."""
    from model_ustawienia import USTAWIENIA  # noqa: PLC0415

    dostawca = dostawca or USTAWIENIA["dostawca"]
    if dostawca == "chatgpt":
        konto = _konto_chatgpt()
    elif dostawca in ("api", "openai"):
        konto = USTAWIENIA["klucz"] if klucz is None else klucz
    else:
        konto = os.environ.get("CLAUDE_CONFIG_DIR", "")
    return dostawca, hashlib.sha256(str(konto).encode("utf-8")).hexdigest()[:16]


def _polacz(sciezka: Path) -> sqlite3.Connection:
    db = sqlite3.connect(sciezka, timeout=10)
    db.execute(SCHEMAT)
    return db


def zapisz(sekundy: float, dostawca: str | None = None) -> float | None:
    """Zapisuje termin odnowienia limitu konta (teraz + `sekundy`); późniejszy termin wygrywa z wcześniejszym."""
    if dostawca in BEZ_LIMITU_KONTA or not sekundy or sekundy <= 0:
        return None
    d, k = tozsamosc(dostawca)
    if d in BEZ_LIMITU_KONTA:
        return None
    teraz = zegar()
    termin = teraz + float(sekundy)
    sciezka = baza()
    klucz = (str(sciezka or ""), d, k)
    with _zamek:
        termin = _pamiec[klucz] = max(termin, _pamiec.get(klucz, 0.0))
    if termin - teraz > horyzont() and (lista := _odmowy.get()) is not None:
        lista.append(termin)  # krok cyklu, w którym padła pierwsza odmowa, też czeka na limit
    if sciezka is not None:
        try:
            sciezka.parent.mkdir(parents=True, exist_ok=True)
            db = _polacz(sciezka)
            try:
                with db:
                    db.execute("DELETE FROM limit_konta WHERE termin < ?", (teraz,))
                    db.execute(
                        "INSERT INTO limit_konta (dostawca, konto, termin, zapisano) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT (dostawca, konto) DO UPDATE SET termin = MAX(termin, excluded.termin), "
                        "zapisano = excluded.zapisano",
                        (d, k, termin, teraz),
                    )
            finally:
                db.close()
        except sqlite3.Error:
            pass  # termin zostaje w pamięci procesu; następny odczyt bazy spróbuje znowu
    return termin


def termin(dostawca: str | None = None, *, sciezka: Path | str | None = None, klucz: str | None = None) -> float | None:
    """Zapisany termin odnowienia limitu bieżącego konta, gdy jeszcze nie minął; inaczej None."""
    if dostawca in BEZ_LIMITU_KONTA:
        return None
    d, k = tozsamosc(dostawca, klucz)
    if d in BEZ_LIMITU_KONTA:
        return None
    sciezka = Path(sciezka).expanduser() if sciezka else baza()
    with _zamek:
        wynik = _pamiec.get((str(sciezka or ""), d, k), 0.0)
    if sciezka is not None and sciezka.is_file():
        try:
            db = sqlite3.connect(f"file:{sciezka}?mode=ro", uri=True, timeout=10)
            try:
                wiersz = db.execute(
                    "SELECT termin FROM limit_konta WHERE dostawca = ? AND konto = ?", (d, k)
                ).fetchone()
            finally:
                db.close()
            wynik = max(wynik, float(wiersz[0])) if wiersz else wynik
        except sqlite3.Error:
            pass  # brak tabeli: limitu jeszcze nie było
    return wynik if wynik > zegar() else None


def nazwa(dostawca: str | None) -> str:
    return NAZWY.get(dostawca or "", "Model")


def zdanie(termin_s: float, dostawca: str | None) -> str:
    """Jedno zdanie dla panelu, np. „ChatGPT jest niedostępny do 23.12 20:25 (limit konta). Oceny i CV czekają.”"""
    chwila = datetime.datetime.fromtimestamp(termin_s)
    return f"{nazwa(dostawca)} jest niedostępny do {chwila:%d.%m %H:%M} {ZNACZNIK}. Oceny i CV czekają."


def odmowa(termin_s: float, dostawca: str | None = None) -> CzekaNaLimit:
    """Wyjątek odmowy wywołania; krok cyklu, w którym padł, zapisze stan „czeka na limit”."""
    dostawca = dostawca or tozsamosc()[0]
    lista = _odmowy.get()
    if lista is not None:
        lista.append(termin_s)
    return CzekaNaLimit(zdanie(termin_s, dostawca), termin_s, dostawca)


def czy_odmowa(blad: BaseException, dostawca: str | None = None) -> bool:
    """Błąd modelu wynikający z limitu konta: odmowa bramy albo pierwsza odpowiedź dostawcy po zapisaniu terminu."""
    return isinstance(blad, CzekaNaLimit) or (isinstance(blad, BladModelu) and termin(dostawca) is not None)


def przed_wywolaniem(dostawca: str | None = None) -> None:
    """Brama przed wywołaniem dostawcy: bez terminu nic nie robi, krótki odczekuje, dłuższy kończy `CzekaNaLimit`."""
    t = termin(dostawca)
    if t is None:
        return
    horyzont, przerwany = _czekanie.get()
    if t - zegar() > horyzont:
        raise odmowa(t, dostawca)
    while (zostalo := t - zegar()) > 0:
        if przerwany():
            raise InterruptedError("cykl przerwany")
        spij(min(1.0, zostalo))


def ustaw_czekanie(horyzont_s: float, przerwany=lambda: False):
    """Horyzont odczekiwania w bieżącym kontekście (cykl: do następnego budzenia); zwraca token do `reset_czekania`."""
    return _czekanie.set((float(horyzont_s), przerwany))


def reset_czekania(token) -> None:
    _czekanie.reset(token)


def horyzont() -> float:
    return _czekanie.get()[0]


def zacznij_krok() -> None:
    """Od tej chwili odmowy bramy w tym wątku i jego pracach liczą się do bieżącego kroku cyklu."""
    _odmowy.set([])


def wynik_kroku(status: str, kod, uwagi: str) -> tuple:
    """Krok, który dostał odmowę do wciąż ważnego terminu, kończy się stanem „czeka na limit” z terminem."""
    lista = _odmowy.get()
    if not lista and not (status == "blad" and ZNACZNIK in str(uwagi or "")):
        return status, kod, uwagi
    d = tozsamosc()[0]
    t = termin(d)
    if t is None:
        return status, kod, uwagi
    opis = f"{zdanie(t, d)} Oferty weźmie następny cykl po terminie."
    tekst = str(uwagi or "").strip()
    return STATUS, 0, f"{opis} {tekst}" if tekst and ZNACZNIK not in tekst else opis
