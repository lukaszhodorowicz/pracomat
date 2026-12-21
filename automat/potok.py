"""Potok CV bez człowieka: program prowadzi kroki skilla `dopasuj-cv` dla ofert WYBRANA (poziom 1 tylko z kliknięcia, poziom 2 wszystkie).

Kolejność kroków i stany są tutaj; treść każdego kroku leży w `kroki_*.py` i plikach
skilli. Jedna oferta naraz, blokada pliku `potok.lock` obok `stan.db`, bezpiecznik serwera przed
każdą ofertą. Każdy krok zostawia wiersz w tabeli `kroki` (czas, model, tokeny, USD, wynik).
Wynik oferty: CV_GOTOWE, CZEKA_NA_ODPOWIEDZI, ZATRZYMANA (powód z cytatem) albo ODRZUCONA
(wyłącznie „rola wygasła” z cytatem, zapis przez `magazyn.py`). Wyjątek bramy to krok z wynikiem `blad`.
"""

from __future__ import annotations

import datetime
import subprocess
import time
import tomllib
from pathlib import Path

from automat import blokada as zamek
from automat import bezpiecznik, dubel, kontrole_pominiecia as kpo, limit_konta, logowanie_chatgpt, migracja_kanalu, migracja_logowania, migracja_research, potok_wznowienie as pw, rozstrzygniecia as roz, straznik_krokow as sk, teczka
from automat import kroki_bramki as kb
from automat import kroki_formularz as kf
from automat import kroki_kanal as kk
from automat import kroki_modelu as km
from automat import kroki_pisanie as kp
from automat import kroki_wyjscie as kw
from automat import slad, slad_etapy, stan as st
from automat import weryfikacja as wr
from automat.magazyn import BladMagazynu, OdmowaZapisu
ZRODLO = "automat"
KROKI_ZWIADU = (
    ("wiersz", kb.krok_wiersz),
    ("tryb", kb.krok_tryb),
    ("kanal", kk.krok_kanal),
    ("zywotnosc", kb.krok_zywotnosc),
    ("formularz", kf.krok_formularz),
)
KROKI_CV = (
    ("oferta", km.krok_oferta),
    ("ocena", km.krok_ocena),
    ("research", km.krok_research),
    ("cv", kp.krok_cv),
    ("list", kp.krok_list),
    ("odpowiedzi", kp.krok_odpowiedzi),
    ("jak-aplikowac", kw.krok_jak_aplikowac_przed_filtrami),
    ("weryfikacja", wr.krok_weryfikacja),
    ("pdf", kw.krok_pdf),
    ("wyjscie", kw.krok_wyjscie),
)
LIMIT_POWODU = 400
def wczytaj_kandydata(kon) -> dict:
    """`config/kandydat.toml` (ścieżka `sciezki.kandydat`); brak pliku = pusty słownik (deklaracje do pytań)."""
    from automat.ustawienia_schemat import sciezki_plikow

    p = sciezki_plikow(kon)['K']
    return tomllib.loads(p.read_text(encoding='utf-8')) if p.is_file() else {}

def _wynik_bledu(e: Exception) -> tuple:
    """(wynik kroku, powód) dla wyjątku spoza bramek: czas albo błąd."""
    if isinstance(
        e, (TimeoutError, subprocess.TimeoutExpired)
    ) or "limit czasu" in str(e):
        return "czas", f"przekroczony czas: {e}"
    return "blad", f"{type(e).__name__}: {e}"

