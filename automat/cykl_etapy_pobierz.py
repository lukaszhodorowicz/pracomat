"""Wątki równoległego cyklu: odsiew (z dociąganiem opisów i natychmiastowym werdyktem) oraz szukanie adresu wysyłki (kanał)."""

from __future__ import annotations

from pathlib import Path

from automat import logowanie_chatgpt, pamiec_tablic, przelicz_pytania_trybu, slad, spor_kanalu, tryb_spor
from automat import zwiad_pamieci
from automat.cykl_etap_czujka import brak_bazy_oferty
from automat import polityka_oceny
from automat.cykl_pula_modelu import PraceOfert, wywolaj
from automat.cykl_kolejka import KoordynatorCyklu, blad_kroku
from automat.magazyn import BladMagazynu
from odsiew import kanal_uruchom, kopie, kopie_wyniki, log, model_krok_stan, opisy_linkedin, strumien, tryb_pracodawcy, ustawienia as ust


def watek_odsiew(cykl, magazyn, ctx: strumien.KontekstOdsiewu, koord: KoordynatorCyklu, ust_b, wyniki_krokow: dict, przywrocone_zbior: set) -> None:
    """Strumieniowo ocenia oferty po jednej (opis + bramki + skrypt + model lokalny) i od razu zapisuje werdykt."""
    koord.rozpocznij_krok("odsiew")
    czas_pracy = 0.0
    czas_czekania = 0.0
    status, kod, uwagi = "ok", 0, ""
    przetworzone: set[tuple[int, int]] = set()
    try:
        if cykl.a.na_sucho:
            status, kod, uwagi = "na_sucho", "-", f"wywołałby odsiew dla ofert z okna nowych (czujka zgłosiła {cykl.nowych_czujka}); model płatny, pomijam"
            return
        okno_godzin = cykl.okno_godzin()
        okno_dni = int(cykl.kon.dane.get("okno_dni", 7))
        kat_stanu = Path(cykl.kon["sciezki.stan_db"]).expanduser().parent
        model_krok_stan.wyczysc_stan_panelu(kat_stanu)
        zarezerwowane = przelicz_pytania_trybu.odczytaj_zarezerwowane(cykl.kon)
        odswiezono_zarezerwowane = False
        ctx.zamek_oferty, ctx.kanal_do_ponowienia = koord.zamek_oferty, koord.kanal_do_ponowienia
        with slad.bieg("odsiew", plik=cykl.a.config, ustawienia=cykl.kon.dane.get("langfuse")):
            while not koord.przerwany():
                v = koord.wersja()
                if not odswiezono_zarezerwowane and koord.zakonczony("pytania_trybu"):
                    zarezerwowane = przelicz_pytania_trybu.odczytaj_zarezerwowane(cykl.kon)
                    odswiezono_zarezerwowane = True
                czujka_padla = koord.ktorys_padl(("czujka",))
                wybor_o = None if brak_bazy_oferty(cykl.kon) else strumien.wybierz_oferte_odsiewu(
                    magazyn, cykl.kon.tabele, ctx,
                    czy_nowa=koord.czy_z_tego_cyklu, okno_godzin=okno_godzin, okno_dni=okno_dni,
                    przywrocone=przywrocone_zbior, zarezerwowane=zarezerwowane - przywrocone_zbior, przetworzone=przetworzone,
                    pomin_zalegle=czujka_padla, pomin=koord.kanal_do_ponowienia,
                )
                if wybor_o is None:
                    kontynuuj, czekal = koord.czekaj_na_zmiane(v, ("czujka", "pytania_trybu"))
                    czas_czekania += czekal
                    if not kontynuuj:
                        break
                    continue
                tab, row, czy_pon = wybor_o
                przetworzone.add((tab, row["id"]))
                t_start = koord.zegar()
                try:
                    wyn, czekal_m = strumien.przetworz_oferte_odsiewu(
                        magazyn, tab, row, ctx, arbiter=koord.arbiter, czy_ponowienie=czy_pon,
                        zarezerwowana=((tab, row["id"]) in zarezerwowane - przywrocone_zbior),
                    )
                    czas_czekania += czekal_m
                    czas_pracy += max(0.0, (koord.zegar() - t_start) - czekal_m)
                    if wyn != "tylko_opis":
                        koord.powiadom_nowe("odsiew", sprawdzone=1 if wyn != "blad_modelu" else 0, liczba=1)
                except BladMagazynu:
                    czas_pracy += max(0.0, koord.zegar() - t_start)
                    raise
                except Exception as e:  # noqa: BLE001 — błąd jednej oferty nie zatrzymuje kroku
                    czas_pracy += max(0.0, koord.zegar() - t_start)
                    ctx.bledy_ofert += 1
                    log(f"[odsiew] tab {tab} #{row['id']} błąd oferty, idę dalej: {type(e).__name__}: {str(e)[:120]}")
        strumien.zakoncz_odsiew(ctx, magazyn, cykl.kon.tabele)
        if ctx.bieg.blad_modelu:
            status, kod = "blad", 1
            uwagi = f"sprawdzone: {ctx.sprawdzone}, w grze: {len(ctx.bieg.kandydaci) + len(ctx.bieg.do_potw)}, odrzucone: {ctx.bieg.odrzuty}; {ctx.bieg.blad_modelu}"
        elif koord.ktorys_padl(("czujka",)):
            status, kod = "zalezny", "-"
            uwagi = f"sprawdzone: {ctx.sprawdzone} (zależny: czujka padła)"
        elif ctx.sprawdzone == 0 and ctx.opisy_ok == 0 and ctx.opisy_blad == 0:
            status, kod, uwagi = "pominiety", "-", "brak ofert do odsiewu"
        else:
            status = "ostrzezenie" if ctx.bledy_ofert else "ok"
            kod = 3 if ctx.bledy_ofert else 0
            uwagi = f"sprawdzone: {ctx.sprawdzone}, w grze: {len(ctx.bieg.kandydaci) + len(ctx.bieg.do_potw)}, odrzucone: {ctx.bieg.odrzuty}"
            if opis_k := kopie.podsumowanie_kopii(ctx.z_kopii):
                uwagi += f", {opis_k}"
            if ctx.bledy_ofert:
                uwagi += f", błędy ofert: {ctx.bledy_ofert}"
    except (Exception, SystemExit) as e:  # noqa: BLE001
        kod, uwagi = blad_kroku(e)
        status = "blad"
    finally:
        uwagi = opisy_linkedin.uwagi_z_miarami(uwagi, ctx.dociagacz_li.podsumowanie() if ctx is not None else "")
        koord.zapisz_wynik_kroku(cykl, wyniki_krokow, "odsiew", status, kod, uwagi, czas_pracy, czas_czekania)


