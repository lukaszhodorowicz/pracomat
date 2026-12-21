"""Czyta i sprawdza pliki TOML automatu (automat.toml, systemy.toml); odmawia startu przy brakach.

Ścieżka do automat.toml: argument `--config` albo zmienna CV_MATCH_CONFIG. Poziom 3 bez
niepustego `zgoda_poziom_3` to odmowa startu. Brak pola to komunikat z nazwą pola.
Magazyn ofert: `magazyn = "sqlite"` (domyślnie, plik w `[sqlite]`) albo `"baserow"` (wtedy wymagana sekcja `[baserow]`).
"""

from __future__ import annotations

import os
import re
import sys
import tomllib
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vps"))
import modele_plik  # noqa: E402

from automat import harmonogram, sekret  # noqa: E402 — ten sam moduł czyta modele.toml na serwerze i na Macu
from automat.systemy import System, system_dla_adresu, wczytaj_systemy  # noqa: E402,F401 — wydzielone z tego pliku

ZMIENNA = "CV_MATCH_CONFIG"
STAN_DB_DOMYSLNY = "~/.local/state/cv-automat/stan.db"  # poza katalogami synchronizowanymi
MAGAZYNY = ("sqlite", "baserow")
SQLITE_DOMYSLNE = {
    "plik": "~/.local/state/cv-automat/oferty.db",  # obok stan.db, poza katalogami synchronizowanymi
    "tabele": [625, 624],  # numery „tabel” jak w Baserow: 625 LinkedIn i agregatory, 624 pracuj.pl
}
WYMAGANE_BASEROW = ("baserow.url", "baserow.tabele")
WYMAGANE = (
    "poziom",
    "sciezki.wyniki",
    "strona.bind",
    "strona.port",
    "strona.token",
)
BEZ_LIMITU_CV = 999  # najwyższa wartość pola „Ile CV dziennie piszę”: w praktyce brak limitu
DOMYSLNE = {
    "zgoda_poziom_3": "",
    "magazyn": "sqlite",
    "okno_dni": 7,
    "progi_kolejki": [85, 75],
    "limit_cv_dziennie": 3,
    "kolejka": {"odloz_po_wysylce_do_firmy": True, "limit_dzienny_masowego": 1},
    "prog_masowy": 20,
    "przelom_dnia": "18:00",  # od tej godziny kolejka jest na następny dzień
    "auto_odrzut_powody": ["rola wygasła"],
    "dni_aktualizacji_cv": 30,  # próg dopisku o wieku CV przy duplikacie
    # ile ofert nieocenionych (model nie dał werdyktu) cykl oddaje do ponownego triażu; 0 = ponawianie wyłączone
    # decyzją D-2026-11-17-01 (właściciel: „nie oceniać żadnych zaległych ofert, tylko bieżące”)
    "limit_ponowien_triazu": 0,
}
POTOK_DOMYSLNE = {
    "min_wolna_pamiec_mb": 3000,
    "max_obciazenie": 24,
    "filtry_rownolegle": 1,
    "rundy_poprawek": 2,
    "max_stron_cv": 3, "uklad_pdf": "ats",
    "auto_odrzut_zapis": True,
    "min_dlugosc_opisu": 1500, "min_opis_potoku": 150,
    "prog_oceny": 40,
}
# Faza 3: wysyłka. api_token puste = API wysyłki na stronie wyłączone (404).
WYSYLKA_DOMYSLNE = {
    "api_token": "",
    "milczenie_min": 60,  # dłużej niż agent_s + czekaj_na_potwierdzenie_s
    "z_panelu": False,  # true = przyciski wysyłki w panelu na każdym poziomie (D-2026-11-10-01)
}
STRONA_DOMYSLNE = {"co_postep_s": 2}  # co ile sekund panel odświeża postęp pisania CV (1–60)
AGENT_TRYBY = ("tylko_proponuje", "decyduje_sam")
AGENT_DOMYSLNE = {
    "tryb": "tylko_proponuje",  # domyślnie przy nowej instalacji podpowiedzi w panelu
    "cykle_dziennie": 3,  # dzienny limit pełnych cykli uruchomionych przez API agenta
}
HARMONOGRAM_DOMYSLNE = harmonogram.DOMYSLNE
MODELE_DOMYSLNE = {"dostawca": "claude-cli", "wysilek": "medium", "cv": "claude-opus-5-5", "filtry": "claude-opus-5-5", "research": "claude-sonnet-5-5"}


