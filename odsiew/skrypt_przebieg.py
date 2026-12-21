"""Przebieg odsiewu skryptem: kroki 1-7 po kolei, stan każdej oferty i zestawienie kroków (D-2026-12-12-01, D-2026-12-13-08).

Kroki: 1 bramki (duplikat wysłanej, czarna lista firm, długość opisu), 2 tryb pracy (sito słów), 3 miasto, 4 kraj
zamieszkania, 5 język, 6 forma umowy i pensja, 7 stanowisko. Krok N dostaje tylko oferty w stanie „w grze”.
Najsilniejsza decyzja kroku (`skrypt_ocena.wynik_kroku`) ustala stan: `odpada` → „odpadła w kroku N”,
`do sprawdzenia` → „do sprawdzenia”, inaczej oferta zostaje w grze (także z „nie wiem”, które rozstrzyga model).

Odrzucenie skryptu w kryterium z pola panelu `odsiew_skrypt.weryfikuj_odrzucenia` nie wyklucza oferty: ocena dostaje
decyzję „do weryfikacji”, pole `decyzja_skryptu` = `odpada` i powód „skrypt odrzuca: …”, a model sprawdza ją na końcu
(D-2026-12-12-02). Ten moduł nie woła żadnego modelu.

API dla kroku modelu (etap 3): `przebieg_skryptu` zwraca {"oferty": [...], "zestawienie": [...]}; każda oferta to
{oferta, rekord, odsiew: [oceny {kryterium, decyzja, powod, cytat, krok[, decyzja_skryptu]}], status, tryb_oferty,
do_modelu}. `do_modelu` (dla ofert w grze: kryteria z „do weryfikacji” albo „nie wiem”; dla odrzuconych i zatrzymanych
pusta lista) wskazuje, co krok modelu ma uzupełnić; `klasa_oferty` daje jedną z klas „do weryfikacji”, „nie wiem”,
„pewna” albo stan zakończenia.
"""

from __future__ import annotations

from contextlib import nullcontext

from odsiew import skrypt_bramki as sb
from odsiew import skrypt_jezyk as sj
from odsiew import skrypt_kraj as sk
from odsiew import skrypt_pensja as sp
from odsiew import skrypt_stanowisko as ss
from odsiew import skrypt_tryb as st
from odsiew import skrypt_umowa as su
from odsiew import skrypt_ustawienia as sust
from odsiew import ustawienia as ust
from odsiew.skrypt_ocena import DO_SPRAWDZENIA, DO_WERYFIKACJI, NIE_WIEM, ODPADA, SILA, wynik_kroku

W_GRZE = "w grze"
DO_SPRAWDZENIA_STAN = "do sprawdzenia"
PEWNA = "pewna"
POLE_WERYFIKACJI = "weryfikuj_odrzucenia"
# Kryteria, których odrzucenie może iść do weryfikacji modelem (opcje pola panelu) i wartość początkowa (D-2026-12-12-02).
KRYTERIA_WERYFIKACJI = (st.TRYB, sk.KRAJ, sj.JEZYK, su.UMOWA, sp.PENSJA, ss.STANOWISKO)
DOMYSLNE_WERYFIKACJI = (su.UMOWA, sp.PENSJA)


def _tryb(rekord, kontekst):
    """Krok „tryb pracy”; tryb oferty zostaje w kontekście oferty dla kroku „miasto”."""
    o, kontekst["tryb_oferty"] = st.tryb_pracy(rekord)
    return o


# kryterium -> (krok, funkcja(rekord, kontekst oferty) -> ocena); kolejność wpisów = kolejność ocen w kroku
KRYTERIA = {
    sb.DUPLIKAT: (sb.KROK, lambda r, k: sb.duplikat(r, k["wyslane"])),
    sb.CZARNA_LISTA: (sb.KROK, lambda r, k: sb.czarna_lista_firm(r)),
    sb.DLUGOSC: (sb.KROK, lambda r, k: sb.dlugosc_opisu(r, k.get("wiersz"))),
    st.TRYB: (st.KROK_TRYBU, _tryb),
    st.MIASTO: (st.KROK_MIASTA, lambda r, k: st.miasto(r, k.get("tryb_oferty"))),
    sk.KRAJ: (sk.KROK, lambda r, k: sk.kraj(r)),
    sj.JEZYK: (sj.KROK, lambda r, k: sj.jezyk(r)),
    su.UMOWA: (su.KROK, lambda r, k: su.umowa(r)),
    sp.PENSJA: (sp.KROK, lambda r, k: sp.pensja(r)),
    ss.STANOWISKO: (ss.KROK, lambda r, k: ss.stanowisko(r)),
}
KROKI = {
    1: "Bramki: duplikat wysłanej, czarna lista firm, długość opisu", 2: "Tryb pracy", 3: "Miasto",
    4: "Kraj zamieszkania", 5: "Język", 6: "Forma umowy i pensja", 7: "Stanowisko",
}


