"""Wyjście potoku (sekcja „Wyjście” skilla `dopasuj-cv`): PDF z ludzką nazwą i kontrolą długości, `do-wysylki.json`, raport.

PDF robi `bin/zrob-pdf.py`, list przechodzi przez `bin/list-md2html.py`, długość mierzy `pdfinfo`.
CV dłuższe niż `potok.max_stron_cv` bez uzasadnienia dostaje skrócenie i filtr faktów (po dodatkowej rundzie stylu zatrzymuje się bez skrócenia).
Dalej za długie po skróceniu to ZATRZYMANA. Raport `bin/zrob-raport.py` powstaje bez otwierania (serwer bez ekranu).
"""

from __future__ import annotations

import re
import shutil

from automat import pracuj_aplikacja as pa, teczka
from automat.kroki_bramki import Zatrzymanie
from automat.kroki_modelu import krok_jak_aplikowac
from automat.kroki_pisanie import poprawka
from automat.weryfikacja import runda
from automat.weryfikacja_styl import PDF_PO_STYLU

PRACUJ_MAKS_NAZWY = pa.MAKS_NAZWY_PLIKU  # pracuj.pl: „Nazwa pliku jest za długa. Maks. 50 znaków”
RX_PL = re.compile(r"[ąćęłńóśźż]", re.IGNORECASE)
RX_UZASADNIENIE = re.compile(
    r"(\d|cztery|four|more than three|ponad trzy)[^\n]{0,40}(stron|pages)",
    re.IGNORECASE,
)


def jezyk(tekst: str) -> str:
    """„pl”, gdy w tekście jest co najmniej 1 polska litera na 200 znaków; inaczej „en”."""
    return (
        "pl"
        if len(RX_PL.findall(tekst or "")) * 200 >= max(len(tekst or ""), 1)
        else "en"
    )


def _pdf(k, html: str, wyjscie: str, *flagi) -> None:
    w = teczka.uruchom_skrypt(
        k.narzedzia.repo, "zrob-pdf.py", k.kat / html, "-o", k.kat / wyjscie, *flagi
    )
    if w.returncode != 0 or not (k.kat / wyjscie).is_file():
        raise Zatrzymanie(f"PDF: {html} nie dał pliku", (w.stderr or w.stdout)[-300:])


def krok_pdf(k) -> None:
    """CV i list w PDF z nazwami ludzkimi; za długie CV: jedno skrócenie i filtr faktów."""
    maks = int(k.kon["potok"]["max_stron_cv"])
    uklad = k.kon["potok"].get("uklad_pdf", "ats")
    flagi_cv = ("--uklad", uklad) if uklad != "ats" else ()
    _pdf(k, "cv-dopasowane.html", "cv-dopasowane.pdf", *flagi_cv)
    strony = teczka.strony_pdf(k.kat / "cv-dopasowane.pdf")
    uzasad = (
        (k.kat / "uzasadnienie-zmian.md").read_text(encoding="utf-8")
        if (k.kat / "uzasadnienie-zmian.md").is_file()
        else ""
    )
    za_dlugi = strony and strony > maks and not RX_UZASADNIENIE.search(uzasad)
    if za_dlugi and k.dane.get(PDF_PO_STYLU):
        raise Zatrzymanie(f"PDF: CV ma {strony} stron po poprawce stylu, bez uzasadnienia (limit: {maks})",
                          f"pdfinfo: Pages {strony}")
    if za_dlugi:
        uwaga = (
            f"CV ma {strony} stron, cel to 2-{maks} (sekcja „DŁUGOŚĆ CV”): przenieś słabsze punkty do listu albo "
            "notatki na rozmowę, nie kasuj dowodów; w uzasadnieniu zmian odnotuj, co zeszło z CV i dokąd trafiło."
        )
        poprawka(k, "skrocenie", [{"filtr": "długość", "uwagi": uwaga}], [])
        wyniki = runda(k, 9, ["cv-filtr-faktow"], [])
        if wyniki["cv-filtr-faktow"][0] != "OK":
            raise Zatrzymanie(
                "skrócenie CV: filtr faktów dał POPRAW",
                wyniki["cv-filtr-faktow"][1][-300:],
            )
        _pdf(k, "cv-dopasowane.html", "cv-dopasowane.pdf", *flagi_cv)
        strony = teczka.strony_pdf(k.kat / "cv-dopasowane.pdf")
        if strony and strony > maks:
            raise Zatrzymanie(
                f"CV ma {strony} stron po skróceniu, bez uzasadnienia",
                f"pdfinfo: Pages {strony}",
            )
    if strony is None:
        k.pytania.dodaj("wyjście", "Nie zmierzono liczby stron CV (pdfinfo bez wyniku); sprawdź długość przed wysyłką.",
                        "cv-dopasowane.pdf")
    k.dane["strony_cv"] = strony
    nazwy = nazwy_wysylki(k)
    shutil.copy2(k.kat / "cv-dopasowane.pdf", k.kat / nazwy["cv"])
    if nazwy["list"]:
        w = teczka.uruchom_skrypt(k.narzedzia.repo, "list-md2html.py", k.kat / "list-motywacyjny.md",
                                  "-o", k.kat / "list-motywacyjny.html", "--jezyk", nazwy["jezyk"],
                                  *(["--kandydat", kand] if (kand := k.kon["sciezki"].get("kandydat")) else []))
        if w.returncode != 0:
            raise Zatrzymanie("PDF listu: list-md2html.py nie zadziałał", (w.stderr or w.stdout)[-300:])
        if "UWAGA: brak stopki" in (w.stderr or ""):
            k.pytania.dodaj("wyjście", "List motywacyjny bez stopki kontaktu: ustaw [sciezki] kandydat w automat.toml "
                            "i dane kandydata (albo [stopka]) w kandydat.toml.", "list-motywacyjny.pdf")
        _pdf(k, "list-motywacyjny.html", nazwy["list"], "--surowy", "--force")
    k.dane["pliki_wysylki"] = {"cv": nazwy["cv"], "list": nazwy["list"], "strony_cv": strony}


