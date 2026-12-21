"""Przebieg rozmowy kroku „Czego szukasz”: asystent zaczyna sam, pyta po kolei, układa frazy i zapisuje je na „Zapisz”.

1. `rozpocznij` (pierwsze wejście z działającym modelem): model streszcza CV z bazy faktów, kod zadaje pierwsze pytanie.
2. `kliknij` (przycisk pod pytaniem) i `napisz` (pole rozmowy) ustalają odpowiedź; odpowiedź pisaną przekłada model
   (jedno zdanie „Ustawiam…” albo dopytanie), a liczbę przy stawce i dojeździe czyta kod.
3. Po ostatnim pytaniu model układa frazy (`start_rozmowa_model.frazy`), kod pokazuje jedno podsumowanie z przyciskami
   Zapisz / Dodaj frazę / Zmień portale. Prośba o zmianę sprzeczna z CV albo odpowiedzią daje pytanie „Dodać mimo to?”
   (sprzeczność rozstrzyga człowiek), a nie zapis.
4. „Zapisz”, „tak” albo „zapisuj” zapisują ustawienia (`start_rozmowa_zapis.zapisz`), zaliczają krok i dopisują pytania
   o doświadczenie pod nowe stanowiska; dopiero wtedy „Dalej” jest aktywne. Każda późniejsza zmiana propozycji cofa
   zaliczenie do nowego „Zapisz”.

Przycisk i pisana odpowiedź niosą wersję rozmowy z ekranu (`nr`); odpowiedź z innego okna albo starego ekranu jest
odrzucana (`nieaktualne`), więc stara decyzja nie rozstrzyga nowego sporu z CV. Preferencje podane w CV wprost
(`znane` z otwarcia) są odpowiedziami: asystent pyta tylko o brakujące.
"""

from __future__ import annotations

from automat import start_polaczenie as spol
from automat import start_rozmowa_koniec as rk
from automat import start_rozmowa_model as rm
from automat import start_rozmowa_pytania as rp
from automat import start_rozmowa_stan as rs
from automat import start_rozmowa_zapis as rz
from automat import start_zapis as sz
from automat import ustawienia_schemat as us

KROK = rk.KROK
NIEAKTUALNE = "Ta odpowiedź dotyczy wcześniejszego pytania: rozmowa zmieniła się w innym oknie. Odpowiedz na ostatnie pytanie asystenta."
BEZ_MODELU = "Asystent potrzebuje połączonego modelu AI. Wróć do kroku „Model AI” i kliknij „Połącz”."


def blad_modelu(kon) -> str:
    """Pusty napis, gdy model z kroku „Model AI” ma udaną próbną odpowiedź; inaczej komunikat z odesłaniem do kroku."""
    try:
        dane, _, _ = sz.wczytaj(kon, "M")
    except us.BladPliku:
        return BEZ_MODELU
    dostawca = us.pobierz(dane.get("M") or {}, ("model", "dostawca")) or ""
    return "" if dostawca and spol.polaczony(kon, dostawca) else BEZ_MODELU


def _imie(kon) -> str:
    try:
        dane, _, _ = sz.wczytaj(kon, "K")
    except us.BladPliku:
        return ""
    return str((dane.get("K") or {}).get("imie") or "")


def rozpocznij(kon) -> None:
    """Pierwsze wejście w krok: asystent streszcza CV i zadaje pierwsze pytanie (w tle)."""
    r = rs.wczytaj(kon)
    if (r and (r["wiadomosci"] or r["pisze"])) or blad_modelu(kon):
        return
    rm.uruchom(kon, {"nazwa": "otwarcie"}, lambda k: rm.otwarcie(k, _imie(k)), lambda r, w: _po_otwarciu(kon, r, w))


