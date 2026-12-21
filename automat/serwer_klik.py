"""Pomocnicze funkcje obsługi kliknięć strony: oferta z ostatniego biegu, rozstrzygnięcia, wznowienie i przekierowania."""

from __future__ import annotations

import datetime
from pathlib import Path
from urllib.parse import urlencode

from automat import (
    dane as dane_mod, ocena_pytania as op,
    poprawa_cv, potok_w_tle, potok_wznowienie as pw, rozstrzygniecia as roz, rozstrzygniecia_migracja as rm,
    serwer_kanal, stan as st, strona, teczka, weryfikacja_styl as styl, wybor_trybu,
)
from automat.magazyn import ZRODLO_STRONA, BladMagazynu, OdmowaZapisu
from automat.magazyn_wspolne import czy_zrodlo_agenta_decyzji

AKCJE_KANALU = serwer_kanal.AKCJE
obsluz_kanal = serwer_kanal.obsluz
AKCJA_ROZSTRZYGNIJ = "rozstrzygnij"
AKCJA_ROZSTRZYGNIJ_PYTANIA = "rozstrzygnij_pytania"
AKCJA_POPRAW_CV = poprawa_cv.AKCJA
AKCJA_WZNOW = "wznow"
AKCJA_COFNIJ_ODRZUCENIE = "cofnij_odrzucenie"
AKCJA_ZASTOSUJ_PROPOZYCJE = "zastosuj_propozycje_agenta"
AKCJA_ODRZUC_PROPOZYCJE = "odrzuc_propozycje_agenta"
AKCJA_SZUKAJ_TERAZ = "szukaj_teraz"
AKCJE_PROPOZYCJI = (AKCJA_ZASTOSUJ_PROPOZYCJE, AKCJA_ODRZUC_PROPOZYCJE)
AKCJE_ROZSTRZYGNIEC = (AKCJA_ROZSTRZYGNIJ, AKCJA_ROZSTRZYGNIJ_PYTANIA, AKCJA_POPRAW_CV)


def znajdz(bieg: dict | None, tab: int, wiersz: int) -> dict | None:
    """Oferta z ostatniego biegu (kolejka, pominięte, do potwierdzenia, nieocenione) po tabeli i numerze wiersza."""
    if not bieg:
        return None
    for klucz in ("kolejka", "pominiete", "do_potwierdzenia", "nieocenione"):
        for o in bieg["wynik"].get(klucz, []):  # „nieocenione” nie ma w biegach sprzed 18.11.2026
            if o["tab"] == tab and o["id"] == wiersz:
                return o
    return None


def obsluz_wznow(
    kon, stan: st.Stan, tab: int, wiersz: int, oferta: dict,
    *, magazyn=None, dzis: datetime.date | None = None, kto: str = ZRODLO_STRONA, uzasadnienie: str = "",
) -> tuple[int, str]:
    """Wznawia ofertę zatrzymaną na błędzie technicznym (ZATRZYMANA -> WYBRANA) od kroku zapisanego w `_automat.json`."""
    teraz_stan = stan.stan_wiersza(tab, wiersz)
    if teraz_stan != st.ZATRZYMANA or not stan.mozna(tab, wiersz, st.WYBRANA):
        return 409, f"przejście ze stanu {teraz_stan} do {st.WYBRANA} jest zabronione"
    kat = teczka.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz)
    krok = teczka.czytaj_znacznik(kat).get("wstrzymany_krok") or ""
    if not krok and kat is not None:
        powod_a = str((stan.aplikacja(tab, wiersz) or {}).get("powod") or "")
        kroki_a = stan.kroki_oferty(tab, wiersz)
        if rm.czy_zatrzymanie_weryfikacji(powod_a, kroki_a, kat):
            pw.ustaw_wznowienie_od_kroku(kat, "weryfikacja")
            krok = "weryfikacja"
        elif (ost := pw.ostatni_krok_potoku(kroki_a).get("krok")) and roz.rozstrzygniete(kat, ost, do_zastosowania=True):
            pw.ustaw_wznowienie_od_kroku(kat, ost)
            krok = ost
    if wstrzymanie := wybor_trybu.przy_kliku(kon, magazyn, stan, oferta, tab, wiersz, kto, dzis, uzasadnienie):
        return wstrzymanie
    powod = f"wznów: {krok}" if krok else "wznów pisanie"
    try:
        stan.przejdz(tab, wiersz, st.WYBRANA, kto, powod, oferta, uzasadnienie=uzasadnienie)
    except st.PrzejscieZabronione as e:
        return 409, str(e)
    potok_w_tle.uruchom(kon, tab, wiersz)
    return 303, "ok"


