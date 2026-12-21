"""Wczytuje czujka.toml: przełączniki portali, frazy, grupy LinkedIna, magazyn, plik stanu, powiadomienia.

Ustawienia portalu to domyślne z `DOMYSLNE` nałożone przez sekcję `[portale.<nazwa>]` (m.in. `posrednik`: adres pośrednika
sieciowego tego portalu, puste = połączenie bezpośrednie); agregatory dostają wspólne
`[agregatory] frazy` i `okno_h`, jeśli własnych nie podano. Magazyn jest ten sam co w automacie (`magazyn = "sqlite"`
domyślnie, `"baserow"` jako przełącznik), dlatego `kon_magazynu` składa taki sam obiekt konfiguracji, jakiego
oczekuje `automat.magazyn.Magazyn`. Ścieżka pliku: `--config` albo zmienna CV_CZUJKA_CONFIG.
"""

from __future__ import annotations

import os
import tomllib
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from czujka.http import SCHEMATY_POSREDNIKA
from czujka.pula_linkedin import pomin_wycofane, sprawdz_pule

ZMIENNA = "CV_CZUJKA_CONFIG"
STAN_DOMYSLNY = "~/.local/state/cv-automat/czujka-stan.json"
MAGAZYN_DOMYSLNY = {"typ": "sqlite", "plik": "~/.local/state/cv-automat/oferty.db", "tabele": [625, 624]}
FRAZY_AGREGATOROW: list[str] = []  # frazy ustawia kreator albo panel; brak klucza nie szuka niczyjej pracy
AGREGATORY_WSPOLNE = {"okno_h": 48, "frazy": FRAZY_AGREGATOROW}
# Kody pola f_WT i wartości trybu w API LinkedIna.
TRYBY_LISTINGU_LINKEDIN = {"1": "On-site", "2": "Remote", "3": "Hybrid"}

DOMYSLNE = {
    "linkedin": {
        "tabela": 625, "kolejnosc": [], "grupy": {}, "wspolne": {"location": "Poland", "f_E": "4"},
        "zapytan_naraz": 5, "przerwa_po_odmowie_s": 3, "odmow_pod_rzad": 20, "okno_margines_s": 3600, "okno_podloga_s": 7200, "okno_sufit_s": 86400,
        "okno_zasiew_s": 7200,
        "max_stron_na_fraze": 100, "prog_pustych": 0.5, "min_probka": 5,
        "alarm_cisza_biegi": 30, "filtr_czasu": True, "tryb_listingu": "0", "stron_bez_filtra": 3, "dni_bez_filtra": 2,
    },
    "pracuj": {
        "tabela": 624, "dni": 1, "frazy": [],
    },
    "himalayas": {"tabela": 625, "wyniki_na_fraze": 20},
    "jobicy": {"tabela": 625, "wyniki_na_fraze": 50},
    "remoteok": {"tabela": 625},
    "nofluffjobs": {"tabela": 625, "max_stron": 10, "regiony_pobierania": ["pl"]},
    "justjoin": {"tabela": 625, "max_stron": 20},
    "rocketjobs": {"tabela": 625, "max_stron": 6},
    "weworkremotely": {"tabela": 625, "kanaly": [
        "https://weworkremotely.com/remote-jobs.rss",
        "https://weworkremotely.com/categories/remote-product-jobs.rss",
    ]},
    "workingnomads": {"tabela": 625, "limit": 200, "okno_h": 24, "pomijaj_wygasle": True,
        "regiony_pobierania": ["Poland", "Europe", "EMEA", "Anywhere", "Worldwide"]},
    "n8n_zlecenia": {"tabela": 625},
    "euremotejobs": {
        "tabela": 625, "odstep_s": 0.5, "strony_na_fraze": 2, "wyniki_na_strone": 100,
        "prog_starych": 5, "pomin_promowane_w_liczniku_starych": True,
    },
    "remoterocketship": {"tabela": 625, "limit": 40, "odstep_s": 2.0, "regiony_pobierania": ["pl", "worldwide"], "tolerancja_daty_h": 24},
}  # fmt: skip
POWIADOMIENIE_DOMYSLNE = {"plik": "", "webhook_url": "", "max_ofert": 25}
_PLIK_FILTROW = Path(__file__).with_name("filtry_domyslne.toml")
_SUROWE_FILTRY = tomllib.loads(_PLIK_FILTROW.read_text(encoding="utf-8"))
FILTRY_WSPOLNE: dict = dict(_SUROWE_FILTRY["filtry"])
FILTRY_PORTALE: dict = {
    n: dict(v.get("filtry") or {})
    for n, v in (_SUROWE_FILTRY.get("portale") or {}).items()
}
KLUCZE_FILTROW_LICZBY = frozenset(k for k, v in FILTRY_WSPOLNE.items() if isinstance(v, int) and not isinstance(v, bool))
KLUCZE_FILTROW_LISTY = frozenset(k for k, v in FILTRY_WSPOLNE.items() if isinstance(v, list))
WYBORY_FILTROW = {
    "brak_regionu": (("Worldwide", "Worldwide"), ("brak", "Brak danych")),
    "porownywana_stawka": (("gorna", "Górna (z rezerwą dolnej)"), ("dolna", "Dolna (z rezerwą górnej)")),
}
KLUCZE_FILTROW = KLUCZE_FILTROW_LISTY | KLUCZE_FILTROW_LICZBY | WYBORY_FILTROW.keys()


