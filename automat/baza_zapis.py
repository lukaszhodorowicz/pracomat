"""Zapis do bazy faktów kandydata: dodaj, zastąp i usuń wpis, złóż dane kontaktowe i bazowe CV.

Każda zmiana: nowa linia dostaje adnotację `_(potw. <dziś>, <źródło>)_`, poprzednia wersja pliku idzie do
`<dane>/_historia/` (ostatnie 20 na plik, użytkownik nie ma gita), zapis jest atomowy (plik tymczasowy i
podmiana), a po zmianie bazy `cv-bazowe.md` składa się na nowo. Wpis wskazuje się skrótem linii z
`baza_czytaj`; skrót, którego już nie ma w bazie, to `KonfliktZapisu` (ktoś zmienił fakt w międzyczasie).

Użycie: python3 -m automat.baza_zapis <dane> przepisz | zastap SKROT TRESC | usun SKROT
        | dodaj PLIK TRESC [--sekcja S] | kontakt KANDYDAT_TOML (automat/baza_kontakt.py) | cv   (opcje: --znacznik, --zrodlo)
"""

from __future__ import annotations

import argparse
import datetime
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from automat import baza_cv
from automat import baza_czytaj as bc
from automat import baza_dziennik as bd

HISTORIA = "_historia"
LIMIT_HISTORII = 20
NOWY_PLIK = 0o644  # prawa nowego pliku bazy (mkstemp daje 0600)
ZNACZNIKI = ("", bc.ZAKAZ, bc.GRANICA)
_ZAMEK_TEMATU = threading.RLock()


class BladZapisu(ValueError):
    """Niedozwolona treść, znacznik albo ścieżka pliku."""


class KonfliktZapisu(Exception):
    """Wpisu o tym skrócie nie ma w bazie: ktoś zmienił ten fakt, trzeba odświeżyć."""


class BrakWpisu(KonfliktZapisu):
    """Szukana linia zniknęła lub nie występuje w bazie."""

def dzis() -> str:
    return datetime.datetime.now().astimezone().date().isoformat()

def do_historii(dane: str | Path, sciezka: Path) -> Path:
    """Kopia pliku do `<dane>/_historia/<plik>-<czas>.md`; starsze ponad limit znikają."""
    dane = Path(dane).expanduser()
    kat = dane / HISTORIA
    kat.mkdir(parents=True, exist_ok=True)
    try:
        wzg = sciezka.resolve().relative_to(dane.resolve()).with_suffix("").as_posix().replace("/", "__")
    except ValueError:
        wzg = sciezka.stem
    przedrostek = wzg + "-"
    cel = kat / f"{przedrostek}{datetime.datetime.now().astimezone().strftime('%Y%m%d-%H%M%S-%f')}.md"
    shutil.copy2(sciezka, cel)
    kopie = sorted(p for p in kat.glob(f"{przedrostek}*.md") if p.name[len(przedrostek) :][:1].isdigit())
    for stara in kopie[:-LIMIT_HISTORII]:
        stara.unlink()
    return cel

def zapisz_atomowo(dane: str | Path, sciezka: Path, tekst: str) -> bool:
    """Zapisuje tekst, gdy różni się od obecnego (stary do historii); False = bez zmian."""
    if sciezka.is_file():
        if sciezka.read_text(encoding="utf-8") == tekst:
            return False
        do_historii(dane, sciezka)
    sciezka.parent.mkdir(parents=True, exist_ok=True)
    tryb = sciezka.stat().st_mode & 0o777 if sciezka.is_file() else NOWY_PLIK
    fd, tmp = tempfile.mkstemp(dir=sciezka.parent, prefix=f".{sciezka.name}.", suffix=".tmp")
    os.fchmod(fd, tryb)  # mkstemp daje 0600; plik bazy zachowuje dotychczasowe prawa
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(tekst)
        os.replace(tmp, sciezka)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return True


