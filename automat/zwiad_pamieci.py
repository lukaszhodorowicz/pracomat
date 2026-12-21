"""Szukanie adresu oferty z pamięcią tablic firm: najpierw zapamiętana tablica, potem skrypt, na końcu ChatGPT.

Automat nie robi drugi raz pracy, której wynik już ma (D-2026-12-16-07). Każdy adres, z tablicy, ze skryptu i od
ChatGPT, zostaje adresem oferty i trafia do pamięci tylko po potwierdzeniu konkretnego stanowiska i firmy na stronie
ogłoszenia (`sprawdz_link`); tablica, lista, wyszukiwarka ani strona ogólna nigdy nie są adresem oferty. Brak
potwierdzenia to „nie znaleziono” bez adresu i bez systemu. Sprzeczność (formularz innej roli, ta rola u innej firmy)
zatrzymuje szukanie: wynik niesie dowody w `spor_kanalu`, a krok zakłada pytanie z przyciskami (zasada 3).
Tablica, której już nie ma (404/410 samej tablicy) albo która należy do innej firmy, znika z pamięci; chwilowy błąd
sieci i 404 pomocniczego API jej nie ruszają. Gdy na tablicy brak stanowiska, ChatGPT dostaje jej adres jako punkt
startu. Każdy wynik niesie grupę (`pamiec`, `skrypt`, `chatgpt`, `brak`) i czas do podsumowania kroku w Dzienniku.
"""

from __future__ import annotations

import time
from contextlib import nullcontext

from automat import pamiec_tablic, tablice_ats
from automat.dopasowanie_kanalu import host, ta_sama_firma
from automat.tablice_adresy import potwierdzony, spor  # noqa: F401 — wspólne ze skryptem bin/zwiad-kanal-bez-ai.py

GRUPY = ("pamiec", "skrypt", "chatgpt", "brak")
OPIS_GRUP = {"pamiec": "z pamięci", "skrypt": "ze skryptu", "chatgpt": "od ChatGPT", "brak": "bez wyniku"}
# Udany odczyt wykazu: (system, tablica, pobierz, tytuł) -> (chwila, Wykaz). Systemy z pełnym wykazem (bez szukania
# po tytule) czytają go raz na serię ofert firmy, bo publiczne wykazy (np. Workable) odpowiadają 429 na powtórki.
_ODCZYTANE: dict = {}
_WYKAZ_PELNY = {"Workable", "Greenhouse", "Lever", "Ashby", "Recruitee", "Breezy HR", "BambooHR"}
WAZNOSC_ODCZYTU_S = 900
POLA_SPORU = ("adres", "adres_wejsciowy", "powod", "tytul", "firma", "sprzeczny_formularz", "wymaga_potwierdzenia",
              "rola_zgodna", "ma_formularz", "zwiad_api")


def podobna_firma(firma: str, z_tablicy: str) -> bool:
    """Czy nazwa podana przez tablicę to ta sama firma: pełna nazwa jednej mieści się w drugiej.

    Jeden wspólny wyraz nie wystarcza („Kestrel Robotics” ≠ „Orla Robotics”); różnią się tylko formy prawne i dopiski.
    """
    from odsiew.bramki import _slowa_normalizacji

    if ta_sama_firma(firma, z_tablicy):
        return True
    a, b = pamiec_tablic.klucz_firmy(firma).split(), pamiec_tablic.klucz_firmy(z_tablicy).split()
    if not a or not b:
        return not b  # tablica bez nazwy nie świadczy o innej firmie
    krotsza, dluzsza = sorted((a, b), key=len)
    return set(krotsza) <= set(dluzsza) or "".join(a) in "".join(_slowa_normalizacji(z_tablicy)) \
        or "".join(b) in "".join(a)


def wynik_sporu(o: dict, w: dict) -> dict:
    """Wynik bez adresu oferty z dowodami sporu (adres strony, powód, rola i firma ze strony) do pytania."""
    dowody = {p: w[p] for p in POLA_SPORU if w.get(p) not in (None, "", [], {})}
    return {"id": o.get("id"), "kanal_url": None, "ats": None, "zyje": "NIEPEWNE", "geo": "NIEPEWNE",
            "dowody": (w.get("dowody") or [])[:5], "spor_kanalu": dowody,
            "uwagi": f"adres do potwierdzenia: {str(w.get('powod') or 'sprzeczna strona ogłoszenia')[:160]}"}


def nie_znaleziono(k: dict | None, powod: str) -> dict:
    """„Nie znaleziono”: bez adresu i bez systemu; ocena żywotności i kraju z ogłoszenia zostaje."""
    return {**(k or {}), "kanal_url": None, "ats": None, "uwagi": powod}


def _domeny(wpis: dict) -> tuple:
    """Host tablicy należącej do firmy jest jej domeną, chyba że to wspólny host systemu z kontem w ścieżce."""
    h = host(wpis.get("tablica") or "")
    return () if not h or h in tablice_ats._KONTO_W_SCIEZCE else (h,)


