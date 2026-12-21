"""Pytania rozmowy „Czego szukasz”: kolejność, treść, przyciski z opcji schematu ustawień i odczyt odpowiedzi.

Przyciski to skróty, nie zamknięta lista: zamiast kliknięcia zawsze można napisać odpowiedź w polu rozmowy
(`start_rozmowa_model.zrozum` przekłada ją na te same wartości, a `normalizuj` je sprawdza). Opcje trybu pracy, umowy,
waluty i rozliczenia pochodzą z kluczy `preferencje.*` schematu, więc przycisk nie ustawi niczego, czego panel nie zna.
Pytania, na które CV albo wcześniejsza odpowiedź już odpowiada (wartość jest w `odpowiedzi`), są pomijane.
"""

from __future__ import annotations

import re

from automat import ustawienia_klucze as uk

POZIOMY = (
    ("mlodszy", "Młodszy specjalista"),
    ("specjalista", "Specjalista"),
    ("starszy", "Starszy specjalista"),
    ("kierownik", "Kierownik"),
    ("dyrektor", "Dyrektor"),
)
DOJAZDY = ((20, "Do 20 km"), (50, "Do 50 km"), (100, "Do 100 km"))  # progi zatwierdzone na makiecie 18.12
KOLEJKA = ("obszary", "@cv", "poziom", "tryb", "miasto", "dojazd", "stawka", "waluta", "umowa", "zagranica")
WSTEP = "Zadam Ci kilka pytań i ustawię, gdzie i jak szukać ofert."
PISZ_OBSZAR, PISZ_MIASTO, PISZ_DOJAZD = "Coś innego, napiszę", "Inne miasto, napiszę", "Wpiszę sam"
# Liczba w pisanej odpowiedzi: tysiące grupowane spacją albo kropką („9 000”, „9.000”), część po przecinku albo kropce
# („4500,50”, „35.5”) osobno. Część dziesiętna różna od zera nie jest zaokrąglana ani sklejana z tysiącami: asystent dopytuje.
RX_LICZBA = re.compile(r"^\s*(\d{1,3}(?:[ .]\d{3})+|\d+)(?:[.,](\d+))?\s*$")
RX_KWOTA = re.compile(r"\d[\d .,]*\d|\d")
RX_PRZECINEK = re.compile(r",(?!\d)|(?<!\d),")  # przecinek między słowami (nie w liczbie) jest zwykłym odstępem
# Słowa pisanej odpowiedzi o stawce i dojeździe, które kod czyta sam (reszta idzie do modelu): waluta, rozliczenie, „km”.
SLOWA_KWOTY = {"zł": ("waluta", "PLN"), "zl": ("waluta", "PLN"), "pln": ("waluta", "PLN"), "eur": ("waluta", "EUR"),
               "euro": ("waluta", "EUR"), "€": ("waluta", "EUR"), "usd": ("waluta", "USD"), "$": ("waluta", "USD"),
               "brutto": ("rozliczenie", "brutto"), "netto": ("rozliczenie", "netto"), "km": ("km", "")}


def opcje_klucza(nazwa: str) -> tuple:
    """Opcje (wartość, etykieta) klucza schematu, np. `preferencje.forma_umowy`."""
    return tuple(uk.po_nazwie()[nazwa].opcje)


def kolejka(cv: dict) -> list[str]:
    """Pytania w kolejności: rodzaj pracy, pytania z CV (`cv_<n>`), szczebel, tryb, miasto, dojazd, stawka, umowa, zagranica."""
    wynik = []
    for slot in KOLEJKA:
        if slot == "@cv":
            wynik += [f"cv_{i}" for i, _ in enumerate((cv or {}).get("pytania") or [])]
        else:
            wynik.append(slot)
    return wynik


def potrzebne(slot: str, odp: dict) -> bool:
    """Czy pytanie trzeba zadać: brak odpowiedzi i pytanie ma sens przy wcześniejszych odpowiedziach.

    Pytanie o walutę i rozliczenie jest potrzebne, dopóki przy niezerowej stawce brakuje choć jednego z nich.
    """
    if slot == "waluta":
        return bool(odp.get("stawka")) and not {"waluta", "rozliczenie"} <= set(odp)
    if slot in odp:
        return False
    tryb = odp.get("tryb") or []
    if slot == "miasto":
        return bool({"hybrydowa", "stacjonarna"} & set(tryb))
    if slot == "dojazd":
        return bool(odp.get("miasto"))
    if slot == "zagranica":
        return "zdalna" in tryb
    return True


