"""API zewnętrznego agenta pod `/<token>/api/agent/…`: autoryzacja Bearer, zakresy, odczyt, decyzje i baza faktów.

Decyzje przechodzą przez te same funkcje co panel (`serwer_strony.obsluz_klik`, `serwer_klik`, `baza_zapis`),
bez kopii logiki. Tryb instancji (`[agent] tryb` w `automat.toml`) przełącza między natychmiastowym wykonaniem
(`decyduje_sam`) a zapisem podpowiedzi do jednego kliknięcia w panelu (`tylko_proponuje`, domyślnie).
"""

from __future__ import annotations

import json

from automat import (
    agent_propozycje,
    agent_tokeny,
    agent_zdarzenia,
    api_agenta_cykl as cykl_api,
    api_agenta_odczyt as odczyt,
    api_agenta_zapis as zapis,
    api_agenta_ponow_triaz, ponow_triaz,
    czeka_jedno,
    serwer_klik,
    slownik_portali,
    stan as st,
    ustawienia_schemat as us,
    wybor_trybu,
)

AKCJE_KANALU_DOZWOLONE = ("pisz_mimo_to", "pisz_z_linkiem", "zapisz_link_wysylki")


def tryb_agenta(kon) -> str:
    """`[agent] tryb` z `automat.toml` (zmiana w Ustawieniach działa od razu); domyślnie `tylko_proponuje`."""
    try:
        dane, _ = us.wczytaj(us.sciezki_plikow(kon)["A"])
    except (us.BladPliku, AttributeError, TypeError, KeyError):
        dane = kon.dane
    wart = str((dane.get("agent") or {}).get("tryb") or (kon.dane.get("agent") or {}).get("tryb") or "tylko_proponuje")
    return wart if wart in ("tylko_proponuje", "decyduje_sam") else "tylko_proponuje"


def _wykonaj_decyzje(
    kon, magazyn, stan: st.Stan, token_info: dict, akcja: str, tab: int, wiersz: int, pola: dict, uzas: str,
    *, szczegoly_roz: dict | None = None, dzis=None,
) -> tuple[int, dict]:
    """Wykonuje decyzję (tryb `decyduje_sam`) albo zapisuje ją jako propozycję (`tylko_proponuje`)."""
    pola_pelne = {**pola, "akcja": akcja, "tab": str(tab), "wiersz": str(wiersz)}
    kto, tryb = agent_tokeny.autor(token_info), tryb_agenta(kon)

    if tryb == "tylko_proponuje":
        if blad := zapis.sprawdz_propozycje_decyzji(kon, stan, akcja, tab, wiersz, pola_pelne):
            return blad
        rid_gl = ""
        if akcja in (serwer_klik.AKCJA_ROZSTRZYGNIJ, serwer_klik.AKCJA_ROZSTRZYGNIJ_PYTANIA):
            rids = [k[4:] for k in pola_pelne if k.startswith("odp_") and pola_pelne[k]]
            rid_gl = rids[0] if len(rids) == 1 else ",".join(rids)
        prop = agent_propozycje.dodaj(
            stan, token_info["nazwa"], akcja,
            {"pola": pola_pelne, **({"szczegoly_roz": szczegoly_roz} if szczegoly_roz else {})},
            uzas, tab=tab, wiersz=wiersz, rozstrzygniecie_id=rid_gl,
        )
        return 202, {"ok": True, "tryb": "tylko_proponuje", "zastosowano": False, "propozycja": prop}

    from automat import serwer_strony  # noqa: PLC0415 — jedno źródło logiki kliknięć

    kod, kom = serwer_strony.obsluz_klik(
        kon, magazyn, stan, pola_pelne, dzis=dzis,
        kto=kto, uzasadnienie=uzas, sprawdz_znacznik=False, szczegoly_roz=szczegoly_roz,
    )
    if kod == 303:
        wynik = {"ok": True, "tryb": "decyduje_sam", "zastosowano": True, "stan": stan.stan_wiersza(tab, wiersz), "kto": kto, "uzasadnienie": uzas}
        if kom == wybor_trybu.PYTANIE:
            _, pytania = odczyt.rozstrzygniecia_oferty(kon, stan, tab, wiersz)
            wynik["rozstrzygniecia"] = pytania["rozstrzygniecia"]
        return 200, wynik
    return kod, {"blad": kom}


