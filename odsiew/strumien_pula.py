"""Inicjalizacja, wybór kolejnej oferty i zamknięcie strumieniowego odsiewu dla równoległego cyklu."""

from __future__ import annotations

import datetime
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from automat import polityka_oceny, wybor
from odsiew import (
    kopie,
    kopie_wyniki,
    log,
    model_krok,
    okno,
    opisy,
    opisy_linkedin,
    opisy_nowe,
    raport,
    tryb_zapis,
    ustawienia as ust,
    wiersze as wiersze_mod,
    worek,
)
from odsiew.bramki import firmy_blokowane
from odsiew.model_krok_stan import katalog_panelu, zapisz_stan_panelu
from odsiew.model_pol import klient, szablon as szablon_mod
from odsiew.oferta_rekord import zapisano_pola
from odsiew.przebieg import Bieg
from odsiew.werdykt import DP_TRYB, DP_WYMOG


@dataclass
class KontekstOdsiewu:
    """Wspólny stan kroku odsiewu dla całego równoległego cyklu."""

    bieg: Bieg
    dociagacz_li: opisy_linkedin.Dociagacz
    szablon: dict
    przyklady: list
    pola_szablonu: set
    ocena_polityka: dict
    katalog_stanu: Path | None
    sciezka_modeli: Path | None = None
    wygaszone: int = 0
    limit_ponowien: int = 0
    uzyte_ponowienia: int = 0
    opisy_ok: int = 0
    opisy_blad: int = 0
    bledy_ofert: int = 0
    sprawdzone: int = 0
    strona_fn: object = None
    model_odsiew_fn: object = None
    rozgrzej_fn: object = None
    parametry_serwera_fn: object = None
    przerwa_fn: object = None
    zamek_wzorcow: threading.Lock = field(default_factory=threading.Lock)
    sygnatura_modelu: dict = field(default_factory=dict)
    kopie_model: dict = field(default_factory=dict)
    z_kopii: list = field(default_factory=list)
    koordynator_kopii: object = field(default_factory=lambda: kopie.KOORDYNATOR)
    stan_db: Path | None = None
    bez_kopii: bool = False
    # Równoległy cykl: wspólny zamek zapisu oferty i oferty z błędem zwiadu kanału w tym cyklu (bez nowego werdyktu).
    zamek_oferty: object = None
    kanal_do_ponowienia: object = None


def inicjalizuj_odsiew(
    magazyn,
    kon,
    odsiew_toml: Path,
    config_automatu: Path,
    *,
    na_sucho: bool = False,
    zamek_linkedin=None,
    czujka_toml: Path | None = None,
    limit_ponowien: int = 0,
    sciezka_modeli: Path | None = None,
    strona_fn=None,
    model_odsiew_fn=None,
    rozgrzej_fn=None,
    parametry_serwera_fn=None,
    przerwa_fn=None,
) -> KontekstOdsiewu:
    """Wczytuje konfigurację odsiewu raz przed startem wątków oraz przygotowuje czarną listę, wysłane i wzorce."""
    ust.wczytaj(str(odsiew_toml), sciezka_automatu=str(config_automatu))
    (ust.KATALOG / "logi").mkdir(parents=True, exist_ok=True)
    b = Bieg(dry_run=na_sucho, firmy_ban=firmy_blokowane(), stan_modelu=model_krok.StanModelu())
    for tab in kon.tabele:
        try:
            b.wyslane += magazyn.wiersze_odsiewu(tab, wyslane=True)
        except Exception as e:  # noqa: BLE001 — błąd odczytu nie zatrzymuje odsiewu
            log(f"[duplikaty] tab {tab} padł, bramka pominięta: {str(e)[:100]}")
    wygaszone = 0
    if not na_sucho:
        for tab in kon.tabele:
            try:
                for r in magazyn.wiersze_odsiewu(tab):
                    if worek.w_worku(r) and worek.wiek_dni(r) > ust.DNI_WYGASZENIA:
                        wpis = {
                            "id": r["id"],
                            "Status aplikacji": f"POMINIĘTE {ust.DZIS} (worek DO_POTWIERDZENIA wygasł po {ust.DNI_WYGASZENIA} dniach)",
                            "Powód odsiewu": (r.get("Powód odsiewu") or "") + "\n\nWorek: wygasło bez rozstrzygnięcia",
                        }
                        if not magazyn.zapisz_odsiew(tab, [wpis]):
                            wygaszone += 1
            except Exception as e:  # noqa: BLE001
                log(f"[worek] tab {tab} padł, idę dalej: {str(e)[:120]}")
    szab, przykl = szablon_mod.szablon_i_przyklady(ust)
    try:
        model_pol = klient.ustawienia(sciezka_modeli)
    except klient.BladModelu:
        model_pol = {}
    if not b.stan_modelu.model_nazwa:
        b.stan_modelu.model_nazwa = kopie.nazwa_modelu_serwera(model_pol, parametry_serwera_fn)
    sygn_mod = kopie.sygnatura_modelu(szab, przykl, ust, model_pol, b.stan_modelu.model_nazwa)
    kopie_mod = kopie_wyniki.zbuduj_indeks_modelu(
        kopie_wyniki.wiersze_z_magazynu(magazyn, kon.tabele, ze_statusem=True), sygn_mod
    )
    kat_stanu = None if na_sucho else katalog_panelu(ust)
    stan_db = None if na_sucho else kopie_wyniki.sciezka_stan_db(kon)
    li = opisy_linkedin.Dociagacz(
        limit=ust.PROGI["limit_opisow_linkedin"],
        spij=(lambda _s: None) if przerwa_fn is not None else time.sleep,
        zamek=zamek_linkedin,
        czujka=czujka_toml or ust.CZUJKA_TOML,
    )
    return KontekstOdsiewu(
        bieg=b,
        dociagacz_li=li,
        szablon=szab,
        przyklady=przykl,
        pola_szablonu=set(szab),
        ocena_polityka=polityka_oceny.ustawienia(ust.DANE),
        katalog_stanu=kat_stanu,
        sciezka_modeli=sciezka_modeli,
        wygaszone=wygaszone,
        limit_ponowien=limit_ponowien,
        strona_fn=strona_fn,
        model_odsiew_fn=model_odsiew_fn,
        rozgrzej_fn=rozgrzej_fn,
        parametry_serwera_fn=parametry_serwera_fn,
        przerwa_fn=przerwa_fn,
        sygnatura_modelu=sygn_mod,
        kopie_model=kopie_mod,
        stan_db=stan_db,
    )


