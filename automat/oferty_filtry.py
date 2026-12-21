"""Parametry wyszukiwania, filtrowania i stronicowania katalogu ofert."""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field, replace
from urllib.parse import urlencode, urlparse

from automat import oferty_sort as osort
from automat import oferty_czas as oczas, oferty_szukaj
from automat.oferty_tryb import TRYBY, tryby_oferty
from automat.oferty_szukaj import normuj as normuj, pasuje_nazwa as pasuje_nazwa, slowa as slowa
from automat.rama import numer_strony
from automat.ocena_wyglad import klasa_oceny, progi_oceny  # noqa: F401 — część interfejsu filtrów i oceny
from automat.strona_karty import NAZWY_PORTALI
from automat.strona_oferty_dzis import dzien_znalezienia  # noqa: F401 — część interfejsu filtrów

NA_STRONE = 50
ROZMIARY_STRONY = (25, NA_STRONE, 100)
KLUCZ_STANU = re.compile(r"[a-z-]{1,40}")
LICZBA_OCENY = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
# sortowanie listy: `?sort=stawka&kierunek=rosnaco`; „data” malejąco (najnowsze) to domyślne i nie trafia do adresu.
SORT_DOMYSLNY = "data"
KOLUMNY_SORTU = osort.KOLUMNY_OFERT
ZADNE_ZRODLA = "zadne"  # `?zrodla=zadne`: człowiek wyłączył wszystkie źródła (brak `portal` oznacza wszystkie)
PROGI_OCENY = (("", "Każda"), ("70", "70+"), ("80", "80+"), ("85", "85+"), ("90", "90+"))
PROGI_WIDOKU = (("", "Wszystkie"), ("90", "90%+"), ("80", "80%+"), ("70", "70%+"), ("ponizej-70", "< 70%"))


# Klucz okresu, etykieta, przesunięcia początku i końca względem dziś.
OKRESY = (
    ("dzis_wczoraj", "Dziś i wczoraj", 1, 0),
    ("dzis", "Dziś", 0, 0),
    ("wczoraj", "Wczoraj", 1, 1),
    ("7dni", "7 dni", 6, 0),
    ("30dni", "30 dni", 29, 0),
    ("wszystkie", "Wszystkie", None, None),
)


def zakres_okresu(klucz: str, dzis: datetime.date) -> tuple[str, str]:
    for k, _, od, do in OKRESY:
        if k == klucz and od is not None:
            return tuple((dzis - datetime.timedelta(days=n)).isoformat() for n in (od, do))
    return "", ""


def portal(o: dict) -> str:
    """Klucz portalu: z kolumny `zrodlo` („czujka:pracuj” → „pracuj”), a bez niej z adresu oferty."""
    zrodlo = str(o.get("zrodlo") or "")
    if ":" in zrodlo:
        return zrodlo.split(":", 1)[1].strip()
    host = urlparse(str(o.get("url") or "")).netloc.lower().removeprefix("www.")
    for klucz in NAZWY_PORTALI:
        if klucz in host.replace("-", "").replace(".", ""):
            return klucz
    return host


def nazwa_portalu(klucz: str) -> str:
    """Nazwa portalu po ludzku („pracuj” → „pracuj.pl”); nieznany klucz zostaje jak jest."""
    return NAZWY_PORTALI.get(klucz, klucz)


def _jeden(zapytanie: dict, klucz: str) -> str:
    return str((zapytanie.get(klucz) or [""])[0]).strip()


def _prog(tekst: str) -> str:
    """Próg oceny 0-100 jako tekst cyfr; cokolwiek innego to brak progu."""
    if tekst == "ponizej-70":
        return tekst
    ok = tekst.isascii() and tekst.isdigit() and len(tekst) <= 3 and int(tekst) <= 100
    return str(int(tekst)) if ok else ""


def _stan(tekst: str) -> str:
    """Klucz stanu z listy `oferty_stan.OPCJE`; nieznany to brak filtra (import w funkcji: oferty_stan zależy od tego modułu)."""
    from automat.oferty_stan import OPCJE, STAN_ALIASY

    kl = STAN_ALIASY.get(tekst, tekst)
    return kl if KLUCZ_STANU.fullmatch(kl) and kl in dict(OPCJE) else ""


