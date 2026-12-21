"""Lista pytań z ofert i stan odpowiedzi: czytanie `pytania.md` z teczek, `odpowiedzi-bazy.json`, zbieranie ofert do strony.

Część `baza_pytania` (tam akcje: odpowiedź, zatwierdzenie, granica, deklaracja). Ten moduł niczego nie zapisuje poza
plikiem stanu `<teczka>/odpowiedzi-bazy.json` i nie zna HTTP ani HTML.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from automat import rozstrzygniecia as roz
from automat import stan as st
from automat import teczka

STANY_OFERT = (
    st.CZEKA,
    st.ZATRZYMANA,
    st.CV_GOTOWE,
)  # kolejność na stronie: najpierw to, co blokuje
RODZAJE_OTWARTE = (
    "blokuje",
    "uzupełnij bazę",
)  # rodzaje z formularzem; „flaga” tylko do odczytu
PLIK_STANU = "odpowiedzi-bazy.json"
RX_NAGLOWEK = re.compile(r"^## \d+\. (?P<krok>.+) \((?P<rodzaj>[^()]+)\)\s*$")
RX_POLE_FORMULARZA = re.compile(r"Pole wymagane „([^”]+)”")


# Starsze pytania nie mają osobnego typu doświadczenia. Końcówki drugiej osoby
# czasu przeszłego pozwalają rozpoznać pytania o praktykę bez listy czasowników.
RX_DOSWIADCZENIE = re.compile(
    r"\b(?:\w+ł(?:eś|aś)|doświadczeni\w*|znasz|umiesz|potrafisz|"
    r"styczność|kontakt\s+z)\b",
    re.IGNORECASE,
)
RX_WARUNKI_I_FORMALNOSCI = re.compile(
    r"\b(?:oczekiwani\w*\s+(?:finansow\w*|płacow\w*)|"
    r"(?:jak\w*|ile)\s+(?:staw\w*|wynagrodzeni\w*)\s+(?:oczekuj\w*|chcesz)|"
    r"(?:prawo|pozwoleni\w*|zezwoleni\w*|uprawnieni\w*)\s+do\s+(?:pracy|zatrudnienia)|"
    r"(?:pozwoleni\w*|zezwoleni\w*)\s+na\s+pracę|pole\s+wymagane)\b",
    re.IGNORECASE,
)


def o_doswiadczenie(p: dict) -> bool:
    pytanie = p["pytanie"]
    return (
        p["rodzaj"] == "uzupełnij bazę"
        and p.get("zrodlo") != "formularz.json"
        and not RX_WARUNKI_I_FORMALNOSCI.search(pytanie)
        and bool(RX_DOSWIADCZENIE.search(pytanie))
    )


def id_pytania(p: dict) -> str:
    """Stały skrót pytania z kroku i treści (ten sam plik `pytania.md` daje te same identyfikatory)."""
    return hashlib.sha1(f"{p['krok']}\n{p['pytanie']}".encode()).hexdigest()[:10]


def _opcje_formularza(kat: Path) -> dict[str, list[str]]:
    """Mapa {etykieta pola: [opcje]} z `formularz.json` teczki dla starszych `pytania.md` bez wiersza Opcje."""
    plik = Path(kat) / "formularz.json"
    try:
        dane = json.loads(plik.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    wynik: dict[str, list[str]] = {}
    for pole in dane.get("pola") or []:
        etykieta = " ".join(str(pole.get("etykieta") or "").split())
        if not etykieta:
            continue
        opcje = [
            " ".join(str(o).split())
            for o in (pole.get("opcje") or [])
            if str(o).strip()
        ]
        if not opcje and pole.get("typ") == "tak/nie":
            opcje = ["Tak", "Nie"]
        if opcje:
            wynik[etykieta] = opcje
    return wynik


def czytaj_pytania(kat: Path) -> list[dict]:
    """Pytania z `pytania.md` teczki: [{id, krok, rodzaj, pytanie, zrodlo, opcje}]; brak pliku to pusta lista."""
    plik = Path(kat) / "pytania.md"
    if not plik.is_file():
        return []
    wynik, p = [], None
    for linia in plik.read_text(encoding="utf-8").splitlines():
        m = RX_NAGLOWEK.match(linia)
        if m:
            p = {
                "krok": m["krok"],
                "rodzaj": m["rodzaj"],
                "pytanie": "",
                "zrodlo": "",
                "opcje": [],
            }
            wynik.append(p)
        elif p is not None and linia.startswith("- **Pytanie:** "):
            p["pytanie"] = linia[len("- **Pytanie:** ") :].strip()
        elif p is not None and linia.startswith("- **Źródło:** "):
            p["zrodlo"] = linia[len("- **Źródło:** ") :].strip()
        elif p is not None and linia.startswith("- **Opcje:** "):
            p["opcje"] = [
                x.strip()
                for x in linia[len("- **Opcje:** ") :].split("|")
                if x.strip()
            ]
    opcje_form = (
        _opcje_formularza(kat)
        if any(
            not x["opcje"] and x["zrodlo"] == "formularz.json" for x in wynik
        )
        else {}
    )
    if opcje_form:
        for x in wynik:
            if not x["opcje"] and x["zrodlo"] == "formularz.json":
                m = RX_POLE_FORMULARZA.search(x["pytanie"])
                if m and m.group(1) in opcje_form:
                    x["opcje"] = opcje_form[m.group(1)]
    return [
        {**p, "id": id_pytania(p)}
        for p in wynik
        if p["pytanie"] and p["rodzaj"] in teczka.RODZAJE
    ]


def stan_odpowiedzi(kat: Path) -> dict:
    """Zapisany stan odpowiedzi teczki {id: {stan, odpowiedz, propozycja, gdzie, czas}}; uszkodzony plik to pusty stan."""
    plik = Path(kat) / PLIK_STANU
    try:
        d = json.loads(plik.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def zapisz_stan(kat: Path, id_: str, **pola) -> None:
    """Dopisuje stan jednego pytania; zapis atomowy, żeby przerwanie nie zepsuło pliku."""
    stan = stan_odpowiedzi(kat)
    stan[id_] = {**stan.get(id_, {}), **pola, "czas": _teraz()}
    plik = Path(kat) / PLIK_STANU
    fd, tmp = tempfile.mkstemp(dir=plik.parent, prefix=f".{plik.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(stan, f, ensure_ascii=False, indent=1)
        os.replace(tmp, plik)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _teraz() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def pytania_przeniesione(kat: Path) -> set[str]:
    """Identyfikatory pytań obsługiwanych na ekranie oferty jako rozstrzygnięcia."""
    return {r["id_pytania_bazy"] for r in roz.wczytaj(kat) if r.get("id_pytania_bazy")}


def zbierz(stan: st.Stan, wyniki, *, teczki: dict | None = None) -> list[dict]:
    """Oferty z pytaniami: [{tab, wiersz, firma, tytul, stan, pytania}], najpierw te, które czekają na odpowiedź.

    Pytanie niesie stan „nowe”, „propozycja”, „zapisane”, „pominiete” albo „info” (rodzaj tylko do odczytu).
    """
    if teczki is None:
        teczki = teczka.indeks(Path(wyniki))
    oferty = []
    for kolejnosc, s in enumerate(STANY_OFERT):
        for a in stan.aplikacje(s):
            kat = teczki.get((a["tab"], a["wiersz"]))
            try:
                pytania = czytaj_pytania(kat) if kat else []
            except (OSError, UnicodeError):
                # Uszkodzony plik jednej oferty nie powinien blokować listy i liczników panelu.
                continue
            if pytania:
                przeniesione = pytania_przeniesione(kat)
                pytania = [p for p in pytania if p["id"] not in przeniesione]
            if not any(p["rodzaj"] in RODZAJE_OTWARTE for p in pytania):
                continue
            zapisane = stan_odpowiedzi(kat)
            oferty.append(
                {
                    "tab": a["tab"],
                    "wiersz": a["wiersz"],
                    "firma": a["firma"],
                    "tytul": a["tytul"],
                    "stan": s,
                    "_kolejnosc": (kolejnosc, a["zmieniono"]),
                    "pytania": [
                        _z_stanem(p, zapisane.get(p["id"], {})) for p in pytania
                    ],
                }
            )
    oferty.sort(key=lambda o: o["_kolejnosc"][1], reverse=True)
    oferty.sort(key=lambda o: o["_kolejnosc"][0])
    for o in oferty:
        del o["_kolejnosc"]
    return oferty


def _z_stanem(p: dict, z: dict) -> dict:
    if p["rodzaj"] not in RODZAJE_OTWARTE:
        return {**p, "stan": "info", "odpowiedz": "", "propozycja": None, "gdzie": ""}
    return {
        **p,
        "stan": z.get("stan", "nowe"),
        "odpowiedz": z.get("odpowiedz", ""),
        "propozycja": z.get("propozycja"),
        "gdzie": z.get("gdzie", ""),
    }


def licz_czekajace(oferty: list[dict]) -> int:
    return sum(
        p["stan"] in ("nowe", "propozycja")
        for o in oferty if o["stan"] != st.CV_GOTOWE
        for p in o["pytania"]
    )


def znajdz_pytanie(kat: Path, id_: str) -> dict | None:
    """Pytanie teczki o podanym identyfikatorze albo None."""
    return next((x for x in czytaj_pytania(Path(kat)) if x["id"] == id_), None)