def zloz_cv(dane: str | Path) -> Path:
    """Składa `<dane>/cv-bazowe.md` z bazy (poprzednia wersja do historii)."""
    cel = Path(dane).expanduser() / baza_cv.NAZWA_PLIKU
    zapisz_atomowo(dane, cel, baza_cv.zloz_tekst(dane))
    return cel


def linia_wpisu(tresc: str, znacznik: str, zrodlo: str, data: str | None = None) -> str:
    """Nowa linia faktu z adnotacją; sprawdza treść (jedna linia, bez własnej adnotacji) i znacznik."""
    tresc = " ".join((tresc or "").split())
    if not tresc:
        raise BladZapisu("pusta treść faktu")
    if "_(potw." in tresc:
        raise BladZapisu("treść faktu nie może zawierać adnotacji źródła")
    if tresc[:1] in (bc.ZAKAZ, bc.GRANICA):
        raise BladZapisu("znacznik podaj osobno, nie w treści")
    if znacznik not in ZNACZNIKI:
        raise BladZapisu(f"nieznany znacznik {znacznik!r}")
    zrodlo = " ".join((zrodlo or "").split()).replace(",", ";")
    if not zrodlo:
        raise BladZapisu("puste źródło faktu")
    return bc.zloz_linie({"znacznik": znacznik, "tresc": tresc, "adnotacja": bc.adnotacja(data or dzis(), zrodlo)})


def plik_bazy(dane: str | Path, plik: str) -> Path:
    """Ścieżka pliku tematu wewnątrz `baza-nowa/<katalog>/` (baza może jeszcze nie istnieć); wyjście poza bazę to BladZapisu."""
    k, p = Path(dane).expanduser() / bc.BAZA, Path(plik)
    if not bc.czy_plik_tematu(plik):
        raise BladZapisu(f"plik tematu musi mieć postać <katalog>/<nazwa>.md w {', '.join(bc.KATALOGI)}")
    return k / p


def _znajdz(dane: str | Path, skrot: str, miejsce: tuple[str, int] | None = None) -> tuple[Path, dict, dict]:
    k = bc.katalog_bazy(dane)
    for plik in bc.czytaj(dane):
        for w in plik["wpisy"]:
            if w["skrot"] == skrot and (miejsce is None or miejsce == (plik["plik"], w["nr"])):
                return k / plik["plik"], plik, w
    raise BrakWpisu("ten fakt zmienił się w międzyczasie; odśwież i spróbuj jeszcze raz")


def zapisz_zmiane(
    dane: str | Path, sciezka: Path, linie: list[str], zloz: bool = True
) -> bool:
    """Zapisuje plik tematu; `zloz=False` pomija składanie bazowego CV (wywołujący składa je raz po serii zapisów)."""
    zmieniono = zapisz_atomowo(dane, sciezka, "".join(linie))
    if zmieniono and zloz:
        zloz_cv(dane)
    return zmieniono


def zastap(
    dane, skrot, tresc, znacznik=None, zrodlo="panel", data=None, *, kto: str = "", uzasadnienie: str = "", decyzja_id: str = "", oferta: str = "", grupa_id: str = "", miejsce: tuple[str, int] | None = None,
) -> str:
    """Podmienia jedną linię; `znacznik=None` zostawia stary. Zwraca skrót nowej linii."""
    with _ZAMEK_TEMATU:
        sciezka, plik, w = _znajdz(dane, skrot, miejsce)
        nowa = linia_wpisu(tresc, w["znacznik"] if znacznik is None else znacznik, zrodlo, data)
        linie, idx = list(plik["linie"]), w["nr"] - 1
        stara_linia = linie[idx].rstrip("\n")
        linie[idx] = nowa + ("\n" if linie[idx].endswith("\n") else "")
        if zapisz_zmiane(dane, sciezka, linie):
            bd.dopisz(dane, akcja="zastap", plik=plik["plik"], sekcja=w["sekcja"], nr_linii=w["nr"], linia_przed=stara_linia, linia_po=nowa, kto=kto, uzasadnienie=uzasadnienie, decyzja_id=decyzja_id, oferta=oferta, grupa_id=grupa_id)
        return bc.skrot_linii(nowa)


