"""Akcje bazy faktów wywoływane ze strony (bez HTTP): wyciąg z wklejonego CV, zapis zatwierdzonych faktów, popraw, usuń, dodaj.

Wyciąg idzie przez `baza_wyciag` (model proponuje, kod sprawdza cytat); jego wynik czeka w `<dane>/_wyciag/<id>.json`,
żeby formularz zatwierdzania odsyłał tylko numery faktów, a nie ich treść: do bazy trafia to, co wyciąg zaproponował
i człowiek zatwierdził (albo sam poprawił). Do bazy zapisuje wyłącznie `baza_zapis`. Błąd użytkownika to `Odmowa`
(kod HTTP + zdanie do pokazania), nigdy nazwa modelu, pliku ani koszt.
"""

from __future__ import annotations

import json
import os
import re
import secrets
from pathlib import Path

from automat import baza_czytaj as bc
from automat import baza_dzialy as dz
from automat import baza_wyciag as bw
from automat import baza_zapis as bz
from automat import dane as katalog_danych
from automat import konfiguracja, teczka
from automat.brama import BladOdpowiedzi
from automat.magazyn import ZRODLO_STRONA

KATALOG_WYCIAGU = "_wyciag"
RX_ID = re.compile(r"^[0-9a-f]{16}$")
RX_SKROT = re.compile(r"^[0-9a-f]{12}$")
ZNAKI = {"fakt": "", "zakaz": bc.ZAKAZ, "granica": bc.GRANICA}
ZRODLO_CV = "z CV"
MAKS_TRESC = 2000  # znaków jednego faktu


class Odmowa(Exception):
    """Błąd do pokazania użytkownikowi: kod HTTP i jedno zdanie."""

    def __init__(self, kod: int, tekst: str):
        super().__init__(tekst)
        self.kod, self.tekst = kod, tekst


def dane_kandydata(kon) -> Path:
    return katalog_danych.katalog(kon["sciezki"], kon["sciezki.repo"])


def brama_modelu(kon) -> tuple:
    """(Brama, model, wysiłek) z modele.toml obok konfiguracji albo z CV_MATCH_MODELE; testy podmieniają tę funkcję."""
    plik = konfiguracja.modele_plik.znajdz(katalog_obok=getattr(kon, "katalog", None))
    if plik is None:
        raise Odmowa(503, "Czytanie CV nie jest jeszcze skonfigurowane.")
    try:
        return bw.brama_z_pliku(str(plik), kon=kon)
    except (konfiguracja.modele_plik.BladPlikuModeli, OSError) as e:
        raise Odmowa(503, "Czytanie CV nie jest jeszcze skonfigurowane.") from e


def _plik_wyciagu(dane: Path, id_: str) -> Path:
    if not RX_ID.match(id_ or ""):
        raise Odmowa(400, "Nieprawidłowy numer wyciągu. Wróć do „Dodaj z CV” i spróbuj ponownie.")
    return dane / KATALOG_WYCIAGU / f"{id_}.json"


def wyciag(kon, stan, tekst: str) -> tuple[str, dict]:
    """(id, {pewne, niepewne}) z wklejonego tekstu CV; wynik zostaje w `<dane>/_wyciag/` do zatwierdzenia."""
    tekst = (tekst or "").replace("\r\n", "\n").strip()
    if not tekst:
        raise Odmowa(400, "Wklej tekst swojego CV.")
    brama, model, wysilek = brama_modelu(kon)
    try:
        wynik = bw.wyciagnij(tekst, brama, model, stan, wysilek)
    except (BladOdpowiedzi, brama.BladModelu) as e:
        raise Odmowa(
            502, "Asystent nie odczytał CV. Możesz wpisać i zapisać jeden fakt samodzielnie."
        ) from e
    dane = dane_kandydata(kon)
    zrodlo = bw.zapisz_zrodlo(dane, tekst)
    id_ = secrets.token_hex(8)
    plik = _plik_wyciagu(dane, id_)
    plik.parent.mkdir(parents=True, exist_ok=True)
    zapis = {
        "pewne": wynik["pewne"],
        "niepewne": wynik["niepewne"],
        "zrodlo": zrodlo.name,
    }
    plik.write_text(json.dumps(zapis, ensure_ascii=False), encoding="utf-8")
    return id_, zapis


