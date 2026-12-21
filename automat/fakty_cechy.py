"""Normalizacja treści faktów i wyciąganie cech (liczby, okresy, rdzenie, podział twierdzenie/zakaz)."""

from __future__ import annotations

import re
from decimal import Decimal

from automat import baza_czytaj as bc

_TAB_OGONKI = str.maketrans("ąćęłńóśżźĄĆĘŁŃÓŚŻŹ", "acelnoszzACELNOSZZ")
_RX_NIEAKTUALNE = re.compile(r"^\s*\[NIEAKTUALNE(?:\s*[—–-][^\]]*)?\]", re.IGNORECASE)
_RX_MD = (
    (re.compile(r"\[([^\]]+)\]\([^)]+\)"), r"\1"),
    (re.compile(r"`([^`]*)`"), r"\1"),
    (re.compile(r"~~([^~]+)~~"), r"\1"),
    (re.compile(r"\*\*(.+?)\*\*"), r"\1"),
    (re.compile(r"\*(?!\s)([^*]+?)(?<!\s)\*"), r"\1"),
    (re.compile(r"(?<!\w)__(.+?)__(?!\w)"), r"\1"),
    (re.compile(r"(?<!\w)_([^_]+)_(?!\w)"), r"\1"),
)
_RX_ADNOTACJA = re.compile(r"\s*_?\(potw\.[^()]*\)_?\.?", re.IGNORECASE)
_RX_META_NAWIAS = re.compile(
    r"\((?:potwierdzon\w*|decyzj\w*|rozstrzygni\w*|zapis\b|przy ofercie|lista w\b|oferta\b)[^()]*\)",
    re.IGNORECASE,
)
_RX_DATA = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{2}(?:\.\d{2,4})?)\b")
_RX_TYS = re.compile(r"(\d)[\s\u00a0]+(\d{3})(?!\d)")
_RX_MNOZNIK = re.compile(r"\b(\d+(?:[.,]\d+)?)\s*(tys\b\.?|tysi[aąeę]c\w*)", re.IGNORECASE)
_RX_LICZBA = re.compile(r"(?<![a-z0-9])\d+(?:[.,]\d+)?(?![a-z0-9])")
_RX_ZAKAZ_POCZ = re.compile(
    r"^\s*(?:nie\s+(?:pisac|podawac|wpisywac|deklarowac|uzywac|twierdzic|sugerowac|ma|mial[ae]?|budowal)|"
    r"zakaz\s+|brak\s+(?:praktyczn|doswiadczen|wlasn)\w*)",
    re.IGNORECASE,
)
_RX_BRAK_DOSWIADCZENIA = re.compile(r"\bbrak\s+(?:praktyczn\w+\s+)?(?:doswiadczen\w+|praktyk\w+)\b")
_RX_ZAKAZ_W_SRODKU = re.compile(
    r"(?:⛔|\bnie\s+(?:pisac|podawac|wpisywac|deklarowac|uzywac|twierdzic|sugerowac)\b|\bzakaz\s+)",
    re.IGNORECASE,
)
_RX_BRAK_WPISU = re.compile(
    r"^(?:brak(?:\s+(?:wpisu|pokrycia|faktu|danych|odpowiednika|w\s+)|\s*\.?$)|nie\s+ma\s+(?:wpisu|faktu|w\s+))",
    re.IGNORECASE,
)

