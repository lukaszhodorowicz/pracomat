"""Strumieniowy odsiew jednej oferty: dociągnięcie opisu, bramki, skrypt, model lokalny (pod arbitrem) i zapis werdyktu.

Zapisuje werdykt odsiewu i kryteria po każdej ofercie od razu, bez zwiadu kanału (kanał idzie osobnym krokiem równoległym).
Model lokalny pobiera dostęp przez wspólny arbiter (`automat/cykl_kolejka.py`) z priorytetem niższym niż krok wymogów.
"""

from __future__ import annotations

from contextlib import nullcontext

from automat.cykl_kolejka import PRIORYTET_ODSIEW
from odsiew import (
    kopie,
    kopie_wyniki,
    log,
    model_krok,
    oferta_pobranie,
    opisy,
    opisy_linkedin,
    opisy_nowe,
    po_odsiewie,
    skrypt_tabela,
    skrypt_zapis,
    tryb_zapis,
    ustawienia as ust,
)
from odsiew.bramki import duplikat_wyslanego
from odsiew.model_krok_stan import teraz_iso, zapisz_stan_panelu
from odsiew.model_pol import klient, zapytanie
from odsiew.model_pol.tekst import tekst_dla_modelu
from odsiew.nieocenione import NIEOCENIONA, POWOD_MODEL_NIEDOSTEPNY
from odsiew.oferta_rekord import rekord_ujednolicony
from odsiew.skrypt_ocena import ODPADA
from odsiew.skrypt_przebieg import DO_SPRAWDZENIA_STAN, W_GRZE
from odsiew.slad_etapu import czarna_lista, dupel, sledz
from odsiew.strumien_pula import (  # noqa: F401 — publiczny interfejs modułu
    KontekstOdsiewu,
    inicjalizuj_odsiew,
    potrzebuje_opisu,
    wybierz_oferte_odsiewu,
    zakoncz_odsiew,
)
from odsiew.werdykt import DP


def _uzupelnij_opis_oferty(magazyn, tab: int, row: dict, ctx: KontekstOdsiewu) -> dict:
    """Dociąga opis/pola dla pojedynczej oferty i od razu zapisuje je do magazynu."""
    if not potrzebuje_opisu(row):
        return row
    przerwa = ctx.przerwa_fn if ctx.przerwa_fn is not None else opisy._przerwa
    wynik_licznik = {"ok": 0, "blad": 0, "krotkie": 0, "wyczyszczono_triaz": 0}
    patch = None
    if opisy_nowe.nowa(row) or (opisy_nowe.do_ponowienia(row) and opisy._cel_dociagania(row)):
        zr = oferta_pobranie.zrodlo(row)
        pobierz_html = ctx.strona_fn if ctx.strona_fn is not None else oferta_pobranie.strona_dla_zrodla(zr)
        zapytania = []

        def licz(url):
            zapytania.append(url)
            return pobierz_html(url)

        with sledz(tab, row):
            pobrane, patch = oferta_pobranie.pobierz_i_zloz_wpis(
                row, strona=licz, dociagacz=ctx.dociagacz_li, min_opis=opisy._min_opis(row),
                uzupelnij_z_kolumn=lambda: opisy._uzupelnij_z_kolumn(row) if ctx.strona_fn is None else {},
            )
        if pobrane[3]:
            ctx.opisy_blad += 1
        else:
            ctx.opisy_ok += 1
            if patch["Job Description"] != str(row.get("Job Description") or ""):
                opisy_nowe.wyczysc_triaz(tab, row, patch, wynik_licznik)
        if zapytania and not opisy_linkedin.przez_pule(row):  # LinkedIna rozkłada w czasie pula
            przerwa(row)
    else:
        prefiks = "linkedin" if (not opisy._d.zrodlo_wiersza(row) and opisy_linkedin.numer_oferty(row)) else "inny"
        if ctx.strona_fn is not None and prefiks != "linkedin":
            opis_txt = ctx.strona_fn(row.get("Job URL") or "")
        else:
            opis_txt, _ = opisy.opis_dla(row, ctx.dociagacz_li) if prefiks == "linkedin" else opisy.opis_dla(row)
        if opis_txt is not None:
            patch = {"id": row["id"], "Job Description": opis_txt}
            opisy_nowe.wyczysc_triaz(tab, row, patch, wynik_licznik)
            ctx.opisy_ok += 1
        else:
            ctx.opisy_blad += 1
    if patch:
        if not ctx.bieg.dry_run:
            magazyn.zapisz_odsiew(tab, [patch])
        return {**row, **patch}
    return row


