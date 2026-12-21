"""Koniec rozmowy „Czego szukasz”: podsumowanie z przyciskami, zmiany, sprzeczność z CV i zapis ustawień.

Prośba o zmianę sprzeczna z CV albo wcześniejszą odpowiedzią daje pytanie „Dodać mimo to?” z przyciskami (sprzeczność
rozstrzyga człowiek): zmiana czeka w `oczekuje` i trafia do ustawień dopiero po „Dodaj mimo to”. Do decyzji krok nie jest
zaliczony, a zapis, „Dalej” i odpowiedź spoza aktywnego pytania (stary ekran) są odrzucane. „Zapisz” zapisuje
ustawienia, zalicza krok i dopisuje pytania o doświadczenie pod nowe stanowiska. Wspólne drobiazgi rozmowy
(dopisanie wypowiedzi asystenta i użytkownika) leżą tu, żeby `start_rozmowa` mógł z nich korzystać bez pętli importów.
"""

from __future__ import annotations

import re

from automat import rozstrzygniecia as roz
from automat import stan as st
from automat import start_rozmowa_model as rm
from automat import start_rozmowa_odsiew as ro
from automat import start_rozmowa_portale as rpt
from automat import start_rozmowa_pytania as rp
from automat import start_rozmowa_zapis as rz
from automat import start_stan as ss
from automat import ustawienia_klucze_szukanie as uks

KROK = 2
KROK_ROZ = "kreator_szukanie"
ZAPISANE = "Ustawienia szukania zmienisz w każdej chwili w Ustawieniach albo pisząc do mnie.\n\nKliknij „Dalej”."
RX_NIE = re.compile(r"^\s*(nie|nie dodawaj)\W*\s*$", re.I)
RX_ZAPISZ = re.compile(r"^\s*(tak|zapisz|zapisuj|zapisuję|ok|okej|dobrze|zgoda)\W*\s*$", re.I)
PYT_PODSUMOWANIA = {"slot": "podsumowanie", "wiersze": [rp._wiersz("podsumowanie", (
    ("zapisz", "Zapisz"), (rp.PISZ, "Dodaj frazę"), ("portale", "Zmień portale")))]}
PYT_SPRZECZNOSCI = {"slot": "sprzecznosc", "wiersze": [rp._wiersz("sprzecznosc", (("tak", "Dodaj mimo to"), ("nie", "Nie dodawaj")))]}
SPOR = "Najpierw odpowiedz na pytanie „Dodać mimo to?”: kliknij „Dodaj mimo to” albo „Nie dodawaj”. Do tego czasu nic nie zapiszę."
NIE_TEKSTEM = rpt.NIE_TEKSTEM
zmien_propozycje = rpt.zmien_propozycje
ODPOWIEDZI_SLOTU = {"podsumowanie": ("zapisz", "portale"), "sprzecznosc": ("tak", "nie")}
ODP_SPRZECZNOSCI = (
    {"dzialanie": "tak", "etykieta": "Dodaj mimo to", "skutek": "Dodam zmianę do ustawień szukania i zapiszę je."},
    {"dzialanie": "nie", "etykieta": "Nie dodawaj", "skutek": "Zostawię propozycję bez tej zmiany."},
)


def od_agenta(r: dict, tekst: str, pytanie: dict | None = None) -> None:
    m = {"rola": "Agent", "tekst": ro.tekstem(tekst)}  # wzorce z ustawień i od modelu zwykłymi słowami
    if pytanie:
        m["pytanie"] = pytanie
    r["wiadomosci"].append(m)


def od_ciebie(r: dict, tekst: str) -> None:
    r["wiadomosci"].append({"rola": "Ty", "tekst": tekst})


def spor_otwarty(r: dict | None) -> bool:
    """Czy rozmowa czeka na decyzję „Dodaj mimo to / Nie dodawaj” (zapis i „Dalej” czekają)."""
    return bool(r and (r.get("oczekuje") or roz.otwarte(r.get("rozstrzygniecia") or [], krok=KROK_ROZ)))


def zapisz(kon, r: dict, wstep: str = "") -> str:
    """Zapis ustawień z propozycji; przy otwartym sporze z CV nic nie zapisuje i zwraca komunikat."""
    if spor_otwarty(r):
        return SPOR
    if blad := rz.zapisz(kon, r):
        od_agenta(r, f"Nie zapisałem: {blad}", PYT_PODSUMOWANIA)
        return ""
    r["zapisano"] = True
    ss.oznacz(kon, KROK)
    od_agenta(r, f"{wstep or 'Zapisane.'} {ZAPISANE}")
    pytania_doswiadczenia(kon, r)
    return ""


