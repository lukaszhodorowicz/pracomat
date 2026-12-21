"""Start procesu Chrome (faza 1): polecenie z flagami, środowisko, czekanie na port z DevToolsActivePort.

Odpowiada za to, co dzieje się przed pierwszą komendą CDP; sterowanie kartą jest w `chrome.py`.
Każda porażka startu (za mało pamięci, profil zajęty, Chrome padł, brak portu w limicie) to `BladChrome`.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from pathlib import Path

from automat import bezpiecznik
from automat.przegladarka import BladPrzegladarki

LIMIT_TMPDIR_CHROME = 55  # sun_path (Linux 108 / macOS 104) minus /.org.chromium.Chromium.XXXXXX/SingletonSocket (46 B)

DOMYSLNE = {
    "limit_startu_s": 30,
    "min_wolna_pamiec_mb": 0,
    "bez_piaskownicy": False,
    "adres_sprawdzenia_adresu": "https://ifconfig.me/ip",
}


class BladChrome(BladPrzegladarki):
    """Chrome nie wystartował, nie odpowiedział albo strona rzuciła wyjątek."""


def odcisk(plik: Path):
    """(treść, czas zmiany) pliku DevToolsActivePort albo None; poznajemy po nim, że Chrome zapisał go na nowo."""
    try:
        return (
            plik.read_text(encoding="utf-8", errors="replace"),
            plik.stat().st_mtime_ns,
        )
    except OSError:
        return None


def port_z_pliku(tekst: str) -> int | None:
    """Numer portu z pierwszej pełnej linii `DevToolsActivePort` albo None (plik pusty lub w trakcie zapisu)."""
    if "\n" not in tekst:
        return None
    pierwsza = tekst.split("\n", 1)[0].strip()
    if not (pierwsza.isascii() and pierwsza.isdigit()):
        return None
    port = int(pierwsza)
    return port if 1 <= port <= 65535 else None


def ogon_logu(plik: Path) -> str:
    """Ostatnie znaki dziennika Chrome (powód, gdy proces padł od razu)."""
    try:
        return plik.read_text(encoding="utf-8", errors="replace")[-300:].strip()
    except OSError:
        return ""


def zabij(proces) -> None:
    """Kończy proces Chrome: najpierw łagodnie (SIGTERM), po 5 s siłą."""
    if proces.poll() is not None:
        return
    proces.terminate()
    try:
        proces.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proces.kill()
        proces.wait(timeout=5)


def polecenie(u: dict, profil: Path) -> list:
    """Wiersz poleceń Chrome: własny profil, port wybrany przez system, flagi z ustawień."""
    p = [
        str(Path(u["program"]).expanduser()),
        f"--user-data-dir={profil}",
        "--remote-debugging-port=0",
        "--disable-blink-features=AutomationControlled",  # bez tego navigator.webdriver = true (pomiar 08.11)
        "--no-first-run",
        "--disable-gpu",
    ]
    if u["bez_piaskownicy"] is True:
        # Root w Linuksie nie uruchomi Chrome z piaskownicą. Bez niej strona ogłoszenia (obca) działa z uprawnieniami
        # procesu: włączaj tylko na maszynie bez ważnych danych albo uruchom automat jako zwykły użytkownik.
        p.append("--no-sandbox")
    if u.get("proxy"):
        p.append(f"--proxy-server={u['proxy']}")
    return [*p, "about:blank"]


def baza_tmp_chrome(
    baza: str | None = None, limit: int = LIMIT_TMPDIR_CHROME, zapas: int = 16
) -> str:
    """Katalog bazowy na katalog tymczasowy Chrome/Chromium: mieści ścieżkę SingletonSocket w limicie POSIX."""
    kandydat = os.path.normpath(baza if baza is not None else tempfile.gettempdir())
    if os.name == "posix" and len(kandydat.encode("utf-8")) + zapas > limit and os.path.isdir("/tmp"):
        return "/tmp"
    return kandydat


def bezpieczne_env_chrome(
    env: dict[str, str], limit: int = LIMIT_TMPDIR_CHROME
) -> dict[str, str]:
    """Zwraca kopię env z krótkim TMPDIR/TMP/TEMP na POSIX, gdy ścieżka przekracza limit gniazda Chrome."""
    wynik = dict(env)
    if os.name != "posix" or not os.path.isdir("/tmp"):
        return wynik
    for klucz in ("TMPDIR", "TMP", "TEMP"):
        wartosc = wynik.get(klucz)
        if wartosc and len(wartosc.encode("utf-8")) > limit:
            wynik[klucz] = "/tmp"
    return wynik


def uruchom_proces(ustawienia: dict, start, srodowisko, pamiec) -> tuple:
    """(proces, plik portu, dziennik, odcisk portu sprzed startu, ustawienia z domyślnymi); bezpiecznik pamięci najpierw."""
    u = {**DOMYSLNE, **ustawienia}
    if not u.get("program") or not u.get("profil"):
        raise BladChrome("[przegladarka] dla chrome wymaga pól program i profil")
    prog = int(u["min_wolna_pamiec_mb"])
    mb = bezpiecznik.wolna_pamiec_mb() if pamiec is None else pamiec
    if prog > 0 and mb is not None and mb < prog:
        raise BladChrome(f"bezpiecznik: za mało pamięci ({mb} MB < {prog} MB)")
    profil = Path(u["profil"]).expanduser()
    profil.mkdir(parents=True, exist_ok=True)
    plik_portu, dziennik = profil / "DevToolsActivePort", profil / "chrome.log"
    przed = odcisk(plik_portu)
    env = bezpieczne_env_chrome(dict(os.environ if srodowisko is None else srodowisko))
    if u.get("ekran"):
        env["DISPLAY"] = str(u["ekran"])
    with open(dziennik, "ab") as log:
        proces = start(polecenie(u, profil), env=env, stdout=log, stderr=log)
    return proces, plik_portu, dziennik, przed, u


def czekaj_na_chrome(
    proces, plik_portu: Path, dziennik: Path, przed, limit: int, spij, polacz
):
    """Czeka na nowy DevToolsActivePort; `polacz(port)` zwraca gotowy sterownik albo None (Chrome jeszcze nie odpowiada)."""
    koniec = time.monotonic() + limit
    try:
        while time.monotonic() < koniec:
            kod, teraz = proces.poll(), odcisk(plik_portu)
            if kod is not None:
                if kod == 0 and teraz == przed:
                    raise BladChrome(
                        "profil zajęty przez inny Chrome: zamknij go albo wskaż inny profil"
                    )
                ogon = ogon_logu(dziennik)
                rada = (
                    " (jako root ustaw [przegladarka] bez_piaskownicy = true, ryzyko w komentarzu wzoru)"
                    if "no-sandbox" in ogon
                    else ""
                )
                raise BladChrome(f"Chrome zakończył się kodem {kod}{rada}: {ogon[-160:]}")
            if teraz and teraz != przed:
                port = port_z_pliku(teraz[0])
                if port is not None:
                    gotowy = polacz(port)
                    if gotowy is not None:
                        return gotowy
            spij(0.2)
    except BaseException:
        zabij(proces)
        raise
    zabij(proces)
    raise BladChrome(
        f"Chrome nie wystartował w {limit} s: {ogon_logu(dziennik)[-160:]}"
    )
