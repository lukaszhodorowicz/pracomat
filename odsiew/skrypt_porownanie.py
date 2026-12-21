"""Porównanie odsiewu skryptem z wynikiem prototypu ofert (bin/porownaj-odsiew-skryptem.py).

Czyta oferty (pozycje z polem `rekord` albo lista samych rekordów), wzorzec (wynik prototypu `odsiew-kN.json`
albo tabela wierszy {oferta, krok, kryterium, decyzja}), ustawienia prototypu tłumaczone na ustawienia konta
w pamięci i historię wysłanych. Oferta z wynikiem `odpada` lub `do sprawdzenia` zatrzymuje się na danym kroku.
Porównanie uwzględnia też zatrzymania z pola `decyzja` we wzorcu. Wynik `do weryfikacji`
przepuszcza ofertę dalej, nawet gdy `decyzja_skryptu` to `odpada`.
Każde kryterium z rejestru `KRYTERIA` porównuje decyzję skryptu (`decyzja_skryptu`, gdy jest, inaczej `decyzja`).
Drukuje liczniki decyzji, skrót (16 znaków sha256 posortowanych wierszy `oferta|decyzja`) i każdą różnicę;
Braki i powtórzenia par oferta–kryterium są różnicami. Kod 0 tylko przy braku różnic. Rejestr kryteriów leży w
`odsiew/skrypt_przebieg.py`; `--caly-przebieg` liczy cały przebieg (`odsiew/skrypt_porownanie_calosc.py`).
"""

import argparse
import json
import tomllib
from collections import Counter, defaultdict
from pathlib import Path

from odsiew import skrypt_porownanie_calosc as calosc
from odsiew import skrypt_przebieg as przebieg
from odsiew import skrypt_ustawienia
from odsiew.skrypt_ocena import DO_SPRAWDZENIA, ODPADA, SILA, decyzja_porownania, wynik_kroku

KRYTERIA = przebieg.KRYTERIA  # kryterium -> (krok, funkcja(rekord, kontekst oferty) -> ocena)
ZATRZYMUJE = (ODPADA, DO_SPRAWDZENIA)  # wynik kroku, po którym oferta nie idzie do następnego kroku


def _json(sciezka):
    return json.loads(Path(sciezka).read_text(encoding="utf-8"))


def wczytaj_oferty(sciezka):
    """Rekordy ofert: z pozycji z polem `rekord` (wynik kroku 11 prototypu) albo lista samych rekordów."""
    dane = _json(sciezka)
    pozycje = dane.get("oferty", []) if isinstance(dane, dict) else dane
    return [p["rekord"] if "rekord" in p else p for p in pozycje]


def _wiersze_prototypu(dane):
    return [{**o, "oferta": p["rekord"]["oferta"]} for p in dane.get("oferty", []) for o in p.get("odsiew", [])]


def _decyzje(wiersze):
    decyzje = defaultdict(list)
    for w in wiersze:
        decyzje[w["oferta"], w["kryterium"]].append(decyzja_porownania(w))
    return dict(decyzje)


def wiersze_wzorca(sciezka):
    """Wiersze {oferta, krok, kryterium, decyzja} z wyniku prototypu albo z tabeli wierszy oczekiwań."""
    dane = _json(sciezka)
    return _wiersze_prototypu(dane) if isinstance(dane, dict) else dane


def wczytaj_wzorzec(sciezka):
    """{(oferta, kryterium): lista decyzji skryptu} z wyniku prototypu albo z tabeli wierszy oczekiwań."""
    return _decyzje(wiersze_wzorca(sciezka))


def kroki_zatrzymania(wiersze):
    """Pierwszy krok, po którym oferta przestaje przechodzić do kolejnych kryteriów."""
    kroki = {}
    for w in wiersze:
        if w["decyzja"] in (ODPADA, DO_SPRAWDZENIA):
            oferta, krok = w["oferta"], w["krok"]
            kroki[oferta] = min(krok, kroki.get(oferta, krok))
    return kroki


def skrot(pary):
    """Pierwsze 16 znaków sha256 z posortowanych wierszy `oferta|decyzja` połączonych znakiem nowej linii."""
    return calosc.skrot_wierszy(f"{oferta}|{decyzja}" for oferta, decyzja in pary)


def _roznica(oferta, oceny, wzorcowe):
    decyzje = [decyzja_porownania(o) for o in oceny]
    powody = []
    if not oceny:
        powody.append("brak oferty w pliku ofert")
    elif len(oceny) > 1:
        powody.append("powtórzony identyfikator oferty")
    if not wzorcowe:
        powody.append("brak oceny we wzorcu")
    elif len(wzorcowe) > 1:
        powody.append("powtórzona ocena we wzorcu")
    if not powody and decyzje != wzorcowe:
        powody.append(oceny[0]["powod"])
    if powody:
        return {"oferta": oferta, "skrypt": ", ".join(decyzje) or None,
                "wzorzec": ", ".join(wzorcowe) or None, "powod": "; ".join(powody)}
    return None


