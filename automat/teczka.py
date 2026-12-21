"""Teczka oferty w `wyniki/<firma>-<rola>-<data>/`: zakładanie, zapis plików, pytania, PDF, `do-wysylki.json`.

Teczkę oferty znajduje plik `_automat.json` (tabela, wiersz), więc ponowny bieg nie zakłada drugiej.
`pytania.md` zbiera każde miejsce, w którym skill pytałby właściciela (tryb samodzielny, zasada 4).
PDF i raport robią istniejące skrypty `bin/zrob-pdf.py` i `bin/zrob-raport.py` (bez `open`).
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

from automat import slad

ZNACZNIK = "_automat.json"
RODZAJE = ("blokuje", "uzupełnij bazę", "flaga")
_BEZ_KRESKI = str.maketrans({"ł": "l", "Ł": "L", "đ": "d", "ø": "o", "Ø": "O", "ß": "ss"})


def slug(tekst: str, maks: int = 40) -> str:
    """Nazwa bezpieczna w ścieżce: bez ogonków, litery, cyfry i myślniki."""
    t = str(tekst or "").translate(_BEZ_KRESKI)  # „ł” nie rozkłada się w NFKD i wymaga jawnego zastąpienia.
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    return (t[:maks].rstrip("-")) or "bez-nazwy"


def spis(wyniki: Path) -> dict[Path, dict]:
    """Katalogi z ich znacznikami, łącznie ze starszymi teczkami bez znacznika."""
    if not wyniki.is_dir():
        return {}
    return {kat: czytaj_znacznik(kat) for kat in wyniki.iterdir() if kat.is_dir()}


def _teczki(wyniki: Path, *, spis: dict[Path, dict] | None = None):
    wpisy = (
        ((p.parent, czytaj_znacznik(p.parent)) for p in Path(wyniki).glob(f"*/{ZNACZNIK}"))
        if spis is None else spis.items()
    )
    for kat, d in wpisy:
        if isinstance(d.get("tab"), int) and isinstance(d.get("wiersz"), int):
            yield (d["tab"], d["wiersz"]), kat


def znajdz(wyniki: Path, tab: int, wiersz: int) -> Path | None:
    """Teczka tej oferty założona wcześniej przez automat albo None."""
    return next((kat for klucz, kat in _teczki(wyniki) if klucz == (tab, wiersz)), None)


def indeks(wyniki: Path, *, spis: dict[Path, dict] | None = None) -> dict[tuple[int, int], Path]:
    """Teczki ofert dla widoków, które potrzebują sprawdzić całą listę."""
    teczki = {}
    for klucz, kat in _teczki(wyniki, spis=spis):
        teczki.setdefault(klucz, kat)
    return teczki


def _archiwizuj(kat: Path) -> None:
    """Pliki poprzedniego biegu (wszystko poza `_archiwum/`) do `_archiwum/<czas>/`, żeby nowy bieg ich nie użył."""
    cel = kat / "_archiwum" / datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    for p in list(kat.iterdir()):
        if p.name in ("_archiwum", ZNACZNIK):
            continue
        cel.mkdir(parents=True, exist_ok=True)
        p.rename(cel / p.name)


def czytaj_znacznik(kat: Path | None) -> dict:
    """Czyta `_automat.json` z teczki albo zwraca pusty słownik."""
    if not kat or not (kat / ZNACZNIK).is_file():
        return {}
    try:
        d = json.loads((kat / ZNACZNIK).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def zapisz_stan_biegu(
    kat: Path,
    kroki_ok: list[str],
    wstrzymany_krok: str = "",
    dane_biegu: dict | None = None,
    pytania_lista: list | None = None,
) -> None:
    """Aktualizuje `_automat.json` o zakończone kroki i punkt wznowienia biegu (bez archiwizacji)."""
    znak = czytaj_znacznik(kat)
    znak["kroki_ok"] = list(dict.fromkeys(kroki_ok))
    znak["wstrzymany_krok"] = str(wstrzymany_krok or "")
    if dane_biegu is not None:
        znak["dane_biegu"] = dane_biegu
    if pytania_lista is not None:
        znak["pytania_lista"] = pytania_lista
    (kat / ZNACZNIK).write_text(
        json.dumps(znak, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def zaloz(wyniki: Path, oferta: dict, bieg: str, dzis: datetime.date, *, wznow: bool = False) -> Path:
    """Istniejąca teczka oferty albo nowa `<firma>-<rola>-<data>`; `wznow=True` zachowuje teczkę bez archiwizacji."""
    tab, wiersz = int(oferta["tab"]), int(oferta["id"])
    stara = znajdz(wyniki, tab, wiersz)
    if wznow and stara is not None:
        (stara / "_surowe").mkdir(exist_ok=True)
        return stara
    kat = stara
    if kat is None:
        baza = f"{slug(oferta.get('firma'), 30)}-{slug(oferta.get('tytul'), 50)}-{dzis.isoformat()}"
        kat, n = Path(wyniki) / baza, 2
        while kat.exists():
            kat, n = Path(wyniki) / f"{baza}-{n}", n + 1
        kat.mkdir(parents=True)
    if stara is not None:
        from automat import rozstrzygniecia as roz, rozstrzygniecia_historia

        pytania_kanalu = [r for r in roz.wczytaj(kat) if r.get("krok") == "kanal"]
        _archiwizuj(kat)
        if pytania_kanalu:
            roz.zapisz(kat, pytania_kanalu)
        rozstrzygniecia_historia.odtworz(kat)
    (kat / "_surowe").mkdir(exist_ok=True)
    znak = {
        "tab": tab,
        "wiersz": wiersz,
        "bieg": bieg,
        "firma": oferta.get("firma", ""),
        "tytul": oferta.get("tytul", ""),
    }
    (kat / ZNACZNIK).write_text(
        json.dumps(znak, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return kat


def zapisz(kat: Path, nazwa: str, tresc) -> Path:
    """Zapisuje plik teczki (tekst albo obiekt JSON); nazwa nie może wyjść poza teczkę."""
    cel = (kat / nazwa).resolve()
    if kat.resolve() not in cel.parents:
        raise ValueError(f"ścieżka poza teczką: {nazwa}")
    cel.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(tresc, str):
        tresc = json.dumps(tresc, ensure_ascii=False, indent=2)
    cel.write_text(tresc if tresc.endswith("\n") else tresc + "\n", encoding="utf-8")
    return cel


class Pytania:
    """Pytania automatu do właściciela: krok, pytanie, źródło (cytat albo plik), rodzaj."""

    def __init__(self, kat: Path):
        self.kat = kat
        self.lista: list = []

    @slad.wezel("Pytanie do właściciela")
    def dodaj(
        self,
        krok: str,
        pytanie: str,
        zrodlo: str = "",
        rodzaj: str = "flaga",
        opcje=(),
    ) -> None:
        if rodzaj not in RODZAJE:
            raise ValueError(f"nieznany rodzaj pytania: {rodzaj}")
        czyste_opcje = [
            " ".join(str(o).replace("|", "/").split())
            for o in (opcje or ())
            if str(o).strip()
        ]
        wpis = {
            "krok": krok,
            "pytanie": " ".join(pytanie.split()),
            "zrodlo": zrodlo.strip(),
            "rodzaj": rodzaj,
            **({"opcje": czyste_opcje} if czyste_opcje else {}),
        }
        if wpis not in self.lista:
            self.lista.append(wpis)
        slad.dane(wpis)

    def blokuje(self) -> bool:
        return any(p["rodzaj"] == "blokuje" for p in self.lista)

    def zapisz(self, naglowek: str = "") -> Path:
        linie = [f"# Pytania automatu{(' — ' + naglowek) if naglowek else ''}", ""]
        if not self.lista:
            linie.append(
                "Przy tej ofercie nie ma pytań do Ciebie."
            )
        for nr, p in enumerate(self.lista, 1):
            linie += [
                f"## {nr}. {p['krok']} ({p['rodzaj']})",
                "",
                f"- **Pytanie:** {p['pytanie']}",
            ]
            if p["zrodlo"]:
                linie.append(f"- **Źródło:** {p['zrodlo']}")
            if p.get("opcje"):
                linie.append(f"- **Opcje:** {' | '.join(p['opcje'])}")
            linie.append("")
        return zapisz(self.kat, "pytania.md", "\n".join(linie))


def sha256(plik: Path) -> str:
    h = hashlib.sha256()
    with open(plik, "rb") as f:
        for kawalek in iter(lambda: f.read(65536), b""):
            h.update(kawalek)
    return h.hexdigest()


@slad.wezel("Wyjście: adres wysyłki", pomin=("kat",))
def do_wysylki(
    kat: Path, kanal: str, kanal_url: str, cv: str, lista: str | None, kolejnosc: list | None = None,
    *, brak_linku_wysylki: dict | None = None,
) -> Path:
    """`do-wysylki.json` jak w kroku 6 skilla, z polem `sha256` dla każdego wskazanego pliku.

    `kolejnosc` to kolejność wgrywania (pracuj.pl: list przed CV, bo samo wgranie CV wysyła zgłoszenie).
    """
    pliki = [p for p in (cv, lista) if p]
    dane = {
        "kanal": kanal,
        "kanal_url": kanal_url,
        "cv": cv,
        "list": lista,
        "kolejnosc_wgrywania": kolejnosc or pliki,
        "sha256": {p: sha256(kat / p) for p in pliki if (kat / p).is_file()},
        **({"brak_linku_wysylki": brak_linku_wysylki} if brak_linku_wysylki else {}),
    }
    slad.dane(dane)
    return zapisz(kat, "do-wysylki.json", dane)


FORMY_PRAWNE = re.compile(r"-(sp-z-o-o|sp-k|s-a|spolka-z-o-o|gmbh|inc|ltd|llc|co|group)$")


def nazwa_ludzka(rodzaj: str, kandydat: dict, firma: str, jezyk: str = "en", maks: int | None = None,
                 krotki_list: bool = False) -> str:
    """`CV-Imie-Nazwisko-Firma.pdf` (D-2026-07-17-11); PL dostaje `-PL`, list `List-motywacyjny`.

    `maks` (np. 50 na pracuj.pl) skraca nazwę firmy, aż całość się zmieści; `krotki_list` daje `List-…`.
    """
    osoba = "-".join(slug(kandydat.get(x, ""), 30).title() for x in ("imie", "nazwisko") if kandydat.get(x))
    przed = {"cv": "CV", "list": "List" if krotki_list else "Cover-Letter" if jezyk == "en" else "List-motywacyjny"}[rodzaj]
    nazwa_firmy = FORMY_PRAWNE.sub("", slug(firma, 30)).title()
    while True:
        czesci = [przed, osoba, nazwa_firmy] + (["PL"] if jezyk == "pl" else [])
        wynik = "-".join(c for c in czesci if c) + ".pdf"
        if not maks or len(wynik) <= maks or not nazwa_firmy:
            return wynik
        nazwa_firmy = nazwa_firmy[:-1].rstrip("-")


def uruchom_skrypt(
    repo: Path, skrypt: str, *argumenty, limit_s: int = 300
) -> subprocess.CompletedProcess:
    """Skrypt z `bin/` repozytorium tym samym interpreterem; błąd zwraca w wyniku, nie rzuca."""
    return subprocess.run(
        [sys.executable, str(repo / "bin" / skrypt), *map(str, argumenty)],
        capture_output=True,
        text=True,
        timeout=limit_s,
        cwd=str(repo),
    )


_RX_PDF_STRONA = re.compile(rb"/Type\s*/Page\b(?!s)")


def _strony_pdf_z_bajtow(plik: Path) -> int | None:
    try:
        dane = plik.read_bytes()
    except OSError:
        return None
    if not dane.startswith(b"%PDF-"):
        return None
    return len(_RX_PDF_STRONA.findall(dane)) or None


def strony_pdf(plik: Path) -> int | None:
    """Liczba stron z `pdfinfo` albo z `/Type /Page`, gdy narzędzia brak; None dla nieczytelnego pliku."""
    try:
        w = subprocess.run(
            ["pdfinfo", str(plik)], capture_output=True, text=True, timeout=60
        )
    except FileNotFoundError:
        return _strony_pdf_z_bajtow(plik)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"^Pages:\s+(\d+)", w.stdout, re.MULTILINE)
    return int(m.group(1)) if m else None
