"""Stan odpowiedzi dla wysłanych zgłoszeń w stan.db: ręczny wybór użytkownika i pierwszeństwo przed automatem.

Tabela `odpowiedzi_wyslanych` trzyma jeden wiersz na ofertę (`tab`, `wiersz`): stan (`czeka`, `rozmowa`, `odmowa`,
`zamkniete`), źródło (`recznie`, `poczta`, `automat`) oraz datę zmiany. Ręczny wybór zawsze nadpisuje wpis
automatyczny, a późniejszy wpis automatyczny nigdy nie nadpisuje wyboru ręcznego.
"""

from __future__ import annotations

import hmac
import sqlite3

from automat import powrot, slad_etapy
from automat import stan as st
from automat import strona
from automat.magazyn import ZRODLO_STRONA
from automat.stan_zamek import pod_zamkiem_stanu

STANY: tuple[tuple[str, str, str, str, str], ...] = (
    (
        "czeka",
        "Czekam",
        "Czeka na odpowiedź",
        "blue",
        "Zgłoszenie zostało wysłane, a firma jeszcze nie odpowiedziała.",
    ),
    (
        "rozmowa",
        "Rozmowa",
        "Rozmowa",
        "green",
        "Firma odezwała się i zaprosiła na rozmowę albo kolejny etap.",
    ),
    (
        "odmowa",
        "Odmowa",
        "Odmowa",
        "red",
        "Firma odpowiedziała, że nie zaprasza Cię do dalszego etapu.",
    ),
    (
        "zamkniete",
        "Zamknięte",
        "Zamknięte",
        "secondary",
        "Sprawa zakończona bez odmowy od firmy, np. ogłoszenie wygasło albo rezygnujesz z procesu.",
    ),
)

KLUCZE: tuple[str, ...] = tuple(s[0] for s in STANY)
PO_KLUCZU: dict[str, dict[str, str]] = {
    kl: {"etykieta": et, "filtr": fl, "kolor": kol, "opis": op}
    for kl, et, fl, kol, op in STANY
}

ZRODLO_RECZNE = "recznie"
ZRODLO_POCZTA = "poczta"
ZRODLO_AUTOMAT = "automat"
ZRODLA_DOZWOLONE = (ZRODLO_RECZNE, ZRODLO_POCZTA, ZRODLO_AUTOMAT)

SCHEMAT = """
CREATE TABLE IF NOT EXISTS odpowiedzi_wyslanych (
    tab INTEGER NOT NULL,
    wiersz INTEGER NOT NULL,
    stan TEXT NOT NULL,
    zrodlo TEXT NOT NULL DEFAULT 'recznie',
    zmieniono TEXT NOT NULL,
    PRIMARY KEY (tab, wiersz)
);
"""


