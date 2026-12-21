"""Kryteria, zwiad kanału i klasyfikacja ofert, które przeszły odsiew."""

from automat import kryteria, polityka_oceny
from automat.polityka_stawki import ustawienia_mapy
from odsiew import kanal_biegu, kopie, kopie_wyniki, log, opisy, raport, skrypt_zapis, tryb_pracodawcy, ustawienia as ust, wiersze as wiersze_mod
from odsiew.model_krok import OTWARTE
from odsiew.nieocenione import NIEOCENIONA
from odsiew.opisy import pakiet
from odsiew.skrypt_tryb_pracodawcy import ODRZUT_TRYBU
from odsiew.slad_etapu import sledz
from odsiew.werdykt import DP_KRYTERIUM, etykieta_worka
from odsiew.wiersze import zapisz
from odsiew.wzorce import DOMYSLNA_OFERTA_DO_POTWIERDZENIA


def _ostatnie_oceny(stan_oferty):
    return {o["kryterium"]: o for o in stan_oferty.get("odsiew", [])}.values()


def triaz_po_odsiewie(stan_oferty, ustawienia=None):
    """Wyznacz wartość kolumny Triaż dla oferty w grze po kroku modelu."""
    dane = ust.DANE if ustawienia is None else ustawienia
    tryb = (dane.get("odsiew") or {}).get("oferta_do_potwierdzenia", DOMYSLNA_OFERTA_DO_POTWIERDZENIA)
    if tryb != "kolejka" and any(o["decyzja"] in OTWARTE for o in _ostatnie_oceny(stan_oferty)):
        return DP_KRYTERIUM
    return "KANDYDAT"


def powod_odsiewu(stan_oferty):
    """Pokaż ostatnie powody otwartych kryteriów i cytaty z ostatnich ocen."""
    oceny = _ostatnie_oceny(stan_oferty)
    powody = [
        f"do potwierdzenia: {o['kryterium']}: {o['powod']}"
        for o in oceny if o["decyzja"] in OTWARTE
    ]
    cytaty = dict.fromkeys(o["cytat"].strip() for o in oceny if o.get("cytat"))
    return "\n".join([
        *(powody or ["odsiew: kryteria z ustawień konta przeszły"]),
        *(f"CYTAT: {cytat}" for cytat in cytaty if cytat),
    ])


def _sklasyfikuj(b, o, werdykt, powod, kanal_info):
    if werdykt == DP_KRYTERIUM:
        b.do_potw.append((o["id"], o["title"][:45], powod[:70], etykieta_worka(werdykt)))
    else:
        b.kandydaci.append((o["id"], o["title"][:45], f'{o["company"][:22]} → {kanal_info}'))
    raport.zbierz_alarm_ai(o)


