"""Paczki pytań rozmowy uzupełniającej: 1-4 kodem z braków w bazie faktów, 5 modelem pod szukane stanowiska.

Paczka 1: daty roli (nagłówek roli bez roku) i zakres roli (najwyżej jedna linia poza stanowiskiem).
Paczka 2: liczba z roli (żadna linia roli nie ma cyfry). Paczka 3: granice-wybory, paczka 4: deklaracje
ogólne (obie z `baza_granice`, tylko kategorie, których baza nie pokrywa). Paczka 5: model proponuje
pytania o narzędzia i skalę dla stanowisk z kreatora (etap `baza_pytania`, prompt `prompty/baza-pytania.md`).
Pytanie: {paczka, rodzaj, typ, tresc, opcje, kontekst}; numer `id` i stan nadaje `baza_rozmowa`.
"""

from __future__ import annotations

import re

from automat import baza_czytaj as bc
from automat import baza_granice_pytania as bgp
from automat import baza_model as bm
from automat import baza_propozycja as bp
from automat import obca_tresc as obca
from automat import teczka
from model_prompt import opakuj_stale, prefiks

ETAP = "baza_pytania"
PROMPT = "baza-pytania.md"
RX_ROK = re.compile(r"\d{4}")
RX_CYFRA = re.compile(r"\d")
NA_STANOWISKO = 5
ZAKAZANE = (".md", "uzupełnij", "luk", "baza", "plik")
MAKS_ZNAKOW = 300


def role(dane) -> list[dict]:
    """Role z pliku doświadczenia: [{sekcja, firma, daty, stanowisko, zakres: [treści], wpisy}] w kolejności pliku."""
    sciezka = bc.katalog_bazy(dane) / bp.DOSWIADCZENIE
    if not sciezka.is_file():
        return []
    plik = bc.czytaj_plik(sciezka, bp.DOSWIADCZENIE)
    wynik = []
    for linia in plik["linie"]:
        if linia.startswith("## "):
            sekcja = linia[3:].strip()
            firma, _, daty = sekcja.partition(" · ")
            wynik.append(
                {
                    "sekcja": sekcja,
                    "firma": firma.strip(),
                    "daty": daty.strip(),
                    "wpisy": [],
                }
            )
    for w in plik["wpisy"]:
        rola = next((r for r in wynik if r["sekcja"] == w["sekcja"]), None)
        if rola is not None:
            rola["wpisy"].append(w)
    for r in wynik:
        st = [w for w in r["wpisy"] if w["nazwa"] == "Stanowisko"]
        r["stanowisko"] = st[0]["tresc"].split("—", 1)[-1].strip(" .") if st else ""
        r["zakres"] = [w["tresc"] for w in r["wpisy"] if w["nazwa"] != "Stanowisko"]
    return wynik


def _rola(r: dict, kontekst: dict) -> dict:
    return {
        "plik": bp.DOSWIADCZENIE,
        "sekcja": r["sekcja"],
        "firma": r["firma"],
        "stanowisko": r["stanowisko"],
        **kontekst,
    }


def _kto(r: dict) -> str:
    return f"{r['firma']} ({r['stanowisko']})" if r["stanowisko"] else r["firma"]


def paczka_1(rs: list[dict]) -> list[dict]:
    """Daty i zakres ról: jedno pytanie o daty na rolę bez roku w nagłówku, jedno o zakres przy ≤ 1 linii zakresu."""
    p = []
    for r in rs:
        if not RX_ROK.search(r["daty"]):
            p.append(
                {
                    "paczka": 1,
                    "rodzaj": "daty",
                    "typ": "tekst",
                    "tresc": f"{r['firma']}: w jakich latach trwała ta praca? Napisz np. „2019 – 2021” albo „od 2022 do teraz”.",
                    "opcje": [],
                    "kontekst": _rola(r, {}),
                }
            )
        if len(r["zakres"]) <= 1:
            p.append(
                {
                    "paczka": 1,
                    "rodzaj": "zakres",
                    "typ": "tekst",
                    "tresc": f"{_kto(r)}: co należało do Twoich obowiązków? Jedno-dwa zdania.",
                    "opcje": [],
                    "kontekst": _rola(r, {}),
                }
            )
    return p


