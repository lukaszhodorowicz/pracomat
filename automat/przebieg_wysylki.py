"""Jedna wysyłka na Macu (faza 3): teczka i sha, okno przeglądarki, firma i tytuł, agent, kontrola końcowa, dowód.

Tryby: `proba` wypełnia i staje przed wysyłką; `reczna` wypełnia i czeka, aż właściciel kliknie wysyłkę
w Safari; `wyslij` klika sam po kontroli końcowej (tylko system zaliczony). Agent nie ma jak kliknąć
wysyłki: robi to `tryby_wysylki.kliknij_wysylke` po znaczniku „klikam”. Wynik: (stan, powód, wynik.json).
Na pracuj.pl (`cv_z_konta`) przed agentem kod ustawia CV z teczki jako domyślne na koncie (`pracuj_konto`);
ogłoszenie z formularzem pracodawcy idzie pod jego adres bez podmiany CV albo staje (`wysylka_pracuj`).
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from automat import slad_etapy
from automat import agent_wysylki as ag
from automat import dowod
from automat import kontrola_formularza as kf
from automat import kontrola_koncowa as kk
from automat import poczta_wysylka as pw
from automat import pracuj_aplikacja as pa
from automat import pracuj_konto as pk
from automat import odmowa_portalu as op
from automat import przegladarka
from automat import safari_js as sj
from automat import sesja_portalu, sesje_portali
from automat import stan as st
from automat import tryby_wysylki as tw
from automat import wysylka_pracuj
from automat import zywotnosc_ogloszenia as zo
from automat.agent_wysylki import Stop
from automat.klient_serwera import BladSerwera
from automat.konfiguracja import system_dla_adresu
from automat.przegladarka import BladPrzegladarki

MAKS_NAZWY_PRACUJ = pa.MAKS_NAZWY_PLIKU  # pracuj.pl odrzuca dłuższe nazwy plików


def pliki_teczki(teczka: Path) -> tuple:
    """(do_wysylki, pliki): pliki z do-wysylki.json z rolą i rozmiarem; sha256 niezgodne to Stop."""
    d = json.loads((teczka / "do-wysylki.json").read_text(encoding="utf-8"))
    pliki = {}
    for rola in ("cv", "list"):
        nazwa = d.get(rola)
        if not nazwa:
            continue
        p = teczka / nazwa
        if not p.is_file():
            raise Stop(f"brak pliku {nazwa} w teczce")
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        if sha != (d.get("sha256") or {}).get(nazwa):
            raise Stop(f"sha256 pliku {nazwa} różni się od do-wysylki.json")
        pliki[nazwa] = {
            "rola": rola,
            "sciezka": str(p),
            "rozmiar": p.stat().st_size,
            "sha256": sha,
        }
    return d, pliki


class Przebieg:
    """Wysyłka jednego zadania; safari, brama, klient (serwer) i uśpienie są wstrzykiwane."""

    def __init__(
        self, kon, zadanie, teczka, safari, brama, klient, kandydat, spij=time.sleep,
        dziennik_mac: str = "", zdjete: zo.OgloszenieZdjete | None = None,
    ):
        self.kon, self.z, self.teczka = kon, zadanie, Path(teczka)
        self.safari, self.brama, self.klient = safari, brama, klient
        self.kandydat, self.spij, self.dziennik_mac = kandydat, spij, dziennik_mac
        self.zdjete = zdjete  # ogłoszenie, które sprawdzenie przed przeglądarką uznało za zdjęte (wtedy safari to None)
        self.wynik = dowod.szkielet(zadanie, "")
        self.wynik["zrzuty"] = {}  # nazwy plików PNG w katalogu dowodu: przed (tuż przed wysyłką) i po (koniec biegu)
        self.kat = None
        self.teksty = {"przed": "", "po": "", "html": ""}

    def zrzuc(self, nazwa: str) -> bool:
        """Zrzut ekranu do `<katalog dowodu>/<nazwa>.png`; nigdy nie przerywa biegu, nazwa pliku trafia do `zrzuty`."""
        plik = self.kat / f"{nazwa}.png"
        try:
            ok = przegladarka.zrzut(self.safari, str(plik))
        except (BladPrzegladarki, OSError):
            ok = False
        if ok:
            self.wynik["zrzuty"][nazwa.removeprefix("zrzut-")] = plik.name
            self.wynik["pliki_dowodu"].append(plik.name)
        return ok

    def _tekst(self) -> str:
        return self.safari.js(sj.TEKST).get("tekst", "")

    def _czekaj_na_strone(self, sekund: int = 20) -> None:
        for _ in range(sekund):
            self.spij(1)
            try:
                if not self.safari.czy_laduje():
                    return
            except BladPrzegladarki:
                continue

    @slad_etapy.wysylka
    def uruchom(self) -> tuple:
        """(stan, powód, wynik). Stop i błędy przeglądarki kończą się zatrzymaniem z dowodem."""
        kat = self.kat = dowod.katalog(self.teczka, self.z["tryb"])
        try:
            stan, powod = self._przebieg(kat)
        except zo.OgloszenieZdjete as e:  # nic nie wysłano; serwer zamieni wynik na odrzut „rola wygasła”
            stan, powod = self._zdjete(e, kat)
        except (Stop, BladPrzegladarki, BladSerwera) as e:  # BladSerwera: „klikam” nie doszło, kliku nie było
            stan, powod = st.ZATRZYMANA, str(e)
            self.wynik["zatrzymanie"] = {
                "powod": powod,
                "szczegol": type(e).__name__,
            }
        if self.wynik["kliknieto_wyslij"] and stan in (st.ZATRZYMANA, st.PROBA):
            stan, powod = st.WYSLANA_NIEPOTW, f"po kliknięciu wysyłki: {powod}"
        if self.safari is not None and self.safari.okno:
            try:
                self.teksty["html"] = self.safari.js(sj.HTML).get("html", "")
            except BladPrzegladarki:
                pass
            self.zrzuc("zrzut-po")  # także po błędzie i zatrzymaniu; bez zrzutu dowód tekstowy wystarcza
        dowod.zapisz(
            kat,
            self.wynik,
            self.teksty["przed"],
            self.teksty["po"],
            self.teksty["html"],
        )
        return stan, powod, self.wynik

    def _zdjete(self, e: zo.OgloszenieZdjete, kat: Path) -> tuple:
        """Wynik „ogłoszenie zdjęte”: dowód w `zywotnosc.json` i w wynik.json, stan ZATRZYMANA z powodem dla serwera."""
        dowod_zdjetego = e.dowod()
        (kat / "zywotnosc.json").write_text(
            json.dumps(dowod_zdjetego, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        self.wynik["pliki_dowodu"].append("zywotnosc.json")
        self.wynik["ogloszenie_zdjete"] = dowod_zdjetego
        powod = str(e)
        self.wynik["zatrzymanie"] = {"powod": powod, "szczegol": type(e).__name__}
        return st.ZATRZYMANA, powod

    def ustaw_tryb(self, tryb: str) -> None:
        """Tryb dalszej części biegu (po przejściu do innego systemu) w zadaniu i w dowodzie."""
        self.z = {**self.z, "tryb": tryb}
        self.wynik["tryb"] = tryb

    def _system(self, adres: str):
        s = system_dla_adresu(self.kon.systemy, adres)
        if s is None:
            raise Stop(f"Brak ustawień wysyłki dla tej strony: {adres}")
        if s.wymaga_czlowieka:
            raise Stop(
                f"system {s.nazwa}: formularz poza zasięgiem agenta, dokończ wysyłkę"
            )
        self.wynik["system"] = s.nazwa
        return s

    def _przebieg(self, kat: Path) -> tuple:
        info = json.loads((self.teczka / "_automat.json").read_text(encoding="utf-8"))
        d, pliki = pliki_teczki(self.teczka)
        if self.zdjete is not None:  # sprawdzenie przed startem przeglądarki już wykryło zdjęte ogłoszenie
            raise self.zdjete
        s = self._system(d.get("kanal_url") or "")
        if s.nazwa == "mail":
            return pw.wyslij(self, d, pliki, kat)
        if pa.czy_system_pracuj(s.nazwa) and any(pa.nazwa_za_dluga(n) for n in pliki):
            raise Stop("pracuj.pl: nazwa pliku dłuższa niż 50 znaków")
        if s.adres_sprawdzenia_sesji:
            self._sprawdz_sesje(s)
            self.safari.idz(d["kanal_url"])
        else:
            self.safari.otworz(d["kanal_url"])
        self._czekaj_na_strone()
        self.wynik["adres_start"] = self.safari.adres()
        self.teksty["przed"] = tekst = self._tekst()
        odmowa = op.powod(self.safari.js(sj.SPIS).get("tytul", ""), tekst)  # portal oddał stronę odmowy zamiast ogłoszenia
        if odmowa:
            raise Stop(odmowa)
        zdjete = zo.zdjete_w_tekscie(tekst, self.wynik["adres_start"])  # te same znaczniki co bramka 0.6, przed agentem
        if zdjete:
            raise zdjete
        ok_f, cytat = kf.sprawdz_firme(info.get("firma", ""), tekst)
        ok_t, opis = kf.sprawdz_tytul(info.get("tytul", ""), tekst)
        self.wynik["firma"] = {"zgodna": ok_f, "cytat": cytat}
        self.wynik["tytul"] = {"zgodny": ok_t, "opis": opis}
        if not (ok_f and ok_t):
            raise Stop(
                f"inna firma albo tytuł na stronie: {cytat if not ok_f else opis}"
            )
        s = wysylka_pracuj.formularz_pracodawcy(self, s)  # formularz pracodawcy: bez „Kontynuuj” i bez podmiany CV
        self._podmien_cv(s, pliki, d["kanal_url"])
        tryb = self.z["tryb"]
        bieg = ag.zapisz_bieg(
            kat, self.safari.okno, self.teczka, self.kandydat, tryb, info, s, pliki,
            self.z.get("id"), self.dziennik_mac, przegladarka.polaczenie(self.safari),
        )
        raport, self.wynik["agent"] = ag.uruchom(
            self.kon, self.brama, bieg, self.teczka, tryb, s.nazwa, not s.zaliczony
        )
        stan_biegu = json.loads(bieg.read_text(encoding="utf-8"))
        wyslane = self._po_agencie(s, stan_biegu)
        if wyslane:
            return wyslane
        spis = self.safari.js(sj.SPIS)
        kk.kontrola_koncowa(self, spis, s, pliki, stan_biegu.get("wgrane", []))
        if str(raport.get("status")) != "gotowe":
            raise Stop(f"agent zatrzymał się: {raport.get('powod', '')}")
        twarde = kf.zatrzymanie_strony(spis, self._tekst())
        if twarde and not (twarde.startswith("captcha") and tryb == "reczna"):
            raise Stop(twarde)
        if self.wynik["problemy"]:
            raise Stop("; ".join(self.wynik["problemy"]))
        if tryb == "proba":
            return st.PROBA, f"próba: {len(self.wynik['pola'])} pól, wysyłka nieklikana"
        if tryb == "reczna":
            return tw.czekaj_na_potwierdzenie(self, s)
        return tw.kliknij_wysylke(self, s, spis)

    def _podmien_cv(self, s, pliki: dict, kanal: str) -> None:
        """pracuj.pl (`cv_z_konta`): CV z teczki domyślne na koncie, potem znów ogłoszenie; próba konta nie dotyka."""
        if not s.cv_z_konta or self.z["tryb"] == "proba":
            return
        cv = [(n, p) for n, p in pliki.items() if p["rola"] == "cv"]
        if len(cv) != 1:
            raise Stop("system bierze CV z konta, a do-wysylki.json nie ma jednego CV")
        usuwaj = bool((self.kon.dane.get("pracuj") or {}).get("usuwaj_najstarsze_cv", False))
        konto = self.wynik.setdefault("konto_cv", {})  # dowód rośnie po drodze, także przy zatrzymaniu
        pk.podmien(self.safari, s.adres_konta_cv, *cv[0], usuwaj, self.spij, dowod=konto)
        self.safari.idz(kanal)
        self._czekaj_na_strone()

    def _sprawdz_sesje(self, s) -> None:
        """Otwiera stronę sprawdzenia sesji systemu: ekran logowania albo odmowa portalu to Stop z powodem (bez modelu)."""
        self.safari.otworz(s.adres_sprawdzenia_sesji)
        self._czekaj_na_strone()
        powod = sesja_portalu.powod_sesji(
            self.safari.js(sj.SPIS), self._tekst(), s.nazwa
        )
        sesje_portali.zapisz_gdy_wygasla(self.kon, s.nazwa, powod)
        if powod:
            raise Stop(powod)

    def _po_agencie(self, s, stan_biegu: dict) -> tuple | None:
        """Czy zgłoszenie już poszło: przeskok po pliku, „klikam” przed plikiem albo ekran potwierdzenia."""
        if stan_biegu.get("kliknieto"):
            self.wynik["kliknieto_wyslij"] = True
            try:
                self.klient.klikam(self.z["id"])  # dziennik Maca ma już „klikam” z narzędzia agenta
            except BladSerwera:
                pass
        ok, cytat = tw.po_wysylce(self, s)
        if stan_biegu.get("przeskok") or ok:
            cytat = cytat or f"adres: {stan_biegu.get('przeskok')}"
            self.wynik["potwierdzenie"] = {"znalezione": True, "cytat": cytat}
            return st.WYSLANA, f"zgłoszenie poszło w trakcie wypełniania ({cytat[:80]})"
        if stan_biegu.get("kliknieto"):
            return st.WYSLANA_NIEPOTW, "plik, który sam wysyła, wgrany, ale bez ekranu potwierdzenia"
        return None
