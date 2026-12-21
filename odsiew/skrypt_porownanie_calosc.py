"""Porównanie całego przebiegu odsiewu skryptem (kroki 1-7) z wynikiem prototypu ofert (`odsiew-k7.json`).

Tryb `--caly-przebieg` w bin/porownaj-odsiew-skryptem.py. Liczy `skrypt_przebieg.przebieg_skryptu` bez zatrzymań
wstrzykniętych ze wzorca (tryb i miasto sitem słów) i porównuje: oceny jako wiersze `oferta|krok|kryterium|decyzja`
(decyzja po zamianie na „do weryfikacji”), stan każdej oferty i zestawienie kroków (weszło i liczba wyników kroku).
Drukuje zestawienie kroków, podsumowanie po kroku 7, skrót całości (16 znaków sha256 posortowanych wierszy ocen)
i każdą różnicę.
"""

import hashlib
from collections import Counter

from odsiew import skrypt_przebieg as przebieg
from odsiew.skrypt_ocena import SILA

POLA_ZESTAWIENIA = ("weszlo", *SILA)


def skrot_wierszy(wiersze):
    """Pierwsze 16 znaków sha256 z posortowanych wierszy połączonych znakiem nowej linii."""
    return hashlib.sha256("\n".join(sorted(wiersze)).encode("utf-8")).hexdigest()[:16]


def wiersze_ocen(pozycje):
    """Wiersze `oferta|krok|kryterium|decyzja` wszystkich ocen; oferta z pola `oferta` albo z rekordu."""
    return [f"{p.get('oferta') or p['rekord']['oferta']}|{o['krok']}|{o['kryterium']}|{o['decyzja']}"
            for p in pozycje for o in p["odsiew"]]


def _stany(pozycje):
    return {p.get("oferta") or p["rekord"]["oferta"]: p["status"] for p in pozycje}


def linie_zestawienia(zestawienie):
    """Wiersz wydruku na każdy krok: weszło i niezerowe liczniki wyników kroku."""
    return [f"krok {z['krok']} · {z.get('nazwa', '')}: weszło {z['weszlo']}"
            + "".join(f", {d} {z[d]}" for d in SILA if z.get(d)) for z in zestawienie]


def podsumowanie(pozycje):
    """Liczba ofert w każdej klasie po przebiegu (w grze: do weryfikacji, nie wiem, pewna; i stany zakończenia)."""
    return Counter(przebieg.klasa_oferty(p) for p in pozycje)


def porownaj_calosc(rekordy, wzorzec, wyslane=(), *, ustawienia=None):
    """(wiersze wydruku, liczba różnic): przebieg kroków 1-7 wobec wyniku prototypu {zestawienie, oferty}."""
    wynik = przebieg.przebieg_skryptu(rekordy, ustawienia, wyslane=wyslane)
    return porownaj_wynik_skryptu(wynik, wzorzec)


def porownaj_wynik_skryptu(wynik, wzorzec):
    """Porównaj już obliczony przebieg kroków 1–7 z prototypem."""
    nasze, wzorcowe = wiersze_ocen(wynik["oferty"]), wiersze_ocen(wzorzec.get("oferty", []))
    linie = linie_zestawienia(wynik["zestawienie"])
    klasy = podsumowanie(wynik["oferty"])
    w_grze = sum(1 for p in wynik["oferty"] if p["status"] == przebieg.W_GRZE)
    linie.append(f"po kroku {max(przebieg.KROKI)}: w grze {w_grze} (do weryfikacji {klasy['do weryfikacji']}, "
                 f"nie wiem {klasy['nie wiem']}, pewne {klasy[przebieg.PEWNA]}); "
                 + ", ".join(f"{k} {n}" for k, n in sorted(klasy.items())
                             if k not in ("do weryfikacji", "nie wiem", przebieg.PEWNA)))
    s, sw = skrot_wierszy(nasze), skrot_wierszy(wzorcowe)
    linie.append(f"ocen: {len(nasze)} | skrót całości {s}" + ("" if s == sw else f" (wzorzec {sw}, ocen {len(wzorcowe)})"))
    roznice = []
    a, b = Counter(nasze), Counter(wzorcowe)
    roznice += [f"  tylko w skrypcie: {w}" for w in sorted((a - b).elements())]
    roznice += [f"  tylko we wzorcu: {w}" for w in sorted((b - a).elements())]
    st_n, st_w = _stany(wynik["oferty"]), _stany(wzorzec.get("oferty", []))
    roznice += [f"  stan {o}: skrypt {st_n.get(o)}, wzorzec {st_w.get(o)}"
                for o in sorted(st_n.keys() | st_w.keys()) if st_n.get(o) != st_w.get(o)]
    z_w = {z["krok"]: z for z in wzorzec.get("zestawienie", [])}
    z_n = {z["krok"]: z for z in wynik["zestawienie"]}
    for krok in sorted(z_n.keys() | z_w.keys()):
        n, w = z_n.get(krok, {}), z_w.get(krok, {})
        rozne = [f"{p} {n.get(p, 0)}≠{w.get(p, 0)}" for p in POLA_ZESTAWIENIA if n.get(p, 0) != w.get(p, 0)]
        if rozne:
            roznice.append(f"  zestawienie kroku {krok}: " + ", ".join(rozne))
    linie.append(f"różnic: {len(roznice)}")
    return linie + roznice, len(roznice)