def watek_kanal(cykl, magazyn, koord: KoordynatorCyklu, ust_b, wyniki_krokow: dict, przywrocone_zbior: set) -> None:
    """Równoległy krok szukania adresu wysyłki (kanału): działa obok wymogów, nie wstrzymuje werdyktu odsiewu."""
    koord.rozpocznij_krok("kanal")
    czas_pracy = 0.0
    czas_czekania = 0.0
    status, kod, uwagi = "ok", 0, ""
    przetworzone: set[tuple[int, int]] = set()
    zapisane = odrzucone = nieocenione = bledy = 0
    metryki_trybu: dict = {}
    metryki_kanalu: dict = {}
    z_kopii: list[str] = []
    stan_db = kopie_wyniki.sciezka_stan_db(cykl.kon)
    try:
        if cykl.a.na_sucho:
            status, kod, uwagi = "na_sucho", "-", "próba na sucho (szukanie kanału pominięte)"
            return
        okno_godzin = cykl.okno_godzin()
        okno_dni = int(cykl.kon.dane.get("okno_dni", 7))
        wylogowany = ust_b.zwiad_kanalu is None and logowanie_chatgpt.wylogowany(ust.brama_modelu.USTAWIENIA["dostawca"])
        if wylogowany:
            status, kod, uwagi = "pominiety", "-", logowanie_chatgpt.BLOKADA
            return
        zarezerwowane = przelicz_pytania_trybu.odczytaj_zarezerwowane(cykl.kon)
        odswiezono_zarezerwowane = False
        pamiec_tablic.przygotuj(stan_db, magazyn, cykl.kon.tabele)
        def szukaj(tab, row):
            try:
                zwiad = ust_b.zwiad_kanalu
                return kanal_uruchom.szukaj_kanalu_oferty(
                    magazyn, tab, row, zwiad_fn=(lambda oferta: wywolaj(zwiad, oferta)) if zwiad else None,
                    metryki_trybu=metryki_trybu, zegar=koord.zegar,
                    po_sporze=lambda t, w: tryb_spor.zglos_z_cyklu(cykl.kon, t, w),
                    po_sporze_kanalu=lambda t, w, d: spor_kanalu.zglos_z_cyklu(cykl.kon, t, w, d),
                    tabele=cykl.kon.tabele, stan_db=stan_db, metryki_kanalu=metryki_kanalu,
                    zamek=koord.zamek_oferty, przy_ponowieniu=koord.oznacz_kanal_do_ponowienia,
                )
            except BladMagazynu:
                raise
            except Exception as e:  # noqa: BLE001 — błąd jednej oferty nie zatrzymuje kroku
                log(f"[kanał] tab {tab} #{row['id']} błąd oferty, idę dalej: {type(e).__name__}: {str(e)[:120]}")
                return "blad", ""

        def podsumuj(wynik):
            nonlocal zapisane, odrzucone, nieocenione, bledy
            kat, info = wynik
            zapisane += kat in ("ok", "z_kopii", "odrzut")
            odrzucone += kat == "odrzut"
            nieocenione += kat == "nieoceniona"
            bledy += kat == "blad"
            if kat == "z_kopii":
                z_kopii.append(info)

        uzywaj_kopii = polityka_oceny.ustawienia(ust.DANE)["uzyj_oceny_dubla"]
        t_etapu = koord.zegar()
        prace = PraceOfert(koord.pula_modelu, po_pracy=lambda: koord.powiadom_nowe("kanal", liczba=1))
        with slad.bieg("kanal", ustawienia=cykl.kon.dane.get("langfuse")), prace:
            while not koord.przerwany():
                v = koord.wersja()
                for wynik in prace.zbierz(czekaj=len(prace.w_toku) >= prace.limit):
                    podsumuj(wynik)
                for wynik in prace.dokoncz() if prace.blad is not None else ():
                    podsumuj(wynik)  # po błędzie zapisu bazy kończy trwające oferty i podnosi błąd
                if not odswiezono_zarezerwowane and koord.zakonczony("pytania_trybu"):
                    zarezerwowane = przelicz_pytania_trybu.odczytaj_zarezerwowane(cykl.kon)
                    odswiezono_zarezerwowane = True
                cele = [] if brak_bazy_oferty(cykl.kon) else kanal_uruchom.kandydaci_kanalu(
                    magazyn, cykl.kon.tabele, okno_godzin=okno_godzin, okno_dni=okno_dni,
                    przywrocone=przywrocone_zbior, zarezerwowane=zarezerwowane - przywrocone_zbior,
                    czy_nowa=koord.czy_z_tego_cyklu, przetworzone=przetworzone,
                )
                klucze = set(prace.w_toku.values()) - {""}
                cele = [
                    (tab, row, kl) for tab, row in cele
                    if (kl := kopie.klucz_kopii(row) if uzywaj_kopii else "") not in klucze
                ]
                if not cele:
                    if prace.w_toku and koord.wszystkie_zakonczone(("odsiew", "pytania_trybu")):
                        for wynik in prace.zbierz(czekaj=True):
                            podsumuj(wynik)
                        continue
                    kontynuuj, czekal = koord.czekaj_na_zmiane(v, ("odsiew", "pytania_trybu"))
                    czas_czekania += czekal
                    if not kontynuuj and not prace.w_toku:
                        break
                    continue
                tab, row, kl = cele[0]
                przetworzone.add((tab, row["id"]))
                wynik = prace.dodaj(szukaj, tab, row, klucz=kl)
                if wynik is not None:
                    podsumuj(wynik)
                    koord.powiadom_nowe("kanal", liczba=1)
        czas_pracy = max(0.0, koord.zegar() - t_etapu - czas_czekania)
        if koord.ktorys_padl(("odsiew",)):
            status, kod, uwagi = "zalezny", "-", f"zapisano: {zapisane}, odrzucono: {odrzucone} (zależny: odsiew padł)"
        elif zapisane == 0 and bledy == 0 and nieocenione == 0:
            status, kod, uwagi = "pominiety", "-", "brak ofert bez kanału"
        else:
            status = "ostrzezenie" if (bledy or nieocenione) else "ok"
            kod = 3 if (bledy or nieocenione) else 0
            uwagi = tryb_pracodawcy.uwagi_kanalu(
                zapisane, odrzucone, nieocenione=nieocenione, bledy=bledy, metryki=metryki_trybu,
                opis_kopii=kopie.podsumowanie_kopii(z_kopii), opis_adresow=zwiad_pamieci.opis(metryki_kanalu),
            )
    except (Exception, SystemExit) as e:  # noqa: BLE001
        kod, uwagi = blad_kroku(e)
        status = "blad"
    finally:
        koord.zapisz_wynik_kroku(cykl, wyniki_krokow, "kanal", status, kod, uwagi, czas_pracy, czas_czekania)
