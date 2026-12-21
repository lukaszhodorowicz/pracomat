"""Rozstrzygnięcie podobnych wpisów wykrytych przy porządkowaniu kopii."""

from collections import defaultdict

from automat import baza_czytaj as bc, baza_zapis as bz
from automat import rozstrzygniecia as roz, rozstrzygniecia_kopie as kopie

RODZAJ = "podobne_wpisy_bazy"
DZIALANIE = "rozstrzygnij_podobne"


def _klucz(w):
    return ("pelna_tresc_bez_skrotow", w["plik"], w.get("znacznik") or "", *kopie.pelna_tresc(w["tresc"]))


def _grupy(wpisy):
    grupy = defaultdict(list)
    for wpis in wpisy:
        grupy[_klucz(wpis)].append(wpis)
    return grupy


def _ocenione(stan, klucz, grupa):
    poprzednie = stan.get(klucz)
    if poprzednie is not None:
        return set(poprzednie["ocenione"]) if len(grupa) >= poprzednie["liczba"] else set()
    if not stan:
        return set()

    # Starsze decyzje zapisywały indeksy osobno dla każdego surowego zapisu.
    dawne_grupy = defaultdict(list)
    for i, w in enumerate(grupa):
        dawny = (w["plik"], w["skrot"])
        dawne_grupy[dawny].append(i)
    return {indeksy[i] for dawny, indeksy in dawne_grupy.items()
            if (zapis := stan.get(dawny)) and len(indeksy) >= zapis["liczba"]
            for i in zapis["ocenione"]}


def _aktywne(dane):
    for w in bc.wpisy(dane):
        yield {k: w[k] for k in ("plik", "nr", "tresc", "znacznik", "skrot")}


def _pozycja(w):
    return (*_klucz(w), w.get("wystapienie", 0))


def rejestry(p):
    """Rozstrzygnięte fakty, których dotyczy karta (dwa fakty z tą samą listą dają jedną kartę)."""
    return {p.get("rejestr_faktu_id"), *(p.get("rejestry_dodatkowe") or ())}


def _dolacz_do_takiej_samej(r, reg, znalezione, nowe):
    pozycje = set(znalezione)
    for p in nowe:
        if (p.get("rodzaj") == RODZAJ and p.get("krok") == r["krok"] and not p.get("odpowiedz")
                and {_pozycja(w) for w in p["podobne_wpisy"]} == pozycje):
            p.setdefault("rejestry_dodatkowe", []).append(reg["id"])
            wybrana = _wybrana(reg)
            if wybrana and wybrana not in p.setdefault("wybrane_wersje", []):
                p["wybrane_wersje"].append(wybrana)
            return True
    return False


def _wybrana(reg):
    return reg.get("wybrana_wersja") or (reg.get("wpis_wybrany") or {}).get("tresc") or ""


def zglos(dane, r, reg, wpisy, istniejace, nowe):
    from automat import baza_rejestr_faktow as brf

    przejrzane = brf.przejrzane_podobne(dane, reg["id"])
    grupy = _grupy(wpisy)
    ocenione = {klucz: _ocenione(przejrzane, klucz, grupa) for klucz, grupa in grupy.items()}
    wystapienia = defaultdict(int)
    znalezione = {}
    for w in wpisy:
        klucz = _klucz(w)
        i = wystapienia[klucz]
        wystapienia[klucz] += 1
        if i not in ocenione[klucz]:
            pozycja = dict(w, wystapienie=i, liczba_wystapien=len(grupy[klucz]))
            znalezione[_pozycja(pozycja)] = pozycja
    if not znalezione:
        return
    poprzednie = [p for p in (*istniejace, *nowe)
                  if reg["id"] in rejestry(p) and p.get("krok") == r["krok"]]
    # Po zapisaniu karty jej identyfikator wiąże odpowiedzi z konkretną listą pozycji.
    if any(not p.get("odpowiedz") for p in poprzednie if p in istniejace):
        return
    for p in nowe:
        if p in poprzednie and not p.get("odpowiedz"):
            aktualne = [znalezione.pop(_pozycja(w)) for w in p["podobne_wpisy"] if _pozycja(w) in znalezione]
            p["podobne_wpisy"] = aktualne + list(znalezione.values())
            return
    if _dolacz_do_takiej_samej(r, reg, znalezione, nowe):
        return
    cytat = reg["odrzucona_wersja"] or reg["wpis_odrzucony"]["tresc"]
    karta = _karta(r, reg["id"], cytat, list(znalezione.values()), len(poprzednie) + 1)
    if wybrana := _wybrana(reg):
        karta["wybrane_wersje"] = [wybrana]
    nowe.append(karta)


def _karta(r, reg_id, cytat, wpisy, numer):
    rid = f'{r["krok"]}-podobne-{reg_id}-{numer}'
    return roz.utworz(
        id=rid, krok=r["krok"], zrodlo=r["zrodlo"], rodzaj=RODZAJ, dokument="baza",
        sporna_rzecz="Podobne wpisy po rozstrzygnięciu faktu. Wybierz, co zrobić z każdym wpisem.",
        z_czym_sie_kloci={"cytat_bazy": cytat},
        odpowiedzi=[{"dzialanie": DZIALANIE, "etykieta": "Zapisz wybory dla podobnych wpisów", "skutek": "Wycofa tylko wpisy wskazane do usunięcia."}],
        dodatkowe={"podobne_wpisy": wpisy, "rejestr_faktu_id": reg_id},
    )


