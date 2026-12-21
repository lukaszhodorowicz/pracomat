"""Zadania wysyłki w stan.db (faza 3): zlecenie, przejęcie przez Maca, znacznik „klikam”, wynik i zaliczenia systemów.

Tabela `wysylki` trzyma jedno zadanie na kliknięcie właściciela (tryb: proba, reczna, wyslij). Tabela
`systemy_stan` trzyma zaliczenie systemu (systemy.toml daje tylko wartość początkową). Zasady:
zadanie przejmuje jeden agent (drugi dostaje Konflikt); po znaczniku „klikam” wynik nigdy nie jest
PROBA ani ZATRZYMANA, tylko WYSLANA albo WYSLANA_NIEPOTWIERDZONA; nie ma automatycznej powtórki.
"""

from __future__ import annotations

import datetime
import json
import sqlite3

from automat.zapisy_wlasciciela import odczytaj_wpis
from automat import stan as st
from automat.stan_zamek import pod_zamkiem_stanu

TRYBY = ("proba", "reczna", "wyslij")
WYNIKI = (st.PROBA, st.WYSLANA, st.WYSLANA_NIEPOTW, st.ZATRZYMANA)
NIEUDANE_DO_COFNIECIA = 2  # tyle nieudanych wysyłek z rzędu cofa zaliczenie systemu

SCHEMAT = """
CREATE TABLE IF NOT EXISTS wysylki (
    id INTEGER PRIMARY KEY AUTOINCREMENT, tab INTEGER NOT NULL, wiersz INTEGER NOT NULL,
    tryb TEXT NOT NULL, system TEXT NOT NULL DEFAULT '', zrodlo TEXT NOT NULL DEFAULT '',
    zlecono TEXT NOT NULL, przyjeto TEXT NOT NULL DEFAULT '', przyjal TEXT NOT NULL DEFAULT '',
    kliknieto TEXT NOT NULL DEFAULT '', zakonczono TEXT NOT NULL DEFAULT '',
    wynik TEXT NOT NULL DEFAULT '', powod TEXT NOT NULL DEFAULT '', dowod TEXT NOT NULL DEFAULT '',
    potwierdzenie TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS wysylki_oferta ON wysylki (tab, wiersz);
CREATE TABLE IF NOT EXISTS systemy_stan (
    system TEXT PRIMARY KEY, zaliczony INTEGER NOT NULL DEFAULT 0, data TEXT NOT NULL DEFAULT '',
    nieudane INTEGER NOT NULL DEFAULT 0, zmieniono TEXT NOT NULL);
"""


class Konflikt(Exception):
    """Zadanie nie jest w stanie, którego wymaga operacja (przejęte, zakończone, nieznane)."""


