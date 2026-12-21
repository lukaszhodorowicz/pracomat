"""POST-y bazy faktów dla serwera strony: wyciąg z wklejonego CV, zapis zatwierdzonych faktów, popraw, usuń, dodaj, złóż CV.

Tu leży limit treści per trasa (CV to kilkanaście tysięcy znaków, reszta strony zostaje przy 8 kB) i rozdzielnia adresów
na `baza_akcje`. Funkcja `obsluz` nie zna HTTP: dostaje segmenty ścieżki i pola formularza, oddaje (kod, treść, adres
przekierowania). Znacznik formularza sprawdza jak `/klik`.
"""

from __future__ import annotations

import hmac
import urllib.parse
from pathlib import Path

from automat import baza_akcje as ba
from automat import start_krok5_szkic as k5s
from automat import start_stan as ss
from automat.strona_widok import Widok
from automat import (
    koszyki_panel,
    serwer_rozmowa,
    strona,
    strona_baza_edycja,
    strona_baza_historia,
    strona_baza_formularze,
    strona_baza_koszyki,
    strona_baza_pytania,
)

MAKS_CIALO_CV = 200_000  # bajtów; dotyczy tylko tras z listy niżej
MAKS_PLIK_CV = 10_500_000  # wgrany plik CV z kroku 5 kreatora (PDF albo DOCX do 10 MB plus pola formularza)
MAKS_CIALO_FILTRY = 200_000  # formularz zakładek „Filtry” i „Wzorce odsiewu” (listy słów wspólne i 13 źródeł)
TRASY_POST = {
    ("start", "5"): "wyciag",
    ("baza", "wyciag"): "wyciag",
    ("start", "5", "zapisz"): "zapisz",
    ("baza", "zapisz"): "zapisz",
    ("baza", "popraw"): "popraw",
    ("baza", "usun"): "usun",
    ("baza", "dodaj"): "dodaj",
    ("baza", "usun-temat"): "usun_temat",
    ("baza", "cv"): "cv",
    ("baza", "formularze"): "formularze",
    ("baza", "koszyki"): "koszyki",
    ("baza", "pytania"): "pytania",  # faza 4: odpowiedzi na pytania z ofert (`strona_baza_pytania.obsluz`)
    ("baza", "historia", "cofnij"): "cofnij",  # cofnięcie jednej zmiany z dziennika zmian bazy
}
# Wyciąg niesie wklejone CV, zapis odsyła treść każdego faktu (po 6 bajtów na polską literę): oba potrzebują więcej niż 8 kB.
DUZE = {
    ("start", "5"),
    ("baza", "wyciag"),
    ("baza", "formularze"),
    ("start", "5", "zapisz"),
    ("baza", "zapisz"),
}


def limit_tresci(seg: list | None, domyslny: int) -> int:
    if seg is not None and len(seg) >= 2 and seg[:2] == ["api", "agent"]:
        return 65_536
    if seg == ["baza", "pytania"] or (seg is not None and tuple(seg) in serwer_rozmowa.TRASY):
        return serwer_rozmowa.MAKS_CIALO_ROZMOWA
    if seg == ["start", "5", "plik"]:
        return MAKS_PLIK_CV
    if seg is not None and tuple(seg) in (("ustawienia", "filtry"), ("ustawienia", "odsiew"), ("start", "4")):
        return MAKS_CIALO_FILTRY
    return MAKS_CIALO_CV if seg is not None and tuple(seg) in DUZE else domyslny


def czy_baza(seg: list | None) -> bool:
    return seg is not None and (
        tuple(seg) in TRASY_POST or tuple(seg) in serwer_rozmowa.TRASY
    )


def _temat(plik: str) -> str:
    return f"baza/fakty/{Path(plik).stem}"