def _ocen(table, b, o, werdykt, powod, ocen_kandydata, ocena):
    """Ustal kryteria oferty i weź ważny kanał z kopii albo odszukaj go od nowa."""
    uzywaj = ocena["uzyj_oceny_dubla"] and not getattr(b, "bez_kopii", False)
    # Procentu odsiew nie przepisuje: krok oceny bierze go z kopii po sprawdzeniu wymogów, koszyków, modelu i ustawień.
    # Klucz liczy się z surowej treści, tak jak dla wierszy magazynu (`desc` nie ma już znaczników HTML).
    wiersz = {"id": o["id"], "Company": o["company"], "Job Title": o["title"], "Job Description": o.get("_pelny") or o.get("desc") or ""}
    kl = kopie.klucz_kopii(wiersz)
    sygn_kan = kopie.sygnatura_kanalu(ust)
    if uzywaj and kl and kl not in b.kopie_kanal and wiersze_mod.MAG:
        zrodla = [(t, r) for t in ust.TABELE for r in wiersze_mod.pobierz_kopie(t)]
        traf_k = kopie_wyniki.znajdz_kanal(wiersz, table, zrodla, sygn_kan, z_trybem=True)
        if traf_k is not None:
            b.kopie_kanal[kl] = (traf_k[0], traf_k[1]["Kanał"], traf_k[1]["Kanał URL"], traf_k[2])
    if uzywaj and kl and kl in b.kopie_kanal:
        src_nr, kan_val, kan_url, *reszta = b.kopie_kanal[kl]
        tryb_p = reszta[0] if reszta else None
        if src_nr != kopie.numer_oferty(table, o["id"]):
            log(f'[kanał] {kopie.numer_oferty(table, o["id"])} — {kopie.komunikat_kopii(src_nr)}')
            lista_kryt = kryteria.zloz(
                o, ust.KANDYDAT, {}, mapa=ocena["kryteria_mapy"],
                stawka=ustawienia_mapy(o, ust.DANE, ust.DANE_CZUJKI),
            )
            kryt_json = kryteria.zapisz_json(lista_kryt)
            wpis = {
                "id": o["id"], "Triaż": werdykt, "Kanał": kan_val, "Kanał URL": kan_url,
                "Powód odsiewu": kopie.dopisz_komunikat_kopii(powod, src_nr),
            }
            if kryt_json:
                wpis["Kryteria"] = kryt_json
            odpadlo_tryb = False
            if tryb_p:
                w_baz = {**opisy.wiersz_z_pakietu(o), "Powód odsiewu": wpis["Powód odsiewu"]}
                wyn_t = tryb_pracodawcy.zastosuj_na_wierszu(w_baz, table, tryb_p, kandydat=ust.KANDYDAT, dane=ust.DANE, dzis=ust.DZIS)
                wpis.update(wyn_t["wpis"])
                odpadlo_tryb = bool(wyn_t["odpada"])
                if odpadlo_tryb:
                    wpis["Powód odsiewu"] = kopie.dopisz_komunikat_kopii(wpis.get("Powód odsiewu") or "", src_nr)
            wpis.update(skrypt_zapis.zapisz_kanal_meta({**o, **wpis}, sygn_kan, skopiowano_z=src_nr))
            b.z_kopii_kanal.append(src_nr)
            if not b.dry_run:
                kopie_wyniki.zapisz_historie_kopii(kopie_wyniki.sciezka_stan_db(ust), table, o["id"], src_nr, "kanal")
            if odpadlo_tryb:
                b.odrzuty += 1
                return wpis
            _sklasyfikuj(b, o, wpis.get("Triaż", werdykt), wpis.get("Powód odsiewu", powod), kan_val)
            if wpis.get("Triaż", werdykt) == "KANDYDAT":
                b.kand_oferty[o["id"]] = (table, o)
            return wpis

    with sledz(table, o):
        wynik = ocen_kandydata(o, ust.KANDYDAT, werdykt, powod)
    if wynik is None:
        b.nieocenione += 1
        return {"id": o["id"], "Triaż": NIEOCENIONA,
                "Powód odsiewu": "Zwiad kanału czeka na ponowienie"}
    wpis, kanal_info = wynik
    if kanal_info in ("WYGASŁA", "geo BLOKADA"):
        b.odrzuty += 1
        return wpis
    if kopie.kanal_poprawny(wpis.get("Kanał")):
        wpis.update(skrypt_zapis.zapisz_kanal_meta({**o, **wpis}, sygn_kan))
        if kl:
            b.kopie_kanal[kl] = (
                kopie.numer_oferty(table, o["id"]), wpis["Kanał"], wpis.get("Kanał URL", ""),
                skrypt_zapis.tryb_pracodawcy(wpis),
            )
    if kanal_info == ODRZUT_TRYBU:
        b.odrzuty += 1
        return wpis

    _sklasyfikuj(b, o, werdykt, powod, kanal_info)
    if werdykt == "KANDYDAT":
        b.kand_oferty[o["id"]] = (table, o)
    return wpis


def wpis_werdyktu(table, b, o, werdykt, powod, ocena):
    """Zapis werdyktu odsiewu i kryteriów bez szukania kanału (kanał, wymogi i ocena idą osobnymi krokami)."""
    lista_kryt = kryteria.zloz(
        o, ust.KANDYDAT, {}, mapa=ocena["kryteria_mapy"],
        stawka=ustawienia_mapy(o, ust.DANE, ust.DANE_CZUJKI),
    )
    kryt_json = kryteria.zapisz_json(lista_kryt)
    wpis = {"id": o["id"], "Triaż": werdykt, "Powód odsiewu": powod}
    if kryt_json:
        wpis["Kryteria"] = kryt_json
    _sklasyfikuj(b, o, werdykt, powod, "czeka na kanał")
    if werdykt == "KANDYDAT":
        b.kand_oferty[o["id"]] = (table, o)
    return wpis


def ocen_oferty_w_grze(table, b, wiersze, wpisy_skryptu, ocen_kandydata, *, bez_kanalu: bool = False):
    """Zapisuj werdykt po każdej ofercie od razu, żeby przerwany bieg i równoległe kroki widziały wynik natychmiast."""
    ocena = polityka_oceny.ustawienia(ust.DANE)
    for wiersz in wiersze:
        o = pakiet(wiersz)
        zapis = wpisy_skryptu[o["id"]]
        o[skrypt_zapis.POLE] = zapis[skrypt_zapis.POLE]
        stan = skrypt_zapis.odczytaj(o)
        werdykt = triaz_po_odsiewie(stan)
        powod = powod_odsiewu(stan)
        if zrodlo_k := str((stan.get("model") or {}).get("skopiowano_z") or ""):
            powod = kopie.dopisz_komunikat_kopii(powod, zrodlo_k)
        wpis = (
            wpis_werdyktu(table, b, o, werdykt, powod, ocena)
            if bez_kanalu
            else _ocen(table, b, o, werdykt, powod, ocen_kandydata, ocena)
        )
        b.patches[table].append({**zapis, **wpis})
        zapisz(table, b.patches[table][b.zapisane[table]:])
        b.zapisane[table] = len(b.patches[table])
        if not getattr(b, "dry_run", False):  # spór o adres staje się pytaniem dopiero po zapisie wpisu „do potwierdzenia”
            kanal_biegu.zglos_spor(table, {**wiersz, **wpis})
