"""Oczyszczanie fragmentów tekstu odpowiedzi do formularza z dopisków roboczych.

Usuwa wewnętrzne dopiski wewnątrz nagłówków, komórek tabel, wierszy list i akapitów:
odwołania do plików `.md`/`.html`/`.json` i bazy faktów, potwierdzenia z datą,
uwagi o koncie, kontrolę liczby słów/znaków, precedensy oraz analizę ogłoszenia.
Zostawia każde pole, odpowiedź, załącznik i informację o potrzebnej decyzji.
"""

from __future__ import annotations

import re

# Zamiana wewnętrznych odwołań do plików teczki na opis bez nazw plików `.md`/`.html`.
_ZAMIANY_PLIKOW: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\btekst\s+z\s+`?[\w./-]*list-motywacyjny[\w./-]*\.md`?", re.I), "tekst listu motywacyjnego"),
    (re.compile(r"\bPDF\s+z\s+`?[\w./-]*cv-dopasowane[\w./-]*\.(?:html|md)`?", re.I), "PDF z CV"),
    (re.compile(r"\s+\bz\s+`?[\w./-]*list-motywacyjny[\w./-]*\.md`?", re.I), ""),
    (re.compile(r"\bz\s+`?[\w./-]*list[\w./-]*\.md`?", re.I), "z listu"),
    (re.compile(r"\s+\bz\s+`?(?:[\w.-]+/)*[\w.-]+\.(?:md|html|json)`?", re.I), ""),
)

_RX_PLIK_ROBOCZY = re.compile(
    r"`?(?:[\w.-]+/)*[\w.-]+\.(?:md|html|json)`?|\b(?:00-rdzen|10-umiejetnosci|dane/baza[\w-]*)/[\w./-]+",
    re.I,
)
_RX_DATA = re.compile(r"\b(?:\d{1,2}\.\d{2}(?:\.\d{4})?|20\d{2}-\d{2}-\d{2})\b")

# Wnętrze nawiasu `(...)` będące dopiskiem roboczym (nie częścią odpowiedzi do formularza).
_RX_NAWIAS_ROBOCZY = re.compile(
    r"^(?:baza\s*:|reguł[ay]\s+bazy\b|wszystkie\s+(?:fakty|narzędzia)\b|fakty\s+z\s+baz|"
    r"tylko\s+formularz\b|odpowiedź\s+stała\b|bez\s+zmian\s+względem\s+profilu\b|"
    r"sprawdzone\s+przez\s+filtr\b|publiczny\s+link\b|"
    r"(?:ok\.\s*)?\d[\d\s]*\s*(?:słów|słowa|znaków|znaki)\b|"
    r"brak\s*[—–-]\s*potwierdzon)"
    r"|\b(?:reguł[ay]\s+bazy|nie\s+do\s+bazy|nie\s+ma\s+w\s+bazie|potwierdzon[ea]\s+w\s+bazie|"
    r"na\s+koncie\b|zostawiam\s+jak\s+w\s+profilu|poprawiam\b|oba\s+już\s+na\s+koncie|"
    r"sprawdzone\s+przez\s+filtr|mieści\s+się\s+w\s+limicie|ta\s+sama\s+treść\s+co\s+wersja\s+krótka|"
    r"zero\s+naciągania|z\s+bazowego\s+CV|oryginał\s+PL\s*\+\s*tłumaczenie\s+EN)",
    re.I,
)
_RX_NAWIAS_DATA_META = re.compile(
    r"\b(?:decyzj\w*|deklaracj\w*|potwierdz\w*|zatwierdz\w*|bez\s+zmian|z\s+bazy|publiczny\s+link|tak\s*,)|[:„»]",
    re.I,
)
_RX_NAWIAS_PLIK_NAGLOWEK = re.compile(
    r"\(\s*(?:z\s+)?`?(?:[\w.-]+/)*[\w.-]+\.(?:md|html|json)`?\s*,\s*",
    re.I,
)
_RX_OGON_DLUGOSC = re.compile(
    r"\s+[—–-]\s+\*?\*?(?:ok\.\s*)?\d[\d\s]*\s*(?:znaki|znaków|słów|słowa)\b[^|]*$",
    re.I,
)
_RX_OGON_POTWIERDZENIE = re.compile(
    r"\s*[—–]\s*(?:potwierdzon[ea]|zatwierdzon[ea])\b[^|]*$",
    re.I,
)
_RX_DECYZJA_ID = re.compile(r"\bzgodnie\s+z\s+decyzją\s+D-\d{4}-\d{2}-\d{2}-\d+\s*", re.I)
_RX_WZORCE_Z_BAZY = re.compile(r";\s*wzorce\s+z\s+bazy[^.!?\n]*", re.I)

