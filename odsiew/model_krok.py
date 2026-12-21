"""Krok lokalnego modelu w odsiewie (D-2026-12-12-01, -02, D-2026-12-13-05, -08).

Jeden przebieg lokalnego modelu odczytu pól (NuExtract3) na oferty w stanie „w grze” z otwartymi kryteriami
(„nie wiem” albo „do weryfikacji” po skrypcie): jedna rozgrzewka przedrostka na bieg, potem jedno zapytanie
na ofertę (bez ucinania tekstu), decyzje z zasadą dowodu wyłącznie dla otwartych kryteriów. Wartości 6 pól
i pewność zapisuje pod kluczem `model` w `odsiew_skryptem`.

Awaria modelu (`BladModelu`) nigdy nie odrzuca oferty:
oferty bez wyniku dostają `Triaż` NIEOCENIONA i wracają w kolejnym cyklu. Odpowiedź bez poprawnego JSON daje
otwartym kryteriom tej oferty „nie wiem” z powodem „odpowiedź modelu nieczytelna” i zostawia ofertę w grze.
"""

from __future__ import annotations

import time
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path

from automat import polityka_oceny, slad
from odsiew import kopie, kopie_wyniki, log, skrypt_zapis, ustawienia as ust, wiersze as wiersze_mod
from odsiew.model_decyzje import KRAJ, PENSJA, STANOWISKO, TRYB, UMOWA
from odsiew.model_dowod import ocena_modelu
from odsiew.model_krok_stan import (
    NAZWA_PANELU, PLIK_STANU, katalog_panelu, odczytaj_stan_panelu, teraz_iso as _teraz_iso, zapisz_stan_panelu,
)
from odsiew.model_pol import klient, odczyt, szablon as szablon_mod, zapytanie
from odsiew.model_pol.tekst import tekst_dla_modelu
from odsiew.nieocenione import NIEOCENIONA, POWOD_MODEL_NIEDOSTEPNY
from odsiew.oferta_rekord import rekord_ujednolicony
from odsiew.skrypt_ocena import DO_WERYFIKACJI, NIE_WIEM, ODPADA, ocena, wynik_kroku
from odsiew.skrypt_przebieg import W_GRZE
from odsiew.skrypt_tryb_pracodawcy import KLUCZ_SPORU
from odsiew.slad_etapu import sledz
from odsiew.wiersze import zapisz

KROK = skrypt_zapis.KROK_MODELU
OTWARTE = (NIE_WIEM, DO_WERYFIKACJI)
POWOD_NIECZYTELNA = "odpowiedź modelu nieczytelna"

POLE_KRYTERIUM = {
    TRYB: "work_mode",
    KRAJ: "candidate_allowed_countries",
    UMOWA: "contract_type",
    PENSJA: "salary",
    STANOWISKO: "obszar_roli",
}


@dataclass
class StanModelu:
    """Stan kroku lokalnego modelu współdzielony między tabelami jednego biegu."""

    rozgrzany: bool = False
    blad: str = ""
    zrobione: int = 0
    razem: int = 0
    od_kiedy: str = ""
    model_nazwa: str = ""


@dataclass
class WynikModelu:
    """Wynik kroku lokalnego modelu dla listy wierszy."""

    w_grze: list = field(default_factory=list)
    odrzucone: list = field(default_factory=list)
    nieocenione: list = field(default_factory=list)
    wpisy: dict = field(default_factory=dict)
    z_kopii: dict = field(default_factory=dict)
    blad: str = ""


def otwarte(wiersz) -> list[str]:
    """Kryteria z ostatnią oceną „nie wiem” albo „do weryfikacji” dla oferty „w grze” przed oceną modelem.

    Spór portalu ze stroną pracodawcy (`spor_pracodawcy`) rozstrzyga właściciel, więc nie trafia do modelu."""
    zapis = skrypt_zapis.odczytaj(wiersz)
    if zapis.get("status") != W_GRZE:
        return []
    ost = {}
    for o in zapis.get("odsiew", []):
        ost[o["kryterium"]] = o
    return [
        k for k, o in ost.items()
        if o.get("decyzja") in OTWARTE and o.get("krok") != KROK and not o.get(KLUCZ_SPORU)
    ]


def _pewnosc_pol(odp: dict, pola_szablonu) -> dict:
    """Pewność każdego z pól szablonu z prawdopodobieństw tokenów odpowiedzi serwera."""
    tok = odczyt.tokeny(odp)
    pw = {}
    for pole, od, do, _ in odczyt.zakresy(odp.get("content", "")):
        if pole in pola_szablonu and pole not in pw:
            pw[pole] = odczyt.pewnosc(tok, od, do)
    return pw


