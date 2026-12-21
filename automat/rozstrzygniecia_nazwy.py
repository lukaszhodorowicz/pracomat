"""Liczby będące częścią nazwy własnej albo wersji („Office 365”, „M365”, „GPT-6.2”).

Reguła (B) podobnych wpisów porównuje liczby faktów. Liczba z nazwy produktu nie jest
liczbą faktu: łączy wpisy tylko dlatego, że wymieniają ten sam produkt. Rozpoznanie jest
ogólne, bez listy produktów:

- liczba doklejona do liter („M365”, „GPT4”) albo łącznikiem („GPT-6.2”), poza walutą;
- liczba całkowita do trzech cyfr po słowie z wielką literą („Windows 11 działa”), o ile
  to słowo nie jest skrótem z samych wielkich liter (waluta, miernik: „PLN 500”, „ROAS 5”)
  ani zwykłym polskim słowem („Budżet 500”), a po liczbie nie stoi to, co ona liczy.

To, co liczba liczy, zdradza jednostka, miesiąc albo odmiana następnego słowa: „11 osób”
liczy, „11 działa” i „365 został” nie. Przypadek niejasny zostaje liczbą faktu, czyli
automat pyta jak dotąd. Kwoty, procenty, liczby osób, lat, godzin i daty zostają faktami.
"""

import re

_LITERA = r"[^\W\d_]"
_DOKLEJONA = re.compile(rf"({_LITERA}+)-?(\d+(?:[.,]\d+)*)")
_PO_SLOWIE = re.compile(rf"(?<![\w-])({_LITERA}\w*)[ \u00a0]+(\d{{1,3}})(?!\d|[.,]\d)")
_SLOWO = re.compile(rf"{_LITERA}+")
_ROK = re.compile(r"(?:19|20)\d\d")
_ZNACZNIKI_MD = re.compile(r"(?<!\d)\*+|\*+(?!\d)|`+|(?<!\w)_+|_+(?!\w)")
_ZNAK_ILOSCI = re.compile(r"[%‰+€$£¥×]|[-–—/:]\s*\d|\d")

_WALUTY = frozenset("zł pln eur usd gbp chf czk sek nok dkk huf uah jpy cad aud".split())
_JEDNOSTKI = _WALUTY | frozenset("h g s r k x km kg gb tb mb lat dni tyg os godz szt tys mln mld min pkt pp".split())
_MIESIAC = re.compile(
    r"(?:stycz|lut|mar[zc]|kwie[tc]|maj|czerw|lip[ci]|sierp|wrze[sś]|pa[zź]dzier|listopad|grud)\w*"
)
# Spójniki, przyimki i słowa posiłkowe: stoją po nazwie, niczego nie liczą.
_SLUZEBNE = frozenset(
    "jest jestem był oraz lub albo ani ale czy gdy nie już przez przed pod nad bez dla przy jako też także również "
    "niż gdyż więc czyli wraz podczas jeśli jeżeli który których nadal teraz wciąż tam aby żeby bowiem natomiast "
    "zamiast według wobec między oprócz obok musi służy robi".split()
)
# Formy, których nie ma rzeczownik liczony po 5, 11 czy 365 (dopełniacz liczby mnogiej).
_NIE_LICZONE = re.compile(r".*(?:[aeouąęć]|[aiy]ł|[nwtłrm]y|[kg]i)")
# Po 2, 3 i 4 mianownik („3 osoby”) przypomina czasownik, więc tylko pewne końcówki czasownika.
_CZASOWNIK = re.compile(r".*(?:uje|ują|ają|[aiy]ł[aoy]?|[aiye]ć)")
# Zwykłe polskie słowo z wielkiej litery na początku zdania, a nie nazwa.
_POLSKIE = re.compile(r".*[ąćęłńóśźż].*|.*(?:[ea]ni[ea]|nie|cj[aei]|[ji]i|[ao]no)")
_PRZED_WARTOSCIA = frozenset(
    "od do po na co za ponad przez razem minimum maksimum maks min ok nr numer limit plan czas wiek etat etaty koszt "
    "koszty cena ceny kwota suma stawka rabat wynik wyniki zysk wzrost spadek liczba grupa grupy osoby godzina "
    "godziny klienci kursanci uczestnicy over about".split()
)


