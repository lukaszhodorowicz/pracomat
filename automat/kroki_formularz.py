"""Krok 0.7 skilla `dopasuj-cv` bez modelu: co przyjmuje formularz i które pola wymagają właściciela → `formularz.json`.

Źródło pól: zwiad API z kroku kanału (Ashby, Greenhouse; Lever i Workable bez pól). Gdy API nie
daje pełnej listy, werdykt kanału przychodzi z tabeli `references/co-przyjmuje-kanal.md` jako
przesłanka. Każde pole dostaje kategorię: kontakt, plik, deklaracja, zgoda albo otwarte.
Deklaracja bez odpowiedzi w `config/kandydat.toml` to pytanie rodzaju `blokuje` (tryb samodzielny).
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

from automat import dane_formularzy, formularz_pensja, pracuj_aplikacja as pa, teczka

TABELA = "skills/dopasuj-cv/references/co-przyjmuje-kanal.md"
KONTAKT = {
    "imie": re.compile(r"^(first name|imi[eę]|given name)\b", re.IGNORECASE),
    "nazwisko": re.compile(
        r"^(last name|nazwisko|surname|family name)\b", re.IGNORECASE
    ),
    "imie_nazwisko": re.compile(
        r"^(full name|name|imi[eę] i nazwisko)$", re.IGNORECASE
    ),
    "email": re.compile(r"e-?mail", re.IGNORECASE),
    "telefon": re.compile(r"phone|telefon", re.IGNORECASE),
    "linkedin": re.compile(r"linkedin", re.IGNORECASE),
    "kraj": re.compile(
        r"^(country|kraj)\b|country in which you are located|^(current )?location\??$"
        r"|^where are you (currently )?(located|based)\b",
        re.IGNORECASE,
    ),
}
STALE = {
    "prawo_do_pracy": re.compile(
        r"authori[sz]ed to work|right to work|legally (eligible|able) to work|prawo do pracy",
        re.IGNORECASE,
    ),
    "sponsoring_wizy": re.compile(r"sponsor", re.IGNORECASE),
    "zrodlo_ogloszenia": re.compile(
        r"how did you (hear|find)|skąd (się )?(wiesz|dowiedział)|^(application |referral )?source\??$",
        re.IGNORECASE,
    ),
}
DEKLARACJA = re.compile(
    r"salary|rate|compensation|wynagrodz|stawk|expected pay|pensj|zarobk|"
    r"oczekiwan\w*\s+(?:finans|płac|plac|wynagr)|"
    r"start date|notice period|when can you start|"
    r"availab|dostępn|relocat|relokac|hours per week|godzin|budget|revenue|how many words",
    re.IGNORECASE,
)
ZGODA = re.compile(r"agree|privacy|consent|zgod|regulamin|terms|policy|gdpr|rodo", re.IGNORECASE)
DEMOGRAFIA = re.compile(
    r"gender|pronoun|ethnic|race|veteran|disabilit|płeć|zaimk", re.IGNORECASE
)


def _odpowiedz_pensja(pole: dict, kandydat: dict) -> str:
    """Własna odpowiedź `stale_odpowiedzi.pensja` dla pola tekstowego bez opcji o oczekiwania finansowe."""
    if pole.get("typ", "tekst") != "tekst" or _opcje_pola(pole):
        return ""
    stale = kandydat.get("stale_odpowiedzi") or {}
    wartosc = str(stale.get("pensja") or "").strip()
    if wartosc and wartosc.casefold() != "nie podawaj":
        return wartosc
    return ""


def kategoria(pole: dict) -> str:
    """Kategoria pola po etykiecie i typie: plik, zgoda, kontakt, deklaracja, demografia albo otwarte."""
    e = pole["etykieta"]
    if pole["typ"] == "plik":
        return "plik"
    if ZGODA.search(e) and pole["typ"] in ("wybor", "tak/nie"):
        return "zgoda"
    # deklaracja przed kontaktem: „relocate to our London location” to pytanie do właściciela, nie „Poland”
    if DEKLARACJA.search(e) or formularz_pensja.dotyczy_pensji(e):
        return "deklaracja"
    if dane_formularzy.pole_stale(e):
        return "deklaracja"
    if any(rx.search(e) for rx in KONTAKT.values()) or any(
        rx.search(e) for rx in STALE.values()
    ):
        return "kontakt"
    if DEMOGRAFIA.search(e):
        return "demografia"
    return "otwarte"


def odpowiedz_stala(pole: dict, kandydat: dict) -> str:
    """Odpowiedź z `kandydat.toml` dla pól kontaktowych, stałych i tekstowych oczekiwań finansowych; pusty tekst, gdy brak."""
    e = pole["etykieta"]
    pensja = formularz_pensja.pytanie_o_pensje(e)
    klucz = dane_formularzy.pole_stale(e, pensja)
    if klucz and (not pensja or klucz in (kandydat.get(dane_formularzy.SEKCJA) or {})):
        return dane_formularzy.odpowiedz(pole, kandydat, klucz)
    if pensja:
        return _odpowiedz_pensja(pole, kandydat)
    if DEKLARACJA.search(e) or formularz_pensja.dotyczy_pensji(e):
        return ""
    for klucz, rx in KONTAKT.items():
        if rx.search(e):
            if klucz == "imie_nazwisko":
                return " ".join(
                    x for x in (kandydat.get("imie"), kandydat.get("nazwisko")) if x
                )
            return str(kandydat.get(klucz) or "")
    stale = kandydat.get("stale_odpowiedzi") or {}
    for klucz, rx in STALE.items():
        if rx.search(e):
            return str(stale.get(klucz) or "")
    return ""


def werdykt_z_tabeli(repo: Path, system: str) -> str | None:
    """Werdykt z tabeli empirycznej po nazwie systemu (przesłanka, nie dowód); None, gdy brak wiersza."""
    try:
        linie = (Path(repo) / TABELA).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for linia in linie:
        komorki = [c.strip(" *") for c in linia.split("|")]
        if len(komorki) > 2 and system and system.lower() in komorki[1].lower():
            return "TYLKO CV" if "tylko cv" in komorki[2].lower() else "CV+LIST"
    return None


def formularz_pracuj(url: str) -> dict:
    """Formularz „Aplikuj szybko” pracuj.pl z pamięci projektu (pola nie są dostępne bez logowania)."""
    pola = [
        {"id": "cv", "etykieta": "CV (plik)", "typ": "plik", "wymagane": True, "opcje": []},
        {"id": "zalaczniki", "etykieta": "Dodatkowe załączniki: list motywacyjny (plik)", "typ": "plik",
         "wymagane": False, "opcje": []},
        {"id": "wiadomosc", "etykieta": "Wiadomość do pracodawcy (maks. 500 znaków)", "typ": "tekst",
         "wymagane": False, "opcje": [], "limit_znakow": 500},
    ]
    return {"system": pa.SYSTEM, "zrodlo": "pamięć projektu (feedback_pracuj_limity_formularza, "
            "feedback_pracuj_wgranie_cv_wysyla_zgloszenie)", "adres": url, "pola": pola, "pelny": True,
            "pole_listu": True, "pole_pliku_cv": True, "werdykt_kanalu": "CV+LIST",
            "uwagi": ["nazwa pliku do 50 znaków", "e-mail tylko z konta (do odczytu)", "do 6 CV na koncie",
                      "wgrywanie: list najpierw, CV na końcu (samo wgranie CV wysyła zgłoszenie)",
                      "po wysyłce kwestionariusz pracodawcy (ma „Pomiń”)"]}


_SYGNATURA_PNG = b"\x89PNG\r\n\x1a\n"
NAZWA_ZRZUTU_ZWIADU = "zrzut-formularz.png"


def _zapisz_zrzut_zwiadu(k, url: str, form: dict) -> None:
    """Zapisuje prawdziwy zrzut PNG strony formularza do `_zwiad/zrzut-formularz.png`; błąd nie przerywa kroku."""
    if not str(url or "").startswith(("http://", "https://")):
        return
    zrzuc = getattr(k.narzedzia, "zrzut_strony", None)
    if not callable(zrzuc):
        return
    try:
        dane = zrzuc(url)
    except Exception:  # noqa: BLE001 — zrzut ze zwiadu jest pomocniczy i nigdy nie zatrzymuje potoku
        return
    if not isinstance(dane, (bytes, bytearray)) or not bytes(dane).startswith(_SYGNATURA_PNG):
        return
    try:
        cel = k.kat / "_zwiad" / NAZWA_ZRZUTU_ZWIADU
        cel.parent.mkdir(parents=True, exist_ok=True)
        cel.write_bytes(bytes(dane))
        form["zrzut"] = NAZWA_ZRZUTU_ZWIADU
    except OSError:
        return


def _opcje_pola(pole: dict) -> list[str]:
    opcje = [
        " ".join(str(o).split()) for o in (pole.get("opcje") or []) if str(o).strip()
    ]
    if opcje:
        return opcje
    return ["Tak", "Nie"] if pole.get("typ") == "tak/nie" else []


def krok_formularz(k) -> None:
    """Zapisuje `formularz.json`; braki deklaracji i zgody idą do `pytania.md`."""
    zw = k.dane.get("zwiad")
    url = k.dane["kanal_url"]
    kandydat = k.dane.get("kandydat") or {}
    if not (kandydat.get("imie") and kandydat.get("nazwisko")):
        k.pytania.dodaj(
            "0.7 formularz",
            "Brak imienia i nazwiska w config/kandydat.toml: pliki do wysyłki nie dostaną "
            "ludzkiej nazwy, a formularz pól kontaktowych.",
            "sciezki.kandydat",
            "blokuje",
        )
    if brak_linku := k.dane.get("brak_linku_wysylki"):
        form = {
            "system": "brak formularza",
            "zrodlo": "brak linku do wysyłki",
            "adres": "",
            "adres_ogloszenia": url,
            "pola": [],
            "pelny": False,
            "pole_listu": False,
            "pole_pliku_cv": False,
            "werdykt_kanalu": "CV+LIST",
            "werdykt_zrodlo": "brak formularza (domyślnie CV+LIST)",
            "brak_linku_wysylki": brak_linku,
        }
        k.dane["formularz"] = form
        teczka.zapisz(k.kat, "formularz.json", form)
        return
    if pa.czy_system_pracuj(k.dane.get("system_kanalu")):
        form = formularz_pracuj(url)
        for p in form["pola"]:
            p["kategoria"], p["odpowiedz_stala"] = ("plik" if p["typ"] == "plik" else "otwarte"), ""
        k.pytania.dodaj("0.7 formularz", "pracuj.pl: po wysyłce pokaże kwestionariusz pracodawcy (oczekiwania "
                        "finansowe w przedziałach); przy wysyłce zdecyduj lub wybierz „Pomiń”.", "formularz.json")
        _zapisz_zrzut_zwiadu(k, url, form)
        k.dane["formularz"] = form
        teczka.zapisz(k.kat, "formularz.json", form)
        return
    host = (urlparse(url).hostname or "").removeprefix("www.")
    system = (
        zw["system"]
        if zw
        else next(
            (
                s.nazwa
                for s in k.kon.systemy.values()
                if any(host == d or host.endswith("." + d) for d in s.domeny)
            ),
            host,
        )
    )
    form = (
        dict(zw)
        if zw
        else {
            "system": system,
            "zrodlo": "brak API",
            "adres": url,
            "pola": [],
            "pelny": False,
            "pole_listu": False,
            "pole_pliku_cv": False,
            "werdykt_kanalu": None,
        }
    )
    kandydat = k.dane.get("kandydat") or {}
    for p in form["pola"]:
        p["kategoria"] = kategoria(p)
        p["odpowiedz_stala"] = (
            odpowiedz_stala(p, kandydat)
            if p["kategoria"] in ("kontakt", "deklaracja")
            else ""
        )
        if not p["wymagane"]:
            continue
        if p["kategoria"] == "kontakt" and not p["odpowiedz_stala"]:
            k.pytania.dodaj(
                "0.7 formularz",
                f"Pole wymagane „{p['etykieta']}”: brak wartości w kandydat.toml.",
                "formularz.json",
                "blokuje",
                opcje=_opcje_pola(p),
            )
        elif p["kategoria"] == "deklaracja" and not p["odpowiedz_stala"]:
            k.pytania.dodaj(
                "0.7 formularz",
                f"Pole wymagane „{p['etykieta']}” to deklaracja pod tę ofertę: potrzebna jest Twoja decyzja.",
                "formularz.json",
                "blokuje",
                opcje=_opcje_pola(p),
            )
        elif p["kategoria"] == "zgoda":
            k.pytania.dodaj(
                "0.7 formularz",
                f"Zgoda „{p['etykieta'][:120]}” — zaznaczasz przy wysyłce.",
                "formularz.json",
                "flaga",
            )
    if not form["werdykt_kanalu"]:
        form["werdykt_kanalu"] = werdykt_z_tabeli(k.narzedzia.repo, system) or "CV+LIST"
        form["werdykt_zrodlo"] = "tabela co-przyjmuje-kanal.md (przesłanka)"
        k.pytania.dodaj(
            "0.7 formularz",
            "Lista pól formularza niepełna: agent wysyłki sprawdzi ją na stronie.",
            f"system {system}, werdykt z tabeli: {form['werdykt_kanalu']}",
        )
    else:
        form["werdykt_zrodlo"] = "pola formularza z API"
    _zapisz_zrzut_zwiadu(k, url, form)
    k.dane["formularz"] = form
    teczka.zapisz(k.kat, "formularz.json", form)
