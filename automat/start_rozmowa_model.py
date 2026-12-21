"""Model w rozmowie „Czego szukasz”: otwarcie ze streszczeniem CV, odczyt odpowiedzi pisanej, frazy i zmiany propozycji.

Każde wywołanie idzie w wątku w tle (`uruchom`), a panel pokazuje w tym czasie „Asystent pisze…” i odświeża rozmowę
fragmentem. Model dostaje wyłącznie CV z bazy faktów, odpowiedzi z rozmowy i słownik portali (jak szuka portal, język,
nazwy podziałów i stanowisk bez liczb ofert): to etap instalacji, więc nie odpytuje portali. Odpowiedź modelu jest
sprawdzana kodem (`propozycja`, `start_rozmowa_pytania.normalizuj`) zanim cokolwiek trafi do rozmowy.
"""

from __future__ import annotations

import json
import re
import threading

from automat import baza_akcje as ba
from automat import baza_cv as bcv
from automat import baza_model as bm
from automat import baza_rozmowa_akcje as bra
from automat import obca_tresc as obca
from automat import slownik_portali as sp
from automat import slownik_portali_cykl as spc
from automat import slownik_portali_widok as spw
from automat import start_rozmowa_stan as rs
from automat import ustawienia_klucze_szukanie as uks
from automat import ustawienia_schemat as us
from automat.brama import BladOdpowiedzi
from model_prompt import opakuj_stale

ETAP = "baza_pytania"  # ten sam model co pytania o doświadczenie: krótkie zadania przy instalacji
KROK = "kreator_szukanie"
W_TLE = True  # testy wołają synchronicznie
BLAD = "Asystent nie odpowiedział ({}). Kliknij „Spróbuj jeszcze raz”."
_TRWA: set = set()
PODZIALOW, STANOWISK = 15, 10


class BladAsystenta(Exception):
    """Model nie odpowiedział albo odpowiedział nie w umówionym kształcie."""


def trwa(kon) -> bool:
    """Czy w tym procesie biegnie wątek modelu tej rozmowy (po restarcie panelu „pisze” bez wątku to urwana praca)."""
    return str(kon.katalog) in _TRWA


def uruchom(kon, zadanie: dict, praca, zastosuj) -> bool:
    """Woła `praca(kon)` w tle, a wynik przekazuje `zastosuj(r, wynik)` pod zamkiem rozmowy; False, gdy coś już trwa.

    `zastosuj` może zwrócić następną pracę (funkcję bez argumentów, np. ułożenie fraz po ostatniej pisanej odpowiedzi):
    rusza ona dopiero po zapisaniu rozmowy i zakończeniu tego zadania, więc nie trafia na „asystent jeszcze pisze”.
    """
    with rs.zmien(kon) as r:
        if r["pisze"] and trwa(kon):
            return False
        r.update(pisze=zadanie["nazwa"], blad="", zadanie=zadanie)
    _TRWA.add(str(kon.katalog))

    def bieg():
        try:
            wynik, blad = praca(kon), ""
        except Exception as e:  # noqa: BLE001 — każdy kłopot modelu kończy się komunikatem z ponowieniem, nie urwaną rozmową
            wynik, blad = None, BLAD.format(str(e)[:160] or type(e).__name__)
        nastepna = None
        try:
            with rs.zmien(kon) as r:
                r["pisze"] = ""
                if blad:
                    r["blad"] = blad
                else:
                    nastepna = zastosuj(r, wynik)
                    r.pop("zadanie", None)
        finally:
            _TRWA.discard(str(kon.katalog))
        if callable(nastepna):
            nastepna()

    if W_TLE:
        threading.Thread(target=bieg, daemon=True, name="kreator-rozmowa").start()
    else:
        bieg()
    return True


def _zapytaj(kon, prompt: str, tresc: str) -> dict:
    try:
        brama, model, wysilek = bra.brama_etapu(kon, ETAP)
    except bra.Odmowa as e:
        raise BladAsystenta(str(e)) from e
    try:
        dane, _ = bm.wywolaj(brama, KROK, prompt, tresc, model, None, wysilek)
    except (brama.BladModelu, BladOdpowiedzi) as e:
        raise BladAsystenta(str(e)) from e
    return dane


def cv(kon) -> str:
    """CV złożone z bazy faktów (zna je z kroku „Twoje CV”)."""
    try:
        return bcv.zloz_tekst(ba.dane_kandydata(kon), czas="-")
    except Exception:  # noqa: BLE001 — pusta albo uszkodzona baza to puste CV, nie błąd kroku
        return ""


