"""Konfiguracja nocnego odsiewu: czyta odsiew.toml, bazę faktów i prompty, ustawia bramę modelu i magazyn; braki zatrzymują start.

Ścieżka do pliku: `--config` albo zmienna CV_MATCH_ODSIEW. Rozdział po naturze informacji
(zasada 1.12.2026): FAKT o kandydacie w bazie faktów, DECYZJA, polityka,
progi i wzorce odsiewu w odsiew.toml (domyślne w `odsiew/wzorce_domyslne.toml`), a w kodzie tylko
wzorce techniczne stron.
Modele: plik modele.toml obok odsiew.toml (albo CV_MATCH_MODELE), jak w reszcie automatu.
Wartości po `wczytaj()` leżą w atrybutach tego modułu (TEKST_BAZY_FAKTOW, PROGI…).
"""

from __future__ import annotations

import datetime
import os
import re
import sys
import tomllib

from automat.polityka_kanalu import DOMYSLNE_KANALU, ODRZUTY_PO_ZWIADZIE
from pathlib import Path
from types import SimpleNamespace

KORZEN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KORZEN / "vps"))
import model as brama_modelu  # noqa: E402 — jedna brama modelu dla całego automatu

ZMIENNA = "CV_MATCH_ODSIEW"
SCIEZKI_DOMYSLNE = {
    "katalog": "~/.local/state/cv-automat/odsiew",  # koszty.jsonl, worek.jsonl, raporty, próby na sucho
}
from odsiew.filtry_zrodla import WYCOFANA_ALTERNATYWA, wczytaj_wzorce_portali  # noqa: E402
from odsiew.wycofane_progi import pomin_limity_tekstu
from odsiew.okno import OKNO_DOMYSLNE_H, okno_godzin  # noqa: E402
from odsiew.opisy_transport import ustawienia_transportu  # noqa: E402
from odsiew.wzorce import (  # noqa: E402
    DOMYSLNE_ALARM_AI,
    DOMYSLNE_PROGI,
    DOMYSLNE_WZORCE,
)

TABELE_DOMYSLNE = [625, 624]  # 625 LinkedIn i agregatory, 624 pracuj.pl

# --- wartości ustawiane przez wczytaj() ---
DANE: dict = {}
DANE_CZUJKI: dict = {}
CZUJKA_TOML = None  # czujka.toml konta (pula i pośrednik LinkedIna w dociąganiu opisów)
KON_AUTOMATU = None
SCIEZKI: dict = {}
KATALOG = Path(".")
KON = SimpleNamespace(
    dane={}, tabele=list(TABELE_DOMYSLNE)
)  # konfiguracja magazynu (automat/magazyn.py)
TABELE = list(TABELE_DOMYSLNE)
TEKST_BAZY_FAKTOW = ""
KANDYDAT: dict = {}
AUTO_ODRZUT_PO_ZWIADZIE = ODRZUTY_PO_ZWIADZIE
RX_NARZEDZIA = re.compile(r"(?!)")
WZORCE: dict[str, list[str]] = {k: list(v) for k, v in DOMYSLNE_WZORCE.items()}
WZORCE_PORTALI: dict = {}
ALARM_AI: dict = {
    "tytul": list(DOMYSLNE_ALARM_AI["tytul"]),
    "tresc": list(DOMYSLNE_ALARM_AI["tresc"]),
    "prog_tresc": int(DOMYSLNE_ALARM_AI["prog_tresc"]),
}
PROG_AI_TRESC = int(DOMYSLNE_ALARM_AI["prog_tresc"])
KONCOWKI_FIRM: list[str] = list(DOMYSLNE_WZORCE["koncowki_firm"])
FIRMY_BLOKOWANE: list[str] = list(DOMYSLNE_WZORCE["firmy_blokowane"])
PROGI: dict = dict(DOMYSLNE_PROGI)
PROG_OPISU = int(DOMYSLNE_PROGI["prog_opisu_znakow"])
DNI_WYGASZENIA = int(DOMYSLNE_PROGI["dni_wygaszenia"])
OKNO_ALTERNATYWY = int(DOMYSLNE_PROGI["okno_alternatywy_znakow"])
OKNO_NOWYCH_H = OKNO_DOMYSLNE_H  # godziny od `Pobrano`; liczy się tylko w biegu z `--tylko-id`
OPISY: dict = {}  # [opisy]: crawl4ai_url, crawl4ai_klucz, flaresolverr_url (puste = zwykłe pobranie)
POLECENIE_POWIADOMIENIA = ""
DZIS = datetime.date.today().isoformat()


