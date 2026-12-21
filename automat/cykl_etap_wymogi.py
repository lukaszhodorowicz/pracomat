"""Wątek kroku wymogów w równoległym cyklu: model lokalny z pierwszeństwem przed odsiewem i budzenie oceny."""

from __future__ import annotations

import datetime

from automat import konfiguracja, polityka_oceny, ponow_triaz_wynik as wynik_mod, slad, wybor
from automat.cykl_czekanie import CzekanieNaSerwer
from automat.cykl_etap_czujka import brak_bazy_oferty
from automat.cykl_kolejka import KoordynatorCyklu, PRIORYTET_WYMOGI, blad_kroku
from automat.magazyn import BladMagazynu
from automat.magazyn_wspolne import POLE_STATUSU
from odsiew import kopie, kopie_wyniki, log, model_krok, okno, tryb_pracodawcy, ustawienia as ust, wymogi_magazyn, wymogi_uruchom
from odsiew.model_pol import klient, szablon as szablon_mod, zapytanie
from odsiew.nieocenione import nieoceniona
from odsiew.skrypt_zapis import w_grze
from odsiew.slad_etapu import sledz
from odsiew.wymogi_wynik import STAN_OK, STAN_ZA_DLUGIE, WERSJA_ZAPYTANIA, hash_wejscia_tekstu, zloz_wynik


def _kandydaci_wymogow(
    magazyn,
    tabele,
    *,
    okno_godzin: int,
    okno_dni: int,
    przywrocone: set,
    czy_nowa,
    przetworzone: set,
    czekaj_na_kanal: bool = False,
    dzis: datetime.date | None = None,
) -> list[tuple[int, dict]]:
    dzis = dzis or datetime.date.today()
    nowe: list[tuple[int, dict]] = []
    zalegle: list[tuple[int, dict]] = []
    for tab in tabele:
        wiersze = [
            w for w in magazyn.wiersze_odsiewu(tab)
            if (tab, w["id"]) not in przetworzone
            and not str(w.get(POLE_STATUSU) or "").strip()
            and w_grze(w)
            and not nieoceniona(w.get("Triaż"), w.get("Powód odsiewu"))
            and not model_krok.otwarte(w)
            and not (czekaj_na_kanal and tryb_pracodawcy.czeka_na_kanal_trybu(w))
        ]
        do_zrob = wymogi_magazyn.do_zrobienia(
            wiersze, WERSJA_ZAPYTANIA, lambda r, t=tab: hash_wejscia_tekstu(wymogi_uruchom._wejscie(t, r)[0])
        )
        for w in do_zrob:
            klucz = (tab, w["id"])
            jest_nowa = bool(czy_nowa and czy_nowa(tab, w["id"]))
            if jest_nowa:
                nowe.append((tab, w))
            elif (
                okno.w_oknie(w.get("Pobrano"), okno_godzin)
                or klucz in przywrocone
                or (
                    okno_dni > 0
                    and wybor.w_oknie({"posted": w.get("Posted"), "pobrano": w.get("Pobrano")}, okno_dni, dzis)
                    and wynik_mod.gotowa_do_wymogow(w)
                )
            ):
                zalegle.append((tab, w))
    return nowe + zalegle


def _odczytaj_wymogi_oferty(model_pol, model, zapas, prompt, tekst, opis, ust_b):
    slad.wejscie_modelu(prompt)
    licz_tok = ust_b.licz_tokeny or klient.licz_tokeny
    generuj = ust_b.model_wymogi or klient.generuj
    ile_tokenow = licz_tok(prompt, model_pol)
    if ile_tokenow > zapas:
        slad.model(model, {"input_tokens": ile_tokenow})
        wynik = zloz_wynik(None, tekst, opis, model, stan=STAN_ZA_DLUGIE)
        slad.ostrzezenie()
        return wynik
    for _ in range(2):
        try:
            odp = generuj(prompt, model_pol)
        except klient.NieczytelnaOdpowiedz as e:
            odp = {"blad": str(e)}
        wynik = zloz_wynik(odp, tekst, opis, klient.nazwa_modelu(odp.get("model"), model))
        if wynik["stan"] == STAN_OK:
            break
    if wynik["stan"] != STAN_OK:
        slad.ostrzezenie()
    return wynik


