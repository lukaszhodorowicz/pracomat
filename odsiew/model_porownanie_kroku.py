"""Porównanie drugiej części odsiewu po produkcyjnych krokach 1–7."""

from collections import Counter

from odsiew.model_decyzje import TRYB
from odsiew.model_dowod import ocena_modelu
from odsiew.po_odsiewie import triaz_po_odsiewie
from odsiew.skrypt_ocena import NIE_WIEM, ODPADA, PRZECHODZI, wynik_kroku
from odsiew.skrypt_przebieg import W_GRZE

PRZYKLADY_OSOBNO = {"624/206", "625/13344"}


def _klasa(oceny):
    wynik = wynik_kroku(oceny)
    return wynik if wynik in (ODPADA, NIE_WIEM) else W_GRZE


def _decyzje(ocena):
    return ocena.get("decyzja"), ocena.get("decyzja_modelu")


def porownaj(pozycje, wzorzec, nowe=None, prawda=None):
    """Przelicz zapisane wartości (A) albo porównaj oceny z jednego biegu (B)."""
    decyzje, klasy, zmiany, zgodnosc = Counter(), Counter(), Counter(), Counter()
    roznice, roznice_klas, przyklady, sprzecznosci = [], [], [], []
    triaz = {"czeka": Counter(), "kolejka": Counter()}
    liczba_w_grze = 0
    for p in pozycje:
        oferta, rekord, otwarte = p["oferta"], p["rekord"], p["do_modelu"]
        wz = wzorzec[oferta]
        stare_oceny = [o for o in wz["odsiew"] if o["krok"] == 8]
        stare_wartosci = wz.get("krok8_wartosci")
        if nowe is None:
            if otwarte and stare_wartosci is None:
                raise ValueError(f"{oferta}: brak wartości modelu we wzorcu")
            wartosci = stare_wartosci
            oceny = [ocena_modelu(k, wartosci, rekord) for k in otwarte]
        else:
            wartosci, oceny = nowe[oferta] if otwarte else (None, [])
        dane = {"oferta": oferta, "wartosci_prototypu": stare_wartosci, "wartosci_produkcji": wartosci}
        stare, aktualne = ({o["kryterium"]: o for o in lista} for lista in (stare_oceny, oceny))
        for k in sorted(stare.keys() | aktualne.keys()):
            n, w = aktualne.get(k, {}), stare.get(k, {})
            if _decyzje(n) != _decyzje(w):
                roznice.append({**dane, "kryterium": k, "prototyp": w.get("decyzja"), "produkcja": n.get("decyzja"),
                                "przed_dowodem_prototyp": w.get("decyzja_modelu"),
                                "przed_dowodem_produkcja": n.get("decyzja_modelu"),
                                "powod": n.get("powod"), "powod_prototypu": w.get("powod")})
        if prawda is not None and (o := aktualne.get(TRYB)):
            klasa_trybu, fragment = prawda[oferta]
            oczekiwana = {"Zdalna": PRZECHODZI, "Hybrydowa": ODPADA, "Lokalna": ODPADA}.get(klasa_trybu)
            if oczekiwana and o["decyzja"] in (ODPADA, PRZECHODZI) and o["decyzja"] != oczekiwana:
                sprzecznosci.append({**dane, "produkcja": o["decyzja"], "ocena_reczna": klasa_trybu,
                                     "fragment": fragment, "powod": o["powod"]})
        if oceny or stare_oceny:
            klasa, klasa_w = _klasa(oceny), _klasa(stare_oceny)
            klasy[wynik_kroku(oceny)] += 1
            dane_klasy = {**dane, "prototyp": klasa_w, "produkcja": klasa}
            if oferta in PRZYKLADY_OSOBNO:
                przyklady.append(dane_klasy)
            else:
                zgodnosc["porownane"] += 1
                zgodnosc["zgodne"] += klasa == klasa_w
                if klasa != klasa_w:
                    roznice_klas.append(dane_klasy)
        decyzje.update(o["decyzja"] for o in oceny)
        zmiany.update(o["kryterium"] for o in oceny if "decyzja_modelu" in o)
        if p["status"] == W_GRZE and wynik_kroku(oceny) != ODPADA:
            liczba_w_grze += 1
            stan = {"odsiew": p["odsiew"] + oceny}
            triaz["czeka"][triaz_po_odsiewie(stan, {})] += 1
            triaz["kolejka"][triaz_po_odsiewie(stan, {"odsiew": {"oferta_do_potwierdzenia": "kolejka"}})] += 1

    return {
        "decyzje": decyzje, "zmiany_dowodu": zmiany, "wynik_kroku": klasy, "w_grze": liczba_w_grze,
        "triaz": triaz, "roznice": roznice, "zgodnosc_klas": zgodnosc,
        "roznice_klas": roznice_klas, "przyklady": przyklady, "sprzecznosci_trybu": sprzecznosci,
        "roznice_w_kryteriach": Counter(o["kryterium"] for o in roznice if o["prototyp"] != o["produkcja"]),
    }