class BladKonfiguracji(Exception):
    """czujka.toml nieczytelny albo niekompletny: czujka nie startuje."""


def _sprawdz_filtry(sekcja: str, surowe) -> dict:
    """Waliduje sekcję filtrów (`[filtry]` albo `[portale.<nazwa>.filtry]`): znane klucze, listy tekstów, nieujemne liczby."""
    if surowe is None:
        return {}
    if not isinstance(surowe, dict):
        raise BladKonfiguracji(f"{sekcja} musi być sekcją klucz = wartość")
    surowe = {k: v for k, v in surowe.items() if k != 'tytul_hybryda'}  # toleruj wycofany klucz
    nieznane = sorted(set(surowe) - KLUCZE_FILTROW)
    if nieznane:
        raise BladKonfiguracji(f"{sekcja}: nieznane klucze {nieznane}; dozwolone: {sorted(KLUCZE_FILTROW)}")
    wynik = {}
    for k, v in surowe.items():
        if k in KLUCZE_FILTROW_LICZBY:
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise BladKonfiguracji(f"{sekcja}.{k} musi być liczbą całkowitą >= 0, jest: {v!r}")
            wynik[k] = v
        elif k in WYBORY_FILTROW:
            if not isinstance(v, str) or v not in dict(WYBORY_FILTROW[k]):
                raise BladKonfiguracji(f"{sekcja}.{k}: wartość spoza listy")
            wynik[k] = v
        else:
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                raise BladKonfiguracji(f"{sekcja}.{k} musi być listą napisów")
            wynik[k] = list(v)
    return wynik


def filtry_portalu(nazwa: str = "", wspolne: dict | None = None, wlasne: dict | None = None) -> dict:
    """Składa filtry źródła i dodaje wspólną listę firm do listy źródła."""
    wsp, wl = wspolne or {}, wlasne or {}
    wynik = {}
    for k in KLUCZE_FILTROW:
        wspolna = wsp.get(k, FILTRY_WSPOLNE[k])
        v = wl.get(k, wspolna)
        if k == "firmy_blokowane" and k in wl:
            v = list(dict.fromkeys([*wspolna, *v]))
        wynik[k] = list(v) if isinstance(v, list) else v
    return wynik


