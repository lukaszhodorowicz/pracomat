"""Ekran Do zrobienia (`/`) 1:1 z makietą `docs/wyglad-2026-12/do-zrobienia-2026-12-15.html` i `do-zrobienia.html`."""

from __future__ import annotations

import datetime
from html import escape
from pathlib import Path

from automat import (
    agent_propozycje,
    baza_gotowosc,
    dzis_asystent,
    dzis_filtry as df,
    dzis_karta as dk,
    dzis_ocena as do,
    dzis_potwierdzenia as dp,
    dzis_pozycje as dpoz,
    dzis_szczegoly as ds,
    dzis_w_pracy,
    dzis_zaleglosci,
    limit_konta_panel,
    logowanie_chatgpt,
    odlozone,
    oferta_agent_widok as oaw,
    oferty_filtry as of,
    oferty_liczniki as ol,
    oferty_magazyn as om,
    oferty_sekcje as os_,
    ogloszenie_wygaslo as ogw,
    ponow_triaz_panel, postep_pisania,
    rama,
    start_cykl,
)
from automat.strona_widok import STANY_CZEKA, Widok

DZIS_CSS = "\n".join((Path(__file__).parent / nazwa).read_text(encoding="utf-8") for nazwa in ("dzis.css", "dzis_karty.css"))
SEKCJE = (
    ("gotowe", "Do wysłania", "Automat skończył pracę — sprawdź i wyślij", "mint"),
    ("blokady", "Automat potrzebuje Twojej decyzji", "Pytania o fakty i blokady", "amber"),
    ("nowe", "Nowe oferty warte uwagi", "Posortowane według dopasowania i daty publikacji", "ink"),
    ("potwierdzenia", "Szybkie pytania tak/nie", "Niepewne oferty — jedna decyzja i gotowe", "slate"),
)
PIGULKI_FILTROW = (
    ("all", "Wszystkie", "Wszystkie sprawy wymagające Twojej uwagi"),
    ("gotowe", "Do wysłania", "Automat skończył pracę — sprawdź i wyślij"),
    ("blokady", "Decyzje", "Pytania o fakty i blokady"),
    ("nowe", "Nowe oferty", "Posortowane według dopasowania i daty publikacji"),
    ("potwierdzenia", "Tak / Nie", "Niepewne oferty — jedna decyzja i gotowe"),
)


def _zbuduj_aplikacje(w: Widok, a: dict, b: dict) -> dict:
    kl = (int(a["tab"]), int(a["wiersz"]))
    o = os_.z_aplikacji(w, a)
    for pole in (
        "lokalizacja", "work_mode", "salary", "ocena", "powod_odsiewu", "kryteria",
        "pobrano", "kanal_url", "industry", "employment_type", "seniority",
    ):
        if not o.get(pole) and b.get(pole):
            o[pole] = b[pole]
    if not o.get("dzien") and b.get("pobrano"):
        o["dzien"] = of.dzien_znalezienia(b["pobrano"])
    kat = w.teczki_ofert.get(kl)
    oc = of.ocena_procent(o)
    o.update(
        ocena_num=oc if oc >= 0 else ol.ocena_z_pliku(kat),
        rodzaj="aplikacja",
        aplikacja=a,
        stan=a["stan"],
        teczka=kat,
        klucz_id=f"{kl[0]}-{kl[1]}",
    )
    o["ocena_klucz"] = om.KLUCZ_OCENY[om.ocena_oferty(o, w.kon)]
    o["wygaslo"] = ogw.wygaslo(o)
    return o


def _szczegoly_aplikacji(w: Widok, tab: int, wiersz: int) -> dict | None:
    a = postep_pisania.stan_do_panelu(w.s, w.s.aplikacja(tab, wiersz))
    if not a or a["stan"] not in (*STANY_CZEKA, *postep_pisania.W_TOKU):
        return None
    return _zbuduj_aplikacje(w, a, ol._mapa_biegu(w).get((tab, wiersz), {}))


def _podsumowanie_od_wczoraj(w: Widok, zadania: dict) -> tuple[str, int]:
    """Jedno zdanie w karcie Hero z realnych liczb od wczoraj oraz liczba odrzuconych (dla chipu Asystenta)."""
    dzis = w.dzis_warszawa
    wczoraj_iso = (dzis - datetime.timedelta(days=1)).isoformat()
    dzis_iso = dzis.isoformat()
    przejrzane = odpadlo = 0
    portale: set[str] = set()
    for o in ol.katalog_ofert(w):
        dz = o.get("dzien") or ""
        if wczoraj_iso <= dz <= dzis_iso and o.get("lejek"):
            przejrzane += 1
            if o["lejek"] == "nie-pasuje":
                odpadlo += 1
            if p := str(o.get("portal") or "").strip():
                portale.add(p)
    gotowe = len(zadania["gotowe"])
    z_portali = f" z {dpoz.licz(len(portale), 'portalu', 'portali', 'portali')}" if portale else ""
    zdanie = (
        f"Od wczoraj automat przejrzał {dpoz.licz(przejrzane, 'ogłoszenie', 'ogłoszenia', 'ogłoszeń')}{z_portali}, "
        f"odrzucił {odpadlo} i przygotował {dpoz.licz(gotowe, 'gotowe CV', 'gotowe CV', 'gotowych CV')}."
    )
    return zdanie, odpadlo


