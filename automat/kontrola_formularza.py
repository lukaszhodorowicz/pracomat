"""Kontrole formularza bez przeglądarki (czyste funkcje): firma i tytuł, wartości z teczki, deklaracje, pliki, zatrzymania.

Wejściem jest spis strony z `safari_js.SPIS` (adres, pola, przyciski, captcha, błędy). Kod, nie model,
decyduje o zatrzymaniu i o tym, czy wartość wolno wpisać: każda wartość musi występować w teczce
(odpowiedzi do formularza, list, CV) albo w kandydat.toml. Firmę porównujemy zawsze (LEARNED.md).
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from automat import pracuj_aplikacja
from automat.odmowa_portalu import ODMOWA  # noqa: F401 — dostępny też jako kf.ODMOWA
from automat.odmowa_portalu import powod as powod_odmowy

FORMY = set(
    "sp z o oo s a sa spolka gmbh inc ltd llc co group sk ag bv plc limited corp corporation".split()
)
NIEZNACZACE = set(
    "and the for with oraz dla der die und w i of to in".split()
)
DEKLARACJE = re.compile(
    r"wynagrodz|pensj|salary|compensation|stawk|rate\b|zarobk|oczekiwania finans|"
    r"start|dostępn|dostepn|availab|notice|okres wypowiedz|relokac|relocat|przeprowadz",
    re.IGNORECASE,
)
ZGODY = re.compile(
    r"zgod|consent|marketing|newsletter|przyszł|przyszl|future (?:recruit|opportun)|talent pool|"
    r"obserwuj|follow\b|subscribe|subskryb",
    re.IGNORECASE,
)
CAPTCHA = re.compile(
    r"captcha|recaptcha|hcaptcha|turnstile|nie jestem robotem|i'?m not a robot", re.I
)
LOGOWANIE = re.compile(
    r"/(login|logowanie|signin|sign-in|auth|zaloguj)\b|accounts\.", re.I
)
KONTO = re.compile(
    r"signup|sign-up|register|rejestracj|zaloz-konto|załóż konto|create (an )?account",
    re.IGNORECASE,
)
TAK_NIE = {"tak": "yes", "nie": "no", "yes": "tak", "no": "nie"}
PLIKI_KORPUSU = ("odpowiedzi-formularza*.md", "list-motywacyjny.md", "cv-dopasowane.md")


def norm(tekst: str) -> str:
    """Małe litery bez ogonków, same litery i cyfry rozdzielone spacją (do porównań)."""
    t = str(tekst or "").replace("ł", "l").replace("Ł", "L")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().casefold()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _cytat(tekst: str, fraza: str, zapas: int = 60) -> str:
    i = norm(tekst).find(norm(fraza))
    if i < 0:
        return ""
    plaski = norm(tekst)
    return plaski[max(0, i - zapas) : i + len(norm(fraza)) + zapas]


def rdzen_firmy(firma: str) -> list:
    """Słowa nazwy firmy bez form prawnych i słów krótszych niż 2 znaki."""
    return [s for s in norm(firma).split() if s not in FORMY and len(s) >= 2]


def sprawdz_firme(firma: str, tekst_strony: str) -> tuple:
    """(zgodna, cytat): wszystkie słowa rdzenia nazwy firmy występują w tekście strony."""
    slowa = rdzen_firmy(firma)
    if not slowa:
        return False, "pusta nazwa firmy w teczce"
    t = f" {norm(tekst_strony)} "
    brak = [s for s in slowa if f" {s} " not in t]
    if brak:
        return False, f"na stronie brak słów nazwy firmy: {', '.join(brak)}"
    return True, _cytat(tekst_strony, slowa[0])


def sprawdz_tytul(tytul: str, tekst_strony: str, prog: float = 0.75) -> tuple:
    """(zgodny, opis): co najmniej `prog` znaczących słów tytułu (część przed nawiasem) jest na stronie."""
    rdzen = str(tytul or "").split("(")[0] or str(tytul or "")
    slowa = [s for s in norm(rdzen).split() if s not in NIEZNACZACE and len(s) >= 2]
    if not slowa:
        return False, "pusty tytuł w teczce"
    t = f" {norm(tekst_strony)} "
    trafione = [s for s in slowa if f" {s} " in t]
    udzial = len(trafione) / len(slowa)
    opis = f"{len(trafione)}/{len(slowa)} słów tytułu na stronie"
    return udzial >= prog, opis + (
        "" if udzial >= prog else f"; brak: {', '.join(set(slowa) - set(trafione))}"
    )


def korpus(teczka: Path, kandydat: dict) -> list:
    """Dozwolone źródła wartości: pliki teczki z PLIKI_KORPUSU i wszystkie wartości kandydat.toml (znormalizowane)."""
    teksty = []
    for wzor in PLIKI_KORPUSU:
        for p in sorted(Path(teczka).glob(wzor)):
            teksty.append(norm(p.read_text(encoding="utf-8")))

    def zbierz(d):
        for w in d.values() if isinstance(d, dict) else d:
            if isinstance(w, (dict, list, tuple)):
                zbierz(w)
            elif str(w).strip():
                teksty.append(norm(str(w)))

    zbierz(kandydat or {})
    return [t for t in teksty if t]


def wartosc_dozwolona(wartosc: str, korp: list) -> bool:
    """Czy wartość (po normalizacji) występuje w którymś źródle; tak/nie i yes/no zamieniają się wzajemnie."""
    w = norm(wartosc)
    if not w:
        return False
    warianty = {w, TAK_NIE.get(w, w)}
    return any(f" {v} " in f" {t} " for v in warianty for t in korp)


def zgoda_opcjonalna(pole: dict) -> bool:
    """Pole wyboru wyglądające na zgodę albo obserwowanie, którego strona nie wymaga."""
    return (
        pole.get("typ") == "checkbox"
        and not pole.get("wymagane")
        and bool(ZGODY.search(pole.get("etykieta", "")))
    )


def deklaracja(pole: dict) -> bool:
    """Pole o pensję, termin startu, dostępność albo relokację (wymaga wpisu w kandydat.toml albo teczce)."""
    return bool(
        DEKLARACJE.search(f"{pole.get('etykieta', '')} {pole.get('nazwa', '')}")
    )


def plik_potwierdzony(pole: dict, nazwa: str, rozmiar: int, tekst_strony: str) -> tuple:
    """(potwierdzony, opis). Dropzone: adres pliku w danych formularza; LinkedIn: zaznaczona pozycja z nazwą."""
    if pole.get("dropzone"):
        return bool(
            pole.get("dropzone_url")
        ), "Dropzone: adres pliku w danych formularza" + (
            "" if pole.get("dropzone_url") else " BRAK"
        )
    if pole.get("linkedin_wybrany"):
        ok = norm(nazwa) in norm(pole["linkedin_wybrany"])
        return ok, f"LinkedIn: zaznaczony plik {pole['linkedin_wybrany'][:80]!r}"
    pliki = pole.get("pliki") or []
    trafiony = [p for p in pliki if p.get("nazwa") == nazwa]
    if not trafiony:
        return (
            False,
            f"input.files bez {nazwa} (jest: {[p.get('nazwa') for p in pliki]})",
        )
    if int(trafiony[0].get("rozmiar") or -1) != int(rozmiar):
        return (
            False,
            f"rozmiar na stronie {trafiony[0].get('rozmiar')} ≠ na dysku {rozmiar}",
        )
    if norm(Path(nazwa).stem) not in norm(tekst_strony):
        return False, "nazwa pliku niewidoczna na stronie"
    return True, f"input.files: {nazwa}, {rozmiar} B, nazwa widoczna"


def zatrzymanie_strony(spis: dict, tekst: str = "") -> str:
    """Powód zatrzymania wynikający z samej strony (odmowa portalu, captcha, logowanie, konto, błąd) albo pusty tekst.

    Odmowa (429, Cloudflare, „nietypowa aktywność”) wygrywa z captchą: strona blokady często ma też widżet captchy,
    a bieg ma się zatrzymać nawet w trybie ręcznym. Tytuł bierzemy ze spisu, tekst strony podaje wywołujący.
    """
    adres = spis.get("adres", "")
    odmowa = powod_odmowy(spis.get("tytul", ""), tekst)
    if odmowa:
        return odmowa
    if spis.get("captcha"):
        return f"captcha: {', '.join(spis['captcha'])[:120]}"
    if spis.get("haslo") or LOGOWANIE.search(adres):
        return f"ekran logowania ({adres[:100]}): zaloguj się"
    if KONTO.search(adres):
        return f"ekran zakładania konta ({adres[:100]}): załóż konto"
    if spis.get("bledy"):
        return f"komunikat błędu na stronie: {' | '.join(spis['bledy'])[:200]}"
    return ""


def braki_formularza(
    spis: dict, korp: list, oczekiwane_pliki: dict, tekst_strony: str
) -> list:
    """Lista problemów przed wysyłką: wymagane puste, deklaracje spoza źródeł, zgody opcjonalne, pliki."""
    problemy = []
    for p in spis.get("pola", []):
        if not p.get("widoczne", True) and p.get("typ") != "file":
            continue
        etyk = p.get("etykieta") or p.get("nazwa") or p.get("sel")
        wartosc = p.get("wartosc") or ""
        if p.get("typ") == "file":
            continue
        if p.get("typ") == "checkbox":
            if zgoda_opcjonalna(p) and p.get("zaznaczone"):
                problemy.append(f"zaznaczona zgoda opcjonalna: {etyk}")
            elif p.get("wymagane") and not p.get("zaznaczone"):
                problemy.append(f"wymagane pole wyboru niezaznaczone: {etyk}")
            continue
        if p.get("wymagane") and not str(wartosc).strip():
            problemy.append(f"wymagane pole bez wartości: {etyk}")
        elif (
            str(wartosc).strip()
            and not p.get("readOnly")
            and deklaracja(p)
            and not wartosc_dozwolona(wartosc, korp)
        ):
            problemy.append(f"deklaracja bez wpisu w kandydat.toml ani teczce: {etyk}")
    for nazwa, (rozmiar, pole) in oczekiwane_pliki.items():
        if pole is None:
            problemy.append(f"nie znaleziono pola dla pliku {nazwa}")
            continue
        ok, opis = plik_potwierdzony(pole, nazwa, rozmiar, tekst_strony)
        if not ok:
            problemy.append(f"plik niepotwierdzony {nazwa}: {opis}")
    return problemy


def potwierdzenie(adres: str, tekst: str, wzorce) -> tuple:
    """(znalezione, cytat): pierwszy wzorzec obecny w adresie albo tekście strony po wysyłce.

    Strona podziękowania Pracuj.pl z `ex=1` (przejście do formularza pracodawcy) nigdy nie jest potwierdzeniem.
    """
    if pracuj_aplikacja.przejscie_bez_wyslania(adres):
        return False, ""
    for w in wzorce or ():
        if w.casefold() in str(adres).casefold():
            return True, f"adres: {adres[:160]}"
        c = _cytat(tekst, w)
        if c:
            return True, c
    return False, ""


POLA_FORMULARZA = ("text", "email", "tel", "textarea", "file", "number", "url")
OGOLNE_WYSYLKI = ("wyslij", "aplikuj", "submit", "send application", "apply", "zloz aplikacje",
                  "wyslij aplikacje", "submit application", "wyslij formularz", "send")


def formularz_aktywny(spis: dict) -> bool:
    """Strona z formularzem do wysłania: pole pliku, obszar tekstu, pole wymagane albo 3+ widoczne pola.

    Wyszukiwarka w nagłówku portalu (dwa pola, niewymagane) nie liczy się jako formularz, więc
    „Aplikuj” na stronie ogłoszenia wolno kliknąć.
    """
    pola = [p for p in spis.get("pola", []) if p.get("typ") in POLA_FORMULARZA]
    widoczne = [p for p in pola if p.get("widoczne", True)]
    return (
        any(p.get("typ") in ("file", "textarea") for p in pola)
        or any(p.get("wymagane") for p in widoczne)
        or len(widoczne) >= 3
    )


def przycisk_wysylki(element: dict, napisy) -> bool:
    """Czy element wygląda na przycisk wysyłki: tekst z listy systemu albo ogólnej, albo submit bez napisu.

    Sam `type=submit` nie wystarcza, bo przyciski „Dalej” w formularzach kilkuekranowych też go mają.
    """
    tekst = norm(element.get("tekst", ""))
    if not tekst:
        return element.get("typ") == "submit"
    return any(tekst == norm(n) or tekst.startswith(norm(n) + " ") for n in (*napisy, *OGOLNE_WYSYLKI))


def klik_zabroniony(element: dict, napisy, spis: dict) -> bool:
    """Agentowi nie wolno kliknąć wysyłki: napis z listy systemu zawsze, ogólny przy aktywnym formularzu.

    Lista systemu chroni też ekrany bez pól (LinkedIn „Przejrzyj” z przyciskiem „Wyślij aplikację”);
    ogólne napisy („Aplikuj”) wolno kliknąć na stronie ogłoszenia, żeby wejść do formularza.
    """
    tekst = norm(element.get("tekst", ""))
    if any(tekst == norm(n) or tekst.startswith(norm(n) + " ") for n in napisy):
        return True
    return przycisk_wysylki(element, napisy) and formularz_aktywny(spis)