def slownik(kon) -> str:
    """Słownik portali dla modelu: klucz, nazwa, jak szuka, język, opis, nazwy podziałów i stanowisk (bez liczb)."""
    z_bazy = {p["portal"]: p for p in sp.odczyt_z_pliku(sp.plik_slownika(kon.dane), stanowisk=STANOWISK)["portale"]}
    wiersze = []
    for portal, o in spc.opisy().items():
        b = z_bazy.get(portal) or {}
        podzialy = [d["nazwa"] for d in sorted(b.get("podzialy") or [], key=lambda d: -d["liczba_ofert"])][:PODZIALOW]
        wiersze.append({
            "portal": portal, "nazwa": uks.NAZWY_PORTALI.get(portal, portal),
            "jak_szuka": spw.SPOSOBY.get(o.get("sposob") or "", o.get("sposob") or ""), "jezyk": o.get("jezyk") or "",
            "opis": o.get("opis") or "", "podzialy": podzialy, "stanowiska": [s["nazwa"] for s in b.get("stanowiska") or []],
        })
    return json.dumps(wiersze, ensure_ascii=False, indent=1)


def _blok(nazwa: str, tekst: str, stale: bool = True) -> str:
    return f"<{nazwa}>\n{(opakuj_stale if stale else obca.opakuj)(tekst, nazwa)}\n</{nazwa}>\n"


def otwarcie(kon, imie: str) -> dict:
    d = _zapytaj(kon, "kreator-otwarcie.md", _blok("imie", imie or "(brak)") + _blok("baza", cv(kon) or "(pusta)"))
    if not isinstance(d.get("powitanie"), str) or not d["powitanie"].strip():
        raise BladAsystenta("brak streszczenia CV")
    miasto = d.get("miasto") if isinstance(d.get("miasto"), dict) and d["miasto"].get("nazwa") else None
    pytania = []
    for p in (d.get("pytania") or [])[:2]:
        if isinstance(p, dict) and str(p.get("pytanie") or "").strip():
            pytania.append({k: _lista(p.get(k)) if k in ("tytul", "firmy") else str(p.get(k) or "").strip()
                            for k in ("pytanie", "tak", "nie", "opis_odrzucenia", "tytul", "firmy")})
    return {"powitanie": d["powitanie"].strip(), "obszary": _lista(d.get("obszary"))[:4], "miasto": miasto,
            "pytania": pytania, "znane": d.get("znane") if isinstance(d.get("znane"), dict) else {}}


def zrozum(kon, r: dict, pytanie: str, przyciski: list[str], tekst: str) -> dict:
    tresc = (_blok("pytanie", pytanie) + _blok("przyciski", ", ".join(przyciski) or "(brak)")
             + _blok("odpowiedzi", json.dumps(r["odpowiedzi"], ensure_ascii=False)) + _blok("tekst", tekst, stale=False))
    d = _zapytaj(kon, "kreator-odpowiedz.md", tresc)
    return {"ustawienia": d.get("ustawienia") if isinstance(d.get("ustawienia"), dict) else {},
            "zdanie": str(d.get("zdanie") or "").strip(), "dopytaj": str(d.get("dopytaj") or "").strip()}


def odrzucone(r: dict) -> list[str]:
    """Opisy tego, co osoba odrzuciła w pytaniach z CV (np. „oferty biur rachunkowych”); same `cv_0: nie` model by nie zrozumiał."""
    pytania = (r.get("cv") or {}).get("pytania") or []
    return [str(p.get("opis_odrzucenia") or p.get("pytanie") or "") for i, p in enumerate(pytania)
            if r["odpowiedzi"].get(f"cv_{i}") == "nie"]


def _wspolne(kon, r: dict) -> str:
    return (_blok("baza", cv(kon) or "(pusta)") + _blok("odpowiedzi", json.dumps(r["odpowiedzi"], ensure_ascii=False))
            + _blok("odrzuca", json.dumps(odrzucone(r), ensure_ascii=False)) + _blok("slownik", slownik(kon)))


def _wybor(r: dict) -> tuple[str, set]:
    """(blok <portale> z ręcznym wyborem portali po „Zmień portale”, wyłączone portale); bez wyboru pusty blok."""
    if not isinstance(wybor := (r.get("propozycja") or {}).get("portale"), dict):
        return "", set()
    wylaczone = {n for n, tak in wybor.items() if not tak}
    return _blok("portale", json.dumps({"wlaczone": [n for n, tak in wybor.items() if tak],
                                        "wylaczone": sorted(wylaczone)}, ensure_ascii=False)), wylaczone