def pytania_doswiadczenia(kon, r: dict) -> None:
    """Pytania o doświadczenie pod szukane stanowiska powstają teraz, gdy już wiadomo, czego szukasz."""
    from automat import baza_rozmowa_stanowiska as brs

    stanowiska = [s for g in rz.propozycja(r).get("linkedin") or [] for s in g["stanowiska"]]
    brs.dopisz_w_tle(kon, stanowiska, w_tle=rm.W_TLE)


def uniewaznij(kon, r: dict) -> None:
    """Propozycja różni się od zapisanej: krok nie jest zaliczony („Dalej”, próba i cykl czekają na nowe „Zapisz”)."""
    if r.get("zapisano"):
        r["zapisano"] = False
        ss.cofnij(kon, KROK)


def _wybor_portali(kon, r: dict, m: dict, pola: dict) -> tuple[str, str]:
    """„Gotowe” pod „Zmień portale”: ostateczny wybór portali, zgoda na zagranicę i kraje zgodne z nim, brakujące frazy od modelu."""
    if (pola.get("odp") or [""])[-1] != "gotowe":
        return "Zaznacz portale i kliknij „Gotowe”.", ""
    wybrane = [p for p in pola.get("wyb.portale") or [] if p in uks.NAZWY_PORTALI]
    m["wybrane"] = wybrane
    od_ciebie(r, ", ".join(uks.NAZWY_PORTALI[p] for p in wybrane) or "Żaden")
    przed = rz.wlaczone(r)
    r["propozycja"]["portale"] = {p: p in wybrane for p in uks.NAZWY_PORTALI}
    zagr = set(rz.zagraniczne())
    if zagr & set(wybrane):
        r["odpowiedzi"]["zagranica"] = "tak"
    elif "zagranica" in r["odpowiedzi"] or zagr & {p for p, tak in przed.items() if tak}:
        r["odpowiedzi"]["zagranica"] = "nie"
    if rz.wlaczone(r) != przed:
        uniewaznij(kon, r)
    if rz.brak_fraz(kon, r):
        return "", "frazy"  # włączony portal bez fraz: asystent je ułoży, a podsumowanie pokaże je przed zapisem
    od_agenta(r, rz.podsumowanie(kon, r), PYT_PODSUMOWANIA)
    return "", ""


def klik_po_podsumowaniu(kon, r: dict, m: dict, pola: dict) -> tuple[str, str]:
    """(komunikat błędu, następne zadanie modelu) po przycisku pod podsumowaniem, sporem z CV albo wyborem portali."""
    slot, odp = m["pytanie"]["slot"], (pola.get("odp") or [""])[-1]
    if slot == "portale":
        return _wybor_portali(kon, r, m, pola)
    pole, _, wartosc = odp.partition("=")
    if pole != slot or wartosc not in ODPOWIEDZI_SLOTU.get(slot, ()):  # odpowiedź spoza aktywnego pytania (stary ekran)
        return (SPOR if slot == "sprzecznosc" else "Kliknij jeden z przycisków albo napisz odpowiedź."), ""
    m["wybrane"] = [wartosc]
    od_ciebie(r, rp.etykieta(m["pytanie"], slot, wartosc))
    if wartosc == "zapisz":
        return zapisz(kon, r), ""
    elif wartosc == "portale":
        wl = rz.wlaczone(r)
        wiersz = rp._wiersz("portale", uks.PORTALE, True)
        wiersz["zaznaczone"] = [p for p, tak in wl.items() if tak]
        od_agenta(r, "Gdzie mam szukać? Zaznacz portale i kliknij „Gotowe”.", {"slot": "portale", "wiersze": [wiersz]})
    else:
        rozstrzygnij(kon, r, wartosc == "tak")
    return "", ""


def _utworz_rozstrzygniecie(r: dict, prosba: str, powod: str) -> dict:
    """Tworzy wpis rozstrzygnięcia sprzeczności z CV przez `automat/rozstrzygniecia.py` (zasada 3)."""
    lista = r.setdefault("rozstrzygniecia", [])
    wpis = roz.utworz(
        id=f"kreator-szukanie-{len(lista) + 1}",
        krok=KROK_ROZ,
        dokument="CV",
        rodzaj="sprzecznosc_cv",
        zrodlo="start_rozmowa",
        sporna_rzecz=prosba or powod,
        z_czym_sie_kloci={"uwaga_filtra": powod},
        odpowiedzi=[dict(o) for o in ODP_SPRZECZNOSCI],
    )
    lista.append(wpis)
    return wpis


