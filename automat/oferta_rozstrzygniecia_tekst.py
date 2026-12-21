"""Treść wpisu bazy pokazywana na karcie: bez Markdown, nazw plików, ścieżek i numerów wierszy.

Wpisy bazy odsyłają do siebie („zob. 00-rdzen/profil.md:12”, „próg z linii 5”, „zob. :86”). Na karcie
miejsce wpisu jest w podpowiedzi, a odwołanie w zdaniu znika razem ze swoim nawiasem,
przecinkiem i „zob.”. Tam, gdzie zdanie go potrzebuje („lista w …”), zastępuje je „baza
faktów” w odpowiednim przypadku. Wpis w bazie pozostaje bez zmian.
"""

import re

from automat.tekst_odsylacze import NUMERY, PRODUKT_JS, bez_odsylaczy_i_plikow
from automat.weryfikacja_fakty_parser import oczysc_markdown

_URL = r"https?://\S+"
# Cała lista pozycji („119, 124–125”, „866 i 870”, „5,9–10”); godzina, data i liczba z jednostką za nią zostają.
_NUMERY = NUMERY
_WIERSZ = rf"(?:\b(?:lini[aięą]|linie|wiersz(?:a|e|y|u|em|ach)?)\s+|(?<![\w.])l\.\s?){_NUMERY}"
_PLIK = (
    rf"(?<![\w/.~-])(?!{PRODUKT_JS})(?:~?/)?(?:[\w.-]+/)*[\w.-]*\w\.(?:md|txt|py|json|ya?ml|toml|csv|pdf|docx?|html?|js|sh)\b"
    rf"(?::{_NUMERY})?(?:,?\s+{_WIERSZ})?"
)
# Goły numer wiersza po dwukropku („(:86)”, „w :5 i :7”); godziny i proporcje („15:00”, „1:1”)
# mają przed dwukropkiem cyfrę, więc zostają.
_GOLY = rf"(?:(?<=[\s(\[„\"])|^):{_NUMERY}(?![\d:])"
# Nazwa pliku bez rozszerzenia z numerem („profil-zawodowy:12”, „swiadome-braki 154/167”).
_SKROT = r"(?<![\w/.-])[a-z]+(?:-[a-z0-9]+)+(?::\d+(?:[-–/]\d+)*|\s+\d+(?:/\d+)+)(?![\w:])"
_JEDNO = rf"(?:{_PLIK}|{_WIERSZ}|{_GOLY}|{_SKROT})"
_ODWOLANIE = rf"{_JEDNO}(?:(?:\s*,\s*|\s+(?:i|oraz|lub|albo)\s+)(?:{_JEDNO}|:{_NUMERY}))*"
# Całe odwołanie naraz: „x.md:12 oraz :14” nie rozpada się na wpis i resztę z „oraz”.
_CALE = rf"(?>{_ODWOLANIE})"
_ZOB = r"(?:zob\.|zobacz|patrz|por\.)"
# Po odwołaniu stoi nazwa sekcji albo cytat, więc „zob.” ma do czego prowadzić.
_SEKCJA = r"(?=\s*,?\s*\(?(?:sekcj\w+\b|„|\"))"

_PRZED_SPOJNIKIEM = re.compile(rf"{_JEDNO}\s*$", re.IGNORECASE)


def _spojnik(m: re.Match) -> str:
    """„a :24 zakazuje” → „a inny wpis zakazuje”; drugie z pary odwołań znika razem z pierwszym."""
    if _PRZED_SPOJNIKIEM.search(m.string, 0, m.start()):
        return m[0]
    return f"{m[1]} inny wpis"


_FORMY = {"w": "bazie faktów", "we": "bazie faktów", "zgodnie z": "bazą faktów"}
_ZASADY = [(re.compile(wzor, re.IGNORECASE), zamiana) for wzor, zamiana in (
    (rf"\[([^\]]+)\]\(\s*{_ODWOLANIE}\)", r"\1"),
    # Zdanie złożone z samego „Zob. …” znika; gdy jest jedyne, zostaje „Zob. inny wpis”.
    (rf"(?<=[.!?])\s*{_ZOB}\s+{_CALE}\s*[.!?]", ""),
    (rf"^({_ZOB})\s+{_CALE}(?=\s*(?:[.!?]|$))", r"\1 inny wpis"),
    (rf"(^|[.!?][”\"]?\s+){_ZOB}\s+{_CALE}\s*[,;]\s*(\S)", lambda m: m[1] + m[2].upper()),
    (rf"(^|[.!?][”\"]?\s+){_CALE}(?=\s+[^\W\d_])", r"\1Inny wpis"),
    (rf"(:\s+){_CALE}(?=\s+[^\W\d_])", r"\1inny wpis"),
    (rf"({_ZOB})\s+{_ODWOLANIE}{_SEKCJA}", r"\1 baza faktów"),
    (rf"\s*\((?:{_ZOB}\s+)?{_ODWOLANIE}\)", ""),
    (rf"\((?:{_ZOB}\s+)?{_ODWOLANIE}[,;]?\s+", "("),
    (rf"\b(zgodnie z|we?|wg|według|z|ze|do|od|na podstawie)\s+{_ODWOLANIE}",
     lambda m: f"{m[1]} {_FORMY.get(m[1].lower(), 'bazy faktów')}"),
    (rf"\b(a|ale|lecz|i|oraz)\s+{_CALE}(?=\s+(?:[^\W\d_]|[⛔⚠]))", _spojnik),
    (rf"\s*[,;:]\s*(?:{_ZOB}\s+)?{_ODWOLANIE}", ""),
    (rf"\s+(?:i|oraz|lub|albo)\s+(?:{_ZOB}\s+)?{_ODWOLANIE}", ""),
    (rf"([—–]\s+){_ODWOLANIE}", r"\1osobny plik"),
    (rf"^{_ODWOLANIE}", "Osobny plik"),
    (rf"\s*(?:\b{_ZOB}\s+)?{_ODWOLANIE}", ""),
)]


def _bez_odwolan(tekst: str) -> str:
    for wzor, zamiana in _ZASADY:
        tekst = wzor.sub(zamiana, tekst)
    return tekst


_RX_KONIEC_KODU = re.compile(r"`([,;])(?=\d)")


def tresc_bez_odwolan(tekst: str) -> str:
    """Pełne zdania wpisu bez znaków Markdown i odwołań do plików; adresy stron zostają."""
    tekst = _RX_KONIEC_KODU.sub(r"`\1 ", tekst)  # „`a.md:5, 7–9`,12 grudnia”: bez grawisu 9,12 udawałoby liczbę
    czesci = re.split(rf"({_URL})", oczysc_markdown(tekst, zamien_kreske=False))
    tekst = "".join(c if i % 2 else _bez_odwolan(c) for i, c in enumerate(czesci))
    return bez_odsylaczy_i_plikow(tekst).strip()
