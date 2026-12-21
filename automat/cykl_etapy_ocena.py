"""Wątek kroku oceny dopasowania (procent) w równoległym cyklu: raz synchronizuje koszyki i raz robi drugie sprawdzenie."""

from __future__ import annotations

from tempfile import TemporaryDirectory

from automat import logowanie_chatgpt, polityka_oceny, slad
from automat.baza_akcje import dane_kandydata
from automat.cykl_czekanie import CzekanieNaSerwer
from automat.cykl_etap_czujka import brak_bazy_oferty
from automat.cykl_pula_modelu import PraceOfert, wywolaj
from automat.cykl_kolejka import KoordynatorCyklu, blad_kroku
from automat.magazyn import BladMagazynu
from automat.strona_szablon import liczebnik
from odsiew import (
    dopasowanie_magazyn as dop_zapis,
    duble,
    kopie,
    kopie_wyniki,
    log,
    ocena_koszyki_sync as koszyki_sync,
    ocena_uruchom,
    ocena_uruchom_ponowne as ponowne_mod,
    tryb_pracodawcy,
    ustawienia as ust,
    wymogi_magazyn,
    zapis_oceny,
)
from odsiew.ocena_wymogow_drugie import indeks_zdan_z_katalogu
from odsiew.ustawienia import brama_modelu


def _kandydaci_oceny(magazyn, tabele, *, okno_godzin, okno_dni, przywrocone, czy_nowa, przetworzone, uzywaj_dubli,
                     czekaj_na_kanal: bool = False):
    """Oferty do procentu; z nieznanym trybem czekają na koniec szukania adresu (tryb ze strony pracodawcy)."""
    wiersze = {tab: magazyn.wiersze_odsiewu(tab) for tab in tabele}
    cele = ocena_uruchom._cele(wiersze, None, okno_dni=okno_dni, godziny=okno_godzin, przywrocone=przywrocone)
    cele = [(t, w) for t, w in cele if (t, w["id"]) not in przetworzone
            and not (czekaj_na_kanal and tryb_pracodawcy.czeka_na_kanal_trybu(w))]
    cele.sort(key=lambda tw: (not bool(czy_nowa and czy_nowa(tw[0], tw[1]["id"])), bool(uzywaj_dubli and ocena_uruchom._ma_dopisek(tw[1]))))
    return cele


def _opis_oceny(liczby: dict, pola_sync: dict, powod: str = "", z_kopii: list[str] | None = None) -> str:
    czesci = []
    if powod:
        czesci.append(powod)
    if dop := pola_sync.get("dopisane_zdania", 0):
        czesci.append(f"dopisano do koszyków: {dop} {liczebnik(dop, 'zdanie', 'zdania', 'zdań')}")
    czesci.append(f"oceniono: {liczby['ocenione']}, bez procentu: {liczby['bez_procentu']}")
    if opis_k := kopie.podsumowanie_kopii(z_kopii or []):
        czesci.append(opis_k)
    if liczby["bledy_oceny"]:
        czesci.append(f"błędy oceny: {liczby['bledy_oceny']}")
    if liczby["ponowione_oferty"] or liczby["poprawione_oferty"]:
        czesci.append(f"poprawiono: {liczby['poprawione_wymogi']} wymogów w {liczby['poprawione_oferty']} ofertach")
    tekst = ", ".join(czesci)
    if bk := pola_sync.get("blad_koszykow"):
        return f"{tekst}. {bk}"
    return tekst