def _pytanie_sprzecznosci(wpis: dict) -> dict:
    opcje = tuple((o["dzialanie"], o["etykieta"]) for o in wpis["odpowiedzi"])
    return {"slot": "sprzecznosc", "wiersze": [rp._wiersz("sprzecznosc", opcje)]}


def zamknij_otwarte_rozstrzygniecia(r: dict, odpowiedz: str) -> None:
    """Zapisuje decyzję właściciela w otwartych rozstrzygnięciach rozmowy."""
    otw = roz.otwarte(r.get("rozstrzygniecia") or [], krok=KROK_ROZ)
    if not otw:
        return
    teraz = st.teraz()
    for wpis in otw:
        wpis["odpowiedz"] = odpowiedz
        wpis["kto"] = roz.ZRODLO_STRONA
        wpis["kiedy"] = teraz
        wpis["zastosowano"] = True


def rozstrzygnij(kon, r: dict, dodaj: bool) -> None:
    """Odpowiedź na „Dodać mimo to?”: zmiana sprzeczna z CV trafia do ustawień tylko po zgodzie człowieka."""
    zamknij_otwarte_rozstrzygniecia(r, "tak" if dodaj else "nie")
    oczekuje, zmiana = r.pop("oczekuje", None), r.pop("oczekuje_zmiana", None) or {}
    if dodaj and oczekuje:
        zdanie, w_calosci = rpt.zastosuj(r, {**zmiana, "propozycja": oczekuje})
        if w_calosci:
            r.pop("zapisano_przed_sporem", None)
            wstep = "Zapisane." if zdanie.startswith(rpt.POMIJAM) else "Dodane i zapisane."  # nic nie doszło, tylko pominięcia
            zapisz(kon, r, f"{wstep} {zdanie}")
        else:  # prośby nie ustawię tekstem: mówię to i niczego nie zapisuję, zamiast ogłaszać „Dodane i zapisane.”
            przywroc_zapis(kon, r)
            od_agenta(r, f"{zdanie}\n\n{rz.podsumowanie(kon, r)}", PYT_PODSUMOWANIA)
    else:
        przywroc_zapis(kon, r)
        od_agenta(r, "Nie dodaję. Zmienić coś jeszcze, czy zapisuję?", PYT_PODSUMOWANIA)


def przywroc_zapis(kon, r: dict) -> None:
    """Spór zamknięty bez zmiany: wcześniej zapisane ustawienia znów liczą się jako zapisane."""
    if r.pop("zapisano_przed_sporem", False):
        r["zapisano"] = True
        ss.oznacz(kon, KROK)


def po_zmianie(kon, r: dict, w: dict) -> None:
    if w["dopytaj"]:
        od_agenta(r, w["dopytaj"], PYT_PODSUMOWANIA)
    elif w["sprzecznosc"]:
        prosba = str((r.get("zadanie") or {}).get("tekst") or "")
        wpis = _utworz_rozstrzygniecie(r, prosba, w["sprzecznosc"])
        r["oczekuje"] = w["propozycja"]
        r["oczekuje_zmiana"] = {k: w.get(k) or ("" if k not in ("wlacz", "wylacz") else []) for k in ("zagranica", "wlacz", "wylacz")}
        # Do decyzji krok nie jest zaliczony: „Dalej”, próba i zapis czekają (zasada 3).
        r["zapisano_przed_sporem"] = bool(r.get("zapisano_przed_sporem") or r.get("zapisano"))
        r["zapisano"] = False
        ss.cofnij(kon, KROK)
        od_agenta(r, w["sprzecznosc"], _pytanie_sprzecznosci(wpis))
    else:
        przed = (r.get("propozycja"), rz.wlaczone(r), r["odpowiedzi"].get("zagranica"))
        zdanie, _ = rpt.zastosuj(r, w)
        if (r.get("propozycja"), rz.wlaczone(r), r["odpowiedzi"].get("zagranica")) != przed:
            uniewaznij(kon, r)  # nowa propozycja jeszcze nie jest zapisana
        od_agenta(r, f"{zdanie}\n\n{rz.podsumowanie(kon, r)}", PYT_PODSUMOWANIA)