_LICZEBNIKI = {
    "jeden": "1", "jednego": "1", "jednym": "1", "jedna": "1", "jednej": "1",
    "dwa": "2", "dwoch": "2", "dwu": "2", "dwie": "2", "dwoma": "2",
    "trzy": "3", "trzech": "3", "cztery": "4", "czterech": "4",
    "piec": "5", "pieciu": "5", "szesc": "6", "szesciu": "6",
    "siedem": "7", "siedmiu": "7", "osiem": "8", "osmiu": "8",
    "dziewiec": "9", "dziewieciu": "9", "dziesiec": "10", "dziesieciu": "10",
    "dwanascie": "12", "dwunastu": "12",
}
_JEDNOSTKI = (
    ("tydzien", r"tygodn\w*|tydzien"),
    ("miesiac", r"miesi[ae]c\w*"),
    ("rok", r"lat(?:a|ach|ami|om)?|rok(?:u|iem)?"),
    ("dzien", r"dn(?:i|ia|iach|iami|iom)|dzien"),
    ("godzina", r"godzin\w*"),
    ("kwartal", r"kwartal\w*"),
)
_JEDN_RX = "|".join(f"(?P<{k}>{v})" for k, v in _JEDNOSTKI)
_LICZ_SLOWA = "|".join(sorted(_LICZEBNIKI, key=len, reverse=True))
_RX_OKRES_LICZBA = re.compile(rf"\b(?:pierwsz\w*\s+)?(?P<n>\d+|{_LICZ_SLOWA})\s+(?P<j>{_JEDN_RX})\b")
_RX_OKRES_PIERWSZY = re.compile(
    r"\bpierwsz(?:y|ym|ego|ej|a)\s+(?P<j>tygodni\w*|tydzien|miesi[ae]c\w*|rok\w*|dni\w*|dzien|kwartal\w*)\b"
)
_RX_OKRES_W_LP = re.compile(
    r"\bw\s+(?:(?P<j>tydzien|miesiac|rok|dzien|kwartal)|"
    r"ciagu\s+(?P<dopelniacz>tygodnia|miesiaca|roku|dnia|kwartalu))\b"
)
_RX_PUNKT_ODNIESIENIA = re.compile(
    r"\b(?:od|po)\s+(?P<zdarzenie>premier|aktualizacj|wdroze|star[tc]|rozpocze|uruchomie|zakoncze|"
    r"publikacj|emisj|oglosze)\w*"
    r"(?:\s+(?P<czego>kampani\w*|projekt\w*|sprzedaz\w*|promocj\w*|test\w*|dystrybucj\w*|reklam\w*))?\b"
)
_RX_INNY_PUNKT_ODNIESIENIA = re.compile(r"\s+(?:od|po)\s+(\w+(?:\s+\w+)?)")

_KONCOWKI = ("ami", "ach", "ych", "ymi", "ego", "emu", "owi", "iem", "ow", "ie", "ia", "em", "om", "ej", "y", "i", "a", "e", "u")
_STOP = frozenset({
    "oraz", "przez", "jako", "dla", "przy", "nad", "pod", "bez", "przed", "poza", "tego", "tej", "ten", "tym", "tych",
    "ktory", "ktora", "ktore", "ktorych", "jest", "byl", "byla", "bylo", "byly", "sie", "nie", "tak", "juz", "tez",
    "albo", "lub", "ale", "czy", "gdy", "aby", "zeby", "jego", "jej", "ich", "moze", "bardzo", "tylko", "kazdy",
    "wszystkie", "swoje", "swoja", "swoich", "innych", "inne", "inny", "inna", "wariant", "obowiazuje", "zapis",
    "zapisy", "decyzja", "oferta", "panel", "baza", "bazy", "starej", "nowej", "wpis", "wpisu", "brak", "pisac",
    "podawac", "wpisywac", "deklarowac", "pozostaje", "mocy", "fakt", "faktu", "nieaktualny", "nieaktualne",
    "ostrozniejszy", "poszlo", "dokumentach", "wyslanych", "wolno", "mozna", "calym", "stosie", "the", "and",
    "for", "with", "from", "that", "this", "was", "were", "are", "has", "have", "had", "not", "only",
})
_SLOWA_CZASU = frozenset({
    "pierwsz", "tygodni", "tydzien", "tygodn", "miesiac", "miesiec", "dzien", "dni", "lat", "rok", "godzin", "kwartal",
    *_LICZEBNIKI,
})


