"""Walidacja propozycji oraz obsługa zapisu bazy faktów (`baza/dodaj`, `baza/zastap`, `baza/usun`) dla API agenta."""

from __future__ import annotations

from pathlib import Path

from automat import (
    agent_propozycje, agent_tokeny, baza_czytaj as bc, baza_zapis as bz, dane as dane_mod,
    koszyki_panel, odlozone, oferty_magazyn, poprawa_cv, rozstrzygniecia as roz, serwer_klik, stan as st, strona, teczka,
)


def wymagane_uzasadnienie(d: dict) -> tuple[str, tuple[int, dict] | None]:
    uzas = " ".join(str(d.get("uzasadnienie") or "").split())
    return (uzas, None) if uzas else ("", (400, {"blad": "wymagane pole uzasadnienie"}))


def znajdz_oferte(kon, stan: st.Stan, tab: int, wiersz: int) -> tuple[dict | None, tuple[int, dict] | None]:
    if tab not in kon.tabele:
        return None, (400, {"blad": "tabela spoza konfiguracji"})
    oferta = serwer_klik.znajdz(stan.ostatni_bieg(), tab, wiersz) or stan.aplikacja(tab, wiersz)
    if oferta is None:
        oferta = oferty_magazyn.oferta(kon, tab, wiersz)
        if oferta is not None and oferty_magazyn.zajeta(oferta):
            return None, (409, {"blad": f"tej oferty nie można wybrać: {oferty_magazyn.zajeta(oferta).lower()}"})
    oferta = oferta or odlozone.migawki(stan).get((tab, wiersz))
    return (oferta, None) if oferta is not None else (None, (404, {"blad": "nie znaleziono oferty"}))


def zbuduj_pola_rozstrzygnij(d: dict, wstrzymuje: bool) -> tuple[dict, dict, str]:
    """Zamienia JSON odpowiedzi agenta na pola formularza `obsluz_rozstrzygnij` / `obsluz_rozstrzygnij_pytania`."""
    odpowiedzi = d.get("odpowiedzi")
    if odpowiedzi is None and d.get("id") and d.get("dzialanie"):
        odpowiedzi = {str(d["id"]): {k: d[k] for k in ("dzialanie", "wlasne_brzmienie", "powod", "cel", "skrot", "znacznik") if k in d}}
    if not isinstance(odpowiedzi, dict) or not odpowiedzi:
        return {}, {}, "podaj obiekt odpowiedzi (albo pola id i dzialanie)"
    pola, szczegoly = {}, {}
    for rid, wart in odpowiedzi.items():
        rid_s = str(rid).strip()
        if isinstance(wart, str):
            pola[f"odp_{rid_s}"] = wart.strip()
        elif isinstance(wart, dict):
            pola[f"odp_{rid_s}"] = str(wart.get("dzialanie") or wart.get("odpowiedz") or "").strip()
            if wart.get("wlasne_brzmienie") is not None:
                pola[f"wlasne_{rid_s}"] = str(wart.get("wlasne_brzmienie") or "")
            if wart.get("powod") is not None:
                pola[f"powod_{rid_s}"] = str(wart.get("powod") or "")
            meta = {
                **({"cel": str(wart["cel"]).strip().lower()} if wart.get("cel") else {}),
                **({"skrot": str(wart["skrot"]).strip()} if wart.get("skrot") else {}),
                **({"znacznik": str(wart["znacznik"])} if "znacznik" in wart and wart["znacznik"] is not None else {}),
            }
            if meta:
                szczegoly[rid_s] = meta
        else:
            return {}, {}, f"niepoprawny format odpowiedzi dla {rid_s}"
    pola["akcja"] = serwer_klik.AKCJA_ROZSTRZYGNIJ if wstrzymuje else serwer_klik.AKCJA_ROZSTRZYGNIJ_PYTANIA
    return pola, szczegoly, ""