def _obsluz_get(kon, stan: st.Stan, token_info: dict, czesci: list[str], zap: dict) -> tuple[int, dict]:
    if not agent_tokeny.ma_zakres(token_info, "odczyt"):
        return 403, {"blad": "brak zakresu: odczyt"}
    if czesci == ["czeka"]:
        nazwa = token_info["nazwa"]
        return 200, czeka_jedno.wspolny_wynik((id(kon), nazwa), lambda: odczyt.czeka(kon, stan, nazwa))
    if czesci and czesci[0] == "ponow-triaz" and len(czesci) <= 2:
        wynik = ponow_triaz.postep(kon, czesci[1] if len(czesci) == 2 else None)
        return (200, wynik) if wynik else (404, {"blad": "Brak takiego biegu ponownej oceny."})
    if czesci == ["cykl"]:
        return 200, cykl_api.stan_cyklu(kon, stan)
    if czesci in (["oferty-do-wyboru"], ["do-wyboru"]):
        return 200, odczyt.oferty_do_wyboru(kon, stan)
    if czesci == ["rozstrzygniecia"]:
        return 200, odczyt.wszystkie_otwarte_rozstrzygniecia(kon, stan)
    if czesci == ["baza"]:
        return odczyt.baza(kon)
    if czesci in (["baza", "cv"], ["cv-bazowe"]):
        return odczyt.podglad_cv(kon)
    if czesci == ["slownik-portali"]:
        stanowisk = (zap.get("stanowisk") or ["100"])[0]
        if not str(stanowisk).isdigit():
            return 400, {"blad": "stanowisk musi być liczbą całkowitą >= 0"}
        return 200, slownik_portali.odczyt_z_pliku(slownik_portali.plik_slownika(kon.dane), stanowisk=int(stanowisk))
    if len(czesci) == 3 and czesci[0] in ("oferta", "oferty") and czesci[1].isdigit() and czesci[2].isdigit():
        return odczyt.oferta_szczegoly(kon, stan, int(czesci[1]), int(czesci[2]))
    if len(czesci) == 4 and czesci[0] in ("oferta", "oferty") and czesci[1].isdigit() and czesci[2].isdigit() and czesci[3] == "rozstrzygniecia":
        return odczyt.rozstrzygniecia_oferty(kon, stan, int(czesci[1]), int(czesci[2]), wszystkie=(zap.get("wszystkie") or [""])[0] == "1")
    return 404, {"blad": "nieznana ścieżka API agenta"}


def _obsluz_decyzje_oferty(kon, magazyn, stan: st.Stan, token_info: dict, tab: int, wiersz: int, akcja_url: str, d: dict, dzis) -> tuple[int, dict]:
    uzas, blad_u = zapis.wymagane_uzasadnienie(d)
    if blad_u:
        return blad_u
    if akcja_url == "zostaw-wlascicielowi":
        wpis = agent_zdarzenia.zostaw_wlascicielowi(stan, token_info["nazwa"], tab, wiersz, str(d.get("rozstrzygniecie_id") or d.get("id") or ""), uzas)
        return 200, {"ok": True, "zostawiono_wlascicielowi": wpis}
    if akcja_url in ("rozstrzygnij", "rozstrzygnij-pytania"):
        pola, szczegoly, blad_p = zapis.zbuduj_pola_rozstrzygnij(d, akcja_url == "rozstrzygnij")
        if blad_p:
            return 400, {"blad": blad_p}
        return _wykonaj_decyzje(kon, magazyn, stan, token_info, pola["akcja"], tab, wiersz, pola, uzas, szczegoly_roz=szczegoly, dzis=dzis)
    if akcja_url == "napisz":
        tryb_n = str(d.get("tryb") or "napisz").strip()
        if tryb_n not in ("napisz", "mimo", "aktualizuj"):
            return 400, {"blad": "pole tryb musi być jednym z: napisz, mimo, aktualizuj"}
        return _wykonaj_decyzje(kon, magazyn, stan, token_info, tryb_n, tab, wiersz, {}, uzas, dzis=dzis)
    if akcja_url == "odrzuc":
        pola = {"powod": str(d.get("powod") or "").strip(), "powod_wlasny": str(d.get("powod_wlasny") or "").strip()}
        return _wykonaj_decyzje(kon, magazyn, stan, token_info, "odrzuc", tab, wiersz, pola, uzas, dzis=dzis)
    if akcja_url == "wznow":
        return _wykonaj_decyzje(kon, magazyn, stan, token_info, serwer_klik.AKCJA_WZNOW, tab, wiersz, {}, uzas, dzis=dzis)
    if akcja_url == "popraw-cv":
        return _wykonaj_decyzje(kon, magazyn, stan, token_info, serwer_klik.AKCJA_POPRAW_CV, tab, wiersz, {}, uzas, dzis=dzis)
    if akcja_url == "kanal":
        akcja_k = str(d.get("akcja") or ("pisz_z_linkiem" if d.get("kanal_url") else "pisz_mimo_to")).strip()
        if akcja_k not in AKCJE_KANALU_DOZWOLONE:
            return 400, {"blad": f"nieznana akcja kanału: {akcja_k!r}"}
        return _wykonaj_decyzje(kon, magazyn, stan, token_info, akcja_k, tab, wiersz, {"kanal_url": str(d.get("kanal_url") or "").strip()}, uzas, dzis=dzis)
    return 404, {"blad": "nieznana ścieżka API agenta"}


