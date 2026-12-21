"""Odczyt trybu pracy ze strony pracodawcy przy szukaniu kanału (D-2026-12-16-09).

Bez dodatkowych wywołań modelu i bez nowych usług: używa treści pobranej przy potwierdzaniu adresu (HTML
i odpowiedź API ze zwiadu), a dla adresu podanego przez ChatGPT albo właściciela jednego pobrania strony
(`automat/tryb_strony.py`). Najpierw pole trybu, potem treść tego ogłoszenia tym samym sitem słów i mapą wartości
co odsiew (`odsiew/skrypt_tryb_slowa.py`). Sito bez jednego trybu daje tryb nieznany; skrypt nie pyta modelu.
Zapis i przeliczenie kryterium: `odsiew/tryb_pracodawcy_zapis.py`.
"""

from __future__ import annotations

import re
import time

from automat import dopasowanie_kanalu as dop, tryb_strony
from automat.narzedzia import czytaj_strone
from automat.preferencje_trybu import TRYBY
from odsiew import model_krok, opisy, skrypt_tryb_pracodawcy as stp, skrypt_tryb_slowa as sl, skrypt_zapis
from odsiew import tryb_pracodawcy_zapis as zapis_mod, ustawienia as ust
from odsiew.oferta_rekord import rekord_ujednolicony

ZRODLO_PRACODAWCY = stp.ZRODLO
ODRZUT_TRYBU = stp.ODRZUT_TRYBU
LIMIT_CYTATU_KROTKIEGO = 180
zastosuj_na_wierszu = zapis_mod.zastosuj_na_wierszu


def czy_adres_pracodawcy(url_oferty: str, kanal_url: str) -> bool:
    """Czy adres kanału jest stroną zewnętrzną (poza LinkedIn i poza domeną źródłowego portalu oferty)."""
    h_kanal = dop.host(kanal_url)
    if not h_kanal or dop.w_domenie(h_kanal, "linkedin.com"):
        return False
    h_oferty = dop.host(url_oferty)
    return not (h_oferty and h_kanal == h_oferty)


def tryb_nieznany(wiersz: dict) -> bool:
    """Prawda, gdy oferta jest w grze, a kryterium „tryb pracy” nadal ma otwartą decyzję („nie wiem” / „do weryfikacji”)."""
    if not skrypt_zapis.w_grze(wiersz):
        return False
    return skrypt_zapis.ocena_trybu(wiersz).get("decyzja") in model_krok.OTWARTE


def czeka_na_kanal_trybu(wiersz: dict) -> bool:
    """Oferta z nieznanym trybem bez zapisanego kanału czeka z wymogami i procentem na wynik kroku kanału."""
    return tryb_nieznany(wiersz) and not str(wiersz.get("Kanał") or wiersz.get("kanal") or "").strip()


def _zamaskuj_firme(tekst: str, firma: str) -> str:
    """Maskuje wielowyrazową nazwę pracodawcy, żeby nazwa własna firmy nie udawała trybu pracy."""
    nazwa = " ".join(str(firma or "").split())
    if len(nazwa.split()) < 2:
        return tekst
    return re.sub(r"(?i)(?<!\w)" + re.escape(nazwa) + r"(?!\w)", " ", tekst)


def _krotki_cytat(trafienie: dict) -> str:
    czesci = [*trafienie["przed"].split()[-6:], trafienie["trafione"], *trafienie["po"].split()[:6]]
    tekst = " ".join(c for c in czesci if c).strip()
    return tekst if len(tekst) <= LIMIT_CYTATU_KROTKIEGO else tekst[: LIMIT_CYTATU_KROTKIEGO - 1].rstrip() + "…"


