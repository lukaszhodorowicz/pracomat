#!/usr/bin/env python3
"""Przelicza procent dopasowania, sprawdza polecenie i uruchamia agenta oceny wymogów w formacie próby prototypu.

Użycie:
    python3 bin/ocena-wymogow.py przelicz --wymogi wymogi.json --oceny <katalog z ocena-NN.json>
    python3 bin/ocena-wymogow.py polecenie --wzor polecenie-NN.md --wymogi oferta-NN-wymogi.json --katalog-v2 krok2-katalog-cv-v2.json --koszyki <katalog>
    python3 bin/ocena-wymogow.py ocen --oferta-wymogi oferta-NN-wymogi.json --koszyki <katalog> --katalog-v2 krok2-katalog-cv-v2.json --model <id>
    python3 bin/ocena-wymogow.py odtworz --kopia <baza> --wymogi <wymogi.json> --oceny <ocena-27> --koszyki <ocena-27/koszyki> --katalog-v2 <krok2-katalog-cv-v2.json>

`wymogi.json` to lista {id, oferta, firma, typ, tekst}; oferty w kolejności pierwszego
wystąpienia mają numery NN plików `ocena-NN.json` (lista {nr, koszyk, ocena}).
Wypisuje linie `<procent>% | <NN> <oferta>` malejąco po procencie, remisy w kolejności ofert;
oferta bez procentu dostaje `brak%` na końcu listy.
"""

import argparse
import json
import os
import pathlib
import re
import sys

KORZEN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KORZEN))

from automat import slad  # noqa: E402
from automat.dopasowanie_wymogow import policz  # noqa: E402
from automat.ocena_wymogow_zadanie import slug, zbuduj  # noqa: E402

_WZORCE_SCIEZEK = (
    re.compile(r"^- Wymogi: `([^`]+)`", re.M),
    re.compile(r"^- Koszyki: katalog `([^`]+)`", re.M),
    re.compile(r"^Zapisz plik `([^`]+)`:", re.M),
)


def oferty_z_wymogow(wymogi):
    """Grupuje wymogi po ofercie w kolejności pierwszego wystąpienia: [(oferta, [wymogi])]."""
    grupy = {}
    for w in wymogi:
        grupy.setdefault(w["oferta"], []).append({"typ": w["typ"], "tekst": w.get("tekst", "")})
    return list(grupy.items())


def przelicz(wymogi, katalog_ocen):
    """Zwraca [(procent, NN, oferta)] posortowane malejąco po procencie, remisy po NN."""
    wyniki = []
    for nn, (oferta, lista) in enumerate(oferty_z_wymogow(wymogi), 1):
        plik = pathlib.Path(katalog_ocen) / f"ocena-{nn:02d}.json"
        oceny = json.loads(plik.read_text(encoding="utf-8"))
        wyniki.append((policz(lista, oceny)["procent"], nn, oferta))
    return sorted(wyniki, key=lambda w: (w[0] is None, -(w[0] or 0), w[1]))


def linie(wyniki):
    """Formatuje wyniki jako `<procent>% | <NN> <oferta>`."""
    return [f"{'brak' if p is None else p}% | {nn:02d} {oferta}" for p, nn, oferta in wyniki]


def sciezki_ze_wzoru(tresc):
    """Wyciąga ze wzoru polecenia (plik_wymogow, katalog_koszykow, plik_wyniku)."""
    wynik = []
    for wzorzec in _WZORCE_SCIEZEK:
        m = wzorzec.search(tresc)
        if not m:
            raise ValueError(f"brak ścieżki we wzorze dla wzorca: {wzorzec.pattern}")
        wynik.append(m.group(1))
    return tuple(wynik)


def pierwsza_roznica(wzor, wynik):
    """Zwraca pierwszą różnicę poza dozwolonym rozszerzeniem linii ➖."""
    linie_w = wzor.splitlines(keepends=True)
    linie_o = wynik.splitlines(keepends=True)
    rozszerzono_skale = False
    for i in range(max(len(linie_w), len(linie_o))):
        a = linie_w[i] if i < len(linie_w) else None
        b = linie_o[i] if i < len(linie_o) else None
        if a and a.startswith("- ➖"):
            poczatek = a.rstrip("\r\n").removesuffix(".")
            if not rozszerzono_skale and b and b != a and b.startswith(poczatek):
                rozszerzono_skale = True
                continue
            return f"różnica w linii {i + 1}: oczekiwano rozszerzenia ➖, wzór={a!r}, wynik={b!r}"
        if a != b:
            return f"różnica w linii {i + 1}: wzór={a!r} != wynik={b!r}"
    if not rozszerzono_skale:
        return "różnica w skali: brak linii ➖ we wzorze"
    return None


