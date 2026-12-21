"""Odłożenie decyzji i jej przywrócenie bez zmiany stanu potoku."""

import json
from datetime import timedelta

from automat.stan_zamek import pod_zamkiem_stanu

SCHEMAT = """
CREATE TABLE IF NOT EXISTS odlozone (
    tab INTEGER NOT NULL, wiersz INTEGER NOT NULL, odlozona INTEGER NOT NULL,
    oferta TEXT NOT NULL,
    PRIMARY KEY (tab, wiersz)
);
"""
DNI_DO_ODLOZENIA = 14
ODLOZ_STARSZE = "odloz_starsze"
PRZYWROC = "przywroc_odlozona"


def _wiersze(s):
    def odczytaj(db):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='odlozone' AND type='table'").fetchone():
            return []
        return db.execute("SELECT * FROM odlozone").fetchall()

    return s.w_zamku(odczytaj)


def wpisy(s):
    return {(r["tab"], r["wiersz"]): bool(r["odlozona"]) for r in _wiersze(s)}


def migawki(s):
    return {(r["tab"], r["wiersz"]): json.loads(r["oferta"]) for r in _wiersze(s)}


def _zapisz(s, oferty, zrodlo, powod, automatycznie=False):
    rejestr = Rejestr(s)
    return sum(rejestr.zmien(o["tab"], o["id"], True, zrodlo, powod, o, automatycznie) for o in oferty)


def automatycznie(w):
    from automat import oferty_liczniki as ol

    przed = (w.dzis_warszawa - timedelta(days=DNI_DO_ODLOZENIA)).isoformat()
    przywrocone = wpisy(w.s)
    return _zapisz(w.s, (
        o for o in ol.zadania_dzis(w)["starsze"]
        if o.get("dzien") and o["dzien"] < przed and (o["tab"], o["id"]) not in przywrocone
    ), "automat", f"Czeka na decyzję dłużej niż {DNI_DO_ODLOZENIA} dni", automatycznie=True)


def wszystkie_starsze(w):
    from automat import oferty_liczniki as ol

    return _zapisz(w.s, ol.zadania_dzis(w)["starsze"], "strona", "Odłóż wszystkie starsze")


class Rejestr:
    def __init__(self, s):
        self.s = s

    @pod_zamkiem_stanu
    def zmien(self, db, tab, wiersz, odloz, zrodlo, powod, oferta=None, automatycznie=False):
        from automat.stan import NOWA, POMINIETA, teraz

        try:
            db.execute("BEGIN IMMEDIATE")
            stan = self.s.stan_wiersza(tab, wiersz)
            r = db.execute("SELECT odlozona FROM odlozone WHERE tab=? AND wiersz=?", (tab, wiersz)).fetchone()
            juz_odlozona = bool(r and r[0])
            # Pominięta oferta zapisana tylko w wyniku biegu może nie mieć wiersza w stanie.
            if odloz == juz_odlozona or (odloz and stan not in (NOWA, POMINIETA)) or (automatycznie and r):
                db.rollback()
                return False
            if oferta is None:
                db.execute("UPDATE odlozone SET odlozona=0 WHERE tab=? AND wiersz=?", (tab, wiersz))
            else:
                migawka = {k: v for k, v in oferta.items() if k != "zakladki"}
                db.execute(
                    "INSERT INTO odlozone VALUES (?,?,?,?) ON CONFLICT(tab,wiersz) "
                    "DO UPDATE SET odlozona=1, oferta=excluded.oferta",
                    (tab, wiersz, odloz, json.dumps(migawka, ensure_ascii=False)),
                )
            db.execute(
                "INSERT INTO decyzje (czas,tab,wiersz,akcja,z_stanu,do_stanu,powod,zrodlo,poziom) VALUES (?,?,?,?,?,?,?,?,?)",
                (teraz(), tab, wiersz, "odloz" if odloz else "przywroc-odlozona",
                 stan if odloz else "ODLOZONA", "ODLOZONA" if odloz else stan, powod, zrodlo, self.s.poziom),
            )
            db.commit()
        except BaseException:
            db.rollback()
            raise
        return True
