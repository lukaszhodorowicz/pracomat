"""Tekst z wgranego pliku CV: PDF (także profil LinkedIn zapisany jako PDF) i DOCX, wyciągany w Pythonie bez programów systemowych.

PDF czyta biblioteka `pypdf` (czysty Python, licencja BSD-3-Clause), ładowana dopiero przy pierwszym pliku. DOCX to
archiwum ZIP z XML-em, więc wystarcza biblioteka standardowa (`zipfile`, `xml.etree`): akapity, tabele, nagłówki i
stopki w kolejności dokumentu. Wynik trafia do pola „Treść CV”, gdzie użytkownik go widzi i może poprawić, zanim model
wyciągnie fakty. `pola_formularza` rozbiera też żądanie `multipart/form-data` (plik + pola) bez usuniętego modułu `cgi`.
"""

from __future__ import annotations

import io
import re
import zipfile
from urllib.parse import parse_qs
from xml.etree import ElementTree

MAKS_PLIK = 10_000_000  # bajtów wgranego pliku
MAKS_XML = 20_000_000  # bajtów jednej części DOCX po rozpakowaniu
MAKS_STRON = 40
MAKS_ZNAKOW = 60_000  # tyle mieści się z zapasem w formularzu „Treść CV” (200 kB żądania)
MIN_ZNAKOW = 40
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ZASTEPCZA = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
RX_NUMER_STRONY = re.compile(r"^\s*(?:Page|Strona)\s+\d+\s+(?:of|z)\s+\d+\s*$", re.IGNORECASE)
RX_NAGLOWEK = re.compile(rb'(?i)\b(name|filename)="([^"]*)"')
ROZSZERZENIA = (".pdf", ".docx")


class BladPliku(Exception):
    """Zdanie dla użytkownika, dlaczego z pliku nie da się wziąć tekstu."""


def _porzadkuj(tekst: str) -> str:
    """Usuwa numery stron i nadmiarowe puste linie; zostawia treść i kolejność."""
    linie, puste = [], 0
    for linia in tekst.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").split("\n"):
        linia = re.sub(r"[ \t\xa0]+", " ", linia).strip()
        if RX_NUMER_STRONY.match(linia):
            continue
        puste = puste + 1 if not linia else 0
        if puste <= 1:
            linie.append(linia)
    return "\n".join(linie).strip()


def z_pdf(dane: bytes) -> str:
    """Tekst wszystkich stron PDF w kolejności czytania."""
    try:
        from pypdf import PdfReader  # noqa: PLC0415 — biblioteka potrzebna dopiero przy wgraniu PDF
    except ImportError:
        raise BladPliku(
            "Na tym komputerze brakuje biblioteki do czytania PDF (pypdf). Uruchom „pip install -r requirements.txt” "
            "albo wklej tekst CV ręcznie."
        ) from None
    try:
        czytnik = PdfReader(io.BytesIO(dane))
        if czytnik.is_encrypted and not czytnik.decrypt(""):
            raise BladPliku("Ten PDF jest zabezpieczony hasłem. Zapisz go bez hasła albo wklej tekst CV ręcznie.")
        if len(czytnik.pages) > MAKS_STRON:
            raise BladPliku(f"Ten PDF ma ponad {MAKS_STRON} stron, więc to raczej nie CV. Wgraj samo CV.")
        strony = [strona.extract_text() or "" for strona in czytnik.pages]
    except BladPliku:
        raise
    except Exception:  # noqa: BLE001 — pypdf zgłasza wiele rodzajów błędów na uszkodzonych plikach
        raise BladPliku("Nie mogę odczytać tego pliku PDF: jest uszkodzony albo ma nietypową budowę. Wklej tekst CV ręcznie.") from None
    return "\n\n".join(strony)


def _tekst_akapitu(akapit) -> str:
    kawalki = []

    def przejdz(wezel) -> None:
        for dziecko in wezel:
            if dziecko.tag == ZASTEPCZA:  # ta sama treść drugi raz, dla starszych programów
                continue
            if dziecko.tag == W + "t":
                kawalki.append(dziecko.text or "")
            elif dziecko.tag == W + "tab":
                kawalki.append("\t")
            elif dziecko.tag in (W + "br", W + "cr"):
                kawalki.append("\n")
            elif dziecko.tag != W + "p":  # zagnieżdżony akapit (pole tekstowe) wyjdzie osobno
                przejdz(dziecko)

    przejdz(akapit)
    return "".join(kawalki)