def _bez_markdown(tekst: str) -> tuple[str, list[int]]:
    """Tekst bez gwiazdek, apostrofów i podkreśleń oraz położenie każdego znaku w oryginale."""
    pominiete = {i for m in _ZNACZNIKI_MD.finditer(tekst) for i in range(*m.span())}
    miejsca = [i for i in range(len(tekst)) if i not in pominiete]
    return "".join(tekst[i] for i in miejsca), miejsca


def _liczy_cos(liczba: str, dalej: str) -> bool:
    """Czy tekst po liczbie wskazuje, że liczba coś liczy (ilość, kwota, data, zakres)."""
    dalej = dalej.lstrip(" \u00a0")
    if _ZNAK_ILOSCI.match(dalej):
        return True
    m = _SLOWO.match(dalej)
    if not m:
        return False
    s = m[0].casefold()
    if s in _JEDNOSTKI or _MIESIAC.fullmatch(s):
        return True
    if not (m[0].islower() and len(s) > 2 or m[0].isupper() and len(s) > 3) or s in _SLUZEBNE:
        return False
    n = int(liczba)
    kilka = n == 1 or (n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14))
    return not (_CZASOWNIK if kilka else _NIE_LICZONE).fullmatch(s)


def _zwykle(slowo: str) -> bool:
    return slowo.casefold() in _PRZED_WARTOSCIA or bool(_POLSKIE.fullmatch(slowo.casefold()))


def _nazwa_przed_liczba(slowo: str) -> bool:
    """Słowo z wielką literą („Office”, „iOS”), które nie jest skrótem ani zwykłym słowem."""
    return not slowo.islower() and not slowo.isupper() and not _zwykle(slowo)


def _slowa_nazwy(tekst: str, poczatek: int, koniec: int) -> tuple[set[str], set[str]]:
    """Słowa nazwy wokół liczby: pewne oraz to z początku zdania, które może być zwykłym słowem."""
    pewne, niepewne = set(), set()
    przed = tekst[:poczatek].rstrip(" \u00a0-")
    pierwsze = True
    while m := re.search(rf"({_LITERA}\w*)$", przed):
        if not pierwsze and (not m[1][0].isupper() or _zwykle(m[1])):
            break
        przed = przed[: m.start()]
        poczatek_zdania = not przed.strip() or przed.rstrip()[-1] in ".!?:;—–(„\"|"
        (niepewne if poczatek_zdania and not pierwsze else pewne).add(m[1].casefold())
        pierwsze = False
        if not przed.endswith((" ", "\u00a0")):
            break
        przed = przed.rstrip(" \u00a0")
    po = tekst[koniec:]
    while (m := re.match(rf"[ \u00a0]+({_LITERA}\w*)", po)) and m[1][0].isupper() and not m[1].isupper():
        pewne.add(m[1].casefold())
        po = po[m.end():]
    return pewne, niepewne


def _znajdz(tekst: str) -> tuple[list[tuple[int, int]], set[str], set[str]]:
    czysty, miejsca = _bez_markdown(tekst)
    trafienia = [
        m for m in _DOKLEJONA.finditer(czysty)
        if not _ROK.fullmatch(m[2]) and m[1].casefold() not in _WALUTY | {"x"}
    ]
    trafienia += [
        m for m in _PO_SLOWIE.finditer(czysty)
        if _nazwa_przed_liczba(m[1]) and not _liczy_cos(m[2], czysty[m.end():])
    ]
    zakresy, pewne, niepewne = [], set(), set()
    for m in trafienia:
        zakresy.append((miejsca[m.start(2)], miejsca[m.end(2) - 1] + 1))
        p, n = _slowa_nazwy(czysty, m.start(2), m.end(2))
        pewne |= p
        niepewne |= n
    return zakresy, pewne, niepewne - pewne


def nazwy_z_liczba(tekst: str) -> tuple[list[tuple[int, int]], set[str]]:
    """Zwraca zakresy liczb z nazw produktów i pewne słowa tych nazw (małymi literami)."""
    zakresy, pewne, _ = _znajdz(tekst)
    return zakresy, pewne


def bez_liczb_nazw(tekst: str) -> tuple[str, set[str], set[str]]:
    """Tekst z wymazanymi liczbami nazw produktów oraz pewne i niepewne słowa tych nazw."""
    zakresy, pewne, niepewne = _znajdz(tekst)
    for poczatek, koniec in sorted(zakresy, reverse=True):
        tekst = f"{tekst[:poczatek]} {tekst[koniec:]}"
    return tekst, pewne, niepewne
