"""Jedno polecenie całego cyklu: czujka, odsiew świeżych ofert, ponowna ocena pytań o tryb, odczyt wymogów, liczenie dopasowania, wybór kolejki, potok CV, odświeżenie strony przeglądu.

    python3 -m automat.cykl --config config/automat.toml [--na-sucho] [--portal himalayas]

Każdy krok to osobny proces (`python -m czujka.uruchom` itd.), więc cykl nie kopiuje ich logiki, a błąd
jednego nie psuje stanu drugiego. Wynik i czas każdego kroku trafiają do `biegi-cyklu.jsonl` obok stan.db.
Te same wiersze i liczby każdego portalu z czujki (`--portale-json`) idą do tabel `cykle` i `portale_biegi` w stan.db (`dziennik.py`). Odsiew dostaje oferty bez triażu pobrane w oknie `[progi] okno_nowych_h` z odsiew.toml (domyślnie 24 h), więc
oferty z cyklu, w którym coś padło, wracają w następnym. Krok zależny od kroku, który padł, jest pomijany (czujka → odsiew → pytania o tryb → wymogi → ocena → wybór → potok).
W cyklu równoległym wybór i pisanie CV ruszają już w trakcie ocen (`cykl_wybor.py`), a kroki wybór i potok domykają resztę.
`--na-sucho`: czujka i wybór idą w trybie na sucho (nic nie zapisują), odsiew i potok (płatny model) tylko
wypisują, co by zrobiły, strona trafia do pliku tymczasowego. Jeden cykl naraz (blokada `cykl.lock`).
Kody wyjścia: 0 cykl bez błędu kroku, 1 któryś krok padł, 2 błąd konfiguracji, 4 inny cykl już trwa.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

from automat import agent_zdarzenia, blokada, cykl_audyt_formatu, cykl_kanal, cykl_linkedin, cykl_ocena, cykl_wymogi, dane, harmonogram, konfiguracja, limit_konta, limit_pobierania, logowanie_chatgpt
from automat import dziennik as dziennik_db
from automat.magazyn import BladMagazynu
from automat.przelicz_pytania_trybu import krok_cyklu as pytania_trybu
from automat.pula_cyklu import pula_do_triazu, pula_ponowien, pula_pustego_triazu, sa_dawniej_uciete_opisy
from odsiew import model_krok_stan, okno

KORZEN = Path(__file__).resolve().parents[1]
KOD_BLOKADY = 4
KROKI = ("czujka", "odsiew", "pytania_trybu", "kanal", "wymogi", "ocena", "wybor", "potok", "audyt_formatu", "strona")
ZALEZNOSCI = {
    "odsiew": "czujka", "pytania_trybu": "odsiew", "kanal": "odsiew",
    "wymogi": "pytania_trybu", "ocena": "wymogi", "wybor": "ocena", "potok": "wybor",
}
DODATKOWE_ZALEZNOSCI = {"wybor": ("kanal",)}
KODY_OSTRZEZENIA = {"czujka": {2, 3}, "kanal": {3}}  # portal zablokowany/wstrzymany albo kanał z ofertami do ponowienia
BLOKUJACE = {"blad", "zalezny"}  # statusy, po których kroki zależne się nie uruchamiają


def podproces(argumenty: list) -> int:
    """Uruchamia `python -m …` w katalogu repozytorium; wyjście idzie wprost na ekran. Zwraca kod wyjścia."""
    return subprocess.run(
        [sys.executable, "-m", *argumenty], cwd=str(KORZEN), check=False
    ).returncode


_PODPROCES_DOMYSLNY = podproces


def teraz() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


class Cykl:
    """Jeden bieg: kroki po kolei, zapis do dziennika, kod wyjścia."""

    def __init__(self, a, kon, dziennik: Path):
        self.a, self.kon, self.dziennik = a, kon, dziennik
        self.id = teraz()
        self.statusy: dict = {}
        self.nowych_czujka = 0
        self.ponowione_w_odsiewie: dict = {}
        self.tmp = Path()
        self.w_trakcie = None  # wybór i pisanie CV obok ocen (tylko cykl równoległy)
        baza = Path(a.config).expanduser().parent
        sc = kon.dane.get("sciezki", {})
        self.czujka_toml = Path(a.czujka or sc.get("czujka") or baza / "czujka.toml").expanduser()
        self.odsiew_toml = Path(a.odsiew or sc.get("odsiew") or baza / "odsiew.toml").expanduser()
        self.baza = dziennik_db.Zapis(kon["sciezki.stan_db"], self.odsiew_toml, self.id)

    def zapisz(
        self, krok: str, status: str, kod, czas_s: float, uwagi: str = "",
        *, czas_pracy_s: float | None = None, czas_czekania_s: float | None = None,
    ) -> None:
        """Wiersz kroku na ekran i (poza próbą na sucho) do jsonl."""
        print(f"[{time.strftime('%H:%M:%S')}] {krok:8} {status:10} kod={kod} {czas_s:.1f} s {uwagi}".rstrip(), flush=True)
        if self.a.na_sucho:
            return
        praca = czas_s if czas_pracy_s is None else czas_pracy_s
        czekanie = 0.0 if czas_czekania_s is None else czas_czekania_s
        wiersz = {
            "cykl": self.id, "czas": teraz(), "krok": krok, "status": status, "kod": kod,
            "czas_s": round(czas_s, 1), "czas_pracy_s": round(praca, 1), "czas_czekania_s": round(czekanie, 1),
            "uwagi": uwagi,
        }
        self.dziennik.parent.mkdir(parents=True, exist_ok=True)
        with open(self.dziennik, "a", encoding="utf-8") as f:
            f.write(json.dumps(wiersz, ensure_ascii=False) + "\n")
        self.baza.krok(wiersz)

    def krok(self, nazwa: str, praca) -> None:
        """Uruchamia krok (chyba że kończy się zależność); `praca()` zwraca (status, kod, uwagi) albo rzuca wyjątek."""
        deps = ([ZALEZNOSCI[nazwa]] if nazwa in ZALEZNOSCI else []) + list(DODATKOWE_ZALEZNOSCI.get(nazwa, ()))
        for dep in deps:
            if self.statusy.get(dep) in BLOKUJACE:
                self.statusy[nazwa] = "zalezny"
                return self.zapisz(nazwa, "zalezny", "-", 0.0, f"pominięty: krok {dep} padł")
        start = time.monotonic()
        try:
            status, kod, uwagi = praca()
        except (BladMagazynu, sqlite3.Error, OSError, ValueError, SystemExit) as e:
            status, kod, uwagi = "blad", "-", str(e) if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}"
        self.statusy[nazwa] = status
        self.zapisz(nazwa, status, kod, time.monotonic() - start, uwagi)

    def wynik_kodu(self, nazwa: str, kod: int) -> tuple:
        status = "ok" if kod == 0 else ("ostrzezenie" if kod in KODY_OSTRZEZENIA.get(nazwa, ()) else "blad")
        return status, kod, ""

    def czujka(self) -> tuple:
        wynik, portale = self.tmp / "czujka.json", self.tmp / "portale.json"
        limit_li, limit_cal = limit_pobierania.limity_harmonogramu(self.kon.dane.get("harmonogram"), harmonogram.teraz())
        arg = [
            "czujka.uruchom", "--config", str(self.czujka_toml),
            "--wynik-json", str(wynik), "--portale-json", str(portale),
            "--limit-linkedin-s", limit_pobierania.formatuj_sekundy_arg(limit_li),
            "--limit-calosci-s", limit_pobierania.formatuj_sekundy_arg(limit_cal),
        ] + ["--na-sucho"] * self.a.na_sucho + [x for p in self.a.portal for x in ("--portal", p)]
        kod = podproces(arg)
        if wynik.is_file():
            self.nowych_czujka = len(json.loads(wynik.read_text(encoding="utf-8")))
        wpisy = dziennik_db.wczytaj_portale(portale)
        if wpisy and not self.a.na_sucho:
            self.baza.portale(teraz(), wpisy)
        return self.wynik_kodu("czujka", kod)[0], kod, cykl_linkedin.po_czujce(self.tmp, wpisy, self.nowych_czujka)

    def okno_godzin(self) -> int:
        """Okno „nowych” w godzinach z `[progi] okno_nowych_h` w odsiew.toml (domyślnie 24); ten sam odczyt co w odsiewie."""
        with open(self.odsiew_toml, "rb") as f:
            return okno.okno_godzin(tomllib.load(f).get("progi") or {})

    def odsiew(self) -> tuple:
        if self.a.na_sucho:
            return ("na_sucho", "-", f"wywołałby odsiew dla ofert z okna nowych (czujka zgłosiła {self.nowych_czujka}); model płatny, pomijam")
        if logowanie_chatgpt.wylogowany(logowanie_chatgpt.dostawca_na_biezaco(self.kon)):
            if not sa_dawniej_uciete_opisy(self.kon):
                return "pominiety", "-", logowanie_chatgpt.BLOKADA
            kod = self.triaz({}, tylko_opisy=True)
            return self.wynik_kodu("odsiew", kod)[:2] + (cykl_linkedin.z_miarami(self.tmp, f"dociąganie opisów. {logowanie_chatgpt.BLOKADA}"),)
        godziny = self.okno_godzin()
        nowe = pula_do_triazu(self.kon, godziny)
        okno_dni = self.kon.dane.get("okno_dni", 7)
        ponow = pula_ponowien(self.kon, okno_dni, self.kon.dane.get("limit_ponowien_triazu", konfiguracja.DOMYSLNE["limit_ponowien_triazu"]))
        puste = pula_pustego_triazu(self.kon, okno_dni, godziny)
        tabele = set(nowe) | set(ponow) | set(puste)
        wrocily = {t: (ponow.get(t, set()) | puste.get(t, set())) - nowe.get(t, set()) for t in tabele}
        pula = {t: nowe.get(t, set()) | wrocily.get(t, set()) for t in tabele}
        self.ponowione_w_odsiewie = wrocily
        ile_nowych, ile_wrocilo = sum(len(v) for v in nowe.values()), sum(len(v) for v in wrocily.values())
        ile = ile_nowych + ile_wrocilo
        if not ile and not sa_dawniej_uciete_opisy(self.kon):
            return "pominiety", "-", "brak ofert bez triażu w oknie nowych"
        kat = Path(self.kon["sciezki.stan_db"]).expanduser().parent
        model_krok_stan.wyczysc_stan_panelu(kat)
        kod = self.triaz(pula if ile else {}, tylko_opisy=not ile)
        status = self.wynik_kodu("odsiew", kod)[0]
        uwagi = f"wierszy do triażu: {ile} (nowych: {ile_nowych}, wróciły: {ile_wrocilo})" if ile else "dociąganie opisów"
        stan_kroku = model_krok_stan.odczytaj_stan_panelu(kat) if status == "blad" else None
        if stan_kroku and stan_kroku.get("blad"):
            uwagi = f"{uwagi}; {stan_kroku['blad']}"
        return status, kod, cykl_linkedin.z_miarami(self.tmp, uwagi)

    def triaz(self, pula, *, scisle=False, tylko_opisy=False) -> int:
        plik = self.tmp / "tylko-id.json"
        plik.write_text(json.dumps({str(t): sorted(v) for t, v in pula.items()}), encoding="utf-8")
        return podproces([
            "odsiew.uruchom", "--config", str(self.odsiew_toml.absolute()),
            "--config-automatu", str(Path(self.a.config).expanduser().absolute()),
            "--tylko-id", str(plik), "--budzet-trybu", str(self.tmp / "budzet-trybu"),
            "--linkedin-json", str(cykl_linkedin.plik(self.tmp)), "--czujka", str(self.czujka_toml.absolute()),
        ] + (["--scisle-id"] if scisle else []) + (["--tylko-opisy"] if tylko_opisy else []))

    def automat(self, polecenie: str, nazwa: str, na_sucho_ok: bool) -> tuple:
        """Polecenie `automat.uruchom <polecenie>`; gdy nie ma trybu na sucho, próba tylko wypisuje."""
        if polecenie == "potok":
            try:
                dane.sprawdz(self.kon["sciezki"], self.kon["sciezki.repo"])
            except konfiguracja.BladKonfiguracji as e:
                return "blad", 2, str(e)
        if self.a.na_sucho and not na_sucho_ok:
            return ("na_sucho", "-", f"wywołałby `automat.uruchom {polecenie}` (potok pisze CV modelem); pomijam")
        arg = ["automat.uruchom", polecenie, "--config", str(self.a.config)] + ["--na-sucho"] * self.a.na_sucho
        if polecenie == "wybierz" and self.w_trakcie:
            arg += self.w_trakcie.argumenty_wyboru()
        kod = podproces(arg)
        return self.wynik_kodu(nazwa, kod)[0], kod, ""

    def potok(self) -> tuple:
        """Reszta kolejki po ocenach; CV zaczęte w trakcie cyklu najpierw się kończy."""
        ile = self.w_trakcie.dokoncz() if self.w_trakcie else 0
        status, kod, uwagi = self.automat("potok", "potok", False)
        return status, kod, "; ".join(filter(None, (uwagi, f"CV w trakcie ocen: {ile}" if ile else "")))

    def uruchom(self) -> int:
        print(f"CYKL {self.id}" + (" (na sucho)" if self.a.na_sucho else ""), flush=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="cykl-"))
        t0 = time.monotonic()
        if not self.a.na_sucho:
            self.baza.wyczysc()
        try:
            po_kolei = bool(getattr(self.a, "po_kolei", False)) or (podproces is not _PODPROCES_DOMYSLNY)
            if not po_kolei:
                from automat import cykl_rownolegly  # noqa: PLC0415

                cykl_rownolegly.uruchom(self, ustawienia=getattr(self, "_ustawienia_biegu", None))
            else:
                self.krok("czujka", self.czujka)
                if not self.a.na_sucho and not self.a.portal and self.statusy.get("czujka") in ("ok", "ostrzezenie"):
                    self.baza.ostatni_start(self.id)
                self.krok("odsiew", self.odsiew)
                self.krok("pytania_trybu", lambda: pytania_trybu(self, podproces))
                self.krok("kanal", lambda: cykl_kanal.krok_cyklu(self, podproces))
                self.krok("wymogi", lambda: cykl_wymogi.krok_cyklu(self, podproces))
                self.krok("ocena", lambda: cykl_ocena.krok_cyklu(self, podproces))
            self.krok("wybor", lambda: self.automat("wybierz", "wybor", True))
            self.krok("potok", self.potok)
            self.krok("audyt_formatu", lambda: cykl_audyt_formatu.krok_cyklu(self))
            self.krok("strona", lambda: self.automat("strona", "strona", True))
        finally:
            if self.w_trakcie:
                self.w_trakcie.dokoncz()  # gdy krok potok był pominięty po błędzie
            shutil.rmtree(self.tmp, ignore_errors=True)
        kod = 1 if any(s == "blad" for s in self.statusy.values()) else 0
        self.zapisz("koniec", "ok" if kod == 0 else "blad", kod, time.monotonic() - t0)
        self.baza.zamknij()
        if not self.a.na_sucho:
            domyslny_kto = "recznie" if (self.a.wymus or self.a.portal) else "harmonogram"
            agent_zdarzenia.emituj_cykl_koniec(
                self.kon["sciezki.stan_db"],
                bieg_id=os.environ.get("CV_MATCH_BIEG_ID") or self.id,
                cykl_id=self.id,
                kto=os.environ.get("CV_MATCH_CYKL_KTO") or domyslny_kto,
                kod=kod,
                nowe_oferty=self.nowych_czujka,
            )
        return kod


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help=f"automat.toml (albo zmienna {konfiguracja.ZMIENNA}); czujka.toml i odsiew.toml domyślnie obok")
    ap.add_argument("--na-sucho", action="store_true", help="nic nie zapisuj, nie wołaj płatnych modeli")
    ap.add_argument("--czujka", help="czujka.toml (domyślnie obok automat.toml albo [sciezki] czujka)")
    ap.add_argument("--odsiew", help="odsiew.toml (domyślnie obok automat.toml albo [sciezki] odsiew)")
    ap.add_argument("--portal", action="append", default=[], help="czujka tylko dla tego portalu (można powtórzyć)")
    ap.add_argument("--wymus", action="store_true", help="uruchom cykl od razu, bez sprawdzania harmonogramu")
    ap.add_argument("--po-kolei", action="store_true", help="uruchom kroki po kolei zamiast równolegle")
    a = ap.parse_args(argv)
    try:
        a.config = konfiguracja.sciezka_pliku(a.config)
        kon = konfiguracja.wczytaj(str(a.config))
    except konfiguracja.BladKonfiguracji as e:
        print(f"BŁĄD KONFIGURACJI: {e}", file=sys.stderr)
        return 2
    planowy = not (a.na_sucho or a.wymus or a.portal)
    stan_db = kon["sciezki.stan_db"]
    limit_konta.ustaw_baze(stan_db)  # termin limitu konta modelu widzą też podprocesy cyklu
    sekcja = kon.dane.get("harmonogram")
    if planowy and not harmonogram.czy_szukac(sekcja, harmonogram.odczytaj_ostatni_start(stan_db)):
        return 0
    katalog = Path(kon["sciezki.stan_db"]).expanduser().parent
    zamek = blokada.zajmij(katalog / "cykl.lock")
    if zamek is None:
        print("cykl: inny cykl już trwa (cykl.lock), kończę bez pracy", file=sys.stderr)
        return KOD_BLOKADY
    try:
        # Inny cykl mógł zakończyć się między pierwszym odczytem stanu a zajęciem blokady.
        if planowy and not harmonogram.czy_szukac(sekcja, harmonogram.odczytaj_ostatni_start(stan_db)):
            return 0
        cykl = Cykl(a, kon, katalog / "biegi-cyklu.jsonl")
        for nazwa, plik in (("czujka", cykl.czujka_toml), ("odsiew", cykl.odsiew_toml)):
            if not plik.is_file():
                print(
                    f"BŁĄD KONFIGURACJI: brak pliku {nazwa}.toml: {plik}",
                    file=sys.stderr,
                )
                return 2
        katalog.mkdir(parents=True, exist_ok=True)
        blokada.opisz(zamek, "" if a.na_sucho else cykl.id)  # panel po tym widzi, że cykl trwa; na sucho nic nie zapisuje
        return cykl.uruchom()
    finally:
        blokada.opisz(zamek, "")
        zamek.close()


if __name__ == "__main__":
    sys.exit(main())