def _otworz_ponownie_odrzucone(kat: Path | None) -> None:
    """Po „Cofnij” rozstrzygnięcia zamknięte odpowiedzią „odrzuć” znów czekają na decyzję (inaczej oferta utknęłaby)."""
    lista = roz.wczytaj(kat)
    zmiana = False
    for r in lista:
        if r.get("odpowiedz") in roz.DZIALANIA_ODRZUTU:
            r.update(odpowiedz="", wlasne_brzmienie="", kto="", kiedy="", zastosowano=False)
            zmiana = True
    if zmiana:
        roz.zapisz(kat, lista)


def obsluz_cofnij_odrzucenie(kon, magazyn, stan: st.Stan, tab: int, wiersz: int, *, do_pisania: bool = False) -> tuple[int, str]:
    """„Cofnij” po odrzuceniu: zdejmuje status w magazynie, przywraca stan sprzed odrzucenia i zapisuje decyzję w dzienniku.

    Cofa tylko odrzucenie zrobione na stronie; odrzucenie automatu (odsiew, rola wygasła) zostaje.
    """
    if stan.stan_wiersza(tab, wiersz) != st.ODRZUCONA:
        return 409, "ta oferta nie jest odrzucona"
    wpis = stan.ostatnie_przejscie(tab, wiersz, st.ODRZUCONA)
    if not wpis or (wpis.get("zrodlo") != ZRODLO_STRONA and not czy_zrodlo_agenta_decyzji(wpis.get("zrodlo", ""))):
        return 409, "tego odrzucenia nie można cofnąć: zrobił je automat"
    if magazyn is not None:
        try:
            magazyn.cofnij_odrzucenie(tab, wiersz, ZRODLO_STRONA)
        except OdmowaZapisu as e:
            return 409, str(e)
        except (BladMagazynu, OSError, ValueError) as e:
            return 502, f"magazyn nie odpowiada: {e}"
    try:
        stan.cofnij_odrzucenie(tab, wiersz, ZRODLO_STRONA, do_pisania=do_pisania)
    except st.PrzejscieZabronione as e:
        return 409, str(e)
    _otworz_ponownie_odrzucone(teczka.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz))
    return 303, "ok"


def _pozycje_do_zapisu(otwarte: list[dict], pola: dict) -> list[dict]:
    """Wybiera zakres pozycji do zapisania: sam kanał z okienka, resztę z karty decyzji albo wszystkie."""
    zostaw = {k.removeprefix("zostaw_wszystkie_") for k in pola if k.startswith("zostaw_wszystkie_")}
    if zostaw:
        return [r for r in otwarte if str(r["id"]) in zostaw]
    if pola.get("tylko_kanal") == "1":
        return [r for r in otwarte if r.get("rodzaj") == "kanal"]
    if pola.get("bez_kanalu") == "1":
        return [r for r in otwarte if r.get("rodzaj") != "kanal"]
    kanal = [r for r in otwarte if r.get("rodzaj") == "kanal"]
    if kanal and len(kanal) < len(otwarte):
        klucze = {k[4:] for k in pola if k.startswith("odp_") and str(pola.get(k) or "").strip()}
        kanal_ids = {str(r["id"]) for r in kanal}
        if klucze and klucze == kanal_ids:
            return kanal
    return otwarte


