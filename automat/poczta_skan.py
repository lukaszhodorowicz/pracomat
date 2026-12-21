"""Lokalne odświeżenie migawki poczty i skan potwierdzeń wysyłki oraz odpowiedzi firm po stronie Maca.

Działa bez dostępu serwera do IMAP: `automat.wysylka_mac` uruchamia polecenie odświeżania migawki
z sekcji `[sprawdzanie_poczty]` w `wysylka-mac.toml`, czyta lokalny plik `dump.jsonl`, szuka
potwierdzeń wysyłki i odpowiedzi firm (`rozmowa` / `odmowa`), a na końcu odsyła do panelu wynik
oraz czas udanego sprawdzenia — także gdy nie pojawiły się żadne nowe wiadomości.
"""

from __future__ import annotations

import datetime
import json
import os
import shlex
import subprocess
from pathlib import Path

from automat import stan as st
from automat.klient_serwera import BladSerwera
from automat.poczta_klasyfikacja import data_maila, klasyfikuj_odpowiedz, pasuje_potwierdzenie

ZMIENNA_MIGAWKI = "CV_MATCH_MIGAWKA_POCZTY"


def _sekcja(kon) -> dict:
    return dict((kon.dane.get("sprawdzanie_poczty") or {}))


def polecenie_migawki(kon) -> list[str]:
    """Rozbite polecenie odświeżania migawki z `wysylka-mac.toml` albo pusta lista."""
    surowe = _sekcja(kon).get("polecenie_migawki")
    if isinstance(surowe, list):
        argv = [str(x).strip() for x in surowe if str(x).strip()]
    elif isinstance(surowe, str) and surowe.strip():
        argv = shlex.split(surowe.strip())
    else:
        return []
    if argv:
        argv[0] = str(Path(argv[0]).expanduser())
    return argv


def sciezka_migawki(kon) -> Path | None:
    """Ścieżka do `dump.jsonl` z `wysylka-mac.toml` albo zmiennej `CV_MATCH_MIGAWKA_POCZTY`."""
    surowa = str(_sekcja(kon).get("migawka") or os.environ.get(ZMIENNA_MIGAWKI) or "").strip()
    return Path(surowa).expanduser() if surowa else None


def czy_ustawione(kon) -> tuple[bool, str]:
    """Czy Mac ma ustawione polecenie odświeżania migawki i ścieżkę pliku `dump.jsonl`."""
    if not polecenie_migawki(kon):
        return (
            False,
            "Mac nie ma ustawionego sprawdzania poczty (brak sprawdzanie_poczty.polecenie_migawki w wysylka-mac.toml).",
        )
    if sciezka_migawki(kon) is None:
        return (
            False,
            "Mac nie ma ustawionej ścieżki migawki poczty (sprawdzanie_poczty.migawka albo CV_MATCH_MIGAWKA_POCZTY).",
        )
    return True, ""


def odswiez_migawke(kon, *, uruchom=subprocess.run) -> tuple[bool, str]:
    """Uruchamia skonfigurowane lokalnie polecenie odświeżające migawkę poczty."""
    argv = polecenie_migawki(kon)
    migawka = sciezka_migawki(kon)
    if not argv or migawka is None:
        return False, czy_ustawione(kon)[1]
    limit_s = int(_sekcja(kon).get("limit_s") or 120)
    try:
        wyn = uruchom(argv, capture_output=True, text=True, check=False, timeout=limit_s)
    except subprocess.TimeoutExpired:
        return False, f"odświeżanie migawki przekroczyło limit czasu ({limit_s} s)"
    except OSError as e:
        return False, f"nie udało się uruchomić polecenia migawki: {e}"
    if wyn.returncode != 0:
        szczegol = " ".join((wyn.stderr or wyn.stdout or "").split())[:180]
        return False, f"polecenie migawki zakończyło się kodem {wyn.returncode}" + (f": {szczegol}" if szczegol else "")
    if not migawka.is_file():
        return False, f"po odświeżeniu brak pliku migawki: {migawka.name}"
    return True, ""


def wczytaj_maile(sciezka: Path) -> list[dict]:
    """Czyta rekordy JSONL z pliku migawki; błędne linie pomija."""
    if not sciezka.is_file():
        return []
    maile = []
    for linia in sciezka.read_text(encoding="utf-8", errors="replace").splitlines():
        if not linia.strip():
            continue
        try:
            r = json.loads(linia)
        except ValueError:
            continue
        if isinstance(r, dict):
            maile.append(r)
    return maile


def _domeny_systemu(kon, nazwa_systemu: str) -> tuple[str, ...]:
    systemy = getattr(kon, "systemy", None) or {}
    sys_obj = systemy.get(nazwa_systemu or "")
    return tuple(sys_obj.domeny) if sys_obj else ()


def _posortowane_maile(maile: list[dict]) -> list[tuple[datetime.datetime, dict]]:
    pary = [(dt, m) for m in maile if (dt := data_maila(m)) is not None]
    pary.sort(key=lambda x: x[0])
    return pary


