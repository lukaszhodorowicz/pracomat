"""Harmonogram szukania ofert: dwa tryby („co X minut/godzin” i „o wybranych godzinach”), stan ostatniego startu i wyliczenie kolejnego.

Systemowy harmonogram budzi `automat.cykl` stale co 15 minut (`BUDZENIE_MIN`). Cykl na starcie wczytuje ustawienie z `[harmonogram]`
w `automat.toml`, sprawdza w `stan.db` czas ostatniego udanego startu szukania i wychodzi od razu (kod 0, bez blokady `cykl.lock`),
gdy nie nadszedł czas. Stary klucz `[harmonogram] co_minut` jest czytany bez utraty wartości jako tryb „co X minut”.
"""

from __future__ import annotations

import datetime
import re
import sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo

from automat.strona_szablon import formatuj_date

STREFA = ZoneInfo("Europe/Warsaw")
UTC = datetime.timezone.utc
BUDZENIE_MIN, MIN_MINUT, MAX_MINUT, MIN_GODZIN, MAX_GODZIN = 15, 15, 1440, 1, 24
TRYBY, JEDNOSTKI = ("co", "godziny"), ("minut", "godzin")
DOMYSLNE = {"tryb": "co", "co": 60, "jednostka": "minut", "godziny": ["12:00"]}
RX_GODZINA = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
KLUCZ_OSTATNI_START = "ostatni_start"
SCHEMAT = "CREATE TABLE IF NOT EXISTS harmonogram_stan (klucz TEXT PRIMARY KEY, wartosc TEXT NOT NULL);\n"


def teraz() -> datetime.datetime:
    """Bieżąca chwila z informacją o strefie (czas polski, Europe/Warsaw)."""
    return datetime.datetime.now(STREFA)