def obsluz_rozstrzygnij(
    kon, stan: st.Stan, tab: int, wiersz: int, pola: dict, oferta: dict,
    *, magazyn=None, dzis: datetime.date | None = None, kto: str = ZRODLO_STRONA, uzasadnienie: str = "",
    szczegoly_roz: dict | None = None, przed_startem=None,
) -> tuple[int, str]:
    """Zapisuje odpowiedzi na rozstrzygnięcia oferty; przy odrzuceniu zapisuje status i ODRZUCONA, inaczej wznawia potok gdy brak innych otwartych."""
    teraz_stan = stan.stan_wiersza(tab, wiersz)
    kat = teczka.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz)
    if kat is None:
        return 404, "nie znaleziono teczki tej oferty"
    otwarte = roz.otwarte(kat, wstrzymuje=True)
    if not otwarte:
        return 409, "brak otwartych rozstrzygnięć dla tej oferty"
    do_zapisu = _pozycje_do_zapisu(otwarte, pola)
    if not do_zapisu:
        return 409, "brak otwartych rozstrzygnięć w tej sekcji"
    if kto != ZRODLO_STRONA and any(r.get("rodzaj") == "sprzecznosc_triazu" for r in do_zapisu):
        return 409, "Sprzeczność ustawień z CV rozstrzyga właściciel w panelu."
    dozwolone_powody = kon.dane.get("powody_odrzutu") or strona.POWODY_ODRZUTU
    wybory, powod_odrzutu = {}, ""
    from automat.rozstrzygniecia_podobne import DZIALANIE, RODZAJ, pola_panelu

    for r in do_zapisu:
        rid = str(r["id"])
        if r.get("rodzaj") == RODZAJ and f"odp_{rid}" not in pola:
            wybory[rid] = (DZIALANIE, pola_panelu(r, pola))
            continue
        dz = str(pola.get(f"odp_{rid}") or "").strip()
        if not dz:
            return 400, "odpowiedz na wszystkie pozycje przed zapisaniem"
        if dz == "odrzuc":
            p_odrz = str(pola.get(f"powod_{rid}") or pola.get(f"wlasne_{rid}") or "").strip()
            if p_odrz not in dozwolone_powody:
                return 400, "wybierz powód odrzucenia z listy"
            wybory[rid] = (dz, p_odrz)
            powod_odrzutu = p_odrz
        else:
            wybory[rid] = (dz, str(pola.get(f"wlasne_{rid}") or ""))
            if dz in roz.DZIALANIA_ODRZUTU:
                powod_odrzutu = roz.DZIALANIA_ODRZUTU[dz]
    if powod_odrzutu:
        if not stan.mozna(tab, wiersz, st.ODRZUCONA):
            return 409, f"przejście ze stanu {teraz_stan} do {st.ODRZUCONA} jest zabronione"
        if magazyn is not None:
            data = (dzis or datetime.date.today()).isoformat()
            opis_kto = "decyzja właściciela: strona" if kto == ZRODLO_STRONA else f"decyzja {kto}"
            try:
                magazyn.ustaw_status(tab, wiersz, f"ODRZUCONE {data} ({opis_kto}, {powod_odrzutu})", kto)
            except OdmowaZapisu as e:
                return 409, str(e)
            except (BladMagazynu, OSError, ValueError) as e:
                return 502, f"magazyn nie odpowiada: {e}"
        try:
            roz.odpowiedz(stan, kat, tab, wiersz, wybory, kto=kto, uzasadnienie=uzasadnienie, szczegoly=szczegoly_roz)
            roz.oznacz_zastosowane(kat, list(wybory))
            stan.przejdz(tab, wiersz, st.ODRZUCONA, kto, powod_odrzutu, oferta, uzasadnienie=uzasadnienie)
        except roz.BladRozstrzygniecia as e:
            return 400, str(e)
        except st.PrzejscieZabronione as e:
            return 409, str(e)
        return 303, "ok"
    zostaja_otwarte = any(str(r["id"]) not in wybory for r in otwarte)
    if zostaja_otwarte:
        try:
            roz.odpowiedz(stan, kat, tab, wiersz, wybory, kto=kto, uzasadnienie=uzasadnienie, szczegoly=szczegoly_roz)
        except roz.BladRozstrzygniecia as e:
            return 400, str(e)
        return 303, "ok"
    if (aplikacja := stan.aplikacja(tab, wiersz)) and wybor_trybu.pominieta_z_powodu_trybu(kat, aplikacja):
        return 409, "tryb pracy nie pasuje do Profilu"
    if not stan.mozna(tab, wiersz, st.WYBRANA):
        return 409, f"przejście ze stanu {teraz_stan} do {st.WYBRANA} jest zabronione"
    if przed_startem and (odmowa := przed_startem()):
        return 409, odmowa
    try:
        roz.odpowiedz(stan, kat, tab, wiersz, wybory, kto=kto, uzasadnienie=uzasadnienie, szczegoly=szczegoly_roz)
        stan.przejdz(tab, wiersz, st.WYBRANA, kto, f"rozstrzygnięto: {len(wybory)}", oferta, uzasadnienie=uzasadnienie)
    except roz.BladRozstrzygniecia as e:
        return 400, str(e)
    except st.PrzejscieZabronione as e:
        return 409, str(e)
    potok_w_tle.uruchom(kon, tab, wiersz)
    return 303, "ok"


