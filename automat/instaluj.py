"""Pierwsza instalacja jednym poleceniem: wzory do `config/`, losowe tokeny, ścieżki, pusty magazyn, start strony i adres kreatora.

Użycie: python3 -m automat.instaluj [--katalog-config DIR] [--port N] [--bez-serwera] [--bez-przegladarki] [--bez-modelu]
Model lokalny (llama.cpp i plik modelu) instaluje się w tle przez `automat.model_lokalny`; postęp pokazuje powitanie kreatora.
Istniejących plików nie nadpisuje (powtórne uruchomienie tylko pokazuje adres i w razie potrzeby uruchamia stronę).
Dalej prowadzi kreator w przeglądarce (`/start`): dane kandydata, model AI, CV, rozmowa „Czego szukasz”, narzędzia, rytm, próba na sucho.
"""

from __future__ import annotations

import argparse
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

if __package__ in (None, ""):  # uruchomienie jako skrypt
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from automat import konfiguracja, model_lokalny
from automat import ustawienia_zapis as uz
from automat.magazyn_sqlite import MagazynSqlite

REPO = Path(__file__).resolve().parents[1]
WZORY = REPO / "config" / "przyklad"
PLIKI = (
    "automat.toml",
    "czujka.toml",
    "odsiew.toml",
    "modele.toml",
    "systemy.toml",
)  # kandydat.toml zakłada kreator
PORT_START = 8898
KATALOG_DANYCH = "moje"  # podkatalog `dane/` na bazę faktów i bazowe CV; stały, bo uruchomiona strona nie przeładowuje ścieżek
LIMIT_STARTU_S = 20
LIMIT_STARTU_MAKS_S = 90


def wolny_port(od: int = PORT_START) -> int:
    """Pierwszy wolny port na 127.0.0.1 od `od` (8898 może zajmować inny panel)."""
    for p in range(od, od + 100):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise OSError("brak wolnego portu w zakresie 100 kolejnych")


def _sciezki(katalog: Path) -> dict:
    """Ścieżki instalacji: domyślny katalog config/ leży w repozytorium, inny (np. próba) ma wszystko obok siebie."""
    baza = katalog.resolve().parent
    domyslny = baza == REPO
    dane = baza / "dane" / KATALOG_DANYCH
    return {
        "dane": dane,
        "dane_txt": f"dane/{KATALOG_DANYCH}" if domyslny else str(dane),
        "wyniki": (baza.parent if domyslny else baza) / "wyniki",
        "kandydat": katalog.resolve() / "kandydat.toml",
    }


