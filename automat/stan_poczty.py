"""Kolejka zleceń sprawdzenia poczty i stan ostatniego sprawdzenia na Macu w stan.db.

Przycisk „Sprawdź” na `/wyslane` zapisuje zlecenie w tabeli `sprawdzanie_poczty`. Agent na Macu
(`automat.wysylka_mac`) zgłasza gotowość i pobiera otwarte zlecenie przez API, a po odświeżeniu
migawki i skanie odsyła wynik oraz czas udanego sprawdzenia (`poczta_stan.ostatnie_udane`).
"""

from __future__ import annotations

import datetime
import sqlite3

from automat import stan as st
from automat.stan_wysylki import Konflikt
from automat.stan_zamek import pod_zamkiem_stanu

WYNIK_OK = "ok"
WYNIK_BLAD = "blad"
WYNIK_NIEUSTAWIONE = "nieustawione"
WYNIKI = (WYNIK_OK, WYNIK_BLAD, WYNIK_NIEUSTAWIONE)
LIMIT_PRZEJECIA_S = 10 * 60  # przejęte zlecenie bez wyniku zamyka się po 10 min, żeby przycisk „Sprawdź” nie wisiał
POWOD_LIMITU_CZASU = "Mac nie odesłał wyniku sprawdzenia poczty (przekroczono limit czasu)."

SCHEMAT = """
CREATE TABLE IF NOT EXISTS sprawdzanie_poczty (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zlecono TEXT NOT NULL,
    zrodlo TEXT NOT NULL DEFAULT '',
    przyjeto TEXT NOT NULL DEFAULT '',
    przyjal TEXT NOT NULL DEFAULT '',
    zakonczono TEXT NOT NULL DEFAULT '',
    wynik TEXT NOT NULL DEFAULT '',
    komunikat TEXT NOT NULL DEFAULT '',
    sprawdzono_o TEXT NOT NULL DEFAULT '',
    potwierdzenia INTEGER NOT NULL DEFAULT 0,
    odpowiedzi INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS poczta_stan (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    mac_ustawione INTEGER,
    mac_kontakt TEXT NOT NULL DEFAULT '',
    mac_kto TEXT NOT NULL DEFAULT '',
    komunikat TEXT NOT NULL DEFAULT '',
    ostatnie_udane TEXT NOT NULL DEFAULT ''
);
"""


def _czy_przeterminowane(wiersz: dict, teraz: datetime.datetime, limit_s: int = LIMIT_PRZEJECIA_S) -> bool:
    """Czy przejęte zlecenie przekroczyło limit czasu bez odesłanego wyniku."""
    przyjeto = str(wiersz.get("przyjeto") or "").strip()
    if not przyjeto:
        return False
    try:
        dt = datetime.datetime.fromisoformat(przyjeto)
    except ValueError:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=teraz.tzinfo)
    return (teraz - dt).total_seconds() >= limit_s


