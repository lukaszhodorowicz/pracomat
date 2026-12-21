"""Widełki wynagrodzenia oferty z pól portalu i z opisu oraz przeliczenie górnego końca na miesiąc.

Rozpoznawanie techniczne: formaty kwot (separatory tysięcy, „k”), symbole walut i zapisy okresów (godzina,
dzień, miesiąc, rok). Kwoty bliżej siebie niż 40 znaków tworzą jedną grupę (przedział). Grupę z słowem
o kwocie, która nie jest pensją (lista z panelu `odsiew_skrypt.pensja.slowa_nie_o_placy`), pomijamy.
Sekcję podobnych ofert na końcu opisu odcina `RX_REKOMENDACJE`. Grupa bez okresu albo w walucie bez kursu
nie daje kwoty miesięcznej. `widelki` i `miesiecznie` są wspólne dla odsiewu skryptem i zasady dowodu etapu 3.
"""

import re

from automat.polityka_stawki import DNI_MIESIACA, GODZINY_MIESIACA, kursy
from odsiew import ustawienia as ust
from odsiew.skrypt_umowa import _wzorzec
from odsiew.wzorce import RX_REKOMENDACJE

LICZBA = r"\d{1,3}(?:[  .,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
WALUTA = r"PLN|zł|złotych|EUR|€|USD|\$|GBP|£"
KWOTA = re.compile(rf"(?:({WALUTA})\s?({LICZBA})\s?([kK])?\b|({LICZBA})\s?([kK])?\s?({WALUTA}))", re.I)
_TYSIACE = re.compile(r"(\d{1,3}(?:[ .,]\d{3})+)(?:[.,](\d{1,2}))?")
_LICZBA_RE = re.compile(rf"(?<!\w)({LICZBA})\s?(k)?(?![\w%])", re.I)
OKRESY = (
    ("HOUR", r"/\s*h\b|/\s*godz|per hour|hourly|an hour|na godzin|za godzin|/\s*hour|net/hour|godzinow"),
    ("DAY", r"/\s*(?:dzień|day|md)\b|per day|daily|dziennie|za dzień|dniówk"),
    ("MONTH", r"/\s*(?:mies|m-c|mc|month|mo)\b|miesięczn|miesiąc|per month|monthly|a month|/\s*month"),
    ("YEAR", r"/\s*(?:rok|year|annual)|rocznie|per year|annual|yearly|per annum|a year"),
)
NA_WALUTE = {"zł": "PLN", "złotych": "PLN", "€": "EUR", "$": "USD", "£": "GBP"}
ODSTEP_GRUPY = 40
OKNO_OKRESU = 60
OKNO_CYTATU = 40


def liczba(tekst, k=""):
    """Kwota z zapisu z separatorami tysięcy i częścią dziesiętną; „k” mnoży przez 1000."""
    t = tekst.replace(" ", " ").strip()
    if m := _TYSIACE.fullmatch(t):
        wart = float(re.sub(r"\D", "", m[1]) + (f".{m[2]}" if m[2] else ""))
    else:
        wart = float(t.replace(" ", "").replace(",", "."))
    return wart * (1000 if k else 1)


def _okolica(tekst, a, b, okno):
    return tekst[max(0, a - okno):min(len(tekst), b + okno)]


def okres(fragment):
    """HOUR, DAY, MONTH, YEAR albo None."""
    return next((nazwa for nazwa, wz in OKRESY if re.search(wz, fragment, re.I)), None)


def _slowa(rekord, slowa):
    """Słowa kwot niebędących pensją: podane albo z panelu (z nadpisaniem dla źródła oferty)."""
    if slowa is None:
        from odsiew.skrypt_pensja import ustawienia

        slowa = ustawienia(rekord)[0]["slowa_nie_o_placy"]
    return list(slowa)


def widelki_z_tekstu(tekst, slowa=None):
    """Grupy kwot z walutą: [{od, do, waluta, okres, cytat}]."""
    obce = _wzorzec(tuple(_slowa({}, slowa)))
    if m := RX_REKOMENDACJE.search(tekst):
        tekst = tekst[:m.start()]
    trafienia = []
    for m in KWOTA.finditer(tekst):
        symbol = m.group(1) or m.group(6) or ""
        wart = liczba(m.group(2) or m.group(4), m.group(3) or m.group(5))
        trafienia.append((m.start(), m.end(), wart, NA_WALUTE.get(symbol.lower(), symbol.upper())))
    grupy = []
    for t in trafienia:
        if grupy and t[0] - grupy[-1][-1][1] <= ODSTEP_GRUPY:
            grupy[-1].append(t)
        else:
            grupy.append([t])
    wynik = []
    for g in grupy:
        a, b = g[0][0], g[-1][1]
        otoczenie = _okolica(tekst, a, b, OKNO_OKRESU)
        if obce and obce.search(otoczenie):
            continue
        wynik.append({"od": min(x[2] for x in g), "do": max(x[2] for x in g), "waluta": g[0][3],
                      "okres": okres(otoczenie), "cytat": " ".join(_okolica(tekst, a, b, OKNO_CYTATU).split())})
    return wynik


def _liczba_czysta(wartosc: float):
    return int(wartosc) if wartosc.is_integer() else wartosc