def _po_otwarciu(kon, r: dict, wynik: dict):
    """Streszczenie CV i pierwsze pytanie; preferencje podane w CV wprost (`znane`) są odpowiedziami, o które nie pytam."""
    r["cv"] = {k: wynik[k] for k in ("obszary", "miasto", "pytania")}
    r["kolejka"] = rp.kolejka(r["cv"])
    if (m := wynik.get("miasto")) and m.get("dopelniacz"):
        r["odpowiedzi"].setdefault("miasto_dopelniacz", m["dopelniacz"])
    znane = dict(wynik.get("znane") or {})
    if "miasto" in znane and "miasto_dopelniacz" not in znane:
        r["odpowiedzi"].pop("miasto_dopelniacz", None)  # dopełniacz miasta z CV nie pasuje do innego miasta
    _ustaw(r, znane)
    return _po(kon, _dalej(r, f"{wynik['powitanie']}\n\n{rp.WSTEP}"))


def _po(kon, zadanie: str):
    """Następna praca modelu po zapisaniu rozmowy (`start_rozmowa_model.uruchom`): ułożenie fraz albo nic."""
    return (lambda: _uruchom_frazy(kon)) if zadanie == "frazy" else None


def _dalej(r: dict, wstep: str = "") -> str:
    """Następne potrzebne pytanie; gdy pytań już nie ma: „frazy” (trzeba zawołać model). Zwraca nazwę kolejnego zadania."""
    for slot in r["kolejka"]:
        if rp.potrzebne(slot, r["odpowiedzi"]):
            tekst, pytanie = rp.pytanie(slot, r)
            rk.od_agenta(r, f"{wstep}\n\n{tekst}" if wstep else tekst, pytanie)
            return ""
    if wstep:
        rk.od_agenta(r, wstep)
    return "frazy"


def _po_frazach(r: dict, propozycja: dict, kon) -> None:
    if isinstance(wybor := (r.get("propozycja") or {}).get("portale"), dict):
        propozycja = {**propozycja, "portale": wybor}  # frazy ułożone po „Zmień portale”: wybór portali zostaje
    r["propozycja"] = propozycja
    rk.uniewaznij(kon, r)
    rk.od_agenta(r, rz.podsumowanie(kon, r), rk.PYT_PODSUMOWANIA)


def _uruchom_frazy(kon) -> None:
    rm.uruchom(kon, {"nazwa": "frazy"}, lambda k: rm.frazy(k, rs.wczytaj(k)), lambda r, p: _po_frazach(r, p, kon))


def _ustaw(r: dict, wartosci: dict) -> list[str]:
    """Wpisuje sprawdzone wartości do odpowiedzi; zwraca klucze, których nie dało się ustawić."""
    zle = []
    for slot, w in wartosci.items():
        if slot not in (*r["kolejka"], "rozliczenie", "miasto_dopelniacz"):
            zle.append(slot)
            continue
        try:
            r["odpowiedzi"][slot] = rp.normalizuj(slot, w, r)
        except ValueError:
            zle.append(slot)
    return zle


def nieaktualne(r: dict, nr) -> str:
    """Komunikat, gdy odpowiedź przyszła z ekranu sprzed zmiany rozmowy (`nr` to `rs.wersja` z formularza); inaczej pusty.

    `nr` None to wywołanie z kodu (ponowienie), nie z formularza. Odrzucona odpowiedź niczego nie zmienia, więc nie zamyka
    też nowego sporu z CV, który powstał w innym oknie.
    """
    if nr is None or str(nr) == str(rs.wersja(r)):
        return ""
    return NIEAKTUALNE + (f" {rk.SPOR}" if rk.spor_otwarty(r) else "")


def kliknij(kon, pola: dict, nr=None) -> str:
    """Przycisk pod pytaniem; zwraca komunikat błędu albo pusty napis."""
    with rs.zmien(kon) as r:
        if blad := nieaktualne(r, nr):
            return blad
        m = rs.aktywne_pytanie(r)
        if m is None or r["pisze"]:
            return "To pytanie ma już odpowiedź albo asystent jeszcze pisze."
        if m["pytanie"]["slot"] in ("podsumowanie", "sprzecznosc", "portale"):
            blad, nastepne = rk.klik_po_podsumowaniu(kon, r, m, pola)
        else:
            blad, nastepne = _klik_pytania(r, m, pola)
    if nastepne == "frazy":
        _uruchom_frazy(kon)
    return blad