def rozpoznaj_z_danych(rekord: dict, dane_strony: dict, dane: dict | None = None) -> dict | None:
    """Dokładnie jeden tryb: pierwsze pole, które mapa panelu zna jako jeden tryb, potem treść ogłoszenia sitem."""
    wartosci, _ = sl.ustawienia(rekord, dane)
    mapa = sl.mapa_pola(wartosci[sl.POLE_PORTALU])
    adres = str(dane_strony.get("adres") or "").strip()
    pola = dane_strony.get("pola") or ([(dane_strony["pole"], dane_strony.get("pole_nazwa") or "")] if dane_strony.get("pole") else [])
    for pole, nazwa in pola:
        if len(tryby := sl.tryby_portalu(str(pole), mapa)) == 1:
            return {"tryb": next(iter(tryby)), "zrodlo": ZRODLO_PRACODAWCY, "cytat": str(pole), "adres": adres, "pole": nazwa}
    teksty = dane_strony.get("teksty") or ([dane_strony["tekst"]] if dane_strony.get("tekst") else [])
    for tekst in teksty:
        slowa = sl.sito(_zamaskuj_firme(str(tekst), rekord.get("firma") or ""), wartosci)
        w_tekscie = [t for t in TRYBY if t in slowa]
        if len(w_tekscie) > 1:
            return None
        if w_tekscie:
            tryb = w_tekscie[0]
            return {"tryb": tryb, "zrodlo": ZRODLO_PRACODAWCY, "cytat": _krotki_cytat(slowa[tryb][0]), "adres": adres}
    return None


def pole_rozstrzyga(rekord: dict, dane: dict | None = None):
    """Funkcja: czy wartość pola daje dokładnie jeden tryb według mapy wartości z panelu (wtedy bez dalszych pobrań)."""
    mapa = sl.mapa_pola(sl.ustawienia(rekord, dane)[0][sl.POLE_PORTALU])
    return lambda wartosc: len(sl.tryby_portalu(str(wartosc), mapa)) == 1


def tekst_ma_tryb(rekord: dict, dane: dict | None = None):
    """Funkcja: czy sito (słowa z panelu) znajduje w tekście strony słowa jakiegokolwiek trybu."""
    wartosci, _ = sl.ustawienia(rekord, dane)
    return lambda tekst: bool(sl.sito(_zamaskuj_firme(str(tekst), rekord.get("firma") or ""), wartosci))


def _domyslny_crawl4ai():
    crawl_url = str((ust.OPISY or {}).get("crawl4ai_url") or "").strip()
    if not crawl_url:
        return None
    return lambda u: czytaj_strone.html_przez_crawl4ai(u, crawl_url, opisy.token_crawl4ai(), timeout=60)


def tytuly_oferty(wiersz: dict, rekord: dict, k: dict | None = None) -> tuple[str, ...]:
    """Tytuł oferty i rola potwierdzona przez zwiad na stronie pracodawcy (do wyboru właściwego ogłoszenia)."""
    tytuly = (rekord.get("tytul"), wiersz.get("Job Title"), wiersz.get("tytul"), (k or {}).get("rola_dopasowana"))
    return tuple(dict.fromkeys(str(t).strip() for t in tytuly if str(t or "").strip()))


def odczytaj_ze_strony(wiersz: dict, tab: int, kanal_url: str, *, html: str = "", zwiad_api_dane: dict | None = None,
                       tytuly=(), dane: dict | None = None, pobierz_fn=None, crawl4ai_fn=None) -> tuple[dict | None, dict]:
    """(tryb pracodawcy albo None, dane strony): pole najpierw, potem sito treści; błąd sieci daje None."""
    if not czy_adres_pracodawcy(str(wiersz.get("Job URL") or wiersz.get("url") or ""), kanal_url):
        return None, {}
    rekord = rekord_ujednolicony(wiersz, tab)
    firma = str(rekord.get("firma") or wiersz.get("Company") or wiersz.get("firma") or "").strip()
    rekord = {**rekord, "firma": firma}
    dane_strony = tryb_strony.pobierz_dane_strony(
        kanal_url, html=html, zwiad_api_dane=zwiad_api_dane, tytuly=tytuly or tytuly_oferty(wiersz, rekord),
        pobierz_fn=pobierz_fn, crawl4ai_fn=_domyslny_crawl4ai() if crawl4ai_fn is None else crawl4ai_fn,
        pole_rozstrzyga=pole_rozstrzyga(rekord, dane), tekst_ma_tryb=tekst_ma_tryb(rekord, dane),
    )
    return rozpoznaj_z_danych(rekord, dane_strony, dane), dane_strony