def _tekst_xml(xml: bytes) -> list:
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise BladPliku("Ten plik Word ma nietypową budowę. Zapisz go ponownie jako .docx albo wklej tekst CV ręcznie.")
    return [_tekst_akapitu(p) for p in ElementTree.fromstring(xml).iter(W + "p")]  # noqa: S314 — bez DTD i encji


def z_docx(dane: bytes) -> str:
    """Tekst dokumentu Word: nagłówki, treść (akapity i komórki tabel po kolei), stopki."""
    try:
        with zipfile.ZipFile(io.BytesIO(dane)) as archiwum:
            nazwy = archiwum.namelist()
            if "word/document.xml" not in nazwy:
                raise BladPliku("To nie jest dokument Word (.docx). Wgraj plik PDF albo DOCX.")
            czesci = (
                sorted(n for n in nazwy if re.fullmatch(r"word/header\d*\.xml", n))
                + ["word/document.xml"]
                + sorted(n for n in nazwy if re.fullmatch(r"word/footer\d*\.xml", n))
            )
            akapity = []
            for nazwa in czesci:
                if archiwum.getinfo(nazwa).file_size > MAKS_XML:
                    raise BladPliku("Ten dokument Word jest za duży. Wgraj samo CV.")
                akapity += _tekst_xml(archiwum.read(nazwa))
    except BladPliku:
        raise
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, OSError, RuntimeError):
        raise BladPliku("Nie mogę odczytać tego pliku Word: jest uszkodzony. Wklej tekst CV ręcznie.") from None
    return "\n".join(akapity)


def tekst_z_pliku(nazwa: str, dane: bytes) -> str:
    """Tekst CV z pliku PDF albo DOCX (rodzaj z pierwszych bajtów, nie z nazwy); kłopot to `BladPliku` ze zdaniem dla człowieka."""
    if not dane:
        raise BladPliku("Wybierz plik z CV (PDF albo DOCX), a potem kliknij „Wczytaj plik”.")
    if len(dane) > MAKS_PLIK:
        raise BladPliku("Ten plik jest za duży (ponad 10 MB). Wgraj samo CV.")
    if dane.lstrip()[:5] == b"%PDF-":
        tekst = z_pdf(dane)
    elif dane[:2] == b"PK":
        tekst = z_docx(dane)
    elif str(nazwa).lower().endswith(".doc"):
        raise BladPliku("Stary format Worda (.doc) nie jest obsługiwany. Zapisz plik jako .docx albo PDF i wgraj jeszcze raz.")
    else:
        raise BladPliku("Obsługuję pliki PDF i DOCX. Wgraj CV w jednym z tych formatów albo wklej tekst.")
    tekst = _porzadkuj(tekst)
    if len(tekst) < MIN_ZNAKOW:
        raise BladPliku(
            "W tym pliku nie ma tekstu do odczytania (to może być skan albo zdjęcie). Wklej tekst CV ręcznie."
        )
    if len(tekst) > MAKS_ZNAKOW:
        raise BladPliku("Tekst z tego pliku jest za długi na CV. Wgraj samo CV albo wklej jego treść.")
    return tekst


def pola_formularza(typ_tresci: str, cialo: bytes) -> dict:
    """Pola żądania POST jako {nazwa: [wartości]}; przy `multipart/form-data` plik to bajty, a jego nazwa leży w `<pole>.nazwa`."""
    m = re.search(r'boundary="?([^";]+)"?', typ_tresci or "")
    if not (typ_tresci or "").lower().startswith("multipart/form-data") or not m:
        return parse_qs(cialo.decode("utf-8", "replace"), keep_blank_values=True)
    pola: dict = {}
    for kawalek in (b"\r\n" + cialo).split(b"\r\n--" + m.group(1).encode("ascii", "replace"))[1:]:
        if kawalek.startswith(b"--"):
            break
        naglowki, _, tresc = kawalek.removeprefix(b"\r\n").partition(b"\r\n\r\n")
        opis = {k.decode().lower(): v.decode("utf-8", "replace") for k, v in RX_NAGLOWEK.findall(naglowki)}
        if "name" not in opis:
            continue
        if "filename" in opis:
            pola.setdefault(opis["name"], []).append(tresc)
            pola.setdefault(opis["name"] + ".nazwa", []).append(opis["filename"])
        else:
            pola.setdefault(opis["name"], []).append(tresc.decode("utf-8", "replace"))
    return pola
