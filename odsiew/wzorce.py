"""Wzorce tekstu nocnego odsiewu: kompilacja list słów z ustawień (odsiew.toml / wzorce_domyslne.toml) oraz wzorce techniczne stron.

Zasada właściciela (1.12.2026): wszystkie wzorce decydujące o losie oferty (tryb pracy, zdalność, geo,
role szkoleniowe, alarm AI) pochodzą z ustawień i są zapisywane zwykłymi słowami/frazami bez składni
wyrażeń regularnych. W kodzie zostają wyłącznie wzorce techniczne rozpoznawania HTML (ściana bota,
sekcja rekomendacji, szum cookies/logowania).
"""

from __future__ import annotations

import functools
import re
import tomllib
from pathlib import Path

DOMYSLNA_OFERTA_DO_POTWIERDZENIA = "czeka"

# --- Wzorce techniczne stron (NIE decydują o dopasowaniu oferty — zostają w kodzie) ---
# himalayas.app stawia ścianę Cloudflare przed Crawl4AI („Just a moment…", 380 zn. treści).
RX_SCIANA_BOTA = re.compile(
    r"Just a moment|security verification|Enable JavaScript and cookies|authwall|Attention Required",
    re.I,
)
# D-2026-08-07-12: scraper dokleja cudze ogłoszenia na końcu treści; marker odcina tę sekcję przed szukaniem bramek.
RX_REKOMENDACJE = re.compile(
    r"\b(?:Rekomendowan[ae]\s+ofert[ay]|Podobne\s+oferty|Zobacz\s+też"
    r"|Similar\s+offers|Recommended\s+offers?|ADVERTISEMENT|REKLAMA:\s*RocketJobs poleca)\b"
    r"|(?m:^[ \t]*(?:\#{1,6}[ \t]+)?Recommended[ \t]*:?[ \t]*$)", re.I
)
# Stopki i belki zgód portali nie mówią nic o ofercie — wycinamy je z dociągniętego kontekstu.
RX_SZUM = re.compile(
    r"respects your privacy|cookie|Polityka prywatności|Sign in|Zaloguj"
    r"|Create account|Załóż konto|Top \d+ Remote|Newsletter|©",
    re.I,
)

# --- Domyślne listy słów i progi z pliku wzorce_domyslne.toml ---
_PLIK_DOMYSLNYCH = Path(__file__).with_name("wzorce_domyslne.toml")
_SUROWE = tomllib.loads(_PLIK_DOMYSLNYCH.read_text(encoding="utf-8"))
DOMYSLNE_WZORCE: dict[str, list[str]] = {k: list(v) for k, v in _SUROWE["wzorce"].items()}
_WZORCE_REGEX = _SUROWE.get("wzorce_regex", {})
for _klucz, _wyrazenia in _WZORCE_REGEX.items():
    DOMYSLNE_WZORCE[_klucz].extend(_wyrazenia)
DOMYSLNE_ALARM_AI: dict = {
    "tytul": list(_SUROWE["alarm_ai"]["tytul"]),
    "tresc": list(_SUROWE["alarm_ai"]["tresc"]),
    "prog_tresc": int(_SUROWE["alarm_ai"]["prog_tresc"]),
}
DOMYSLNE_PROGI: dict = dict(_SUROWE["progi"])
DOMYSLNE_OBSZARY_ROLI: dict[str, list[str]] = _SUROWE["obszary_roli"]

# Rozbija frazę użytkownika na zwykłe fragmenty i proste znaki specjalne: *, #, ..., .., :, ,, /, %, (, spacja
_TOKEN_RX = re.compile(r"\s*\.\.\.\s*|\s*\.\.\s*|\s*:\s*|\s*,\s*|\s*/\s*|\s*%\s*|\s*\(|#|\*|\s+")

_BEZPIECZNE_TOKENY_PREFIKSU = frozenset(
    {
        r"(?<!\w)",
        r"(?!\w)",
        r"\s+",
        r"\d+",
        r"\s*:\s*",
        r"\s*,\s*",
        r"\s*/\s*",
        r"\s*\(",
        r"\s*%\s*",
        r"\s*%",
    }
)


def _zamien_token(m: re.Match) -> str:
    t = m.group(0)
    st = t.strip()
    if st == "...":
        return r"[^.\n]{0,45}"
    if st == "..":
        return r"[^.\n]{0,25}"
    if st == ":":
        return r"\s*:\s*"
    if st == ",":
        return r"\s*,\s*"
    if st == "/":
        return r"\s*/\s*"
    if st == "%":
        return r"\s*%\s*" if t.endswith(" ") else r"\s*%"
    if st == "(":
        return r"\s*\("
    if st == "#":
        return r"\d+"
    if st == "*":
        return r"\w*"
    return r"\s+"