def usun(dane, skrot, *, zloz: bool = True, kto: str = "", uzasadnienie: str = "", decyzja_id: str = "", oferta: str = "", grupa_id: str = "", miejsce: tuple[str, int] | None = None) -> None:
    """Usuwa jedną linię faktu."""
    with _ZAMEK_TEMATU:
        sciezka, plik, w = _znajdz(dane, skrot, miejsce)
        linie, idx = list(plik["linie"]), w["nr"] - 1
        stara_linia = linie[idx].rstrip("\n")
        kotwica_przed = linie[idx - 1].rstrip("\n") if idx > 0 else ""
        kotwica_po = linie[idx + 1].rstrip("\n") if idx + 1 < len(linie) else ""
        del linie[idx]
        if zapisz_zmiane(dane, sciezka, linie, zloz=zloz):
            bd.dopisz(
                dane, akcja="usun", plik=plik["plik"], sekcja=w["sekcja"], nr_linii=w["nr"], linia_przed=stara_linia,
                kto=kto, uzasadnienie=uzasadnienie, decyzja_id=decyzja_id, oferta=oferta,
                kotwica_przed=kotwica_przed, kotwica_po=kotwica_po, grupa_id=grupa_id,
                pozostale_kopie=sum(l.rstrip("\n") == stara_linia for l in linie),
            )


def _miejsce(linie: list[str], sekcja: str) -> int | None:
    """Indeks za ostatnim wpisem sekcji `## sekcja` (pusta sekcja: za nagłówkiem i pustą linią); None = brak."""
    start = next((i for i, x in enumerate(linie) if x.rstrip("\n") == f"## {sekcja}"), None)
    if start is None:
        return None
    ostatni = None
    for i in range(start + 1, len(linie)):
        if linie[i].startswith(("## ", "# ")):
            break
        if linie[i].startswith("- "):
            ostatni = i
    if ostatni is not None:
        return ostatni + 1
    return start + 2 if start + 1 < len(linie) and not linie[start + 1].strip() else start + 1


def dodaj(
    dane, plik, tresc, znacznik="", zrodlo="panel", sekcja=None, data=None, zloz=True, tytul=None,
    *, kto: str = "", uzasadnienie: str = "", decyzja_id: str = "", oferta: str = "", grupa_id: str = "",
) -> str:
    """Dopisuje fakt i zwraca skrót. Przy tworzeniu tematu zachowuje podany tytuł."""
    with _ZAMEK_TEMATU:
        sciezka = plik_bazy(dane, plik)
        nowa = linia_wpisu(tresc, znacznik, zrodlo, data)
        if sciezka.is_file():
            linie = sciezka.read_text(encoding="utf-8").splitlines(keepends=True)
        else:
            nazwa = " ".join(str(tytul or "").splitlines()).strip()
            linie = [f"# {nazwa or sciezka.stem}\n"] + ([f"{bc.TYTUL_WLASNY}\n", "\n"] if nazwa else [])
        if linie and not linie[-1].endswith("\n"):
            linie[-1] += "\n"
        sekcja = " ".join((sekcja or "").split())
        gdzie = _miejsce(linie, sekcja) if sekcja else None
        if gdzie is not None:
            linie.insert(gdzie, nowa + "\n")
            nr_linii = gdzie + 1
        else:
            dopisek = ["\n", f"## {sekcja}\n", "\n"] if sekcja else (["\n"] if linie and linie[-1].startswith("#") else [])
            linie += dopisek + [nowa + "\n"]
            nr_linii = len(linie)
        if zapisz_zmiane(dane, sciezka, linie, zloz):
            bd.dopisz(dane, akcja="dodaj", plik=plik, sekcja=sekcja, nr_linii=nr_linii, linia_przed="", linia_po=nowa, kto=kto, uzasadnienie=uzasadnienie, decyzja_id=decyzja_id, oferta=oferta, grupa_id=grupa_id)
        return bc.skrot_linii(nowa)