class BladKonfiguracji(Exception):
    """Konfiguracja niekompletna albo niedozwolona: automat nie startuje."""


@dataclass
class Konfiguracja:
    """Sprawdzone ustawienia automatu: dane z TOML plus wczytane systemy."""

    dane: dict
    systemy: dict = field(default_factory=dict)
    katalog: Path = field(default_factory=Path)
    plik: Path | None = None  # sam plik automat.toml (ekran ustawień zapisuje do niego)

    def __getitem__(self, klucz: str):
        """Wartość pola, także zagnieżdżonego: `kon["baserow.url"]`."""
        return _pole(self.dane, klucz)

    @property
    def poziom(self) -> int:
        return int(self.dane["poziom"])

    @property
    def z_panelu(self) -> bool:
        """Klucz `[wysylka] z_panelu` czytany z automat.toml w chwili użycia (zapis w Ustawieniach działa bez restartu)."""
        return z_panelu_na_biezaco(self)

    @property
    def tabele(self) -> list:
        """Numery tabel ofert wybranego magazynu (`baserow.tabele` albo `sqlite.tabele`)."""
        return list(self.dane["baserow" if self.dane["magazyn"] == "baserow" else "sqlite"]["tabele"])


def z_panelu_na_biezaco(kon) -> bool:
    """`[wysylka] z_panelu` z pliku automat.toml; `kon.dane` (wczytane przy starcie) tylko, gdy pliku nie da się odczytać.

    Panel wczytuje konfigurację raz, a klucz zmienia się w Ustawieniach, więc odczyt z pliku musi być przy każdym użyciu.
    """
    from automat import ustawienia_schemat as us  # noqa: PLC0415 — moduł ustawień importuje ten plik

    try:
        dane, _ = us.wczytaj(us.sciezki_plikow(kon)["A"])
    except (us.BladPliku, AttributeError, TypeError, KeyError):  # brak pliku albo konfiguracja bez ścieżek
        dane = kon.dane
    return bool((dane.get("wysylka") or {}).get("z_panelu", False))


def wysylka_dozwolona(poziom: int, z_panelu: bool = False) -> bool:
    """Jedyny warunek wysyłki z panelu: poziom 2 i wyżej albo `wysylka.z_panelu`; poziom steruje tylko wyborem i CV."""
    return poziom >= 2 or z_panelu


def wysylka_z_panelu(kon) -> bool:
    """To samo co `wysylka_dozwolona`, z konfiguracji (poziom i `[wysylka] z_panelu`)."""
    return wysylka_dozwolona(kon.poziom, kon.z_panelu)


def _pole(dane: dict, klucz: str):
    """Pole o nazwie z kropkami; brak to KeyError z pełną nazwą."""
    cel = dane
    for czesc in klucz.split("."):
        if not isinstance(cel, dict) or czesc not in cel:
            raise KeyError(klucz)
        cel = cel[czesc]
    return cel


def sciezka_pliku(argument: str | None) -> Path:
    """Ścieżka automat.toml z argumentu albo zmiennej środowiska."""
    s = argument or os.environ.get(ZMIENNA)
    if not s:
        raise BladKonfiguracji(
            f"brak ścieżki do automat.toml: podaj --config albo zmienną {ZMIENNA}"
        )
    p = Path(s).expanduser()
    if not p.is_file():
        raise BladKonfiguracji(f"plik konfiguracji nie istnieje: {p}")
    return p


