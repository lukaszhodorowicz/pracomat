"""Odczytowe punkty końcowe API zewnętrznego agenta (zakres `odczyt`).

Dostarcza: `czeka` (wszystko czekające na decyzję z czasem pojawienia się i filtrem pominiętych przez agenta),
szczegóły oferty (stan, ogłoszenie, ocena, research, pliki, CV, list, rozstrzygnięcia), otwarte rozstrzygnięcia,
oferty do wyboru (z ekranu Dziś) oraz bazę faktów ze skrótami i `cv-bazowe.md`.
"""

from __future__ import annotations

from pathlib import Path

from automat import (
    agent_propozycje, agent_zdarzenia, baza_cv, baza_czytaj as bc, baza_pytania_lista as bpl,
    baza_rejestr_faktow as brf, dane as dane_mod, list_tekst, oferty_liczniki as ol, oferty_magazyn as om,
    rozstrzygniecia as roz, serwer_klik, stan as st, straznik_krokow, strona, teczka,
)
from automat.strona_widok import Widok


def _widok(kon, stan: st.Stan) -> Widok:
    return Widok(kon, stan, strona.znacznik(kon["strona.token"]), False)


def _czytaj_plik(sciezka: Path | None) -> str:
    if not sciezka or not sciezka.is_file():
        return ""
    try:
        return sciezka.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _oferty_do_wyboru_lista(w: Widok) -> dict:
    zad = ol.zadania_dzis(w)

    def _oczysc(o: dict, grupa: str) -> dict:
        return {
            "tab": int(o["tab"]), "wiersz": int(o["id"]), "id": int(o["id"]), "grupa": grupa,
            "firma": str(o.get("firma") or ""), "tytul": str(o.get("tytul") or ""),
            "url": str(o.get("url") or ""), "kanal_url": str(o.get("kanal_url") or ""),
            "portal": str(o.get("portal") or ""), "lokalizacja": str(o.get("lokalizacja") or ""),
            "salary": str(o.get("salary") or ""), "work_mode": str(o.get("work_mode") or ""),
            "ocena": str(o.get("ocena") or ""), "ocena_num": o.get("ocena_num", -1),
            "triaz": str(o.get("triaz") or ""), "powod_odsiewu": str(o.get("powod_odsiewu") or ""),
            "kryteria": str(o.get("kryteria") or ""), "dzien": str(o.get("dzien") or ""),
            "pobrano": str(o.get("pobrano") or ""), "stan": str(o.get("stan") or st.NOWA),
        }

    nowe = [_oczysc(o, "nowa") for o in zad.get("nowe", [])]
    potw = [_oczysc(o, "potwierdzenie") for o in zad.get("potwierdzenia", [])]
    return {"oferty": [*nowe, *potw], "nowe": nowe, "potwierdzenia": potw}