def odczytaj_dla_kanalu(wiersz: dict, tab: int, k: dict | None, *, dane: dict | None = None, pobierz_fn=None,
                        crawl4ai_fn=None, zegar=time.monotonic) -> tuple[dict | None, float] | None:
    """(tryb pracodawcy albo None, czas odczytu w s) dla wyniku zwiadu `k`; None, gdy adres nie jest stroną pracodawcy.

    Jedyny krok z siecią: krok kanału woła go przed odczytem świeżego wiersza, żeby zapis zrobiony w trakcie
    zapytania (np. ocena modelu w `odsiew_skryptem`) nie zginął po złożeniu wpisu."""
    kanal_url = str((k or {}).get("kanal_url") or "").strip() if isinstance(k, dict) else ""
    if not kanal_url or not czy_adres_pracodawcy(str(wiersz.get("Job URL") or wiersz.get("url") or ""), kanal_url):
        return None
    t0 = zegar()
    try:
        rekord = rekord_ujednolicony(wiersz, tab)
        tryb_p, _ = odczytaj_ze_strony(
            wiersz, tab, kanal_url, html=str(k.get("_html") or ""), zwiad_api_dane=k.get("zwiad_api"),
            tytuly=tytuly_oferty(wiersz, rekord, k), dane=dane, pobierz_fn=pobierz_fn, crawl4ai_fn=crawl4ai_fn,
        )
    except Exception:  # noqa: BLE001 — błąd czytania trybu nigdy nie odrzuca ani nie zatrzymuje kanału
        tryb_p = None
    return tryb_p, max(0.0, float(zegar() - t0))


def zastosuj_odczyt(wiersz: dict, tab: int, odczyt: tuple[dict | None, float] | None, *, dzis: str | None = None,
                    kandydat: dict | None = None, dane: dict | None = None) -> tuple[dict, dict]:
    """(pola wpisu, metryki {znaleziono, odpadlo, spor, czas_s}) z odczytu na świeżym `wiersz`."""
    metryki = {"znaleziono": 0, "odpadlo": 0, "spor": 0, "czas_s": 0.0}
    if not odczyt:
        return {}, metryki
    tryb_p, metryki["czas_s"] = odczyt
    if not tryb_p:
        return {}, metryki
    wynik = zastosuj_na_wierszu(wiersz, tab, tryb_p, kandydat=kandydat, dane=dane, dzis=dzis)
    metryki.update(znaleziono=1, odpadlo=int(wynik["odpada"]), spor=int(bool(wynik["spor"])))
    return wynik["wpis"], metryki


def sprawdz_dla_kanalu(wiersz: dict, tab: int, k: dict | None, *, dzis: str | None = None, kandydat: dict | None = None,
                       dane: dict | None = None, pobierz_fn=None, crawl4ai_fn=None, zegar=time.monotonic) -> tuple[dict, dict]:
    """Czyta tryb ze strony pracodawcy dla wyniku zwiadu `k`: (pola wpisu, metryki {znaleziono, odpadlo, spor, czas_s})."""
    odczyt = odczytaj_dla_kanalu(wiersz, tab, k, dane=dane, pobierz_fn=pobierz_fn, crawl4ai_fn=crawl4ai_fn, zegar=zegar)
    return zastosuj_odczyt(wiersz, tab, odczyt, dzis=dzis, kandydat=kandydat, dane=dane)


def dodaj_metryki(suma: dict, m: dict) -> None:
    """Dolicza metryki jednej oferty do sumy kroku."""
    for klucz in ("znaleziono", "odpadlo", "spor", "czas_s"):
        suma[klucz] = suma.get(klucz, 0) + m.get(klucz, 0)


def uwagi_kanalu(
    zapisane: int, odrzucone: int, *, nieocenione: int = 0, bledy: int = 0,
    metryki: dict | None = None, opis_kopii: str = "", opis_adresow: str = "",
) -> str:
    """Komunikat kroku `kanal` do Dziennika z liczbami i czasem czytania trybu pracodawcy."""
    m = metryki or {}
    czesci = [
        f"kanały: {zapisane}", f"odrzucono: {odrzucone}",
        f"tryb u pracodawcy: {m.get('znaleziono', 0)}", f"odpadło przez tryb: {m.get('odpadlo', 0)}",
        f"czytanie trybu: {float(m.get('czas_s', 0.0)):.1f} s",
    ]
    if opis_adresow:
        czesci.insert(1, opis_adresow)
    if opis_kopii:
        czesci.append(opis_kopii)
    if m.get("spor"):
        czesci.append(f"pytania o sprzeczny tryb: {m['spor']}")
    if nieocenione:
        czesci.append(f"do ponowienia: {nieocenione}")
    if bledy:
        czesci.append(f"błędy ofert: {bledy}")
    return ", ".join(czesci)
