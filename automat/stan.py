"""Stan automatu w SQLite: maszyna stanów aplikacji, dziennik decyzji i zapis ostatniego biegu.
Przejścia i biegi zapisuje w SQLite poza katalogami Syncthinga. Niedozwolone przejście rzuca wyjątek.
"""

from __future__ import annotations

import datetime
import json
import sqlite3
import threading
from pathlib import Path

from automat.zapisy_wlasciciela import odczytaj_wpis
from automat import agent_zdarzenia, kurs_nbp, migracja_kanalu, migracja_logowania, migracja_research, migracja_sprzecznosci, odlozone, stan_proby, straznik_krokow, straznik_przerwanie
from automat.stan_zamek import PolaczeniePodZamkiem, pod_zamkiem

NOWA = "NOWA"
POMINIETA = "POMINIETA_AUTOMAT"
WYBRANA = "WYBRANA"
ZWIAD = "ZWIAD"
CV_W_TOKU = "CV_W_TOKU"
CV_GOTOWE = "CV_GOTOWE"
ZATRZYMANA = "ZATRZYMANA"
CZEKA = "CZEKA_NA_ODPOWIEDZI"
DECYZJA = "DECYZJA"
DO_WYSYLKI = "DO_WYSYLKI"
W_WYSYLCE = "W_WYSYLCE"  # agent na Macu przejął zadanie wysyłki (faza 3)
PROBA = "PROBA_WYPELNIENIA"
WYSLANA = "WYSLANA"
WYSLANA_NIEPOTW = "WYSLANA_NIEPOTWIERDZONA"
ODRZUCONA = "ODRZUCONA"
ZRODLO_PRZELICZENIA_TRYBU = "przelicz-pytania-trybu"
PRZEJSCIA = {
    NOWA: {DECYZJA, POMINIETA, WYBRANA, ODRZUCONA},
    POMINIETA: {DECYZJA, NOWA, WYBRANA, ODRZUCONA},
    WYBRANA: {ZWIAD, CV_W_TOKU, ZATRZYMANA, ODRZUCONA, POMINIETA},  # POMINIETA: dubel; CV_W_TOKU: wznowienie od kroku
    ZWIAD: {CV_W_TOKU, DECYZJA, ZATRZYMANA, ODRZUCONA},
    CV_W_TOKU: {CV_GOTOWE, DECYZJA, ZATRZYMANA, CZEKA, ODRZUCONA},
    CV_GOTOWE: {DECYZJA, DO_WYSYLKI, ODRZUCONA, WYBRANA},  # WYBRANA: „Popraw CV” (wznowienie od kroku cv)
    ZATRZYMANA: {DECYZJA, WYBRANA, CV_W_TOKU, DO_WYSYLKI, ODRZUCONA},
    CZEKA: {DECYZJA, CV_W_TOKU, DO_WYSYLKI, ODRZUCONA, WYBRANA},  # WYBRANA: „napisz CV jeszcze raz” po odpowiedziach na pytania z oferty
    DECYZJA: {WYBRANA, ZWIAD, CV_W_TOKU, ODRZUCONA},
    DO_WYSYLKI: {W_WYSYLCE, PROBA, ZATRZYMANA, ODRZUCONA, CV_GOTOWE},
    W_WYSYLCE: {PROBA, WYSLANA, WYSLANA_NIEPOTW, ZATRZYMANA},
    PROBA: {DO_WYSYLKI, WYSLANA, WYSLANA_NIEPOTW, ZATRZYMANA, ODRZUCONA},
    WYSLANA: set(),
    WYSLANA_NIEPOTW: set(),
    ODRZUCONA: set(),
}