def _naglowek(w: Widok, ile: int, d: dict, lejek: str) -> str:
    tytul = f"Masz dziś {dpoz.licz(ile, 'sprawę', 'sprawy', 'spraw')} do załatwienia"
    ost_c = w.ostatni_cykl or {}
    cykl_iso = (
        ost_c.get("czas_koniec") if "koniec" in (ost_c.get("kroki") or {}) else ost_c.get("cykl")
    ) or ost_c.get("cykl") or ""
    ostatnie_kr = do.czas_cyklu_krotki(cykl_iso, w.dzis_warszawa) or (f"dziś {d['ostatnie']}" if d["ostatnie"] else "")
    trwa = bool(d["trwa"] or start_cykl.trwa(w.kon))
    tab0 = int(w.kon.tabele[0]) if getattr(w.kon, "tabele", None) else 625
    return dk.karta_powitalna(
        tytul, lejek, ile, ostatnie_kr, d["nastepne"], d["wskaznik"], trwa, w.zn, w.aktywna, tab0
    )


def _filtry_kolejki(zadania: dict, aktywna: str) -> str:
    """5 pigułek filtrów kolejki w górnym pasku z dynamicznymi licznikami sekcji."""
    liczniki = {
        "gotowe": len(zadania["gotowe"]),
        "blokady": len(zadania["blokady"]),
        "nowe": len(zadania["nowe"]),
        "potwierdzenia": len(zadania["potwierdzenia"]),
    }
    liczniki["all"] = sum(liczniki.values())
    przyciski = []
    for klucz, etykieta, opis in PIGULKI_FILTROW:
        on = " active" if klucz == aktywna else ""
        href = "./" if klucz == "all" else f"./?sekcja={klucz}"
        cur = ' aria-current="true"' if klucz == aktywna else ""
        tip = rama.atrybuty_podpowiedzi(opis, "bottom")
        przyciski.append(
            f'<a class="filter-pill{on}" href="{href}" data-dzis-filtr="{klucz}"{cur}{tip}>'
            f'{escape(etykieta)} <span class="pill-count">{liczniki[klucz]}</span></a>'
        )
    return f'<nav class="filter-pills" id="filterPills" aria-label="Filtruj kolejkę">{"".join(przyciski)}</nav>'


def _sekcja(
    klucz: str, tytul: str, opis: str, kropka: str, lista: list[dict], tresc: str, prawa: str = "", *, ukryta: bool = False
) -> str:
    if not lista:
        return ""
    ukryj = " hidden" if ukryta else ""
    return (
        f'<section class="queue-section" data-zadania="{klucz}" data-liczba="{len(lista)}"{ukryj}>'
        f"{dk.naglowek_sekcji(opis, tytul, len(lista), kropka, prawa)}"
        + (f'<div class="card-stack">{tresc}</div>' if klucz != "potwierdzenia" else tresc)
        + "</section>"
    )


def _gotowosc_bazy(w: Widok) -> str:
    blokada = baza_gotowosc.blokada_poziomu_2(w.kon)
    if not blokada:
        return ""
    return f'<p class="baza-uwaga">{escape(blokada)} {dk.guzik_link("baza", "Otwórz bazę faktów", "btn-subtle cv-btn-sm")}</p>'


def _dane_kart(w: Widok, zadania: dict) -> dict:
    progi = of.progi_oceny(w.kon)
    bieg = ol._mapa_biegu(w)
    karty = {klucz: [] for klucz, *_ in SEKCJE}
    for klucz in karty:
        for oferta in zadania[klucz]:
            identyfikator = (oferta["tab"], oferta["id"])
            o = dict(oferta)
            z_biegu = bieg.get(identyfikator, {})
            for pole in ("lokalizacja", "work_mode", "salary", "industry", "employment_type", "seniority"):
                if not o.get(pole) and z_biegu.get(pole):
                    o[pole] = z_biegu[pole]
            ocena = of.ocena_procent(o)
            if ocena < 0:
                ocena = ol.ocena_z_pliku(w.teczki_ofert.get(identyfikator))
            if ocena < 0:
                ocena = of.ocena_procent(z_biegu)
            karty[klucz].append(dict(o, ocena_num=ocena, ocena_progi=progi))
    return karty