class Wysylki:
    """Operacje na zadaniach wysyłki; korzysta z połączenia i maszyny stanów obiektu `Stan`."""

    def __init__(self, s: st.Stan):
        self.s = s
        try:
            self.s.w_zamku(lambda db: db.executescript(SCHEMAT))
        except sqlite3.OperationalError:  # baza tylko do odczytu (--na-sucho)
            self.tylko_odczyt = True

    @pod_zamkiem_stanu
    def zadanie(self, db, id_: int) -> dict:
        """Zadanie po numerze; brak to Konflikt."""
        return self._zadanie(db, id_)

    def _zadanie(self, db, id_: int) -> dict:
        r = db.execute("SELECT * FROM wysylki WHERE id=?", (id_,)).fetchone()
        if not r:
            raise Konflikt(f"nie ma zadania wysyłki {id_}")
        return odczytaj_wpis(dict(r))

    @pod_zamkiem_stanu
    def zlec(self, db, tab, wiersz, tryb: str, system: str, zrodlo: str, powod: str, oferta=None) -> int:
        """Przejście do DO_WYSYLKI i nowe zadanie; drugie otwarte zadanie tej oferty to Konflikt."""
        if tryb not in TRYBY:
            raise ValueError(f"nieznany tryb wysyłki: {tryb}")
        if self.otwarte_oferty(tab, wiersz):
            raise Konflikt(f"{tab}/{wiersz}: zadanie wysyłki już czeka albo trwa")
        self.s.przejdz(tab, wiersz, st.DO_WYSYLKI, zrodlo, powod, oferta)
        c = db.execute(
            "INSERT INTO wysylki (tab, wiersz, tryb, system, zrodlo, zlecono) VALUES (?,?,?,?,?,?)",
            (tab, wiersz, tryb, system, zrodlo, st.teraz()),
        )
        db.commit()
        return int(c.lastrowid)

    @pod_zamkiem_stanu
    def otwarte_oferty(self, db, tab: int, wiersz: int) -> list:
        """Niezakończone zadania jednej oferty."""
        sql = "SELECT * FROM wysylki WHERE tab=? AND wiersz=? AND zakonczono=''"
        return [odczytaj_wpis(dict(r)) for r in db.execute(sql, (tab, wiersz))]

    @pod_zamkiem_stanu
    def anuluj_niezaczete(self, db, tab: int, wiersz: int, powod: str) -> None:
        """Zamyka nieprzejęte zadania oferty (odrzut albo cofnięcie na stronie przed startem agenta)."""
        db.execute(
            "UPDATE wysylki SET zakonczono=?, wynik='ANULOWANE', powod=? "
            "WHERE tab=? AND wiersz=? AND przyjeto='' AND zakonczono=''",
            (st.teraz(), powod, tab, wiersz),
        )
        db.commit()

    @pod_zamkiem_stanu
    def do_przejecia(self, db) -> list:
        """Zadania czekające na agenta: nieprzejęte, a oferta nadal w DO_WYSYLKI."""
        wynik = []
        for r in db.execute("SELECT * FROM wysylki WHERE przyjeto='' AND zakonczono='' ORDER BY id"):
            if self.s.stan_wiersza(r["tab"], r["wiersz"]) == st.DO_WYSYLKI:
                wynik.append(odczytaj_wpis(dict(r)))
        return wynik

    @pod_zamkiem_stanu
    def przyjmij(self, db, id_: int, kto: str) -> dict:
        """DO_WYSYLKI → W_WYSYLCE dla jednego agenta; ponowne przejęcie to Konflikt."""
        z = self._zadanie(db, id_)
        if z["przyjeto"] or z["zakonczono"]:
            raise Konflikt(f"zadanie {id_} już przejęte albo zakończone")
        if self.s.stan_wiersza(z["tab"], z["wiersz"]) != st.DO_WYSYLKI:
            raise Konflikt(f"oferta {z['tab']}/{z['wiersz']} nie czeka na wysyłkę")
        c = db.execute(
            "UPDATE wysylki SET przyjeto=?, przyjal=? WHERE id=? AND przyjeto=''",
            (st.teraz(), kto, id_),
        )
        if c.rowcount != 1:
            db.rollback()
            raise Konflikt(f"zadanie {id_} przejął ktoś inny")
        db.commit()
        self.s.przejdz(
            z["tab"], z["wiersz"], st.W_WYSYLCE, f"agent:{kto}", f"wysyłka {z['tryb']}, zadanie {id_}"
        )
        return self._zadanie(db, id_)

    @pod_zamkiem_stanu
    def klikam(self, db, id_: int) -> None:
        """Znacznik przed kliknięciem wysyłki: od tej chwili zadanie nie wraca do próby ani zatrzymania."""
        z = self._zadanie(db, id_)
        if not z["przyjeto"] or z["zakonczono"]:
            raise Konflikt(f"zadanie {id_} nie jest w toku")
        db.execute("UPDATE wysylki SET kliknieto=? WHERE id=? AND kliknieto=''", (st.teraz(), id_))
        db.commit()

    @pod_zamkiem_stanu
    def zakoncz(self, db, id_: int, wynik: str, powod: str, dowod: dict, zrodlo: str) -> str:
        """Zapisuje wynik i przenosi ofertę; po „klikam” PROBA i ZATRZYMANA zamieniają się na NIEPOTW."""
        if wynik not in WYNIKI:
            raise ValueError(f"nieznany wynik wysyłki: {wynik}")
        z = self._zadanie(db, id_)
        if not z["przyjeto"] or z["zakonczono"]:
            raise Konflikt(f"zadanie {id_} nie jest w toku")
        if (z["kliknieto"] or (dowod or {}).get("kliknieto_wyslij")) and wynik in (st.PROBA, st.ZATRZYMANA):
            powod, wynik = f"po kliknięciu wysyłki: {powod}", st.WYSLANA_NIEPOTW
        if z["tryb"] == "proba" and wynik in (st.WYSLANA, st.WYSLANA_NIEPOTW):
            powod = f"ALARM: zgłoszenie poszło w trybie próbnym: {powod}"
        self.s.przejdz(z["tab"], z["wiersz"], wynik, zrodlo, powod)
        db.execute(
            "UPDATE wysylki SET zakonczono=?, wynik=?, powod=?, dowod=? WHERE id=?",
            (st.teraz(), wynik, powod, json.dumps(dowod or {}, ensure_ascii=False), id_),
        )
        db.commit()
        if z["tryb"] in ("reczna", "wyslij") and z["system"]:
            self._licz_system(db, z["system"], udana=wynik == st.WYSLANA)
        return wynik

    @pod_zamkiem_stanu
    def zakoncz_zdjete(self, db, id_: int, powod: str, dowod: dict, zrodlo: str, odrzuc: bool) -> str:
        """Ogłoszenie zdjęte: W_WYSYLCE → ZATRZYMANA, przy `odrzuc` dalej → ODRZUCONA; bez licznika nieudanych."""
        z = self._zadanie(db, id_)
        if not z["przyjeto"] or z["zakonczono"]:
            raise Konflikt(f"zadanie {id_} nie jest w toku")
        for do in (st.ZATRZYMANA, st.ODRZUCONA)[: 2 if odrzuc else 1]:  # ostatni stan z pętli to wynik
            self.s.przejdz(z["tab"], z["wiersz"], do, zrodlo, powod)
        dane = (st.teraz(), do, powod, json.dumps(dowod or {}, ensure_ascii=False), id_)
        db.execute("UPDATE wysylki SET zakonczono=?, wynik=?, powod=?, dowod=? WHERE id=?", dane)
        db.commit()
        return do

    @pod_zamkiem_stanu
    def zamknij_recznie(self, db, id_: int, wynik: str, zrodlo: str) -> str:
        """Decyzja właściciela przy zadaniu, które utknęło (agent milczy): WYSLANA albo ZATRZYMANA."""
        if wynik not in (st.WYSLANA, st.ZATRZYMANA):
            raise ValueError("ręcznie: tylko WYSLANA albo ZATRZYMANA")
        z = self._zadanie(db, id_)
        if z["zakonczono"]:
            raise Konflikt(f"zadanie {id_} już zakończone")
        if not z["przyjeto"]:
            raise Konflikt(f"zadanie {id_} nie zostało przejęte: poczekaj na agenta albo odrzuć ofertę")
        if z["kliknieto"] and wynik == st.ZATRZYMANA:  # klik był: nigdy powtórka
            wynik = st.WYSLANA_NIEPOTW
        powod = (
            "decyzja właściciela: "
            + {st.WYSLANA: "poszło", st.ZATRZYMANA: "nie poszło"}.get(wynik, "nie poszło, ale kliknięto wysyłkę")
            + " (agent milczał)"
        )
        self.s.przejdz(z["tab"], z["wiersz"], wynik, zrodlo, powod)
        db.execute(
            "UPDATE wysylki SET zakonczono=?, wynik=?, powod=? WHERE id=?",
            (st.teraz(), wynik, powod, id_),
        )
        db.commit()
        return wynik

    @pod_zamkiem_stanu
    def milczace(self, db, minuty: int, teraz: datetime.datetime | None = None) -> list:
        """Zadania przejęte dawniej niż `minuty` temu i bez wyniku (strona pokazuje „agent milczy”)."""
        t = teraz or datetime.datetime.now().astimezone()
        wynik = []
        for r in db.execute("SELECT * FROM wysylki WHERE przyjeto<>'' AND zakonczono=''"):
            if (t - datetime.datetime.fromisoformat(r["przyjeto"])).total_seconds() > minuty * 60:
                wynik.append(odczytaj_wpis(dict(r)))
        return wynik

    @pod_zamkiem_stanu
    def ostatnie(self, db, tab: int, wiersz: int) -> dict | None:
        """Ostatnie zadanie oferty (do strony): z rozpakowanym dowodem."""
        try:
            r = db.execute(
                "SELECT * FROM wysylki WHERE tab=? AND wiersz=? ORDER BY id DESC LIMIT 1",
                (tab, wiersz),
            ).fetchone()
        except sqlite3.OperationalError:  # stara baza bez tabeli wysylki (tryb tylko do odczytu)
            return None
        if not r:
            return None
        d = odczytaj_wpis(dict(r))
        d["dowod"] = json.loads(d["dowod"]) if d["dowod"] else {}
        return d

    @pod_zamkiem_stanu
    def dowody(self, db, tab: int, wiersz: int) -> list:
        """Dowody wszystkich zadań oferty, od najnowszego (zadania bez dowodu pominięte)."""
        try:
            r = db.execute("SELECT dowod FROM wysylki WHERE tab=? AND wiersz=? AND dowod<>'' ORDER BY id DESC", (tab, wiersz))
            return [json.loads(x["dowod"]) for x in r]
        except sqlite3.OperationalError:  # stara baza bez tabeli wysylki (tryb tylko do odczytu)
            return []

    @pod_zamkiem_stanu
    def zaliczone(self, db, systemy) -> list:
        """Nazwy zaliczonych systemów z rejestru (stan.db przed wartością z systemy.toml)."""
        zapis = {r["system"]: bool(r["zaliczony"]) for r in db.execute("SELECT system, zaliczony FROM systemy_stan")}
        return sorted(n for n, x in systemy.items() if zapis.get(n, bool(x.zaliczony)))

    @pod_zamkiem_stanu
    def zmien_system(self, db, id_: int, system: str, tryb: str) -> None:
        """Bieg przeszedł do formularza innego systemu: zadanie liczy się temu systemowi i w trybie, w jakim poszło."""
        if tryb not in TRYBY:
            raise ValueError(f"nieznany tryb wysyłki: {tryb}")
        db.execute("UPDATE wysylki SET system=?, tryb=? WHERE id=? AND zakonczono=''", (system, tryb, id_))
        db.commit()

    @pod_zamkiem_stanu
    def potwierdz(self, db, tab: int, wiersz: int, cytat: str) -> dict:
        """Potwierdzenie z poczty do ostatniego zakończonego zadania z wysyłką; zwraca to zadanie."""
        r = db.execute(
            "SELECT * FROM wysylki WHERE tab=? AND wiersz=? AND wynik IN (?,?) ORDER BY id DESC LIMIT 1",
            (tab, wiersz, st.WYSLANA, st.WYSLANA_NIEPOTW),
        ).fetchone()
        if not r:
            raise Konflikt(f"{tab}/{wiersz}: brak wysłanej aplikacji do potwierdzenia")
        if r["potwierdzenie"]:
            raise Konflikt(f"{tab}/{wiersz}: potwierdzenie już zapisane")
        db.execute("UPDATE wysylki SET potwierdzenie=? WHERE id=?", (cytat[:500], r["id"]))
        db.commit()
        self.s.dziennik("potwierdzenie", tab, wiersz, powod=cytat[:200], zrodlo="poczta")
        return self._zadanie(db, r["id"])

    # ---------- zaliczenia systemów ----------

    @pod_zamkiem_stanu
    def zaliczony(self, db, system: str, domyslnie: bool) -> bool:
        """Zaliczenie z stan.db; brak wpisu = wartość z systemy.toml."""
        r = db.execute("SELECT zaliczony FROM systemy_stan WHERE system=?", (system,)).fetchone()
        return bool(r["zaliczony"]) if r else bool(domyslnie)

    @pod_zamkiem_stanu
    def zalicz(self, db, system: str, zrodlo: str) -> None:
        """Przycisk „zalicz system” (po pierwszej udanej wysyłce ręcznej)."""
        t = st.teraz()
        db.execute(
            "INSERT INTO systemy_stan (system, zaliczony, data, nieudane, zmieniono) VALUES (?,1,?,0,?) "
            "ON CONFLICT(system) DO UPDATE SET zaliczony=1, data=excluded.data, nieudane=0, "
            "zmieniono=excluded.zmieniono",
            (system, t[:10], t),
        )
        db.commit()
        self.s.dziennik("zalicz_system", powod=system, zrodlo=zrodlo)

    def _licz_system(self, db, system: str, udana: bool) -> None:
        """Licznik nieudanych z rzędu; NIEUDANE_DO_COFNIECIA cofa zaliczenie (wpis w dzienniku)."""
        r = db.execute("SELECT * FROM systemy_stan WHERE system=?", (system,)).fetchone()
        nieudane = 0 if udana else (r["nieudane"] if r else 0) + 1
        zaliczony = bool(r["zaliczony"]) if r else False
        cofnij = zaliczony and nieudane >= NIEUDANE_DO_COFNIECIA
        db.execute(
            "INSERT INTO systemy_stan (system, zaliczony, data, nieudane, zmieniono) VALUES (?,?,?,?,?) "
            "ON CONFLICT(system) DO UPDATE SET zaliczony=excluded.zaliczony, nieudane=excluded.nieudane, "
            "zmieniono=excluded.zmieniono",
            (system, 0 if cofnij else int(zaliczony), r["data"] if r else "", nieudane, st.teraz()),
        )
        db.commit()
        if cofnij:
            self.s.dziennik(
                "cofnij_zaliczenie", powod=f"{system}: {nieudane} nieudane z rzędu", zrodlo="automat"
            )