class Odpowiedzi:
    """Odczyt i zapis stanu odpowiedzi wysłanych zgłoszeń w `stan.db`."""

    def __init__(self, s: st.Stan):
        self.s = s
        try:
            self.s.w_zamku(lambda db: db.executescript(SCHEMAT))
        except sqlite3.OperationalError:  # baza tylko do odczytu (--na-sucho)
            self.tylko_odczyt = True

    @pod_zamkiem_stanu
    def odczyt(self, db, tab: int, wiersz: int) -> dict | None:
        """Zapisany stan odpowiedzi dla jednej oferty albo None."""
        try:
            r = db.execute(
                "SELECT * FROM odpowiedzi_wyslanych WHERE tab=? AND wiersz=?",
                (tab, wiersz),
            ).fetchone()
        except sqlite3.OperationalError:  # stara baza tylko do odczytu bez tabeli
            return None
        return dict(r) if r else None

    @pod_zamkiem_stanu
    def wszystkie(self, db) -> dict[tuple[int, int], dict]:
        """Mapa `(tab, wiersz) -> wpis` dla wszystkich zapisanych odpowiedzi."""
        try:
            wiersze = db.execute("SELECT * FROM odpowiedzi_wyslanych").fetchall()
        except sqlite3.OperationalError:
            return {}
        return {(r["tab"], r["wiersz"]): dict(r) for r in wiersze}

    @pod_zamkiem_stanu
    def ustaw(
        self,
        db,
        tab: int,
        wiersz: int,
        stan: str,
        zrodlo: str = ZRODLO_RECZNE,
        data: str | None = None,
    ) -> bool:
        """Zapisuje stan odpowiedzi z datą; automat nie nadpisuje ręcznego wyboru (zwraca False)."""
        if stan not in PO_KLUCZU:
            raise ValueError(f"nieznany stan odpowiedzi: {stan}")
        if zrodlo not in ZRODLA_DOZWOLONE:
            raise ValueError(f"nieznane źródło stanu odpowiedzi: {zrodlo}")
        istniejacy = db.execute(
            "SELECT stan, zrodlo FROM odpowiedzi_wyslanych WHERE tab=? AND wiersz=?",
            (tab, wiersz),
        ).fetchone()
        if istniejacy and zrodlo != ZRODLO_RECZNE and istniejacy["zrodlo"] == ZRODLO_RECZNE:
            return False
        poprzedni = istniejacy["stan"] if istniejacy else "czeka"
        czas = data or st.teraz()
        db.execute(
            "INSERT INTO odpowiedzi_wyslanych (tab, wiersz, stan, zrodlo, zmieniono) "
            "VALUES (?,?,?,?,?) ON CONFLICT(tab, wiersz) DO UPDATE SET "
            "stan=excluded.stan, zrodlo=excluded.zrodlo, zmieniono=excluded.zmieniono",
            (tab, wiersz, stan, zrodlo, czas),
        )
        db.commit()
        kto = ZRODLO_STRONA if zrodlo == ZRODLO_RECZNE else zrodlo
        self.s.dziennik("stan_odpowiedzi", tab, wiersz, poprzedni, stan, powod=f"źródło: {zrodlo}", zrodlo=kto)
        return True


def opis_zrodla(wpis: dict | None, z: dict | None = None) -> str:
    """Czytelna informacja po polsku, skąd panel wziął bieżący stan odpowiedzi."""
    if wpis and wpis.get("stan") in PO_KLUCZU:
        data = str(wpis.get("zmieniono") or "")[:10]
        kiedy = f" ({data})" if data else ""
        zr = wpis.get("zrodlo") or ZRODLO_RECZNE
        if zr == ZRODLO_RECZNE:
            return f"Wybrane ręcznie{kiedy}"
        if zr == ZRODLO_POCZTA:
            return f"Ustawione automatycznie z poczty{kiedy} — ręczny wybór ma pierwszeństwo"
        return f"Ustawił automat{kiedy} — ręczny wybór ma pierwszeństwo"
    if z and z.get("potwierdzenie"):
        return "Domyślnie po wysyłce (potwierdzenie z poczty) — stan odpowiedzi zmieniasz ręcznie"
    return "Domyślnie po wysyłce — stan odpowiedzi zmieniasz ręcznie"


@slad_etapy.klik_wyslane
def obsluz_post(kon, s: st.Stan, pola: dict) -> tuple[int, str, str]:
    """Obsługuje POST `/wyslane/stan`; zwraca `(kod_http, komunikat, cel_przekierowania)`."""
    if not hmac.compare_digest(pola.get("znacznik", ""), strona.znacznik(kon["strona.token"])):
        return 403, "zły znacznik formularza", ""
    try:
        tab, wiersz = int(pola.get("tab", "")), int(pola.get("wiersz", ""))
    except ValueError:
        return 400, "zły numer tabeli albo wiersza", ""
    if tab not in kon.tabele:
        return 400, "tabela spoza konfiguracji", ""
    nowy = str(pola.get("stan") or "").strip()
    if nowy not in PO_KLUCZU:
        return 400, "nieznany stan odpowiedzi", ""
    a = s.aplikacja(tab, wiersz)
    if a is None:
        return 404, "nie znaleziono tego zgłoszenia", ""
    if a["stan"] not in (st.WYSLANA, st.WYSLANA_NIEPOTW):
        return 409, "stan odpowiedzi można ustawić tylko dla wysłanego zgłoszenia", ""
    Odpowiedzi(s).ustaw(tab, wiersz, nowy, ZRODLO_RECZNE)
    filtr = str(pola.get("filtr") or "").strip()
    cel = powrot.bezpieczny(pola.get("wroc"))
    if cel.partition("?")[0] != "wyslane":
        cel = f"wyslane?stan={filtr}" if filtr in PO_KLUCZU else "wyslane"
    return 303, "ok", cel