def bez_ogonkow(tekst: str) -> str:
    return str(tekst or "").translate(_TAB_OGONKI)


def normalizuj_tekst_faktu(tekst: str) -> str:
    """Normalizuje treść faktu do porównywania: bez znaczników, Markdowna, adnotacji, spacji w tysiącach i ogonków."""
    t = _RX_NIEAKTUALNE.sub("", str(tekst or "")).strip()
    t = re.sub(r"^\s*(?:[-*•]+|\d+\.|#+)\s*", "", t)
    t = t.lstrip(f"{bc.ZAKAZ}{bc.GRANICA}✅ ").strip()
    t = _RX_ADNOTACJA.sub("", t)
    for rx, zast in _RX_MD:
        t = rx.sub(zast, t)
    t = _RX_META_NAWIAS.sub("", t)
    t = re.sub(r"[„”\"»«’‘]", '"', t).replace("–", "-").replace("—", "-")
    while _RX_TYS.search(t):
        t = _RX_TYS.sub(r"\1\2", t)
    t = _RX_MNOZNIK.sub(lambda m: format((Decimal(m[1].replace(",", ".")) * 1000).normalize(), "f"), t)
    return _jednolity_pierwszy_tydzien(" ".join(bez_ogonkow(t).casefold().split()))


def nazwa_projektu(tekst: str) -> str:
    """Odczytuje nazwę własną występującą po określeniu projektu lub aplikacji."""
    m = re.search(
        r'(?i:\b(projekt(?:u|em|cie)?|aplikacj(?:a|i|ę|ą)|sklep(?:u|em|ie)?))\s+[*„"]*'
        r'([A-ZĄĆĘŁŃÓŚŻŹ][\w.-]*(?:\s+[A-ZĄĆĘŁŃÓŚŻŹ][\w.-]*)*)',
        tekst,
    )
    if not m:
        return ""
    prefiks = "sklep:" if m[1].casefold().startswith("sklep") else ""
    return prefiks + bez_ogonkow(m[2]).casefold().rstrip(".")


def _nazwy_w_tekscie(tekst: str) -> set[str]:
    # Wielowyrazowa nazwa własna może występować bez etykiety „Projekt”.
    wzorzec = r"\b[A-ZĄĆĘŁŃÓŚŻŹ][a-ząćęłńóśźż]+(?:[ -]+[A-ZĄĆĘŁŃÓŚŻŹ][a-ząćęłńóśźż]+)+\b"
    return {bez_ogonkow(m).casefold().replace("-", " ") for m in re.findall(wzorzec, tekst)}


def _nazwa_z_naglowka(tekst: str) -> str:
    """Rozpoznaje krótką etykietę nazwy, np. „Atlas — …” lub „**Atlas Retail** — …”."""
    m = re.match(
        r'^\s*(?:[-*•]\s+)?[*„"`]*([A-ZĄĆĘŁŃÓŚŻŹ][\w]*(?:\s+[A-ZĄĆĘŁŃÓŚŻŹ][\w]*)*)[*”"`]*(?:\s+[—–-]|:)\s+',
        tekst,
    )
    return bez_ogonkow(m[1]).casefold() if m else ""


def rozne_projekty(a: str, b: str) -> bool:
    pa = nazwa_projektu(a) or _nazwa_z_naglowka(a)
    pb = nazwa_projektu(b) or _nazwa_z_naglowka(b)
    if pa and pb:
        return pa != pb
    if pb:
        a, b, pa = b, a, pb
    nazwy_a = {pa} if pa else _nazwy_w_tekscie(a)
    nazwy_b = _nazwy_w_tekscie(b)
    if pa:
        return (bool(nazwy_b - {pa}) and bool(liczby_z_tekstu(normalizuj_tekst_faktu(a)))) or not re.search(rf"\b{re.escape(pa)}\b", normalizuj_tekst_faktu(b))
    return bool(nazwy_a and nazwy_b and nazwy_a.isdisjoint(nazwy_b))