def sprawdz(dane: dict) -> dict:
    """Uzupełnia domyślne i waliduje konfigurację. Konto dostaje własne kopie sekcji domyślnych."""
    wynik = {**deepcopy(DOMYSLNE), **dane}
    wynik["sciezki"] = {
        "stan_db": STAN_DB_DOMYSLNY,
        "repo": str(Path(__file__).resolve().parents[1]),
        **dict(wynik.get("sciezki") or {}),
    }
    wynik["potok"] = {**POTOK_DOMYSLNE, **dict(wynik.get("potok") or {})}
    wynik["modele"] = {**MODELE_DOMYSLNE, **dict(wynik.get("modele") or {})}
    _sprawdz_potok(wynik["potok"])
    dni = wynik["dni_aktualizacji_cv"]
    if isinstance(dni, bool) or not isinstance(dni, int) or dni < 1:
        raise BladKonfiguracji(f"dni_aktualizacji_cv musi być liczbą całkowitą od 1, jest: {dni!r}")
    wynik["wysylka"] = {**WYSYLKA_DOMYSLNE, **dict(wynik.get("wysylka") or {})}
    try:
        api = str(sekret.rozwin(wynik["wysylka"]["api_token"]))  # surowy token albo keychain:/plik:/env:
    except sekret.BladSekretu as e:
        raise BladKonfiguracji(f"wysylka.api_token: {e}") from None
    if not isinstance(wynik["wysylka"]["z_panelu"], bool):
        raise BladKonfiguracji(f"wysylka.z_panelu musi być true albo false, jest: {wynik['wysylka']['z_panelu']!r}")
    wynik["wysylka"]["api_token"] = api
    if api and not re.fullmatch(r"[A-Za-z0-9_-]{24,}", api):
        raise BladKonfiguracji("wysylka.api_token: co najmniej 24 znaki z liter, cyfr, - i _ (albo puste)")
    if wynik["magazyn"] not in MAGAZYNY:
        raise BladKonfiguracji(f"pole magazyn musi być jednym z {MAGAZYNY}, jest: {wynik['magazyn']!r}")
    wynik["sqlite"] = {**SQLITE_DOMYSLNE, **dict(wynik.get("sqlite") or {})}
    wymagane = WYMAGANE + (WYMAGANE_BASEROW if wynik["magazyn"] == "baserow" else ())
    for nazwa in wymagane:
        try:
            _pole(wynik, nazwa)
        except KeyError:
            raise BladKonfiguracji(f"brak pola w automat.toml: {nazwa}") from None
    poziom = wynik["poziom"]
    if isinstance(poziom, bool) or poziom not in (1, 2, 3):
        raise BladKonfiguracji(f"pole poziom musi być 1, 2 albo 3, jest: {poziom!r}")
    if poziom == 3 and not str(wynik["zgoda_poziom_3"]).strip():
        raise BladKonfiguracji(
            "poziom 3 bez zgody: pole zgoda_poziom_3 jest puste, odmowa startu"
        )
    sekcja = "baserow" if wynik["magazyn"] == "baserow" else "sqlite"
    tabele = wynik[sekcja]["tabele"]
    if not isinstance(tabele, list) or not tabele or not all(isinstance(n, int) and not isinstance(n, bool) for n in tabele):
        raise BladKonfiguracji(f"pole {sekcja}.tabele musi być niepustą listą numerów tabel")
    wynik["strona"] = {**STRONA_DOMYSLNE, **dict(wynik.get("strona") or {})}
    wynik["agent"] = {**AGENT_DOMYSLNE, **dict(wynik.get("agent") or {})}
    if wynik["agent"]["tryb"] not in AGENT_TRYBY:
        raise BladKonfiguracji(f"agent.tryb musi być jednym z {AGENT_TRYBY}, jest: {wynik['agent']['tryb']!r}")
    cykle_dz = wynik["agent"]["cykle_dziennie"]
    if isinstance(cykle_dz, bool) or not isinstance(cykle_dz, int) or not 0 <= cykle_dz <= 50:
        raise BladKonfiguracji(f"agent.cykle_dziennie musi być liczbą całkowitą 0–50, jest: {cykle_dz!r}")
    co_p = wynik["strona"]["co_postep_s"]
    if isinstance(co_p, bool) or not isinstance(co_p, int) or not 1 <= co_p <= 60:
        raise BladKonfiguracji(f"strona.co_postep_s musi być liczbą całkowitą 1–60, jest: {co_p!r}")
    token = str(wynik["strona"]["token"])
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,}", token) or token.upper().startswith("ZMIEN"):
        raise BladKonfiguracji(
            "strona.token: co najmniej 20 znaków z liter, cyfr, - i _ (bez /), "
            "wzorcowy ZMIEN-NA-LOSOWY-CIAG nie jest dozwolony"
        )
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(wynik["przelom_dnia"])):
        raise BladKonfiguracji(f"pole przelom_dnia musi mieć postać GG:MM, jest: {wynik['przelom_dnia']!r}")
    try:
        wynik["harmonogram"] = harmonogram.sprawdz(wynik.get("harmonogram"))
    except ValueError as e:
        raise BladKonfiguracji(str(e)) from None
    return wynik


