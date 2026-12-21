"""Pytanie o tryb pracy przed przekazaniem oferty do potoku."""

from __future__ import annotations

import datetime
from pathlib import Path
from types import SimpleNamespace

from automat import slad_etapy
from automat import blokada, rozstrzygniecia as roz, rozstrzygniecia_historia as rh
from automat import rozstrzygniecia_kroki as rk, stan as st, teczka, tryb_spor
from automat.magazyn import BladMagazynu
from odsiew import skrypt_ocena, skrypt_zapis, tryb_pracy, tryb_zapis
from odsiew.skrypt_tryb_slowa import POCZATEK_SPORU
from odsiew.werdykt import DP_KRYTERIUM

TRIAZ = tryb_pracy.TRYB_TRIAZ
PYTANIE = tryb_spor.PYTANIE  # zapisany identyfikator stanu
BIEG = "wybor-trybu"
AKCJE_PISANIA = ("napisz", "mimo", "aktualizuj")
ZGODA = tryb_spor.ZGODA


def potwierdzony(lista: list[dict]) -> bool:
    return any(r["odpowiedz"] in ZGODA for r in roz.rozstrzygniete(lista, "tryb"))


def ocena_zamknietego_pytania(pytania, aplikacja):
    """Odczytaj zapisaną ocenę przed dokończeniem przejścia w bazie stanu."""
    return next((
        r['ocena_trybu'] for r in roz.rozstrzygniete(pytania, 'tryb')
        if r.get('zastapione_przez') == st.ZRODLO_PRZELICZENIA_TRYBU
        and r.get('stan_przed_ocena') == aplikacja['zmieniono']
    ), {})


def pominieta_z_powodu_trybu(pytania, aplikacja):
    if aplikacja['stan'] == st.POMINIETA:
        return aplikacja['zrodlo'] == st.ZRODLO_PRZELICZENIA_TRYBU
    return aplikacja['stan'] == st.DECYZJA and (
        ocena_zamknietego_pytania(pytania, aplikacja).get('werdykt') == tryb_pracy.NIE_PASUJE
    )


def _aktualna_oferta(magazyn, oferta: dict) -> dict:
    # Ponowny odsiew aktualizuje magazyn bez zmiany migawki ostatniego biegu.
    if hasattr(magazyn, "wiersz"):
        try:
            return magazyn.wiersz(oferta["tab"], oferta["id"])
        except (BladMagazynu, OSError, ValueError):
            pass  # przy niedostępnym magazynie pozostaje wynik ostatniego biegu
    return oferta


def pyta_automat(oferta: dict) -> bool:
    """Czy bieg automatu sam zadaje pytanie o tryb ofercie do potwierdzenia: po agencie albo przy sporze portalu z opisem."""
    triaz = oferta.get("triaz")
    return triaz == TRIAZ or triaz == DP_KRYTERIUM and POCZATEK_SPORU in str(oferta.get("powod_odsiewu") or "")


def _ocena_do_wyboru(aktualna: dict) -> dict:
    """Ocena trybu dla wyboru; spór portalu z opisem zapisany przez odsiew rozstrzyga właściciel (D-2026-12-16-09)."""
    wynik = tryb_pracy.odczytaj(aktualna)
    spor = skrypt_zapis.spor_trybu(aktualna)
    if not spor or wynik.get("werdykt") == tryb_pracy.NIE_PASUJE:
        return wynik
    return {"werdykt": tryb_pracy.NIEPEWNE, "agent": True, "cytat": spor, "spor_portalu": True,
            "profil": tryb_zapis.zapisany_profil(aktualna) or {}}


def zamek_oferty(wyniki: Path, tab: int, wiersz: int):
    return blokada.zajmij(wyniki / ".wybor-trybu" / f"{tab}-{wiersz}.lock")


def teczka_pytania(kat: Path) -> bool:
    znacznik = teczka.czytaj_znacznik(kat)
    if znacznik.get('bieg') == BIEG:
        return True
    return znacznik.get('wstrzymany_krok') == 'tryb' and not (kat / 'do-wysylki.json').exists() and any(
        r.get('zastapione_przez') == st.ZRODLO_PRZELICZENIA_TRYBU
        for r in roz.rozstrzygniete(kat, 'tryb')
    )