def _policz_oferte(
    tab, w, wzorce, katalog, koszyki, wersja, model, brama, punktacja, *,
    klucze_zdan, ocen_fn, hash_ustawien_oceny="",
):
    if ocen_fn is None:
        return ocena_uruchom._policz(
            tab, w, wzorce, katalog, koszyki, wersja, model, brama, punktacja,
            klucze_zdan=klucze_zdan, drugie=True, hash_ustawien_oceny=hash_ustawien_oceny,
        )
    wymogi = ocena_uruchom.jako_lista(wymogi_magazyn.odczytaj(w))
    if not wymogi:
        wynik = dop_zapis.wynik_oceny(wymogi, {}, wersja, model, hash_ustawien_oceny=hash_ustawien_oceny)
        return wynik, dop_zapis.tekst_oceny(wynik), ""
    wzorzec = (
        wzorce.znajdz(
            tab, w["id"], **ocena_uruchom._klucze(w), hash_wymogow=dop_zapis.skrot(wymogi),
            wersja_koszykow=wersja, model=model, hash_ustawien_oceny=hash_ustawien_oceny,
        )
        if wzorce is not None else None
    )
    if wzorzec:
        zrodlo_nr = str((wzorzec.dopasowanie or {}).get("skopiowano_z") or wzorzec.napis)
        wynik = {**wzorzec.dopasowanie, "skopiowano_z": zrodlo_nr}
        return wynik, dop_zapis.tekst_oceny(wynik, zrodlo_nr), zrodlo_nr
    try:
        ocena = wywolaj(ocen_fn, wymogi, koszyki, katalog, model, klucze_zdan=klucze_zdan, drugie_sprawdzenie=True, brama=brama, **punktacja)
        wynik = dop_zapis.wynik_oceny(wymogi, ocena, wersja, model, hash_ustawien_oceny=hash_ustawien_oceny)
    except ocena_uruchom.BladOceny as e:
        wynik = dop_zapis.wynik_oceny(wymogi, {}, wersja, model, blad=e, hash_ustawien_oceny=hash_ustawien_oceny)
    return wynik, dop_zapis.tekst_oceny(wynik), ""