def _koszyki_z_katalogu(katalog_v2_plik, katalog_koszykow):
    """Buduje listę {plik, opis} koszyków na podstawie katalogu v2 i liczby plików w katalogu."""
    katalog_v2 = json.loads(pathlib.Path(katalog_v2_plik).read_text(encoding="utf-8"))
    liczba = len(list(pathlib.Path(katalog_koszykow).glob("*.json")))
    return [
        {"plik": f"{nr:02d}-{slug(p['nazwa'])}.json", "opis": p["opis"]}
        for nr, p in enumerate(katalog_v2[:liczba], 1)
    ]


def _wczytaj_oferta_wymogi(sciezka):
    """Wczytuje `oferta-NN-wymogi.json` i uzupełnia `typ` ze zbiorczego `wymogi.json` (domyślnie `kluczowy`)."""
    plik = pathlib.Path(sciezka)
    surowe = json.loads(plik.read_text(encoding="utf-8"))
    if all("typ" in w for w in surowe):
        return [{"typ": w["typ"], "tekst": w.get("tekst", w.get("wymog", ""))} for w in surowe]
    typy = None
    m = re.fullmatch(r"oferta-(\d+)-wymogi\.json", plik.name)
    zbiorczy = plik.resolve().parent.parent / "wymogi.json"
    if m and zbiorczy.is_file():
        grupy = oferty_z_wymogow(json.loads(zbiorczy.read_text(encoding="utf-8")))
        idx = int(m.group(1)) - 1
        if 0 <= idx < len(grupy) and len(grupy[idx][1]) == len(surowe):
            typy = [w["typ"] for w in grupy[idx][1]]
    return [
        {
            "typ": typy[i] if typy is not None else w.get("typ", "kluczowy"),
            "tekst": w.get("tekst", w.get("wymog", "")),
        }
        for i, w in enumerate(surowe)
    ]


def _skonfiguruj_brame(model_arg=None):
    """Konfiguruje bramę modelu (z `vps/odsiew.json` i `modele.toml`)."""
    vps = str(KORZEN / "vps")
    if vps not in sys.path:
        sys.path.insert(0, vps)
    import model as brama_modelu  # noqa: PLC0415
    import modele_plik  # noqa: PLC0415

    brama_modelu.wczytaj_plik(KORZEN / "vps" / "odsiew.json")
    domyslny = brama_modelu.USTAWIENIA.get("agent") or "claude-sonnet-5-5"
    plik_modeli = modele_plik.znajdz(katalog_obok=KORZEN / "vps")
    if plik_modeli and not os.environ.get("CV_MATCH_CONFIG"):
        domyslny = modele_plik.wczytaj(plik_modeli)["etapy"]["odsiew_agent"]
    return brama_modelu, (model_arg or domyslny)


def _wezel_jako_slownik(w):
    return {
        "nazwa": w.nazwa,
        "typ": w.typ,
        "model": w.model,
        "tokeny": w.tokeny,
        "blad": w.blad,
        "wejscie": w.wejscie,
        "wyjscie": w.wyjscie,
        "dzieci": [_wezel_jako_slownik(d) for d in w.dzieci],
    }


def _wykonaj_ocen(args):
    from odsiew.ocena_wymogow import ocen  # noqa: PLC0415

    wymogi = _wczytaj_oferta_wymogi(args.oferta_wymogi)
    koszyki = _koszyki_z_katalogu(args.katalog_v2, args.koszyki)
    brama, model = _skonfiguruj_brame(args.model)

    zapis_sladu = []
    eksport = (lambda sesja, nazwa, etap, wezly: zapis_sladu.extend(_wezel_jako_slownik(w) for w in wezly)) if args.slad_json else None
    plik_konf = None if eksport else (os.environ.get("CV_MATCH_CONFIG") or None)

    with slad.bieg("ocena-wymogow", plik=plik_konf, eksportuj=eksport), slad.oferta(0, 0, args.oferta_wymogi.stem):
        wynik = ocen(
            wymogi,
            koszyki,
            args.koszyki,
            model,
            brama=brama,
            log=lambda m: print(m, file=sys.stderr),
        )

    if args.slad_json:
        args.slad_json.write_text(json.dumps(zapis_sladu, ensure_ascii=False, indent=2), encoding="utf-8")

    for poz in wynik["oceny"]:
        print(f"{poz['nr']}. {poz['ocena']} | {poz['koszyk']}")
    procent = "brak" if wynik["procent"] is None else f"{wynik['procent']}%"
    print(
        f"Procent: {procent} "
        f"(narzędzia: {wynik['narzedzia']}; czas: {wynik['czas_s']:.1f}s; ponowienia: {wynik['ponowienia']})"
    )
    return 0


