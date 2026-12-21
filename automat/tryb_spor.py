"""Spór o tryb pracy: ogłoszenie kontra strona pracodawcy rozstrzyga właściciel (zasada 3, D-2026-12-16-09).

Jedno trwałe rozstrzygnięcie w teczce oferty (`automat/rozstrzygniecia.py`, krok `tryb`) z oboma cytatami
i oboma adresami: pola portalu, opisu albo wcześniejszej oceny z dowodem oraz strony pracodawcy. Istniejące otwarte
pytanie o tryb dostaje te dowody zamiast drugiego pytania. Zgodny odczyt pracodawcy zamyka otwarte pytania o tryb.
Cykl woła `zglos_z_cyklu` po zapisie kanału; wybór oferty i krok kanału w potoku używają tych samych funkcji.
Odpowiedzi (pisz / odrzuć) obsługuje zwykła ścieżka pytania o tryb (`automat/wybor_trybu.py`, `serwer_klik`).
"""

from __future__ import annotations

import datetime
from pathlib import Path
from types import SimpleNamespace

from automat import blokada, rozstrzygniecia as roz, rozstrzygniecia_historia as rh, rozstrzygniecia_kroki as rk
from automat import stan as st, teczka
from automat.preferencje_trybu import profil
from odsiew import log, skrypt_zapis
from odsiew.skrypt_tryb_pracodawcy import KLUCZ_SPORU, ZRODLO, spor_oceny

PYTANIE = "czeka na decyzję: niejasny tryb pracy zdalnej (przed pisaniem)"  # ten sam stan co pytanie przy wyborze
BIEG = "wybor-trybu"
ZGODA = {"zdalna", "hybryda"}
ZASTAPIONE_PRZEZ = "tryb ze strony pracodawcy"
SPORNA_RZECZ = "Ogłoszenie i strona pracodawcy podają inny tryb pracy. Czy chcesz pisać CV?"


def spor_oferty(wiersz: dict) -> dict | None:
    """Spór zapisany w ostatniej ocenie trybu oferty albo None."""
    return spor_oceny(skrypt_zapis.ocena_trybu(wiersz))


def potwierdzony(lista: list[dict]) -> bool:
    """Czy właściciel już odpowiedział, że tryb pasuje (zdalna albo hybryda wyjątkowo)."""
    return any(r.get("odpowiedz") in ZGODA for r in roz.rozstrzygniete(lista, "tryb"))


def oferta_pytania(w: dict) -> dict:
    """Dane oferty do teczki i stanu z wiersza magazynu (nazwy kolumn albo pola stanu)."""
    return {
        "tab": int(w.get("tab") or 0), "id": int(w["id"]),
        "firma": str(w.get("firma") or w.get("Company") or ""), "tytul": str(w.get("tytul") or w.get("Job Title") or ""),
        "url": str(w.get("url") or w.get("Job URL") or ""),
    }


def wynik_pytania(spor: dict, url_oferty: str, profil_oferty: dict | None) -> dict:
    """Dowody obu stron w formacie pytania o tryb: cytaty ogłoszenia i strony pracodawcy z adresami."""
    og = spor.get("ogloszenie") or []
    p = spor["pracodawca"]
    cytat_og = "; ".join(f"{d.get('skad')}: „{d.get('cytat')}”" for d in og) or "brak"
    return {
        "dowod_oferty": {"cytat": cytat_og, "zrodlo": next((d["adres"] for d in og if d.get("adres")), url_oferty)},
        "dowod_agenta": {"cytat": f"„{p.get('cytat')}” ({p.get('tryb')})", "zrodlo": p.get("adres") or "", "etykieta": "Strona pracodawcy"},
        "profil": profil_oferty or {},
        "sporna_rzecz": SPORNA_RZECZ,
    }