SCHEMAT = """
CREATE TABLE IF NOT EXISTS migracje (nazwa TEXT PRIMARY KEY NOT NULL);
CREATE TABLE IF NOT EXISTS aplikacje (
    tab INTEGER NOT NULL, wiersz INTEGER NOT NULL, stan TEXT NOT NULL,
    zrodlo TEXT NOT NULL DEFAULT '', powod TEXT NOT NULL DEFAULT '',
    firma TEXT NOT NULL DEFAULT '', tytul TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '',
    utworzono TEXT NOT NULL, zmieniono TEXT NOT NULL, PRIMARY KEY (tab, wiersz));
CREATE TABLE IF NOT EXISTS decyzje (
    id INTEGER PRIMARY KEY AUTOINCREMENT, czas TEXT NOT NULL, tab INTEGER, wiersz INTEGER,
    akcja TEXT NOT NULL, z_stanu TEXT NOT NULL DEFAULT '', do_stanu TEXT NOT NULL DEFAULT '',
    powod TEXT NOT NULL DEFAULT '', zrodlo TEXT NOT NULL DEFAULT '', poziom INTEGER,
    uzasadnienie TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS biegi (
    id INTEGER PRIMARY KEY AUTOINCREMENT, czas TEXT NOT NULL, poziom INTEGER,
    wynik TEXT NOT NULL, bledy TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS kroki (
    id INTEGER PRIMARY KEY AUTOINCREMENT, tab INTEGER NOT NULL, wiersz INTEGER NOT NULL,
    bieg TEXT NOT NULL, krok TEXT NOT NULL, model TEXT NOT NULL DEFAULT '',
    wysilek TEXT NOT NULL DEFAULT '', poczatek TEXT NOT NULL, koniec TEXT NOT NULL,
    czas_s REAL NOT NULL DEFAULT 0, we INTEGER NOT NULL DEFAULT 0,
    we_cache_odczyt INTEGER NOT NULL DEFAULT 0, we_cache_zapis INTEGER NOT NULL DEFAULT 0,
    wy INTEGER NOT NULL DEFAULT 0, usd REAL NOT NULL DEFAULT 0,
    wynik TEXT NOT NULL, powod TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS kroki_oferta ON kroki (tab, wiersz);
"""
WYNIKI_KROKU = ("ok", "stop", "blad", "czas", "decyzja")
POLA_UZYCIA = ("we", "we_cache_odczyt", "we_cache_zapis", "wy", "usd")
class PrzejscieZabronione(Exception):
    """Przejście stanu spoza listy dozwolonych."""
def teraz() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")