def formularz_pracuj(k) -> bool:
    """Czy pliki pójdą przez formularz Pracuj.pl: system z formularza (także dawne „pracuj.pl”) albo adres wysyłki."""
    form = k.dane.get("formularz") or {}
    return pa.czy_system_pracuj(form.get("system")) or pa.czy_pracuj(form.get("adres") or k.dane.get("kanal_url") or "")


def nazwy_wysylki(k) -> dict:
    """Ludzkie nazwy plików do wysyłki (te same przed filtrami i po PDF); pracuj.pl: do 50 znaków, „List-…”."""
    kandydat, firma = k.dane.get("kandydat") or {}, k.oferta.get("firma", "")
    jez = jezyk((k.kat / "cv-dopasowane.md").read_text(encoding="utf-8"))
    limit = {"maks": PRACUJ_MAKS_NAZWY, "krotki_list": True} if formularz_pracuj(k) else {}
    lista = teczka.nazwa_ludzka("list", kandydat, firma, jez, **limit) if (k.kat / "list-motywacyjny.md").is_file() else None
    return {"cv": teczka.nazwa_ludzka("cv", kandydat, firma, jez, **limit), "list": lista, "jezyk": jez}


def krok_jak_aplikowac_przed_filtrami(k) -> None:
    """`jak-aplikowac.md` przed weryfikacją, żeby filtry sprawdziły też teksty do wklejenia (przegląd KW2)."""
    k.dane["pliki_wysylki"] = {x: v for x, v in nazwy_wysylki(k).items() if x != "jezyk"}
    krok_jak_aplikowac(k)


def krok_wyjscie(k) -> None:
    """`do-wysylki.json` z sha256 i kolejnością wgrywania, `pytania.md`, `raport.html`."""
    form, pliki = k.dane["formularz"], k.dane["pliki_wysylki"]
    brak_linku = k.dane.get("brak_linku_wysylki") or form.get("brak_linku_wysylki")
    teczka.do_wysylki(
        k.kat,
        "brak formularza" if brak_linku else f"{form.get('system')} ({k.oferta.get('firma')})",
        "" if brak_linku else k.dane["kanal_url"],
        pliki["cv"],
        pliki["list"],
        [pliki["list"], pliki["cv"]] if formularz_pracuj(k) and pliki["list"] else None,
        brak_linku_wysylki=brak_linku,
    )
    k.pytania.zapisz(f"{k.oferta.get('firma')}, {k.oferta.get('tytul')}")
    w = teczka.uruchom_skrypt(k.narzedzia.repo, "zrob-raport.py", k.kat)
    if w.returncode != 0 or not (k.kat / "raport.html").is_file():
        k.pytania.dodaj(
            "wyjście",
            "Raport HTML nie powstał; teczka jest kompletna bez niego.",
            (w.stderr or "")[-200:],
        )