def sparsuj_widelki(tekst):
    """(od, do, waluta, okres) z krótkiego napisu widełek portalu albo None, gdy brak kwoty z walutą."""
    t = str(tekst or "").replace("\xa0", " ").strip()
    if not t:
        return None
    kwoty = list(KWOTA.finditer(t))
    if not kwoty:
        return None
    pierwsza = kwoty[0]
    symbol = pierwsza.group(1) or pierwsza.group(6) or ""
    waluta = NA_WALUTE.get(symbol.lower(), symbol.upper())
    okr = okres(t) or ""
    wartosci = [liczba(m.group(2) or m.group(4), m.group(3) or m.group(5)) for m in kwoty]
    zakresy = [(m.start(), m.end()) for m in kwoty]
    # W zapisach typu „18 400–25 400 zł/mies.” albo „od 1000 do 1200 PLN” pierwsza kwota stoi przed pierwszą walutą.
    for m in _LICZBA_RE.finditer(t):
        if any(not (m.end() <= a or m.start() >= b) for a, b in zakresy):
            continue
        przed_pierwsza = m.end() <= pierwsza.start() and pierwsza.start() - m.end() <= 15
        po_myslniku = m.start() >= kwoty[-1].end() and bool(re.fullmatch(r"\s*[-–—]\s*", t[kwoty[-1].end():m.start()]))
        if przed_pierwsza or po_myslniku:
            wartosci.append(liczba(m.group(1), m.group(2) or ""))
    od_v = _liczba_czysta(min(wartosci))
    do_v = _liczba_czysta(max(wartosci)) if len(wartosci) > 1 else ""
    return od_v, do_v, waluta, okr


def _kwota(wartosc):
    try:
        return float(wartosc)
    except (TypeError, ValueError):
        return None


def _norm_okres(wartosc):
    okr = str(wartosc or "").strip().upper()
    if okr in ("HOUR", "DAY", "MONTH", "YEAR"):
        return okr
    return okres(f"/{okr}") or okr if okr else ""


def _ze_strony(r, slowa):
    od, do = r.get("widelki_od"), r.get("widelki_do")
    waluta, okr = str(r.get("waluta") or "").upper(), _norm_okres(r.get("okres_stawki"))
    if isinstance(od, (int, float)) and waluta and okr:
        return [{"od": float(od), "do": float(do or od), "waluta": waluta, "okres": okr,
                 "cytat": f"{od}–{do or od} {waluta}/{okr}"}], "pola portalu"
    z_pola = widelki_z_tekstu(f"{od} {do or ''}", slowa) if od and not isinstance(od, (int, float)) else []
    z_opisu = widelki_z_tekstu(r.get("opis") or "", slowa)
    if z_pola and (any(g["okres"] for g in z_pola) or not any(g["okres"] for g in z_opisu)):
        return z_pola, "pole portalu (tekst)"
    if z_opisu:
        return z_opisu, "opis"
    dolna, gorna = _kwota(od), _kwota(do or od)
    if od and dolna is not None and gorna is not None:
        return [{"od": dolna, "do": gorna, "waluta": waluta, "okres": okr or None,
                 "cytat": f"{od}–{do or od} {waluta} {okr}".strip()}], "pola portalu"
    return [], ""


def z_listy(r):
    """Grupy widełek z pola `pensja_z_listy` (pensja podana na liście ofert), z kwotą i walutą."""
    wynik = []
    for g in r.get("pensja_z_listy") or ():
        dolna, gorna = _kwota(g.get("od")), _kwota(g.get("do"))
        dolna, gorna = (dolna if dolna is not None else gorna), (gorna if gorna is not None else dolna)
        if dolna is None or not g.get("waluta"):
            continue
        wynik.append({"od": dolna, "do": gorna, "waluta": str(g["waluta"]).upper(),
                      "okres": _norm_okres(g.get("okres")) or None, "cytat": f"lista ofert: {g.get('tekst') or ''}".strip()})
    return wynik


def widelki(r, slowa=None):
    """(lista grup widełek, skąd): pola portalu z liczbami, tekst w polu portalu albo zdania opisu, oraz pensja
    z listy ofert (`pensja_z_listy`), gdy różni się od widełek strony; obie wersje zostają."""
    slowa = _slowa(r, slowa)
    grupy, skad = _ze_strony(r, slowa)
    znane, dodane = {(g["od"], g["do"], g["waluta"], g["okres"]) for g in grupy}, []
    for g in z_listy(r):
        if (klucz := (g["od"], g["do"], g["waluta"], g["okres"])) not in znane:
            znane.add(klucz)
            dodane.append(g)
    if dodane:
        skad = f"{skad} i lista ofert" if skad else "lista ofert"
    return grupy + dodane, skad


def przeliczenie(waluta):
    """Parametry `miesiecznie` z pól `stawka.*` (godziny, dni, kursy) i waluty progu z Profilu."""
    stawka = ust.DANE.get("stawka") or {}
    return {
        "waluta": str(waluta or "PLN").upper(),
        "godzin_w_miesiacu": stawka.get("godziny_miesiaca", GODZINY_MIESIACA),
        "dni_w_miesiacu": stawka.get("dni_miesiaca", DNI_MIESIACA),
        "kursy_pln": kursy(stawka),
    }


def miesiecznie(g, p):
    """Górny koniec widełek w walucie progu na miesiąc albo None (brak okresu albo kursu)."""
    mnoznik = {"HOUR": p["godzin_w_miesiacu"], "DAY": p["dni_w_miesiacu"], "MONTH": 1, "YEAR": 1 / 12}.get(g["okres"])
    kurs = {"PLN": 1.0, **{str(k).upper(): float(v) for k, v in p["kursy_pln"].items()}}
    waluta = str(p["waluta"]).upper()
    if mnoznik is None or g["waluta"] not in kurs or waluta not in kurs:
        return None
    return g["do"] * mnoznik * kurs[g["waluta"]] / kurs[waluta]