def potrzebuje_opisu(row: dict) -> bool:
    """Czy wiersz wymaga pobrania danych ogłoszenia albo dociągnięcia pełnego opisu."""
    if opisy_nowe.nowa(row) or (opisy_nowe.do_ponowienia(row) and opisy._cel_dociagania(row)):
        return True
    if zapisano_pola(row):
        return False
    if not opisy._cel_dociagania(row):
        return False
    return bool(
        opisy._d.zrodlo_wiersza(row)
        or opisy_linkedin.numer_oferty(row)
        or (wiersze_mod.dawniej_uciety_opis(row) and row.get("Job URL"))
    )


def _czy_kandydat(
    tab: int,
    row: dict,
    *,
    czy_nowa,
    okno_godzin: int,
    okno_dni: int,
    przywrocone: set,
    zarezerwowane: set,
    dzis: datetime.date,
    pozwol_ponowienie: bool,
) -> tuple[bool, bool, bool]:
    klucz = (tab, row["id"])
    uciety = wiersze_mod.dawniej_uciety_opis(row)
    if klucz in zarezerwowane and not uciety:
        return False, False, False
    jest_nowa = bool(czy_nowa and czy_nowa(tab, row["id"]))
    triaz = str(row.get("Triaż") or "").strip()
    if not triaz:
        w_ok = jest_nowa or okno.w_oknie(row.get("Pobrano"), okno_godzin) or (
            okno_dni > 0 and wybor.w_oknie({"posted": row.get("Posted"), "pobrano": row.get("Pobrano")}, okno_dni, dzis)
        )
        return w_ok, jest_nowa, False
    if klucz in przywrocone and (not triaz or tryb_zapis.wymaga_ponowienia(row, ust.KANDYDAT, ponow_nieocenione=True)):
        return True, jest_nowa, False
    if pozwol_ponowienie and tryb_zapis.wymaga_ponowienia(row, ust.KANDYDAT, ponow_nieocenione=True):
        if okno_dni > 0 and wybor.w_oknie({"posted": row.get("Posted"), "pobrano": row.get("Pobrano")}, okno_dni, dzis):
            return True, jest_nowa, True
    if uciety:
        return True, jest_nowa, False
    if triaz.startswith("DO_POTWIERDZENIA") and potrzebuje_opisu(row):
        w_ok = jest_nowa or okno.w_oknie(row.get("Pobrano"), okno_godzin) or (
            okno_dni > 0 and wybor.w_oknie({"posted": row.get("Posted"), "pobrano": row.get("Pobrano")}, okno_dni, dzis)
        )
        return w_ok, jest_nowa, False
    return False, False, False