def frazy(kon, r: dict) -> dict:
    """Frazy z CV, odpowiedzi i słownika; po „Zmień portale” model dostaje też wybór portali tej osoby (<portale>)."""
    blok, wylaczone = _wybor(r)
    return propozycja(_zapytaj(kon, "kreator-frazy.md", _wspolne(kon, r) + blok), wylaczone)


def zmiana(kon, r: dict, tekst: str) -> dict:
    """Zmiana propozycji z prośby; `wlacz` to portale włączane wprost, także wyłączone wcześniej w „Zmień portale”.

    `wylacz` to wszystkie portale z `pomijam` modelu, także LinkedIn, którego propozycja nie pomija: prośbę, której nie
    da się ustawić, asystent odsyła do „Zmień portale”. Zdania od modelu nie ma: wiadomość składa kod z różnicy stanu.
    """
    blok, wylaczone = _wybor(r)
    tresc = (_wspolne(kon, r) + _blok("propozycja", json.dumps(r.get("propozycja") or {}, ensure_ascii=False)) + blok
             + _blok("prosba", tekst, stale=False))
    d = _zapytaj(kon, "kreator-zmiana.md", tresc)
    sprz = str(d.get("sprzecznosc") or "").strip()
    if re.search(r"\d", sprz):  # bez liczb ofert: zdanie z liczbą zastępuję ogólnym
        sprz = "To nie pasuje do Twojego CV albo wcześniejszych odpowiedzi. Dodać mimo to?"
    wlacz = [n for n in _lista(d.get("wlacz")) if n in uks.NAZWY_PORTALI]
    pomijam = (d.get("propozycja") or {}).get("pomijam") if isinstance(d.get("propozycja"), dict) else []
    wylacz = [x["portal"] for x in pomijam or [] if isinstance(x, dict) and x.get("portal") in uks.NAZWY_PORTALI]
    return {"propozycja": propozycja(d.get("propozycja") or {}, wylaczone - set(wlacz)),
            "sprzecznosc": sprz, "dopytaj": str(d.get("dopytaj") or "").strip(), "wlacz": wlacz, "wylacz": wylacz,
            "zagranica": d.get("zagranica") if d.get("zagranica") in ("tak", "nie") else ""}


def _lista(x, dl: int = 80) -> list[str]:
    if not isinstance(x, list):
        return []
    return list(dict.fromkeys(" ".join(str(s).split())[:dl] for s in x if str(s).strip()))


def _nazwa_grupy(nazwa: str, i: int) -> str:
    n = re.sub(r"[^a-z0-9_-]+", "_", str(nazwa or "").lower().translate(str.maketrans("ąćęłńóśźż", "acelnoszz"))).strip("_")[:30]
    return n if us.RX_GRUPA.match(n or "") else f"grupa{i + 1}"


def propozycja(d: dict, wylaczone=()) -> dict:
    """Propozycja z modelu sprawdzona kodem: listy napisów, nazwy grup jak w ustawieniach, znane portale."""
    if not isinstance(d, dict):
        raise BladAsystenta("propozycja nie jest obiektem")
    grupy, nazwy = [], set()
    for i, g in enumerate(d.get("linkedin") or []):
        if isinstance(g, dict) and (st := _lista(g.get("stanowiska"))[:30]):
            n = _nazwa_grupy(g.get("grupa"), i)
            n = n if n not in nazwy else f"{n[:27]}_{i + 1}"
            nazwy.add(n)
            grupy.append({"grupa": n, "stanowiska": st})
    pomijam = [
        {"portal": x["portal"], "powod": " ".join(str(x.get("powod") or "nie pasuje do Twojego CV").split()).rstrip(".")}
        for x in d.get("pomijam") or []
        if isinstance(x, dict) and x.get("portal") in uks.NAZWY_PORTALI and x["portal"] not in ("linkedin",)
    ]
    wynik = {"linkedin": grupy[:5], "pracuj": _lista(d.get("pracuj"))[:20], "zagraniczne": _lista(d.get("zagraniczne"))[:20],
             "rdzen": _lista(d.get("rdzen"))[:30], "pomijam": pomijam}
    if not grupy or not (wynik["pracuj"] or "pracuj" in wylaczone or any(x["portal"] == "pracuj" for x in pomijam)):
        raise BladAsystenta("propozycja bez fraz dla LinkedIna albo Pracuj.pl")
    return wynik