class SprawdzaniePoczty:
    """Operacje na kolejce i stanie sprawdzenia poczty w `stan.db`."""

    def __init__(self, s: st.Stan):
        self.s = s
        try:
            self.s.w_zamku(lambda db: db.executescript(SCHEMAT))
        except sqlite3.OperationalError:  # baza tylko do odczytu (--na-sucho)
            self.tylko_odczyt = True

    def _zapisz_stan(
        self,
        db,
        *,
        mac_ustawione: int | None = None,
        mac_kontakt: str | None = None,
        mac_kto: str | None = None,
        komunikat: str | None = None,
        ostatnie_udane: str | None = None,
    ) -> None:
        r = db.execute("SELECT * FROM poczta_stan WHERE id=1").fetchone()
        b = dict(r) if r else {
            "mac_ustawione": None, "mac_kontakt": "", "mac_kto": "", "komunikat": "", "ostatnie_udane": "",
        }
        nowy_ust = b["mac_ustawione"] if mac_ustawione is None else mac_ustawione
        nowy_kon = b["mac_kontakt"] if mac_kontakt is None else mac_kontakt
        nowy_kto = b["mac_kto"] if mac_kto is None else mac_kto
        nowy_kom = b["komunikat"] if komunikat is None else komunikat[:400]
        nowy_ud = b["ostatnie_udane"] if ostatnie_udane is None else ostatnie_udane
        db.execute(
            "INSERT INTO poczta_stan (id, mac_ustawione, mac_kontakt, mac_kto, komunikat, ostatnie_udane) "
            "VALUES (1, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
            "mac_ustawione=excluded.mac_ustawione, mac_kontakt=excluded.mac_kontakt, "
            "mac_kto=excluded.mac_kto, komunikat=excluded.komunikat, ostatnie_udane=excluded.ostatnie_udane",
            (nowy_ust, nowy_kon, nowy_kto, nowy_kom, nowy_ud),
        )

    def _zamknij_przeterminowane(
        self,
        db,
        *,
        limit_s: int = LIMIT_PRZEJECIA_S,
        teraz: datetime.datetime | None = None,
    ) -> int:
        """Zamyka przejęte zlecenia, dla których Mac nie odesłał wyniku przed upływem limitu czasu."""
        t = teraz or datetime.datetime.now().astimezone()
        czas = t.isoformat(timespec="seconds")
        wiersze = db.execute("SELECT * FROM sprawdzanie_poczty WHERE przyjeto<>'' AND zakonczono=''").fetchall()
        zamkniete = 0
        for r in wiersze:
            if not _czy_przeterminowane(dict(r), t, limit_s):
                continue
            cur = db.execute(
                "UPDATE sprawdzanie_poczty SET zakonczono=?, wynik=?, komunikat=? WHERE id=? AND zakonczono=''",
                (czas, WYNIK_BLAD, POWOD_LIMITU_CZASU, r["id"]),
            )
            zamkniete += int(cur.rowcount or 0)
        if zamkniete:
            self._zapisz_stan(db, komunikat=POWOD_LIMITU_CZASU)
            db.commit()
            self.s.dziennik("poczta_sprawdzenie", powod=POWOD_LIMITU_CZASU[:200], zrodlo="automat:limit_czasu")
        return zamkniete

    @pod_zamkiem_stanu
    def zlec(self, db, zrodlo: str = "", *, teraz: datetime.datetime | None = None) -> dict:
        """Kolejkuje zlecenie sprawdzenia poczty; otwarte zlecenie jest zwracane bez duplikatu."""
        self._zamknij_przeterminowane(db, teraz=teraz)
        otwarte = db.execute(
            "SELECT * FROM sprawdzanie_poczty WHERE zakonczono='' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if otwarte:
            return dict(otwarte)
        czas = teraz.isoformat(timespec="seconds") if teraz is not None else st.teraz()
        cur = db.execute(
            "INSERT INTO sprawdzanie_poczty (zlecono, zrodlo) VALUES (?, ?)",
            (czas, str(zrodlo or "")[:60]),
        )
        db.commit()
        self.s.dziennik("poczta_zlec", powod="zlecono sprawdzenie poczty", zrodlo=zrodlo)
        r = db.execute("SELECT * FROM sprawdzanie_poczty WHERE id=?", (int(cur.lastrowid),)).fetchone()
        return dict(r)

    @pod_zamkiem_stanu
    def zglos_gotowosc_i_pobierz(
        self,
        db,
        kto: str,
        ustawione: bool,
        komunikat: str = "",
        *,
        teraz: datetime.datetime | None = None,
    ) -> dict | None:
        """Rejestruje stan konfiguracji na Macu i atomowo przejmuje najstarsze otwarte zlecenie."""
        self._zamknij_przeterminowane(db, teraz=teraz)
        czas = teraz.isoformat(timespec="seconds") if teraz is not None else st.teraz()
        kto_cz = str(kto or "mac")[:40]
        kom_cz = str(komunikat or "").strip()[:400]
        self._zapisz_stan(
            db,
            mac_ustawione=1 if ustawione else 0,
            mac_kontakt=czas,
            mac_kto=kto_cz,
            komunikat="" if ustawione else (kom_cz or "Mac nie ma ustawionego sprawdzania poczty."),
        )
        if not ustawione:
            powod = kom_cz or "Mac nie ma ustawionego sprawdzania poczty."
            cur = db.execute(
                "UPDATE sprawdzanie_poczty SET zakonczono=?, wynik=?, komunikat=? WHERE zakonczono=''",
                (czas, WYNIK_NIEUSTAWIONE, powod),
            )
            db.commit()
            if cur.rowcount:
                self.s.dziennik("poczta_sprawdzenie", powod=powod[:200], zrodlo=f"agent:{kto_cz}")
            return None
        r = db.execute(
            "SELECT * FROM sprawdzanie_poczty WHERE przyjeto='' AND zakonczono='' ORDER BY id LIMIT 1"
        ).fetchone()
        if not r:
            db.commit()
            return None
        db.execute(
            "UPDATE sprawdzanie_poczty SET przyjeto=?, przyjal=? WHERE id=? AND przyjeto=''",
            (czas, kto_cz, r["id"]),
        )
        db.commit()
        z = db.execute("SELECT * FROM sprawdzanie_poczty WHERE id=?", (r["id"],)).fetchone()
        return dict(z) if z else None

    @pod_zamkiem_stanu
    def zakoncz(
        self,
        db,
        id_: int | None,
        wynik: str,
        *,
        sprawdzono_o: str = "",
        komunikat: str = "",
        potwierdzenia: int = 0,
        odpowiedzi: int = 0,
        kto: str = "mac",
    ) -> dict:
        """Zapisuje wynik sprawdzenia poczty z Maca; tylko wynik `ok` aktualizuje `ostatnie_udane`."""
        if wynik not in WYNIKI:
            raise ValueError(f"nieznany wynik sprawdzenia poczty: {wynik}")
        czas = st.teraz()
        kto_cz = str(kto or "mac")[:40]
        kom_cz = str(komunikat or "").strip()[:400]
        czas_ok = str(sprawdzono_o or "").strip() or (czas if wynik == WYNIK_OK else "")
        potw_n = max(0, int(potwierdzenia or 0))
        odp_n = max(0, int(odpowiedzi or 0))

        if id_ is not None:
            r = db.execute("SELECT * FROM sprawdzanie_poczty WHERE id=?", (int(id_),)).fetchone()
            if not r:
                raise Konflikt(f"nie ma zlecenia sprawdzenia poczty {id_}")
            if r["zakonczono"]:
                raise Konflikt(f"zlecenie sprawdzenia poczty {id_} jest już zakończone")
            db.execute(
                "UPDATE sprawdzanie_poczty SET zakonczono=?, wynik=?, komunikat=?, sprawdzono_o=?, "
                "potwierdzenia=?, odpowiedzi=?, przyjal=CASE WHEN przyjal='' THEN ? ELSE przyjal END WHERE id=?",
                (czas, wynik, kom_cz, czas_ok, potw_n, odp_n, kto_cz, int(id_)),
            )
            wiersz_id = int(id_)
        else:
            cur = db.execute(
                "INSERT INTO sprawdzanie_poczty (zlecono, zrodlo, przyjeto, przyjal, zakonczono, wynik, "
                "komunikat, sprawdzono_o, potwierdzenia, odpowiedzi) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (czas, f"agent:{kto_cz}", czas, kto_cz, czas, wynik, kom_cz, czas_ok, potw_n, odp_n),
            )
            wiersz_id = int(cur.lastrowid)

        if wynik == WYNIK_OK:
            self._zapisz_stan(
                db, mac_ustawione=1, mac_kontakt=czas, mac_kto=kto_cz, komunikat="", ostatnie_udane=czas_ok
            )
            opis = f"ok (potwierdzenia: {potw_n}, odpowiedzi: {odp_n})"
        elif wynik == WYNIK_NIEUSTAWIONE:
            opis = kom_cz or "Mac nie ma ustawionego sprawdzania poczty."
            self._zapisz_stan(db, mac_ustawione=0, mac_kontakt=czas, mac_kto=kto_cz, komunikat=opis)
        else:
            opis = kom_cz or "nie udało się sprawdzić poczty"
            self._zapisz_stan(db, mac_kontakt=czas, mac_kto=kto_cz, komunikat=opis)

        db.commit()
        self.s.dziennik("poczta_sprawdzenie", powod=opis[:200], zrodlo=f"agent:{kto_cz}")
        w = db.execute("SELECT * FROM sprawdzanie_poczty WHERE id=?", (wiersz_id,)).fetchone()
        return dict(w)

    @pod_zamkiem_stanu
    def podsumowanie(self, db, kon=None, *, teraz: datetime.datetime | None = None) -> dict:
        """Stan pigułki na `/wyslane`: aktywne zlecenie, ostatni wynik, czas udanego sprawdzenia i gotowość Maca."""
        t = teraz or datetime.datetime.now().astimezone()
        if not getattr(self, "tylko_odczyt", False):
            try:
                self._zamknij_przeterminowane(db, teraz=t)
            except sqlite3.OperationalError:  # baza tylko do odczytu (--na-sucho)
                pass
        try:
            stan_r = db.execute("SELECT * FROM poczta_stan WHERE id=1").fetchone()
            akt_r = db.execute(
                "SELECT * FROM sprawdzanie_poczty WHERE zakonczono='' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            ost_r = db.execute(
                "SELECT * FROM sprawdzanie_poczty WHERE zakonczono<>'' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        except sqlite3.OperationalError:  # stara baza tylko do odczytu bez tabel
            stan_r = akt_r = ost_r = None

        stan = dict(stan_r) if stan_r else {}
        akt = dict(akt_r) if akt_r else None
        ost = dict(ost_r) if ost_r else None
        if akt and _czy_przeterminowane(akt, t):
            ost = {**akt, "wynik": WYNIK_BLAD, "komunikat": POWOD_LIMITU_CZASU}
            akt = None
            stan = {**stan, "komunikat": POWOD_LIMITU_CZASU}

        mac_ustawione: bool | None
        if kon is not None and not str((kon.dane.get("wysylka") or {}).get("api_token") or "").strip():
            mac_ustawione = False
        elif stan.get("mac_ustawione") in (0, 1):
            mac_ustawione = bool(stan["mac_ustawione"])
        else:
            mac_ustawione = None

        ostatnie_udane = str(stan.get("ostatnie_udane") or "").strip()
        if not ostatnie_udane and ost and ost.get("wynik") == WYNIK_OK:
            ostatnie_udane = str(ost.get("sprawdzono_o") or ost.get("zakonczono") or "").strip()

        return {
            "trwa": bool(akt),
            "oczekuje": bool(akt and not akt.get("przyjeto")),
            "w_toku": bool(akt and akt.get("przyjeto")),
            "aktywne": akt,
            "ostatnie": ost,
            "ostatnie_udane": ostatnie_udane,
            "mac_ustawione": mac_ustawione,
            "komunikat": str(stan.get("komunikat") or (ost.get("komunikat") if ost else "") or "").strip(),
        }
