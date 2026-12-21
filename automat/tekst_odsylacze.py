"""Ukrywa odsyłacze do plików i numerów linii w tekście dokumentów i rozstrzygnięć pokazywanym w panelu.

Odsyłacz w nawiasie, po przecinku, po przyimku albo na końcu znika. Odsyłacz, który jest częścią zdania
(„linia 77 potwierdza…”), zamienia się na słowo „zapis”, żeby zdanie zostało całe. Adresy stron, godziny
i identyfikatory ofert („wiersz 14265”, „625/14265”) zostają bez zmian.
"""

from __future__ import annotations

import re

# Pliki wymieniane w treści → co to jest dla człowieka; inne nazwy plików zamienia ogólne „plik”
NAZWY_PLIKOW = {
    "kandydat.toml": "Twoich danych kontaktowych",
    "formularz.json": "formularz zgłoszeniowy",
    "oferta.md": "ogłoszenie",
    "research-firmy.md": "opis firmy",
    "ocena.md": "ocena oferty",
    "pytania.md": "pytania",
    "weryfikacja.md": "sprawdzenie dokumentów",
    "jak-aplikowac.md": "instrukcja aplikowania",
    "raport.html": "raport",
    "do-wysylki.json": "lista plików do wysyłki",
    "cv-dopasowane.html": "CV",
    "cv-dopasowane.pdf": "CV",
}
ROZSZERZENIA = r"md|json|py|toml|txt|html?|pdf|png|docx?|ya?ml|db|lock|csv|js|sh"
# Biblioteka z nazwą pliku („Node.js”, „Vue.js”) to nazwa produktu, nie plik: wielka litera i nic przed rozszerzeniem
PRODUKT_JS = r"(?-i:[A-Z][A-Za-z]*\.js)(?!\w|\.\w)"
_ROZ = rf"\.(?:{ROZSZERZENIA})\b"
# Liczba z treści tuż po odsyłaczu („linia 5, 15:30”, „:5, 10.12.2026”, „5, 20 lat”, „3, 40%”) to nie dalsza pozycja listy
_JEDNOSTKI = (
    r"%|‰|zł|złotych|pln|eur|euro|usd|tys|tysi[ąę]c\w*|mln|mld|milion\w*|proc|procent\w*|pkt|punkt(?:y|ów)"
    r"|lat[a]?|latach|latami|rok|roku|r\.|miesi[ąę]c\w*|mies|tydzień|tygodni\w*|dzień|dni|dniach|dniami"
    r"|godz|godzin\w*|h|min|minut\w*|sekund\w*|osób|osob(?:a|y|ami|om)|os\.|razy|x|etat\w*|kg|km"
    r"|klient(?:ów|ami)|pracowników|użytkowników|projekt(?:y|ów|ami)|firm|kampanii|kontaktów|szkoleń|ofert"
    r"|stycznia|lutego|marca|kwietnia|maja|czerwca|lipca|sierpnia|września|października|listopada|grudnia"
)
_DO = r"\s*[-–—]\s*"
_LICZBA = r"(?:\d{1,3}(?:[ \u00a0]\d{3})+|\d+(?:[.,]\d+)?)"
_TRESC = (
    rf"(?:(?:\d{{1,2}}{_DO})?(?:[01]?\d|2[0-4]):[0-5]\d(?!\d)"  # godzina albo przedział godzin
    rf"|(?:\d{{1,2}}{_DO})?\d{{1,2}}\.\d{{1,2}}(?!\d)|\d{{4}}-\d{{2}}-\d{{2}}(?!\d)"  # data
    rf"|{_LICZBA}(?:(?:{_DO}|\s+(?:lub|albo|do|czy)\s+){_LICZBA})?\+?\s*(?:{_JEDNOSTKI})(?!\w))"
)
# „Doświadczenie:5 lat” i „start:15:30” to treść, nie linia 5 ani 15
_ILOSC = rf"(?:\d+(?:[-–—]\d+)?\+?\s*(?:{_JEDNOSTKI})(?!\w)|(?:[01]?\d|2[0-4]):[0-5]\d(?!\d))"
_NIE_TRESC = rf"(?!{_TRESC})"
_ZAKRES_DO = rf"(?:[-–—]\s*|\s+[-–—]\s*{_NIE_TRESC})"  # „5–9” to zakres, „linia 5 – 20 lat” już nie
_N = rf"\d+(?:{_ZAKRES_DO}[L:]?\d+)?(?![\w/–—-]|\.\d)"  # „10-umiejetnosci/”, „18.08” to nie numer linii
_N3 = rf"\d{{1,3}}(?:{_ZAKRES_DO}\d{{1,3}})?(?![\w/–—-]|\.\d)"  # dłuższy numer po „wiersz” to oferta