def _ustawienia_sladu(ustawienia) -> dict:
    dane = getattr(ustawienia, "DANE", None) or {}
    return {
        "kandydat": getattr(ustawienia, "KANDYDAT", None) or {},
        "odsiew": dane.get("odsiew") or {},
        "odsiew_skrypt": dane.get("odsiew_skrypt") or {},
    }


def _oznacz_nieocenione(wynik: WynikModelu, pozycje: list, powod: str) -> None:
    for wiersz, _ in pozycje:
        wpis = {"id": wiersz["id"], "Triaż": NIEOCENIONA, "Powód odsiewu": powod}
        if skrypt_zapis.POLE in wiersz:
            wpis[skrypt_zapis.POLE] = wiersz[skrypt_zapis.POLE]
        wynik.nieocenione.append(wpis)


def ocena_z_pewnoscia(kryterium, wartosci, rekord, pw, ustawienia=ust) -> dict:
    """Ocena kryterium z wartości modelu z dopisaną w powodzie pewnością jego pola."""
    o = ocena_modelu(kryterium, wartosci, rekord, ustawienia)
    pole = POLE_KRYTERIUM.get(kryterium)
    if pole and (pw or {}).get(pole):
        o = {**o, "powod": f"{o['powod']} | pewność modelu {pw[pole]['min']:.0%}"}
    return o


def ocen_z_gotowych_wartosci(kryteria, wartosci, pw, rekord, ustawienia):
    """Ocenia otwarte kryteria z gotowych wartości modelu (własnych albo z kopii) na danych tej oferty."""
    oceny = [ocena_z_pewnoscia(k, wartosci, rekord, pw, ustawienia) for k in kryteria]
    return oceny, wynik_kroku(oceny)


def _ocen_kryteria(kryteria, odp, rekord, pola_szablonu, ustawienia):
    """Ocenia otwarte kryteria z odpowiedzi serwera (poprawny JSON albo jawnie nieczytelny)."""
    tekst = odp.get("content", "")
    surowe = odczyt.json_z(tekst)
    with slad.obserwacja(
        "Odsiew: model lokalny: kryteria otwarte",
        {"kryteria_otwarte": list(kryteria), "ustawienia": _ustawienia_sladu(ustawienia)},
    ):
        if isinstance(surowe, odczyt.NieczytelnyJSON):
            oceny = [ocena(k, NIE_WIEM, POWOD_NIECZYTELNA, krok=KROK) for k in kryteria]
            wartosci, pw, blad_json = {}, {}, surowe.powod
            decyzja = wynik_kroku(oceny)
        else:
            pw = _pewnosc_pol(odp, pola_szablonu)
            oceny, decyzja = ocen_z_gotowych_wartosci(kryteria, surowe, pw, rekord, ustawienia)
            wartosci, blad_json = surowe, ""
        slad.dane({"oceny": oceny, "wynik_kroku": decyzja, "wartosci": wartosci, "pewnosc": pw})
    return oceny, decyzja, wartosci, pw, blad_json


