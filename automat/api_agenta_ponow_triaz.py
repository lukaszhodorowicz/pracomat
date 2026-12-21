"""Ręczne ponowienie triażu przez API z limitem współdzielonym z uruchomieniem cyklu."""

from automat import agent_propozycje, agent_tokeny, api_agenta_cykl as cykl, api_agenta_zapis, ponow_triaz

AKCJA = "ponow_triaz"


def uruchom_z_api(kon, stan, token_info, dane, tryb):
    uzas, blad = api_agenta_zapis.wymagane_uzasadnienie(dane)
    if blad:
        return blad

    t = cykl.teraz_instancji()
    dzien, czas = t.date().isoformat(), t.isoformat(timespec="seconds")
    limit = cykl.limit_cykli_dziennie(kon)
    agent = token_info["nazwa"]
    oferty = dane.get("oferty")
    with cykl.ZAMEK_LIMITU:
        uzyto = cykl.uzyto_dzis(stan, dzien)
        if blad := cykl.blad_limitu(limit, uzyto, t):
            return blad
        if tryb == "tylko_proponuje":
            kod, klucze = ponow_triaz.sprawdz(kon, stan, oferty)
            if kod != 200:
                return kod, klucze
            oferty = [{"tab": tab, "wiersz": nr} for tab, nr in klucze]
            prop = agent_propozycje.dodaj(stan, agent, AKCJA, {"oferty": oferty}, uzas)
            odp = {"ok": True, "zastosowano": False, "propozycja": prop}
        else:
            kod, odp = ponow_triaz.uruchom(kon, stan, oferty)
            if kod != 202:
                return kod, odp
            kto = agent_tokeny.autor(token_info)
            cykl._zapisz_start_agenta(stan, odp["bieg_id"], dzien, czas, agent, uzas)
            stan.dziennik(AKCJA, powod=odp["bieg_id"], zrodlo=kto, uzasadnienie=uzas)
            odp.update(zastosowano=True, kto=kto, start=czas)
            uzyto += 1
        return 202, {
            **odp, "tryb": tryb, "limit_dzienny": limit, "uzyto_dzis": uzyto, "zostalo_dzis": limit - uzyto,
        }