def czeka(kon, stan: st.Stan, agent_nazwa: str) -> dict:
    """Lista wszystkiego, co teraz czeka na decyzję (blokujące i nieblokujące), z czasem pojawienia się i stanem propozycji."""
    w = _widok(kon, stan)
    pominiete = agent_zdarzenia.pominiete_przez(stan, agent_nazwa)
    prop_roz, prop_oferta = {}, {}
    for p in agent_propozycje.oczekujace(stan, agent=agent_nazwa):
        if p["tab"] is None or p["wiersz"] is None:
            continue
        if p["rodzaj"] in agent_propozycje.RODZAJE_ROZSTRZYGNIEC:
            for rid_p in agent_propozycje.rids_propozycji(p):
                prop_roz.setdefault((p["tab"], p["wiersz"], rid_p), p)
        elif p["rodzaj"] not in agent_propozycje.RODZAJE_BAZY:
            prop_oferta.setdefault((p["tab"], p["wiersz"]), p)
    pozycje, widziane_roz, oferty_z_blokada = [], set(), set()

    def _pom(tab: int, wiersz: int, rid: str = "") -> bool:
        return (tab, wiersz, rid) in pominiete or (tab, wiersz, "") in pominiete

    def _z_prop(elem: dict, prop: dict | None) -> dict:
        return {
            **elem,
            "propozycja_czeka": prop is not None,
            **({"propozycja_id": prop["id"], "propozycja_czas": prop["czas"]} if prop is not None else {}),
        }

    ostatnie_id = agent_zdarzenia.ostatnie_id(stan)
    incydenty = {(p["tab"], p["wiersz"]): p for p in straznik_krokow.pozycje(stan)}
    apki = sorted(stan.wszystkie_aplikacje(), key=lambda a: str(a.get("zmieniono") or ""), reverse=True)
    teczki = w.teczki_ofert
    for a in apki:
        tab, wiersz, stan_a = int(a["tab"]), int(a["wiersz"]), str(a.get("stan") or "")
        if stan_a in (st.ODRZUCONA, st.WYSLANA, st.WYSLANA_NIEPOTW):
            continue
        kat = teczki.get((tab, wiersz))
        czas_a = str(a.get("zmieniono") or a.get("utworzono") or "")
        wsp = {"tab": tab, "wiersz": wiersz, "oferta": f"{tab}/{wiersz}", "firma": str(a.get("firma") or ""), "tytul": str(a.get("tytul") or ""), "stan": stan_a, "czas": czas_a}
        if kat:
            for r in roz.otwarte(kat):
                rid, wstrz = str(r["id"]), bool(r.get("wstrzymuje", True))
                if wstrz:
                    oferty_z_blokada.add((tab, wiersz))
                if (tab, wiersz, rid) in widziane_roz or _pom(tab, wiersz, rid):
                    continue
                widziane_roz.add((tab, wiersz, rid))
                pozycje.append(_z_prop({**wsp, "id": f"roz:{tab}/{wiersz}:{rid}", "rodzaj": "rozstrzygniecie", "wstrzymuje": wstrz, "krok": str(r.get("krok") or ""), "rozstrzygniecie_id": rid, "rozstrzygniecie": r}, prop_roz.get((tab, wiersz, rid))))
        if (incydent := incydenty.get((tab, wiersz))) and not _pom(tab, wiersz):
            pozycje.append(_z_prop(incydent, prop_oferta.get((tab, wiersz))))
        elif stan_a == st.ZATRZYMANA and (tab, wiersz) not in oferty_z_blokada and not _pom(tab, wiersz):
            pozycje.append(_z_prop({**wsp, "id": f"zatrzymana:{tab}/{wiersz}", "rodzaj": "oferta_zatrzymana", "wstrzymuje": True, "powod": str(a.get("powod") or ""), "rozstrzygniecie_id": ""}, prop_oferta.get((tab, wiersz))))
        elif stan_a == st.CZEKA and (tab, wiersz) not in oferty_z_blokada and not _pom(tab, wiersz):
            pozycje.append(_z_prop({**wsp, "id": f"czeka:{tab}/{wiersz}", "rodzaj": "oferta_czeka", "wstrzymuje": True, "powod": str(a.get("powod") or ""), "pytania": bpl.czytaj_pytania(kat) if kat else [], "rozstrzygniecie_id": ""}, prop_oferta.get((tab, wiersz))))

    for o in _oferty_do_wyboru_lista(w)["oferty"]:
        tab, wiersz = int(o["tab"]), int(o["wiersz"])
        if not _pom(tab, wiersz):
            pozycje.append(_z_prop({"id": f"wybor:{tab}/{wiersz}", "rodzaj": "oferta_do_wyboru", "wstrzymuje": False, "tab": tab, "wiersz": wiersz, "oferta": f"{tab}/{wiersz}", "grupa": o["grupa"], "firma": o["firma"], "tytul": o["tytul"], "ocena": o["ocena"], "stan": o["stan"], "czas": o["pobrano"] or o["dzien"], "rozstrzygniecie_id": ""}, prop_oferta.get((tab, wiersz))))
    return {"pozycje": pozycje, "liczba": len(pozycje), "ostatnie_zdarzenie_id": ostatnie_id}


def oferta_szczegoly(kon, stan: st.Stan, tab: int, wiersz: int) -> tuple[int, dict]:
    """Pełny widok oferty dla agenta: stan, ogłoszenie, ocena, research, pliki teczki, gotowe CV i list."""
    a, z_biegu, m = stan.aplikacja(tab, wiersz), serwer_klik.znajdz(stan.ostatni_bieg(), tab, wiersz), om.oferta(kon, tab, wiersz)
    if not (a or z_biegu or m):
        return 404, {"blad": f"nie znaleziono oferty {tab}/{wiersz}"}
    dane_o = {**(z_biegu or {}), **(m or {})}
    kat = teczka.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz)
    pliki, odpowiedzi_form = [], ""
    if kat and kat.is_dir():
        for p in sorted(kat.rglob("*")):
            if p.is_file():
                pliki.append({"nazwa": p.relative_to(kat).as_posix(), "rozmiar": p.stat().st_size})
                if p.parent == kat and p.name.startswith("odpowiedzi-formularza-") and p.suffix == ".md":
                    odpowiedzi_form = _czytaj_plik(p)
    wszystkie_roz = roz.wczytaj(kat) if kat else []
    surowy_list = (
        _czytaj_plik(kat / "list-motywacyjny.md") or _czytaj_plik(kat / "list-motywacyjny-en.md")
        if kat else ""
    )
    list_tresc, list_krotka = list_tekst.podziel_list(surowy_list)
    return 200, {
        "tab": tab, "wiersz": wiersz, "oferta": f"{tab}/{wiersz}",
        "stan": str(a["stan"]) if a else st.NOWA,
        "powod": str(a.get("powod") or "") if a else str(dane_o.get("powod_odsiewu") or ""),
        "zrodlo": str(a.get("zrodlo") or "") if a else "",
        "firma": str((a or {}).get("firma") or dane_o.get("firma") or ""),
        "tytul": str((a or {}).get("tytul") or dane_o.get("tytul") or ""),
        "url": str((a or {}).get("url") or dane_o.get("url") or ""),
        "utworzono": str((a or {}).get("utworzono") or ""), "zmieniono": str((a or {}).get("zmieniono") or ""),
        "teczka": kat.name if kat else "",
        "ogloszenie": {
            "tresc": _czytaj_plik(kat / "oferta.md" if kat else None) or str(dane_o.get("opis") or ""),
            "lokalizacja": str(dane_o.get("lokalizacja") or ""), "salary": str(dane_o.get("salary") or ""),
            "work_mode": str(dane_o.get("work_mode") or ""), "kanal_url": str(dane_o.get("kanal_url") or ""),
        },
        "ocena": {
            "tresc": _czytaj_plik(kat / "ocena.md" if kat else None),
            "ocena_wstepna": str(dane_o.get("ocena") or ""), "triaz": str(dane_o.get("triaz") or ""),
            "powod_odsiewu": str(dane_o.get("powod_odsiewu") or ""), "kryteria": str(dane_o.get("kryteria") or ""),
        },
        "research": _czytaj_plik(kat / "research-firmy.md" if kat else None),
        "pliki": pliki,
        "cv": {"md": _czytaj_plik(kat / "cv-dopasowane.md" if kat else None), "html": _czytaj_plik(kat / "cv-dopasowane.html" if kat else None)},
        "list": list_tresc,
        "list_krotka_wersja": list_krotka,
        "odpowiedzi_formularza": odpowiedzi_form,
        "rozstrzygniecia": roz.otwarte(wszystkie_roz),
        "wszystkie_rozstrzygniecia": wszystkie_roz,
        "kroki": stan.kroki_oferty(tab, wiersz),
        "decyzje": stan.decyzje_oferty(tab, wiersz),
        "propozycje_agenta": agent_propozycje.oczekujace(stan, tab=tab, wiersz=wiersz),
    }