def _blad(tekst: str):
    raise SystemExit(f"BŁĄD KONFIGURACJI: {tekst}")


def _sprawdz_wzorce(surowe) -> dict[str, list[str]]:
    """Waliduje sekcję `[wzorce]` i uzupełnia brakujące klucze wartościami z `wzorce_domyslne.toml`."""
    wynik = {k: list(v) for k, v in DOMYSLNE_WZORCE.items()}
    if surowe is None:
        return wynik
    if not isinstance(surowe, dict):
        _blad("[wzorce] w odsiew.toml musi być sekcją klucz = lista")
    dodatkowe = {k for k, v in DOMYSLNE_KANALU.items() if isinstance(v, list)}
    wycofane = {'formulki_cytatu', 'trener_wyjatki', 'klucze_duplikatu', WYCOFANA_ALTERNATYWA}
    nieznane = sorted(set(surowe) - set(DOMYSLNE_WZORCE) - dodatkowe - wycofane)
    if nieznane:
        _blad(f"[wzorce]: nieznane klucze {nieznane}; dozwolone: {sorted(DOMYSLNE_WZORCE)}")
    for k, v in surowe.items():
        if k in wycofane:
            continue
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            _blad(f"[wzorce].{k} musi być listą napisów")
        wynik[k] = list(v)
    return wynik


def _sprawdz_alarm_ai(surowe) -> dict:
    """Waliduje sekcję `[alarm_ai]` (listy `tytul`, `tresc` i próg `prog_tresc`)."""
    wynik = {
        "tytul": list(DOMYSLNE_ALARM_AI["tytul"]),
        "tresc": list(DOMYSLNE_ALARM_AI["tresc"]),
        "prog_tresc": int(DOMYSLNE_ALARM_AI["prog_tresc"]),
    }
    if surowe is None:
        return wynik
    if not isinstance(surowe, dict):
        _blad("[alarm_ai] w odsiew.toml musi być sekcją klucz = wartość")
    nieznane = sorted(set(surowe) - set(DOMYSLNE_ALARM_AI))
    if nieznane:
        _blad(f"[alarm_ai]: nieznane klucze {nieznane}; dozwolone: {sorted(DOMYSLNE_ALARM_AI)}")
    for k in ("tytul", "tresc"):
        if k in surowe:
            v = surowe[k]
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                _blad(f"[alarm_ai].{k} musi być listą napisów")
            wynik[k] = list(v)
    if "prog_tresc" in surowe:
        v = surowe["prog_tresc"]
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            _blad(f"[alarm_ai].prog_tresc musi być liczbą całkowitą >= 0, jest: {v!r}")
        wynik["prog_tresc"] = v
    return wynik


def _prog_int(progi: dict, klucz: str, minimum: int = 0) -> int:
    v = progi.get(klucz, DOMYSLNE_PROGI[klucz])
    if isinstance(v, bool) or not isinstance(v, int) or v < minimum:
        _blad(f"[progi].{klucz} musi być liczbą całkowitą >= {minimum}, jest: {v!r}")
    return v