PISZ = "@pisz"  # wartość przycisku, który nie wysyła odpowiedzi, tylko przenosi do pola pisania


def _wiersz(pole: str, opcje, wiele: bool = False, pisz: str = "", dodatkowe=()) -> dict:
    """Wiersz przycisków: `opcje` [(wartość, etykieta)], `pisz` dokleja przycisk „napiszę”, `dodatkowe` to przyciski
    wysyłające od razu obok pól wielokrotnego wyboru (np. „Każda” umowa)."""
    opcje = [[e, str(w)] for w, e in opcje] + ([[pisz, PISZ]] if pisz else [])
    return {"pole": pole, "wiele": wiele, "opcje": opcje, "dodatkowe": [[e, str(w)] for w, e in dodatkowe]}


def _miejsce(tryb: list) -> str:
    rodzaje = [n for t, n in (("hybrydowa", "hybrydowej"), ("stacjonarna", "stacjonarnej")) if t in tryb]
    return " albo ".join(rodzaje)


def pytanie(slot: str, r: dict) -> tuple[str, dict]:
    """(treść pytania, opis przycisków) dla `slot`; treść bez powitania (dokleja je `start_rozmowa`)."""
    odp, cv = r["odpowiedzi"], r.get("cv") or {}
    if slot == "obszary":
        opcje = [(o, o) for o in cv.get("obszary") or []]
        return "W czym szukasz pracy? Możesz wybrać kilka.", {"slot": slot, "wiersze": [_wiersz(slot, opcje, True, PISZ_OBSZAR)]}
    if slot.startswith("cv_"):
        p = cv["pytania"][int(slot[3:])]
        opcje = (("tak", p.get("tak") or "Tak"), ("nie", p.get("nie") or "Nie"))
        return p["pytanie"], {"slot": slot, "wiersze": [_wiersz(slot, opcje)]}
    if slot == "poziom":
        return "Na jakim poziomie? Możesz wybrać kilka.", {"slot": slot, "wiersze": [_wiersz(slot, POZIOMY, True)]}
    if slot == "tryb":
        return "Jak chcesz pracować? Możesz wybrać kilka.", {
            "slot": slot, "wiersze": [_wiersz(slot, opcje_klucza("preferencje.tryb_pracy"), True)]}
    if slot == "miasto":
        z_cv = (cv.get("miasto") or {}).get("nazwa") or ""
        opcje = [(z_cv, z_cv)] if z_cv else []
        return f"Z jakiego miasta dojeżdżasz do pracy {_miejsce(odp.get('tryb') or [])}?", {
            "slot": slot, "wiersze": [_wiersz(slot, opcje, pisz=PISZ_MIASTO)]}
    if slot == "dojazd":
        miasto = odp["miasto"]
        opcje = [(0, f"Tylko {miasto}"), *DOJAZDY]
        return f"Jak daleko od {odp.get('miasto_dopelniacz') or miasto} możesz dojeżdżać?", {
            "slot": slot, "wiersze": [_wiersz(slot, opcje, pisz=PISZ_DOJAZD)]}
    if slot == "stawka":
        return "Ile chcesz zarabiać co najmniej na miesiąc? Wpisz kwotę.", {
            "slot": slot, "wiersze": [_wiersz(slot, ((0, "Bez progu"),))]}
    if slot == "waluta":
        wiersze = [_wiersz(p, o) for p, o in (("waluta", opcje_klucza("preferencje.waluta_stawki")),
                   ("rozliczenie", tuple(reversed(opcje_klucza("preferencje.rozliczenie_stawki"))))) if p not in odp]
        if "waluta" not in odp:
            tekst = f"{odp['stawka']} w jakiej walucie" + (" i jak liczone?" if "rozliczenie" not in odp else "?")
        else:
            tekst = f"{odp['stawka']} {odp['waluta']} brutto czy netto?"
        return tekst, {"slot": slot, "wybor": {}, "wiersze": wiersze}
    if slot == "umowa":
        opcje = sorted(opcje_klucza("preferencje.forma_umowy"), key=lambda o: ("UoP", "B2B", "UZ").index(o[0]))
        return "Jaka umowa wchodzi w grę? Możesz wybrać kilka.", {
            "slot": slot, "wiersze": [_wiersz(slot, opcje, True, dodatkowe=(("", "Każda"),))]}
    if slot == "zagranica":
        return ("Szukać też w zagranicznych firmach, które zatrudniają zdalnie z Polski? Wtedy CV i list będą po angielsku.",
                {"slot": slot, "wiersze": [_wiersz(slot, (("tak", "Tak"), ("nie", "Nie, tylko polskie")))]})
    raise KeyError(slot)