def _zakladka(tekst: str) -> str:
    """Klucz zakładki stanu z `oferty_stan.KLUCZE_ZAKLADEK`; nieznany to brak filtra."""
    from automat.oferty_stan import KLUCZE_ZAKLADEK

    klucz = "decyzja" if tekst == "do-decyzji" else tekst
    return klucz if klucz in KLUCZE_ZAKLADEK else ""


def _werdykt(tekst: str) -> str:
    """Klucz oceny automatu słowem z `oferty_magazyn.OCENY_FILTRA`; nieznany to brak filtra (import w funkcji jak w `_stan`)."""
    from automat.oferty_magazyn import OCENA_ALIASY, OCENY_FILTRA

    kl = OCENA_ALIASY.get(tekst, tekst)
    return kl if kl in dict(OCENY_FILTRA) else ""


def ocena_procent(o: dict) -> float:
    """Ocena wstępna oferty w procentach (liczba z biegu albo tekst „75% (mediana z 3, wstępna)”); brak oceny to -1."""
    v = o.get("ocena")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    m = LICZBA_OCENY.search(str(v or ""))
    return float(m.group(1).replace(",", ".")) if m else -1.0


@dataclass(frozen=True)
class Filtry:
    """Stan filtrów ekranu „Wszystkie oferty”; `strona` to numer strony listy (od 1)."""

    q: str = ""
    portal: str = ""  # pojedynczy portal (zgodność ze starszym kodem); źródłem prawdy jest `portale`
    portale: tuple[str, ...] = ()
    od: str = ""  # data „RRRR-MM-DD” albo minuta „RRRR-MM-DDTGG:MM” (Europe/Warsaw), zob. `oferty_czas`
    do: str = ""
    ostatnie: str = ""  # „1h”/„3h” z `oferty_czas.GODZINY` (w adresie `okres=1h`); wyklucza `od`/`do`
    zakladka: str = ""  # klucz z `oferty_stan.ZAKLADKI`
    stan: str = ""  # klucz z `oferty_stan.OPCJE`
    ocena: str = ""  # ocena automatu słowem: klucz z `oferty_magazyn.OCENY_FILTRA`
    ocena_od: str = ""  # próg w procentach, 0-100
    przejrzane: bool = False
    zalegle: bool = False
    bez_zrodel: bool = False  # wszystkie źródła wyłączone: lista jest pusta, dopóki człowiek nie włączy któregoś
    sort: str = ""  # kolumna z `KOLUMNY_SORTU`; pusty tekst to domyślna („data”)
    kierunek: str = ""  # „rosnaco” albo „malejaco”; pusty tekst to pierwszy kierunek kolumny
    strona: int = 1
    tryb: str = ""
    na_stronie: int = NA_STRONE
    teraz: datetime.datetime | None = field(default=None, compare=False, repr=False)  # jedno „teraz” całego ekranu

    def __post_init__(self) -> None:
        if self.teraz is None:
            object.__setattr__(self, "teraz", oczas.teraz_warszawa())
        portale = self.portale or ((self.portal,) if self.portal else ())
        if portale:
            ocz = tuple(dict.fromkeys(str(p).strip()[:100] for p in portale if str(p).strip()))
            object.__setattr__(self, "portale", ocz)
            object.__setattr__(self, "portal", ocz[0] if len(ocz) == 1 else "")
            object.__setattr__(self, "bez_zrodel", False)

    @classmethod
    def z_zapytania(cls, zapytanie: dict, dzis: datetime.date, teraz: datetime.datetime | None = None) -> Filtry:
        """Filtry z `parse_qs` adresu; złe daty i numery stron są pomijane, `dzien=dzis` i `okres` ustawiają zakres."""
        od, do = oczas.chwila(_jeden(zapytanie, "od")), oczas.chwila(_jeden(zapytanie, "do"))
        okres, ostatnie = _jeden(zapytanie, "okres"), ""
        if _jeden(zapytanie, "dzien") == "dzis":
            od = do = dzis.isoformat()
        elif not (od or do):
            ostatnie = oczas.ostatnie(okres)
            od, do = zakres_okresu({"7": "7dni", "30": "30dni"}.get(okres, okres), dzis)
        surowe_portale = tuple(dict.fromkeys(str(p).strip()[:100] for p in (zapytanie.get("portal") or []) if str(p).strip()))
        q = _jeden(zapytanie, "q")
        ocena = _jeden(zapytanie, "ocena")
        sort = osort.z_adresu(_jeden(zapytanie, "sort"), _jeden(zapytanie, "kierunek"), KOLUMNY_SORTU, SORT_DOMYSLNY)
        tryb = _jeden(zapytanie, "tryb")
        rozmiar = _jeden(zapytanie, "na_stronie")
        return cls(
            q=q if oferty_szukaj.ADRES_OGLOSZENIA.fullmatch(q) else q[:200],
            portale=surowe_portale,
            od=od,
            do=do,
            ostatnie=ostatnie,
            zakladka=_zakladka(_jeden(zapytanie, "zakladka")),
            stan=_stan(_jeden(zapytanie, "stan")),
            ocena=_werdykt(ocena),
            ocena_od=_prog(_jeden(zapytanie, "ocena_od") or ocena),
            przejrzane=_jeden(zapytanie, "przejrzane") == "1",
            zalegle=_jeden(zapytanie, "zalegle") == "1",
            bez_zrodel=_jeden(zapytanie, "zrodla") == ZADNE_ZRODLA,
            sort=sort.get("sort", ""),
            kierunek=sort.get("kierunek", ""),
            strona=numer_strony(zapytanie),
            tryb=tryb if tryb in TRYBY else "",
            na_stronie=int(rozmiar) if rozmiar in map(str, ROZMIARY_STRONY) else NA_STRONE,
            teraz=teraz,
        )

    @property
    def aktywne(self) -> bool:
        f = self
        return bool(f.q or f.portale or f.od or f.do or f.ostatnie or f.zakladka or f.stan or f.ocena or f.ocena_od or f.bez_zrodel or f.przejrzane or f.zalegle or f.tryb)

    @property
    def _sort(self) -> tuple[str, bool]:
        return osort.odczytaj(self.sort, self.kierunek, KOLUMNY_SORTU, SORT_DOMYSLNY)

    @property
    def sort_kolumna(self) -> str:
        """Kolumna sortowania: klucz z `KOLUMNY_SORTU`."""
        return self._sort[0]

    @property
    def sort_rosnaco(self) -> bool:
        return self._sort[1]

    def adres_sortu(self, kolumna: str, rosnaco: bool) -> str:
        """Adres tej listy od pierwszej strony, ułożonej po `kolumna` w podanym kierunku (parametry zawsze jawne)."""
        return osort.z_parametrami(self.adres(sort="", kierunek="", strona=1), kolumna, rosnaco)

    def pola(self, bez_q: bool = False) -> list[tuple[str, str]]:
        """Pary (nazwa, wartość) filtrów i sortowania do adresu i ukrytych pól formularza szukania; bez numeru strony."""
        pola: list[tuple[str, str]] = [] if bez_q or not self.q else [("q", self.q)]
        pola += [("portal", p) for p in self.portale]
        if self.bez_zrodel:
            pola.append(("zrodla", ZADNE_ZRODLA))
        for k, v in (
            ("przejrzane", "1" if self.przejrzane else ""),
            ("zalegle", "1" if self.zalegle else ""),
            ("od", self.od),
            ("do", self.do),
            ("okres", self.ostatnie),
            ("zakladka", self.zakladka),
            ("stan", self.stan),
            ("ocena", self.ocena),
            ("ocena_od", self.ocena_od),
            ("tryb", self.tryb),
            ("na_stronie", str(self.na_stronie) if self.na_stronie != NA_STRONE else ""),
        ):
            if v:
                pola.append((k, v))
        return pola + osort.pola(*self._sort, KOLUMNY_SORTU, SORT_DOMYSLNY)

    def pasuje(self, o: dict) -> bool:
        """Oferta w kształcie {tytul, firma, portal, dzien, zakladka, stan_klucz, ocena_klucz, ocena}; brak dnia nie pasuje do filtra dat."""
        if (self.przejrzane and not o.get("lejek")) or (self.zalegle and not o.get("zalegla")):
            return False
        if self.bez_zrodel or (self.portale and o.get("portal") not in self.portale):
            return False
        zakladki = o.get("zakladki")
        if zakladki is None:
            zakladki = (o.get("zakladka", ""),)
        if self.zakladka and self.zakladka not in zakladki:
            return False
        if self.stan and o.get("stan_klucz", "") != self.stan:
            return False
        if self.ocena and o.get("ocena_klucz", "") != self.ocena:
            return False
        if self.tryb and self.tryb not in tryby_oferty(o):
            return False
        if self.ocena_od:
            procent = ocena_procent(o)
            if self.ocena_od == "ponizej-70":
                if not 0 <= procent < 70:
                    return False
            elif procent < int(self.ocena_od):
                return False
        return oczas.pasuje(self.od, self.do, self.ostatnie, o, self.teraz) and oferty_szukaj.pasuje(self.q, o)

    def adres(self, **zmiany) -> str:
        """Adres `/oferty` z tymi filtrami (bez pustych pól i bez strony 1), po zmianach z `zmiany`."""
        if "portal" in zmiany and "portale" not in zmiany:
            p = str(zmiany.pop("portal") or "").strip()
            zmiany["portale"] = (p,) if p else ()
        if "portale" in zmiany:
            zmiany["portal"] = ""
            zmiany.setdefault("bez_zrodel", False)
        f = replace(self, **zmiany)
        pola = f.pola()
        if f.strona > 1:
            pola.append(("strona", str(f.strona)))
        return "oferty" + (f"?{urlencode(pola)}" if pola else "")

    def szybkie(self, dzis: datetime.date) -> list:
        """[(napis, adres, włączony)] grupy przycisków „Kiedy znaleziona”."""
        napisy = {kl: napis for kl, napis, _, _ in OKRESY} | {"wszystkie": "Kiedykolwiek"}
        dni = [(napisy[kl], "", *zakres_okresu(kl, dzis)) for kl in ("wszystkie", "dzis", "7dni", "30dni")]
        zakresy = dni[:1] + [(n, kl, "", "") for kl, n, _ in oczas.GODZINY] + dni[1:]
        return [
            (n, self.adres(od=od, do=do, ostatnie=go, strona=1), (self.od, self.do, self.ostatnie) == (od, do, go))
            for n, go, od, do in zakresy
        ]

    def przelacz_portal(self, klucz: str, wszystkie_portale: list | tuple) -> tuple[bool, str]:
        """(czy_wlaczony, adres_po_kliknieciu) dla chipa źródła `klucz` wśród `wszystkie_portale`.

        Wyłączenie ostatniego włączonego źródła daje pustą listę (`zrodla=zadne`), nie włącza wszystkich.
        """
        if self.bez_zrodel:
            aktywne: set = set()
        else:
            aktywne = set(self.portale) if self.portale else set(wszystkie_portale)
        wl = klucz in aktywne
        nowy_zbior = aktywne - {klucz} if wl else aktywne | {klucz}
        if not nowy_zbior:
            return wl, self.adres(portale=(), bez_zrodel=True, strona=1)
        nowe = () if set(wszystkie_portale) <= nowy_zbior else tuple(p for p in wszystkie_portale if p in nowy_zbior)
        return wl, self.adres(portale=nowe, strona=1)


def strona_listy(lista: list, nr: int, na_stronie: int = NA_STRONE) -> tuple:
    """(oferty na stronie `nr`, liczba stron); numer ponad ostatnią stronę daje ostatnią stronę."""
    stron = max(1, -(-len(lista) // na_stronie))
    nr = min(max(nr, 1), stron)
    return lista[(nr - 1) * na_stronie : nr * na_stronie], stron