def _fragment_tokeny(surowe: str) -> tuple[str, ...] | None:
    """Zamienia słowo lub frazę z ustawień (z opcjonalnymi `*`, `**`, `#`, `..`, `...`) na krotkę tokenów regexa.

    Konwencja brzegowa (zgodna z `czujka/tytuly.py`):
    - pojedyncza gwiazdka `*` na początku lub końcu frazy znosi granicę słowa o zerowej szerokości
      (nie wydłuża dopasowanego fragmentu tekstu),
    - podwójna gwiazdka `**` na końcu frazy konsumuje końcówkę słowa (`\\w*`, np. `*tryb pracy: praca hybrydow**`),
    - gwiazdka `*` w środku frazy oznacza końcówkę słowa (`\\w*`, np. `sztuczn* inteligencj*`),
    - znak `#` oznacza liczbę całkowitą (`\\d+`), a odstęp po `#` jest wymagany (np. `# dni` nie łapie `4dni`).
    """
    s = str(surowe).strip()
    if not s:
        return None
    lewo_otw = s.startswith("*")
    if lewo_otw:
        s = s.lstrip("*")
    prawo_w = s.endswith("**")
    if prawo_w:
        rdzen = s[:-2]
        prawo_otw = False
    elif s.endswith("*"):
        rdzen = s[:-1]
        prawo_otw = True
    else:
        rdzen = s
        prawo_otw = False
    if not rdzen:
        return None
    tokeny: list[str] = []
    if not lewo_otw and re.match(r"[\w#]", rdzen):
        tokeny.append(r"(?<!\w)")
    pos = 0
    for m in _TOKEN_RX.finditer(rdzen):
        if m.start() > pos:
            tokeny.append(re.escape(rdzen[pos : m.start()]))
        tokeny.append(_zamien_token(m))
        pos = m.end()
    if pos < len(rdzen):
        tokeny.append(re.escape(rdzen[pos:]))
    if prawo_w:
        tokeny.append(r"\w*")
    elif not prawo_otw and not rdzen.endswith(("..", "...")) and re.search(r"[\w#.]$", rdzen):
        tokeny.append(r"(?!\w)")
    return tuple(tokeny)


def _fragment(surowe: str) -> str | None:
    """Zamienia słowo lub frazę z ustawień (z opcjonalnymi `*`, `**`, `#`, `..`, `...`) na bezpieczny fragment regexa."""
    tokeny = _fragment_tokeny(surowe)
    return "".join(tokeny) if tokeny else None


def _czy_bezpieczny_prefiks(tok: str, ogony: list[tuple[str, ...]]) -> bool:
    """Czy pierwszy token można bezpiecznie wyciągnąć przed alternatywę kolejnych wariantów bez zmiany semantyki."""
    if tok == r"\d+":
        return not any(s and s[0][:1].isdigit() for s in ogony)
    if tok in _BEZPIECZNE_TOKENY_PREFIKSU:
        return True
    return not any(x in tok for x in ("[^", r"\w*"))


def _sklej_drzewo(sekwencje: list[tuple[str, ...]]) -> str:
    """Faktoryzuje wspólne prefiksy kolejnych wariantów — zachowuje dokładną kolejność dopasowań i przyśpiesza silnik regexów."""
    grupy: list[str] = []
    i = 0
    n = len(sekwencje)
    while i < n:
        sek = sekwencje[i]
        if not sek:
            grupy.append("")
            i += 1
            continue
        tok = sek[0]
        j = i + 1
        while j < n and sekwencje[j] and sekwencje[j][0] == tok:
            j += 1
        if j - i == 1:
            grupy.append("".join(sek))
        else:
            ogony = [s[1:] for s in sekwencje[i:j]]
            if _czy_bezpieczny_prefiks(tok, ogony):
                srodek = _sklej_drzewo(ogony)
                grupy.append(f"{tok}(?:{srodek})" if "|" in srodek else f"{tok}{srodek}")
            else:
                for s in sekwencje[i:j]:
                    grupy.append("".join(s))
        i = j
    return "|".join(grupy)


@functools.lru_cache(maxsize=256)
def _kompiluj(slowa: tuple[str, ...]) -> re.Pattern | None:
    sekwencje = [t for s in slowa if (t := _fragment_tokeny(s))]
    if not sekwencje:
        return None
    return re.compile(_sklej_drzewo(sekwencje), re.I)


@functools.lru_cache(maxsize=256)
def _kompiluj_osobno(slowa: tuple[str, ...]) -> tuple[tuple[re.Pattern, str], ...]:
    wynik = []
    for s in slowa:
        c = _fragment(s)
        if c:
            wynik.append((re.compile(c, re.I), str(s).strip()))
    return tuple(wynik)