def _wykonaj_wiersz_modelu(
    wiersz, kryteria, tab, szablon, przyklady, pola_szablonu, ustawienia, stan, sciezka_modeli,
    sygn, indeks, uzywaj_kopii, koord, stan_db,
):
    rekord = rekord_ujednolicony(wiersz, tab)
    kl = kopie.klucz_kopii(wiersz) if uzywaj_kopii else ""
    with koord.rezerwuj("model", kl):
        traf = kopie_wyniki.znajdz_model(wiersz, tab, indeks, sygn) if (uzywaj_kopii and kl) else None
        if traf is not None:
            oceny, decyzja = ocen_z_gotowych_wartosci(kryteria, traf["wartosci"], traf["pewnosc"], rekord, ustawienia)
            wpis = skrypt_zapis.dopisz_oceny(wiersz, oceny, KROK)
            wpis = skrypt_zapis.zapisz_model(
                {**wiersz, **wpis}, traf["wartosci"], traf["pewnosc"], sygnatura=sygn, skopiowano_z=traf["zrodlo"]
            )
            log(f"[model lokalny] {kopie.numer_oferty(tab, wiersz['id'])} — {kopie.komunikat_kopii(traf['zrodlo'])}")
            if stan_db:
                kopie_wyniki.zapisz_historie_kopii(stan_db, tab, wiersz["id"], traf["zrodlo"], "odsiew")
            return wpis, oceny, decyzja, traf["zrodlo"]
        pelny_prompt = zapytanie.zapytanie(szablon, przyklady, tekst_dla_modelu(rekord))
        kontekst = sledz(tab, wiersz) if tab is not None else nullcontext()
        if not stan.rozgrzany:
            roz = klient.rozgrzej(zapytanie.przedrostek(szablon, przyklady), sciezka=sciezka_modeli)
            if isinstance(roz, dict) and roz.get("model"):
                stan.model_nazwa = klient.nazwa_modelu(roz.get("model"), stan.model_nazwa)
                sygn["model"] = stan.model_nazwa
            stan.rozgrzany = True
        with kontekst:
            odp = klient.zapytaj(pelny_prompt, sciezka=sciezka_modeli)
            oceny, decyzja, wartosci, pw, blad_json = _ocen_kryteria(kryteria, odp, rekord, pola_szablonu, ustawienia)
        if isinstance(odp, dict) and odp.get("model"):
            stan.model_nazwa = klient.nazwa_modelu(odp.get("model"), stan.model_nazwa)
            sygn["model"] = stan.model_nazwa
        wpis = skrypt_zapis.dopisz_oceny(wiersz, oceny, KROK)
        wpis = skrypt_zapis.zapisz_model({**wiersz, **wpis}, wartosci, pw, blad=blad_json, sygnatura=sygn)
        if not blad_json and kl:
            kopie_wyniki.zapisz_w_indeksie_modelu(indeks, kl, tab, wiersz["id"], wartosci, pw, sygn)
        return wpis, oceny, decyzja, ""


def krok_modelu(
    wiersze, ustawienia=ust, *, tab=None, stan: StanModelu | None = None, sciezka_modeli=None,
    zegar=time.monotonic, katalog_stanu: str | Path | None = None, kopie_cache: dict | None = None,
    bez_kopii: bool = False, koordynator=None, stan_db=None,
) -> WynikModelu:
    """Jeden przebieg lokalnego modelu na ofertach „w grze” z otwartymi kryteriami."""
    stan, wynik, do_modelu = stan or StanModelu(), WynikModelu(), []
    for wiersz in wiersze:
        if not skrypt_zapis.w_grze(wiersz):
            continue
        if kryt := otwarte(wiersz):
            do_modelu.append((wiersz, kryt))
        else:
            wynik.w_grze.append(wiersz)
    if not do_modelu:
        return wynik

    kat = katalog_stanu if katalog_stanu is not None else katalog_panelu(ustawienia)
    stan.razem += len(do_modelu)
    stan.od_kiedy = stan.od_kiedy or _teraz_iso()
    if stan.blad:
        wynik.blad = stan.blad
        _oznacz_nieocenione(wynik, do_modelu, POWOD_MODEL_NIEDOSTEPNY)
        return wynik
    try:
        model_pol = klient.ustawienia(sciezka_modeli)
    except klient.BladModelu as e:
        stan.blad = wynik.blad = str(e)
        _oznacz_nieocenione(wynik, do_modelu, POWOD_MODEL_NIEDOSTEPNY)
        zapisz_stan_panelu(kat, "blad", zrobione=stan.zrobione, razem=stan.razem, od_kiedy=stan.od_kiedy, blad=stan.blad)
        return wynik

    szablon, przyklady = szablon_mod.szablon_i_przyklady(ustawienia)
    pola_szablonu = set(szablon)
    uzywaj_kopii = (not bez_kopii) and polityka_oceny.ustawienia(getattr(ustawienia, "DANE", None) or {})["uzyj_oceny_dubla"]
    stan.model_nazwa = stan.model_nazwa or kopie.nazwa_modelu_serwera(model_pol)
    sygn = kopie.sygnatura_modelu(szablon, przyklady, ustawienia, model_pol, stan.model_nazwa)
    indeks = {} if kopie_cache is None else kopie_cache
    koord = kopie.KOORDYNATOR if koordynator is None else koordynator
    zapisz_stan_panelu(kat, "trwa", zrobione=stan.zrobione, razem=stan.razem, od_kiedy=stan.od_kiedy)
    kolejnosc = {w["id"]: i for i, w in enumerate(wiersze)}
    uporzadkuj = lambda: (wynik.w_grze.sort(key=lambda w: kolejnosc.get(w["id"], 0)), wynik)[1]

    for idx, (wiersz, kryteria) in enumerate(do_modelu):
        try:
            wpis, oceny, decyzja, zrodlo_k = _wykonaj_wiersz_modelu(
                wiersz, kryteria, tab, szablon, przyklady, pola_szablonu, ustawienia, stan,
                sciezka_modeli, sygn, indeks, uzywaj_kopii, koord, stan_db,
            )
        except klient.BladModelu as e:
            stan.blad = wynik.blad = str(e)
            _oznacz_nieocenione(wynik, do_modelu[idx:], POWOD_MODEL_NIEDOSTEPNY)
            zapisz_stan_panelu(kat, "blad", zrobione=stan.zrobione, razem=stan.razem, od_kiedy=stan.od_kiedy, blad=stan.blad)
            return uporzadkuj()
        if zrodlo_k:
            wynik.z_kopii[wiersz["id"]] = zrodlo_k
        if decyzja == ODPADA:
            odr = skrypt_zapis.odrzucenie(wpis, oceny, ustawienia.DZIS, zrodlo="odsiew modelem")
            if zrodlo_k:
                odr["Powód odsiewu"] = kopie.dopisz_komunikat_kopii(odr["Powód odsiewu"], zrodlo_k)
            wynik.odrzucone.append(odr)
        else:
            wynik.wpisy[wiersz["id"]] = wpis
            wynik.w_grze.append({**wiersz, **wpis})
        stan.zrobione += 1
        zapisz_stan_panelu(kat, "trwa", zrobione=stan.zrobione, razem=stan.razem, od_kiedy=stan.od_kiedy)
    zapisz_stan_panelu(kat, "ok", zrobione=stan.zrobione, razem=stan.razem, od_kiedy=stan.od_kiedy)
    return uporzadkuj()