def ponow_karte(r, wpisy, historia):
    reg_id = r["rejestr_faktu_id"]
    numer = 1 + sum(reg_id in rejestry(p) and p.get("krok") == r["krok"] for p in historia)
    karta = _karta(r, reg_id, r["z_czym_sie_kloci"]["cytat_bazy"], wpisy, numer)
    karta.update({k: r[k] for k in ("rejestry_dodatkowe", "wybrane_wersje") if r.get(k)})
    return karta


def odpowiedzi(r, tekst):
    """Waliduje jedną decyzję dla każdego wpisu w kolejności z karty."""
    akcje = tekst.split()
    if len(akcje) != len(r["podobne_wpisy"]) or any(a not in ("usun", "zostaw") for a in akcje):
        raise roz.BladRozstrzygniecia("Przy każdym podobnym wpisie wybierz Usuń lub Zostaw.")
    return akcje


def pola_panelu(r, pola):
    if pola.get(f'zostaw_wszystkie_{r["id"]}'):
        return " ".join("zostaw" for _ in r["podobne_wpisy"])
    return " ".join(str(pola.get(f'podobny_{r["id"]}_{i}') or "") for i, _ in enumerate(r["podobne_wpisy"], 1))


def zastosuj(dane, r):
    """Zwraca komunikaty i aktualne wystąpienia wymagające ponownej odpowiedzi."""
    from automat import baza_rejestr_faktow as brf

    with bz._ZAMEK_TEMATU:
        reg = next((w for w in brf.aktywne(dane) if w["id"] == r["rejestr_faktu_id"]), None)
        if not reg:
            return [], []
        meta = dict(kto=r.get("kto") or "", uzasadnienie=r.get("uzasadnienie") or f'Wybór dla podobnych wpisów ({r["id"]}).',
                    decyzja_id=reg["decyzja_id"] or r["id"], oferta=reg["oferta"], grupa_id=reg.get("grupa_id") or "")
        przejrzane = brf.przejrzane_podobne(dane, reg["id"])
        karta = r["podobne_wpisy"]
        grupy = _grupy(_aktywne(dane))
        ocenione = {klucz: _ocenione(przejrzane, klucz, grupa) for klucz, grupa in grupy.items()}
        wybory = defaultdict(dict)
        indeksy_z_karty = defaultdict(set)
        zmienione = set()
        for w, akcja in zip(karta, odpowiedzi(r, r["wlasne_brzmienie"])):
            klucz = _klucz(w)
            grupa = grupy[klucz]
            i = w.get("wystapienie", 0)
            liczba = w.get("liczba_wystapien", 1)
            if len(grupa) != liczba or i >= liczba or i in indeksy_z_karty[klucz]:
                zmienione.add(klucz)
                continue
            indeksy_z_karty[klucz].add(i)
            if i not in ocenione[klucz]:
                wybory[klucz][i] = akcja

        nowe, stan = [], []
        for klucz, akcje in wybory.items():
            if klucz in zmienione:
                continue
            grupa = grupy[klucz]
            usuniete = 0
            pozostale_ocenione = []
            for i, w in enumerate(grupa):
                if akcje.get(i) == "usun":
                    nowe.append(w)
                    usuniete += 1
                elif i in ocenione[klucz] or akcje.get(i) == "zostaw":
                    pozostale_ocenione.append(i - usuniete)
            stan.append({"klucz": list(klucz), "liczba": len(grupa) - usuniete, "ocenione": pozostale_ocenione})

        for w in sorted(nowe, key=lambda w: (w["plik"], w["nr"]), reverse=True):
            bz.usun(dane, w["skrot"], miejsce=(w["plik"], w["nr"]), zloz=False, **meta)
        if nowe:
            bz.zloz_cv(dane)
        komunikaty = ["baza: zastosowano decyzję o podobnych wpisach"] if stan else []
        # Po zmianach pozycje mogą mieć nowe adresy. Odpowiedź obejmuje
        # wyłącznie grupy z karty, a nowe treści wymagają własnego wyboru.
        aktualne = _grupy(_aktywne(dane))
        stan.extend({"klucz": list(klucz), "liczba": len(aktualne[klucz]), "ocenione": []}
                    for klucz in zmienione if klucz in przejrzane or ocenione.get(klucz))
        przejrzane.update((tuple(w["klucz"]), w) for w in stan)
        zachowany = reg["wpis_wybrany"]
        podobny = kopie.warunek_podobienstwa([reg["wpis_odrzucony"]], [zachowany])
        ponow = []
        for klucz, grupa in aktualne.items():
            w = grupa[0]
            if klucz not in indeksy_z_karty and klucz not in zmienione:
                if kopie.kopia(w, zachowany) or not podobny(w):
                    continue
            ocenione_indeksy = _ocenione(przejrzane, klucz, grupa)
            ponow.extend(dict(wpis, wystapienie=i, liczba_wystapien=len(grupa))
                         for i, wpis in enumerate(grupa) if i not in ocenione_indeksy)
        if stan:
            brf.zapisz_przejrzane(dane, reg["id"], stan, kto=meta["kto"])
            # Fakty dołączone do tej karty dostają ten sam wybór: wszystkie obecne wystąpienia są przejrzane.
            dolaczone = [{"klucz": list(k), "liczba": len(aktualne[k]), "ocenione": list(range(len(aktualne[k])))}
                         for k in indeksy_z_karty if k not in zmienione]
            for reg_id in r.get("rejestry_dodatkowe") or ():
                brf.zapisz_przejrzane(dane, reg_id, dolaczone, kto=meta["kto"])
        return komunikaty, ponow
