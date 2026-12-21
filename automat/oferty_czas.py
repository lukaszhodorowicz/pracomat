"""Filtr „Kiedy znaleziona” z dokładnością do minuty: ostatnie godziny i własny zakres od-do.

Adres strony niesie zakres jako `od`/`do` w zapisie pola `datetime-local` („2026-12-17T09:30”, strefa Europe/Warsaw)
albo jako samą datę (przyciski dni), a ostatnie godziny jako `okres=1h` / `okres=3h`. Minuty są domknięte z obu
stron: zakres 9:30-9:35 obejmuje oferty od 9:30:00 do 9:35:59. Chwila znalezienia to `pobrano` oferty (zapis przez
program), przeliczone na Europe/Warsaw. Puste „do” znaczy „teraz” i tak jak ostatnie godziny odcina oferty późniejsze
co do ułamka sekundy. „Teraz” jest jedno na cały ekran (`Filtry.teraz`), a upływ czasu liczy się w UTC, bo odejmowanie
godzin w strefie Warszawy myli się o godzinę przy zmianie czasu.
"""

from __future__ import annotations

import datetime
import re

from automat.strona_cykl import STREFA

# Klucz w adresie (`okres`), napis przycisku, liczba godzin wstecz.
GODZINY = (("1h", "Ostatnia godzina", 1), ("3h", "Ostatnie 3 godziny", 3))
_MINUTA = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")


def chwila(tekst: str) -> str:
    """Data „RRRR-MM-DD” albo minuta „RRRR-MM-DDTGG:MM” z adresu; sekundy są obcinane, zły zapis to pusty tekst."""
    tekst = str(tekst or "").strip().replace(" ", "T")
    try:
        if "T" not in tekst:
            return datetime.date.fromisoformat(tekst).isoformat()
        t = datetime.datetime.fromisoformat(tekst[:16])
    except ValueError:
        return ""
    return t.strftime("%Y-%m-%dT%H:%M") if _MINUTA.fullmatch(tekst[:16]) else ""


def ma_godzine(tekst: str) -> bool:
    return "T" in str(tekst or "")


def ostatnie(tekst: str) -> str:
    """Klucz z `GODZINY` („1h”, „3h”); cokolwiek innego to brak filtra."""
    return tekst if tekst in {k for k, _, _ in GODZINY} else ""


def teraz_warszawa() -> datetime.datetime:
    return datetime.datetime.now(STREFA or datetime.timezone.utc)


def _czas(pobrano) -> datetime.datetime | None:
    """Chwila znalezienia w Europe/Warsaw; zapis bez strefy traktujemy jak czas Warszawy."""
    try:
        t = datetime.datetime.fromisoformat(str(pobrano or "").strip())
    except ValueError:
        return None
    if STREFA is None:
        return t.replace(tzinfo=None)
    return t.astimezone(STREFA) if t.tzinfo is not None else t.replace(tzinfo=STREFA)


def minuta_znalezienia(pobrano) -> str:
    """„RRRR-MM-DDTGG:MM” w Europe/Warsaw z `pobrano`; pusty tekst, gdy zapisu brak albo jest zepsuty."""
    t = _czas(pobrano)
    return t.strftime("%Y-%m-%dT%H:%M") if t else ""


def _utc(t: datetime.datetime) -> datetime.datetime:
    """Chwila w UTC: porównania i odejmowanie w tej samej strefie lokalnej liczą wskazania zegara, nie upływ czasu."""
    return t.replace(tzinfo=t.tzinfo or STREFA or datetime.timezone.utc).astimezone(datetime.timezone.utc)


def pasuje(od: str, do: str, godziny: str, o: dict, teraz: datetime.datetime) -> bool:
    """Czy oferta {pobrano, dzien} mieści się w filtrze czasu (same daty: po `dzien`, z godziną: po minucie)."""
    if not (godziny or od or do):
        return True
    t = _czas(o.get("pobrano"))
    if t is not None and (godziny or not do) and _utc(t) > _utc(teraz):
        return False
    if godziny:
        ile = {k: n for k, _, n in GODZINY}[godziny]
        return t is not None and _utc(t) >= _utc(teraz) - datetime.timedelta(hours=ile)
    if not (ma_godzine(od) or ma_godzine(do)):
        dzien = o.get("dzien") or ""
        return bool(dzien) and not ((od and dzien < od) or (do and dzien > do))
    minuta = minuta_znalezienia(o.get("pobrano"))
    if not minuta:
        return False
    od_m = od if not od or ma_godzine(od) else f"{od}T00:00"
    do_m = do if not do or ma_godzine(do) else f"{do}T23:59"
    return not ((od_m and minuta < od_m) or (do_m and minuta > do_m))


def napis(tekst: str) -> str:
    """„17.12.2026” albo „17.12.2026 9:30” do chipa i komunikatu pustej listy."""
    data, _, godz = str(tekst).partition("T")
    r, m, d = data.split("-")
    dzien = f"{int(d)}.{int(m)}.{r}"
    if not godz:
        return dzien
    g, mi = godz.split(":")[:2]
    return f"{dzien} {int(g)}:{mi}"


def opis(od: str, do: str, godziny: str) -> str:
    """Opis filtra po ludzku bez słowa „znaleziona”: „17.12.2026 9:30–9:35”, „od 17.12.2026 9:30 do teraz”."""
    if godziny:
        return dict((k, et) for k, et, _ in GODZINY)[godziny].lower()
    if od and do:
        if od == do:
            return napis(od)
        if ma_godzine(od) and ma_godzine(do) and od[:10] == do[:10]:
            return f"{napis(od)}–{napis(do).split(' ')[1]}"
        return f"{napis(od)}–{napis(do)}"
    if od:
        return f"od {napis(od)}" + (" do teraz" if ma_godzine(od) else "")
    return f"do {napis(do)}" if do else ""


def sprzeczne(od: str, do: str) -> bool:
    """Początek zakresu późniejszy niż koniec (daty bez godziny liczą się od 0:00 do 23:59)."""
    if not (od and do):
        return False
    return (od if ma_godzine(od) else f"{od}T00:00") > (do if ma_godzine(do) else f"{do}T23:59")


def wlasny(od: str, do: str) -> bool:
    """Czy zakres pochodzi z formularza „Własny zakres” (ma godzinę), a nie z przycisku dni."""
    return ma_godzine(od) or ma_godzine(do)