def zmien_naglowek(dane: str | Path, plik: str, stary: str, nowy: str, **meta) -> None:
    """Podmienia nagłówek sekcji `## <stary>` na `## <nowy>` przez `automat/baza_cofnij.py`."""
    from automat.baza_cofnij import zmien_naglowek as _zmien

    _zmien(dane, plik, stary, nowy, **meta)


def cofnij(dane: str | Path, id_zmiany: str, *, kto: str = "", uzasadnienie: str = "") -> dict:
    """Cofa jedną zmianę z dziennika przez `automat/baza_cofnij.py`."""
    from automat.baza_cofnij import cofnij as _cofnij

    return _cofnij(dane, id_zmiany, kto=kto, uzasadnienie=uzasadnienie)


def usun_pusty_temat(dane, plik: str) -> None:
    """Usuwa pusty temat i zachowuje kopię jego zawartości w historii."""
    with _ZAMEK_TEMATU:
        sciezka = plik_bazy(dane, plik)
        if not sciezka.is_file():
            raise KonfliktZapisu("Ten temat został już usunięty.")
        if bc.czytaj_plik(sciezka)["wpisy"]:
            raise KonfliktZapisu("Ten temat ma jeszcze fakty. Usuń je najpierw, potem temat.")
        do_historii(dane, sciezka)
        sciezka.unlink()


def przepisz(dane) -> int:
    """Odczyt i zapis całej bazy z pól wpisów (sprawdzenie, że format nic nie gubi); zwraca liczbę zmienionych plików."""
    k = bc.katalog_bazy(dane)
    zmienione = 0
    for plik in bc.czytaj(dane):
        linie = list(plik["linie"])
        for w in plik["wpisy"]:
            if not w["nietypowa"]:
                koniec = "\n" if linie[w["nr"] - 1].endswith("\n") else ""
                linie[w["nr"] - 1] = bc.zloz_linie(w) + koniec
        zmienione += zapisz_atomowo(dane, k / plik["plik"], "".join(linie))
    if zmienione:
        zloz_cv(dane)
    return zmienione


ARGUMENTY = {"przepisz": 0, "cv": 0, "usun": 1, "kontakt": 1, "zastap": 2, "dodaj": 2}
ZNAKI_CLI = {"fakt": "", "zakaz": bc.ZAKAZ, "granica": bc.GRANICA}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Zapis do bazy faktów kandydata.")
    p.add_argument("dane")
    p.add_argument("akcja", choices=tuple(ARGUMENTY))
    p.add_argument("argumenty", nargs="*")
    p.add_argument("--znacznik", choices=tuple(ZNAKI_CLI))
    p.add_argument("--zrodlo", default="panel")
    p.add_argument("--sekcja")
    p.add_argument("--kto", default="")
    p.add_argument("--uzasadnienie", default="")
    a = p.parse_args(argv)
    znak = ZNAKI_CLI.get(a.znacznik)
    if len(x := a.argumenty) != ARGUMENTY[a.akcja]:
        p.error(f"{a.akcja}: oczekiwano {ARGUMENTY[a.akcja]} argumentów")
    try:
        if a.akcja == "przepisz":
            print(f"zmienione pliki: {przepisz(a.dane)}")
        elif a.akcja == "cv":
            print(zloz_cv(a.dane))
        elif a.akcja == "usun":
            usun(a.dane, x[0], kto=a.kto, uzasadnienie=a.uzasadnienie)
            print("usunięto")
        elif a.akcja == "kontakt":
            from automat.baza_kontakt import (
                zloz_kontakt,  # moduł kontaktu importuje ten plik
            )

            print("zmieniono" if zloz_kontakt(a.dane, x[0]) else "bez zmian")
        elif a.akcja == "zastap":
            print(zastap(a.dane, x[0], x[1], znak, a.zrodlo, kto=a.kto, uzasadnienie=a.uzasadnienie))
        else:
            print(dodaj(a.dane, x[0], x[1], znak or "", a.zrodlo, a.sekcja, kto=a.kto, uzasadnienie=a.uzasadnienie))
    except (bc.BladBazy, BladZapisu, KonfliktZapisu) as e:
        print(f"błąd: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
