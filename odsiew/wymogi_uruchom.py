"""Odczytaj wymogi dla ofert po odsiewie lokalnym modelem NuExtract3."""

import argparse
import datetime
import json
import os
import time
import tomllib
from pathlib import Path

from automat import bezpiecznik, konfiguracja, polityka_oceny, slad
from automat.magazyn import BladMagazynu, Magazyn
from automat.magazyn_wspolne import POLE_STATUSU
from odsiew import kopie, kopie_wyniki, log, model_krok, ustawienia as ust, wymogi_magazyn
from odsiew.model_pol import klient, szablon, zapytanie
from odsiew.model_pol.tekst import tekst_dla_modelu
from odsiew.nieocenione import nieoceniona
from odsiew.oferta_rekord import rekord_ujednolicony
from odsiew.skrypt_zapis import w_grze
from odsiew.slad_etapu import sledz
from odsiew.wymogi_wynik import STAN_OK, STAN_ZA_DLUGIE, WERSJA_ZAPYTANIA, hash_wejscia_tekstu, zloz_wynik


def _wejscie(tab, wiersz):
    rekord = rekord_ujednolicony(wiersz, tab)
    return tekst_dla_modelu(rekord), rekord["opis"]


def _pula(magazyn, tabele, tylko_id, *, bez_kopii: bool = False):
    for tab in tabele:
        if tylko_id is not None and not tylko_id.get(tab):
            continue
        wiersze = (
            w for w in magazyn.wiersze_odsiewu(tab)
            if (tylko_id is None or w["id"] in tylko_id[tab])
            and not str(w.get(POLE_STATUSU) or "").strip()
            and w_grze(w) and not nieoceniona(w.get("Triaż"), w.get("Powód odsiewu"))
            and not model_krok.otwarte(w)
        )
        for w in wymogi_magazyn.do_zrobienia(
            wiersze, WERSJA_ZAPYTANIA, lambda r: hash_wejscia_tekstu(_wejscie(tab, r)[0]), bez_kopii=bez_kopii
        ):
            yield tab, w


def _plan(katalog, pula):
    katalog = katalog / "na-sucho"
    katalog.mkdir(parents=True, exist_ok=True)
    chwila = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    plik = katalog / f"wymogi-{chwila}.jsonl"
    with plik.open("w", encoding="utf-8") as f:
        for tab, w in pula:
            wpis = {"id": w["id"], "tytul": w.get("Job Title", "")}
            print(f"{tab}/{w['id']}  {wpis['tytul']}")
            f.write(json.dumps({"etap": "wymogi", "tab": tab, "wpis": wpis}, ensure_ascii=False) + "\n")
    return "na_sucho", 0, f"ofert do odczytu wymogów: {len(pula)}, plan: {plik}"


def _odczytaj(model_pol, model, zapas, prompt, tekst, opis):
    slad.wejscie_modelu(prompt)
    ile_tokenow = klient.licz_tokeny(prompt, model_pol)
    if ile_tokenow > zapas:
        slad.model(model, {"input_tokens": ile_tokenow})
        wynik = zloz_wynik(None, tekst, opis, model, stan=STAN_ZA_DLUGIE)
        slad.dane({"stan": wynik["stan"], "tokeny_zapytania": ile_tokenow, "limit_tokenow": zapas})
        slad.ostrzezenie()
        return wynik

    proby = []
    for _ in range(2):
        try:
            odp = klient.generuj(prompt, model_pol)
        except klient.NieczytelnaOdpowiedz as e:
            odp = {"blad": str(e)}
        wynik = zloz_wynik(odp, tekst, opis, klient.nazwa_modelu(odp.get("model"), model))
        proby.append({"odpowiedz": odp.get("content"), "czas": wynik["czas"],
                      "blad": odp.get("blad") or wynik.get("blad")})
        if wynik["stan"] == STAN_OK:
            break
    slad.dane({"odpowiedz": odp.get("content"), "pewnosc": wynik["pewnosc"], "czas": wynik["czas"],
               "stan": wynik["stan"], "proby": proby})
    if wynik["stan"] != STAN_OK:
        slad.ostrzezenie()
    return wynik