def wzorzec_slow(slowa) -> re.Pattern | None:
    """Składa jeden wzorzec (bez wielkości liter) z listy zwykłych słów/fraz; pusta lista = None."""
    return _kompiluj(tuple(slowa or ()))


def wzorce_osobno(slowa) -> tuple[tuple[re.Pattern, str], ...]:
    """Osobne pary (wzorzec, etykieta) dla każdej pozycji z listy (np. czarna lista firm)."""
    return _kompiluj_osobno(tuple(slowa or ()))


def _aktywne_wzorce() -> dict[str, list[str]]:
    from odsiew import ustawienia as ust  # noqa: PLC0415

    return ust.WZORCE if ust.WZORCE else DOMYSLNE_WZORCE


def _aktywny_alarm_ai() -> dict:
    from odsiew import ustawienia as ust  # noqa: PLC0415

    return ust.ALARM_AI if ust.ALARM_AI else DOMYSLNE_ALARM_AI


@functools.lru_cache(maxsize=256)
def _kompiluj_z_wbudowanymi(slowa, wyrazenia):
    gotowe = set(wyrazenia)
    fragmenty = [s if s in gotowe else _fragment(s) for s in slowa]
    wzor = "|".join(f"(?:{f})" for f in fragmenty if f)
    return re.compile(wzor, re.I) if wzor else None


def wzorzec(nazwa: str, slowa=None) -> re.Pattern | None:
    """Skompilowany wzorzec dla wskazanego klucza z `[wzorce]` (ustawienia odsiewu albo domyślne)."""
    lista = _aktywne_wzorce().get(nazwa, DOMYSLNE_WZORCE.get(nazwa, ())) if slowa is None else slowa
    if nazwa in _WZORCE_REGEX:
        return _kompiluj_z_wbudowanymi(tuple(lista), tuple(_WZORCE_REGEX[nazwa]))
    return wzorzec_slow(lista)


def frazy(nazwa: str, slowa=None) -> list[str]:
    """Zwykłe słowa i frazy klucza z ustawień, bez gotowych wyrażeń dołączonych do list wspólnych."""
    lista = _aktywne_wzorce().get(nazwa, DOMYSLNE_WZORCE.get(nazwa, ())) if slowa is None else slowa
    gotowe = set(_WZORCE_REGEX.get(nazwa, ()))
    return [s for s in lista if s not in gotowe]


def wzorzec_alarm_ai(klucz: str, slowa=None) -> re.Pattern | None:
    """Skompilowany wzorzec dla `[alarm_ai] tytul` albo `[alarm_ai] tresc`."""
    lista = _aktywny_alarm_ai().get(klucz, DOMYSLNE_ALARM_AI.get(klucz, ())) if slowa is None else slowa
    return wzorzec_slow(lista)


def szukaj(nazwa: str, tekst: str, slowa=None) -> re.Match | None:
    """Dopasowuje aktywny wzorzec `nazwa` do `tekst`; pusta lista słów daje None."""
    rx = wzorzec(nazwa, slowa)
    return rx.search(tekst) if rx and tekst else None


def szukaj_zdalna_gdziekolwiek(tekst: str, slowa=None, wyjatki=None) -> re.Match | None:
    """Szuka jawnej deklaracji pełnej zdalności w treści, ignorując jawne zaprzeczenia (np. „w pełni zdalna: nie”)."""
    if not tekst:
        return None
    rx = wzorzec("zdalna_gdziekolwiek", slowa)
    if rx is None:
        return None
    wyj = wzorzec("zdalna_gdziekolwiek_wyjatki", wyjatki)
    oczyszczony = wyj.sub(lambda m: " " * len(m.group(0)), tekst) if wyj else tekst
    return rx.search(oczyszczony)


def czysc(t):
    t = re.sub(r"<[^>]+>", " ", t or "")
    return re.sub(r"\s+", " ", t).strip()


def fragmenty(tekst, rx):
    """Zdania z trafieniem wzorca — tylko to, co realnie rozstrzyga blokadę."""
    if rx is None:
        return ""
    out = []
    for zd in re.split(r"(?<=[.!?•·])\s+|\n+", tekst):
        zd = zd.strip()
        if RX_SZUM.search(zd):
            continue
        if rx.search(zd) and zd not in out:
            out.append(zd)
    return " · ".join(out)


def fraza_dopasowania(nazwa, slowa, m):
    """Odtwarza alternatywę z aktywnej listy, która dała to samo dopasowanie."""
    lista = _aktywne_wzorce().get(nazwa, DOMYSLNE_WZORCE.get(nazwa, ())) if slowa is None else slowa
    for wpis in lista:
        rx = wzorzec(nazwa, [wpis])
        if rx and (trafienie := rx.match(m.string, m.start(), m.endpos)) and trafienie.span() == m.span():
            return wpis
    return None