def ocen_tabele(table, b, dlugie, wpisy_skryptu, ustawienia=ust):
    """Wykonuje krok lokalnego modelu na ofertach „w grze” po skrypcie i aktualizuje stan biegu `b`."""
    if not dlugie:
        return dlugie
    if b.stan_modelu is None:
        b.stan_modelu = StanModelu()
    if b.kopie_model is None and not b.bez_kopii:
        try:
            mp = klient.ustawienia()
        except klient.BladModelu:
            mp = {}
        szab, przykl = szablon_mod.szablon_i_przyklady(ustawienia)
        b.stan_modelu.model_nazwa = b.stan_modelu.model_nazwa or kopie.nazwa_modelu_serwera(mp)
        sygn = kopie.sygnatura_modelu(szab, przykl, ustawienia, mp, b.stan_modelu.model_nazwa)
        zrodla = [(t, r) for t in ustawienia.TABELE for r in wiersze_mod.pobierz_kopie(t)] if wiersze_mod.MAG else []
        b.kopie_model = kopie_wyniki.zbuduj_indeks_modelu(zrodla, sygn)
    wiersze_z_wynikiem = [{**r, **wpisy_skryptu[r["id"]]} for r in dlugie]
    wynik = krok_modelu(
        wiersze_z_wynikiem, ustawienia, tab=table, stan=b.stan_modelu,
        katalog_stanu="" if b.dry_run else None, kopie_cache=b.kopie_model,
        bez_kopii=b.bez_kopii, stan_db=None if b.dry_run else kopie_wyniki.sciezka_stan_db(ustawienia),
    )
    b.z_kopii_model.extend(wynik.z_kopii.values())
    if wynik.odrzucone:
        b.patches[table].extend({**wpisy_skryptu[w["id"]], **w} for w in wynik.odrzucone)
        b.odrzuty += len(wynik.odrzucone)
    if wynik.nieocenione:
        b.patches[table].extend({**wpisy_skryptu[w["id"]], **w} for w in wynik.nieocenione)
        b.nieocenione += len(wynik.nieocenione)
    if wynik.odrzucone or wynik.nieocenione:
        zapisz(table, b.patches[table][b.zapisane[table]:])
        b.zapisane[table] = len(b.patches[table])
    for oid, wpis in wynik.wpisy.items():
        wpisy_skryptu[oid] = {**wpisy_skryptu[oid], **wpis}
    if wynik.blad:
        b.blad_modelu = wynik.blad
        log(f"[model lokalny] tab {table}: błąd modelu ({wynik.blad}) — {len(wynik.nieocenione)} ofert jako NIEOCENIONA")
    zostaja = {w["id"] for w in wynik.w_grze}
    return [r for r in dlugie if r["id"] in zostaja]