def lista_pozycji(numer: str, dalszy: str = "") -> str:
    """Wzorzec całej listy numerów („119, 124–125 i 130”); liczby z treści za listą do niej nie należą."""
    return rf"{numer}(?>(?:(?:\s*[,;]\s*|\s+(?:i|oraz)\s+){_NIE_TRESC}{dalszy}{numer})*)"  # cała lista albo nic


NUMERY = lista_pozycji(_N)
_NUMERY3 = lista_pozycji(_N3)
_LINIA = r"lini(?:a|i|e|ę|ą|ach|om|ami)"
_WIERSZ_SLOWO = r"wiersz(?:a|u|e|y|em|ach|om|ami|ów)?"
_WIERSZ = rf"\b(?:{_LINIA}\s+{NUMERY}|l\.\s*{NUMERY}|(?:w\.|{_WIERSZ_SLOWO})\s*{_NUMERY3})"
_POZYCJA = r"(?::|#L)" + lista_pozycji(_N, "(?::|#L)?")
_POZYCJE = rf"{_POZYCJA}`?(?:\s*(?:[,;]|i|oraz)\s*`?{_POZYCJA}`?)*"
_PLIK = rf"`?(?<![\w./@~-])(?!{PRODUKT_JS})(?:~?/)?(?:[\w.~-]+/)*[\w-]+(?:\.[\w-]+)*{_ROZ}`?"
_PLIK_Z_POZYCJA = rf"{_PLIK}(?:{_POZYCJE}|,?\s*{_WIERSZ}`?)"
_SAMA_POZYCJA = rf"(?:(?<![\w:`])`)?(?<![\w:]){_POZYCJE}"
_SPOJNIK = r"\s*(?:[,;]|\bi\b|\boraz\b|\bkontra\b|\bvs\b\.?)\s*"
_PRZED = r"(?:[⛔⚠✅]\s*)?(?:(?:źródło|plik|baza)\s*:\s*|\b(?:zob|por)\.\s*)?"
_ADRES = re.compile(r"(https?://[^\s`<>]+)")
_ZNAKI = re.compile(rf"\b(?:lini|wiersz)\w*\s+\d|\b[lw]\.\s*\d|:\d|#L\d|{_ROZ}", re.I)  # szybkie odsianie
_LICZBA_MNOGA = re.compile(r"\b(?:linie|liniach|liniom|liniami|wiersze|wierszy|wierszach|wierszom|wierszami|wierszów|i|oraz|kontra|vs)\b|[,;]", re.I)


def _wzorce(pliki: bool) -> tuple[re.Pattern, ...]:
    cel = rf"(?:{_PLIK_Z_POZYCJA}|{_WIERSZ}|{_SAMA_POZYCJA}" + (rf"|{_PLIK}" if pliki else "") + ")"
    lista = rf"{cel}(?:{_SPOJNIK}{cel})*"
    flagi = re.IGNORECASE
    return (
        re.compile(rf"[ \t]*_?\(\s*{_PRZED}{lista}\s*\)_?", flagi),  # cały nawias to odsyłacz
        re.compile(rf"(?<=\()\s*{_PRZED}{lista}\s*[,;]\s*", flagi),  # odsyłacz otwiera nawias
        re.compile(rf"\s*[,;]\s*{_PRZED}{lista}(?=\s*(?:[).,;|]|:(?!\d))|\s*$|\s+[—–-]\s)", flagi),  # dopowiedzenie po przecinku
        re.compile(rf"\s+(?:z|ze|w|we|wg|według)\s+{lista}", flagi),  # „z linii 12”, „w pliku:3”
        re.compile(rf"\s+(?:i|oraz|a)\s+{lista}(?=\s*[).,;]|\s*$)", flagi),  # „(zlecenie i plik:3)”
        re.compile(rf"(?<=\w)\s+{lista}(?=\s*:(?!\d))", flagi),  # „baza linia 5: …”
        re.compile(lista, flagi),  # reszta: na końcu zdania, nawiasu, komórki znika, w zdaniu zostaje słowo
    )