def przy_kliku(kon, magazyn, stan, oferta, tab, wiersz, kto, dzis, uzasadnienie, *, przed_pytaniem=None, pomin_tryb=False) -> tuple | None:
    """Przekieruj do pytania albo zwróć odmowę podczas równoległej zmiany oferty."""
    wyniki = Path(kon["sciezki.wyniki"]).expanduser()
    o = {**oferta, "tab": tab, "id": wiersz}
    try:
        powod = zatrzymaj(kon, magazyn, stan, wyniki, o, kto, dzis=dzis, uzasadnienie=uzasadnienie, przed_pytaniem=przed_pytaniem, pomin_tryb=pomin_tryb)
    except st.PrzejscieZabronione as e:
        return 409, str(e)
    if powod:
        return (303 if powod == PYTANIE else 409), powod
    return None


def zapisz_odpowiedz(kon, stan, tab, wiersz, pola, oferta, **argumenty) -> tuple:
    """Przy pytaniu z wyboru tylko jeden zapis może przekazać ofertę do potoku."""
    from automat import dubel, dubel_klik, dubel_teksty, odlozone, serwer_klik

    if odlozone.wpisy(stan).get((tab, wiersz)):
        return 409, "najpierw cofnij odłożenie"
    wyniki = Path(kon["sciezki.wyniki"]).expanduser()
    zamek_wiersza = zamek_oferty(wyniki, tab, wiersz)
    if zamek_wiersza is None:
        return 409, "trwa wybór tej oferty, spróbuj ponownie"

    def sprawdz_dubla():
        trafienie = dubel_klik.trafienie(kon, stan, tab, wiersz, oferta)
        if dubel.wolno_pisac(trafienie, argumenty["kto"], stan):
            return ""
        prog = kon.dane.get("dni_aktualizacji_cv", dubel.DNI_DOMYSLNIE)
        return dubel_teksty.odmowa(trafienie, prog)

    with zamek_wiersza:
        aplikacja = stan.aplikacja(tab, wiersz) or {}
        kat = teczka.znajdz(wyniki, tab, wiersz)
        spor_triazu = any(r.get("rodzaj") == "sprzecznosc_triazu" for r in roz.otwarte(kat, wstrzymuje=True))
        if aplikacja.get("powod") != PYTANIE and not spor_triazu:
            return serwer_klik.obsluz_rozstrzygnij(kon, stan, tab, wiersz, pola, oferta, **argumenty)

        # Bliźniacze oferty mogą czekać na decyzję, ale tylko pierwsza zgoda zajmuje miejsce w potoku.
        zamek = blokada.zajmij(wyniki / ".wybor-trybu" / "odpowiedzi.lock")
        if zamek is None:
            return 409, "trwa zapis decyzji o ofercie, spróbuj ponownie"
        with zamek:
            return serwer_klik.obsluz_rozstrzygnij(
                kon, stan, tab, wiersz, pola, oferta, przed_startem=sprawdz_dubla, **argumenty,
            )