def _model_dla_oferty(tab: int, wiersz: dict, kryteria: list, ctx: KontekstOdsiewu, arbiter):
    """Wywołuje model lokalny dla jednej oferty pod arbitrem albo bierze gotowy wynik kopii."""
    stan = ctx.bieg.stan_modelu
    if not stan.od_kiedy:
        stan.od_kiedy = teraz_iso()
    rekord = rekord_ujednolicony(wiersz, tab)
    uzywaj_kopii = (not ctx.bez_kopii) and ctx.ocena_polityka["uzyj_oceny_dubla"]
    kl = kopie.klucz_kopii(wiersz) if uzywaj_kopii else ""
    with ctx.koordynator_kopii.rezerwuj("model", kl):
        if uzywaj_kopii and kl and not ctx.sygnatura_modelu.get("model"):
            try:
                mp = klient.ustawienia(ctx.sciezka_modeli)
            except klient.BladModelu:
                mp = {}
            if nazwa_s := kopie.nazwa_modelu_serwera(mp, ctx.parametry_serwera_fn):
                stan.model_nazwa = nazwa_s
                ctx.sygnatura_modelu["model"] = nazwa_s
        traf = kopie_wyniki.znajdz_model(wiersz, tab, ctx.kopie_model, ctx.sygnatura_modelu) if (uzywaj_kopii and kl) else None
        if traf is not None:
            oceny, decyzja = model_krok.ocen_z_gotowych_wartosci(kryteria, traf["wartosci"], traf["pewnosc"], rekord, ust)
            wpis = skrypt_zapis.dopisz_oceny(wiersz, oceny, model_krok.KROK)
            wpis = skrypt_zapis.zapisz_model(
                {**wiersz, **wpis}, traf["wartosci"], traf["pewnosc"],
                sygnatura=ctx.sygnatura_modelu, skopiowano_z=traf["zrodlo"],
            )
            ctx.z_kopii.append(traf["zrodlo"])
            log(f"[odsiew] {kopie.numer_oferty(tab, wiersz['id'])} — {kopie.komunikat_kopii(traf['zrodlo'])}")
            if not ctx.bieg.dry_run:
                kopie_wyniki.zapisz_historie_kopii(ctx.stan_db, tab, wiersz["id"], traf["zrodlo"], "odsiew")
            return decyzja, (wpis, oceny, traf["zrodlo"]), 0.0

        stan.razem += 1
        if stan.blad:
            return "blad_modelu", None, 0.0
        pelny_prompt = zapytanie.zapytanie(ctx.szablon, ctx.przyklady, tekst_dla_modelu(rekord))
        zapisz_stan_panelu(ctx.katalog_stanu, "trwa", zrobione=stan.zrobione, razem=stan.razem, od_kiedy=stan.od_kiedy)
        with arbiter.zajmij(PRIORYTET_ODSIEW) as czekal_s:
            try:
                if not stan.rozgrzany:
                    if ctx.rozgrzej_fn is not None:
                        roz = ctx.rozgrzej_fn(zapytanie.przedrostek(ctx.szablon, ctx.przyklady))
                    elif ctx.model_odsiew_fn is None:
                        roz = klient.rozgrzej(zapytanie.przedrostek(ctx.szablon, ctx.przyklady), sciezka=ctx.sciezka_modeli)
                    else:
                        roz = None
                    if isinstance(roz, dict) and roz.get("model"):
                        stan.model_nazwa = klient.nazwa_modelu(roz.get("model"), stan.model_nazwa)
                        ctx.sygnatura_modelu["model"] = stan.model_nazwa
                    stan.rozgrzany = True
                with sledz(tab, wiersz):
                    if ctx.model_odsiew_fn is not None:
                        odp = ctx.model_odsiew_fn(pelny_prompt, sciezka=ctx.sciezka_modeli)
                    else:
                        odp = klient.zapytaj(pelny_prompt, sciezka=ctx.sciezka_modeli)
                    oceny, decyzja, wartosci, pw, blad_json = model_krok._ocen_kryteria(
                        kryteria, odp, rekord, ctx.pola_szablonu, ust
                    )
            except klient.BladModelu as e:
                stan.blad = ctx.bieg.blad_modelu = str(e)
                zapisz_stan_panelu(ctx.katalog_stanu, "blad", zrobione=stan.zrobione, razem=stan.razem,
                                   od_kiedy=stan.od_kiedy, blad=stan.blad)
                return "blad_modelu", None, czekal_s
        if isinstance(odp, dict) and odp.get("model"):
            stan.model_nazwa = klient.nazwa_modelu(odp.get("model"), stan.model_nazwa)
            ctx.sygnatura_modelu["model"] = stan.model_nazwa
        stan.zrobione += 1
        zapisz_stan_panelu(ctx.katalog_stanu, "trwa", zrobione=stan.zrobione, razem=stan.razem, od_kiedy=stan.od_kiedy)
        wpis = skrypt_zapis.dopisz_oceny(wiersz, oceny, model_krok.KROK)
        wpis = skrypt_zapis.zapisz_model({**wiersz, **wpis}, wartosci, pw, blad=blad_json, sygnatura=ctx.sygnatura_modelu)
        if not blad_json and kl:
            kopie_wyniki.zapisz_w_indeksie_modelu(
                ctx.kopie_model, kl, tab, wiersz["id"], wartosci, pw, ctx.sygnatura_modelu
            )
        return decyzja, (wpis, oceny, ""), czekal_s