def lista_weryfikacji(dane=None):
    """Kryteria z pola panelu `odsiew_skrypt.weryfikuj_odrzucenia` (bez pola: wartość początkowa)."""
    if dane is None:
        wartosc = (ust.DANE.get("odsiew_skrypt") or {}).get("weryfikuj_odrzucenia")
    else:
        wartosc = (dane.get("odsiew_skrypt") or {}).get("weryfikuj_odrzucenia")
    return list(DOMYSLNE_WERYFIKACJI) if wartosc is None else list(wartosc)


def weryfikuj(oceny, lista):
    """Oceny z odrzuceniem w kryterium z `lista` zamienione na „do weryfikacji” (decyzja_skryptu = odpada)."""
    kryteria = set(lista)
    wynik = []
    for o in oceny:
        if o["decyzja"] == ODPADA and o["kryterium"] in kryteria:
            o = {**o, "decyzja": DO_WERYFIKACJI, "decyzja_skryptu": ODPADA,
                 "powod": f"skrypt odrzuca: {o['powod']} → do weryfikacji modelem"}
        wynik.append(o)
    return wynik


def oceny_kroku(krok, rekord, kontekst, lista):
    """Oceny jednego kroku dla jednej oferty, po zamianie odrzuceń z `lista` na „do weryfikacji”."""
    pominiete = (sb.DUPLIKAT, sb.CZARNA_LISTA) if kontekst.get("wiersz") is not None else ()
    oceny = [f(rekord, kontekst) for kryterium, (f_krok, f) in KRYTERIA.items()
             if f_krok == krok and kryterium not in pominiete]
    return weryfikuj(oceny, lista)


def stan_po_kroku(krok, wynik):
    """Stan oferty po wyniku kroku: odpadła, do sprawdzenia albo dalej w grze."""
    if wynik == ODPADA:
        return f"odpadła w kroku {krok}"
    return DO_SPRAWDZENIA_STAN if wynik == DO_SPRAWDZENIA else W_GRZE


def klasa_oferty(pozycja):
    """Klasa po przebiegu: stan zakończenia albo dla oferty w grze „do weryfikacji”, „nie wiem” lub „pewna”."""
    if pozycja["status"] != W_GRZE:
        return pozycja["status"]
    decyzje = {o["decyzja"] for o in pozycja["odsiew"]}
    return DO_WERYFIKACJI if DO_WERYFIKACJI in decyzje else NIE_WIEM if NIE_WIEM in decyzje else PEWNA


def _pozycja(oferta):
    rekord = oferta["rekord"] if "rekord" in oferta else oferta
    return {"oferta": rekord.get("oferta"), "rekord": rekord, "odsiew": [], "status": W_GRZE, "tryb_oferty": None}


def przebieg_skryptu(oferty, ustawienia=None, *, wyslane=()):
    """Kroki 1-7 na ofertach (rekordy albo pozycje z polem `rekord`); `ustawienia` to dane odsiew.toml konta
    nakładane na czas przebiegu (bez nich: bieżące `odsiew.ustawienia`). Gdy pozycja zawiera `wiersz_po_bramkach`,
    krok 1 mierzy długość opisu na tym wierszu po sprawdzeniu duplikatu i czarnej listy."""
    oferty = list(oferty)
    pozycje = [_pozycja(o) for o in oferty]
    wyslane_lista = list(wyslane)
    konteksty = [{"wyslane": wyslane_lista, "wiersz": o.get("wiersz_po_bramkach")} for o in oferty]
    zestawienie = []
    kontekst_ustawien = nullcontext() if ustawienia is None else sust.z_ustawieniami(ustawienia)
    with kontekst_ustawien:
        lista = lista_weryfikacji(ustawienia)
        for krok, nazwa in KROKI.items():
            licz = dict.fromkeys(SILA, 0)
            weszlo = 0
            for p, kontekst in zip(pozycje, konteksty):
                if p["status"] != W_GRZE:
                    continue
                weszlo += 1
                oceny = oceny_kroku(krok, p["rekord"], kontekst, lista)
                p["odsiew"] += oceny
                wynik = wynik_kroku(oceny)
                licz[wynik] += 1
                p["status"] = stan_po_kroku(krok, wynik)
                if krok == st.KROK_TRYBU:
                    p["tryb_oferty"] = kontekst.get("tryb_oferty")
            zestawienie.append({"krok": krok, "nazwa": nazwa, "weszlo": weszlo, **licz})
    for p in pozycje:
        p["do_modelu"] = (
            [o["kryterium"] for o in p["odsiew"] if o["decyzja"] in (DO_WERYFIKACJI, NIE_WIEM)]
            if p["status"] == W_GRZE else []
        )
    return {"oferty": pozycje, "zestawienie": zestawienie}
