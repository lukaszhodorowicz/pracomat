"""Strona Teczka oferty (`/oferta/<tab>/<wiersz>`, makieta `docs/wyglad-2026-12/teczka-oferty.html`, spis E05).

Składa cały widok teczki oferty: pasek powrotu, nagłówek z oceną i 6-etapowym paskiem (`oferta_naglowek`),
wymogi ogłoszenia z ocenami (`oferta_wymogi`), dokumenty w zakładkach (`oferta_podglad`), decyzję i wysyłkę
(`oferta_akcje`), kontrolę przed wysłaniem (`oferta_kontrola`), formularz i próbę (`oferta_formularz`),
historię decyzji i koszty (`oferta_historia`) oraz pliki teczki.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

from automat import (
    agent_oferty, oferta_czesci as oc, agent_oferty_wiadomosci as aw, agent_propozycje, dane as dane_mod, odlozone,
    odrzuc_modal, oferta_agent_widok as oaw, oferta_akcje as oa, oferta_brak_linku as obl, oferta_formularz as oform,
    oferta_historia as ohist, oferta_kontrola as ok, oferta_naglowek as onag, oferta_naglowek_wymogi as onw,
    oferta_podglad as op, oferta_rozstrzygniecia as oroz, oferta_tresc, oferta_wybor_linku as owl,
    oferty_filtry as of, oferty_magazyn as om,
    oferty_sekcje as os_, ponow_triaz, ponow_triaz_panel, postep_karta, postep_pisania, powrot, rama, rozstrzygniecia as roz,
    rozstrzygniecia_migracja as rm, stan as st, stan_oferty_opis as opis_stanu, stan_wysylki as sv,
    strona_dubel as sd,
)
from automat.ikony import ikona
from automat.oferta_kanal_karta import karta_zatrzymania_kanalu
from automat.strona_oferta import _oferta_z_biegu
from automat.strona_teczki import akcje_oferty

ZNAKI_KROKU = postep_karta.ZNAKI_KROKU
_postep_wnetrze = postep_karta.postep_wnetrze
_postep = postep_karta.blok_postepu


def _karta_sekcji(tytul: str, ik: str, tresc: str) -> str:
    return (
        f'<section class="cv-card" aria-label="{escape(tytul, quote=True)}">'
        '<div class="card-head"><div class="card-title-row">'
        f'<span class="card-icon">{ikona(ik, 15)}</span>'
        f'<h2 class="card-title">{escape(tytul)}</h2></div></div>'
        f"{tresc}</section>"
    )


def _akcje(w, o: dict, a: dict | None, klucz: str | None, kat: Path | None = None) -> tuple[list, str]:
    """(akcje POST, napis o dublu) wg tych samych reguł co dotychczas."""
    if a and a["stan"] not in (st.NOWA, st.POMINIETA):
        return akcje_oferty(w.s, o, w.poziom, w.milczenie, w.z_panelu, kat=kat, kon=w.kon), ""
    if klucz == "pominiete":
        if str(o.get("powod", "")).startswith("już w toku"):
            return [], ""
        napis, wolno = os_.dubel_blok(w, o, z_aktualizacja=False)
        t = sd.trafienie(w, o)
        if wolno:
            return [("mimo", "napisz mimo to")], napis
        extra = [("aktualizuj", "Zaktualizuj CV")] if (t and t.rodzaj == "cv_napisane") else []
        return [*extra, ("odrzuc", "Odrzuć ofertę")], napis
    if not klucz and om.zajeta(o):
        return [], ""
    napis, wolno = os_.dubel_blok(w, o, z_aktualizacja=False)
    t = sd.trafienie(w, o)
    extra = [("aktualizuj", "Zaktualizuj CV")] if (not wolno and t and t.rodzaj == "cv_napisane") else []
    return ([("napisz", "napisz CV"), ("odrzuc", "Odrzuć ofertę")] if wolno else [*extra, ("odrzuc", "Odrzuć ofertę")]), napis


def strona_oferta(w, tab: int, wiersz: int, zakladka: str = "cv", wroc: str = "") -> str | None:
    """Strona Teczka oferty albo None (404), gdy oferty nie ma w magazynie, w ostatnim biegu ani w stanie automatu.

    `wroc` to adres listy, z której otwarto ofertę (`powrot.bezpieczny`); link powrotu prowadzi tam i nosi nazwę tej listy.
    """
    a = postep_pisania.stan_do_panelu(w.s, w.s.aplikacja(tab, wiersz))
    klucz, z_biegu = _oferta_z_biegu(w, tab, wiersz)
    m = om.oferta(w.kon, tab, wiersz)
    if klucz == "nieocenione" and m and not ponow_triaz.kwalifikuje(m):
        klucz, z_biegu = None, None
    odlozona = odlozone.wpisy(w.s).get((tab, wiersz))
    migawka = odlozone.migawki(w.s).get((tab, wiersz))
    if not (a or z_biegu or m or migawka):
        return None
    if z_biegu:
        o = os_.z_biegu(w, z_biegu)
    elif a:
        o = os_.z_aplikacji(w, a)
    else:
        o = {**(m or migawka), "id": wiersz}
    o = {**(migawka or {}), **(m or {}), **o}

    kat = w.teczki_ofert.get((tab, wiersz))
    z = sv.Wysylki(w.s).ostatnie(tab, wiersz) if a else None
    kroki = w.s.kroki_oferty(tab, wiersz) if a else []
    decyzje = w.s.decyzje_oferty(tab, wiersz)
    dane_kat = dane_mod.katalog(w.kon["sciezki"], w.kon["sciezki.repo"]) if w.kon.dane.get("sciezki") else None
    lista_roz = (
        rm.przenies_teczke(
            kat,
            stan_oferty=a["stan"],
            powod=str(a.get("powod") or ""),
            kroki=kroki,
            dane=dane_kat,
            zapisz=w.aktywna,
        )
        if kat and a and a["stan"] in (st.ZATRZYMANA, st.DECYZJA)
        else None
    )
    akcje, napis_dubla = _akcje(w, o, a, klucz, kat)
    w_toku = postep_pisania.w_toku(w.s, a)
    stan_teraz = a["stan"] if a else ""
    pokaz_postep = w_toku
    zakonczona = stan_teraz in (st.WYSLANA, st.WYSLANA_NIEPOTW, st.ODRZUCONA) or bool(om.zajeta(o))

    opis_st = (
        opis_stanu.opisz(
            a["stan"], str(a.get("powod") or ""), kroki, kat,
            o=o, z=z, dzis=w.dzis_warszawa, zmieniono=str(a.get("zmieniono") or ""),
        )
        if a and a["stan"] not in (st.NOWA, st.POMINIETA)
        else None
    )
    propozycje_agenta = agent_propozycje.oczekujace(w.s, tab=tab, wiersz=wiersz)
    roz_karta = oroz.karta_rozstrzygniec(
        kat, tab, wiersz, w.zn, w.aktywna,
        powod=str((a or {}).get("powod") or ""), powody=w.powody, stan_oferty=stan_teraz,
        lista=lista_roz if (lista_roz is not None and not w.aktywna) else None,
        propozycje=propozycje_agenta,
    )
    prop_karta = oaw.karta_propozycji_oferty(
        propozycje_agenta, tab, wiersz, w.zn, w.aktywna, bez_rozstrzygniec=bool(roz_karta)
    )
    zrodlo_roz = lista_roz if (lista_roz is not None and not w.aktywna) else kat
    wybor_linku = None if (w_toku or zakonczona) else owl.stan_wyboru(zrodlo_roz, a, opis_st, kat)
    decyzje_agenta_karta = oaw.karta_decyzji_oferty(decyzje)
    link_w_postepie = bool(a) and opis_stanu.czy_pokazac_link_w_postepie(a["stan"], a.get("powod") or "")
    if wybor_linku is not None:
        kanal_karta = obl.karta_powtorki(opis_st.powtorka, wroc=wroc) if (opis_st and opis_st.powtorka) else ""
    elif opis_st and opis_st.krok_kanal and not link_w_postepie:
        kanal_karta = karta_zatrzymania_kanalu(opis_st, tab, wiersz, w.zn, w.aktywna, w.powody, jako_karta=True, id_prefiks="oferta-kanal")
    else:
        kanal_karta = obl.karta_ekranu_oferty(opis_st, tab, wiersz, w.zn, w.aktywna, o=o, wroc=wroc)
    zlecone = onw.czy_zlecone(w, o, a)
    zatrzymana_wymogi = onw.czy_zatrzymana_bez_procentu(o, a, zlecone=zlecone)
    czeka_na_decyzje = bool(roz.otwarte(zrodlo_roz, wstrzymuje=True))
    po_zatrzymaniu = (
        "" if w_toku or kanal_karta or wybor_linku is not None or czeka_na_decyzje or zatrzymana_wymogi
        else postep_karta.blok_zatrzymania(w, tab, wiersz, a, "oferta-postep")
    )
    if opis_st and opis_st.krok_kanal and kanal_karta:
        akcje = [(ak, n) for ak, n in akcje if ak != "odrzuc"]
    if zatrzymana_wymogi:
        akcje = [(ak, n) for ak, n in akcje if ak != "pisz_mimo_to"]
    if po_zatrzymaniu and opis_st:
        akcje = [(ak, n) for ak, n in akcje if ak not in opis_st.akcje]

    nag_wymogi = onw.stan_naglowka(o, a, zlecone=zlecone)
    niegotowe = bool(nag_wymogi and nag_wymogi.niegotowe)
    ma_tresc, ogloszenie_html = oferta_tresc.tresc_ogloszenia(m, o, kat)
    portal_nazwa = of.nazwa_portalu(o.get("portal") or of.portal(o))
    naglowek = onag.naglowek_oferty(
        w, o, a, kat, z, klucz, napis_dubla, kroki, opis_st, zlecone=zlecone, wybor_linku=wybor_linku,
    )
    baner_odrz = odrzuc_modal.baner_odrzucenia_oferty(
        w, a, opis_st.co_sie_stalo if opis_st else "", tab, wiersz,
    )
    ocena = oc.blok_wymogow(o, a, zlecone=zlecone, zn=w.zn, aktywna=w.aktywna, dane=dane_kat)
    ponow_przycisk = ponow_triaz_panel.przycisk_karty(w, m, stan_teraz or st.NOWA)
    ponow_wynik = ponow_triaz_panel.wynik_karty(w, m)
    if niegotowe:
        dialog_agenta = (
            agent_oferty.okno(agent_oferty.zawartosc(w.kon, o, int(o["tab"]), int(o["id"])))
            if w.aktywna
            else ""
        )
        lewa = ocena
        prawa = oa.karta_niegotowej(w, o, ponow_przycisk=ponow_przycisk, ponow_wynik=ponow_wynik)
    else:
        zakladki, ma_ogl_w_zak = op.karta_zakladek(
            kat, tab, wiersz, zakladka,
            ogloszenie_html=ogloszenie_html, w_toku=w_toku,
            firma=str(o.get("firma") or ""), portal=portal_nazwa,
            tytul_oferty=str(o.get("tytul") or ""),
            opis_oferty=str(o.get("opis") or ""),
        )
        ogloszenie_karta = "" if ma_ogl_w_zak else _karta_sekcji("Treść ogłoszenia", "file-text", ogloszenie_html)
        zapisana_rozmowa = (
            aw.zapisana_rozmowa(agent_oferty.historia(w.kon, tab, wiersz))
            if (not zakonczona and not ma_tresc)
            else ""
        )
        historia_koszty = ohist.karta_historii_i_kosztow(w, o, tab, wiersz, kroki, decyzje)
        zn_stylu = w.zn if w.aktywna and stan_teraz == st.CV_GOTOWE and not zakonczona and not czeka_na_decyzje else None
        kontrola = ok.karta_kontroli(kat, tab, wiersz, w_toku=w_toku, zn_stylu=zn_stylu)
        formularz_karta = oform.karta_formularza(w, o, a, kat, z, tab, wiersz, wybor_linku=wybor_linku)

        pokaz_agenta = not zakonczona and ma_tresc
        dialog_agenta = (
            agent_oferty.okno(agent_oferty.zawartosc(w.kon, o, int(o["tab"]), int(o["id"])))
            if (pokaz_agenta and w.aktywna)
            else ""
        )
        if odlozona and stan_teraz in ("", st.NOWA, st.POMINIETA) and not om.zajeta(o):
            karta_akcji = oa.karta_odlozonej(w, o, pokaz_agenta=pokaz_agenta)
        else:
            karta_akcji = oa.karta_akcji(
                w, o, a, kat,
                [(ak, n) for ak, n in akcje if ak != "zapytaj"],
                bez_zaloguj=bool(po_zatrzymaniu), opis_st=opis_st, w_toku=w_toku, pokaz_agenta=pokaz_agenta,
                wybor_linku=wybor_linku, ponow_przycisk=ponow_przycisk, ponow_wynik=ponow_wynik,
            )
        lewa = ocena + zakladki + ogloszenie_karta + zapisana_rozmowa + historia_koszty
        prawa = karta_akcji + decyzje_agenta_karta + kontrola + formularz_karta

    tip_powrot = rama.atrybuty_podpowiedzi("Powrót na listę z zachowaniem filtrów i sortowania.", "bottom")
    pasek_lewa = (
        f'<span class="offer-back-wrap"{tip_powrot}>'
        f'<a class="cv-back" href="{escape(powrot.cel(wroc), quote=True)}">'
        f'{ikona("arrow-left", 15)}Wróć do ofert</a></span>'
        '<span class="preserved-filters-note"><span>Teczka oferty</span></span>'
    )
    tresc = (
        '<div class="cv-offer-page" id="cv-oferta">'
        + naglowek
        + baner_odrz
        + roz_karta
        + prop_karta
        + kanal_karta
        + (_postep(w, tab, wiersz, a, wroc=wroc) if pokaz_postep else po_zatrzymaniu)
        + dialog_agenta
        + f'<div class="workspace-grid cv-offer-grid"><div class="col-left cv-offer-main">{lewa}</div>'
        + f'<aside class="col-right cv-offer-side" aria-label="Panel decyzji i kontroli">{prawa}</aside></div>'
        + owl.modal(wybor_linku, o, tab, wiersz, w.zn, w.aktywna)
        + "</div>"
    )
    return rama.zloz(w, o.get("tytul") or "Oferta", "oferty", tresc, arkusz_ekranu=rama.ADRES_OFERTA, pasek_lewa=pasek_lewa)
