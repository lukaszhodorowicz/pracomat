"""Bieżący średni kurs USD z tabeli A NBP i ostatnie zapisane notowanie."""

import json
import time
from datetime import date
from decimal import Decimal
from http.client import HTTPException
from urllib.request import urlopen

ADRES = "https://api.nbp.pl/api/exchangerates/rates/a/usd/?format=json"
WAZNOSC_S = 300
SCHEMAT = """
CREATE TABLE IF NOT EXISTS kurs_nbp_usd (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    kurs TEXT NOT NULL, data_notowania TEXT NOT NULL, pobrano REAL NOT NULL
);
"""


def _pobierz() -> tuple[Decimal, str]:
    with urlopen(ADRES, timeout=2) as odpowiedz:  # noqa: S310 — stały adres HTTPS API NBP
        dane = json.load(odpowiedz, parse_float=Decimal)
    notowanie, = dane["rates"]
    kurs = notowanie["mid"]
    if isinstance(kurs, int) and not isinstance(kurs, bool):
        kurs = Decimal(kurs)
    if not isinstance(kurs, Decimal) or not kurs.is_finite() or kurs <= 0:
        raise ValueError("Niepoprawny kurs USD z NBP")
    return kurs, date.fromisoformat(notowanie["effectiveDate"]).isoformat()


def aktualny(stan) -> tuple[Decimal, str] | None:
    def odczytaj(db):
        if stan.tylko_odczyt and not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'kurs_nbp_usd'"
        ).fetchone():
            return None
        return db.execute("SELECT kurs, data_notowania, pobrano FROM kurs_nbp_usd WHERE id = 1").fetchone()

    zapisany = stan.w_zamku(odczytaj)
    teraz = time.time()
    if zapisany is None or teraz - zapisany["pobrano"] >= WAZNOSC_S:
        try:
            kurs, data = _pobierz()
        except (OSError, HTTPException, ValueError, TypeError, KeyError):
            zapisany = stan.w_zamku(odczytaj)
        else:
            if stan.tylko_odczyt:
                return kurs, data

            def zapisz(db):
                db.execute(
                    "INSERT INTO kurs_nbp_usd VALUES (1, ?, ?, ?) ON CONFLICT(id) DO UPDATE "
                    "SET kurs = excluded.kurs, data_notowania = excluded.data_notowania, pobrano = excluded.pobrano "
                    "WHERE excluded.data_notowania > kurs_nbp_usd.data_notowania OR "
                    "(excluded.data_notowania = kurs_nbp_usd.data_notowania AND excluded.pobrano >= kurs_nbp_usd.pobrano)",
                    (str(kurs), data, teraz),
                )
                db.commit()
                return odczytaj(db)

            zapisany = stan.w_zamku(zapisz)
    if zapisany is None:
        return None
    return Decimal(zapisany["kurs"]), zapisany["data_notowania"]