def obsluz_rozstrzygnij_pytania(
    kon, stan: st.Stan, tab: int, wiersz: int, pola: dict, oferta: dict,
    *, kto: str = ZRODLO_STRONA, uzasadnienie: str = "",
) -> tuple[int, str]:
    """Zapisuje odpowiedzi na nieblokujące pytania z oceny (Tak/Nie/Pomiń), dopisuje do bazy bez zmiany stanu oferty."""
    wyniki = Path(kon["sciezki.wyniki"]).expanduser()
    kat = teczka.znajdz(wyniki, tab, wiersz)
    if kat is None:
        return 404, "nie znaleziono teczki tej oferty"
    otwarte = roz.otwarte(kat, wstrzymuje=False)
    if not otwarte:
        return 409, "brak otwartych pytań o Ciebie dla tej oferty"
    wybory = {}
    for r in otwarte:
        rid = str(r["id"])
        wlasne = str(pola.get(f"wlasne_{rid}") or "")
        dz = str(pola.get(f"odp_{rid}") or "").strip() or ("tak" if wlasne.strip() else "")
        if dz:
            wybory[rid] = (dz, wlasne)
    if not wybory:
        return 400, "wybierz odpowiedź przy przynajmniej jednym pytaniu"
    dane = dane_mod.katalog(kon["sciezki"], kon["sciezki.repo"])
    try:
        op.odpowiedz_w_ofercie(stan, dane, kat, tab, wiersz, wybory, wyniki=wyniki, oferta=oferta, kto=kto, uzasadnienie=uzasadnienie)
    except roz.BladRozstrzygniecia as e:
        return 400, str(e)
    return 303, "ok"


def obsluz_szukaj_teraz(kon, stan: st.Stan, kto: str = ZRODLO_STRONA) -> tuple[int, str]:
    """Uruchamia szukanie nowych ofert teraz z ekranu Do zrobienia (bez zużycia limitu agenta)."""
    from automat import api_agenta_cykl  # noqa: PLC0415

    return api_agenta_cykl.uruchom_z_propozycji(kon, stan, kto, "Szukaj nowych ofert teraz")


def adres_po_kliku(pola: dict) -> str:
    """Gdzie przekierować po udanym kliknięciu: pisanie CV i „Cofnij” na stronę oferty, zapytaj na #agent, reszta na pulpit."""
    if pola.get("seria") == "1":
        return "#cv-dzis-potwierdzenia"
    if pola.get("akcja") == "przywroc_odlozona":
        return "oferty?zakladka=odlozone"
    if pola.get("akcja") in AKCJE_PROPOZYCJI:
        if pola.get("powrot") == "baza":
            return "baza"
        if pola.get("powrot") == "dzis":
            return ""
        if str(pola.get("tab") or "").isdigit() and str(pola.get("wiersz") or "").isdigit() and int(pola["tab"]) > 0:
            return f"oferta/{int(pola['tab'])}/{int(pola['wiersz'])}"
        return "baza"
    if pola.get("akcja") in (
        "napisz",
        "mimo",
        "aktualizuj",
        styl.AKCJA,
        AKCJA_WZNOW,
        AKCJA_COFNIJ_ODRZUCENIE,
        *AKCJE_ROZSTRZYGNIEC,
        *AKCJE_KANALU,
    ):
        return f"oferta/{int(pola['tab'])}/{int(pola['wiersz'])}"
    if pola.get("akcja") == "zapytaj":
        return f"oferta/{int(pola['tab'])}/{int(pola['wiersz'])}#agent"
    return ""


def naglowki_po_kliku(pola: dict, adres: str) -> dict:
    """Zachowuje wybór podglądu i filtry przy odpytywaniu ekranu Do zrobienia po akcji pisania."""
    from automat import postep_karta, serwer_fragmenty as sf

    seg, zap = sf._rozbij_adres(adres)
    if seg or pola.get("akcja") not in postep_karta.AKCJE_PISANIA or pola.get("seria") == "1":
        return {}
    zap["oferta"] = [f'{int(pola["tab"])}-{int(pola["wiersz"])}']
    return {sf.NAGLOWEK_NOWY_ADRES: "?" + urlencode(zap, doseq=True) + "#cv-dzis-podglad"}