def _magazyn(dane: dict) -> SimpleNamespace:
    """Konfiguracja magazynu jak w automat.toml: `magazyn` sqlite (domyślnie) albo baserow z sekcją [baserow]."""
    rodzaj = str(dane.get("magazyn") or "sqlite")
    if rodzaj not in ("sqlite", "baserow"):
        _blad(f"magazyn = {rodzaj!r}; dozwolone: sqlite, baserow")
    sqlite = {
        "plik": "~/.local/state/cv-automat/oferty.db",
        "tabele": TABELE_DOMYSLNE,
        **(dane.get("sqlite") or {}),
    }
    baserow = dict(dane.get("baserow") or {})
    if rodzaj == "baserow" and not (baserow.get("url") and baserow.get("tabele")):
        _blad("magazyn = baserow wymaga sekcji [baserow] z polami url i tabele")
    tabele = [int(t) for t in (baserow if rodzaj == "baserow" else sqlite)["tabele"]]
    return SimpleNamespace(
        dane={
            "magazyn": rodzaj,
            "sqlite": sqlite,
            "baserow": baserow,
            "auto_odrzut_powody": [],
        },
        tabele=tabele,
    )


def wczytaj(sciezka: str | None = None, *, sciezka_automatu: str | None = None) -> None:
    """Czyta ustawienia odsiewu i bazę faktów oraz wspólną konfigurację modeli."""
    global DANE, DANE_CZUJKI, CZUJKA_TOML, KON_AUTOMATU, SCIEZKI, KATALOG, KON, TABELE, TEKST_BAZY_FAKTOW, KANDYDAT
    global RX_NARZEDZIA, WZORCE, WZORCE_PORTALI, ALARM_AI, PROG_AI_TRESC
    global KONCOWKI_FIRM, FIRMY_BLOKOWANE
    global PROGI, PROG_OPISU, DNI_WYGASZENIA, OKNO_NOWYCH_H
    global OKNO_ALTERNATYWY
    global OPISY, POLECENIE_POWIADOMIENIA, DZIS, AUTO_ODRZUT_PO_ZWIADZIE
    sciezka = sciezka or os.environ.get(ZMIENNA, "")
    if not sciezka:
        _blad(
            f"podaj --config <odsiew.toml> albo zmienną {ZMIENNA} (wzór: config/przyklad/odsiew.toml)"
        )
    plik = Path(sciezka).expanduser()
    try:
        with open(plik, "rb") as f:
            DANE = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        _blad(f"nie da się wczytać {plik}: {e}")
    pomin_limity_tekstu(DANE)
    AUTO_ODRZUT_PO_ZWIADZIE = (DANE.get("odsiew") or {}).get("auto_odrzut_po_zwiadzie", ODRZUTY_PO_ZWIADZIE)
    if not isinstance(AUTO_ODRZUT_PO_ZWIADZIE, (list, tuple)) or any(
        p not in ODRZUTY_PO_ZWIADZIE for p in AUTO_ODRZUT_PO_ZWIADZIE
    ):
        _blad("[odsiew].auto_odrzut_po_zwiadzie przyjmuje listę przyczyn: wygasla, blokada_geo")
    SCIEZKI = {**SCIEZKI_DOMYSLNE, **(DANE.get("sciezki") or {})}
    from automat import kryteria as _kryteria  # noqa: PLC0415

    kandydat_sciezka = ''
    czujka_sciezka = plik.with_name('czujka.toml')
    KON_AUTOMATU = plik.with_name('automat.toml')
    if sciezka_automatu:
        from automat import konfiguracja, ustawienia_schemat

        KON_AUTOMATU = konfiguracja.wczytaj(sciezka_automatu)
        sciezki_konta = ustawienia_schemat.sciezki_plikow(KON_AUTOMATU)
        kandydat_sciezka = sciezki_konta['K']
        czujka_sciezka = sciezki_konta['C']
    from automat import baza_czytaj, baza_tekst, dane as dane_kandydata

    ustawienia_danych = KON_AUTOMATU["sciezki"] if sciezka_automatu else SCIEZKI
    katalog_danych = dane_kandydata.katalog(ustawienia_danych, KON_AUTOMATU["sciezki.repo"] if sciezka_automatu else KORZEN)
    try:
        TEKST_BAZY_FAKTOW = baza_tekst.wczytaj(katalog_danych)
    except (baza_czytaj.BladBazy, OSError) as e:
        _blad(f"nie da się wczytać bazy faktów {katalog_danych / 'baza-nowa'}: {e}")
    CZUJKA_TOML = czujka_sciezka
    DANE_CZUJKI = tomllib.loads(czujka_sciezka.read_text(encoding='utf-8')) if czujka_sciezka.is_file() else {}
    KANDYDAT = _kryteria.wczytaj_kandydata(kandydat_sciezka or (plik.parent / "kandydat.toml"))
    KATALOG = Path(SCIEZKI["katalog"]).expanduser()
    KATALOG.mkdir(parents=True, exist_ok=True)
    KON = _magazyn(DANE)
    TABELE = list(KON.tabele)

    narzedzia = [
        str(n).strip() for n in DANE.get("narzedzia_bez_odrzutu", []) if str(n).strip()
    ]
    # D-2026-08-07-11: nazwy krótkich narzędzi muszą być osobnymi słowami. Bez granic
    # Granice słów zapobiegają dopasowaniu nazwy wewnątrz dłuższego wyrazu.
    # Pusta lista (krok 4 kreatora pominięty) nie dopasowuje żadnego cytatu.
    RX_NARZEDZIA = re.compile(
        r"(?<!\w)(?:"
        + "|".join(re.escape(n) for n in narzedzia)
        + r")(?!\w)",
        re.I,
    ) if narzedzia else re.compile(r"(?!)")

    WZORCE = _sprawdz_wzorce(DANE.get("wzorce"))
    WZORCE_PORTALI = wczytaj_wzorce_portali(DANE.get('wzorce_portali'), _sprawdz_wzorce, _blad)
    ALARM_AI = _sprawdz_alarm_ai(DANE.get("alarm_ai"))
    PROG_AI_TRESC = int(ALARM_AI["prog_tresc"])
    KONCOWKI_FIRM = list(WZORCE["koncowki_firm"])
    FIRMY_BLOKOWANE = list(WZORCE["firmy_blokowane"])

    PROGI = {**DOMYSLNE_PROGI, **dict(DANE.get("progi") or {})}
    for klucz in ("dociagnij_opis_ponizej", "limit_opisow_linkedin"):
        _prog_int(PROGI, klucz)
    _prog_int(PROGI, "min_pobrany_opis", minimum=1)
    # próg treści, poniżej którego oferta NIE idzie do modelu, tylko dostaje DO_POTWIERDZENIA
    # (D-2026-07-28-04). 400, bo pracuj.pl zapisuje ucięty opis (mediana 246 zn.) — na trzech
    # zdaniach model wydawał twarde odrzuty. Zasada: bez pełnej treści nigdy ODRZUC.
    PROG_OPISU = _prog_int(PROGI, "prog_opisu_znakow", minimum=0)
    # wiek liczony z `Pobrano` (ISO), NIE z `Posted` (bywa „6 hours ago")
    DNI_WYGASZENIA = _prog_int(PROGI, "dni_wygaszenia", minimum=1)
    OKNO_ALTERNATYWY = _prog_int(PROGI, "okno_alternatywy_znakow", minimum=0)
    try:
        OKNO_NOWYCH_H = okno_godzin(PROGI)
    except ValueError as e:
        _blad(str(e))
    OPISY = ustawienia_transportu(DANE)
    POLECENIE_POWIADOMIENIA = str(
        (DANE.get("powiadomienie") or {}).get("polecenie") or ""
    ).strip()
    DZIS = datetime.date.today().isoformat()

    # Wspólne modele i limit agentów 3b z [model] odsiewu.
    brama_modelu.skonfiguruj_z_plikow(
        {"model": DANE.get("model") or {}}, str(plik.parent), sciezka_automatu=sciezka_automatu
    )