def strona(
    w: Widok, zapytanie: dict | None = None, pokaz_w_toku: tuple[int, int] | None = None, baner_html: str = ""
) -> str:
    zadania = ol.zadania_dzis(w)
    filtry = df.FiltryDzis.z_zapytania(zapytanie)
    sekcja_filtr = ((zapytanie or {}).get("sekcja") or [""])[0]
    if sekcja_filtr not in ("gotowe", "blokady", "nowe", "potwierdzenia"):
        sekcja_filtr = "all"

    wybrana = None
    if pokaz_w_toku:
        wybrana = _szczegoly_aplikacji(w, *pokaz_w_toku)
    elif filtry.oferta:
        wybrana = next((o for o in ol.oferty_dzis(w, z_pominietymi=True) if o["klucz_id"] == filtry.oferta), None)
        klucz = tuple(map(int, filtry.oferta.split("-")))
        if not odlozone.wpisy(w.s).get(klucz):
            wybrana = wybrana or _szczegoly_aplikacji(w, *klucz)
    szczegoly = ds.szczegoly_oferty(
        w, wybrana, filtry.adres(), adres_listy=filtry.adres(oferta="")
    ) if wybrana else ""

    modale: list[str] = []
    karty = _dane_kart(w, zadania)
    seria = ((zapytanie or {}).get("potwierdz") or [""])[0]
    tresci = {
        "gotowe": "".join(dpoz.gotowe(w, o, modale) for o in karty["gotowe"]),
        "blokady": "".join(dpoz.blokada(w, o, modale) for o in karty["blokady"]),
        "nowe": "".join(dpoz.nowa(w, o, modale) for o in karty["nowe"]),
        "potwierdzenia": dp.sekcja(w, karty["potwierdzenia"], seria, dpoz.pytanie),
    }
    d = w.dane_ramy()
    wylogowany = logowanie_chatgpt.wylogowany(logowanie_chatgpt.dostawca_na_biezaco(w.kon))
    blokada_chatgpt = limit_konta_panel.element(w.kon)
    if wylogowany:
        d["liczniki"]["pulpit"] += 1
        blokada_chatgpt += dk.baner_logowania(
            logowanie_chatgpt.BLOKADA, "ustawienia/modele#chatgpt-codex", "ustawienia/modele"
        )
    pytania_bazy = int(d.get("pytania") or 0)
    zbiorczo = (
        dk.guzik_link("baza/pytania", f"Odpowiedz zbiorczo ({dpoz.licz(pytania_bazy, 'pytanie', 'pytania', 'pytań')})", "btn-dark cv-btn-dark")
        if pytania_bazy
        else ""
    )
    bloki = "".join(
        _sekcja(
            klucz, tytul, opis, kropka, zadania[klucz], tresci[klucz], zbiorczo if klucz == "blokady" else "",
            ukryta=(sekcja_filtr != "all" and sekcja_filtr != klucz),
        )
        for klucz, tytul, opis, kropka in SEKCJE
    )
    propozycje_cyklu = oaw.karta_propozycji_cyklu(
        agent_propozycje.oczekujace(w.s, tylko_cykl=True), w.zn, w.aktywna
    )
    ile = d["liczniki"]["pulpit"]
    w_pracy_html, pusty = dzis_w_pracy.sekcja(w), ""
    if not bloki and not szczegoly and not wylogowany and not w_pracy_html:
        rodzaj = "szukanie" if d["trwa"] else "pierwsze" if not d["ostatnie"] else "gotowe"
        pusty = dk.stan_pusty(rodzaj, d["nastepne"], int(d["liczniki"].get("wyslane") or 0), len(zadania["starsze"]))
    lejek_zdanie, odpadlo = _podsumowanie_od_wczoraj(w, zadania)
    zaleglosci = dzis_zaleglosci.sekcja(w, len(zadania["starsze"]), ol.policz(w)["nieocenione"])
    tresc = (
        '<div class="cv-dzis" id="cv-dzis">'
        + blokada_chatgpt
        + zaleglosci
        + _naglowek(w, ile, d, lejek_zdanie)
        + f'<div id="cv-dzis-baner">{baner_html}</div>'
        + propozycje_cyklu
        + ponow_triaz_panel.trwajaca(w)
        + f'<div id="czekaja">{szczegoly}</div>'
        + bloki
        + pusty
        + w_pracy_html
        + _gotowosc_bazy(w)
        + "".join(modale)
        + "</div>"
    )
    pasek_lewa = rama.pasek_tytul("Do zrobienia", strzalka=True) + _filtry_kolejki(zadania, sekcja_filtr)
    return rama.strona_html(
        "Do zrobienia",
        "pulpit",
        tresc,
        w.token,
        d["liczniki"],
        d["ostatnie"],
        d["nastepne"],
        d["wskaznik"],
        d["trwa"],
        dodatkowy_css=DZIS_CSS + "\n" + rama.KANAL_CSS,
        agent_aktywny=w.aktywna,
        pasek_lewa=pasek_lewa,
        stan_automatu=d["stan_automatu"],
        panel_prawy=dzis_asystent.panel(w, karty, odpadlo),
        pokaz_panel_prawy=not wybrana,
    )