def miary_wg_liczb(norm: str) -> dict[str, set[str]]:
    wynik: dict[str, set[str]] = {}
    norm = _RX_OKRES_LICZBA.sub(" ", _RX_DATA.sub(" ", norm))
    for m in re.finditer(r"(?<![a-z0-9])(\d+(?:[.,]\d+)?)\s+([a-z]{3,})", norm):
        liczba = format(Decimal(m[1].replace(",", ".")).normalize(), "f")
        wynik.setdefault(liczba, set()).add(_rdzen(m[2]))
    return wynik


def rozne_miary(a: str, b: str) -> bool:
    """Porównuje rzeczowniki związane z tą samą liczbą, np. instalacje i aktualizacje."""
    ma, mb = map(miary_wg_liczb, (a, b))
    return any(jednostki.isdisjoint(mb[n]) for n, jednostki in ma.items() if n in mb)


def rozne_poczatki_okresu(a: str, b: str) -> bool:
    """Rozróżnia jawnie wskazane zdarzenia początkowe, np. premierę i aktualizację."""
    def punkty(norm: str) -> set[tuple[str, str]]:
        znane = {("start" if z in ("starc", "rozpocze", "uruchomie") else z, _rdzen(c))
                 for z, c in _RX_PUNKT_ODNIESIENIA.findall(norm)}
        for rx in (_RX_OKRES_LICZBA, _RX_OKRES_PIERWSZY, _RX_OKRES_W_LP):
            for okres in rx.finditer(norm):
                m = _RX_INNY_PUNKT_ODNIESIENIA.match(norm, okres.end())
                if m and not _RX_PUNKT_ODNIESIENIA.match(norm, okres.end() + 1):
                    znane.add(("inne", m[1]))
        return znane

    pa, pb = punkty(a), punkty(b)
    return bool(pa and pb and pa != pb)


def tryb_pracy(norm: str) -> int:
    """Porządkuje samodzielny i zespołowy tryb pracy niezależnie od innych przysłówków."""
    samodzielny = bool(re.search(r"\b(?:samodzieln\w*|osobiscie|bez pomocy)\b", norm))
    zespolowy = bool(re.search(r"\b(?:zespolowo|w zespole|wspolnie)\b", norm))
    return int(zespolowy) - int(samodzielny)


def czy_brak_wpisu(tekst: str) -> bool:
    return bool(_RX_BRAK_WPISU.match(normalizuj_tekst_faktu(tekst)))


def rozdziel_twierdzenie_i_zakaz(tekst: str, znacznik: str = "") -> tuple[str, str, bool]:
    """Zwraca `(czesc_twierdzaca, czesc_zakazowa, czy_caly_zakaz)` po normalizacji bez ogonków."""
    surowy = _RX_NIEAKTUALNE.sub("", str(tekst or "")).strip()
    surowy = re.sub(r"^\s*(?:[-*•]+|\d+\.|#+)\s*", "", surowy)
    ma_znak_zakazu = znacznik == bc.ZAKAZ or surowy.startswith(bc.ZAKAZ)
    norm = normalizuj_tekst_faktu(surowy)
    pierwsze_twierdzenie = norm.split(";", 1)[0].split(", ale ", 1)[0]
    if (ma_znak_zakazu or _RX_BRAK_DOSWIADCZENIA.search(pierwsze_twierdzenie)
            or any(_RX_ZAKAZ_POCZ.match(czesc) for czesc in pierwsze_twierdzenie.split(" - "))):
        return "", norm, True
    if bc.ZAKAZ in surowy:
        lewo, prawo = surowy.split(bc.ZAKAZ, 1)
        return normalizuj_tekst_faktu(lewo), normalizuj_tekst_faktu(prawo), False
    if m := _RX_ZAKAZ_W_SRODKU.search(norm):
        return norm[: m.start()].strip(" ;:,-."), norm[m.start() :].strip(), False
    return norm, "", False


