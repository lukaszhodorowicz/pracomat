"""Wyrównuje ułożone koszyki z bazą faktów przed oceną wymogów i liczy podgląd --na-sucho."""

from __future__ import annotations

import fcntl
import re
from pathlib import Path

from automat import baza_czytaj, baza_koszyki, baza_koszyki_katalog, baza_koszyki_nowe as nowe
from odsiew import ocena_uruchom_ponowne as ponowne_mod

_RX_POSTEP = re.compile(r"^(\d+)\s+z\s+(\d+)$")
_WERSJA_PO_DOPISANIU = "\x00po-dopisaniu"


def koszyki_gotowe(dane: Path) -> bool:
    """Czy w katalogu `dane` istnieją zatwierdzone, ułożone koszyki oraz baza faktów gotowe do wyrównania."""
    dane = Path(dane).expanduser()
    cel = dane / "koszyki"
    if not (dane / baza_czytaj.BAZA).is_dir():
        return False
    katalog_plik = cel / "katalog.json"
    if not katalog_plik.is_file():
        return False
    try:
        kat = baza_koszyki.odczytaj(katalog_plik)
    except (OSError, ValueError):
        return False
    if not baza_koszyki_katalog.zatwierdzony(kat):
        return False
    ma_pliki = (cel / "koszyki.json").is_file() and (cel / "zdania.json").is_file()
    if not ma_pliki and baza_koszyki.transakcja_synchronizacji(cel) is None:
        return False
    stan_plik = cel / "stan.json"
    if not stan_plik.is_file():
        return True
    try:
        stan = baza_koszyki.odczytaj(stan_plik)
    except (OSError, ValueError):
        return False
    status = str(stan.get("stan") or "")
    krok = str(stan.get("krok") or "")
    if status in ("gotowe", "w toku"):
        return True
    return status in ("błąd", "zatrzymane") and krok.startswith(nowe.KROK)


def czekaj_na_blokade(cel: Path) -> None:
    """Czeka bez limitu czasu na zwolnienie blokady plikowej koszyków przez inny proces."""
    cel.mkdir(parents=True, exist_ok=True)
    with (cel / ".bieg.lock").open("a") as plik:
        fcntl.flock(plik, fcntl.LOCK_EX)


def _komunikat_bledu(powod) -> str:
    tekst = " ".join(str(powod or "").split()).strip()
    if not tekst and isinstance(powod, BaseException):
        tekst = type(powod).__name__
    tekst = tekst.rstrip(".")
    return f"Nowe zdania nie trafiły do koszyków: {tekst}." if tekst else "Nowe zdania nie trafiły do koszyków."


def _liczba_zapisanych(stan: dict | None) -> int | None:
    if not isinstance(stan, dict) or not str(stan.get("krok") or "").startswith(nowe.KROK):
        return None
    m = _RX_POSTEP.match(str(stan.get("postep") or "").strip())
    return int(m.group(1)) if m else None


def _policz_dopisane(dane: Path, nowe_przed: int, stan_po: dict | None) -> int:
    z_postepu = _liczba_zapisanych(stan_po)
    if z_postepu is not None:
        return z_postepu
    try:
        nowe_po = len(nowe.roznice(dane)["nowe"])
        return max(0, nowe_przed - nowe_po)
    except Exception:  # noqa: BLE001 — awaryjny odczyt licznika ze stan.json
        return _liczba_zapisanych(baza_koszyki.stan(dane)) or 0


def _stan_po_oczekiwaniu(dane: Path) -> dict:
    try:
        zmiany = nowe.roznice(dane)
    except Exception as exc:  # noqa: BLE001 — błąd odczytu nie zatrzymuje oceny
        return {"dopisane_zdania": 0, "blad_koszykow": _komunikat_bledu(exc)}
    if not any(zmiany.values()):
        return {"dopisane_zdania": 0, "blad_koszykow": ""}
    stan = baza_koszyki.stan(dane)
    if stan.get("stan") in ("błąd", "zatrzymane"):
        return {
            "dopisane_zdania": 0,
            "blad_koszykow": _komunikat_bledu(stan.get("blad") or "przerwano dopisywanie"),
        }
    return {"dopisane_zdania": 0, "blad_koszykow": ""}


def wyrownaj(kon, dane: Path, *, brama=None) -> dict:
    """Synchronicznie dopisuje nowe zdania z bazy do koszyków; przy błędzie zwraca komunikat bez przerywania oceny."""
    dane = Path(dane).expanduser()
    if not koszyki_gotowe(dane):
        return {"dopisane_zdania": 0, "blad_koszykow": ""}
    cel = dane / "koszyki"
    try:
        zmiany = nowe.roznice(dane)
    except Exception as exc:  # noqa: BLE001 — błąd odczytu bazy nie zatrzymuje oceny
        return {"dopisane_zdania": 0, "blad_koszykow": _komunikat_bledu(exc)}
    if not any(zmiany.values()):
        return {"dopisane_zdania": 0, "blad_koszykow": ""}

    nowe_przed = len(zmiany["nowe"])
    try:
        stan_po = nowe.synchronizuj(kon, dane, brama=brama)
    except baza_koszyki.BiegJuzTrwa:
        czekaj_na_blokade(cel)
        return _stan_po_oczekiwaniu(dane)
    except Exception as exc:  # noqa: BLE001 — błąd dopisywania nie zatrzymuje oceny
        return {
            "dopisane_zdania": _policz_dopisane(dane, nowe_przed, None),
            "blad_koszykow": _komunikat_bledu(exc),
        }
    return {"dopisane_zdania": _policz_dopisane(dane, nowe_przed, stan_po), "blad_koszykow": ""}


def pola_wyniku(sync: dict) -> dict:
    """Wybiera niepuste pola synchronizacji do wyniku kroku (zero nie jest pokazywane)."""
    pola: dict = {}
    if sync.get("dopisane_zdania"):
        pola["dopisane_zdania"] = sync["dopisane_zdania"]
    if sync.get("blad_koszykow"):
        pola["blad_koszykow"] = sync["blad_koszykow"]
    return pola


def podglad_na_sucho(
    dane: Path,
    wiersze: dict,
    kon,
    *,
    wskazane: dict | None = None,
    limit: int = 0,
    bez_drugiego: bool = False,
    liczba_celow: int = 0,
) -> tuple[int, int]:
    """Liczy (zdania do dopisania, oferty do drugiego sprawdzenia po dopisaniu) bez zapisu i bez modelu."""
    dane = Path(dane).expanduser()
    cel = dane / "koszyki"
    zdania_do_dopisania = 0
    ma_roznice = False
    if koszyki_gotowe(dane):
        zmiany = nowe.roznice(dane)
        zdania_do_dopisania = len(zmiany["nowe"])
        ma_roznice = any(zmiany.values())

    if bez_drugiego:
        return zdania_do_dopisania, 0

    wersja_docelowa: str | None = _WERSJA_PO_DOPISANIU if ma_roznice else None
    if wersja_docelowa is None:
        try:
            _, wynik = baza_koszyki.migawka(cel)
            wersja_docelowa = str(wynik.get("skrot_zdan") or "")
        except (OSError, ValueError, KeyError):
            return zdania_do_dopisania, 0

    ponowne = ponowne_mod.do_ponowienia(wiersze, wersja_docelowa, kon, wskazane=wskazane)
    if limit:
        ponowne = ponowne[: max(0, limit - liczba_celow)]
    return zdania_do_dopisania, len(ponowne)