class Stan:
    """Dostęp do stan.db. Każda zmiana stanu przechodzi przez `przejdz` i zostawia wpis w dzienniku."""

    def __init__(self, sciezka: str | Path, poziom: int = 1, tylko_odczyt: bool = False, *, wyniki: str | Path | None = None, dane: str | Path | None = None):
        """`tylko_odczyt`: istniejący plik otwiera bez zapisu, brak pliku to baza w pamięci (--na-sucho)."""
        self.poziom = poziom
        self.tylko_odczyt = tylko_odczyt
        self.wyniki = Path(wyniki).expanduser() if wyniki else None
        self._zamek = threading.RLock()
        pamiec = str(sciezka) == ":memory:"
        plik = None if pamiec else Path(sciezka).expanduser()
        if tylko_odczyt and plik is not None and plik.is_file():
            surowe = sqlite3.connect(f"file:{plik}?mode=ro", uri=True, check_same_thread=False)
            surowe.row_factory = sqlite3.Row
            self.db = PolaczeniePodZamkiem(surowe, self._zamek)
            return
        if plik is not None and not tylko_odczyt:
            plik.parent.mkdir(parents=True, exist_ok=True)
        surowe = sqlite3.connect(":memory:" if pamiec or tylko_odczyt else str(plik), check_same_thread=False)
        surowe.row_factory = sqlite3.Row
        surowe.executescript(SCHEMAT + odlozone.SCHEMAT + kurs_nbp.SCHEMAT + straznik_krokow.SCHEMAT + stan_proby.SCHEMAT)
        straznik_przerwanie.przygotuj_baze(surowe)
        agent_zdarzenia.przygotuj_baze(surowe)
        if plik is not None and not tylko_odczyt:
            czas_m = teraz()
            for migracja in (migracja_logowania, migracja_research):
                migracja.przywroc(surowe, zatrzymana=ZATRZYMANA, cv_w_toku=CV_W_TOKU, czas=czas_m, poziom=poziom)
            migracja_kanalu.przywroc(surowe, zatrzymana=ZATRZYMANA, cv_w_toku=CV_W_TOKU, czas=czas_m, poziom=poziom, sciezka_stan=plik)
            migracja_sprzecznosci.przywroc(surowe, zatrzymana=ZATRZYMANA, decyzja=DECYZJA, czas=czas_m, poziom=poziom, wyniki=wyniki, dane=dane)
        self.db = PolaczeniePodZamkiem(surowe, self._zamek)

    @pod_zamkiem
    def w_zamku(self, fn):
        """Wykonuje `fn(db)` pod wspólnym zamkiem połączenia (atomowo dla serii zapytań i zapisów)."""
        return fn(self.db)

    @pod_zamkiem
    def wziete_dzis(self, dzis: str, *, pomin=()) -> int:
        """Ile aplikacji dziś ruszyło poza NOWA, POMINIETA i ODRZUCONA (zużyty dzienny limit)."""
        from automat.wybor_trybu import PYTANIE
        wpisy = self.db.execute(
            "SELECT tab, wiersz FROM aplikacje WHERE substr(zmieniono,1,10)=? AND stan NOT IN (?,?,?) AND NOT (stan=? AND powod=?)",
            (dzis, NOWA, POMINIETA, ODRZUCONA, DECYZJA, PYTANIE))
        return sum((r["tab"], r["wiersz"]) not in pomin for r in wpisy)

    @pod_zamkiem
    def stan_wiersza(self, tab: int, wiersz: int) -> str:
        """Bieżący stan aplikacji; brak wpisu to NOWA."""
        r = self.db.execute("SELECT stan FROM aplikacje WHERE tab=? AND wiersz=?", (tab, wiersz)).fetchone()
        return r["stan"] if r else NOWA

    @pod_zamkiem
    def mozna(self, tab: int, wiersz: int, do: str) -> bool:
        """Czy przejście ze stanu bieżącego do `do` jest na liście dozwolonych (bez zapisu)."""
        return do in PRZEJSCIA.get(self.stan_wiersza(tab, wiersz), set())

    @pod_zamkiem
    def stany(self) -> dict:
        """Mapa (tab, wiersz) -> stan dla wszystkich zapisanych aplikacji."""
        return {(r["tab"], r["wiersz"]): r["stan"] for r in self.db.execute("SELECT tab, wiersz, stan FROM aplikacje")}

    @pod_zamkiem
    def przejdz(self, tab: int, wiersz: int, do: str, zrodlo: str, powod: str = "", oferta: dict | None = None, *, uzasadnienie: str = "") -> None:
        """Przenosi aplikację do stanu `do`; spoza listy przejść rzuca PrzejscieZabronione."""
        if do not in PRZEJSCIA:
            raise PrzejscieZabronione(f"nieznany stan: {do}")
        z = self.stan_wiersza(tab, wiersz)
        if z == do and z in (NOWA, POMINIETA):
            self._zapisz(tab, wiersz, do, zrodlo, powod, oferta)  # ponowne wyliczenie powodu przy kolejnym biegu
            return
        powrot_po_ocenie_trybu = z == DECYZJA and do in (NOWA, POMINIETA) and zrodlo == ZRODLO_PRZELICZENIA_TRYBU
        if do not in PRZEJSCIA[z] and not powrot_po_ocenie_trybu:
            raise PrzejscieZabronione(f"{tab}/{wiersz}: przejście {z} -> {do} jest zabronione")
        self._zapisz(tab, wiersz, do, zrodlo, powod, oferta)
        self.dziennik("przejscie", tab, wiersz, z, do, powod, zrodlo, uzasadnienie=uzasadnienie)
        agent_zdarzenia.emituj_stan(self, tab, wiersz, do, powod)

    @pod_zamkiem
    def cofnij_odrzucenie(self, tab: int, wiersz: int, zrodlo: str, *, do_pisania: bool = False) -> tuple[str, str]:
        """„Cofnij” po odrzuceniu: ODRZUCONA wraca do stanu sprzed odrzucenia (`z_stanu`) i zostawia wpis w dzienniku."""
        if self.stan_wiersza(tab, wiersz) != ODRZUCONA:
            raise PrzejscieZabronione(f"{tab}/{wiersz}: oferta nie jest odrzucona")
        wpis = self.ostatnie_przejscie(tab, wiersz, ODRZUCONA)
        if not wpis or wpis["z_stanu"] not in PRZEJSCIA or wpis["z_stanu"] == ODRZUCONA:
            raise PrzejscieZabronione(f"{tab}/{wiersz}: nie wiadomo, jaki stan był przed odrzuceniem")
        przedtem = wpis["z_stanu"]
        poprzedni = self.db.execute(
            "SELECT powod FROM decyzje WHERE tab=? AND wiersz=? AND akcja='przejscie' AND do_stanu=? AND id<? ORDER BY id DESC LIMIT 1",
            (tab, wiersz, przedtem, wpis["id"]),
        ).fetchone()
        nowy = {DO_WYSYLKI: CV_GOTOWE, WYBRANA: ZATRZYMANA, ZWIAD: ZATRZYMANA, CV_W_TOKU: ZATRZYMANA, W_WYSYLCE: ZATRZYMANA}.get(przedtem, przedtem)
        powod = "odrzucenie cofnięte, oferta była w trakcie przetwarzania" if nowy != przedtem else (str(poprzedni["powod"]) if poprzedni else "")
        if do_pisania and nowy == PROBA:
            nowy, powod = ZATRZYMANA, "odrzucenie cofnięte po próbie wypełnienia"
        self._zapisz(tab, wiersz, nowy, zrodlo, powod, None)
        self.dziennik("cofnij-odrzucenie", tab, wiersz, ODRZUCONA, nowy, str(wpis["powod"]), zrodlo)
        return nowy, powod

    def _zapisz(self, tab, wiersz, stan, zrodlo, powod, oferta) -> None:
        t, o = teraz(), oferta or {}
        self.db.execute(
            "INSERT INTO aplikacje (tab, wiersz, stan, zrodlo, powod, firma, tytul, url, utworzono, zmieniono) "
            "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(tab, wiersz) DO UPDATE SET stan=excluded.stan, "
            "zrodlo=excluded.zrodlo, powod=excluded.powod, zmieniono=excluded.zmieniono, "
            "firma=CASE WHEN excluded.firma<>'' THEN excluded.firma ELSE firma END, "
            "tytul=CASE WHEN excluded.tytul<>'' THEN excluded.tytul ELSE tytul END, "
            "url=CASE WHEN excluded.url<>'' THEN excluded.url ELSE url END",
            (tab, wiersz, stan, zrodlo, powod, o.get("firma", ""), o.get("tytul", ""), o.get("url", ""), t, t),
        )
        if stan not in (ZWIAD, CV_W_TOKU, ZATRZYMANA):
            self.db.execute("DELETE FROM straznik_krokow WHERE tab=? AND wiersz=?", (tab, wiersz))
        self.db.commit()

    @pod_zamkiem
    def dziennik(self, akcja, tab=None, wiersz=None, z_stanu="", do_stanu="", powod="", zrodlo="", *, uzasadnienie: str = "") -> None:
        """Dopisuje wpis do dziennika decyzji."""
        self.db.execute(
            "INSERT INTO decyzje (czas, tab, wiersz, akcja, z_stanu, do_stanu, powod, zrodlo, poziom, uzasadnienie) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (teraz(), tab, wiersz, akcja, z_stanu, do_stanu, powod, zrodlo, self.poziom, str(uzasadnienie or "").strip()),
        )
        self.db.commit()

    @pod_zamkiem
    def decyzje_oferty(self, tab: int, wiersz: int) -> list[dict]:
        return [odczytaj_wpis(dict(r)) for r in self.db.execute("SELECT * FROM decyzje WHERE tab=? AND wiersz=? ORDER BY id DESC", (int(tab), int(wiersz)))]

    @pod_zamkiem
    def ostatnie_decyzje(self, limit: int = 50) -> list[dict]:
        return [odczytaj_wpis(dict(r)) for r in self.db.execute("SELECT * FROM decyzje ORDER BY id DESC LIMIT ?", (int(limit),))]

    @pod_zamkiem
    def aplikacje(self, stan: str) -> list:
        """Aplikacje w danym stanie (do sekcji strony), najnowsze zmiany pierwsze."""
        return [odczytaj_wpis(dict(r)) for r in self.db.execute("SELECT * FROM aplikacje WHERE stan=? ORDER BY zmieniono DESC, rowid DESC", (stan,))]

    @pod_zamkiem
    def wszystkie_aplikacje(self) -> list[dict]:
        return [odczytaj_wpis(dict(r)) for r in self.db.execute("SELECT * FROM aplikacje")]

    @pod_zamkiem
    def aplikacja(self, tab: int, wiersz: int) -> dict | None:
        r = self.db.execute("SELECT * FROM aplikacje WHERE tab=? AND wiersz=?", (tab, wiersz)).fetchone()
        return odczytaj_wpis(dict(r)) if r else None

    @pod_zamkiem
    def ostatnie_przejscie(self, tab: int, wiersz: int, do_stanu: str) -> dict | None:
        r = self.db.execute("SELECT * FROM decyzje WHERE tab=? AND wiersz=? AND akcja='przejscie' AND do_stanu=? ORDER BY id DESC LIMIT 1", (tab, wiersz, do_stanu)).fetchone()
        return odczytaj_wpis(dict(r)) if r else None

    @pod_zamkiem
    def pominiete_kontrole(self, tab: int, wiersz: int) -> set[str]:
        return {str(r["powod"]).strip() for r in self.db.execute("SELECT powod FROM decyzje WHERE tab=? AND wiersz=? AND akcja='pomin-kontrole'", (tab, wiersz)) if str(r["powod"]).strip()}

    @pod_zamkiem
    def wlasny_kanal_url(self, tab: int, wiersz: int) -> str:
        r = self.db.execute("SELECT powod FROM decyzje WHERE tab=? AND wiersz=? AND akcja='kanal-url' ORDER BY id DESC LIMIT 1", (tab, wiersz)).fetchone()
        return str(r["powod"]).strip() if r else ""

    @pod_zamkiem
    def decyzje_akcji(self, akcja: str) -> list[dict]:
        """Wszystkie wpisy z tabeli `decyzje` dla podanej akcji."""
        return [odczytaj_wpis(dict(r)) for r in self.db.execute("SELECT * FROM decyzje WHERE akcja=? ORDER BY id", (akcja,))]

    @pod_zamkiem
    def ostatnie_przejscia_miedzy(self, z_stanu: str, do_stanu: str) -> list[dict]:
        """Ostatni wpis przejścia `z_stanu` → `do_stanu` dla każdej oferty."""
        sql = "SELECT tab, wiersz, czas FROM decyzje WHERE id IN (SELECT MAX(id) FROM decyzje WHERE akcja='przejscie' AND z_stanu=? AND do_stanu=? GROUP BY tab, wiersz)"
        return [odczytaj_wpis(dict(r)) for r in self.db.execute(sql, (z_stanu, do_stanu))]

    @pod_zamkiem
    def oznacz_powod(self, tab: int, wiersz: int, powod: str) -> None:
        """Zmienia sam powód bez zmiany stanu i czasu (kolejność kolejki zostaje), bez wpisu w dzienniku."""
        self.db.execute("UPDATE aplikacje SET powod=? WHERE tab=? AND wiersz=?", (powod, tab, wiersz))
        self.db.commit()

    @pod_zamkiem
    def zapisz_krok(self, tab: int, wiersz: int, w: dict, *, zatwierdz: bool = True) -> None:
        """Wiersz tabeli `kroki` z `w`: bieg, krok, poczatek, czas_s, wynik, powod, model, wysilek, uzycie."""
        if w["wynik"] not in WYNIKI_KROKU:
            raise ValueError(f"nieznany wynik kroku: {w['wynik']}")
        u = w.get("uzycie") or {}
        wartosci = [tab, wiersz, w["bieg"], w["krok"], w.get("model", ""), w.get("wysilek", ""), w["poczatek"], teraz(), round(float(w["czas_s"]), 1)]
        wartosci += [int(u.get(k) or 0) for k in POLA_UZYCIA[:4]] + [float(u.get("usd") or 0.0), w["wynik"], w.get("powod", "")]
        self.db.execute(
            "INSERT INTO kroki (tab, wiersz, bieg, krok, model, wysilek, poczatek, koniec, czas_s, "
            "we, we_cache_odczyt, we_cache_zapis, wy, usd, wynik, powod) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            wartosci,
        )
        if zatwierdz:
            self.db.commit()

    @pod_zamkiem
    def kroki_oferty(self, tab: int, wiersz: int) -> list:
        """Kroki potoku jednej oferty w kolejności wykonania."""
        return [odczytaj_wpis(dict(r)) for r in self.db.execute("SELECT * FROM kroki WHERE tab=? AND wiersz=? ORDER BY id", (tab, wiersz))]

    @pod_zamkiem
    def koszt_oferty(self, tab: int, wiersz: int) -> dict:
        """Suma czasu, tokenów i USD wszystkich kroków oferty (do strony)."""
        sql = "SELECT COUNT(*) n, COALESCE(SUM(czas_s),0) czas_s, COALESCE(SUM(usd),0) usd, COALESCE(SUM(we+we_cache_odczyt+we_cache_zapis),0) we, COALESCE(SUM(wy),0) wy FROM kroki WHERE tab=? AND wiersz=?"
        return dict(self.db.execute(sql, (tab, wiersz)).fetchone())

    @pod_zamkiem
    def zapisz_bieg(self, wynik: dict, bledy: str = "") -> None:
        """Zapisuje wynik biegu `wybierz` (JSON) dla strony."""
        self.db.execute("INSERT INTO biegi (czas, poziom, wynik, bledy) VALUES (?,?,?,?)", (teraz(), self.poziom, json.dumps(wynik, ensure_ascii=False), bledy))
        self.db.commit()
        agent_zdarzenia.emituj_bieg(self, wynik)

    @pod_zamkiem
    def ostatni_bieg(self) -> dict | None:
        """Ostatni zapisany bieg: {czas, poziom, wynik, bledy} albo None."""
        r = self.db.execute("SELECT * FROM biegi ORDER BY id DESC LIMIT 1").fetchone()
        return {"czas": r["czas"], "poziom": r["poziom"], "wynik": json.loads(r["wynik"]), "bledy": r["bledy"]} if r else None

    @pod_zamkiem
    def zamknij(self) -> None:
        self.db.close()