def wczytaj_wyciag(kon, id_: str) -> dict:
    plik = _plik_wyciagu(dane_kandydata(kon), id_)
    try:
        return json.loads(plik.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Odmowa(
            409, "Ten wyciąg został już zapisany albo wygasł. Wróć do „Dodaj z CV” i spróbuj ponownie."
        ) from e


def _do_zapisu(zapis: dict, pola: dict) -> list[tuple]:
    """Fakty zaznaczone („ok”) i poprawione („popraw”) jako (fakt, treść, źródło); sprawdza każdą linię, zanim cokolwiek trafi do bazy.

    Zaznaczony fakt z treścią `t<i>` inną niż w wyciągu (rozwijana poprawka na ekranie) idzie jako poprawiony;
    puste `t<i>` przy zaznaczonym fakcie zostawia treść z wyciągu. Niezaznaczony fakt nie trafia do bazy.
    """
    wynik = []
    for i, f in enumerate(zapis["pewne"]):
        wybor = pola.get(f"f{i}", "")
        poprawka = " ".join(pola.get(f"t{i}", "").split())
        if wybor == "ok" and poprawka and poprawka != " ".join(f["tresc"].split()):
            wybor = "popraw"
        if wybor == "ok":
            tresc, zrodlo = f["tresc"], ZRODLO_CV
        elif wybor == "popraw":
            tresc = poprawka
            zrodlo = f"{ZRODLO_CV}; poprawione"
        else:
            continue
        if len(tresc) > MAKS_TRESC:
            raise Odmowa(400, "Jeden z faktów jest za długi.")
        try:
            bz.linia_wpisu(tresc, f.get("znacznik", ""), zrodlo)
        except bz.BladZapisu as e:
            raise Odmowa(400, f"Nie mogę zapisać faktu „{tresc[:60]}”: {e}") from e
        wynik.append((f, tresc, zrodlo))
    return wynik


def zapisz_zatwierdzone(kon, pola: dict) -> int:
    """Zapisuje do bazy zatwierdzone fakty; zwraca ich liczbę. Wyciąg przejmuje tylko jedno żądanie (podwójny klik daje 409).

    Wszystko albo nic: najpierw sprawdzenie każdej linii, potem zapis; błąd po drodze oddaje wyciąg do ponownej próby.
    Bazowe CV składa się raz na końcu, więc kopia sprzed importu zostaje w `_historia/` niezależnie od liczby faktów.
    """
    dane = dane_kandydata(kon)
    plik = _plik_wyciagu(dane, pola.get("wyciag", ""))
    przejety = plik.with_name(plik.name + ".zapis")
    try:
        os.replace(plik, przejety)
    except FileNotFoundError as e:
        raise Odmowa(
            409, "Ten wyciąg został już zapisany albo wygasł. Wróć do „Dodaj z CV” i spróbuj ponownie."
        ) from e
    try:
        do_zapisu = _do_zapisu(json.loads(przejety.read_text(encoding="utf-8")), pola)
        for f, tresc, zrodlo in do_zapisu:
            bz.dodaj(
                dane, f["plik"], tresc, f.get("znacznik", ""), zrodlo, f.get("sekcja") or None,
                zloz=False, tytul=f.get("sekcja") if f["plik"].startswith("10-umiejetnosci/") else None,
                kto=ZRODLO_STRONA, uzasadnienie="import z CV",
            )
        if do_zapisu:
            bz.zloz_cv(dane)
    except Exception:
        os.replace(przejety, plik)
        raise
    przejety.unlink(missing_ok=True)
    return len(do_zapisu)


def _skrot(pola: dict) -> str:
    skrot = pola.get("skrot", "")
    if not RX_SKROT.match(skrot):
        raise Odmowa(400, "Nieprawidłowy fakt.")
    return skrot


def _wpis(dane: Path, skrot: str) -> dict:
    try:
        w = next((x for x in bc.wpisy(dane) if x["skrot"] == skrot), None)
    except bc.BladBazy as e:
        raise Odmowa(404, str(e)) from e
    if w is None:
        raise Odmowa(409, "Ten fakt zmienił się w międzyczasie. Odśwież stronę i spróbuj jeszcze raz.")
    return w


def _znak(pola: dict, domyslny: str | None = None) -> str:
    nazwa = pola.get("rodzaj", "")
    if nazwa not in ZNAKI:
        if domyslny is None:
            raise Odmowa(400, "Wybierz rodzaj: fakt, zakaz albo granica.")
        return domyslny
    return ZNAKI[nazwa]


def popraw(kon, pola: dict) -> str:
    """Zastępuje treść faktu; zwraca plik tematu (do przekierowania). Nieaktualny skrót to 409."""
    dane = dane_kandydata(kon)
    w = _wpis(dane, _skrot(pola))
    try:
        bz.zastap(
            dane, w["skrot"], pola.get("tresc", ""), _znak(pola, w["znacznik"]), "panel",
            kto=ZRODLO_STRONA, uzasadnienie=pola.get("uzasadnienie", ""),
        )
    except bz.KonfliktZapisu as e:
        raise Odmowa(409, str(e)) from e
    except bz.BladZapisu as e:
        raise Odmowa(400, str(e)) from e
    return w["plik"]


def usun(kon, pola: dict) -> str:
    dane = dane_kandydata(kon)
    w = _wpis(dane, _skrot(pola))
    try:
        bz.usun(dane, w["skrot"], kto=ZRODLO_STRONA, uzasadnienie=pola.get("uzasadnienie", ""))
    except bz.KonfliktZapisu as e:
        raise Odmowa(409, str(e)) from e
    return w["plik"]


def dodaj(kon, pola: dict) -> str:
    """Dopisuje fakt do pliku tematu albo zakłada nowy temat umiejętności (`nowy_temat`); zwraca plik tematu."""
    dane = dane_kandydata(kon)
    nowy = " ".join(pola.get("nowy_temat", "").splitlines()).strip()
    if nowy:
        plik = f"10-umiejetnosci/{teczka.slug(nowy)}.md"
        try:
            istnieje = any(Path(p["plik"]).stem == Path(plik).stem for p in bc.czytaj(dane))
        except bc.BladBazy:
            istnieje = False
        if istnieje:
            raise Odmowa(400, "Taki temat już istnieje. Dodaj fakt w jego karcie.")
    else:
        try:
            plik = next((p["plik"] for p in bc.czytaj(dane) if Path(p["plik"]).stem == pola.get("temat", "")), "")
        except bc.BladBazy:
            plik = ""
        plik = plik or dz.plik_nowego_dzialu(pola.get("temat", ""))
        if not plik:
            raise Odmowa(404, "Nie ma takiego tematu.")
    sekcja = " ".join(pola.get("sekcja", "").split()) or None
    znak = _znak(pola, dz.RODZAJE.get(Path(plik).stem, ""))
    try:
        # nazwa nowego tematu zapisana tak, jak ją wpisano; nazwa pliku to osobno uproszczony adres
        bz.dodaj(
            dane, plik, pola.get("tresc", ""), znak, "panel", sekcja,
            tytul=nowy or None, kto=ZRODLO_STRONA, uzasadnienie=pola.get("uzasadnienie", ""),
        )
    except bz.BladZapisu as e:
        raise Odmowa(400, str(e)) from e
    return plik


def zapisz_recznie(kon, tekst: str) -> str:
    """Zapisuje wybrany fragment CV jako jeden fakt, bez wywoływania asystenta."""
    tresc = " ".join(tekst.split())
    if not tresc or len(tresc) > MAKS_TRESC:
        raise Odmowa(400, f"Wpisz jeden fakt o długości do {MAKS_TRESC} znaków.")
    plik = "10-umiejetnosci/fakty-z-cv.md"
    try:
        bz.dodaj(
            dane_kandydata(kon), plik, tresc, "", "panel", tytul="Fakty z CV",
            kto=ZRODLO_STRONA, uzasadnienie="zapis ręczny z CV",
        )
    except bz.BladZapisu as e:
        raise Odmowa(400, str(e)) from e
    return plik


def cofnij(kon, pola: dict) -> dict:
    """Cofa jedną zmianę z dziennika zmian bazy; konflikt (linia zmieniona później) daje 409."""
    id_zmiany = str(pola.get("id") or "").strip()
    if not RX_ID.match(id_zmiany):
        raise Odmowa(400, "Nieprawidłowy identyfikator zmiany.")
    try:
        return bz.cofnij(dane_kandydata(kon), id_zmiany, kto=ZRODLO_STRONA, uzasadnienie=pola.get("uzasadnienie", ""))
    except bz.KonfliktZapisu as e:
        raise Odmowa(409, str(e)) from e
    except bz.BladZapisu as e:
        raise Odmowa(400, str(e)) from e


def usun_temat(kon, pola: dict) -> None:
    """Usuwa temat umiejętności bez ani jednego faktu (kopia pliku zostaje w historii bazy). Temat z faktami i temat podstawowy: odmowa."""
    dane = dane_kandydata(kon)
    try:
        plik = next(
            (p for p in bc.czytaj(dane) if Path(p["plik"]).stem == pola.get("temat", "")),
            None,
        )
    except bc.BladBazy as e:
        raise Odmowa(404, str(e)) from e
    if plik is None:
        raise Odmowa(404, "Nie ma takiego tematu.")
    if not plik["plik"].startswith("10-umiejetnosci/"):
        raise Odmowa(400, "Ten temat należy do podstawy Twojej bazy i zostaje.")
    try:
        bz.usun_pusty_temat(dane, plik["plik"])
    except bz.KonfliktZapisu as e:
        raise Odmowa(409, str(e)) from e


def zloz_cv(kon) -> None:
    try:
        bz.zloz_cv(dane_kandydata(kon))
    except bc.BladBazy as e:
        raise Odmowa(404, str(e)) from e