def bieg(magazyn, tabele, *, potok, plik_modeli=None, tylko_id=None, limit=None,
         katalog_planu=None, zegar=time.monotonic, bez_kopii: bool = False,
         koordynator_kopii=None, stan_db=None, uzywaj_kopii: bool = True):
    """Jeden przebieg po wszystkich tabelach, z zapisem po każdej ofercie i współdzieleniem wyników kopii."""
    pula = list(_pula(magazyn, tabele, tylko_id, bez_kopii=bez_kopii))[:limit]
    if katalog_planu is not None:
        return _plan(katalog_planu, pula)
    if not pula:
        return "pominiety", 0, "brak ofert do odczytu wymogów"
    if powod := bezpiecznik.sprawdz(potok):
        return "pominiety", 0, powod

    zapisane = bledy = 0
    z_kopii: list[str] = []
    rozgrzany = False
    kopiowanie = (not bez_kopii) and bool(uzywaj_kopii)
    koord = kopie.KOORDYNATOR if koordynator_kopii is None else koordynator_kopii
    try:
        model_pol = klient.ustawienia(plik_modeli)
        model, kontekst = klient.parametry_serwera(model_pol)
        wzor, przyklady = szablon.szablon_i_przyklady_wymogow()
        sygn = kopie.sygnatura_wymogow(wzor, przyklady, model, model_pol.get("adres", ""))
        for tab, wiersz in pula:
            tekst, opis = _wejscie(tab, wiersz)
            h_wej = hash_wejscia_tekstu(tekst)
            kl = kopie.klucz_kopii(wiersz) if kopiowanie else ""
            with koord.rezerwuj("wymogi", kl):
                traf = None
                if kopiowanie and kl:
                    zrodla = kopie_wyniki.wiersze_z_magazynu(magazyn, tabele, ze_statusem=True)
                    traf = kopie_wyniki.znajdz_wymogi(wiersz, tab, zrodla, sygn, h_wej)
                if traf is not None:
                    zrodlo_nr, wynik = traf
                    pominiete = magazyn.zapisz_odsiew(tab, [{"id": wiersz["id"], **wymogi_magazyn.wpis(wynik)}])
                    if not pominiete:
                        zapisane += 1
                        z_kopii.append(zrodlo_nr)
                        log(f"[wymogi] {kopie.numer_oferty(tab, wiersz['id'])} — {kopie.komunikat_kopii(zrodlo_nr)}")
                        kopie_wyniki.zapisz_historie_kopii(stan_db, tab, wiersz["id"], zrodlo_nr, "wymogi")
                    continue
                if not rozgrzany:
                    rozgrzewka = klient.generuj(zapytanie.przedrostek(wzor, przyklady), model_pol, rozgrzewka=True)
                    model = klient.nazwa_modelu(rozgrzewka.get("model"), model)
                    sygn["model"] = model
                    rozgrzany = True
                prompt = zapytanie.zapytanie(wzor, przyklady, tekst)
                with sledz(tab, wiersz), slad.obserwacja(f"Wymogi i pola (NuExtract3 {model})", typ="generation"):
                    wynik = _odczytaj(model_pol, model, kontekst - klient.N_PREDICT, prompt, tekst, opis)
                wynik["hash_szablonu"] = sygn["hash_szablonu"]
                wynik["adres_modelu"] = sygn["adres_modelu"]
                pominiete = magazyn.zapisz_odsiew(tab, [{"id": wiersz["id"], **wymogi_magazyn.wpis(wynik)}])
                zapisane += 1 - pominiete
                bledy += not pominiete and wynik["stan"] != STAN_OK
    except klient.BladModelu as e:
        return "blad", 1, f"{e}. Zapisano ofert: {zapisane}, bez zapisu: {len(pula) - zapisane}"
    dod = f", {opis_k}" if (opis_k := kopie.podsumowanie_kopii(z_kopii)) else ""
    return ("ostrzezenie", 3, f"zapisano: {zapisane}, wyniki z błędem: {bledy}{dod}") if bledy else (
        "ok", 0, f"zapisano wymogi dla ofert: {zapisane}{dod}"
    )


def _wykonaj(a):
    kon = konfiguracja.wczytaj(a.config_automatu)
    plik = Path(a.config or os.environ.get(ust.ZMIENNA) or
                kon.dane.get("sciezki", {}).get("odsiew") or kon.katalog / "odsiew.toml").expanduser()
    with plik.open("rb") as f:
        dane = tomllib.load(f)
    kon_magazynu = ust._magazyn(dane)
    tylko_id = None
    if a.tylko_id:
        tylko_id = {int(t): {int(i) for i in ids}
                    for t, ids in json.loads(a.tylko_id.read_text(encoding="utf-8")).items()}
    katalog = Path(dane.get("sciezki", {}).get("katalog") or ust.SCIEZKI_DOMYSLNE["katalog"]).expanduser()
    modele = konfiguracja.modele_plik.znajdz(katalog_obok=kon.katalog)
    uzywaj_kopii = polityka_oceny.ustawienia(dane)["uzyj_oceny_dubla"]
    stan_db = None if a.na_sucho else kopie_wyniki.sciezka_stan_db(kon)
    mag = Magazyn(kon_magazynu, tylko_odczyt=a.na_sucho)
    try:
        with slad.bieg("wymogi", ustawienia=kon.dane.get("langfuse")):
            return bieg(mag, kon_magazynu.tabele, potok=kon["potok"], plik_modeli=modele,
                        tylko_id=tylko_id, limit=a.limit, katalog_planu=katalog if a.na_sucho else None,
                        bez_kopii=a.bez_kopii, stan_db=stan_db, uzywaj_kopii=uzywaj_kopii)
    finally:
        if hasattr(mag, "zamknij"):
            mag.zamknij()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", help="plik odsiew.toml")
    ap.add_argument("--config-automatu", help="plik automat.toml")
    ap.add_argument("--tylko-id", type=Path, help="plik JSON z identyfikatorami ofert według tabeli")
    ap.add_argument("--na-sucho", action="store_true", help="zapisz tylko plan, bez modelu i zapisu do bazy")
    ap.add_argument("--bez-kopii", action="store_true", help="licz wskazane oferty od nowa bez wyniku kopii")
    ap.add_argument("--limit", type=int, help="maksymalna liczba ofert w całym biegu")
    ap.add_argument("--wynik-json", type=Path, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.limit is not None and a.limit < 1:
        ap.error("--limit musi być dodatni")
    try:
        status, kod, uwagi = _wykonaj(a)
    except (BladMagazynu, OSError, ValueError, konfiguracja.BladKonfiguracji) as e:
        status, kod, uwagi = "blad", 1, str(e)
    print(f"[wymogi] {status}: {uwagi}", flush=True)
    if a.wynik_json:
        a.wynik_json.write_text(json.dumps({"status": status, "uwagi": uwagi}, ensure_ascii=False), encoding="utf-8")
    return kod


if __name__ == "__main__":
    raise SystemExit(main())
