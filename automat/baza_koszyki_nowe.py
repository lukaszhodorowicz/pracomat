"""Synchronizuje ułożone koszyki z bazą faktów, zachowując katalog i numery zdań."""

from __future__ import annotations

import argparse
import json
from contextlib import nullcontext
from pathlib import Path

from automat import baza_koszyki as bieg
from automat import baza_koszyki_kontrola as kontrola
from automat import baza_koszyki_pochodne as pochodne
from automat import baza_koszyki_zdania as zrodlo
from automat import baza_model
from automat.baza_koszyki_proby import BramaProb, Proby
from automat.baza_koszyki_przypisanie import odpowiedz_kroku, ramka_zdan
from automat.baza_rozmowa_akcje import brama_etapu

ETAP = "baza_koszyki"
PROMPT = "koszyki-nowy-fakt.md"
KROK = "Synchronizacja koszyków"


def _roznice(dane, zapisane):
    aktualne = {z["klucz"]: z for z in zrodlo.zdania(dane)}
    stare_klucze = {z["klucz"] for z in zapisane}
    return {
        "nowe": [z for klucz, z in aktualne.items() if klucz not in stare_klucze],
        "zniknely": [z for z in zapisane if z["klucz"] not in aktualne],
        "zmiana_sekcji": [
            {**z, "sekcja": aktualne[z["klucz"]]["sekcja"]}
            for z in zapisane
            if z["klucz"] in aktualne and z["sekcja"] != aktualne[z["klucz"]]["sekcja"]
        ],
    }


def roznice(dane):
    """Zwraca nowe, zniknięte i przeniesione między sekcjami zdania bez zapisu i bez modelu."""
    cel = Path(dane).expanduser() / "koszyki"
    zapis = bieg.transakcja_synchronizacji(cel)
    zapisane = zapis["zdania"] if zapis is not None else bieg.odczytaj(cel / "zdania.json")
    return _roznice(dane, zapisane)


def _dokoncz_zapis(cel, zdania, wynik):
    bieg.zapisz(cel / "zdania.json", zdania)
    bieg.zapisz(cel / "koszyki.json", wynik)
    (cel / bieg.TRANSAKCJA_SYNCHRONIZACJI).unlink()


def _zapisz(cel, zdania, wynik):
    # Po przerwaniu między podmianami oba pliki można odtworzyć z jednej migawki.
    wynik["skrot_zdan"] = bieg.odcisk(wynik)
    bieg.zapisz(cel / bieg.TRANSAKCJA_SYNCHRONIZACJI, {"zdania": zdania, "koszyki": wynik})
    _dokoncz_zapis(cel, zdania, wynik)


def _pola_dopisania(tematyczne):
    return {"katalog": "\n".join(f"{k['nr']}. {k['nazwa']}: {k['opis']}" for k in tematyczne.values())}


def _usun_i_przenies(zdania, wynik, zmiany, stale):
    zniknely = {z["nr"] for z in zmiany["zniknely"]}
    przeniesione = {z["nr"]: z for z in zmiany["zmiana_sekcji"]}
    zdania[:] = [przeniesione.get(z["nr"], z) for z in zdania if z["nr"] not in zniknely]
    if zniknely:
        for koszyk in wynik["koszyki"]:
            koszyk["zdania"] = [nr for nr in koszyk["zdania"] if nr not in zniknely]
        pochodzenie = stale["osiagniecia"]["z_koszykow"]
        for nr in zniknely:
            pochodzenie.pop(str(nr), None)
    stale["doswiadczenie"].update(pochodne.doswiadczenie(zdania))
    wynik["bez_koszyka"] = bieg.bez_koszyka(zdania, wynik["koszyki"])


def _koszyki(wynik):
    tematyczne = {k["nr"]: k for k in wynik["koszyki"] if k["rodzaj"] == "tematyczny"}
    stale = {k["rodzaj"]: k for k in wynik["koszyki"] if k["rodzaj"] != "tematyczny"}
    return tematyczne, stale


def _dopisanie(zdanie, tematyczne, zapytaj, postep, krok):
    teksty = {zdanie["nr"]: zdanie["tekst"]}
    odpowiedz = odpowiedz_kroku(
        None, krok, PROMPT, _pola_dopisania(tematyczne), teksty,
        lambda odp: kontrola.sprawdz_dopisanie(odp, teksty, len(tematyczne)),
        zapytaj, postep,
    )
    decyzja = odpowiedz["zdania"][0]
    return tematyczne[decyzja["najlepszy_koszyk"]] if decyzja["dopisane"] else None


def _przypisz_fakt(kon, zdanie, zdania, wynik, tematyczne, stale, zapytaj, postep, opcje):
    nr = zdanie["nr"]
    klucz_kroku = f"{KROK}, zdanie {nr} ({zdanie['klucz']})"
    tematyczny = _dopisanie(zdanie, tematyczne, zapytaj, postep, f"{klucz_kroku}, przydział")
    w_doswiadczeniu = pochodne.doswiadczenie([zdanie])["zdania"]
    zrodlowy = tematyczny or (stale["doswiadczenie"] if w_doswiadczeniu else None)
    if zrodlowy is not None:
        odpowiedz = pochodne.osiagniecia_koszyka(
            kon, zrodlowy["nazwa"], [zdanie], krok=f"{klucz_kroku}, osiągnięcie", **opcje,
        )
        if odpowiedz["zdania"]:
            osiagniecia = stale["osiagniecia"]
            osiagniecia["zdania"].append(nr)
            osiagniecia["z_koszykow"][str(nr)] = [zrodlowy["nr"]]

    if tematyczny is not None:
        tematyczny["zdania"].append(nr)
    else:
        stale["wyksztalcenie"]["zdania"].extend(pochodne.wyksztalcenie([zdanie], {})["zdania"])
    zdania.append(zdanie)
    if w_doswiadczeniu:
        stale["doswiadczenie"].update(pochodne.doswiadczenie(zdania))
    wynik["bez_koszyka"] = bieg.bez_koszyka(zdania, wynik["koszyki"])
    wynik["maks_nr"] = nr


