"""Czyta bazę faktów kandydata (`<dane>/baza-nowa/`): każda linia `- …` to jeden wpis z polami do zapisu i składania CV.

Wpis: {plik, nr, sekcja, znacznik, nazwa, tresc, adnotacja, zrodlo, data, skrot}. `znacznik` to "⛔" (zakaz),
"⚠" (granica) albo "" (fakt). `skrot` to odcisk całej linii; po nim zapis znajduje wpis do zastąpienia albo
usunięcia i wykrywa, że ktoś zmienił linię w międzyczasie. `zloz_linie(wpis)` składa linię z pól z powrotem,
więc odczyt i zapis bez zmian dają ten sam plik (linia, której nie da się tak odtworzyć, ma `nietypowa=True`).

Użycie: python3 -m automat.baza_czytaj <katalog danych> --policz | --json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

BAZA = "baza-nowa"
KATALOGI = ("00-rdzen", "10-umiejetnosci", "20-bank")
RDZEN = (
    "dane-kontaktowe",
    "profil",
    "doswiadczenie",
    "edukacja-certyfikaty",
    "publikacje-media",
    "jezyki",
    "swiadome-braki",
    "deklaracje-ogolne",
)
ZAKAZ, GRANICA = "⛔", "⚠"
RX_WPIS = re.compile(r"^- (?:(?P<znak>⛔|⚠) )?(?P<reszta>.*?)\s*$")
RX_ADNOTACJA = re.compile(r"\s(?P<adn>_\(potw\.[^()]*\)_)$")
RX_NAZWA = re.compile(r"^\*\*(?P<nazwa>[^*]+)\*\*")
TYTUL_WLASNY = "<!-- własna nazwa tematu -->"
RX_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class BladBazy(Exception):
    """Brak katalogu bazy albo pliku, o który pyta wywołujący."""


NAZWY_STARSZYCH_TEMATOW = {
    "tresci-seo": "Treści SEO",
    "zarzadzanie-procesy": "Zarządzanie i procesy",
    "opinie-uczestnikow": "Opinie uczestników",
    "automatyzacje-ai": "Automatyzacje AI",
    "analityka-pomiar": "Analityka i pomiar",
    "technologie-dev": "Technologie i programowanie",
    "marketing-automation-crm": "Automatyzacja marketingu i CRM",
    "wideo-grafika": "Wideo i grafika",
    "szkolenia-dydaktyka": "Szkolenia i dydaktyka",
}


SKROTY_TEMATOW = frozenset({
    "ai", "api", "b2b", "b2c", "crm", "cv", "hr", "it", "pr", "sem", "seo", "sql", "ui", "ux",
})


def _czytelny_skrot(stem: str) -> str:
    slowa = [s.upper() if s in SKROTY_TEMATOW else s for s in stem.split("-") if s]
    if not slowa:
        return stem
    if slowa[0].lower() not in SKROTY_TEMATOW:
        slowa[0] = slowa[0].capitalize()
    return " ".join(slowa)


def nazwa_tematu(stem: str, tytul: str = "") -> str:
    """Czytelna nazwa starszego tematu, który miał tylko uproszczony nagłówek."""
    t = tytul.strip()
    uproszczony = stem.replace("-", " ").capitalize()
    if t and t.casefold() not in (stem.casefold(), uproszczony.casefold()):
        return t
    return NAZWY_STARSZYCH_TEMATOW.get(stem, _czytelny_skrot(stem))


def czy_plik_tematu(plik: str) -> bool:
    p = Path(plik)
    return len(p.parts) == 2 and p.parts[0] in KATALOGI and p.suffix == ".md"


def katalog_bazy(dane: str | Path) -> Path:
    """`<dane>/baza-nowa`; brak katalogu to BladBazy."""
    k = Path(dane).expanduser() / BAZA
    if not k.is_dir():
        raise BladBazy("baza faktów jest jeszcze pusta: zapisz pierwszy fakt")
    return k


def pliki_bazy(dane: str | Path) -> list[Path]:
    """Pliki tematów w stałej kolejności katalogów (rdzeń, umiejętności, bank), bez README."""
    k = katalog_bazy(dane)
    wynik = []
    for kat in KATALOGI:
        wynik += [p for p in sorted((k / kat).glob("*.md")) if p.name != "README.md"]
    return wynik


def skrot_linii(linia: str) -> str:
    """Krótki odcisk treści linii (bez końca wiersza)."""
    return hashlib.sha1(linia.rstrip("\n").encode("utf-8")).hexdigest()[:12]


def rozbierz_adnotacje(adn: str) -> tuple[str, str]:
    """`_(potw. 2026-11-08, z CV)_` → ("2026-11-08", "z CV"); `_(potw. wzór, bez daty)_` → ("", "wzór")."""
    srodek = adn[len("_(potw.") : -len(")_")].strip()
    czesci = [c.strip() for c in srodek.split(",", 1)]
    data = next((c for c in czesci if RX_DATA.match(c)), "")
    reszta = [c for c in czesci if c and c != data and c != "bez daty"]
    return data, ", ".join(reszta)


def adnotacja(data: str, zrodlo: str) -> str:
    """Dopisek źródła na końcu faktu: `_(potw. <data>, <źródło>)_`."""
    return f"_(potw. {data}, {zrodlo})_"


def zloz_linie(w: dict) -> str:
    """Linia pliku (bez końca wiersza) z pól wpisu."""
    znak = f"{w['znacznik']} " if w.get("znacznik") else ""
    adn = f" {w['adnotacja']}" if w.get("adnotacja") else ""
    return f"- {znak}{w['tresc']}{adn}"


def czytaj_linie(linia: str) -> dict | None:
    """Pola wpisu z jednej linii albo None, gdy linia nie jest wpisem."""
    tekst = linia.rstrip("\n")
    m = RX_WPIS.match(tekst)
    if not m:
        return None
    reszta = m.group("reszta")
    a = RX_ADNOTACJA.search(reszta)
    adn = a.group("adn") if a else ""
    tresc = reszta[: a.start()].rstrip() if a else reszta
    data, zrodlo = rozbierz_adnotacje(adn) if adn else ("", "")
    n = RX_NAZWA.match(tresc)
    w = {
        "znacznik": m.group("znak") or "",
        "nazwa": n.group("nazwa").strip() if n else "",
        "tresc": tresc,
        "adnotacja": adn,
        "zrodlo": zrodlo,
        "data": data,
        "skrot": skrot_linii(tekst),
    }
    w["nietypowa"] = zloz_linie(w) != tekst
    return w


def czytaj_plik(sciezka: Path, wzgledna: str = "") -> dict:
    """{plik, tytul, linie (surowe, z końcami wierszy), wpisy}; `sekcja` wpisu to ostatni nagłówek `##`."""
    linie = sciezka.read_text(encoding="utf-8").splitlines(keepends=True)
    tytul, sekcja, wpisy = "", "", []
    for i, linia in enumerate(linie, start=1):
        if linia.startswith("# ") and not tytul:
            tytul = linia[2:].strip()
        elif linia.startswith("## "):
            sekcja = linia[3:].strip()
        w = czytaj_linie(linia)
        if w is not None:
            wpisy.append(
                {"plik": wzgledna or sciezka.name, "nr": i, "sekcja": sekcja, **w}
            )
    wlasny = any(linia.strip() == TYTUL_WLASNY for linia in linie[:2])
    return {
        "plik": wzgledna or sciezka.name,
        "tytul": tytul,
        "nazwa": tytul if wlasny else nazwa_tematu(sciezka.stem, tytul),
        "linie": linie,
        "wpisy": wpisy,
    }


def czytaj(dane: str | Path) -> list[dict]:
    """Wszystkie pliki bazy jako lista `czytaj_plik`, ścieżki względem `baza-nowa/`."""
    k = katalog_bazy(dane)
    wynik = []
    for plik in pliki_bazy(dane):
        try:
            wynik.append(czytaj_plik(plik, plik.relative_to(k).as_posix()))
        except FileNotFoundError:
            continue  # temat mógł zostać usunięty w trakcie odczytu
    return wynik


def wpisy(dane: str | Path) -> list[dict]:
    """Płaska lista wpisów całej bazy."""
    return [w for p in czytaj(dane) for w in p["wpisy"]]


def policz(dane: str | Path) -> dict:
    """{fakty: wszystkie wpisy, zakazy: ⛔, granice: ⚠}."""
    ws = wpisy(dane)
    return {
        "fakty": len(ws),
        "zakazy": sum(w["znacznik"] == ZAKAZ for w in ws),
        "granice": sum(w["znacznik"] == GRANICA for w in ws),
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Odczyt bazy faktów kandydata.")
    p.add_argument("dane", help="katalog danych z podkatalogiem baza-nowa/")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument(
        "--policz", action="store_true", help="liczba faktów, zakazów i granic"
    )
    g.add_argument("--json", action="store_true", help="wszystkie wpisy jako JSON")
    a = p.parse_args(argv)
    try:
        if a.policz:
            print(" ".join(f"{k}={v}" for k, v in policz(a.dane).items()))
        else:
            print(json.dumps(wpisy(a.dane), ensure_ascii=False, indent=1))
    except BladBazy as e:
        print(f"błąd: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