class _ZwiadKanaluCzeka(Exception):
    """Zwiad kanału tej oferty padł w bieżącym cyklu: werdykt odsiewu nie nadpisuje NIEOCENIONA."""


def _zapisz_werdykt(magazyn, tab: int, wpis: dict, ctx: KontekstOdsiewu) -> None:
    """Zapisuje werdykt pod wspólnym zamkiem cyklu, chyba że kanał oznaczył ofertę do ponowienia w następnym cyklu."""
    with nullcontext() if ctx.zamek_oferty is None else ctx.zamek_oferty:
        if ctx.kanal_do_ponowienia is not None and (tab, wpis["id"]) in ctx.kanal_do_ponowienia:
            raise _ZwiadKanaluCzeka
        magazyn.zapisz_odsiew(tab, [wpis])


def przetworz_oferte_odsiewu(
    magazyn, tab: int, row: dict, ctx: KontekstOdsiewu, *, arbiter, czy_ponowienie: bool = False, zarezerwowana: bool = False
) -> tuple[str, float]:
    """Przetwarza jedną ofertę przez opis, bramki, skrypt, model lokalny i od razu zapisuje werdykt (bez kanału).

    Oferta, której zwiad kanału padł w tym cyklu, zostaje NIEOCENIONA do następnego cyklu (wynik `tylko_opis`).
    """
    try:
        return _przetworz(magazyn, tab, row, ctx, arbiter=arbiter, czy_ponowienie=czy_ponowienie, zarezerwowana=zarezerwowana)
    except _ZwiadKanaluCzeka:
        log(f"[odsiew] tab {tab} #{row['id']}: zwiad kanału czeka na ponowienie w następnym cyklu, werdykt bez zmian")
        return "tylko_opis", 0.0


