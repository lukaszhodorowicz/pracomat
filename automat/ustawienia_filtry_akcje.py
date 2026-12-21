"""Akcje widoku „Filtry” i „Wzorce odsiewu”: przełącznik Jak wspólne/Własne oraz Przywróć domyślne przez wspólny zapis."""

from __future__ import annotations

from automat import ustawienia_kontrolki as ctl
from automat import ustawienia_schemat as us
from automat.ustawienia_klucze_szukanie import PORTALE
from automat.ustawienia_typy import USUN, Klucz
from czujka import konfiguracja as ck

KODY_PORTALI: tuple[str, ...] = tuple(p for p, _ in PORTALE)
ZBIOR_PORTALI: frozenset[str] = frozenset(KODY_PORTALI)


def norm_zrodlo(zrodlo: str) -> str:
    """Normalizuje parametr `?zrodlo=` do poprawnego kodu portalu albo `wspolne`."""
    z = (zrodlo or "").strip()
    return z if z in ZBIOR_PORTALI else "wspolne"


def zrodlo_z_klucza(nazwa: str) -> str:
    """Wyciąga źródło filtrów z nazwy klucza (`portale.<p>.filtry.*` -> `<p>`, inne -> `wspolne`)."""
    czesci = nazwa.split(".")
    if len(czesci) >= 4 and czesci[0] == "portale" and czesci[1] in ZBIOR_PORTALI:
        return czesci[1]
    return "wspolne"


def efektywne_wspolne(dane_c: dict) -> dict:
    """Aktualne wartości filtrów wspólnych (z `czujka.toml` nałożone na domyślne `FILTRY_WSPOLNE`)."""
    wsp = (dane_c.get("filtry") or {}) if isinstance(dane_c, dict) else {}
    return ck.filtry_portalu(wspolne=wsp)


def ma_wlasne_portalu(klucze_portalu, dane_c: dict) -> bool:
    """Czy w `czujka.toml` zapisano przynajmniej jedną własną wartość filtru dla tego portalu."""
    return any(us.pobierz(dane_c, k.sciezka) is not None for k in klucze_portalu)


def domyslna_klucza(k: Klucz):
    """Wartość domyślna klucza dla przycisku „Przywróć domyślne” (własna domyślna albo wspólna domyślna)."""
    if k.domyslna is not None:
        return list(k.domyslna) if isinstance(k.domyslna, list) else k.domyslna
    if k.zakladka == "filtry":
        if k.opcjonalny and k.sciezka[-1] == "firmy_blokowane":
            return []
        dom = ck.FILTRY_WSPOLNE[k.sciezka[-1]]
        return list(dom) if isinstance(dom, list) else dom
    return k.domyslna


def czy_akcja_filtra(adres: str, pola: dict) -> bool:
    """Czy POST zawiera akcję widoku Filtry/Odsiew (`filtr_wspolne`, `filtr_wlasne`, `przywroc_domyslne`)."""
    if adres == "filtry" and ("filtr_wspolne" in pola or "filtr_wlasne" in pola):
        return True
    return adres in ("filtry", "odsiew") and "przywroc_domyslne" in pola


def przygotuj_akcje(adres: str, klucze: tuple, pola: dict, dane: dict) -> tuple[dict, dict, str, str]:
    """Przetwarza akcje przycisków widoku Filtry/Odsiew na `(zmiany, bledy, aktywne_zrodlo, pole_komunikatu)`."""
    akt_z_form = (
        (pola.get("_sekcja") or [""])[-1]
        if adres == "odsiew"
        else norm_zrodlo((pola.get("_zrodlo") or [""])[-1])
    )
    if adres == "filtry" and "filtr_wspolne" in pola:
        portal = (pola.get("filtr_wspolne") or [""])[-1].strip()
        if portal not in ZBIOR_PORTALI:
            return {}, {"_akcja": "nieznane źródło filtrów"}, akt_z_form, ""
        zmiany: dict = {}
        for k in klucze:
            if k.nazwa.startswith(f"portale.{portal}.filtry.") and k.plik in dane:
                if us.pobierz(dane[k.plik], k.sciezka) is not None:
                    zmiany.setdefault(k.plik, {})[k.sciezka] = USUN
        return zmiany, {}, portal, f"tryb.{portal}"

    if adres == "filtry" and "filtr_wlasne" in pola:
        portal = (pola.get("filtr_wlasne") or [""])[-1].strip()
        if portal not in ZBIOR_PORTALI:
            return {}, {"_akcja": "nieznane źródło filtrów"}, akt_z_form, ""
        kl_p = [k for k in klucze if k.nazwa.startswith(f"portale.{portal}.filtry.") and k.plik in dane]
        wsp = efektywne_wspolne(dane.get("C") or {})
        zmiany = {}
        for k in kl_p:
            if us.pobierz(dane[k.plik], k.sciezka) is not None:
                continue
            nazwa_pola = k.sciezka[-1]
            wart = [] if nazwa_pola == "firmy_blokowane" else wsp[nazwa_pola]
            kopia = list(wart) if isinstance(wart, list) else wart
            if isinstance(kopia, list) and not kopia and k.opcjonalny:
                continue
            zmiany.setdefault(k.plik, {})[k.sciezka] = kopia
        if not zmiany and not ma_wlasne_portalu(kl_p, dane.get("C") or {}) and kl_p:
            zmiany.setdefault(kl_p[0].plik, {})[kl_p[0].sciezka] = []
        return zmiany, {}, portal, f"tryb.{portal}"

    if adres in ("filtry", "odsiew") and "przywroc_domyslne" in pola:
        surowe = (pola.get("przywroc_domyslne") or [""])[-1].strip()
        cele = [c.strip() for c in surowe.split(",") if c.strip()]
        mapa = {k.nazwa: k for k in klucze}
        if not cele or any(c not in mapa for c in cele):
            return {}, {"_akcja": "nieznane pole do przywrócenia"}, akt_z_form, ""
        kl_cel = tuple(mapa[c] for c in cele)
        pola_dom = {k.nazwa: ctl.teksty(k, domyslna_klucza(k), None) for k in kl_cel}
        zmiany, bledy = us.zbierz_zmiany(kl_cel, pola_dom, dane)
        akt_zr = zrodlo_z_klucza(cele[0]) if adres == "filtry" else akt_z_form
        return zmiany, bledy, akt_zr, cele[0]

    return {}, {}, akt_z_form, ""

def parametr_zrodla(adres: str, zrodlo: str) -> str:
    if adres == "filtry" and zrodlo not in ("", "wspolne"):
        return f"zrodlo={zrodlo}&"
    if adres == "odsiew" and zrodlo in ("wzorce", "adresy", "alarm_ai", "progi", "triaz", "kanal"):
        return f"sekcja={zrodlo}&"
    return ""
