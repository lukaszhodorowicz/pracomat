"""Dane deklarowane przez kandydata dla jednoznacznych pól tekstowych formularzy."""

from pathlib import Path
import re
from urllib.parse import urlsplit

SEKCJA = "dane_formularzy"
PLIK_KONTAKT = "dane-kontaktowe"
POLA_TEKSTOWE = {
    "lokalizacja": r"^(?:city and country|miasto i kraj)\s*\??$",
    "portfolio": r"^(?:link (?:do )?portfolio|portfolio(?: (?:url|link))?)\s*\??$",
    "link": r"^(?:additional (?:professional )?link|dodatkowy link)\s*\??$",
    "tryb": r"^(?:preferred work (?:mode|arrangement)|preferowany tryb pracy)\s*\??$",
    "umowa": r"^(?:preferred contract type|preferowana forma współpracy|forma współpracy)\s*\??$",
    "dostepnosc": r"^(?:notice period|okres wypowiedzenia|availability|dostępność)\s*\??$",
    "rodo": r"^(?:gdpr clause|klauzula rodo)\s*\??$",
}
WZORCE = {klucz: re.compile(wzor, re.IGNORECASE) for klucz, wzor in POLA_TEKSTOWE.items()}
WALUTA_LUB_JEDNOSTKA = re.compile(
    r"(?i)\b(?:PLN|USD|EUR|GBP|CAD|CHF|zł|hourly|monthly|annual|net|gross|netto|brutto)\b|[$€£]"
)
RX_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
RX_URL = re.compile(r"https?://\S+")
POLA_KONTAKTU = {
    "imię i nazwisko": "imie_nazwisko",
    "imie i nazwisko": "imie_nazwisko",
    "e-mail": "email",
    "email": "email",
    "adres e-mail": "email",
    "telefon": "telefon",
    "miasto": "lokalizacja",
    "miasto i kraj": "lokalizacja",
    "miejsce zamieszkania": "lokalizacja",
    "lokalizacja": "lokalizacja",
    "kraj": "lokalizacja",
    "linkedin": "linkedin",
    "profil linkedin": "linkedin",
    "profil na linkedin": "linkedin",
    "dodatkowy link": "link",
    "strona własna": "link",
    "github": "link",
    "dribbble": "link",
    "behance": "link",
    "tryb pracy": "tryb",
    "preferowany tryb pracy": "tryb",
    "forma współpracy": "umowa",
    "forma zatrudnienia": "umowa",
    "klauzula rodo": "rodo",
    "klauzula do cv po polsku": "rodo",
    "klauzula rodo do cv i formularzy": "rodo",
}
POLA_URL = frozenset({"linkedin", "portfolio", "link"})


def _url(tekst: str) -> str:
    m = RX_URL.search(tekst)
    if not m:
        return ""
    adres = m.group(0).rstrip(".,;)\"'»”")
    try:
        u = urlsplit(adres)
    except ValueError:
        return ""
    return adres if u.scheme in ("http", "https") and u.hostname else ""


def pole_kontaktu(wpis: dict) -> tuple[str, str] | None:
    """(klucz_formularza, wartość) dla wpisu kontaktowego z `dane-kontaktowe.md`, albo None."""
    if wpis.get("znacznik") or Path(wpis.get("plik", "")).stem != PLIK_KONTAKT:
        return None
    nazwa = " ".join(str(wpis.get("nazwa") or "").split()).casefold()
    klucz = "portfolio" if nazwa == "portfolio" or nazwa.startswith("portfolio ") else POLA_KONTAKTU.get(nazwa)
    if not klucz:
        return None
    tresc = str(wpis.get("tresc") or "")
    _, sep, po = tresc.partition(" — ")
    if not sep:
        _, sep, po = tresc.partition(":")
    wartosc = po.strip() if sep else ""
    if not wartosc:
        return None
    if klucz in POLA_URL:
        adres = _url(wartosc)
        return (klucz, adres) if adres else None
    if klucz == "rodo":
        tekst = wartosc.strip().strip('„”"')
        return (klucz, tekst) if tekst else None
    tekst = wartosc.split(";", 1)[0].strip().rstrip(".")
    if klucz == "email":
        return (klucz, tekst) if RX_EMAIL.fullmatch(tekst) else None
    return (klucz, tekst) if tekst else None


def z_bazy_kontaktu(pliki: list[dict]) -> dict[str, str]:
    """Wartości pól zakładki „Dane do formularzy” odczytane z `00-rdzen/dane-kontaktowe.md`."""
    wynik: dict[str, str] = {}
    lokalizacja_kraj = False
    for plik in pliki:
        if Path(plik["plik"]).stem != PLIK_KONTAKT:
            continue
        for wpis in plik["wpisy"]:
            para = pole_kontaktu(wpis)
            if not para:
                continue
            klucz, tekst = para
            jest_kraj = str(wpis.get("nazwa") or "").strip().casefold() == "kraj"
            if klucz not in wynik or (klucz == "lokalizacja" and lokalizacja_kraj and not jest_kraj):
                wynik[klucz] = tekst
                if klucz == "lokalizacja":
                    lokalizacja_kraj = jest_kraj
    return wynik


def pole_stale(etykieta: str, pensja: bool = False) -> str:
    if pensja:
        b2b = re.search(r"\bb2b\b", etykieta, re.IGNORECASE)
        uop = re.search(r"\b(?:uop|umow[ayę] o pracę)\b", etykieta, re.IGNORECASE)
        if bool(b2b) != bool(uop):
            return "pensja_b2b" if b2b else "pensja_uop"
    return next((klucz for klucz, rx in WZORCE.items() if rx.search(etykieta)), "")


def wartosc(kandydat: dict, klucz: str) -> str:
    return str((kandydat.get(SEKCJA) or {}).get(klucz) or "")


def odpowiedz(pole: dict, kandydat: dict, klucz: str) -> str:
    if pole.get("typ", "tekst") != "tekst" or pole.get("opcje") or pole.get("options"):
        return ""
    tekst = wartosc(kandydat, klucz)
    if klucz in ("pensja_b2b", "pensja_uop"):
        jednostki = set(WALUTA_LUB_JEDNOSTKA.findall(pole["etykieta"].casefold()))
        if not jednostki.issubset(WALUTA_LUB_JEDNOSTKA.findall(tekst.casefold())):
            return ""
    return tekst