_WZORCE = {False: _wzorce(False), True: _wzorce(True)}
_RX_POCZATEK_ZDANIA = re.compile(r"(?:^|[.!?][*_\"”]*\s+|^\s*(?:[-*•]|\d+\.)\s+)$")
_RX_PLIK = re.compile(_PLIK, re.I)
_RX_WSTEP = re.compile(rf"[ \t]*{_PRZED}$", re.I)
_RX_KONIEC = re.compile(r"\s*[)|]|\s*\.?\s*$")
_RX_SAM_PLIK = re.compile(rf"{_PLIK}(?!{_POZYCJA}|,?\s*{_WIERSZ})", re.I)
_RX_WYMAGA_SLOWA = re.compile(
    r"(?:[:—–]|\b(?:i|oraz|a|kontra|vs\.?|niż|że|na|do|od|przy|dla|po|przez|o|u|pod|nad|za|bez))[*_`\s]*$", re.I
)
# „STARA:1126”, „automatyzacje-ai:192”: numer linii doklejony do słowa bez rozszerzenia; słowo zostaje
_RX_NUMER_PRZY_SLOWIE = re.compile(
    rf"(?<![\w./:@-])(?!localhost\b)((?:[\w~-]+/)*[^\W\d][\w-]*)(?!:{_ILOSC})(?:{_POZYCJA})+(?!\w|:\d)", re.I
)
_RX_ODNOSNIK_MD = re.compile(rf"\[([^\]\n]*)\]\(\s*{_PLIK}(?:{_POZYCJE})?\s*\)", re.I)


def _nazwa(m: re.Match) -> str:
    return NAZWY_PLIKOW.get(m.group(0).strip("`").rsplit("/", 1)[-1].lower(), m.group(0))


def _slowo(odsylacz: str, przed: str) -> str:
    reszta = _RX_PLIK.sub("", odsylacz)
    wiele = bool(_LICZBA_MNOGA.search(reszta))
    if re.search(r"\d", reszta):
        slowo = "zapisy" if wiele else "zapis"
    else:
        slowo = "pliki" if wiele else "plik"
    return slowo.capitalize() if _RX_POCZATEK_ZDANIA.search(przed) else slowo


def _przed_dwukropkiem(m: re.Match) -> str:
    """Odsyłacz przed dwukropkiem znika, chyba że zdanie by się urwało („kontra plik:7: …”)."""
    return m.group(0) if _RX_WYMAGA_SLOWA.search(m.string[: m.start()]) else ""


def _reszta(tekst: str, wzorzec: re.Pattern) -> str:
    """Odsyłacz na końcu zdania, nawiasu albo komórki znika; inny zamienia się na słowo, żeby zdanie zostało całe."""
    wynik, poz = "", 0
    for m in wzorzec.finditer(tekst):
        wynik += tekst[poz : m.start()]
        poz = m.end()
        bez_wstepu = _RX_WSTEP.sub("", wynik)
        if _RX_KONIEC.match(tekst, m.end()) and not _RX_WYMAGA_SLOWA.search(bez_wstepu):
            wynik = bez_wstepu
        else:
            wynik += _slowo(m.group(0), wynik)
    return wynik + tekst[poz:]


def bez_numeru_przy_slowie(tekst: str) -> str:
    """„STARA:1126, 1130” → „STARA”."""
    return _RX_NUMER_PRZY_SLOWIE.sub(r"\1", tekst)


def _kawalek(tekst: str, pliki: bool) -> str:
    if not _ZNAKI.search(tekst):
        return tekst
    wzorce = _WZORCE[pliki]
    wynik = _RX_ODNOSNIK_MD.sub(r"\1", tekst)  # z odnośnika Markdown do pliku zostaje jego podpis
    wynik = bez_numeru_przy_slowie(wynik)
    if pliki:
        wynik = _RX_SAM_PLIK.sub(_nazwa, wynik)
    for wzorzec in wzorce[:-2]:
        wynik = wzorzec.sub("", wynik)
    wynik = wzorce[-2].sub(_przed_dwukropkiem, wynik)
    wynik = _reszta(wynik, wzorce[-1])
    if wynik == tekst:
        return tekst
    wynik = re.sub(r"\(\s*\)|``", "", wynik)
    wynik = re.sub(r"[ \t]+(?=[.,;:)])|(?<=\()[ \t]+", "", wynik)
    wynik = re.sub(r"(?<=[.!?])\.(?![.\w])", "", wynik)  # zdanie kończyło się kropką przed usuniętym odsyłaczem
    return re.sub(r"(?<=\S)[ \t]{2,}", " ", wynik)


def bez_odsylaczy(tekst: str, *, pliki: bool = False) -> str:
    """Tekst bez numerów linii i plików z pozycją; `pliki=True` zamienia też same nazwy plików na słowa."""
    czesci = _ADRES.split(str(tekst or ""))
    return "".join(c if i % 2 else _kawalek(c, pliki) for i, c in enumerate(czesci))


def bez_odsylaczy_i_plikow(tekst: str) -> str:
    """Tekst rozstrzygnięcia: bez numerów linii i bez nazw plików."""
    return bez_odsylaczy(tekst, pliki=True)