def _odeslij_wynik(klient, log, zlecenie_id: int | None, wynik: str, **kw) -> bool:
    """Wysyła wynik sprawdzenia poczty do panelu; błędy sieci i 409 loguje zamiast przerywać bieg Maca."""
    try:
        klient.wynik_poczty(zlecenie_id, wynik, **kw)
        return True
    except BladSerwera as e:
        if e.kod == 409:
            log(f"sprawdzenie poczty: zlecenie {zlecenie_id} było już zamknięte na serwerze")
        else:
            log(f"sprawdzenie poczty: nie udało się odesłać wyniku ({e})")
        return False


def skanuj_i_wyslij(kon, klient, log, zlecenie_id: int | None = None, *, uruchom=subprocess.run) -> dict:
    """Odświeża migawkę, skanuje potwierdzenia i odpowiedzi firm, odsyła wynik i czas sprawdzenia do panelu."""
    kto = str(kon.dane.get("kto") or "mac")
    ustawione, powod = czy_ustawione(kon)
    if not ustawione:
        if zlecenie_id is not None:
            _odeslij_wynik(klient, log, zlecenie_id, "nieustawione", komunikat=powod, kto=kto)
        return {"wynik": "nieustawione", "komunikat": powod}

    ok_odsw, blad = odswiez_migawke(kon, uruchom=uruchom)
    if not ok_odsw:
        _odeslij_wynik(klient, log, zlecenie_id, "blad", komunikat=blad, kto=kto)
        log(f"sprawdzenie poczty: błąd odświeżania migawki ({blad})")
        return {"wynik": "blad", "komunikat": blad}

    try:
        maile = _posortowane_maile(wczytaj_maile(sciezka_migawki(kon)))
        dane = klient.do_sprawdzenia_poczty()
        do_potw = dane.get("do_potwierdzenia", [])
        wyslane = dane.get("wyslane", [])

        ile_potw = 0
        for w in do_potw:
            domeny = _domeny_systemu(kon, w.get("system") or "")
            for _dt, m in maile:
                if not pasuje_potwierdzenie(m, w, domeny):
                    continue
                cytat = f"{m.get('date', '')} | {m.get('from', '')} | {m.get('subject', '')}"[:400]
                try:
                    klient.potwierdzenie(int(w["tab"]), int(w["wiersz"]), cytat)
                    ile_potw += 1
                except BladSerwera as e:
                    if e.kod != 409:
                        log(f"potwierdzenie {w['tab']}/{w['wiersz']}: {e}")
                break

        ile_odp = 0
        for app in wyslane:
            if app.get("zrodlo_odpowiedzi") == "recznie":
                continue
            domeny = _domeny_systemu(kon, app.get("system") or "")
            wykryty, data_wykrycia = None, ""
            for dt, m in maile:
                klasa = klasyfikuj_odpowiedz(m, app, domeny)
                if klasa:
                    wykryty = klasa
                    data_wykrycia = dt.isoformat(timespec="seconds")
            if wykryty and wykryty != app.get("stan_odpowiedzi"):
                try:
                    odp = klient.odpowiedz_wyslanej(int(app["tab"]), int(app["wiersz"]), wykryty, data=data_wykrycia)
                    if odp.get("zapisano"):
                        ile_odp += 1
                except BladSerwera as e:
                    if e.kod != 409:
                        log(f"odpowiedź {app['tab']}/{app['wiersz']}: {e}")
    except Exception as e:
        blad_skanu = str(e).strip() or type(e).__name__
        _odeslij_wynik(klient, log, zlecenie_id, "blad", komunikat=blad_skanu, kto=kto)
        log(f"sprawdzenie poczty: błąd skanu ({blad_skanu})")
        return {"wynik": "blad", "komunikat": blad_skanu}

    sprawdzono_o = st.teraz()
    if not _odeslij_wynik(
        klient,
        log,
        zlecenie_id,
        "ok",
        sprawdzono_o=sprawdzono_o,
        potwierdzenia=ile_potw,
        odpowiedzi=ile_odp,
        kto=kto,
    ):
        return {"wynik": "blad", "komunikat": "nie udało się odesłać wyniku sprawdzenia poczty"}
    log(f"sprawdzenie poczty: ok (potwierdzenia: {ile_potw}, odpowiedzi: {ile_odp})")
    return {"wynik": "ok", "sprawdzono_o": sprawdzono_o, "potwierdzenia": ile_potw, "odpowiedzi": ile_odp}


def obsluz_zlecenie(kon, klient, log, *, uruchom=subprocess.run) -> bool:
    """Zgłasza gotowość Maca do serwera i wykonuje oczekujące zlecenie sprawdzenia poczty, jeśli jest."""
    if not hasattr(klient, "pobierz_zlecenie_poczty"):
        return False
    kto = str(kon.dane.get("kto") or "mac")
    ustawione, powod = czy_ustawione(kon)
    try:
        zlecenie = klient.pobierz_zlecenie_poczty(kto, ustawione, powod)
    except BladSerwera as e:
        if e.kod == 404:
            return False
        raise
    if not zlecenie:
        return False
    skanuj_i_wyslij(kon, klient, log, int(zlecenie["id"]), uruchom=uruchom)
    return True