def _sprawdz_potok(p: dict) -> None:
    """Progi sprzętowe i techniczne potoku: liczby dodatnie oraz wartości logiczne."""
    for nazwa in (
        "min_wolna_pamiec_mb",
        "filtry_rownolegle",
        "max_stron_cv",
    ):
        if isinstance(p[nazwa], bool) or not isinstance(p[nazwa], int) or p[nazwa] < 1:
            raise BladKonfiguracji(
                f"potok.{nazwa} musi być liczbą całkowitą dodatnią, jest: {p[nazwa]!r}"
            )
    if not isinstance(p["max_obciazenie"], (int, float)) or p["max_obciazenie"] <= 0:
        raise BladKonfiguracji(
            f"potok.max_obciazenie musi być liczbą dodatnią, jest: {p['max_obciazenie']!r}"
        )
    if not isinstance(p["rundy_poprawek"], int) or not 0 <= p["rundy_poprawek"] <= 3:
        raise BladKonfiguracji("potok.rundy_poprawek musi być liczbą od 0 do 3")
    if isinstance(p["prog_oceny"], bool) or not isinstance(p["prog_oceny"], int) or not 0 <= p["prog_oceny"] <= 100:
        raise BladKonfiguracji(f"potok.prog_oceny musi być liczbą całkowitą od 0 do 100, jest: {p['prog_oceny']!r}")
    if not isinstance(p["auto_odrzut_zapis"], bool):
        raise BladKonfiguracji("potok.auto_odrzut_zapis musi być true albo false")


def modele_z_pliku(katalog: Path, etapy: tuple) -> dict | None:
    """Modele z modele.toml (obok pliku konfiguracji albo CV_MATCH_MODELE): dostawca, wysilek, klucz, etapy.

    Brak pliku to None i jedna linia ostrzeżenia na stderr (modele idą wtedy ze starych sekcji).
    """
    plik = modele_plik.znajdz(katalog_obok=katalog)
    if plik is None:
        print("OSTRZEŻENIE: brak modele.toml, modele idą ze starych sekcji [modele]", file=sys.stderr)
        return None
    try:
        dane = modele_plik.wczytaj(plik)
    except modele_plik.BladPlikuModeli as e:
        raise BladKonfiguracji(str(e)) from e
    wynik = {
        "dostawca": dane["dostawca"],
        "wysilek": dane["wysilek"],
        "klucz": dane["klucz_openai"] if dane["dostawca"] == "openai" else dane["klucz"],
        "cache_promptow": dane["cache_promptow"], **({"ollama_url": dane["ollama_url"]} if dane["dostawca"] == "ollama" else {}),
        **{e: dane["etapy"][e] for e in etapy},
    }
    wynik.update({"filtry_osobno": dane["filtry_osobno"]} if dane.get("filtry_osobno") else {})  # [filtry]
    return wynik


def wczytaj(argument: str | None = None) -> Konfiguracja:
    """Wczytuje automat.toml i systemy.toml (z `sciezki.systemy` albo obok automat.toml)."""
    plik = sciezka_pliku(argument)
    try:
        with open(plik, "rb") as f:
            surowe = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise BladKonfiguracji(f"automat.toml nieczytelny: {e}") from e
    dane = sprawdz(surowe)
    z_pliku = modele_z_pliku(plik.parent, ("cv", "filtry", "research"))
    if z_pliku:
        dane["modele"] = z_pliku
    sys_plik = dane.get("sciezki", {}).get("systemy") or str(plik.parent / "systemy.toml")
    return Konfiguracja(dane, wczytaj_systemy(Path(sys_plik).expanduser()), plik.parent, plik)