def _klik_pytania(r: dict, m: dict, pola: dict) -> tuple[str, str]:
    """(komunikat błędu, następne zadanie) po kliknięciu przycisku pytania z kolejki."""
    pyt = m["pytanie"]
    try:
        wynik = rp.z_przyciskow(pyt, pola)
        for pole, w in (pyt.get("wybor") or {}).items():  # częściowy wybór waluty albo rozliczenia nie ginie
            r["odpowiedzi"][pole] = rp.normalizuj(pole, w, r)
        if wynik is None:
            return "", ""
        wartosci, etykiety = wynik
        for slot, w in wartosci.items():
            wartosci[slot] = rp.normalizuj(slot, w, r)
    except ValueError:
        return "Kliknij jeden z przycisków albo napisz odpowiedź.", ""
    r["odpowiedzi"].update(wartosci)
    if pyt["slot"] == "miasto" and wartosci["miasto"] == ((r.get("cv") or {}).get("miasto") or {}).get("nazwa"):
        r["odpowiedzi"]["miasto_dopelniacz"] = r["cv"]["miasto"]["dopelniacz"]
    # „Każda” umowa to pusta lista; w historii zaznaczony zostaje sam przycisk „Każda” (wartość "").
    m["wybrane"] = [str(v) for w in wartosci.values() for v in (w if isinstance(w, list) else [w])] or [""]
    rk.od_ciebie(r, ", ".join(etykiety))
    return "", _dalej(r)


def napisz(kon, tekst: str, nr=None) -> str:
    """Odpowiedź z pola rozmowy; zwraca komunikat błędu albo pusty napis."""
    tekst = " ".join(tekst.split())[:1000]
    if not tekst:
        return "Napisz odpowiedź albo kliknij przycisk."
    with rs.zmien(kon) as r:
        if blad := nieaktualne(r, nr):
            return blad
        if r["pisze"]:
            return "Poczekaj, asystent jeszcze pisze."
        m = rs.aktywne_pytanie(r)
        rk.od_ciebie(r, tekst)
        slot = m["pytanie"]["slot"] if m else ""
        if r.get("propozycja") and slot in ("podsumowanie", "sprzecznosc", "portale", ""):
            if m:
                m["wybrane"] = []
            if slot == "sprzecznosc" and (rk.RX_ZAPISZ.match(tekst) or rk.RX_NIE.match(tekst)):
                rk.rozstrzygnij(kon, r, bool(rk.RX_ZAPISZ.match(tekst)))
                return ""
            r.pop("oczekuje", None), r.pop("oczekuje_zmiana", None)  # nowa prośba zamyka spór jako „zastąpione”
            rk.zamknij_otwarte_rozstrzygniecia(r, "zastąpione")
            rk.przywroc_zapis(kon, r)
            if rk.RX_ZAPISZ.match(tekst):
                return rk.zapisz(kon, r)
            zadanie = "zmiana"
        elif m and slot in ("stawka", "waluta", "dojazd") and (liczba := rp.ulamek(tekst)):
            m["wybrane"] = _wybrane_czesciowo(m)  # liczba z częścią dziesiętną: dopytuję zamiast zgadywać
            rk.od_agenta(r, rp.dopytaj_ulamek(slot, liczba), _znowu(r, m))
            return ""
        elif m and slot in ("stawka", "waluta", "dojazd") and (wart := rp.z_tekstu(slot, tekst, r)) is not None:
            m["wybrane"] = _wybrane_czesciowo(m)
            r["odpowiedzi"].update(wart)
            zadanie = _dalej(r, _ustawiam(r["odpowiedzi"], wart))
        elif m:
            zadanie = "zrozum"
        else:
            return "Poczekaj na pytanie asystenta."
    if zadanie == "frazy":
        _uruchom_frazy(kon)
    elif zadanie == "zrozum":
        rm.uruchom(kon, {"nazwa": "zrozum", "tekst": tekst},
                   lambda k: rm.zrozum(k, r, m["tekst"], [e for w in m["pytanie"]["wiersze"] for e, v in w["opcje"] if v != rp.PISZ], tekst),
                   lambda r2, w: _po_zrozum(kon, r2, w))
    elif zadanie == "zmiana":
        rm.uruchom(kon, {"nazwa": "zmiana", "tekst": tekst}, lambda k: rm.zmiana(k, rs.wczytaj(k), tekst),
                   lambda r2, w: rk.po_zmianie(kon, r2, w))
    return ""