@slad_etapy.blokada_trybu
def zatrzymaj(kon, magazyn, stan, wyniki: Path, oferta: dict, kto: str, *, dzis=None, uzasadnienie="", przed_pytaniem=None, pomin_tryb=False) -> str:
    """Zwraca powód wstrzymania wyboru albo pusty tekst, gdy można przejść do pisania."""
    tab, wiersz = oferta["tab"], oferta["id"]
    aktualna = _aktualna_oferta(magazyn, oferta)
    wynik = _ocena_do_wyboru(aktualna)
    triaz = aktualna.get("triaz", "")
    werdykt = wynik.get('werdykt')
    if kon is not None and tryb_zapis.zapisany_profil(aktualna) is not None:
        from automat.potok import wczytaj_kandydata

        if tryb_zapis.profil_zmieniony(aktualna, wczytaj_kandydata(kon)):
            return 'po zmianie Profilu tryb pracy czeka na ponowny odsiew'
    profil_odsiewu = skrypt_zapis.odczytaj(aktualna).get("profil") or {}
    # Tryb ze strony pracodawcy liczony regułą Profilu zastępuje starszą ocenę; spór pyta właściciela z dowodami.
    spor = None if pomin_tryb else tryb_spor.spor_oferty(aktualna)
    z_pracodawcy = bool(skrypt_zapis.tryb_pracodawcy(aktualna)) and (
        skrypt_zapis.ocena_trybu(aktualna).get("decyzja") == skrypt_ocena.PRZECHODZI)
    if werdykt == tryb_pracy.NIE_PASUJE and not pomin_tryb and not z_pracodawcy:
        return 'tryb pracy nie pasuje do Profilu'
    if not (spor or z_pracodawcy) and (
            (werdykt == tryb_pracy.NIEPEWNE and not wynik.get('agent')) or (not wynik and triaz == TRIAZ)):
        return 'tryb pracy czeka na sprawdzenie przez odsiew'
    cytat = wynik.get('cytat', '') if werdykt == tryb_pracy.NIEPEWNE and not z_pracodawcy else None
    if spor:
        cytat = tryb_spor.wynik_pytania(spor, str(aktualna.get("url") or oferta.get("url") or ""), profil_odsiewu)["dowod_oferty"]["cytat"]
    stan_oferty = stan.stan_wiersza(tab, wiersz)
    if stan_oferty != st.DECYZJA and cytat is None:
        return ""
    if not stan.mozna(tab, wiersz, st.WYBRANA):
        return "oferta zmieniła stan podczas wyboru"
    zamek = zamek_oferty(wyniki, tab, wiersz)
    if zamek is None:
        return "trwa wybór tej oferty, spróbuj ponownie"
    with zamek:
        kat = teczka.znajdz(wyniki, tab, wiersz)
        if kat:
            # Stare odpowiedzi mogą jeszcze znajdować się tylko w archiwum.
            rh.odtworz(kat)
        lista = roz.wczytaj(kat)
        stan_oferty = stan.stan_wiersza(tab, wiersz)
        if spor and kat and roz.otwarte(lista, 'tryb') and not potwierdzony(lista):
            lista = tryb_spor.dopisz_pytanie(oferta, lista, spor, profil_odsiewu)  # istniejące pytanie dostaje oba cytaty
            roz.zapisz(kat, lista)
        otwarte = roz.otwarte(lista, wstrzymuje=True)
        if (werdykt == tryb_pracy.PASUJE or skrypt_zapis.ocena_trybu(aktualna).get("decyzja") == skrypt_ocena.PRZECHODZI) and (stare := roz.otwarte(otwarte, 'tryb')):
            # Poprzednie pytanie wynikało z braku pewnego wyniku. Zachowaj historię,
            # ale nie udawaj odpowiedzi użytkownika ani nie pomijaj innych pytań.
            for r in stare:
                r.update(odpowiedz='zastąpione', zastapione_przez='ocenę trybu w odsiewie', zastosowano=True)
            roz.zapisz(kat, lista)
            otwarte = roz.otwarte(lista, wstrzymuje=True)
        if stan_oferty == st.DECYZJA and otwarte:
            if not roz.otwarte(otwarte, "tryb"):
                return "najpierw odpowiedz na otwarte pytania przy ofercie"
            if przed_pytaniem:
                przed_pytaniem(kat)
            return PYTANIE
        if cytat is None or potwierdzony(lista):
            return ""
        if stan_oferty != st.DECYZJA and not stan.mozna(tab, wiersz, st.DECYZJA):
            return "oferta zmieniła stan podczas wyboru"
        if not kat:
            kat = teczka.zaloz(wyniki, oferta, BIEG, dzis or datetime.date.today())
        if spor:
            roz.zapisz(kat, tryb_spor.dopisz_pytanie(oferta, lista, spor, profil_odsiewu))
        elif not roz.otwarte(otwarte, "tryb"):
            pytanie = rk.rozstrzygniecie_trybu(SimpleNamespace(oferta=oferta), cytat, nr=rh.nastepny_nr(lista), wynik=wynik)
            roz.zapisz(kat, lista + [pytanie])
        if przed_pytaniem:
            przed_pytaniem(kat)
        if stan_oferty != st.DECYZJA:
            stan.przejdz(tab, wiersz, st.DECYZJA, kto, PYTANIE, oferta, uzasadnienie=uzasadnienie)
        return PYTANIE