def sprawdz_propozycje_decyzji(kon, stan: st.Stan, akcja: str, tab: int, wiersz: int, pola: dict) -> tuple[int, dict] | None:
    """Walidacja przed zapisaniem propozycji w trybie `tylko_proponuje` (zwraca błąd HTTP albo None)."""
    _, blad_of = znajdz_oferte(kon, stan, tab, wiersz)
    if blad_of:
        return blad_of
    teraz = stan.stan_wiersza(tab, wiersz)
    if akcja != serwer_klik.AKCJA_ROZSTRZYGNIJ_PYTANIA and teraz in (st.ZWIAD, st.CV_W_TOKU):
        return 409, {"blad": "oferta jest właśnie w potoku: poczekaj na koniec biegu"}
    kat = teczka.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz)
    if akcja == poprawa_cv.AKCJA or (akcja == "aktualizuj" and teraz in poprawa_cv.STANY):
        blad = poprawa_cv.sprawdz(stan, tab, wiersz, kat)
        return (blad[0], {"blad": blad[1]}) if blad else None
    if akcja == serwer_klik.AKCJA_ROZSTRZYGNIJ:
        if kat is None:
            return 404, {"blad": "nie znaleziono teczki tej oferty"}
        otwarte = roz.otwarte(kat, wstrzymuje=True)
        if not otwarte:
            return 409, {"blad": "brak otwartych rozstrzygnięć dla tej oferty"}
        dozwolone_powody = kon.dane.get("powody_odrzutu") or strona.POWODY_ODRZUTU
        for r in otwarte:
            rid, dz = str(r["id"]), str(pola.get(f"odp_{r['id']}") or "").strip()
            if not dz:
                return 400, {"blad": "odpowiedz na wszystkie pozycje przed zapisaniem"}
            opcje = {o["dzialanie"] for o in r.get("odpowiedzi", [])} | ({"nowe_brzmienie"} if r.get("rodzaj") == "sprzecznosc_bazy" else set())
            if dz not in opcje:
                return 400, {"blad": f"nieznana odpowiedź {dz!r} dla pozycji {rid}"}
            if dz in roz.WYMAGAJACE_WLASNE and not " ".join(str(pola.get(f"wlasne_{rid}") or "").split()):
                return 400, {"blad": roz.WYMAGAJACE_WLASNE[dz]}
            from automat.rozstrzygniecia_podobne import DZIALANIE, odpowiedzi as odpowiedzi_podobnych
            if dz == DZIALANIE:
                try:
                    odpowiedzi_podobnych(r, str(pola.get(f"wlasne_{rid}") or ""))
                except roz.BladRozstrzygniecia as e:
                    return 400, {"blad": str(e)}
            if dz == "odrzuc" and str(pola.get(f"powod_{rid}") or pola.get(f"wlasne_{rid}") or "").strip() not in dozwolone_powody:
                return 400, {"blad": "wybierz powód odrzucenia z listy"}
        return None
    if akcja == serwer_klik.AKCJA_ROZSTRZYGNIJ_PYTANIA:
        if kat is None:
            return 404, {"blad": "nie znaleziono teczki tej oferty"}
        otwarte = roz.otwarte(kat, wstrzymuje=False)
        if not otwarte:
            return 409, {"blad": "brak otwartych pytań o Ciebie dla tej oferty"}
        if not any(str(pola.get(f"odp_{r['id']}") or "").strip() or str(pola.get(f"wlasne_{r['id']}") or "").strip() for r in otwarte):
            return 400, {"blad": "wybierz odpowiedź przy przynajmniej jednym pytaniu"}
        return None
    if akcja == "odrzuc":
        if not stan.mozna(tab, wiersz, st.ODRZUCONA):
            return 409, {"blad": f"przejście ze stanu {teraz} do {st.ODRZUCONA} jest zabronione"}
        dozwolone = kon.dane.get("powody_odrzutu") or strona.POWODY_ODRZUTU
        if str(pola.get("powod") or "").strip() not in dozwolone and not str(pola.get("powod_wlasny") or "").strip():
            return 400, {"blad": "wybierz powód odrzucenia"}
        return None
    if akcja in ("napisz", "mimo", "aktualizuj", serwer_klik.AKCJA_WZNOW, "pisz_mimo_to", "pisz_z_linkiem", serwer_klik.AKCJA_POPRAW_CV):
        if not stan.mozna(tab, wiersz, st.WYBRANA):
            return 409, {"blad": f"przejście ze stanu {teraz} do {st.WYBRANA} jest zabronione"}
    if akcja in ("pisz_z_linkiem", "zapisz_link_wysylki"):
        url = str(pola.get("kanal_url") or "").strip()
        if not url.startswith(("http://", "https://")) or any(ch.isspace() for ch in url):
            return 400, {"blad": "podaj poprawny adres http(s) formularza"}
    return None