@dataclass
class Ustawienia:
    portale: dict  # nazwa → ustawienia portalu (tylko włączone)
    magazyn: dict
    plik_stanu: Path
    klucze_duplikatu: list | None = None
    powiadomienie: dict = field(default_factory=dict)
    odstep_s: float = 1.0  # domyślny odstęp między zapytaniami do jednego hosta
    kolejnosc_zrodel: list = field(default_factory=list)
    filtry: dict = field(default_factory=dict)  # wspólne filtry z `[filtry]` (domyślne uzupełnione)

    def kon_magazynu(self) -> SimpleNamespace:
        """Obiekt konfiguracji w kształcie, którego oczekuje `automat.magazyn.Magazyn`."""
        m = self.magazyn
        dane = {"magazyn": m["typ"], "auto_odrzut_powody": [], "sqlite": {"plik": m["plik"], "tabele": m["tabele"]}}
        if m["typ"] == "baserow":
            dane["baserow"] = {k: m.get(k, "") for k in ("url", "token_plik", "token_keychain")} | {"tabele": m["tabele"]}
        return SimpleNamespace(dane=dane, tabele=list(m["tabele"]))


def sciezka_pliku(argument: str | None) -> Path:
    s = argument or os.environ.get(ZMIENNA)
    if not s:
        raise BladKonfiguracji(f"brak ścieżki do czujka.toml: podaj --config albo zmienną {ZMIENNA}")
    p = Path(s).expanduser()
    if not p.is_file():
        raise BladKonfiguracji(f"plik konfiguracji nie istnieje: {p}")
    return p


def _portal(nazwa: str, surowe: dict, wspolne: dict, filtry_wspolne: dict) -> dict:
    if nazwa == "linkedin":
        pomin_wycofane(surowe)  # tempo_s i backoff_s: ostrzeżenie „wycofany”, bez wpływu na bieg
    baza = {"wlaczony": True, "posrednik": "", **(wspolne if nazwa not in ("linkedin", "pracuj", "remoterocketship") else {}), **DOMYSLNE[nazwa]}
    if nazwa == "remoterocketship":
        baza["okno_h"] = wspolne["okno_h"]
    ust = {**baza, **{k: v for k, v in surowe.items() if k not in ("wspolne", "filtry")}}
    ust["filtry"] = filtry_portalu(nazwa, filtry_wspolne, _sprawdz_filtry(f"portale.{nazwa}.filtry", surowe.get("filtry")))
    if nazwa == "linkedin":
        ust["wspolne"] = {**DOMYSLNE["linkedin"]["wspolne"], **dict(surowe.get("wspolne") or {})}
        ust['wspolne'].pop('f_WT', None)  # tryb jest sprawdzany po pobraniu w odsiewie
        if ust["tryb_listingu"] not in ("0", *TRYBY_LISTINGU_LINKEDIN):
            raise BladKonfiguracji("portale.linkedin.tryb_listingu: nieznany kod trybu")
        for g in ust["kolejnosc"]:
            if g not in ust["grupy"]:
                raise BladKonfiguracji(f"portale.linkedin: grupa {g!r} z `kolejnosc` nie ma listy fraz w `grupy`")
        if ust["wlaczony"] and not ust["kolejnosc"]:
            raise BladKonfiguracji("portale.linkedin: pusta `kolejnosc` (wypisz grupy fraz albo ustaw wlaczony = false)")
        if blad := sprawdz_pule(ust):
            raise BladKonfiguracji(blad)
        if not isinstance(ust["filtr_czasu"], bool):
            raise BladKonfiguracji("portale.linkedin.filtr_czasu musi być true albo false")
        for pole in ("stron_bez_filtra", "dni_bez_filtra"):
            if isinstance(ust[pole], bool) or not isinstance(ust[pole], int) or ust[pole] < 1:
                raise BladKonfiguracji(f"portale.linkedin.{pole} musi być liczbą całkowitą >= 1")
    _sprawdz_posrednika(nazwa, ust["posrednik"])
    for nazwa_pola in ("frazy",):
        if ust["wlaczony"] and nazwa in ("pracuj", "himalayas", "jobicy", "euremotejobs") and not ust.get(nazwa_pola):
            raise BladKonfiguracji(f"portale.{nazwa}: brak fraz")
    return ust