def _przetworz(
    magazyn, tab: int, row: dict, ctx: KontekstOdsiewu, *, arbiter, czy_ponowienie: bool = False, zarezerwowana: bool = False
) -> tuple[str, float]:
    b = ctx.bieg
    if czy_ponowienie:
        ctx.uzyte_ponowienia += 1
    row = _uzupelnij_opis_oferty(magazyn, tab, row, ctx)
    if zarezerwowana:
        return "tylko_opis", 0.0
    triaz = str(row.get("Triaż") or "").strip()
    if triaz and not tryb_zapis.wymaga_ponowienia(row, ust.KANDYDAT, ponow_nieocenione=True):
        return "tylko_opis", 0.0

    id_wys = dupel(tab, row, b.wyslane, duplikat_wyslanego)
    if id_wys is not None:
        wpis = {"id": row["id"], "Status aplikacji": f"POMINIĘTE {ust.DZIS} (duplikat wysłanego {id_wys})"}
        if not b.dry_run:
            _zapisz_werdykt(magazyn, tab, wpis, ctx)
        b.pominiete_duplikaty += 1
        ctx.sprawdzone += 1
        return "duplikat", 0.0

    with sledz(tab, row):
        traf = czarna_lista(row, b.firmy_ban)
    if traf:
        wpis = {
            "id": row["id"],
            "Status aplikacji": f"ODRZUCONE {ust.DZIS} (czarna lista pracodawców: {traf[0]})",
            "Triaż": "ODRZUC",
            "Powód odsiewu": f"pracodawca na czarnej liście: {traf[0]}\n{traf[1]}",
        }
        if not b.dry_run:
            _zapisz_werdykt(magazyn, tab, wpis, ctx)
        b.odrzuty += 1
        ctx.sprawdzone += 1
        return "odrzut", 0.0

    status, wpis_skr, oceny_skr = skrypt_tabela._wynik(tab, row, bez_kopii=ctx.bez_kopii)
    if status == DO_SPRAWDZENIA_STAN:
        wpis = {
            **wpis_skr, "Triaż": DP,
            "Powód odsiewu": (
                "brak/za krótki opis — oceń ręcznie\nCYTAT: ogłoszenie nie ma treści w bazie\n"
                "ZADANIE: dociągnij pełny opis z adresu oferty"
            ),
        }
        if not b.dry_run:
            _zapisz_werdykt(magazyn, tab, wpis, ctx)
        ctx.sprawdzone += 1
        return "za_krotki", 0.0
    if status != W_GRZE:
        wpis = skrypt_zapis.odrzucenie(wpis_skr, oceny_skr, ust.DZIS)
        if not b.dry_run:
            _zapisz_werdykt(magazyn, tab, wpis, ctx)
        b.odrzuty += 1
        ctx.sprawdzone += 1
        return "odrzut", 0.0

    row_po = {**row, **wpis_skr}
    czekal_model_s = 0.0
    kryt = model_krok.otwarte(row_po)
    if kryt:
        decyzja, dane_m, czekal_model_s = _model_dla_oferty(tab, row_po, kryt, ctx, arbiter)
        if decyzja == "blad_modelu":
            wpis = {**wpis_skr, "Triaż": NIEOCENIONA, "Powód odsiewu": POWOD_MODEL_NIEDOSTEPNY}
            if not b.dry_run:
                _zapisz_werdykt(magazyn, tab, wpis, ctx)
            b.nieocenione += 1
            return "blad_modelu", czekal_model_s
        wpis_mod, oceny_mod, zrodlo_k = dane_m
        wpis_skr = {**wpis_skr, **wpis_mod}
        if decyzja == ODPADA:
            wpis = skrypt_zapis.odrzucenie(wpis_skr, oceny_mod, ust.DZIS, zrodlo="odsiew modelem")
            if zrodlo_k:
                wpis["Powód odsiewu"] = kopie.dopisz_komunikat_kopii(wpis["Powód odsiewu"], zrodlo_k)
            if not b.dry_run:
                _zapisz_werdykt(magazyn, tab, wpis, ctx)
            b.odrzuty += 1
            ctx.sprawdzone += 1
            return "odrzut", czekal_model_s
        row_po = {**row, **wpis_skr}

    o = opisy.pakiet(row_po)
    o[skrypt_zapis.POLE] = wpis_skr[skrypt_zapis.POLE]
    stan_o = skrypt_zapis.odczytaj(o)
    werdykt = po_odsiewie.triaz_po_odsiewie(stan_o)
    powod = po_odsiewie.powod_odsiewu(stan_o)
    with ctx.zamek_wzorcow:
        wpis_w = po_odsiewie.wpis_werdyktu(tab, b, o, werdykt, powod, ctx.ocena_polityka)
    pelny_wpis = {**wpis_skr, **wpis_w}
    if not b.dry_run:
        _zapisz_werdykt(magazyn, tab, pelny_wpis, ctx)
    b.patches.setdefault(tab, []).append(pelny_wpis)
    ctx.sprawdzone += 1
    return "w_grze", czekal_model_s