def _do_strefy(dt: datetime.datetime) -> datetime.datetime:
    """Przenosi datę i czas do strefy Europe/Warsaw (naiwną traktuje jako czas polski)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=STREFA)
    return dt.astimezone(STREFA)


def _parsuj_iso(tekst: str | None) -> datetime.datetime | None:
    if not tekst:
        return None
    try:
        return _do_strefy(datetime.datetime.fromisoformat(str(tekst)))
    except ValueError:
        return None


def normalizuj_godzine(tekst: str) -> str:
    """Zamienia „8:00” albo „08:00” na „08:00”; błędny napis rzuca ValueError."""
    m = RX_GODZINA.match(str(tekst).strip())
    if not m:
        raise ValueError(f"godzina musi mieć postać GG:MM, jest: {tekst!r}")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def sprawdz_godziny(wartosc) -> list[str]:
    """Sprawdza listę godzin GG:MM bez powtórzeń i zwraca ją posortowaną."""
    if not isinstance(wartosc, list):
        raise ValueError("harmonogram.godziny musi być listą godzin GG:MM")
    wynik = [normalizuj_godzine(x) for x in wartosc]
    if len(set(wynik)) != len(wynik):
        raise ValueError("harmonogram.godziny: godziny nie mogą się powtarzać")
    return sorted(wynik)


def wyliczone_co(dane: dict) -> int:
    """Wartość `harmonogram.co` wyliczona ze starego klucza `co_minut`, gdy nowego klucza jeszcze nie ma w pliku."""
    h = dane.get("harmonogram")
    if isinstance(h, dict) and "co" not in h and "co_minut" in h:
        v = h["co_minut"]
        if isinstance(v, int) and not isinstance(v, bool) and v > 0:
            return v
    return int(DOMYSLNE["co"])


def sprawdz(sekcja: dict | None) -> dict:
    """Sprawdza sekcję `[harmonogram]` z automat.toml (także stary klucz `co_minut`) i zwraca znormalizowany słownik."""
    if sekcja is None:
        return {**DOMYSLNE, "godziny": list(DOMYSLNE["godziny"])}
    if not isinstance(sekcja, dict):
        raise ValueError("sekcja [harmonogram] musi być tabelą")

    stary_zapis = "co_minut" in sekcja and not any(k in sekcja for k in ("tryb", "co", "jednostka"))
    if stary_zapis:
        co_m = sekcja["co_minut"]
        if isinstance(co_m, bool) or not isinstance(co_m, int) or not (MIN_MINUT <= co_m <= MAX_MINUT):
            raise ValueError(f"harmonogram.co_minut musi być liczbą całkowitą {MIN_MINUT}–{MAX_MINUT}, jest: {co_m!r}")
        godziny = sprawdz_godziny(sekcja["godziny"]) if "godziny" in sekcja else list(DOMYSLNE["godziny"])
        return {"tryb": "co", "co": co_m, "jednostka": "minut", "godziny": godziny}

    tryb = sekcja.get("tryb", DOMYSLNE["tryb"])
    if tryb not in TRYBY:
        raise ValueError(f"harmonogram.tryb musi być jednym z {TRYBY}, jest: {tryb!r}")
    jednostka = sekcja.get("jednostka", DOMYSLNE["jednostka"])
    if jednostka not in JEDNOSTKI:
        raise ValueError(f"harmonogram.jednostka musi być jednym z {JEDNOSTKI}, jest: {jednostka!r}")
    co = sekcja.get("co", sekcja.get("co_minut", DOMYSLNE["co"]))
    if isinstance(co, bool) or not isinstance(co, int):
        raise ValueError(f"harmonogram.co musi być liczbą całkowitą, jest: {co!r}")
    if jednostka == "minut" and not (MIN_MINUT <= co <= MAX_MINUT):
        raise ValueError(f"harmonogram.co przy minutach musi być od {MIN_MINUT} do {MAX_MINUT}, jest: {co!r}")
    if jednostka == "godzin" and not (MIN_GODZIN <= co <= MAX_GODZIN):
        raise ValueError(f"harmonogram.co przy godzinach musi być od {MIN_GODZIN} do {MAX_GODZIN}, jest: {co!r}")
    godziny = sprawdz_godziny(sekcja["godziny"]) if "godziny" in sekcja else list(DOMYSLNE["godziny"])
    if tryb == "godziny" and not godziny:
        raise ValueError("harmonogram.godziny: przy trybie „godziny” wpisz co najmniej jedną godzinę, np. 12:00")
    return {"tryb": tryb, "co": co, "jednostka": jednostka, "godziny": godziny}


def odczytaj_ustawienia(sekcja: dict | None) -> dict:
    """Bezpieczny odczyt ustawień harmonogramu: zepsute albo niepełne dane wracają do domyślnych."""
    try:
        return sprawdz(sekcja)
    except ValueError:
        return {**DOMYSLNE, "godziny": list(DOMYSLNE["godziny"])}


def interwal_minut(sekcja: dict | None) -> int:
    """Odstęp między szukaniem w minutach dla trybu „co X”."""
    ust = odczytaj_ustawienia(sekcja)
    return ust["co"] * 60 if ust["jednostka"] == "godzin" else ust["co"]


def odczytaj_z_pliku(kon) -> dict:
    """Czyta sekcję `[harmonogram]` na bieżąco z `automat.toml` (zmiana w panelu działa bez restartu serwera)."""
    from automat import ustawienia_schemat as us  # noqa: PLC0415

    try:
        dane, _ = us.wczytaj(us.sciezki_plikow(kon)["A"])
    except (us.BladPliku, AttributeError, TypeError, KeyError):
        dane = getattr(kon, "dane", None) or {}
    return odczytaj_ustawienia(dane.get("harmonogram"))


def zapisz_ostatni_start_db(db: sqlite3.Connection, chwila: datetime.datetime | str) -> None:
    """Zapisuje czas ostatniego udanego startu szukania w otwartym połączeniu ze `stan.db`."""
    wartosc = chwila.isoformat(timespec="seconds") if isinstance(chwila, datetime.datetime) else str(chwila)
    db.executescript(SCHEMAT)
    db.execute(
        "INSERT INTO harmonogram_stan (klucz, wartosc) VALUES (?, ?) "
        "ON CONFLICT(klucz) DO UPDATE SET wartosc = excluded.wartosc",
        (KLUCZ_OSTATNI_START, wartosc),
    )
    db.commit()


def zapisz_ostatni_start(stan_db: str | Path, chwila: datetime.datetime | str) -> None:
    """Zapisuje czas ostatniego udanego startu szukania w `stan.db` (zakłada plik i tabelę, jeśli ich nie ma)."""
    plik = Path(stan_db).expanduser()
    plik.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(plik))
    try:
        zapisz_ostatni_start_db(db, chwila)
    finally:
        db.close()


def odczytaj_ostatni_start_db(db: sqlite3.Connection) -> datetime.datetime | None:
    """Odczytuje ostatni udany start szukania z `harmonogram_stan`, a gdy brak — z tabeli `cykle` (krok czujka)."""
    try:
        r = db.execute(
            "SELECT wartosc FROM harmonogram_stan WHERE klucz = ?", (KLUCZ_OSTATNI_START,)
        ).fetchone()
        if r and (dt := _parsuj_iso(r[0])):
            return dt
    except sqlite3.OperationalError:
        pass
    try:
        r = db.execute(
            "SELECT cykl, czas FROM cykle WHERE krok = 'czujka' AND status IN ('ok', 'ostrzezenie') "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if r:
            return _parsuj_iso(r[0]) or _parsuj_iso(r[1])
    except sqlite3.OperationalError:
        pass
    return None


def odczytaj_ostatni_start(stan_db: str | Path) -> datetime.datetime | None:
    """Odczytuje ostatni start szukania ze `stan.db` bez tworzenia pliku ani katalogu."""
    plik = Path(stan_db).expanduser()
    if not plik.is_file():
        return None
    try:
        db = sqlite3.connect(f"{plik.absolute().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        return odczytaj_ostatni_start_db(db)
    finally:
        db.close()


def _slot_dnia(dzien: datetime.date, godzina: str) -> datetime.datetime:
    h, m = (int(x) for x in godzina.split(":"))
    return datetime.datetime(dzien.year, dzien.month, dzien.day, h, m, tzinfo=STREFA)


def czy_szukac(sekcja: dict | None, ostatni_start: datetime.datetime | None, teraz_dt: datetime.datetime | None = None) -> bool:
    """Czy przy tym budzeniu cykl powinien szukać ofert (True) czy wyjść bez pracy i bez blokady (False)."""
    ust = odczytaj_ustawienia(sekcja)
    teraz_w = _do_strefy(teraz_dt if teraz_dt is not None else teraz())
    teraz_utc = teraz_w.astimezone(UTC)

    if ust["tryb"] == "co":
        if ostatni_start is None:
            return True
        ost_utc = _do_strefy(ostatni_start).astimezone(UTC)
        odstep = datetime.timedelta(minutes=interwal_minut(ust))
        return (teraz_utc - ost_utc) >= odstep

    godziny = ust["godziny"]
    if not godziny:
        return False
    if ostatni_start is None:
        od_utc = teraz_utc - datetime.timedelta(minutes=BUDZENIE_MIN)
        dni = {teraz_w.date() - datetime.timedelta(days=1), teraz_w.date()}
        for d in sorted(dni):
            for g in godziny:
                s_utc = _slot_dnia(d, g).astimezone(UTC)
                if od_utc <= s_utc <= teraz_utc:
                    return True
        return False

    ost_w = _do_strefy(ostatni_start)
    ost_utc = ost_w.astimezone(UTC)
    if teraz_utc <= ost_utc:
        return False
    if (teraz_w.date() - ost_w.date()).days >= 2:
        return True
    d = ost_w.date()
    while d <= teraz_w.date():
        for g in godziny:
            s_utc = _slot_dnia(d, g).astimezone(UTC)
            if ost_utc < s_utc <= teraz_utc:
                return True
        d += datetime.timedelta(days=1)
    return False


def nastepne_szukanie(sekcja: dict | None, ostatni_start: datetime.datetime | None, teraz_dt: datetime.datetime | None = None) -> tuple[datetime.datetime, bool]:
    """Zwraca (chwila następnego szukania w strefie Europe/Warsaw, czy już pora przy najbliższym budzeniu)."""
    ust = odczytaj_ustawienia(sekcja)
    teraz_w = _do_strefy(teraz_dt if teraz_dt is not None else teraz())
    teraz_utc = teraz_w.astimezone(UTC)

    if ust["tryb"] == "co":
        if ostatni_start is None:
            return teraz_w, True
        ost_utc = _do_strefy(ostatni_start).astimezone(UTC)
        cel_utc = ost_utc + datetime.timedelta(minutes=interwal_minut(ust))
        if cel_utc <= teraz_utc:
            return teraz_w, True
        return (_do_strefy(cel_utc), False)

    if czy_szukac(ust, ostatni_start, teraz_w):
        return teraz_w, True
    for przes in range(3):
        d = teraz_w.date() + datetime.timedelta(days=przes)
        for g in ust["godziny"]:
            slot = _slot_dnia(d, g)
            if slot.astimezone(UTC) > teraz_utc:
                return slot, False
    return teraz_w, False


def formatuj_nastepne(chwila: datetime.datetime, juz_pora: bool = False) -> str:
    """Format „<data>, <godzina>” (czas polski), z dopiskiem gdy pora szukania już nadeszła."""
    t = _do_strefy(chwila)
    podst = f"{formatuj_date(t)}, {t.strftime('%H:%M')}"
    return f"{podst} (przy najbliższym budzeniu)" if juz_pora else podst


def nastepne_tekst(sekcja: dict | None, ostatni_start: datetime.datetime | None, teraz_dt: datetime.datetime | None = None) -> str:
    """Gotowy napis po „Następne szukanie: ” do pokazania w panelu."""
    chwila, juz = nastepne_szukanie(sekcja, ostatni_start, teraz_dt)
    return formatuj_nastepne(chwila, juz)