def _wykonaj_odtworz(args):
    from automat.ocena_wymogow_odtworzenie import odtworz  # noqa: PLC0415

    raport = odtworz(
        args.kopia,
        args.wymogi,
        args.oceny,
        args.koszyki,
        args.katalog_v2,
        uzyj_dubli=not args.bez_dubli,
    )
    if args.raport_json:
        args.raport_json.write_text(json.dumps(raport, ensure_ascii=False, indent=2), encoding="utf-8")
    zp, lp = raport["zgodne_procenty"]
    zz, lz = raport["zgodne_znaki"]
    s = raport["sumy_znakow"]
    print(f"Procenty zgodne: {zp} z {lp}")
    print(f"Znaki zgodne: {zz} z {lz} (✅ {s['✅']}, ⚠️ {s['⚠️']}, ❌ {s['❌']}, ➖ {s['➖']})")
    print(f"Kolejność zgodna: {'tak' if raport['kolejnosc_zgodna'] else 'nie'}")
    print(f"Pozostałe bez zmian: {'tak' if raport['pozostale_bez_zmian'] else 'nie'} ({raport['pozostale_liczba']})")
    print(f"Czas odtworzenia: {raport['czas_s']:.3f} s")
    zgodne = zp == lp and zz == lz and raport["kolejnosc_zgodna"] and raport["pozostale_bez_zmian"]
    return 0 if zgodne and raport["bieg"].get("status") == "ok" else 1


def sprawdz_polecenie(wzor_plik, wymogi_plik, katalog_v2_plik, katalog_koszykow):
    """Porównuje polecenie złożone przez `zbuduj` z wzorem; oddaje None albo pierwszą różnicę."""
    wzor = pathlib.Path(wzor_plik).read_text(encoding="utf-8")
    wymogi = json.loads(pathlib.Path(wymogi_plik).read_text(encoding="utf-8"))
    koszyki = _koszyki_z_katalogu(katalog_v2_plik, katalog_koszykow)
    plik_wymogow, sciezka_koszykow, plik_wyniku = sciezki_ze_wzoru(wzor)
    zlozone = zbuduj(wymogi, koszyki, plik_wymogow, sciezka_koszykow, plik_wyniku).tresc
    return pierwsza_roznica(wzor, zlozone)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="polecenie", required=True)
    p = sub.add_parser("przelicz", help="procenty ofert z plików ocena-NN.json")
    p.add_argument("--wymogi", required=True, type=pathlib.Path)
    p.add_argument("--oceny", required=True, type=pathlib.Path)
    p_pol = sub.add_parser("polecenie", help="porównanie złożonego polecenia ze wzorem próby")
    p_pol.add_argument("--wzor", required=True, type=pathlib.Path)
    p_pol.add_argument("--wymogi", required=True, type=pathlib.Path)
    p_pol.add_argument("--katalog-v2", required=True, type=pathlib.Path)
    p_pol.add_argument("--koszyki", required=True, type=pathlib.Path)
    p_ocen = sub.add_parser("ocen", help="uruchomienie agenta oceny wymogów jednej oferty")
    p_ocen.add_argument("--oferta-wymogi", required=True, type=pathlib.Path)
    p_ocen.add_argument("--koszyki", required=True, type=pathlib.Path)
    p_ocen.add_argument("--katalog-v2", required=True, type=pathlib.Path)
    p_ocen.add_argument("--model", default=None)
    p_ocen.add_argument("--slad-json", type=pathlib.Path, default=None)
    p_odtw = sub.add_parser("odtworz", help="odtworzenie oceny wymogów w kopii bazy bez agenta")
    p_odtw.add_argument("--kopia", required=True, type=pathlib.Path)
    p_odtw.add_argument("--wymogi", required=True, type=pathlib.Path)
    p_odtw.add_argument("--oceny", required=True, type=pathlib.Path)
    p_odtw.add_argument("--koszyki", required=True, type=pathlib.Path)
    p_odtw.add_argument("--katalog-v2", required=True, type=pathlib.Path)
    p_odtw.add_argument("--bez-dubli", action="store_true", help="wyłącz dziedziczenie oceny dubla (uzyj_oceny_dubla = false)")
    p_odtw.add_argument("--raport-json", type=pathlib.Path, default=None)
    args = parser.parse_args(argv)
    if args.polecenie == "przelicz":
        wymogi = json.loads(args.wymogi.read_text(encoding="utf-8"))
        for linia in linie(przelicz(wymogi, args.oceny)):
            print(linia)
        return 0
    if args.polecenie == "ocen":
        return _wykonaj_ocen(args)
    if args.polecenie == "odtworz":
        return _wykonaj_odtworz(args)
    roznica = sprawdz_polecenie(args.wzor, args.wymogi, args.katalog_v2, args.koszyki)
    if roznica is None:
        print("zgodne poza linią ➖")
        return 0
    print(roznica)
    return 1


if __name__ == "__main__":
    sys.exit(main())
