"""Propozycja zmiany bazy faktów z rozmowy: kształt, kandydaci do zastąpienia i zapis dopiero po zatwierdzeniu.

Propozycja to słownik, który ekran pokazuje użytkownikowi i który wraca tu po kliknięciu „zapisz”:
  {pytanie, rodzaj, plik, sekcja, tresc, znacznik, stara, skrot, kandydaci, uwaga}
`rodzaj`: "nowy" (nowa linia faktu), "zastap" (stara linia `stara` o skrócie `skrot` → nowa `tresc`) albo
"naglowek" (daty roli: nagłówek `## <stara>` → `## <tresc>` w pliku doświadczenia).
`kandydaci`: linie, które ta propozycja może zastąpić; kryterium jest w kodzie, nie w modelu: ta sama
pogrubiona nazwa `**X**` w tym samym pliku (w pliku doświadczenia dodatkowo w tej samej roli).
Nic nie trafia do bazy bez wywołania `zapisz` na propozycji zatwierdzonej przez użytkownika.
"""

from __future__ import annotations

from pathlib import Path

from automat import baza_czytaj as bc
from automat import baza_zapis as bz

ZRODLO = "rozmowa"
DOSWIADCZENIE = "00-rdzen/doswiadczenie.md"
RODZAJE = ("nowy", "zastap", "naglowek")


def nazwa(tresc: str) -> str:
    """Pogrubiona nazwa na początku treści (`**X** — …` → "X") albo pusty napis."""
    m = bc.RX_NAZWA.match(tresc.lstrip("⛔⚠ ").strip())
    return m.group("nazwa").strip() if m else ""


def wpisy_pliku(dane: str | Path, plik: str) -> list[dict]:
    """Wpisy jednego pliku bazy (pusta lista, gdy pliku jeszcze nie ma)."""
    sciezka = bz.plik_bazy(dane, plik)
    if not sciezka.is_file():
        return []
    return bc.czytaj_plik(sciezka, plik)["wpisy"]


def kandydaci(dane: str | Path, plik: str, tresc: str, sekcja: str = "") -> list[dict]:
    """Linie z tą samą pogrubioną nazwą w tym samym pliku: [{nr, skrot, tresc, znacznik, sekcja}]."""
    n = nazwa(tresc)
    if not n:
        return []
    wynik = []
    for w in wpisy_pliku(dane, plik):
        if w["nazwa"].casefold() != n.casefold():
            continue
        if plik == DOSWIADCZENIE and sekcja and w["sekcja"] != sekcja:
            continue
        wynik.append({k: w[k] for k in ("nr", "skrot", "tresc", "znacznik", "sekcja")})
    return wynik


def nowa(
    pytanie: str,
    plik: str,
    sekcja: str,
    tresc: str,
    znacznik: str = "",
    dane=None,
    uwaga: str = "",
) -> dict:
    """Propozycja nowej linii; z `dane` dolicza kandydatów i przy dokładnie jednym (z tym samym znacznikiem) ustawia „stary → nowy”."""
    p = {
        "pytanie": pytanie,
        "rodzaj": "nowy",
        "plik": plik,
        "sekcja": sekcja,
        "tresc": " ".join(tresc.split()),
        "znacznik": znacznik,
        "stara": "",
        "skrot": "",
        "kandydaci": [],
        "uwaga": uwaga,
    }
    if dane is not None:
        p["kandydaci"] = kandydaci(dane, plik, p["tresc"], sekcja)
        # Samo „stary → nowy” tylko przy tym samym znaczniku: granica `⚠` nie zastępuje faktu o tym samym (np. języku).
        if len(p["kandydaci"]) == 1 and p["kandydaci"][0]["znacznik"] == znacznik:
            ustaw_zastapienie(p, p["kandydaci"][0])
    return p


def sekcja_roli(dane: str | Path, sekcja: str) -> str:
    """Obecny nagłówek roli w pliku doświadczenia: `sekcja`, a gdy go już nie ma (np. doszły daty), nagłówek tej samej firmy."""
    sciezka = bz.plik_bazy(dane, DOSWIADCZENIE)
    if not sekcja or not sciezka.is_file():
        return sekcja
    naglowki = [
        x[3:].strip()
        for x in sciezka.read_text(encoding="utf-8").splitlines()
        if x.startswith("## ")
    ]
    if sekcja in naglowki:
        return sekcja
    firma = sekcja.partition(" · ")[0].strip()
    pasujace = [n for n in naglowki if n.partition(" · ")[0].strip() == firma]
    return pasujace[0] if len(pasujace) == 1 else sekcja


def ustaw_zastapienie(p: dict, wpis: dict) -> dict:
    """Zamienia propozycję na „stary → nowy” dla wskazanej linii (wpis z `kandydaci` albo z `wpisy_pliku`)."""
    p.update(rodzaj="zastap", stara=wpis["tresc"], skrot=wpis["skrot"])
    return p


def jako_nowy(p: dict) -> dict:
    """Kopia propozycji jako nowy fakt (użytkownik woli dopisać niż zastąpić)."""
    return {**p, "rodzaj": "nowy", "stara": "", "skrot": ""}


def _zmien_naglowek(
    dane: str | Path,
    plik: str,
    stary: str,
    nowy: str,
    *,
    kto: str = "",
    uzasadnienie: str = "",
    decyzja_id: str = "",
    oferta: str = "",
) -> None:
    bz.zmien_naglowek(
        dane,
        plik,
        stary,
        nowy,
        kto=kto,
        uzasadnienie=uzasadnienie,
        decyzja_id=decyzja_id,
        oferta=oferta,
    )


def zapisz(
    dane: str | Path,
    p: dict,
    zrodlo: str = ZRODLO,
    data: str | None = None,
    *,
    kto: str = "",
    uzasadnienie: str = "",
    decyzja_id: str = "",
    oferta: str = "",
) -> str:
    """Zapisuje zatwierdzoną propozycję; zwraca skrót nowej linii (przy nagłówku: nowy nagłówek).

    Wyjątki z `baza_zapis`: KonfliktZapisu (linia albo nagłówek zmienił się od pokazania), BladZapisu (zła treść).
    """
    if p.get("rodzaj") not in RODZAJE:
        raise bz.BladZapisu(f"nieznany rodzaj propozycji {p.get('rodzaj')!r}")
    meta = dict(kto=kto, uzasadnienie=uzasadnienie, decyzja_id=decyzja_id, oferta=oferta)
    if p["rodzaj"] == "naglowek":
        _zmien_naglowek(dane, p["plik"], p["stara"], p["tresc"], **meta)
        return p["tresc"]
    if p["rodzaj"] == "zastap":
        return bz.zastap(
            dane, p["skrot"], p["tresc"], p.get("znacznik", ""), zrodlo, data, **meta
        )
    return bz.dodaj(
        dane,
        p["plik"],
        p["tresc"],
        p.get("znacznik", ""),
        zrodlo,
        (
            sekcja_roli(dane, p["sekcja"])
            if p["plik"] == DOSWIADCZENIE
            else p.get("sekcja")
        )
        or None,
        data,
        **meta,
    )