def wybierz_oferte_odsiewu(
    magazyn,
    tabele,
    ctx: KontekstOdsiewu,
    *,
    czy_nowa,
    okno_godzin: int,
    okno_dni: int,
    przywrocone: set,
    zarezerwowane: set,
    przetworzone: set,
    pomin_zalegle: bool = False,
    dzis: datetime.date | None = None,
    pomin=(),
) -> tuple[int, dict, bool] | None:
    """Wybiera następną pojedynczą ofertę do odsiewu: najpierw pobrane w tym cyklu, potem zaległe.

    `pomin` to oferty z błędem zwiadu kanału w bieżącym cyklu; sprawdzane po odczycie wiersza, więc oferta,
    której NIEOCENIONA już widać, jest w nim na pewno (kanał dopisuje ją przed zapisem, pod wspólnym zamkiem).
    """
    dzis = dzis or datetime.date.today()
    pozwol_pon = ctx.uzyte_ponowienia < ctx.limit_ponowien
    zalegly_kandydat = None
    for tab in tabele:
        for row in magazyn.wiersze_odsiewu(tab):
            klucz = (tab, row["id"])
            if klucz in przetworzone or klucz in pomin:
                continue
            brac, jest_nowa, czy_pon = _czy_kandydat(
                tab, row, czy_nowa=czy_nowa, okno_godzin=okno_godzin, okno_dni=okno_dni,
                przywrocone=przywrocone, zarezerwowane=zarezerwowane, dzis=dzis, pozwol_ponowienie=pozwol_pon,
            )
            if not brac:
                continue
            if jest_nowa:
                return tab, row, czy_pon
            if not pomin_zalegle and zalegly_kandydat is None:
                zalegly_kandydat = (tab, row, czy_pon)
    return zalegly_kandydat


def zakoncz_odsiew(ctx: KontekstOdsiewu, magazyn=None, tabele=()) -> None:
    """Zapisuje końcowy stan panelu modelu lokalnego, raport, puls worka i alarmy po wyjściu z pętli."""
    stan = ctx.bieg.stan_modelu
    if not ctx.bieg.dry_run and stan is not None and stan.razem > 0 and not stan.blad:
        zapisz_stan_panelu(ctx.katalog_stanu, "ok", zrobione=stan.zrobione, razem=stan.razem, od_kiedy=stan.od_kiedy)
    if ctx.bieg.dry_run:
        return
    try:
        b = ctx.bieg
        linie = [
            f"🌙 Odsiew równoległy {ust.DZIS}",
            f"Dociąganie opisów: ok {ctx.opisy_ok} (błąd {ctx.opisy_blad})",
            f"Worek DO_POTWIERDZENIA: wygaszone {ctx.wygaszone}",
            *raport.linie_wyniku(b.patches, b.odrzuty, b.kandydaci, b.do_potw, b.pominiete_duplikaty),
        ]
        if b.nieocenione:
            linie.append(f"Nieocenione (model nie dał werdyktu, cykl ponowi triaż): {b.nieocenione}")
        if b.blad_modelu:
            linie.append(f"Błąd modelu lokalnego: {b.blad_modelu}")
        if magazyn is not None and tabele:
            try:
                w_worku = [r for t in tabele for r in magazyn.wiersze_odsiewu(t) if worek.w_worku(r)]
                n_tryb = sum(1 for r in w_worku if str(r.get("Triaż") or "").strip() == DP_TRYB)
                n_wymog = sum(1 for r in w_worku if str(r.get("Triaż") or "").strip() == DP_WYMOG)
                rosnie = worek.zapisz_puls_worka(len(w_worku))
                linie.append(
                    f"\n📦 Worek DO_POTWIERDZENIA: {len(w_worku)} (tryb {n_tryb}, wymóg {n_wymog}, "
                    f"stary worek {len(w_worku) - n_tryb - n_wymog})"
                    + ("\n🚨 ALARM: rośnie trzeci dzień z rzędu — reguły triażu do przeglądu." if rosnie else "")
                )
            except Exception as e:  # noqa: BLE001
                log(f"[puls worka] pominięty: {str(e)[:80]}")
        tekst = "\n".join(linie)
        raport.zapisz_raport(tekst)
        if raport.czy_alarm(tekst):
            raport.powiadom("CV-MATCH ODSIEW — WYMAGA UWAGI\n\n" + tekst)
        raport.wyslij_alarm_ai()
    except Exception as e:  # noqa: BLE001
        log(f"[odsiew] zapis raportu/alarmu pominięty: {type(e).__name__}: {e}")