class Postep(bieg.Postep):
    """Liczy w pełni zapisane nowe fakty, niezależnie od liczby wywołań modelu."""

    def __init__(self, cel, razem):
        super().__init__(cel)
        self.krok = KROK
        self.razem = razem
        self.zapisane = 0

    def wykonane(self):
        return self.zapisane


def _dopisuj(kon, cel, zdania, wynik, zmiany, postep, brama, db):
    proby = postep.proby = Proby(postep, db, bieg.zapisz)
    tematyczne, stale = _koszyki(wynik)

    def fabryka(kon, etap):
        nonlocal brama, model, wysilek
        if brama is None:
            wybrana, model, wysilek = (
                baza_model.brama_z_pliku(None, etap) if kon is None else brama_etapu(kon, etap)
            )
            brama = BramaProb(wybrana, proby)
        return brama, model, wysilek

    model = wysilek = ""
    if brama is not None:
        brama = BramaProb(brama, proby)

    def zapytaj(prompt, tresc, **opcje):
        wybrana, model, wysilek = fabryka(kon, ETAP)
        odpowiedz, _ = baza_model.wywolaj(wybrana, ETAP, prompt, tresc, model, proby, wysilek, **opcje)
        return odpowiedz

    if zmiany["zniknely"] or zmiany["zmiana_sekcji"]:
        _usun_i_przenies(zdania, wynik, zmiany, stale)
        _zapisz(cel, zdania, wynik)
    opcje = {"stan": proby, "postep": postep, "fabryka": fabryka}
    for nowe in zmiany["nowe"]:
        zdanie = {**nowe, "nr": wynik["maks_nr"] + 1}
        _przypisz_fakt(kon, zdanie, zdania, wynik, tematyczne, stale, zapytaj, postep, opcje)
        _zapisz(cel, zdania, wynik)
        postep.zapisane += 1
        postep(postep.krok)


def synchronizuj(kon, dane, *, brama=None, stan_db=None, _pod_blokada=False):
    """Aktualizuje ułożone koszyki i wznawia pracę z zapisanych odpowiedzi modelu."""
    dane = Path(dane).expanduser()
    cel = dane / "koszyki"
    with nullcontext() if _pod_blokada else bieg.blokada(cel):
        zdania, wynik = bieg.migawka(cel)
        if (cel / bieg.TRANSAKCJA_SYNCHRONIZACJI).exists():
            _dokoncz_zapis(cel, zdania, wynik)
        zmiany = _roznice(dane, zdania)
        poprzedni = bieg.stan(dane)
        if not any(zmiany.values()):
            if poprzedni["stan"] != "gotowe" and poprzedni.get("krok", "").startswith(KROK):
                return Postep(cel, 0).zapisz("gotowe")
            return poprzedni

        postep = Postep(cel, len(zmiany["nowe"]))
        postep(KROK)
        kontekst = (
            bieg._dziennik(kon, dane, stan_db)
            if brama is None and zmiany["nowe"] else nullcontext(stan_db)
        )
        try:
            with kontekst as db:
                _dopisuj(kon, cel, zdania, wynik, zmiany, postep, brama, db)
        except (Exception, KeyboardInterrupt, SystemExit) as exc:
            postep.zapisz("błąd", blad=exc)
            raise
        return postep.zapisz("gotowe")


def pokaz(dane):
    """Pokazuje wejścia K5 i wszystkie możliwe wejścia K7 zależne od wyniku K5."""
    dane = Path(dane).expanduser()
    zdania, wynik = bieg.migawka(dane / "koszyki")
    zmiany = _roznice(dane, zdania)
    tematyczne, stale = _koszyki(wynik)
    print(json.dumps(zmiany, ensure_ascii=False, indent=2))
    for nr, zdanie in enumerate(zmiany["nowe"], wynik["maks_nr"] + 1):
        tresc = {nr: zdanie["tekst"]}
        print(f"\n=== Zdanie {nr}, przydział ===")
        print(baza_model.system_prompt(PROMPT, pola_promptu=_pola_dopisania(tematyczne)))
        print(ramka_zdan(tresc))
        mozliwe = list(tematyczne.values())
        if pochodne.doswiadczenie([zdanie])["zdania"]:
            mozliwe.append(stale["doswiadczenie"])
        else:
            print("Bez przydziału tematycznego krok osiągnięć jest pomijany.")
        for koszyk in mozliwe:
            print(f"\n=== Zdanie {nr}, osiągnięcie przy źródle {koszyk['nr']} ===")
            print(baza_model.system_prompt(pochodne.PROMPT, pola_promptu=pochodne.pola_osiagniec(koszyk["nazwa"])))
            print(ramka_zdan(tresc))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dane", type=Path)
    parser.add_argument("--na-sucho", action="store_true", required=True)
    args = parser.parse_args(argv)
    pokaz(args.dane)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