def obsluz(
    kon, stan, seg: list, pola: dict, aktywna: bool = True, *, w: Widok | None = None
) -> tuple[int, str, str]:
    """(kod, treść HTML albo komunikat, adres przekierowania względem tokenu). Kod 200 = strona w treści, 303 = adres."""
    token = kon["strona.token"]
    if not hmac.compare_digest(pola.get("znacznik", ""), strona.znacznik(token)):
        return 403, "zły znacznik formularza", ""
    if tuple(seg) in serwer_rozmowa.TRASY:
        return serwer_rozmowa.obsluz(kon, stan, seg, pola, aktywna)
    if seg[:1] == ["start"] and pola.get("wstecz"):  # „Wstecz” kroku 5: ekran (tekst albo zaznaczenia) zostaje szkicem
        k5s.zapisz_wstecz(kon, pola, aktywna)
        return 303, "", f"start/{ss.poprzedni(5)}"
    odpowiedz = _obsluz_post(kon, stan, seg, pola, aktywna, w=w)
    if 200 <= odpowiedz[0] < 400 and tuple(seg) != ("baza", "koszyki"):
        koszyki_panel.po_zmianie_bazy(kon)
    return odpowiedz


def _obsluz_post(kon, stan, seg, pola, aktywna, *, w):
    token = kon["strona.token"]
    akcja = TRASY_POST[tuple(seg)]
    if akcja == "pytania":
        return strona_baza_pytania.obsluz(kon, stan, pola, aktywna=aktywna, w=w)
    kreator = seg[0] == "start"
    try:
        if akcja == "wyciag":
            # POST → 303 → GET: odświeżenie strony „Sprawdź fakty” nie wysyła CV do modelu drugi raz (P-6030)
            tekst = pola.get("tekst", "")
            try:
                if pola.get("recznie") == "1":
                    return 303, "", _temat(ba.zapisz_recznie(kon, tekst))
                id_, _ = ba.wyciag(kon, stan, tekst)
            except ba.Odmowa as e:
                if e.kod not in (502, 503) and pola.get("recznie") != "1":
                    raise
                w = Widok(kon, stan, strona.znacznik(token), aktywna)
                adres = "start/5" if kreator else "baza/wyciag"
                return 200, strona_baza_edycja.strona_wklej(
                    w, adres, kreator, tekst=tekst, blad=e.tekst
                ), ""
            return 303, "", strona_baza_edycja.adres_wyciagu(id_, kreator)
        if akcja == "zapisz":
            zapisano = ba.zapisz_zatwierdzone(kon, pola)
            if kreator:
                k5s.wyczysc(kon, aktywna)
            if zapisano:
                koszyki_panel.po_imporcie(kon)
            return 303, "", f"{'start/5' if kreator else 'baza'}?zapisano={zapisano}"  # kreator zostaje na swoim kroku
        if akcja == "formularze":
            if not aktywna:
                return 403, "podgląd bez zapisu", ""
            strona_baza_formularze.zapisz(kon, pola)
            return 303, "", strona_baza_formularze.ADRES
        if akcja == "koszyki":
            if not aktywna:
                return 403, "podgląd bez zapisu", ""
            return strona_baza_koszyki.obsluz_post(kon, pola)
        if akcja == "cv":
            ba.zloz_cv(kon)
            return 303, "", "baza/cv"
        if akcja == "usun_temat":
            ba.usun_temat(kon, pola)
            return 303, "", "baza"
        if akcja == "cofnij":
            kto_filtr = " ".join(str(pola.get("kto") or "").split())
            try:
                ba.cofnij(kon, pola)
            except ba.Odmowa as e:
                if e.kod != 409:
                    raise
                w = Widok(kon, stan, strona.znacznik(token), aktywna)
                zap = {"kto": [kto_filtr]} if kto_filtr else {}
                return 409, strona_baza_historia.strona_historia(w, zap, blad=e.tekst), ""
            cel = (
                f"baza/historia?kto={urllib.parse.quote(kto_filtr)}&cofnieto=1"
                if kto_filtr
                else "baza/historia?cofnieto=1"
            )
            return 303, "", cel
        zmiana = {"popraw": ba.popraw, "usun": ba.usun, "dodaj": ba.dodaj}[akcja]
        return 303, "", _temat(zmiana(kon, pola))
    except ba.Odmowa as e:
        return e.kod, e.tekst, ""


def formularz_z_bledem_cv(w: Widok, tekst: str) -> str:
    """Przywraca formularz kreatora z komunikatem przy pustym polu CV."""
    return strona_baza_edycja.strona_wklej(w, "start/5", kreator=True, blad=tekst)