# Zdania robocze do usunięcia wewnątrz wielozdaniowego akapitu lub punktu listy.
_RX_ZDANIE_ROBOCZE = re.compile(
    r"^(?:\*\*)?(?:"
    r"Podstawa(?:\s+faktyczna)?\s*:|"
    r"Reguła\s+`?(?:[\w.-]+/)*[\w.-]+\.md`?\b|"
    r"`?(?:[\w.-]+/)*[\w.-]+\.md`?\s+zakazuje\b|"
    r"Precedens\b|"
    r"Oferta\s+nie\s+podała\s+widełek\b|"
    r"Rola\s*:[^.!?\n]*wpływa\s+na\s+pułap|"
    r"Liczb\s+na\s+stronie\s+nie\s+ma\b|"
    r"Bez\s+doświadczenia\s*:|"
    r"Poniżej\s+wersja\s+pisemna,\s*\d+\s+słów\b|"
    r"Do\s+akceptu\.?$|"
    r"Sesja\s+zostawia\b|"
    r"Deklaracja\s+pod\s+tę\s+jedną\s+ofertę\b[^.!?\n]*\bnie\s+do\s+bazy"
    r")",
    re.I,
)

# Skróty polskie/angielskie, po których kropka nie kończy zdania.
_SKROTY = (
    "ok", "min", "maks", "max", "np", "pyt", "wg", "mies", "godz", "tys",
    "sp", "nr", "pkt", "art", "ust", "r", "dr", "e.g", "i.e", "vs",
)
_RX_PODZIAL_ZDAN = re.compile(r'(?<=[.!?])([”"»)\*]*)\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ`\*„"⏸⛔🔴⚠])')
_RX_KONIEC_SKROTU = re.compile(
    r"(?:\b(?:" + "|".join(re.escape(s) for s in _SKROTY) + r")|\bo\.o|\bz\s+o\.o|\b\d+)\.$",
    re.I,
)
_RX_SAM_URL_Z_KROPKA = re.compile(r"^(https?://\S+?)\.$")


def czy_nawias_roboczy(wnetrze: str) -> bool:
    """Czy treść wewnątrz `(...)` jest wewnętrznym dopiskiem (nie częścią odpowiedzi)."""
    t = wnetrze.strip()
    if not t:
        return True
    if _RX_PLIK_ROBOCZY.search(t):
        return True
    if _RX_NAWIAS_ROBOCZY.search(t):
        return True
    if _RX_DATA.search(t) and _RX_NAWIAS_DATA_META.search(t):
        return True
    return False


def _usun_nawiasy_robocze(tekst: str) -> str:
    """Usuwa z tekstu nawiasy `(...)` z dopiskami roboczymi, zostawiając nawiasy merytoryczne."""
    out: list[str] = []
    i = 0
    n = len(tekst)
    while i < n:
        if tekst[i] != "(":
            out.append(tekst[i])
            i += 1
            continue
        # Zamykający nawias na tym samym poziomie (bez zagnieżdżenia z niepasującym zamknięciem).
        glebokosc = 0
        j = i
        while j < n:
            if tekst[j] == "(":
                glebokosc += 1
            elif tekst[j] == ")":
                glebokosc -= 1
                if glebokosc == 0:
                    break
            j += 1
        if glebokosc != 0:
            out.append(tekst[i])
            i += 1
            continue
        wnetrze = tekst[i + 1 : j]
        if czy_nawias_roboczy(wnetrze):
            if out and out[-1] == " ":
                out.pop()
            i = j + 1
            continue
        out.append(tekst[i : j + 1])
        i = j + 1
    return "".join(out)