def watek_ocena(cykl, magazyn, koord: KoordynatorCyklu, ust_b, wyniki_krokow: dict, przywrocone_zbior: set) -> None:
    """Liczy dopasowanie (procent) dla gotowych ofert na bieżąco; sync koszyków i drugie sprawdzenie wykonuje raz w cyklu."""
    koord.rozpocznij_krok("ocena")
    serwer = CzekanieNaSerwer(koord, "ocena", cykl.kon)
    czas_pracy = 0.0
    czas_czekania = 0.0
    status, kod, uwagi = "ok", 0, ""
    liczby = {
        "zapisane": 0, "ocenione": 0, "bez_procentu": 0, "bledy_oceny": 0, "duble": 0,
        "ponowione_oferty": 0, "poprawione_oferty": 0, "poprawione_wymogi": 0,
    }
    pola_sync: dict = {}
    przetworzone: set[tuple[int, int]] = set()
    z_kopii: list[str] = []
    stan_db = kopie_wyniki.sciezka_stan_db(cykl.kon)
    try:
        if cykl.a.na_sucho:
            status, kod, uwagi = "na_sucho", 0, "ofert do oceny: 0 (próba na sucho)"
            return
        okno_godzin = cykl.okno_godzin()
        okno_dni = int(cykl.kon.dane.get("okno_dni", 7))
        if ust_b.ocen_wymogi is None and logowanie_chatgpt.wylogowany(ust.brama_modelu.USTAWIENIA["dostawca"]):
            status, kod, uwagi = "pominiety", 0, logowanie_chatgpt.BLOKADA
            return
        dane = dane_kandydata(cykl.kon)
        t_sync = koord.zegar()
        wyrownaj_fn = ust_b.wyrownaj_koszyki or koszyki_sync.wyrownaj
        pola_sync = koszyki_sync.pola_wyniku(wyrownaj_fn(cykl.kon, dane, brama=ust_b.brama_koszyki))
        czas_pracy += max(0.0, koord.zegar() - t_sync)

        uzywaj_dubli = polityka_oceny.ustawienia(ust.DANE)["uzyj_oceny_dubla"]
        punktacja = polityka_oceny.punktacja_wymogow(ust.DANE)
        model = brama_modelu.USTAWIENIA["ocena_wymogow"]
        with TemporaryDirectory(prefix="koszyki-oceny-") as katalog:
            koszyki, wersja, klucze_zdan = ocena_uruchom._koszyki(dane, katalog)
            koord.wersja_koszykow = wersja
            hash_ust = kopie.sygnatura_oceny(wersja, model, punktacja, drugie=True)["hash_ustawien_oceny"]
            wiersze_start = {} if brak_bazy_oferty(cykl.kon) else {tab: kopie_wyniki.wiersze_tabeli_kopii(magazyn, tab) for tab in cykl.kon.tabele}
            wzorce = duble.wczytaj(wiersze_start, wiersze_start.__getitem__, dane=ust.DANE) if uzywaj_dubli else None

            def policz(tab, w):
                kl = kopie.klucz_kopii(w) if wzorce is not None else ""
                try:
                    with kopie.KOORDYNATOR.rezerwuj("ocena", kl):
                        with slad.oferta(tab, w["id"], w.get("Company", "")):
                            wynik, tekst, zrodlo_k = _policz_oferte(
                                tab, w, wzorce, katalog, koszyki, wersja, model, ust_b.brama_oceny, punktacja,
                                klucze_zdan=klucze_zdan, ocen_fn=ust_b.ocen_wymogi, hash_ustawien_oceny=hash_ust,
                            )
                        dopisz = (lambda p, z=zrodlo_k: kopie.dopisz_komunikat_kopii(p, z)) if zrodlo_k else None
                        zapis = zapis_oceny.zapisz_ocene(
                            magazyn, tab, w, wynik, tekst, zamek=koord.zamek_oferty, dopisz_powod=dopisz,
                        )
                        if zapis == zapis_oceny.ZAPISANA:
                            ok_p = int(wynik["stan"] == "ok")
                            if zrodlo_k:
                                log(f"[ocena] {kopie.numer_oferty(tab, w['id'])} — {kopie.komunikat_kopii(zrodlo_k)}")
                                kopie_wyniki.zapisz_historie_kopii(stan_db, tab, w["id"], zrodlo_k, "ocena")
                            elif wzorce is not None and wynik["stan"] in ("ok", "brak_procentu"):
                                wzorce.dodaj(tab, w["id"], ocena_txt=tekst, dopasowanie=wynik, **ocena_uruchom._klucze(w))
                            koord.powiadom_nowe("ocena", z_procentem=ok_p, liczba=1)
                            return wynik["stan"], zrodlo_k
                        return "pominieta", ""
                except (BladMagazynu, brama_modelu.BladModelu):
                    raise  # błąd dostawcy modelu kończy krok statusem „blad”, jak przy liczeniu po kolei
                except Exception as e:  # noqa: BLE001 — błąd jednej oferty nie zatrzymuje kroku
                    log(f"[ocena] tab {tab} #{w['id']} błąd oferty, idę dalej: {type(e).__name__}: {str(e)[:120]}")
                    return "blad", ""

            def podsumuj(rez):
                stan, zrodlo = rez
                liczby["bledy_oceny"] += stan in ("blad", "blad_oceny")
                if stan not in ("blad", "pominieta"):
                    liczby["zapisane"] += 1
                    liczby["ocenione"] += stan == "ok"
                    liczby["bez_procentu"] += stan != "ok"
                if zrodlo:
                    liczby["duble"] += 1
                    z_kopii.append(zrodlo)

            t_etapu = koord.zegar()
            prace = PraceOfert(koord.pula_modelu, po_pracy=lambda: koord.powiadom_nowe("ocena"))
            with slad.bieg("ocena_wymogow", ustawienia=cykl.kon.dane.get("langfuse")), prace:
                try:
                    while not koord.przerwany():
                        v = koord.wersja()
                        for wynik in prace.zbierz(czekaj=len(prace.w_toku) >= prace.limit):
                            podsumuj(wynik)
                        if prace.blad is not None:
                            break
                        czeka_kanal = not koord.zakonczony("kanal")
                        cele = [] if brak_bazy_oferty(cykl.kon) else _kandydaci_oceny(
                            magazyn, cykl.kon.tabele, okno_godzin=okno_godzin, okno_dni=okno_dni,
                            przywrocone=przywrocone_zbior, czy_nowa=koord.czy_z_tego_cyklu,
                            przetworzone=przetworzone, uzywaj_dubli=uzywaj_dubli,
                            czekaj_na_kanal=czeka_kanal,
                        )
                        klucze = set(prace.w_toku.values()) - {""}
                        if klucze:
                            cele = [(t, w) for t, w in cele if kopie.klucz_kopii(w) not in klucze]
                        if not cele:
                            if prace.w_toku and koord.wszystkie_zakonczone(("wymogi", "kanal")):
                                for wynik in prace.zbierz(czekaj=True):
                                    podsumuj(wynik)
                                continue
                            kontynuuj, czekal = koord.czekaj_na_zmiane(v, ("wymogi", "kanal"))
                            czas_czekania += czekal
                            if not kontynuuj and not czeka_kanal and not prace.w_toku:
                                break
                            continue  # po końcu kanału jeszcze jeden przegląd ofert, które na niego czekały
                        tab, w = serwer.kolejnosc(cele)[0]
                        if powod := serwer((tab, w["id"])):
                            status, kod, uwagi = "pominiety", 0, _opis_oceny(liczby, pola_sync, powod, z_kopii)
                            return
                        if serwer.wstrzymana:
                            continue
                        przetworzone.add((tab, w["id"]))
                        wynik = prace.dodaj(policz, tab, w, klucz=kopie.klucz_kopii(w) if wzorce is not None else "")
                        if wynik is not None:
                            podsumuj(wynik)

                    for wynik in prace.dokoncz():
                        podsumuj(wynik)
                except brama_modelu.BladModelu as e:
                    czas_pracy += max(0.0, koord.zegar() - t_etapu - czas_czekania - serwer.czekal_s)
                    status, kod, uwagi = "blad", 1, _opis_oceny(liczby, pola_sync, str(e), z_kopii)
                    return

                czas_pracy += max(0.0, koord.zegar() - t_etapu - czas_czekania - serwer.czekal_s)
                if not koord.przerwany() and not brak_bazy_oferty(cykl.kon) and not koord.ktorys_padl(("wymogi",)):
                    t_pon = koord.zegar() - serwer.czekal_s  # czekanie w drugim sprawdzeniu nie jest pracą
                    wiersze_po = {tab: magazyn.wiersze_odsiewu(tab) for tab in cykl.kon.tabele}
                    ponowne = ponowne_mod.do_ponowienia(wiersze_po, wersja, cykl.kon)
                    if ponowne:
                        indeks = indeks_zdan_z_katalogu(koszyki, katalog, klucze_zdan=klucze_zdan)
                        pon_fn = ust_b.wykonaj_ponowne or ponowne_mod.wykonaj_ponowne
                        opcje = {} if ust_b.wykonaj_ponowne else {"pula": koord.pula_modelu}
                        wyn_pon = pon_fn(magazyn, ponowne, cykl.kon, indeks, wersja, model, ust_b.brama_oceny, punktacja,
                                       sprawdz_serwer=serwer, zamek=koord.zamek_oferty, **opcje)
                        liczby.update(
                            ponowione_oferty=wyn_pon.get("ponowione_oferty", 0),
                            poprawione_oferty=wyn_pon.get("poprawione_oferty", 0),
                            poprawione_wymogi=wyn_pon.get("poprawione_wymogi", 0),
                        )
                        if wyn_pon.get("status") not in ("ok", None):
                            status = wyn_pon["status"]
                            kod = 1 if status == "blad" else 0
                            uwagi = _opis_oceny(liczby, pola_sync, wyn_pon.get("powod", ""), z_kopii)
                            czas_pracy += max(0.0, koord.zegar() - serwer.czekal_s - t_pon)
                            return
                    czas_pracy += max(0.0, koord.zegar() - serwer.czekal_s - t_pon)
        if koord.ktorys_padl(("wymogi",)):
            status, kod = "zalezny", "-"
            uwagi = _opis_oceny(liczby, pola_sync, "zależny: wymogi padły", z_kopii)
        else:
            status, kod, uwagi = "ok", 0, _opis_oceny(liczby, pola_sync, z_kopii=z_kopii)
    except (Exception, SystemExit) as e:  # noqa: BLE001
        kod, uwagi = blad_kroku(e)
        status = "blad"
    finally:
        koord.zapisz_wynik_kroku(cykl, wyniki_krokow, "ocena", status, kod, uwagi, czas_pracy, czas_czekania + serwer.czekal_s)