def paczka_2(rs: list[dict]) -> list[dict]:
    """Jedno pytanie o liczbę na rolę, w której żadna linia nie ma cyfry."""
    return [
        {
            "paczka": 2,
            "rodzaj": "liczby",
            "typ": "tekst",
            "tresc": f"{_kto(r)}: czy pamiętasz jakąś liczbę z tej pracy (budżet, wielkość bazy, liczba klientów, wynik)? Jeśli nie, zostaw puste.",
            "opcje": [],
            "kontekst": _rola(r, {}),
        }
        for r in rs
        if not any(RX_CYFRA.search(w["tresc"]) for w in r["wpisy"])
    ]


def paczki_kodem(dane, stanowiska: list[str] = ()) -> list[dict]:
    """Paczki 1-4 w kolejności: daty i zakres, liczby, granice, deklaracje."""
    rs = role(dane)
    try:
        wpisy = bc.wpisy(dane)
    except bc.BladBazy:
        wpisy = []
    p3, p4 = bgp.pytania(wpisy, stanowiska)
    return paczka_1(rs) + paczka_2(rs) + p3 + p4


def _baza_dla_modelu(dane) -> str:
    try:
        ws = bc.wpisy(dane)
    except bc.BladBazy:
        return "(pusta)"
    wybrane = [
        w
        for w in ws
        if w["plik"].startswith("10-umiejetnosci/") or w["plik"] == "00-rdzen/profil.md"
    ]
    return "\n".join(f"- {w['tresc']}" for w in wybrane) or "(pusta)"


def pytania_z_modelu(surowe: dict, stanowiska: list[str], limit: int) -> list[dict]:
    """Pytania paczki 5 z odpowiedzi modelu po sprawdzeniu kodem: znane stanowisko, treść bez słów systemu, do 5 na stanowisko."""
    znane = {" ".join(s.split()).casefold(): " ".join(s.split()) for s in stanowiska}
    licznik: dict[str, int] = {}
    wynik = []
    for x in surowe.get("pytania") or []:
        if not isinstance(x, dict) or len(wynik) >= limit:
            continue
        tresc = " ".join(str(x.get("tresc") or "").split())
        temat = " ".join(str(x.get("temat") or "").split()).lower()
        st = znane.get(" ".join(str(x.get("stanowisko") or "").split()).casefold())
        if not tresc or not temat or not st or len(tresc) > MAKS_ZNAKOW:
            continue
        if any(z in tresc.casefold() for z in ZAKAZANE):
            continue
        if licznik.get(st, 0) >= NA_STANOWISKO:
            continue
        licznik[st] = licznik.get(st, 0) + 1
        wynik.append(
            {
                "paczka": 5,
                "rodzaj": "umiejetnosci",
                "typ": "tekst",
                "tresc": tresc,
                "opcje": [],
                "kontekst": {
                    "plik": f"10-umiejetnosci/{teczka.slug(temat)}.md",
                    "sekcja": "",
                    "temat": temat,
                    "stanowisko": st,
                },
            }
        )
    return wynik


def paczka_5(
    dane,
    stanowiska: list[str],
    limit: int,
    brama,
    model: str,
    stan=None,
    wysilek: str = "",
) -> list[dict]:
    """Jedno wywołanie modelu → do `limit` pytań o narzędzia i skalę; bez stanowisk albo limitu = brak wywołania."""
    stanowiska = [" ".join(s.split()) for s in stanowiska if str(s).strip()]
    if not stanowiska or limit <= 0:
        return []
    cele = obca.opakuj("\n".join(f"- {s}" for s in stanowiska), "szukane stanowiska")
    baza = opakuj_stale(_baza_dla_modelu(dane), "baza faktów")
    tresc = (
        f"<stanowiska>\n{cele}\n</stanowiska>\n"
        f"<limit>{limit}</limit>"
    )
    surowe, _ = bm.wywolaj(brama, ETAP, PROMPT, tresc, model, stan, wysilek,
                           system_staly=(*prefiks(), f"<baza>\n{baza}\n</baza>"))
    return pytania_z_modelu(surowe, stanowiska, limit)