def rozstrzygniecia_oferty(kon, stan: st.Stan, tab: int, wiersz: int, wszystkie: bool = False) -> tuple[int, dict]:
    """Otwarte (lub wszystkie przy `wszystkie=True`) rozstrzygnięcia oferty w formacie z `rozstrzygniecia.py`."""
    kat = teczka.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz)
    if kat is None:
        return (404, {"blad": f"nie znaleziono oferty {tab}/{wiersz}"}) if stan.aplikacja(tab, wiersz) is None else (200, {"tab": tab, "wiersz": wiersz, "rozstrzygniecia": []})
    return 200, {"tab": tab, "wiersz": wiersz, "rozstrzygniecia": roz.wczytaj(kat) if wszystkie else roz.otwarte(kat)}


def wszystkie_otwarte_rozstrzygniecia(kon, stan: st.Stan) -> dict:
    """Wszystkie otwarte rozstrzygnięcia ze wszystkich aktywnych ofert."""
    teczki = teczka.indeks(Path(kon["sciezki.wyniki"]).expanduser())
    wynik = []
    for a in stan.wszystkie_aplikacje():
        if a["stan"] in (st.ODRZUCONA, st.WYSLANA, st.WYSLANA_NIEPOTW):
            continue
        tab, wiersz = int(a["tab"]), int(a["wiersz"])
        kat = teczki.get((tab, wiersz))
        otw = roz.otwarte(kat) if kat else []
        if otw:
            wynik.append({"tab": tab, "wiersz": wiersz, "oferta": f"{tab}/{wiersz}", "firma": str(a.get("firma") or ""), "tytul": str(a.get("tytul") or ""), "stan": str(a["stan"]), "rozstrzygniecia": otw})
    return {"oferty": wynik}


def oferty_do_wyboru(kon, stan: st.Stan) -> dict:
    """Oferty do wyboru (to, co ekran Dziś pokazuje do decyzji)."""
    return _oferty_do_wyboru_lista(_widok(kon, stan))


def baza(kon) -> tuple[int, dict]:
    """Baza faktów linia po linii ze skrótami i rejestrem rozstrzygnięć."""
    katalog = dane_mod.katalog(kon["sciezki"], kon["sciezki.repo"])
    try:
        pliki = bc.czytaj(katalog)
    except bc.BladBazy as e:
        return 404, {"blad": str(e)}
    wpisy = [w for p in pliki for w in p["wpisy"]]
    return 200, {
        "wpisy": wpisy,
        "pliki": [{"plik": p["plik"], "nazwa": p["nazwa"], "tytul": p["tytul"], "liczba": len(p["wpisy"])} for p in pliki],
        "rozstrzygniete_fakty": brf.aktywne(katalog),
    }


def podglad_cv(kon) -> tuple[int, dict]:
    """Treść `cv-bazowe.md`."""
    cv_sciezka = dane_mod.katalog(kon["sciezki"], kon["sciezki.repo"]) / baza_cv.NAZWA_PLIKU
    if not cv_sciezka.is_file():
        return 404, {"blad": "brak pliku cv-bazowe.md"}
    return 200, {"plik": baza_cv.NAZWA_PLIKU, "podglad_cv": _czytaj_plik(cv_sciezka)}