def dopisz_pytanie(oferta: dict, lista: list[dict], spor: dict, profil_oferty: dict | None) -> list[dict]:
    """Lista rozstrzygnięć z jednym otwartym pytaniem o spór: istniejące pytanie o tryb dostaje dowody obu stron."""
    wynik = wynik_pytania(spor, str(oferta.get("url") or ""), profil_oferty)
    nowe = rk.rozstrzygniecie_trybu(SimpleNamespace(oferta=oferta), wynik["dowod_oferty"]["cytat"], nr=rh.nastepny_nr(lista), wynik=wynik)
    nowe[KLUCZ_SPORU] = spor
    otwarte = roz.otwarte(lista, "tryb")
    for r in otwarte:
        r.update({k: nowe[k] for k in ("sporna_rzecz", "z_czym_sie_kloci", "linki", "odpowiedzi", KLUCZ_SPORU) if k in nowe})
    return lista if otwarte else [*lista, nowe]


def zamknij_pytania(lista: list[dict]) -> bool:
    """Zamyka otwarte pytania o tryb po zgodnym odczycie pracodawcy (historia zostaje); True, gdy coś zamknięto."""
    otwarte = roz.otwarte(lista, "tryb")
    for r in otwarte:
        r.update(odpowiedz="zastąpione", zastapione_przez=ZASTAPIONE_PRZEZ, zastosowano=True)
    return bool(otwarte)


def zglos(kon, stan, wiersz: dict, *, kandydat: dict | None = None, kto: str = "automat", dzis=None) -> bool:
    """Zakłada (albo uzupełnia) pytanie o spór w teczce i przenosi ofertę do decyzji; False, gdy nie trzeba pytać."""
    spor = spor_oferty(wiersz)
    oferta = oferta_pytania(wiersz)
    tab, nr = oferta["tab"], oferta["id"]
    if spor is None or stan.stan_wiersza(tab, nr) not in (st.NOWA, st.POMINIETA, st.DECYZJA):
        return False
    wyniki = Path(kon["sciezki.wyniki"]).expanduser()
    zamek = blokada.zajmij(wyniki / ".wybor-trybu" / f"{tab}-{nr}.lock")
    if zamek is None:
        return False
    with zamek:
        kat = teczka.znajdz(wyniki, tab, nr)
        if kat:
            rh.odtworz(kat)
        lista = roz.wczytaj(kat)
        if potwierdzony(lista):
            return False
        if kat is None:
            kat = teczka.zaloz(wyniki, oferta, BIEG, dzis or datetime.date.today())
        roz.zapisz(kat, dopisz_pytanie(oferta, lista, spor, profil(kandydat or {})))
        if stan.stan_wiersza(tab, nr) != st.DECYZJA and stan.mozna(tab, nr, st.DECYZJA):
            stan.przejdz(tab, nr, st.DECYZJA, kto, PYTANIE, oferta)
    return True


def zglos_z_cyklu(kon, tab: int, wiersz: dict) -> bool:
    """Wywołanie z kroku kanału w cyklu: własne połączenie ze stanem; błąd nie przerywa szukania kanałów."""
    from odsiew import ustawienia as ust  # noqa: PLC0415 — Profil bieżącego biegu odsiewu

    try:
        stan = st.Stan(kon["sciezki.stan_db"], kon.poziom)
    except Exception as e:  # noqa: BLE001
        log(f"[kanał] tab {tab} #{wiersz.get('id')}: pytanie o sprzeczny tryb nie powstało ({type(e).__name__})")
        return False
    try:
        return zglos(kon, stan, {**wiersz, "tab": tab}, kandydat=ust.KANDYDAT)
    except Exception as e:  # noqa: BLE001 — oferta zostaje z „nie wiem”, pytanie powstanie przy wyborze
        log(f"[kanał] tab {tab} #{wiersz.get('id')}: pytanie o sprzeczny tryb nie powstało ({type(e).__name__}: {e})")
        return False
    finally:
        stan.zamknij()