def obsluz_api(
    kon, magazyn, stan: st.Stan, metoda: str, sciezka: str, naglowki, cialo: bytes,
    *, zapytanie: dict | None = None, tylko_odczyt: bool = False, dzis=None,
) -> tuple[int, dict]:
    """`(kod HTTP, słownik JSON)` dla `/<token>/api/agent/<sciezka>`."""
    token_info = agent_tokeny.sprawdz_token(stan, naglowki)
    if token_info is None:
        return 403, {"blad": "brak lub nieaktywny token agenta"}
    czesci = [c for c in sciezka.strip("/").split("/") if c]
    if metoda == "GET":
        return _obsluz_get(kon, stan, token_info, czesci, zapytanie or {})
    if metoda != "POST":
        return 405, {"blad": "dozwolone metody: GET i POST"}
    if tylko_odczyt:
        return 403, {"blad": "tryb --na-sucho: zapis wyłączony"}
    try:
        d = json.loads(cialo.decode("utf-8") or "{}")
    except ValueError:
        return 400, {"blad": "zły JSON"}
    if not isinstance(d, dict):
        return 400, {"blad": "ciało żądania musi być obiektem JSON"}

    if len(czesci) == 2 and czesci[0] == "baza" and czesci[1] in ("dodaj", "zastap", "usun"):
        if not agent_tokeny.ma_zakres(token_info, "baza"):
            return 403, {"blad": "brak zakresu: baza"}
        return zapis.obsluz_baza_post(kon, stan, token_info, czesci[1], d, tryb_agenta(kon))

    if not agent_tokeny.ma_zakres(token_info, "decyzje"):
        return 403, {"blad": "brak zakresu: decyzje"}
    if czesci == ["ponow-triaz"]:
        return api_agenta_ponow_triaz.uruchom_z_api(kon, stan, token_info, d, tryb_agenta(kon))
    if czesci == ["cykl"]:
        return cykl_api.uruchom_z_api(kon, stan, token_info, d, tryb_agenta(kon))
    if czesci == ["zostaw-wlascicielowi"]:
        uzas, blad_u = zapis.wymagane_uzasadnienie(d)
        if blad_u:
            return blad_u
        try:
            tab, wiersz = int(d["tab"]), int(d["wiersz"])
        except (KeyError, TypeError, ValueError):
            return 400, {"blad": "podaj liczby tab i wiersz"}
        wpis = agent_zdarzenia.zostaw_wlascicielowi(stan, token_info["nazwa"], tab, wiersz, str(d.get("rozstrzygniecie_id") or ""), uzas)
        return 200, {"ok": True, "zostawiono_wlascicielowi": wpis}
    if len(czesci) == 4 and czesci[0] in ("oferta", "oferty") and czesci[1].isdigit() and czesci[2].isdigit():
        return _obsluz_decyzje_oferty(kon, magazyn, stan, token_info, int(czesci[1]), int(czesci[2]), czesci[3], d, dzis)
    return 404, {"blad": "nieznana ścieżka API agenta"}