def watek_wymogi(cykl, magazyn, koord: KoordynatorCyklu, ust_b, wyniki_krokow: dict, przywrocone_zbior: set) -> None:
    """Wyciąga wymogi z ogłoszeń lokalnym modelem (z pierwszeństwem przed odsiewem) i od razu budzi ocenę."""
    koord.rozpocznij_krok("wymogi")
    serwer = CzekanieNaSerwer(koord, "wymogi", cykl.kon)
    czas_pracy = 0.0
    czas_czekania = 0.0
    status, kod, uwagi = "ok", 0, ""
    zapisane = bledy = bledy_ofert = 0
    z_kopii: list[str] = []
    przetworzone: set[tuple[int, int]] = set()
    stan_db = kopie_wyniki.sciezka_stan_db(cykl.kon)
    uzywaj_kopii = polityka_oceny.ustawienia(ust.DANE)["uzyj_oceny_dubla"]
    try:
        okno_godzin = cykl.okno_godzin()
        okno_dni = int(cykl.kon.dane.get("okno_dni", 7))
        if cykl.a.na_sucho:
            cele = [] if brak_bazy_oferty(cykl.kon) else _kandydaci_wymogow(
                magazyn, cykl.kon.tabele, okno_godzin=okno_godzin, okno_dni=okno_dni,
                przywrocone=przywrocone_zbior, czy_nowa=koord.czy_z_tego_cyklu, przetworzone=przetworzone,
            )
            status, kod, uwagi = "na_sucho", 0, f"ofert do odczytu wymogów: {len(cele)}"
            return
        modele = konfiguracja.modele_plik.znajdz(katalog_obok=cykl.kon.katalog)
        wzor, przyklady = szablon_mod.szablon_i_przyklady_wymogow()
        model_pol = model = kontekst = sygn = None
        rozgrzany = False
        parametry_fn = ust_b.parametry_serwera or klient.parametry_serwera
        generuj_fn = ust_b.model_wymogi or klient.generuj
        with slad.bieg("wymogi", ustawienia=cykl.kon.dane.get("langfuse")):
            while not koord.przerwany():
                v = koord.wersja()
                czeka_kanal = not koord.zakonczony("kanal")
                cele = [] if brak_bazy_oferty(cykl.kon) else _kandydaci_wymogow(
                    magazyn, cykl.kon.tabele, okno_godzin=okno_godzin, okno_dni=okno_dni,
                    przywrocone=przywrocone_zbior, czy_nowa=koord.czy_z_tego_cyklu, przetworzone=przetworzone,
                    czekaj_na_kanal=czeka_kanal,
                )
                if not cele:
                    kontynuuj, czekal = koord.czekaj_na_zmiane(v, ("odsiew", "pytania_trybu", "kanal"))
                    czas_czekania += czekal
                    if not kontynuuj and not czeka_kanal:
                        break
                    continue  # po końcu kanału jeszcze jeden przegląd: oferty z nieznanym trybem już nie czekają
                tab, wiersz = serwer.kolejnosc(cele)[0]
                if powod := serwer((tab, wiersz["id"])):
                    status, kod, uwagi = "pominiety", 0, f"{powod}, zapisano wymogi dla ofert: {zapisane}"
                    return
                if serwer.wstrzymana:
                    continue
                przetworzone.add((tab, wiersz["id"]))
                t_start = koord.zegar()
                try:
                    if model_pol is None:
                        model_pol = klient.ustawienia(modele)
                        model, kontekst = parametry_fn(model_pol)
                        sygn = kopie.sygnatura_wymogow(wzor, przyklady, model, model_pol.get("adres", ""))
                    tekst, opis = wymogi_uruchom._wejscie(tab, wiersz)
                    h_wej = hash_wejscia_tekstu(tekst)
                    kl = kopie.klucz_kopii(wiersz) if uzywaj_kopii else ""
                    czekal_m = 0.0
                    zrodlo_k = ""
                    with kopie.KOORDYNATOR.rezerwuj("wymogi", kl):
                        traf = None
                        if uzywaj_kopii and kl:
                            zrodla = kopie_wyniki.wiersze_z_magazynu(magazyn, cykl.kon.tabele, ze_statusem=True)
                            traf = kopie_wyniki.znajdz_wymogi(wiersz, tab, zrodla, sygn, h_wej)
                        if traf is not None:
                            zrodlo_k, wynik = traf
                        else:
                            prompt = zapytanie.zapytanie(wzor, przyklady, tekst)
                            with koord.arbiter.zajmij(PRIORYTET_WYMOGI) as czekal_m:
                                czas_czekania += czekal_m
                                if not rozgrzany:
                                    rozgrz = generuj_fn(zapytanie.przedrostek(wzor, przyklady), model_pol, rozgrzewka=True)
                                    model = klient.nazwa_modelu(rozgrz.get("model"), model)
                                    sygn["model"] = model
                                    rozgrzany = True
                                with sledz(tab, wiersz), slad.obserwacja(f"Wymogi i pola (NuExtract3 {model})", typ="generation"):
                                    wynik = _odczytaj_wymogi_oferty(
                                        model_pol, model, kontekst - klient.N_PREDICT, prompt, tekst, opis, ust_b
                                    )
                            wynik["hash_szablonu"] = sygn["hash_szablonu"]
                            wynik["adres_modelu"] = sygn["adres_modelu"]
                        pominiete = magazyn.zapisz_odsiew(tab, [{"id": wiersz["id"], **wymogi_magazyn.wpis(wynik)}])
                    czas_pracy += max(0.0, (koord.zegar() - t_start) - czekal_m)
                    if not pominiete:
                        zapisane += 1
                        bledy += int(wynik["stan"] != STAN_OK)
                        if zrodlo_k:
                            z_kopii.append(zrodlo_k)
                            log(f"[wymogi] {kopie.numer_oferty(tab, wiersz['id'])} — {kopie.komunikat_kopii(zrodlo_k)}")
                            kopie_wyniki.zapisz_historie_kopii(stan_db, tab, wiersz["id"], zrodlo_k, "wymogi")
                        koord.powiadom_nowe("wymogi", liczba=1)
                except klient.BladModelu as e:
                    status, kod, uwagi = "blad", 1, f"{e}. Zapisano ofert: {zapisane}"
                    return
                except BladMagazynu:
                    raise
                except Exception as e:  # noqa: BLE001 — błąd jednej oferty nie zatrzymuje kroku
                    bledy_ofert += 1
                    log(f"[wymogi] tab {tab} #{wiersz['id']} błąd oferty, idę dalej: {type(e).__name__}: {str(e)[:120]}")
        dod = f", {opis_k}" if (opis_k := kopie.podsumowanie_kopii(z_kopii)) else ""
        if koord.ktorys_padl(("odsiew", "pytania_trybu")):
            status, kod, uwagi = "zalezny", "-", f"zapisano wymogi dla ofert: {zapisane}{dod} (zależny: krok poprzedni padł)"
        elif zapisane == 0 and bledy_ofert == 0:
            status, kod, uwagi = "pominiety", 0, "brak ofert do odczytu wymogów"
        elif bledy or bledy_ofert:
            status, kod, uwagi = "ostrzezenie", 3, f"zapisano: {zapisane}, wyniki z błędem: {bledy + bledy_ofert}{dod}"
        else:
            status, kod, uwagi = "ok", 0, f"zapisano wymogi dla ofert: {zapisane}{dod}"
    except (Exception, SystemExit) as e:  # noqa: BLE001
        kod, uwagi = blad_kroku(e)
        status = "blad"
    finally:
        koord.zapisz_wynik_kroku(cykl, wyniki_krokow, "wymogi", status, kod, uwagi, czas_pracy, czas_czekania + serwer.czekal_s)
