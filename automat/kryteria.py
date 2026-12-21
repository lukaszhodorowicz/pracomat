"""Kryteria przy ofercie: zapisany tryb pracy, lokalna ocena umowy i stawki, wynik modelu."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

from automat import polityka_oceny
from automat.kryteria_kod import (
    BRAK_OPISU,
    BRAK_STAWKI,  # noqa: F401
    MAX_UZASADNIENIE,  # noqa: F401
    ocen_forme_umowy,
    ocen_stawke,
    skroc,
    wiersz_trybu_z_magazynu,
)
from automat.preferencje_trybu import profil
from automat.ustawienia_klucze_profil import KOD_KRAJU

WERDYKTY = ("tak", "nie", "brak")
KOLEJNOSC = tuple(polityka_oceny.NAZWY_KRYTERIOW.values())
KRYTERIA_KODU = ("tryb_pracy", "forma_umowy", "stawka")
DOMYSLNE_PROFILU = {"forma_umowy": [], "waluta_stawki": "PLN", "rozliczenie_stawki": "netto"}


def _lista(wartosc) -> list[str]:
    return [str(x).strip() for x in wartosc if str(x).strip()] if isinstance(wartosc, (list, tuple)) else []


def _prog_stawki(wartosc) -> int:
    if isinstance(wartosc, bool) or wartosc is None or wartosc == "":
        return 0
    try:
        n = int(float(wartosc))
    except (ValueError, TypeError):
        return 0
    return n if n > 0 else 0


def kod_kraju(kandydat: dict | None) -> str:
    """Kod kraju zamieszkania z Profilu (`kraj_kod`) wielkimi literami; brak w pliku = wartość początkowa pola."""
    return str((kandydat or {}).get("kraj_kod") or KOD_KRAJU).strip().upper()


def wczytaj_kandydata(sciezka: Path | str | None) -> dict:
    """Wczytuje `kandydat.toml`; brak pliku albo błąd odczytu daje pusty słownik."""
    if not sciezka:
        return {}
    p = Path(sciezka).expanduser()
    if not p.is_file():
        return {}
    try:
        with open(p, "rb") as f:
            dane = tomllib.load(f)
        return dane if isinstance(dane, dict) else {}
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def aktywne(kandydat: dict | None, mapa=KOLEJNOSC) -> dict[str, dict]:
    """Aktywne kryteria ustawione przez kandydata (klucz → {nazwa, wartosc}); nieustawione pomijane."""
    if not isinstance(kandydat, dict):
        return {}
    pref = kandydat.get("preferencje") or {}
    wynik: dict[str, dict] = {}

    if stanowiska := _lista(pref.get("stanowiska")):
        wynik["stanowisko"] = {"nazwa": "Stanowisko z Twojej listy", "wartosc": stanowiska}
    if pref.get("tryb_pracy"):
        wynik["tryb_pracy"] = {"nazwa": "Tryb pracy", "wartosc": profil(kandydat)["tryby"]}
    if formy := _lista(pref.get("forma_umowy")):
        wynik["forma_umowy"] = {"nazwa": skroc(f"Umowa: {', '.join(formy)}"), "wartosc": formy}
    if prog := _prog_stawki(pref.get("prog_stawki")):
        wynik["stawka"] = {
            "nazwa": "Stawka od Twojego progu",
            "wartosc": prog,
            "waluta": str(pref.get("waluta_stawki") or "PLN").strip().upper(),
            "rozliczenie": str(pref.get("rozliczenie_stawki") or "").strip().lower(),
        }
    klucze = [polityka_oceny.NAZWY_KRYTERIOW.get(nazwa, nazwa) for nazwa in mapa]
    return {k: wynik[k] for k in klucze if k in wynik}


def ocen_kodem(oferta: dict, kandydat: dict | None, *, stawka=None) -> dict[str, dict]:
    """Liczy wyłącznie aktywne kryteria kodu (`tryb_pracy`, `stawka`)."""
    akt = aktywne(kandydat)
    wynik: dict[str, dict] = {}
    if tryb := wiersz_trybu_z_magazynu(oferta):
        wynik["tryb_pracy"] = tryb
    if "forma_umowy" in akt:
        wynik["forma_umowy"] = ocen_forme_umowy(oferta, akt["forma_umowy"]["wartosc"], akt["forma_umowy"]["nazwa"])
    if "stawka" in akt:
        st = akt["stawka"]
        wynik["stawka"] = ocen_stawke(
            oferta, st["wartosc"], st["nazwa"], waluta=st.get("waluta", "PLN"), rozliczenie=st.get("rozliczenie", ""),
            **(stawka or {})
        )
    return wynik


def _norm_werdykt(w) -> str:
    s = str(w or "").strip().lower()
    return s if s in WERDYKTY else "brak"


def zloz(oferta: dict, kandydat: dict | None, z_modelu: dict | list | None = None, *, mapa=KOLEJNOSC, stawka=None) -> list[dict]:
    """Składa listę kryteriów oferty: kod liczy tryb pracy, umowę i stawkę; nieustawione pomija."""
    akt = aktywne(kandydat, mapa)
    if not akt:
        return []
    kod = ocen_kodem(oferta, kandydat, stawka=stawka)
    pozycje = (
        [{"klucz": k, **(v if isinstance(v, dict) else {})} for k, v in z_modelu.items()]
        if isinstance(z_modelu, dict)
        else z_modelu if isinstance(z_modelu, list) else []
    )
    zapisane = {p["klucz"]: p for p in _oczysc_pozycje(pozycje) if p["klucz"] not in KRYTERIA_KODU}
    lista: list[dict] = []
    for kl in akt:
        if kl in kod:
            lista.append(kod[kl])
            continue
        m = zapisane.get(kl)
        lista.append(
            {
                "klucz": kl,
                "nazwa": akt[kl]["nazwa"],
                "werdykt": m["werdykt"] if m else "brak",
                "uzasadnienie": skroc(m["uzasadnienie"]) if m and m.get("uzasadnienie") else BRAK_OPISU,
            }
        )
    return lista


def _oczysc_pozycje(surowe: list) -> list[dict]:
    wynik: list[dict] = []
    for x in surowe:
        if isinstance(x, dict) and (kl := str(x.get("klucz") or "").strip()) in KOLEJNOSC:
            wynik.append({
                "klucz": kl,
                "nazwa": skroc(x.get("nazwa") or kl),
                "werdykt": _norm_werdykt(x.get("werdykt")),
                "uzasadnienie": skroc(x.get("uzasadnienie") or BRAK_OPISU),
            })
    return wynik


def zapisz_json(lista: list[dict] | None) -> str:
    """Serializuje listę kryteriów do zwartego JSON-a do zapisu w magazynie (pusta lista = pusty napis)."""
    czyste = _oczysc_pozycje(lista) if isinstance(lista, list) else []
    return json.dumps(czyste, ensure_ascii=False, separators=(",", ":")) if czyste else ""


def parsuj_json(dane: str | list | None) -> list[dict]:
    """Odczytuje listę kryteriów z JSON-a albo listy; brak albo uszkodzony tekst daje pustą listę."""
    if not dane:
        return []
    if isinstance(dane, str):
        try:
            surowe = json.loads(dane)
        except ValueError:
            return []
    else:
        surowe = dane
    return _oczysc_pozycje(surowe) if isinstance(surowe, list) else []


def z_oferty(oferta: dict | None) -> list[dict]:
    """Odczytuje zapisane kryteria z wiersza oferty (ekran Dziś, strona oferty, wynik magazynu)."""
    if not isinstance(oferta, dict):
        return []
    wyniki = [w for w in parsuj_json(oferta.get("kryteria") or oferta.get("Kryteria")) if w['klucz'] != 'tryb_pracy']
    if tryb := wiersz_trybu_z_magazynu(oferta):
        wyniki.append(tryb)
    return sorted(wyniki, key=lambda w: KOLEJNOSC.index(w['klucz']))


def dla_oferty(kon, tab: int, wiersz: int) -> list[dict]:
    """Odczytuje zapisane kryteria pojedynczej oferty z magazynu ofert (`oferty_magazyn`)."""
    from automat import oferty_magazyn as om  # noqa: PLC0415

    return z_oferty(om.oferta(kon, tab, wiersz))