class Potok:
    """Jeden bieg potoku: `przetworz(tab, wiersz)` dla oferty WYBRANA albo `uruchom()` dla wszystkich."""

    def __init__(self, kon, magazyn, stan: st.Stan, brama, narzedzia, zegar=time.monotonic, dzis=None, log=print):
        self.kon, self.magazyn, self.stan = kon, magazyn, stan
        self.brama, self.narzedzia, self.zegar, self.log = brama, narzedzia, zegar, log
        self.dzis = dzis or datetime.date.today()

    @slad_etapy.przejscie
    def _zakoncz(self, tab, wiersz, do: str, powod: str, oferta=None) -> None:
        """Przejście stanu; gdy ktoś zmienił stan w trakcie (np. odrzut), wpis w dzienniku zamiast wyjątku."""
        try:
            self.stan.przejdz(tab, wiersz, do, ZRODLO, powod[:LIMIT_POWODU], oferta)
        except st.PrzejscieZabronione as e:
            self.stan.dziennik("przejscie-pominiete", tab, wiersz, self.stan.stan_wiersza(tab, wiersz), do, str(e), ZRODLO)

    @slad_etapy.krok
    def _krok(self, k, bieg, nazwa, funkcja) -> None:
        k.uzycie, k.model, k.krok = {}, "", nazwa
        poczatek, t0 = st.teraz(), self.zegar()
        tab, wiersz = k.oferta["tab"], k.oferta["id"]
        k.ident_kroku = sk.rozpocznij(self.stan, tab, wiersz, nazwa, poczatek, bieg=bieg)
        wpis = {"bieg": bieg, "krok": nazwa, "poczatek": poczatek, "powod": ""}
        blad = None
        try:
            funkcja(k)
        except roz.OczekujeNaDecyzje as e:
            wpis.update(wynik="decyzja", powod=e.powod)
            raise
        except kb.Zatrzymanie as e:
            wpis.update(wynik="stop", powod=e.powod)
            raise
        except kb.RolaWygasla:
            wpis.update(wynik="stop", powod="rola wygasła")
            raise
        except Exception as e:
            blad = e
            wpis["wynik"], wpis["powod"] = _wynik_bledu(e)
            raise
        else:
            wpis["wynik"] = "ok"
        finally:
            if "wynik" in wpis:  # Po przerwaniu procesu aktywny krok rozlicza strażnik.
                wpis.update(
                    czas_s=self.zegar() - t0, model=k.model, uzycie=k.uzycie,
                    wysilek=self.kon["modele"]["wysilek"] if k.model else "",
                )
                slad.dane({"wynik_kroku": wpis})
                sk.zakoncz(
                    self.stan, k.ident_kroku, wynik=wpis["wynik"], prog_min=sk.prog(self.kon), blad=blad,
                    zapis_kroku=(tab, wiersz, wpis),
                )

    @slad_etapy.potok
    def przetworz(self, tab: int, wiersz: int) -> str:
        """Prowadzi jedną ofertę przez potok (albo wznawia od wstrzymanego kroku); zwraca stan końcowy."""
        app = self.stan.aplikacja(tab, wiersz)
        po_migracji = bool(app and pw.oczekuje_na_wznowienie(app))
        if not app or (app["stan"] != st.WYBRANA and not po_migracji):
            return app["stan"] if app else st.NOWA
        blokada_modelu = logowanie_chatgpt.wylogowany(self.kon["modele"]["dostawca"]) and logowanie_chatgpt.BLOKADA
        if blokada_modelu or (termin := limit_konta.termin(self.kon["modele"]["dostawca"])):
            blokada_modelu = blokada_modelu or limit_konta.zdanie(termin, self.kon["modele"]["dostawca"])
            slad_etapy.stop(blokada_modelu)
            self.log(blokada_modelu)
            return "czeka"
        wyniki_kat = Path(self.kon["sciezki.wyniki"]).expanduser()
        wzn = pw.punkt_wznowienia(wyniki_kat, tab, wiersz)
        if po_migracji and app["powod"] == migracja_research.POWOD and not wzn:
            wzn = pw.punkt_wznowienia_po_migracji(wyniki_kat, self.stan, tab, wiersz)
        if po_migracji and app["powod"] == migracja_kanalu.POWOD and not wzn:
            wzn = pw.punkt_wznowienia_po_migracji_kanalu(wyniki_kat, self.stan, tab, wiersz)
        if not wzn and not po_migracji:
            start = self.stan.ostatnie_przejscie(tab, wiersz, st.WYBRANA) or {}
            if (start.get("powod") or "").startswith("właściwy link: "):
                wzn = pw.punkt_wznowienia_z_linkiem(wyniki_kat, self.stan, tab, wiersz)
        if not wzn and not po_migracji:
            trafienie = dubel.odbij(self.stan, self.kon, app, self.dzis)
            if trafienie:  # bliźniak z CV albo w toku: oferta wraca do pominiętych, bez teczki i bez modelu
                self._zakoncz(tab, wiersz, st.POMINIETA, trafienie.powod[:LIMIT_POWODU])
                return st.POMINIETA
        powod = bezpiecznik.sprawdz(self.kon["potok"])
        if powod:
            slad_etapy.stop(powod)
            if not po_migracji:
                self.stan.oznacz_powod(tab, wiersz, powod)
            return "czeka"
        if po_migracji:
            self.stan.oznacz_powod(tab, wiersz, "wznowienie potoku")
        oferta = {"tab": tab, "id": wiersz, "firma": app["firma"], "tytul": app["tytul"], "url": app["url"]}
        if wzn:
            kat, znak = wzn
            bieg = str(znak.get("bieg") or st.teraz())
            kroki_ok = list(znak.get("kroki_ok") or [])
            k = kb.Kontekst(self.kon, self.magazyn, self.narzedzia, kat, teczka.Pytania(kat), oferta, brama=self.brama, stan=self.stan)
            pw.odtworz_kontekst(k, kat, znak)
            k.dane["pomin_kontrole"] = self.stan.pominiete_kontrole(tab, wiersz)
            try:
                start_kroku, odrzut = pw.zastosuj_przed_wznowieniem(k, kat, znak, kroki_ok)
            except kb.Zatrzymanie as e:
                if wstrzymany := str(znak.get("wstrzymany_krok") or ""):
                    self.stan.zapisz_krok(
                        tab, wiersz,
                        {"bieg": bieg, "krok": wstrzymany, "poczatek": st.teraz(), "czas_s": 0.0, "wynik": "stop", "powod": e.powod},
                    )
                k.pytania.zapisz()
                pw.wyczysc_wstrzymanie(kat, kroki_ok, k)
                self._zakoncz(tab, wiersz, st.ZATRZYMANA, f"{e.powod}: {e.cytat}".rstrip(": "))
                return st.ZATRZYMANA
            if odrzut:
                pw.wyczysc_wstrzymanie(kat, kroki_ok, k)
                self._zakoncz(tab, wiersz, st.ODRZUCONA, odrzut)
                return st.ODRZUCONA
            kroki_zw, kroki_cv = pw.kroki_do_wykonania(KROKI_ZWIADU, KROKI_CV, start_kroku)
            if not po_migracji:
                self._zakoncz(tab, wiersz, st.ZWIAD if kroki_zw else st.CV_W_TOKU, f"wznowienie: {start_kroku}")
        else:
            bieg, kroki_ok = st.teraz(), []
            kroki_zw, kroki_cv = list(KROKI_ZWIADU), list(KROKI_CV)
            if not po_migracji:
                self._zakoncz(tab, wiersz, st.ZWIAD, f"potok: start {bieg}")
            kat = teczka.zaloz(wyniki_kat, oferta, bieg, self.dzis)
            k = kb.Kontekst(self.kon, self.magazyn, self.narzedzia, kat, teczka.Pytania(kat), oferta, brama=self.brama, stan=self.stan)
        k.dane["kandydat"] = wczytaj_kandydata(self.kon)
        k.dane["pomin_kontrole"] = self.stan.pominiete_kontrole(tab, wiersz)
        if not k.dane.get("wlasny_kanal_url") and (wlasny_url := self.stan.wlasny_kanal_url(tab, wiersz)):
            k.dane["wlasny_kanal_url"] = wlasny_url
        try:
            for nazwa, funkcja in kroki_zw:
                self._krok(k, bieg, nazwa, funkcja)
                kroki_ok.append(nazwa)
            if kroki_zw and not po_migracji:
                self._zakoncz(tab, wiersz, st.CV_W_TOKU, f"teczka: {kat.name}")
            for nazwa, funkcja in kroki_cv:
                k.pytania.zapisz()
                self._krok(k, bieg, nazwa, funkcja)
                kroki_ok.append(nazwa)
        except roz.OczekujeNaDecyzje as e:
            k.pytania.zapisz()
            pw.zapisz_wstrzymanie(kat, kroki_ok, e.krok, k)
            self._zakoncz(tab, wiersz, st.DECYZJA, e.powod)
            return st.DECYZJA
        except kb.Zatrzymanie as e:
            k.pytania.zapisz()
            if k.krok and pw.czy_blad_techniczny(e.powod):
                pw.zapisz_wstrzymanie(kat, kroki_ok, k.krok, k)
            elif k.krok == "kanal" or kpo.kontrola_do_pominiecia(e.powod):  # decyzja: stan biegu zostaje dla „Pisz mimo to” od następnego kroku
                pw.zapisz_wstrzymanie(kat, kroki_ok, "", k)
            elif wzn:
                pw.wyczysc_wstrzymanie(kat, kroki_ok, k)
            self._zakoncz(tab, wiersz, st.ZATRZYMANA, f"{e.powod}: {e.cytat}".rstrip(": "))
            return st.ZATRZYMANA
        except kb.RolaWygasla as e:
            k.pytania.zapisz()
            return self._wygasla(tab, wiersz, e.cytat)
        except Exception as e:  # noqa: BLE001 — każdy błąd kończy ofertę stanem z powodem, nie przerwanym biegiem
            k.pytania.zapisz()
            if k.krok:
                pw.zapisz_wstrzymanie(kat, kroki_ok, k.krok, k)
            wynik, powod = _wynik_bledu(e)
            limit = limit_konta.czy_odmowa(e, self.kon["modele"]["dostawca"])  # do terminu limitu oferta czeka
            if limit or logowanie_chatgpt.odmowa(self.kon["modele"]["dostawca"], e):
                powod_czekania = limit_konta.POWOD if limit else migracja_logowania.POWOD
                if self.stan.stan_wiersza(tab, wiersz) == st.CV_W_TOKU:
                    self.stan.oznacz_powod(tab, wiersz, powod_czekania)
                else:
                    self._zakoncz(tab, wiersz, st.CV_W_TOKU, powod_czekania)
                slad_etapy.stop(powod_czekania)
                self.log(powod_czekania if limit else logowanie_chatgpt.BLOKADA)
                return "czeka"
            self.log(f"[potok] {tab}/{wiersz}: {powod}")
            krok = self.stan.kroki_oferty(tab, wiersz)[-1]["krok"] if self.stan.kroki_oferty(tab, wiersz) else "?"
            self._zakoncz(tab, wiersz, st.ZATRZYMANA, f"krok {krok}: {powod}")
            return st.ZATRZYMANA
        pw.wyczysc_wstrzymanie(kat, kroki_ok, k)
        k.pytania.zapisz(f"{oferta['firma']}, {oferta['tytul']}")
        if k.pytania.blokuje():
            n = sum(p["rodzaj"] == "blokuje" for p in k.pytania.lista)
            self._zakoncz(tab, wiersz, st.CZEKA, f"czeka na odpowiedzi: {n} (pytania.md), teczka: {kat.name}")
            return st.CZEKA
        brak_linku = k.dane.get("brak_linku_wysylki")
        powod_cv = (
            f"brak linku do wysyłki: {brak_linku['powod']} (teczka: {kat.name})"
            if brak_linku
            else f"teczka: {kat.name}"
        )
        self._zakoncz(tab, wiersz, st.CV_GOTOWE, powod_cv)
        return st.CV_GOTOWE

    def _wygasla(self, tab: int, wiersz: int, cytat: str) -> str:
        """Jedyny odrzut automatu: zapis przez magazyn albo ZATRZYMANA, gdy zapis wyłączony w ustawieniach."""
        if not self.kon["potok"]["auto_odrzut_zapis"]:
            self._zakoncz(tab, wiersz, st.ZATRZYMANA, f"rola wygasła (zapis do Baserow wyłączony): {cytat}")
            return st.ZATRZYMANA
        status = f"ODRZUCONE {self.dzis.isoformat()} (auto: rola wygasła — {' '.join(cytat.split())[:150]})"
        try:
            self.magazyn.ustaw_status(tab, wiersz, status, ZRODLO)
        except (OdmowaZapisu, BladMagazynu, OSError) as e:
            self._zakoncz(tab, wiersz, st.ZATRZYMANA, f"rola wygasła, zapis odrzutu nieudany ({e}): {cytat}")
            return st.ZATRZYMANA
        self._zakoncz(tab, wiersz, st.ODRZUCONA, f"auto: rola wygasła — {cytat}")
        return st.ODRZUCONA

    def sprzatnij(self) -> list:
        """Oferty w ZWIAD albo CV_W_TOKU bez trwającego biegu (proces padł): ZATRZYMANA z krokiem."""
        wynik = []
        osierocone = sk.osierocone(self.stan)
        for stan in (st.ZWIAD, st.CV_W_TOKU):
            for a in self.stan.aplikacje(stan):
                if pw.oczekuje_na_wznowienie(a):
                    continue
                kroki = self.stan.kroki_oferty(a["tab"], a["wiersz"])
                krok = osierocone.get((a["tab"], a["wiersz"])) or (kroki[-1]["krok"] if kroki else "start")
                self._zakoncz(
                    a["tab"],
                    a["wiersz"],
                    st.ZATRZYMANA,
                    f"bieg przerwany na kroku {krok}",
                )
                wynik.append((a["tab"], a["wiersz"]))
        return wynik

    def uruchom(self, tylko: tuple | None = None, tylko_zrodla=None) -> list:
        wynik = []
        for tab, wiersz in pw.kolejka_potoku(self.stan, tylko, tylko_zrodla):
            s = self.przetworz(tab, wiersz)
            wynik.append((tab, wiersz, s))
            if s == "czeka":
                break
        return wynik

def blokada(stan_db: str):
    """Plik blokady obok stan.db; None, gdy inny bieg potoku już trwa."""
    return zamek.zajmij(Path(stan_db).expanduser().parent / "potok.lock")
