"""Filtry ekranu Dziś (`/`) oparte o parametry adresu: szukanie, chipy źródeł, próg oceny, okno czasu i wybór oferty.

Wszystkie filtry działają czystym GET bez list rozwijanych `<select>` i bez wymaganego JavaScriptu. Parametry:
- `q` — szukanie całych słów w stanowisku albo firmie (`oferty_filtry.pasuje_nazwa`),
- `zrodlo` (oraz alias `portal`) — wybrane źródła; brak parametru oznacza wszystkie aktywne, `_brak` oznacza wyłączone wszystkie,
- `ocena_od` — minimalna ocena w procentach (`70`, `80`, `85` lub dowolna liczba 0–100),
- `kiedy` — `dzis_wczoraj` (domyślnie, gdy parametru brak), `dzis`, `wczoraj`, `7dni` (alias `7`) albo `wszystkie`,
- `oferta` — wybrana oferta w formacie `<tab>-<id>` (np. `625-101`),
- `sort` i `kierunek` — kolejność listy: `ocena` (domyślnie, najwyższa na górze), `data`, `stawka`, `firma`, `zrodlo`;
  kierunek `rosnaco` albo `malejaco`. Oferty bez wartości (bez oceny, bez stawki) są zawsze na końcu.
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, replace
from urllib.parse import urlencode

from automat import oferty_filtry as of
from automat import oferty_sort as osort
from automat.strona_karty import NAZWY_PORTALI

PROGI = of.PROGI_OCENY
KIEDY_DOMYSLNE = "dzis_wczoraj"
KIEDY_WSZYSTKIE = "wszystkie"
OKRESY = tuple((k, n) for k, n, _, _ in of.OKRESY)
SORT_DOMYSLNY = "ocena"
KOLUMNY_SORTU = osort.kolumny(
    osort.Kolumna("ocena", "Ocena", False, "Najniższa ocena na górze, oferty bez oceny na końcu.", "Najwyższa ocena na górze."),
    osort.Kolumna("data", "Data znalezienia", False, "Najdawniej znalezione na górze.", "Ostatnio znalezione na górze."),
    osort.Kolumna(
        "stawka", "Stawka", False,
        "Najniższe stawki na górze, oferty bez stawki na końcu.", "Najwyższe stawki na górze, oferty bez stawki na końcu.",
    ),
    osort.Kolumna("firma", "Firma", True, "Firmy od A do Z.", "Firmy od Z do A."),
    osort.Kolumna("zrodlo", "Źródło", True, "Źródła od A do Z.", "Źródła od Z do A."),
)
# kolumna -> wartość, po której układa się karty (None = brak wartości, na koniec)
KLUCZE_SORTU = {
    "ocena": lambda o: o["ocena_num"] if o.get("ocena_num", -1.0) >= 0 else None,
    "data": lambda o: osort.czas_sortu(o.get("pobrano") or o.get("dzien")),
    "stawka": osort.stawka_liczba,
    "firma": lambda o: of.normuj(str(o.get("firma") or "").strip()) or None,
    "zrodlo": lambda o: of.normuj(of.nazwa_portalu(o.get("portal", ""))) or None,
}
BRAK_ZRODEL = "_brak"
WZOR_OFERTY = re.compile(r"\d+-\d+")

KOLORY_PORTALI: dict[str, str] = {
    "linkedin": "#0a66c2",
    "pracuj": "#e6007e",
    "nofluffjobs": "#2b7a3b",
    "justjoin": "#ec4899",
    "rocketjobs": "#f97316",
    "himalayas": "#6366f1",
    "jobicy": "#0ea5e9",
    "remoteok": "#10b981",
    "weworkremotely": "#dc2626",
    "workingnomads": "#0284c7",
    "euremotejobs": "#2563eb",
    "remoterocketship": "#7c3aed",
    "n8n_zlecenia": "#ea580c",
}

_NAZWA_NA_KLUCZ: dict[str, str] = {
    **{k.casefold(): k for k in NAZWY_PORTALI},
    **{v.casefold(): k for k, v in NAZWY_PORTALI.items()},
    "no fluff jobs": "nofluffjobs",
    "nofluffjobs": "nofluffjobs",
    "justjoin": "justjoin",
    "just join it": "justjoin",
    "pracuj.pl": "pracuj",
}


def norm_zrodlo(wartosc: str) -> str:
    """Zamienia klucz albo ludzką nazwę portalu („pracuj.pl”, „LinkedIn”) na klucz kanoniczny."""
    s = str(wartosc or "").strip()
    if not s:
        return ""
    if s == BRAK_ZRODEL:
        return BRAK_ZRODEL
    low = s.casefold()
    if low in _NAZWA_NA_KLUCZ:
        return _NAZWA_NA_KLUCZ[low]
    zwarty = low.replace(" ", "").replace("-", "")
    for kl, nazwa in NAZWY_PORTALI.items():
        if zwarty in (kl, nazwa.casefold().replace(" ", "").replace("-", "")):
            return kl
    return low[:100]


def kolor_portalu(klucz: str) -> str:
    """Kolor kropki na chipie źródła dla danego portalu."""
    return KOLORY_PORTALI.get(klucz, "#066fd1")


def _jeden(zapytanie: dict, klucz: str) -> str:
    wart = zapytanie.get(klucz)
    if not wart:
        return ""
    return str(wart[0] if isinstance(wart, (list, tuple)) else wart).strip()


def _kiedy(tekst: str) -> str:
    t = tekst.strip().lower()
    t = {"dziś": "dzis", "7": "7dni", "30": "30dni", "wszystko": "wszystkie"}.get(t, t)
    return t if t in dict(OKRESY) else KIEDY_DOMYSLNE


def _prog(tekst: str) -> str:
    t = tekst.strip()
    if t.isascii() and t.isdigit() and len(t) <= 3:
        n = int(t)
        if 0 < n <= 100:
            return str(n)
    return ""


def _zrodla_z_zapytania(zapytanie: dict) -> tuple[tuple[str, ...], bool]:
    surowe: list[str] = []
    for klucz in ("zrodlo", "portal"):
        wart = zapytanie.get(klucz)
        if not wart:
            continue
        elementy = wart if isinstance(wart, (list, tuple)) else [wart]
        for elem in elementy:
            for czesc in str(elem).split(","):
                n = norm_zrodlo(czesc)
                if n:
                    surowe.append(n)
    if not surowe:
        return (), False
    if BRAK_ZRODEL in surowe:
        return (), True
    unikalne = tuple(dict.fromkeys(surowe))
    return unikalne, False


@dataclass(frozen=True)
class FiltryDzis:
    """Stan filtrów ekranu Dziś odczytany z parametrów URL."""

    q: str = ""
    zrodla: tuple[str, ...] = ()
    zrodla_brak: bool = False
    ocena_od: str = ""
    kiedy: str = KIEDY_DOMYSLNE
    oferta: str = ""
    sort: str = ""  # kolumna z `KOLUMNY_SORTU`; pusty tekst to domyślna („ocena”)
    kierunek: str = ""  # „rosnaco” albo „malejaco”; pusty tekst to pierwszy kierunek kolumny

    @classmethod
    def z_zapytania(cls, zapytanie: dict | None) -> FiltryDzis:
        zap = zapytanie or {}
        zrodla, zrodla_brak = _zrodla_z_zapytania(zap)
        of_raw = _jeden(zap, "oferta")
        oferta = of_raw if WZOR_OFERTY.fullmatch(of_raw) else ""
        sort = osort.z_adresu(_jeden(zap, "sort"), _jeden(zap, "kierunek"), KOLUMNY_SORTU, SORT_DOMYSLNY)
        return cls(
            q=_jeden(zap, "q")[:200],
            zrodla=zrodla,
            zrodla_brak=zrodla_brak,
            ocena_od=_prog(_jeden(zap, "ocena_od")),
            kiedy=_kiedy(_jeden(zap, "kiedy")),
            oferta=oferta,
            sort=sort.get("sort", ""),
            kierunek=sort.get("kierunek", ""),
        )

    @property
    def _sort(self) -> tuple[str, bool]:
        return osort.odczytaj(self.sort, self.kierunek, KOLUMNY_SORTU, SORT_DOMYSLNY)

    @property
    def sort_kolumna(self) -> str:
        return self._sort[0]

    @property
    def sort_rosnaco(self) -> bool:
        return self._sort[1]

    def posortuj(self, lista: list) -> list:
        """Karty (wejście: najwyższa ocena na górze) w kolejności z adresu; remis zostaje w kolejności wejściowej."""
        if self._sort == (SORT_DOMYSLNY, False):
            return lista
        return osort.uloz(lista, KLUCZE_SORTU[self.sort_kolumna], self.sort_rosnaco)

    def adres_sortu(self, kolumna: str, rosnaco: bool) -> str:
        """Adres ekranu Dziś z tymi filtrami, ułożonego po `kolumna` w podanym kierunku (parametry zawsze jawne)."""
        return osort.z_parametrami(self.adres(sort="", kierunek=""), kolumna, rosnaco)

    @property
    def aktywne(self) -> bool:
        return bool(self.q or self.zrodla or self.zrodla_brak or self.ocena_od or self.kiedy != KIEDY_DOMYSLNE)

    def czy_zrodlo_aktywne(self, klucz: str) -> bool:
        if self.zrodla_brak:
            return False
        if not self.zrodla:
            return True
        return klucz in self.zrodla

    def pasuje(self, o: dict, dzis: datetime.date, *, bez_oceny: bool = False) -> bool:
        """Czy oferta przechodzi filtry; `bez_oceny` pomija próg oceny (oferty do potwierdzenia nie mają oceny)."""
        if not self.czy_zrodlo_aktywne(o.get("portal", "")):
            return False
        if self.ocena_od and not bez_oceny:
            oc = o.get("ocena_num", -1.0)
            if oc < int(self.ocena_od):
                return False
        if self.kiedy != KIEDY_WSZYSTKIE:
            dzien = o.get("dzien") or ""
            od, do = of.zakres_okresu(self.kiedy, dzis)
            if (dzien or self.kiedy != KIEDY_DOMYSLNE) and not od <= dzien <= do:
                return False
        return of.pasuje_nazwa(self.q, o.get("tytul", ""), o.get("firma", ""))

    def parametry(self, bez_q: bool = False) -> list[tuple[str, str]]:
        """Lista par (nazwa, wartość) dla linków i ukrytych pól formularza szukania."""
        pola: list[tuple[str, str]] = []
        if not bez_q and self.q:
            pola.append(("q", self.q))
        if self.zrodla_brak:
            pola.append(("zrodlo", BRAK_ZRODEL))
        else:
            for z in self.zrodla:
                pola.append(("zrodlo", z))
        if self.ocena_od:
            pola.append(("ocena_od", self.ocena_od))
        if self.kiedy != KIEDY_DOMYSLNE:
            pola.append(("kiedy", self.kiedy))
        if self.oferta:
            pola.append(("oferta", self.oferta))
        return pola + osort.pola(*self._sort, KOLUMNY_SORTU, SORT_DOMYSLNY)

    def adres(self, **zmiany) -> str:
        """Względny adres ekranu Dziś (`./` albo `./?...`) po zastosowaniu `zmiany`."""
        nowe = replace(self, **zmiany)
        pola = nowe.parametry()
        return "./" + (f"?{urlencode(pola)}" if pola else "")

    def adres_przelacz_zrodlo(self, klucz: str, wszystkie_klucze: list[str]) -> str:
        """Adres po kliknięciu chipu źródła `klucz` (włącz / wyłącz jak w makiecie DzisTabler)."""
        wszystkie = list(dict.fromkeys(wszystkie_klucze))
        if self.zrodla_brak:
            teraz: set[str] = set()
        elif not self.zrodla:
            teraz = set(wszystkie)
        else:
            teraz = set(self.zrodla)
        if klucz in teraz:
            teraz.discard(klucz)
        else:
            teraz.add(klucz)
        if not teraz:
            return self.adres(zrodla=(), zrodla_brak=True, oferta="")
        if wszystkie and set(wszystkie) <= teraz:
            return self.adres(zrodla=(), zrodla_brak=False, oferta="")
        uporzadkowane = tuple(k for k in wszystkie if k in teraz) + tuple(
            sorted(k for k in teraz if k not in wszystkie)
        )
        return self.adres(zrodla=uporzadkowane, zrodla_brak=False, oferta="")