def _liczba(tekst) -> int | None:
    if isinstance(tekst, bool):
        return None
    if isinstance(tekst, float) and not tekst.is_integer():
        return None  # liczba z częścią dziesiętną od modelu: nie zaokrąglam po cichu
    if isinstance(tekst, (int, float)):
        return int(tekst) if tekst >= 0 else None
    m = RX_LICZBA.match(str(tekst or ""))
    if not m or (m.group(2) and m.group(2).strip("0")):
        return None  # część dziesiętna różna od zera: nie zgaduję, asystent dopytuje
    return int(re.sub(r"[\s.]", "", m.group(1)))


def ulamek(tekst: str) -> str:
    """Pierwsza liczba z niezerową częścią po przecinku albo kropce („4500,50”, „35,5”); pusty napis, gdy jej nie ma.

    Program zapisuje stawkę i dojazd w pełnych liczbach, więc taką odpowiedź doprecyzowuje osoba, a nie kod.
    """
    for m in RX_KWOTA.finditer(str(tekst or "")):
        if (lm := RX_LICZBA.match(m.group())) and lm.group(2) and lm.group(2).strip("0"):
            return m.group()
    return ""


def dopytaj_ulamek(slot: str, liczba: str) -> str:
    """Pytanie doprecyzowujące liczbę z częścią dziesiętną zamiast zgadywania."""
    co = "dojazd w pełnych kilometrach" if slot == "dojazd" else "kwotę w pełnych jednostkach, bez groszy"
    return f"Nie jestem pewien, jaką liczbę ustawić z „{liczba}”. Program zapisuje {co}: napisz ją jeszcze raz, np. „9 000”."


def z_tekstu(slot: str, tekst: str, r: dict) -> dict | None:
    """Sprawdzone wartości z pisanej odpowiedzi na pytanie o stawkę, walutę albo dojazd („3000 EUR netto”, „35 km”).

    Czyta liczbę, walutę i brutto/netto, każdą przez `normalizuj`; None, gdy tekst ma inne słowa, wartość spoza zakresu
    albo brakuje tego, o co pytanie pyta (wtedy odpowiedź przekłada model albo asystent dopytuje).
    """
    t = RX_PRZECINEK.sub(" ", tekst.lower())
    wynik: dict = {}
    if m := RX_KWOTA.search(t):
        wynik["dojazd" if slot == "dojazd" else "stawka"] = m.group()
        t = f"{t[:m.start()]} {t[m.end():]}"
    for slowo in re.sub(r"([€$])", r" \1 ", t).split():
        pole, wartosc = SLOWA_KWOTY.get(slowo.strip("."), ("", ""))
        if not pole or (pole == "km") != (slot == "dojazd") or pole in wynik:
            return None
        if pole != "km":
            wynik[pole] = wartosc
    wymagane = {"stawka": ("stawka",), "dojazd": ("dojazd",), "waluta": ("waluta", "rozliczenie")}.get(slot, ())
    if not any(p in wynik for p in wymagane):
        return None
    try:
        return {p: normalizuj(p, w, r) for p, w in wynik.items()}
    except ValueError:
        return None