def czytaj_raz(system: str, tablica: str, tytul: str, *, pobierz, wyslij=None, crawl=None, zegar=time.monotonic):
    """`tablice_ats.czytaj` z pamięcią udanego odczytu na 15 min; błąd i 404 zawsze czyta od nowa."""
    pelny, po_tytule = (system, tablica, pobierz, ""), (system, tablica, pobierz, tytul)
    for klucz in (pelny, po_tytule) if system in _WYKAZ_PELNY else (po_tytule,):
        chwila, wykaz = _ODCZYTANE.get(klucz, (0.0, None))
        if wykaz is not None and zegar() - chwila < WAZNOSC_ODCZYTU_S:
            return wykaz
    wykaz = tablice_ats.czytaj(system, tablica, tytul, pobierz=pobierz, wyslij=wyslij, crawl=crawl)
    if wykaz.oferty is not None:
        _ODCZYTANE[po_tytule if wykaz.po_tytule or system not in _WYKAZ_PELNY else pelny] = (zegar(), wykaz)
    return wykaz


def _tablica_znikla(tablica: str, pobierz) -> bool:
    """404/410 pomocniczego API albo RSS nie usuwa tablicy: rozstrzyga odpowiedź samej strony tablicy."""
    try:
        return pobierz(tablica)[0] in (404, 410)
    except Exception:  # noqa: BLE001 — błąd sieci to nie dowód, że tablicy nie ma
        return False


def na_tablicy(wpis: dict, firma: str, tytul: str, *, sprawdz, pobierz, wyslij=None, crawl=None):
    """(strona, stan) dla zapamiętanej tablicy; stan: znaleziono, spor, brak, znikla, inna_firma, blad.

    Pierwsza sprzeczna pozycja zatrzymuje przegląd (bez wyboru kolejnej pozycji, skryptu ani modelu).
    """
    tablica, system = wpis["tablica"], wpis.get("system") or ""
    wykaz = czytaj_raz(system, tablica, tytul, pobierz=pobierz, wyslij=wyslij, crawl=crawl)
    if wykaz.znikla:
        if _tablica_znikla(tablica, pobierz):
            return None, "znikla"
        wykaz = czytaj_raz("strona", tablica, tytul, pobierz=pobierz, crawl=crawl)
    if wykaz.oferty is None:
        return None, "blad"
    if wykaz.firma and not podobna_firma(firma, wykaz.firma):
        return None, "inna_firma"
    for pozycja in tablice_ats.kandydaci(wykaz, tytul):
        w = sprawdz(pozycja["url"], firma, tytul, _domeny(wpis)) or {}
        if potwierdzony(w, tablica):
            return {**w, "ats": w.get("ats") or system or None}, "znaleziono"
        if spor(w, firma):
            return w, "spor"
    return None, "brak"


def _zapamietaj(pamiec, k: dict, firma: str, url: str, zrodlo: str, tablica: str = "") -> None:
    """Zapis tablicy po potwierdzonym adresie; kanał pośrednika nigdy nie trafia do pamięci firmy."""
    if pamiec is not None and not pamiec_tablic.kanal_posrednika(k.get("uwagi")):
        pamiec.zapamietaj_adres(firma, url, zrodlo, tablica=tablica)


def _po_modelu(o: dict, k: dict | None, start: str, *, pamiec, sprawdz, log):
    """(wynik, grupa) po ChatGPT: adres zostaje tylko po potwierdzeniu stanowiska i firmy na jego stronie."""
    firma, tytul = str(o.get("company") or ""), str(o.get("title") or "")
    url = (k or {}).get("kanal_url") or ""
    if not url:
        return k, "brak"
    if tablice_ats.ogolna_strona(url, start):
        log(f'  [kanał] {o.get("id")}: model podał tablicę albo stronę ogólną, a nie stanowisko')
        rozp = tablice_ats.rozpoznaj(url)
        if pamiec is not None and rozp and not start and not pamiec_tablic.kanal_posrednika(k.get("uwagi")):
            pamiec.zapisz(firma, *rozp, "chatgpt")  # tylko punkt startu dla kolejnych ofert, nie adres oferty
        return nie_znaleziono(k, "model nie potwierdził adresu stanowiska (strona ogólna)"), "brak"
    if sprawdz is None:
        # Bez skryptu sprawdzającego (brak pliku warstw albo błąd jego importu) nie ma czym potwierdzić stanowiska
        # i firmy, więc adres od modelu nie staje się adresem oferty ani wpisem pamięci.
        log(f'  [kanał] {o.get("id")}: brak skryptu sprawdzającego — adres od modelu bez potwierdzenia')
        return nie_znaleziono(k, "model nie potwierdził adresu stanowiska (brak skryptu sprawdzającego)"), "brak"
    w = sprawdz(url, firma, tytul, ()) or {}
    if potwierdzony(w, start):
        _zapamietaj(pamiec, k, firma, w["kanal_url"], "chatgpt")
        return {**k, "kanal_url": w["kanal_url"], "ats": k.get("ats") or w.get("ats"),
                **{p: w[p] for p in ("rola_dopasowana", "zwiad_api", "_html") if w.get(p)}}, "chatgpt"
    if spor(w, firma):
        log(f'  [kanał] {o.get("id")}: adres od modelu do potwierdzenia ({str(w.get("powod"))[:80]})')
        return {**wynik_sporu(o, w), "zyje": k.get("zyje", "NIEPEWNE")}, "brak"
    log(f'  [kanał] {o.get("id")}: strona od modelu nie potwierdza stanowiska ({str(w.get("powod"))[:80]})')
    return nie_znaleziono(k, f'model nie potwierdził adresu stanowiska ({str(w.get("powod") or "")[:80]})'), "brak"


