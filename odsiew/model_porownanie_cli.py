"""Izolowane uruchomienie porównania kroku modelu dla zapisanej próby prototypu."""

import argparse
import json
import os
import time
import tomllib
from pathlib import Path
from statistics import mean

from odsiew import skrypt_ustawienia, ustawienia
from odsiew.model_krok import _ocen_kryteria
from odsiew.model_pol import klient, szablon, zapytanie
from odsiew.model_pol.tekst import tekst_dla_modelu
from odsiew.model_porownanie_kroku import porownaj
from odsiew.model_porownanie_zapytan import czytnik_langfuse, czytnik_prototypu, porownaj_zapytania
from odsiew.model_porownanie_raport import zapisz_raport
from odsiew.skrypt_porownanie_calosc import porownaj_wynik_skryptu
from odsiew.skrypt_przebieg import przebieg_skryptu


def _json(plik):
    return json.loads(plik.read_text(encoding="utf-8"))


def _sekrety(plik):
    env = dict(os.environ)
    if plik:
        for linia in plik.read_text(encoding="utf-8").splitlines():
            if "=" in linia and not linia.lstrip().startswith("#"):
                k, v = linia.split("=", 1)
                env[k.strip().removeprefix("export ")] = v.strip().strip("\"'")
    return env


def _bieg(katalog, port, pozycje, zapytania, pola, przyklady):
    config = katalog / "modele-porownania.toml"
    oceny, czasy, bledy_json = {}, {}, {}
    # Plik zakładany wyłącznie raz dla katalogu biegu. Zapis przyrostowy zachowuje wynik przerwanej próby.
    with (katalog / "bieg-B.jsonl").open("x", encoding="utf-8") as dziennik:
        with config.open("x", encoding="utf-8") as plik:
            plik.write(f'[model]\nmodel = "porównanie NuExtract3"\n[model_pol]\nadres = "http://127.0.0.1:{port}"\n')
        start = time.monotonic()
        klient.rozgrzej(zapytanie.przedrostek(pola, przyklady), sciezka=config)
        rozgrzewka = time.monotonic() - start
        dziennik.write(json.dumps({"rozgrzewka_s": rozgrzewka}) + "\n")
        dziennik.flush()
        for p in pozycje:
            if not p["do_modelu"]:
                continue
            id_oferty = p["oferta"]
            start = time.monotonic()
            odp = klient.zapytaj(zapytania[id_oferty], sciezka=config)
            czasy[id_oferty] = time.monotonic() - start
            decyzje, _, wartosci, _, blad = _ocen_kryteria(p["do_modelu"], odp, p["rekord"], pola, ustawienia)
            oceny[id_oferty] = (wartosci, decyzje)
            if blad:
                bledy_json[id_oferty] = blad
            dziennik.write(json.dumps({"oferta": id_oferty, "wartosci": wartosci, "oceny": decyzje,
                                       "blad_json": blad, "sekundy": czasy[id_oferty]}, ensure_ascii=False) + "\n")
            dziennik.flush()
            print(f"{len(oceny)}/{len(zapytania)} · {id_oferty} · {czasy[id_oferty]:.1f} s", flush=True)
    return oceny, {"rozgrzewka_s": rozgrzewka, "srednia_s": mean(czasy.values()), "oferty": len(czasy)}, bledy_json