def normalizuj(slot: str, wartosc, r: dict):
    """Wartość odpowiedzi sprawdzona względem opcji (z przycisku albo z modelu); ValueError, gdy nie pasuje."""
    dozwolone = {
        "poziom": [w for w, _ in POZIOMY],
        "tryb": [w for w, _ in opcje_klucza("preferencje.tryb_pracy")],
        "umowa": [w for w, _ in opcje_klucza("preferencje.forma_umowy")],
        "waluta": [w for w, _ in opcje_klucza("preferencje.waluta_stawki")],
        "rozliczenie": [w for w, _ in opcje_klucza("preferencje.rozliczenie_stawki")],
    }
    if slot in ("poziom", "tryb", "umowa"):
        lista = wartosc if isinstance(wartosc, list) else [wartosc]
        if not all(x in dozwolone[slot] for x in lista) or (slot != "umowa" and not lista):
            raise ValueError(slot)
        return [x for x in dozwolone[slot] if x in lista]
    if slot in ("waluta", "rozliczenie"):
        if wartosc not in dozwolone[slot]:
            raise ValueError(slot)
        return wartosc
    if slot in ("dojazd", "stawka"):
        n = _liczba(wartosc)
        if n is None or n > (10000 if slot == "dojazd" else 10_000_000):
            raise ValueError(slot)
        return n
    if slot == "zagranica" or slot.startswith("cv_"):
        if wartosc not in ("tak", "nie"):
            raise ValueError(slot)
        return wartosc
    if slot in ("miasto", "miasto_dopelniacz"):
        t = " ".join(str(wartosc or "").split())
        if not t or len(t) > 100:
            raise ValueError(slot)
        return t
    if slot == "obszary":
        lista = [" ".join(str(x).split()) for x in (wartosc if isinstance(wartosc, list) else [wartosc])]
        if not [x for x in lista if x]:
            raise ValueError(slot)
        return [x for x in lista if x][:10]
    raise ValueError(slot)


def etykieta(pyt: dict, pole: str, wartosc: str) -> str:
    for w in pyt["wiersze"]:
        if w["pole"] == pole:
            for e, v in [*w["opcje"], *w["dodatkowe"]]:
                if v == wartosc:
                    return e
    return wartosc


def z_przyciskow(pyt: dict, pola: dict) -> tuple[dict, list[str]] | None:
    """({slot: wartość}, etykiety wybranych) z kliknięcia; None, gdy pytanie czeka na drugi wiersz (waluta i rozliczenie).

    `pola`: `odp` = „pole=wartość” jednego przycisku albo „gotowe”, `wyb.<pole>` = zaznaczone pola wielokrotnego wyboru.
    ValueError, gdy kliknięcie nie pasuje do pytania.
    """
    odp = (pola.get("odp") or [""])[-1]
    slot = pyt["slot"]
    if odp == "gotowe":
        w = pyt["wiersze"][0]
        wybrane = [x for x in pola.get(f"wyb.{w['pole']}") or [] if x != PISZ and x in {v for _, v in w["opcje"]}]
        if not wybrane:
            raise ValueError("pusty wybór")
        return {slot: wybrane}, [etykieta(pyt, w["pole"], x) for x in wybrane]
    pole, _, wartosc = odp.partition("=")
    if wartosc == PISZ or pole not in {w["pole"] for w in pyt["wiersze"]} or wartosc not in {
        v for w in pyt["wiersze"] if w["pole"] == pole for _, v in [*w["opcje"], *w["dodatkowe"]]
    }:
        raise ValueError("przycisk spoza pytania")
    if slot == "waluta":
        pyt["wybor"][pole] = wartosc
        if len(pyt["wybor"]) < len(pyt["wiersze"]):
            return None
        wynik = {w["pole"]: pyt["wybor"][w["pole"]] for w in pyt["wiersze"]}
        etyk = [etykieta(pyt, p, v) for p, v in wynik.items()]
        return wynik, [etyk[0], *(e.lower() for e in etyk[1:])]
    if slot in ("umowa",) and wartosc == "":
        return {slot: []}, [etykieta(pyt, pole, wartosc)]
    return {slot: [wartosc] if slot in ("poziom", "tryb", "obszary", "umowa") else wartosc}, [etykieta(pyt, pole, wartosc)]