def zaloz_pliki(katalog: Path, port: int) -> list:
    """Kopiuje brakujące wzory do `katalog` z tokenami i ścieżkami; zwraca nazwy założonych plików."""
    sc, zalozone = _sciezki(katalog), []
    katalog.mkdir(parents=True, exist_ok=True)
    zmiany = {
        "automat.toml": {
            ("strona", "token"): secrets.token_urlsafe(24),
            ("strona", "port"): port,
            ("wysylka", "api_token"): secrets.token_urlsafe(24),
            ("sciezki", "wyniki"): str(sc["wyniki"]),
            ("sciezki", "stan_db"): "~/.local/state/cv-automat/stan.db",
            ("sciezki", "kandydat"): str(sc["kandydat"]),
            ("sciezki", "dane"): sc["dane_txt"],
        },
        "odsiew.toml": {
            ("sciezki", "dane"): str(sc["dane"]),
            ("narzedzia_bez_odrzutu",): [],  # wzór ma listę autora; swoją kandydat wpisuje w kroku 4 kreatora
        },
    }
    for nazwa in PLIKI:
        cel = katalog / nazwa
        if cel.exists():
            continue
        tekst = (WZORY / nazwa).read_text(encoding="utf-8")
        if nazwa in zmiany:
            tekst = uz.zloz(tekst, zmiany[nazwa])
        fd = os.open(cel, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(tekst)
        zalozone.append(nazwa)
    return zalozone


def zaloz_magazyn(kon) -> bool:
    """Pusty magazyn ofert SQLite (to samo co `bin/utworz-magazyn.py`); True = założony teraz."""
    m = MagazynSqlite(kon)
    istnial = Path(m.plik).expanduser().is_file()
    m._db(utworz=True)
    m.zamknij()
    return not istnial


def adres(kon, sciezka: str = "start") -> str:
    return f"http://127.0.0.1:{kon['strona.port']}/{kon['strona.token']}/{sciezka}"


def _odpowiada(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError):
        return False


def uruchom_strone(plik: Path, kon) -> bool:
    """Uruchamia stronę w tle (jeśli jeszcze nie działa) i czeka, aż `/start` odpowie 200."""
    url = adres(kon)
    if _odpowiada(url):
        return True
    log = Path(kon["sciezki.stan_db"]).expanduser().parent / "strona.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as wyjscie:
        proc = subprocess.Popen(
            [sys.executable, "-m", "automat.uruchom", "serwuj", "--config", str(plik)],
            cwd=REPO,
            stdin=subprocess.DEVNULL,
            stdout=wyjscie,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    teraz = time.monotonic()
    koniec_maks = teraz + LIMIT_STARTU_MAKS_S
    while True:
        if _odpowiada(url):
            return True
        if proc.poll() is not None:
            return False
        if time.monotonic() >= koniec_maks:
            return False
        time.sleep(0.4)


def zacznij_instalacje_modelu(katalog: Path, w_tle=None, stan=None) -> str:
    """Startuje w tle pobieranie i uruchomienie modelu lokalnego, chyba że już działa albo właśnie się instaluje."""
    plik = katalog / "modele.toml"
    s = (stan or model_lokalny.stan)(plik)
    if s.kod == "dziala" or s.trwa or not s.obslugiwany:
        return f"{s.tekst}{'. ' + s.opis if s.opis else ''}"
    try:
        (w_tle or model_lokalny.uruchom_w_tle)("zainstaluj", plik)
    except OSError as e:
        return f"Model lokalny: instalacja nie ruszyła ({e}). Uruchom: python3 -m automat.model_lokalny zainstaluj"
    return "Model lokalny: instaluję w tle (ok. 3,6 GB). Postęp pokazuje powitanie kreatora i Ustawienia → Agent AI."


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--katalog-config",
        default=str(REPO / "config"),
        help="gdzie leżą pliki konfiguracji (domyślnie config/ w repozytorium)",
    )
    ap.add_argument(
        "--port", type=int, help="port strony (domyślnie pierwszy wolny od 8898)"
    )
    ap.add_argument(
        "--bez-serwera",
        action="store_true",
        help="tylko pliki i magazyn, bez uruchamiania strony",
    )
    ap.add_argument(
        "--bez-przegladarki", action="store_true", help="nie otwieraj przeglądarki"
    )
    ap.add_argument(
        "--bez-modelu", action="store_true", help="nie instaluj modelu lokalnego (zrobisz to potem przyciskiem w panelu)"
    )
    a = ap.parse_args(argv)
    katalog = Path(a.katalog_config).expanduser()
    try:
        zalozone = zaloz_pliki(katalog, a.port if a.port is not None else wolny_port())
        plik = katalog / "automat.toml"
        kon = konfiguracja.wczytaj(str(plik))
    except (OSError, konfiguracja.BladKonfiguracji, uz.BladZapisu) as e:
        print(f"BŁĄD INSTALACJI: {e}", file=sys.stderr)
        return 2
    for p in (_sciezki(katalog)["dane"], Path(kon["sciezki.wyniki"]).expanduser()):
        p.mkdir(parents=True, exist_ok=True)
    print(
        f"pliki konfiguracji w {katalog.resolve()}: "
        + (
            f"założone {', '.join(zalozone)}"
            if zalozone
            else "już były, nic nie zmieniam"
        )
    )
    print("magazyn ofert: " + ("założony" if zaloz_magazyn(kon) else "już istnieje"))
    url = adres(kon)
    if a.bez_serwera:
        print(f"Adres kreatora (po uruchomieniu strony): {url}")
        return 0
    if not uruchom_strone(plik, kon):
        sciezka_logu = Path(kon["sciezki.stan_db"]).expanduser().parent / "strona.log"
        print(
            f"BŁĄD: strona nie odpowiedziała w {LIMIT_STARTU_MAKS_S} s "
            f"(panel może się jeszcze uruchamiać przy wolnym dysku — sprawdź adres {url} za chwilę "
            f"oraz log: {sciezka_logu})",
            file=sys.stderr,
        )
        return 1
    print(f"Strona działa. Otwórz kreator: {url}")
    if not a.bez_modelu:
        print(zacznij_instalacje_modelu(katalog))
    if not a.bez_przegladarki:
        webbrowser.open(url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