def szukaj(o: dict, *, warstwy_fn, model_fn, z_pamieci_fn, ze_skryptu_fn=None, pamiec=None, sprawdz=None,
           pobierz=None, wyslij=None, crawl=None, zegar=time.monotonic, log=print, zamek=None) -> dict | None:
    """Wynik szukania adresu jednej oferty z polami `_grupa` i `_czas_s`.

    `warstwy_fn(o)` to surowy wynik skryptu bez modelu, `model_fn(o, tablica)` to ChatGPT, `z_pamieci_fn(o, w)`
    i `ze_skryptu_fn(o, w)` składają wynik w formacie kroku z potwierdzonej strony stanowiska.
    """
    t0 = zegar()
    firma, tytul = str(o.get("company") or ""), str(o.get("title") or "")
    ze_skryptu_fn = ze_skryptu_fn or (lambda _o, w: w)

    def wynik(k, grupa):
        # Brak wyniku modelu (None) zostaje None, jak dotąd: wołający liczy go jako „bez wyniku” z własnym czasem.
        return None if k is None else {**k, "_grupa": grupa, "_czas_s": round(zegar() - t0, 1)}

    with ((zamek or pamiec_tablic.ZAMEK).firma(firma) if pamiec is not None else nullcontext()):
        start = ""
        wpis = pamiec.odczytaj(firma) if pamiec is not None else None
        if wpis and (sprawdz is None or pobierz is None):
            start = wpis["tablica"]  # bez skryptu tablicy nie da się przeczytać ani sprawdzić: tylko punkt startu
        elif wpis:
            w, stan = na_tablicy(wpis, firma, tytul, sprawdz=sprawdz, pobierz=pobierz, wyslij=wyslij, crawl=crawl)
            if stan == "znaleziono":
                pamiec.zapisz(firma, wpis["system"], wpis["tablica"], wpis["zrodlo"])
                log(f'  [pamięć] {o.get("id")}: {wpis["system"]} {wpis["tablica"]}')
                return wynik(z_pamieci_fn(o, w), "pamiec")
            if stan == "spor":
                log(f'  [pamięć] {o.get("id")}: sprzeczna pozycja tablicy {w.get("adres")} — pytanie do właściciela')
                return wynik(wynik_sporu(o, w), "brak")
            if stan in ("znikla", "inna_firma"):
                pamiec.usun(firma)
                log(f'  [pamięć] {o.get("id")}: usunięto tablicę {wpis["tablica"]} ({stan})')
            else:
                start = wpis["tablica"]  # brak stanowiska albo chwilowy błąd: tablica zostaje punktem startu
        w = warstwy_fn(o)
        if spor(w, firma):
            return wynik(wynik_sporu(o, w), "brak")
        if potwierdzony(w):
            _zapamietaj(pamiec, w, firma, w["kanal_url"], "skrypt", tablica=_tablica_skryptu(w))
            return wynik(ze_skryptu_fn(o, w), "skrypt")
        k, grupa = _po_modelu(o, model_fn(o, start), start, pamiec=pamiec, sprawdz=sprawdz, log=log)
        return wynik(k, grupa)


def _tablica_skryptu(w: dict) -> str:
    zrodlo = str(w.get("zrodlo") or "")
    return zrodlo.removeprefix("link ze strony ") if zrodlo.startswith("link ze strony ") else ""


def dolicz(metryki: dict, k: dict | None, czas_s: float = 0.0) -> None:
    """Dolicza ofertę do grup kroku: liczba i suma czasu; spór i brak adresu to „bez wyniku”."""
    k = k or {}
    grupa = k.get("_grupa") or ("skrypt" if k.get("kanal_url") else "brak")
    if not k.get("kanal_url"):
        grupa = "brak"
    czas = float(k.get("_czas_s", czas_s) or 0.0)
    metryki[grupa] = metryki.get(grupa, 0) + 1
    metryki[f"{grupa}_s"] = metryki.get(f"{grupa}_s", 0.0) + czas


def opis(metryki: dict) -> str:
    """Zdanie do Dziennika: ile adresów z każdej grupy i ich łączny czas."""
    if not any(metryki.get(g) for g in GRUPY):
        return ""
    return "adresy: " + ", ".join(
        f"{OPIS_GRUP[g]} {metryki.get(g, 0)} ({float(metryki.get(f'{g}_s', 0.0)):.0f} s)" for g in GRUPY)
