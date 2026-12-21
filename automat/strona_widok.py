"""Wspólny kontekst jednego żądania strony panelu i składanie pełnej strony z menu, licznikami i paskiem szukania.

`Widok` trzyma konfigurację, połączenie ze stan.db i datę „dziś”; strony (`strona_pulpit`, `strona_oferty`,
`strona_oferta`, `strona_dziennik`) dostają go jako jedyny argument i oddają HTML przez `zloz`.
"""

from __future__ import annotations

import datetime
import sqlite3
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from automat import dziennik, harmonogram, strona_cykl, strona_szablon as sz, teczka
from automat import stan as st
from automat.strona import POWODY_ODRZUTU

STANY_CZEKA = (
    st.DECYZJA,
    st.CV_GOTOWE,
    st.PROBA,
    st.ZATRZYMANA,
    st.CZEKA,
)  # tu decyzję podejmuje właściciel
STANY_WYSLANE = (st.WYSLANA, st.WYSLANA_NIEPOTW)
STANY_W_PRACY = (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU)
STANY_W_WYSYLCE = (st.DO_WYSYLKI, st.W_WYSYLCE)


@dataclass
class Widok:
    """Wszystko, czego strona potrzebuje do złożenia odpowiedzi na jedno żądanie GET."""

    kon: object
    s: st.Stan
    zn: str
    aktywna: bool = True
    dzis: datetime.date = field(default_factory=lambda: datetime.date.today())  # noqa: DTZ011
    okno: str = "dzis"
    dzien: str = ""  # „dzis” na `/oferty?dzien=dzis`: tylko oferty znalezione dziś
    # Dzisiejsza data w Europe/Warsaw (serwer może chodzić w UTC); z nią porównuje się dzień znalezienia oferty.
    dzis_warszawa: datetime.date = field(
        default_factory=lambda: (
            datetime.datetime.now(strona_cykl.STREFA).date()
            if strona_cykl.STREFA is not None
            else datetime.date.today()
        )
    )

    def __post_init__(self) -> None:
        try:  # tabele dziennika zakłada cykl; przy pustej bazie (pierwsze uruchomienie) powstają tu
            self.s.w_zamku(lambda db: db.executescript(dziennik.SCHEMAT))
        except sqlite3.OperationalError:  # baza tylko do odczytu (--na-sucho)
            pass

    @property
    def token(self) -> str:
        return self.kon["strona.token"]

    @property
    def powody(self) -> list:
        return self.kon.dane.get("powody_odrzutu") or POWODY_ODRZUTU

    @property
    def poziom(self) -> int:
        return self.kon.poziom

    @cached_property
    def z_panelu(self) -> bool:
        """Czy `[wysylka] z_panelu` włącza przyciski wysyłki także poniżej poziomu 2 (z pliku, raz na żądanie)."""
        return self.kon.z_panelu

    @property
    def milczenie(self) -> int:
        return int(self.kon["wysylka"]["milczenie_min"])

    @property
    def wyniki(self) -> Path:
        return Path(self.kon["sciezki.wyniki"]).expanduser()

    @cached_property
    def spis_teczek(self) -> dict[Path, dict]:
        return teczka.spis(self.wyniki)

    @cached_property
    def teczki_ofert(self) -> dict[tuple[int, int], Path]:
        return teczka.indeks(self.wyniki, spis=self.spis_teczek)

    def aplikacje(self, stany: tuple) -> list:
        """Aplikacje w podanych stanach, najnowsze zmiany pierwsze."""
        wynik = [a for x in stany for a in self.s.aplikacje(x)]
        return sorted(wynik, key=lambda a: a["zmieniono"], reverse=True)

    def dzisiaj(self, a: dict) -> bool:
        return a["zmieniono"][:10] == self.dzis.isoformat()

    @cached_property
    def ostatni_cykl(self) -> dict | None:
        try:
            return self.s.w_zamku(dziennik.ostatni_cykl)
        except sqlite3.OperationalError:
            return None

    def ostatni_start_szukania(self) -> datetime.datetime | None:
        """Ostatni udany start szukania z `harmonogram_stan` (lub tabeli `cykle`, krok czujka) albo None."""
        try:
            return self.s.w_zamku(harmonogram.odczytaj_ostatni_start_db)
        except sqlite3.OperationalError:
            return None

    @cached_property
    def nastepne_szukanie(self) -> tuple[datetime.datetime, bool]:
        return harmonogram.nastepne_szukanie(
            harmonogram.odczytaj_z_pliku(self.kon), self.ostatni_start_szukania()
        )

    def _stan_automatu(self) -> str:
        c = self.ostatni_cykl
        if not c:
            return "ok"
        if c.get("bledy"):
            return "error"
        if "ostrzezenie" in (c.get("kroki") or {}).values():
            return "warn"
        return "ok"

    @cached_property
    def pytania_ofert(self) -> list[dict]:
        from automat import baza_pytania_lista as bpl

        return bpl.zbierz(self.s, self.wyniki, teczki=self.teczki_ofert)

    @cached_property
    def kolejka_pytan(self) -> dict:
        from automat import zbiorcze_kolejka as zk  # noqa: PLC0415

        return zk.zbierz(self.s, self.wyniki, teczki=self.teczki_ofert, oferty=self.pytania_ofert)

    @cached_property
    def _dane_ramy(self) -> dict:
        """Liczniki menu, godziny szukania, stan automatu i wskaźnik cyklu."""
        ostatnie = strona_cykl.godzina(self.ostatni_cykl["cykl"]) if self.ostatni_cykl else ""
        ostatnie_skan = strona_cykl.skrot_czasu(self.ostatni_cykl["cykl"]) if self.ostatni_cykl else ""
        cel, juz_pora = self.nastepne_szukanie
        nastepne = "przy najbliższym uruchomieniu" if juz_pora else cel.strftime("%H:%M")
        katalog = Path(self.kon["sciezki.stan_db"]).expanduser().parent
        cykl = self.s.w_zamku(lambda db: strona_cykl.wskaznik(db, katalog))
        from automat import oferty_liczniki as ol, zbiorcze_kolejka as zk  # noqa: PLC0415

        liczniki = ol.policz(self)
        otwarte = zk.otwarte(self.kolejka_pytan["pozycje"])
        pytania = sum(any(o["stan"] != st.CV_GOTOWE for o in p["oferty"]) for p in otwarte)
        return {
            # jedna funkcja liczenia dla menu, nagłówka Dziś, kafelków i zakładek /oferty
            "liczniki": {
                "pulpit": liczniki["do_decyzji_dzis"],
                "wyslane": liczniki["wyslane"],
                "baza": len(otwarte),
            },
            "pytania": pytania,
            "stan_automatu": self._stan_automatu(),
            "ostatnie": ostatnie,
            "ostatnie_skanowanie": ostatnie_skan,
            "nastepne": nastepne,
            "wskaznik": cykl.tekst if cykl else "",
            "trwa": bool(cykl and cykl.trwa),
        }

    def dane_ramy(self) -> dict:
        return self._dane_ramy

    def zloz(self, tytul: str, aktywny: str, tresc: str) -> str:
        """Pełna strona w ramie aplikacji z licznikami w menu i godzinami szukania na górze."""
        d = self.dane_ramy()
        return sz.szkielet(
            tytul,
            aktywny,
            tresc,
            self.token,
            self.dzis,
            d["liczniki"],
            d["ostatnie"],
            d["nastepne"],
            d["wskaznik"],
            d["trwa"],
            agent_aktywny=self.aktywna,
            stan_automatu=d["stan_automatu"],
        )
