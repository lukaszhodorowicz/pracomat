"""Porównanie decyzji z wartości modelu i zasady dowodu z krokiem 8 prototypu ofert (bin/porownaj-model-decyzje.py).

Wzorzec to wynik prototypu `odsiew-k8.json`: przy każdej ofercie wartości modelu (`krok8_wartosci`), rekord oferty i oceny
kroku 8. Dla każdej oceny kroku 8 liczy `model_dowod.ocena_modelu` na tym samym rekordzie i wartościach, z ustawieniami
prototypu przetłumaczonymi na ustawienia konta w pamięci (`skrypt_ustawienia`). Porównuje pary (kryterium, decyzja)
i zmiany zasady dowodu (`decyzja_modelu` → „nie wiem”). Kod 0 tylko przy braku różnic.
"""

import argparse
import json
import tomllib
from collections import Counter
from pathlib import Path

from odsiew import skrypt_ustawienia
from odsiew.model_dowod import ocena_modelu
from odsiew.skrypt_ocena import SILA

KROK_PROTOTYPU = 8


def porownaj(pozycje):
    """{liczniki, zmiany_dowodu, liczniki_wzorca, zmiany_wzorca, roznice} dla ocen kroku 8 prototypu."""
    liczniki, zmiany, liczniki_w, zmiany_w, roznice = Counter(), Counter(), Counter(), Counter(), []
    for s in pozycje:
        if "krok8_wartosci" not in s:
            continue
        rekord, wartosci = s["rekord"], s["krok8_wartosci"]
        for wz in (o for o in s.get("odsiew", []) if o.get("krok") == KROK_PROTOTYPU):
            nasza = ocena_modelu(wz["kryterium"], wartosci, rekord)
            liczniki[nasza["decyzja"]] += 1
            liczniki_w[wz["decyzja"]] += 1
            if "decyzja_modelu" in nasza:
                zmiany[nasza["kryterium"], nasza["decyzja_modelu"]] += 1
            if "decyzja_modelu" in wz:
                zmiany_w[wz["kryterium"], wz["decyzja_modelu"]] += 1
            if (nasza["decyzja"], nasza.get("decyzja_modelu")) != (wz["decyzja"], wz.get("decyzja_modelu")):
                roznice.append({"oferta": rekord["oferta"], "kryterium": wz["kryterium"],
                                "nasza": nasza["decyzja"], "nasza_modelu": nasza.get("decyzja_modelu"),
                                "wzorzec": wz["decyzja"], "wzorzec_modelu": wz.get("decyzja_modelu"),
                                "powod": nasza["powod"], "powod_wzorca": wz["powod"]})
    return {"liczniki": liczniki, "zmiany_dowodu": zmiany, "liczniki_wzorca": liczniki_w,
            "zmiany_wzorca": zmiany_w, "roznice": roznice}


def _liczniki(c):
    return f"{sum(c.values())} decyzji (" + ", ".join(f"{d}: {c[d]}" for d in SILA if c[d]) + ")"


def _zmiany(c):
    return ", ".join(f"{k}: {d} → nie wiem ×{n}" for (k, d), n in sorted(c.items())) or "brak"


def raport(wynik):
    """Wiersze wydruku: liczniki, zmiany zasady dowodu i każda różnica."""
    linie = [f"kod: {_liczniki(wynik['liczniki'])}; zasada dowodu: {_zmiany(wynik['zmiany_dowodu'])}",
             f"prototyp: {_liczniki(wynik['liczniki_wzorca'])}; zasada dowodu: {_zmiany(wynik['zmiany_wzorca'])}",
             f"różnic: {len(wynik['roznice'])}"]
    for r in wynik["roznice"]:
        linie.append(f"  {r['oferta']} · {r['kryterium']}: kod {r['nasza']} (model {r['nasza_modelu']}), "
                     f"prototyp {r['wzorzec']} (model {r['wzorzec_modelu']}) | kod: {r['powod']} | prototyp: {r['powod_wzorca']}")
    return linie


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--wzorzec", required=True, help="wynik kroku 8 prototypu (odsiew-k8.json)")
    a.add_argument("--ustawienia-prototypu", help="odsiew-prototypu.toml; bez pliku domyślne ustawienia konta")
    arg = a.parse_args(argv)
    proto = tomllib.loads(Path(arg.ustawienia_prototypu).read_text(encoding="utf-8")) if arg.ustawienia_prototypu else {}
    skrypt_ustawienia.zastosuj(skrypt_ustawienia.z_prototypu(proto), skrypt_ustawienia.kandydat_z_prototypu(proto))
    pozycje = json.loads(Path(arg.wzorzec).read_text(encoding="utf-8"))["oferty"]
    wynik = porownaj(pozycje)
    print("\n".join(raport(wynik)))
    return 0 if not wynik["roznice"] else 1