def _poziom_b(arg, pozycje, wzorce, proto, rekordy, prawda):
    pola, przyklady = szablon.szablon_i_przyklady()
    zapytania = {p["oferta"]: zapytanie.zapytanie(pola, przyklady, tekst_dla_modelu(p["rekord"]))
                 for p in pozycje if p["do_modelu"]}
    env = _sekrety(arg.langfuse_env)
    langfuse = czytnik_langfuse(env) if (env.get("LANGFUSE_HOST") or env.get("LANGFUSE_BASE_URL")) and all(
        env.get(k) for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")
    ) else None
    prototyp = None

    def wzorzec_z_pliku(rekord):
        nonlocal prototyp
        if prototyp is None:
            prototyp = czytnik_prototypu(arg.prototyp, proto, rekordy, arg.szablon_jinja)
        return prototyp(rekord)

    zgodnosc, blad = porownaj_zapytania(zapytania, wzorce, langfuse, wzorzec_z_pliku)
    (arg.wynik / "zapytania-B.json").write_text(json.dumps({"zgodnosc": zgodnosc, "blad_langfuse": blad},
                                                           ensure_ascii=False, indent=2), encoding="utf-8")
    if len(zapytania) != 72 or not all(o["zgodne"] for o in zgodnosc):
        raise ValueError(f"Weryfikacja zapytań B: zgodnych {sum(o['zgodne'] for o in zgodnosc)} z {len(zgodnosc)}. "
                         "Szczegóły w zapytania-B.json.")
    nowe, czasy, bledy_json = _bieg(arg.wynik, arg.port, pozycje, zapytania, pola, przyklady)
    return {**porownaj(pozycje, wzorce, nowe, prawda), "zapytania": zgodnosc, "blad_langfuse": blad,
            "czasy": czasy, "bledy_json": bledy_json}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prototyp", required=True, type=Path, help="katalog zapisanej próby prototypu")
    parser.add_argument("--wynik", required=True, type=Path, help="katalog raportu i dziennika")
    parser.add_argument("--poziom", required=True, choices=["A", "B"])
    parser.add_argument("--port", type=int, help="port osobnego serwera llama.cpp dla poziomu B")
    parser.add_argument("--langfuse-env", type=Path, help="opcjonalny plik zmiennych dostępu do śladów")
    parser.add_argument("--szablon-jinja", type=Path, help="szablon rozmowy, gdy brak tekstu ze śladu")
    arg = parser.parse_args(argv)
    if arg.poziom == "B" and (arg.port in (None, 8904) or not 1 <= arg.port <= 65535):
        parser.error("Poziom B wymaga portu z przedziału 1–65535 innego niż 8904.")
    arg.prototyp = arg.prototyp.resolve()
    arg.wynik = arg.wynik.resolve()
    if arg.wynik.is_relative_to(arg.prototyp) or arg.prototyp.is_relative_to(arg.wynik):
        parser.error("Wskaż katalog wyniku poza katalogiem prototypu.")

    proto = tomllib.loads((arg.prototyp / "odsiew-prototypu.toml").read_text(encoding="utf-8"))
    dane = skrypt_ustawienia.z_prototypu(proto)
    profil = skrypt_ustawienia.kandydat_z_prototypu(proto)
    rekordy = {p["rekord"]["oferta"]: p["rekord"] for p in _json(arg.prototyp / "wynik-krok11.json")}
    k7 = _json(arg.prototyp / "odsiew-k7.json")
    k8 = _json(arg.prototyp / "odsiew-k8.json")
    wzorce = {p["rekord"]["oferta"]: p for p in k8["oferty"]}

    arg.wynik.mkdir(parents=True, exist_ok=True)
    with skrypt_ustawienia.z_ustawieniami(dane, profil):
        skrypt = przebieg_skryptu(rekordy.values())
        linie, roznice_skryptu = porownaj_wynik_skryptu(skrypt, k7)
        pozycje = skrypt["oferty"]
        raport = porownaj(pozycje, wzorce)
        if arg.poziom == "B":
            if roznice_skryptu or raport["roznice"]:
                raise ValueError("Poziom B wymaga zgodności deterministycznej z prototypem.")
            prawda = _json(arg.prototyp / "tryb-100-prawda.json")["prawda"]
            raport = _poziom_b(arg, pozycje, wzorce, proto, rekordy, prawda)

    raport["skrypt"] = linie
    raport["czasy_prototypu"] = {"rozgrzewka_s": 147, "srednia_s": 32.7, "oferty": 72}
    raport["do_modelu"] = sum(bool(p["do_modelu"]) for p in pozycje)
    zapisz_raport(arg.wynik, arg.poziom, raport)
    print(arg.wynik / f"raport-{arg.poziom}.md")
    if arg.poziom == "A":
        return int(bool(roznice_skryptu or raport["roznice"]))
    return int(bool(raport["sprzecznosci_trybu"]))