def _oceny(rekordy, wyslane, do_kroku, zatrzymania):
    """{kryterium: {oferta: [oceny]}} dla kroków do `do_kroku`; oferta zatrzymana w kroku nie idzie dalej."""
    oceny = {nazwa: defaultdict(list) for nazwa, (krok, _) in KRYTERIA.items() if krok <= do_kroku}
    kroki = sorted({KRYTERIA[nazwa][0] for nazwa in oceny})
    wyslane = list(wyslane)
    lista = przebieg.lista_weryfikacji()
    for rekord in rekordy:
        oferta = rekord["oferta"]
        kontekst = {"wyslane": wyslane}
        for krok in kroki:
            if zatrzymania.get(oferta, do_kroku) < krok:
                break
            kroku = przebieg.weryfikuj([KRYTERIA[n][1](rekord, kontekst) for n in oceny if KRYTERIA[n][0] == krok], lista)
            for o in kroku:
                oceny[o["kryterium"]][oferta].append(o)
            if wynik_kroku(kroku) in ZATRZYMUJE:
                break
    return oceny


def porownaj(rekordy, wzorzec, wyslane=(), kryteria=None, *, zatrzymania=None):
    """{kryterium: {krok, liczniki, skrot, skrot_wzorca, roznice}} dla wybranych kryteriów z rejestru."""
    rekordy = list(rekordy)
    wybrane = list(dict.fromkeys(kryteria or KRYTERIA))
    oceny = _oceny(rekordy, wyslane, max(KRYTERIA[n][0] for n in wybrane), zatrzymania or {})
    wynik = {}
    for nazwa in wybrane:
        krok = KRYTERIA[nazwa][0]
        oczekiwane = {oferta: d for (oferta, kryterium), d in wzorzec.items() if kryterium == nazwa}
        roznice = []
        nasze_oceny = oceny[nazwa]
        for oferta in sorted(nasze_oceny.keys() | oczekiwane.keys()):
            roznica = _roznica(oferta, nasze_oceny.get(oferta, []), oczekiwane.get(oferta, []))
            if roznica:
                roznice.append(roznica)
        nasze = [(oferta, decyzja_porownania(o)) for oferta, lista in nasze_oceny.items() for o in lista]
        wzorcowe = [(oferta, d) for oferta, lista in oczekiwane.items() for d in lista]
        wynik[nazwa] = {"krok": krok, "liczniki": Counter(d for _, d in nasze), "skrot": skrot(nasze),
                        "skrot_wzorca": skrot(wzorcowe), "roznice": roznice}
    return wynik


def raport(wynik):
    """Wiersze wydruku: liczniki, skrót i różnice każdego kryterium."""
    linie = []
    for nazwa, w in wynik.items():
        liczniki = ", ".join(f"{d}: {w['liczniki'][d]}" for d in SILA if w["liczniki"][d])
        linie.append(f"krok {w['krok']} · {nazwa}: {liczniki or 'brak ofert'} | skrót {w['skrot']}"
                     + ("" if w["skrot"] == w["skrot_wzorca"] else f" (wzorzec {w['skrot_wzorca']})")
                     + f" | różnic: {len(w['roznice'])}")
        for r in w["roznice"]:
            linie.append(f"  różnica {r['oferta']}: skrypt {r['skrypt']}, wzorzec {r['wzorzec']} ({r['powod']})")
    return linie


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--oferty", required=True, help="wynik kroku 11 prototypu (pozycje z polem rekord) albo lista rekordów")
    a.add_argument("--wzorzec", required=True, help="wynik prototypu odsiew-kN.json albo tabela oczekiwań")
    a.add_argument("--ustawienia-prototypu", help="odsiew-prototypu.toml; bez pliku domyślne ustawienia konta")
    a.add_argument("--wyslane", help="JSON: lista wierszy wysłanych ofert; bez pliku historia pusta")
    a.add_argument("--kryterium", action="append", choices=sorted(KRYTERIA), help="tylko to kryterium (można kilka razy)")
    a.add_argument("--caly-przebieg", action="store_true",
                   help="wszystkie kroki 1-7 przebiegiem odsiewu, bez zatrzymań ze wzorca; porównanie ocen i zestawienia kroków")
    arg = a.parse_args(argv)
    proto = tomllib.loads(Path(arg.ustawienia_prototypu).read_text(encoding="utf-8")) if arg.ustawienia_prototypu else {}
    skrypt_ustawienia.zastosuj(skrypt_ustawienia.z_prototypu(proto), skrypt_ustawienia.kandydat_z_prototypu(proto))
    wyslane = _json(arg.wyslane) if arg.wyslane else []
    if arg.caly_przebieg:
        linie, roznic = calosc.porownaj_calosc(wczytaj_oferty(arg.oferty), _json(arg.wzorzec), wyslane)
        print("\n".join(linie))
        return 0 if not roznic else 1
    wiersze = wiersze_wzorca(arg.wzorzec)
    wynik = porownaj(wczytaj_oferty(arg.oferty), _decyzje(wiersze), wyslane, arg.kryterium,
                     zatrzymania=kroki_zatrzymania(wiersze))
    print("\n".join(raport(wynik)))
    return 0 if not any(w["roznice"] for w in wynik.values()) else 1