def _podziel_zdania(tekst: str) -> list[str]:
    """Dzieli akapit na zdania bez rozcinania skrótów (`ok.`, `min.`, `sp. z o.o.`) i dat (`13.10`)."""
    czesci: list[str] = []
    start = 0
    for m in _RX_PODZIAL_ZDAN.finditer(tekst):
        koniec_zdania = m.start() + len(m.group(1))
        fragment = tekst[start:koniec_zdania]
        # Nie tnij po skrócie, po numerze punktu (`1. `) ani w środku otwartego cudzysłowu/nawiasu.
        if _RX_KONIEC_SKROTU.search(fragment) or fragment.count("(") > fragment.count(")"):
            continue
        czesci.append(fragment.strip())
        start = m.end()
    koniec = tekst[start:].strip()
    if koniec:
        czesci.append(koniec)
    return czesci


def _napraw_interpunkcje(tekst: str) -> str:
    """Porządkuje spacje i interpunkcję po wycięciu dopisków, żeby nie zostawiać urwanych znaków."""
    tekst = re.sub(r"[ \t]{2,}", " ", tekst)
    tekst = re.sub(r"\s+([.,;:])(?!\.\.)", r"\1", tekst)
    tekst = re.sub(r"\(\s*\)", "", tekst)
    tekst = re.sub(r"(?<!\.)\.{2}(?!\.)", ".", tekst)
    tekst = tekst.strip()
    if m := _RX_SAM_URL_Z_KROPKA.match(tekst):
        tekst = m.group(1)
    return tekst


def _zamien_pliki(tekst: str) -> str:
    for rx, zamiana in _ZAMIANY_PLIKOW:
        tekst = rx.sub(zamiana, tekst)
    return tekst


def oczysc_naglowek(linia: str) -> str:
    """Usuwa z nagłówka sekcji nazwy plików roboczych i uwagi o profilu konta."""
    m = re.match(r"^(\s*#{1,6}\s+)(.+)$", linia)
    if not m:
        return linia
    pref, tytul = m.group(1), m.group(2)
    tytul = _RX_NAWIAS_PLIK_NAGLOWEK.sub("(", tytul)
    tytul = _usun_nawiasy_robocze(tytul)
    tytul = _zamien_pliki(tytul)
    return pref + _napraw_interpunkcje(tytul)


def oczysc_fragment(tekst: str, *, jest_komorka: bool = False) -> str:
    """Czyści akapit, punkt listy lub komórkę tabeli z wewnętrznych dopisków i nazw plików."""
    m_pref = re.match(r"^(\s*(?:[-*+]|\d+\.)\s+)(.*)$", tekst) if not jest_komorka else None
    pref = m_pref.group(1) if m_pref else ""
    cialo = m_pref.group(2) if m_pref else tekst

    # Zachowaj pierwotną wartość, jeśli cały tekst to jedyny nawias-placeholder w komórce.
    pierwotne = cialo.strip()
    po_nawiasach = _usun_nawiasy_robocze(cialo)
    if jest_komorka and not po_nawiasach.strip() and pierwotne:
        cialo = pierwotne
    else:
        cialo = po_nawiasach

    cialo = _RX_OGON_DLUGOSC.sub("", cialo)
    cialo = _RX_OGON_POTWIERDZENIE.sub("", cialo)
    cialo = _RX_DECYZJA_ID.sub("", cialo)
    cialo = _RX_WZORCE_Z_BAZY.sub("", cialo)

    zdania = _podziel_zdania(cialo)
    zostale: list[str] = []
    for z in zdania:
        if _RX_ZDANIE_ROBOCZE.match(z):
            continue
        z_po = _zamien_pliki(z)
        if _RX_PLIK_ROBOCZY.search(z_po):
            continue
        zostale.append(z_po)

    wynik = _napraw_interpunkcje(" ".join(zostale))
    if not wynik:
        return ""
    return pref + wynik