def _wybrane_czesciowo(m: dict) -> list[str]:
    """Przyciski kliknięte przed pisaną odpowiedzią (np. waluta), żeby zostały zaznaczone w historii."""
    return [str(v) for v in (m["pytanie"].get("wybor") or {}).values()]


def _ustawiam(odp: dict, wart: dict) -> str:
    """Jedno zdanie o tym, co kod ustawił z pisanej odpowiedzi o stawce, walucie albo dojeździe."""
    if "dojazd" in wart:
        return f"Ustawiam dojazd do {wart['dojazd']} km od {odp.get('miasto_dopelniacz') or odp.get('miasto')}."
    if "stawka" in wart and not wart["stawka"]:
        return "Ustawiam: bez progu stawki."
    czesci = [str(wart[p]) for p in ("stawka", "waluta", "rozliczenie") if p in wart]
    return f"Ustawiam próg stawki: {' '.join(czesci)}." if "stawka" in wart else f"Ustawiam: {', '.join(czesci)}."


def _znowu(r: dict, m: dict | None) -> dict | None:
    """Przyciski ponowionego pytania: tylko to, czego jeszcze brakuje (np. samo brutto/netto po wybranej walucie)."""
    if m is None:
        return None
    slot = m["pytanie"]["slot"]
    if slot in (r.get("kolejka") or ()) and rp.potrzebne(slot, r["odpowiedzi"]):
        return rp.pytanie(slot, r)[1]
    return {**m["pytanie"], "wybor": {}}


def _po_zrozum(kon, r: dict, w: dict):
    m = rs.aktywne_pytanie(r)
    liczba = rp.ulamek(str((r.get("zadanie") or {}).get("tekst") or ""))
    if liczba and {"stawka", "dojazd"} & set(w["ustawienia"]):  # model nie zgaduje liczby z częścią dziesiętną
        slot = "dojazd" if "dojazd" in w["ustawienia"] else "stawka"
        w = {"ustawienia": {}, "zdanie": "", "dopytaj": rp.dopytaj_ulamek(slot, liczba)}
    zle = _ustaw(r, w["ustawienia"]) if w["ustawienia"] else []
    ustawione = [s for s in w["ustawienia"] if s not in zle]
    if not ustawione:
        if m:
            m["wybrane"] = _wybrane_czesciowo(m)
        rk.od_agenta(r, w["dopytaj"] or "Tego nie umiem ustawić. Kliknij przycisk albo napisz inaczej.", _znowu(r, m))
        return None
    if m:
        m["wybrane"] = _wybrane_czesciowo(m)
    return _po(kon, _dalej(r, w["zdanie"]))


def ponow(kon) -> None:
    """„Spróbuj jeszcze raz” po błędzie albo urwanej pracy modelu."""
    if blad_modelu(kon):
        return
    r = rs.wczytaj(kon) or rs.nowa()
    zadanie = (r.get("zadanie") or {}).get("nazwa") or ("otwarcie" if not r["wiadomosci"] else "")
    with rs.zmien(kon) as r2:
        r2.update(pisze="", blad="")
    if zadanie == "otwarcie":
        rs.usun(kon)
        rozpocznij(kon)
    elif zadanie == "frazy":
        _uruchom_frazy(kon)
    elif zadanie in ("zrozum", "zmiana"):
        with rs.zmien(kon) as r3:
            if r3["wiadomosci"] and r3["wiadomosci"][-1]["rola"] == "Ty":
                r3["wiadomosci"].pop()
        napisz(kon, r["zadanie"]["tekst"])


def zapisano(kon) -> bool:
    """Ustawienia z rozmowy zapisane i żaden spór z CV nie czeka na decyzję."""
    r = rs.wczytaj(kon)
    return bool(r and r.get("zapisano")) and not rk.spor_otwarty(r)


def spor_otwarty(kon) -> bool:
    return rk.spor_otwarty(rs.wczytaj(kon))