def obsluz_baza_post(kon, stan: st.Stan, token_info: dict, akcja: str, d: dict, tryb: str) -> tuple[int, dict]:
    """Obsługuje `baza/dodaj`, `baza/zastap`, `baza/usun` (natychmiast lub jako propozycja)."""
    uzas, blad_u = wymagane_uzasadnienie(d)
    if blad_u:
        return blad_u
    katalog = dane_mod.katalog(kon["sciezki"], kon["sciezki.repo"])
    kto = agent_tokeny.autor(token_info)
    zrodlo = str(d.get("zrodlo") or kto).strip() or kto
    oferta, decyzja_id = str(d.get("oferta") or "").strip(), str(d.get("decyzja_id") or "").strip()

    if akcja == "dodaj":
        plik, tresc, znacznik = str(d.get("plik") or "").strip(), str(d.get("tresc") or "").strip(), str(d.get("znacznik") or "")
        sekcja, tytul = d.get("sekcja"), d.get("tytul")
        try:
            bz.plik_bazy(katalog, plik)
            bz.linia_wpisu(tresc, znacznik, zrodlo)
        except (bz.BladZapisu, bc.BladBazy) as e:
            return 400, {"blad": str(e)}
        if tryb == "tylko_proponuje":
            prop = agent_propozycje.dodaj(stan, token_info["nazwa"], "baza_dodaj", {"plik": plik, "tresc": tresc, "znacznik": znacznik, "sekcja": sekcja, "tytul": tytul, "zrodlo": zrodlo, "oferta": oferta, "decyzja_id": decyzja_id}, uzas)
            return 202, {"ok": True, "tryb": "tylko_proponuje", "zastosowano": False, "propozycja": prop}
        try:
            skrot = bz.dodaj(katalog, plik, tresc, znacznik=znacznik, zrodlo=zrodlo, sekcja=sekcja, tytul=tytul, kto=kto, uzasadnienie=uzas, decyzja_id=decyzja_id, oferta=oferta)
        except (bz.BladZapisu, bc.BladBazy) as e:
            return 400, {"blad": str(e)}
        koszyki_panel.po_zmianie_bazy(kon)
        return 200, {"ok": True, "tryb": "decyduje_sam", "zastosowano": True, "skrot": skrot, "plik": plik, "kto": kto}

    skrot = str(d.get("skrot") or "").strip()
    if not skrot:
        return 400, {"blad": "wymagane pole skrot"}
    try:
        istniejacy = next((w for w in bc.wpisy(katalog) if w["skrot"] == skrot), None)
    except bc.BladBazy as e:
        return 400, {"blad": str(e)}
    if istniejacy is None:
        return 409, {"blad": "ten fakt zmienił się w międzyczasie; odśwież i spróbuj jeszcze raz"}

    if akcja == "zastap":
        tresc = str(d.get("tresc") or "").strip()
        znacznik = d.get("znacznik") if "znacznik" in d else None
        try:
            bz.linia_wpisu(tresc, istniejacy["znacznik"] if znacznik is None else znacznik, zrodlo)
        except bz.BladZapisu as e:
            return 400, {"blad": str(e)}
        if tryb == "tylko_proponuje":
            prop = agent_propozycje.dodaj(stan, token_info["nazwa"], "baza_zastap", {"skrot": skrot, "plik": istniejacy["plik"], "stara_tresc": istniejacy["tresc"], "tresc": tresc, "znacznik": znacznik, "zrodlo": zrodlo, "oferta": oferta, "decyzja_id": decyzja_id}, uzas)
            return 202, {"ok": True, "tryb": "tylko_proponuje", "zastosowano": False, "propozycja": prop}
        try:
            nowy = bz.zastap(katalog, skrot, tresc, znacznik=znacznik, zrodlo=zrodlo, kto=kto, uzasadnienie=uzas, decyzja_id=decyzja_id, oferta=oferta)
        except bz.KonfliktZapisu as e:
            return 409, {"blad": str(e)}
        except (bz.BladZapisu, bc.BladBazy) as e:
            return 400, {"blad": str(e)}
        koszyki_panel.po_zmianie_bazy(kon)
        return 200, {"ok": True, "tryb": "decyduje_sam", "zastosowano": True, "skrot": nowy, "kto": kto}

    if akcja == "usun":
        if tryb == "tylko_proponuje":
            prop = agent_propozycje.dodaj(stan, token_info["nazwa"], "baza_usun", {"skrot": skrot, "plik": istniejacy["plik"], "stara_tresc": istniejacy["tresc"], "oferta": oferta, "decyzja_id": decyzja_id}, uzas)
            return 202, {"ok": True, "tryb": "tylko_proponuje", "zastosowano": False, "propozycja": prop}
        try:
            bz.usun(katalog, skrot, kto=kto, uzasadnienie=uzas, decyzja_id=decyzja_id, oferta=oferta)
        except bz.KonfliktZapisu as e:
            return 409, {"blad": str(e)}
        except bc.BladBazy as e:
            return 400, {"blad": str(e)}
        koszyki_panel.po_zmianie_bazy(kon)
        return 200, {"ok": True, "tryb": "decyduje_sam", "zastosowano": True, "skrot": skrot, "kto": kto}

    return 404, {"blad": "nieznana ścieżka API agenta"}