def _sprawdz_posrednika(nazwa: str, adres) -> None:
    """Pośrednik to pusty tekst (bezpośrednio) albo adres schemat://host:port. Adresu nie powtarzam w błędzie (może mieć hasło)."""
    if not isinstance(adres, str):
        raise BladKonfiguracji(f"portale.{nazwa}.posrednik musi być tekstem (adres albo pusty)")
    if not adres.strip():
        return
    forma = f"portale.{nazwa}.posrednik: oczekuję adresu schemat://host:port, schemat to {', '.join(SCHEMATY_POSREDNIKA)}"
    try:
        c = urllib.parse.urlsplit(adres.strip())
        port = c.port
    except ValueError as e:
        raise BladKonfiguracji(forma) from e
    if c.scheme not in SCHEMATY_POSREDNIKA or not c.hostname or not port:
        raise BladKonfiguracji(forma)


def sprawdz(surowe: dict) -> Ustawienia:
    nieznane = sorted(set(surowe.get("portale") or {}) - set(DOMYSLNE))
    if nieznane:
        raise BladKonfiguracji(f"portale: nieznane nazwy {nieznane}; dozwolone: {sorted(DOMYSLNE)}")
    agregatory = surowe.get("agregatory") or {}
    kolejnosc_zrodel = agregatory.get("kolejnosc_zrodel", [])
    from czujka.zrodla import AGREGATORY

    if not isinstance(kolejnosc_zrodel, list) or any(
        not isinstance(n, str) or n not in AGREGATORY for n in kolejnosc_zrodel
    ) or len(kolejnosc_zrodel) != len(set(kolejnosc_zrodel)):
        raise BladKonfiguracji("agregatory.kolejnosc_zrodel musi zawierać różne nazwy agregatorów")
    wspolne = {**AGREGATORY_WSPOLNE, **agregatory}
    wspolne.pop("kolejnosc_zrodel", None)
    filtry_wspolne = _sprawdz_filtry("filtry", surowe.get("filtry"))
    portale = {}
    for nazwa in DOMYSLNE:
        ust = _portal(nazwa, dict((surowe.get("portale") or {}).get(nazwa) or {}), wspolne, filtry_wspolne)
        if ust["wlaczony"]:
            portale[nazwa] = ust
    magazyn = {**MAGAZYN_DOMYSLNY, **dict(surowe.get("magazyn") or {})}
    if magazyn["typ"] not in ("sqlite", "baserow"):
        raise BladKonfiguracji(f"magazyn.typ musi być \"sqlite\" albo \"baserow\", jest: {magazyn['typ']!r}")
    if not isinstance(magazyn["tabele"], list) or not magazyn["tabele"]:
        raise BladKonfiguracji("magazyn.tabele musi być niepustą listą numerów tabel")
    if magazyn["typ"] == "baserow" and not magazyn.get("url"):
        raise BladKonfiguracji("magazyn.typ = \"baserow\" wymaga magazyn.url")
    for nazwa, ust in portale.items():
        if ust["tabela"] not in magazyn["tabele"]:
            raise BladKonfiguracji(f"portale.{nazwa}.tabela = {ust['tabela']} nie jest na liście magazyn.tabele")
    return Ustawienia(
        portale=portale,
        magazyn=magazyn,
        plik_stanu=Path((surowe.get("stan") or {}).get("plik") or STAN_DOMYSLNY).expanduser(),
        klucze_duplikatu=(surowe.get("wzorce") or {}).get("klucze_duplikatu", {}).get("agregatory"),
        powiadomienie={**POWIADOMIENIE_DOMYSLNE, **dict(surowe.get("powiadomienie") or {})},
        odstep_s=float((surowe.get("http") or {}).get("odstep_s", 1.0)),
        filtry={**FILTRY_WSPOLNE, **filtry_wspolne},
        kolejnosc_zrodel=kolejnosc_zrodel or list(AGREGATORY),
    )


def wczytaj(argument: str | None = None) -> Ustawienia:
    plik = sciezka_pliku(argument)
    try:
        surowe = tomllib.loads(plik.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise BladKonfiguracji(f"czujka.toml nieczytelny: {e}") from e
    return sprawdz(surowe)