def zaprzeczenie_twierdzenia(norm: str) -> bool:
    """Rozpoznaje negację twierdzenia, także gdy podmiot poprzedza „nie”."""
    pierwsze = re.split(r";|,\s+(?:ale|lecz)\s+", norm, maxsplit=1)[0]
    return bool(re.search(r"\b(?:nie\s+(?!(?:tylko|jedynie)\b)\w+|nigdy|brak\w*)\b", pierwsze))


def czasowniki_z_tekstu(norm: str) -> set[str]:
    """Wyciąga tematy form przeszłych na „-ować”, z pominięciem przedrostka „z-”."""
    return set(re.findall(r"\bz?([a-z]{2,}ow)(?:al(?:a|o|em|am|ysmy)?|ali(?:smy)?|aly)\b", norm))


def przedmiot_zakazu(norm: str) -> str:
    """Wyciąga treść po czasowniku zakazującym deklaracji, do końca zdania."""
    return " ".join(
        re.split(r"[.;!?]", norm[m.end():], maxsplit=1)[0].strip()
        for m in _RX_ZAKAZ_W_SRODKU.finditer(norm)
    )


def _jednostka_z_nazwy(j: str) -> str:
    for nazwa, wz in _JEDNOSTKI:
        if re.fullmatch(wz, j):
            return nazwa
    return j


def _jednolity_pierwszy_tydzien(norm: str) -> str:
    norm = re.sub(r"\bw (?:ciagu )?pierwszych (?:7|siedmiu) (?:dniach|dni)\b", "w pierwszym tygodniu", norm)
    return re.sub(r"\btydzien (?=po\s+\w+)", "w pierwszym tygodniu ", norm)


def okresy_z_tekstu(norm: str) -> set[tuple[str, str]]:
    """Wyciąga okresy w postaci `(liczba, jednostka)`, np. `('1', 'tydzien')`, `('2', 'tydzien')`."""
    if not norm:
        return set()
    wynik: set[tuple[str, str]] = set()
    for m in _RX_OKRES_LICZBA.finditer(norm):
        n_raw = m.group("n")
        wynik.add((_LICZEBNIKI.get(n_raw, n_raw), _jednostka_z_nazwy(m.group("j"))))
    bez_licz = _RX_OKRES_LICZBA.sub(" ", norm)
    for rx in (_RX_OKRES_PIERWSZY, _RX_OKRES_W_LP):
        for m in rx.finditer(bez_licz):
            jednostka = m["j"] or m["dopelniacz"]
            wynik.add(("1", _jednostka_z_nazwy(jednostka)))
    return wynik


def liczby_z_tekstu(norm: str) -> set[str]:
    """Wyciąga liczby (poza datami i czystymi cyframi z wyrażeń okresów)."""
    if not norm:
        return set()
    bez = _RX_OKRES_LICZBA.sub(" ", _RX_DATA.sub(" ", norm))
    return {format(Decimal(m[0].replace(",", ".")).normalize(), "f") for m in _RX_LICZBA.finditer(bez)}


def _rdzen(slowo: str) -> str:
    for k in _KONCOWKI:
        if len(slowo) - len(k) >= 3 and slowo.endswith(k):
            return slowo[: -len(k)]
    return slowo


def rdzenie_z_tekstu(norm: str, *, bez_czasu: bool = False) -> set[str]:
    wynik: set[str] = set()
    for w in re.findall(r"[a-z]{3,}", norm):
        if w in _STOP:
            continue
        r = _rdzen(w)
        if len(r) < 3 or r in _STOP:
            continue
        if bez_czasu and (w in _SLOWA_CZASU or r in _SLOWA_CZASU):
            continue
        wynik.add(r)
    return wynik


def wspolny_podciag(a: str, b: str, prog: int = 18) -> bool:
    if not (a and b):
        return False
    if a == b:
        return True
    kr, dl = (a, b) if len(a) <= len(b) else (b, a)
    return len(kr) >= prog and kr in dl
