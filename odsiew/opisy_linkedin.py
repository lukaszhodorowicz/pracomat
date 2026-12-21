"""Opis oferty z LinkedIna dla dociągania w odsiewie: ten sam adres, parser i pula zapytań co czujka, limit na bieg, stop po blokadzie.

Wiersze z LinkedIna zapisane bez opisu (regresja e3d7c28: przerwana lista czujki pomijała strony ogłoszeń) dostają
opis z publicznej strony ogłoszenia `jobs-guest/jobs/api/jobPosting/<numer>`, tym samym kodem co czujka. Bez zalewania:
najwyżej `LIMIT_NA_BIEG` zapytań w jednym biegu odsiewu. Zapytania idą przez pulę LinkedIna (`czujka.pula_linkedin`):
w równoległym cyklu wspólną z czujką (`zamek`), w osobnym procesie odsiewu jedną na wszystkie tabele (`bieg_procesu`), a
poza nimi własną z `[portale.linkedin]` czujka.toml. Po sukcesie nie ma przerwy, odmowa wraca po `przerwa_po_odmowie_s`,
a `odmow_pod_rzad` odmów pod rząd kończy LinkedIna do następnego cyklu. Cykl po kolei przekazuje zatrzymanie i miary
zapytań między procesami czujki i odsiewu plikiem JSON (`bieg_procesu`).
"""

from __future__ import annotations

import json
import re
import time
from contextlib import contextmanager
from pathlib import Path

from czujka.http import BladHttp, Blokada, Http
from czujka.pula_linkedin import PulaLinkedin, Statystyki, ustawienia_z_pliku
from odsiew.oferta_rekord import zrodlo_wiersza
from odsiew.wzorce import DOMYSLNE_PROGI
from czujka.posrednik import plik_konfiguracji, posrednik_dla_adresu
from czujka.zrodla.linkedin import BAZA_OFERTA, NAGLOWKI
from czujka.zrodla.linkedin_parser import parsuj_oferte, sciana_logowania

LIMIT_NA_BIEG = DOMYSLNE_PROGI["limit_opisow_linkedin"]
NUMER_Z_ADRESU = re.compile(r"linkedin\.com/jobs/view/(?:[^/?#]*-)?(\d+)")


def numer_oferty(row: dict) -> str:
    """Numer oferty LinkedIna z `Job ID` albo z adresu `/jobs/view/…`; wiersz spoza LinkedIna to pusty napis."""
    m = NUMER_Z_ADRESU.search(str(row.get("Job URL") or ""))
    if not m:
        return ""
    jid = str(row.get("Job ID") or "").strip()
    return jid if jid.isdigit() else m.group(1)


def przez_pule(row: dict) -> bool:
    """Czy dane oferty przychodzą z LinkedIna, więc tempo ustala pula: odsiew nie dokłada przerwy po udanym pobraniu."""
    return bool(numer_oferty(row)) or zrodlo_wiersza(row) == "linkedin"


_PROCES: dict = {}  # pula i statystyki wspólne dla wszystkich tabel jednego procesu odsiewu


def plik_czujki(czujka: str | Path | None = None) -> Path | None:
    """czujka.toml z ustawieniami LinkedIna: wskazany przez cykl albo konto, potem plik procesu, na końcu ze zmiennych."""
    return plik_konfiguracji(czujka or _PROCES.get("czujka"))


@contextmanager
def bieg_procesu(plik: str | Path | None = None, czujka: str | Path | None = None):
    """Jedna pula i jedne statystyki LinkedIna na cały proces odsiewu.

    `czujka`: czujka.toml wybrany przez cykl (`--czujka`) albo konto (`sciezki.czujka`); z niego pula bierze
    `zapytan_naraz`, `przerwa_po_odmowie_s` i `odmow_pod_rzad`, a dociąganie pośrednika LinkedIna.
    `plik` (JSON cyklu po kolei): niepuste `zatrzymany` z czujki albo wcześniejszego odsiewu zatrzymuje pulę od startu,
    a na końcu plik dostaje `podsumowanie` tego procesu i aktualne `zatrzymany`.
    """
    toml = plik_czujki(czujka)
    pula, stat = PulaLinkedin.z_ustawien(ustawienia_z_pliku(toml)), Statystyki()
    if powod := odczytaj_bieg(plik).get("zatrzymany"):
        pula.zatrzymaj(str(powod))
    _PROCES.update(pula=pula, statystyki=stat, czujka=toml)
    try:
        yield
    finally:
        _PROCES.clear()
        if plik:
            zapisz_bieg(plik, stat.podsumowanie() if stat.zapytania else "", pula.zatrzymana)


def zapisz_bieg(plik: str | Path, podsumowanie: str, zatrzymany: str) -> None:
    Path(plik).write_text(json.dumps({"podsumowanie": podsumowanie, "zatrzymany": zatrzymany}, ensure_ascii=False), encoding="utf-8")


def odczytaj_bieg(plik: str | Path | None) -> dict:
    """Zawartość pliku `bieg_procesu`; brak pliku albo śmieci to pusty słownik."""
    try:
        dane = json.loads(Path(plik).read_text(encoding="utf-8")) if plik else {}
    except (OSError, ValueError):
        return {}
    return dane if isinstance(dane, dict) else {}


def uwagi_z_miarami(uwagi: str, podsumowanie: str) -> str:
    """Uwagi kroku do Dziennika z dopisanymi miarami zapytań LinkedIna (puste podsumowanie nic nie dopisuje)."""
    return "; ".join(filter(None, (uwagi, f"LinkedIn: {podsumowanie}" if podsumowanie else "")))


def wybierz_na_bieg(wiersze: list, limit: int, nr_biegu: int | None = None) -> list:
    """Kolejne `limit` wierszy po id, z przesunięciem co bieg (godzina), żeby wiersze bez szansy na opis (oferta zdjęta,
    404) nie zajmowały czołówki na zawsze: w ceil(n/limit) biegów każdy wiersz dostaje swoją próbę."""
    po_id = sorted(wiersze, key=lambda r: r["id"])
    if len(po_id) <= limit:
        return po_id
    nr = int(time.time() // 3600) if nr_biegu is None else nr_biegu
    start = (nr * limit) % len(po_id)
    return (po_id[start:] + po_id[:start])[:limit]


class PozaLimitem:
    """Dociągacz wiersza spoza wyboru na bieg: odmawia bez zapytania, więc wiersz czeka na swoją kolej w rotacji."""

    uzyte = 0

    def opis_z_dlugoscia(self, row: dict):
        return None, "BŁĄD limit zapytań LinkedIna na bieg", 0


class Dociagacz:
    """Pobiera opisy kolejnych wierszy w jednym biegu; pilnuje limitu i blokady."""

    def __init__(self, http=None, spij=None, limit: int = LIMIT_NA_BIEG, *, zamek=None, czujka=None):
        toml = plik_czujki(czujka)
        if http is None:  # własny klient idzie przez pośrednika LinkedIna z czujka.toml (puste = bezpośrednio)
            http = Http(odstep_s=0)
            http.ustaw_posrednika(posrednik_dla_adresu(BAZA_OFERTA, toml))
        self.http = http
        self.spij, self.limit = spij or (lambda s: time.sleep(s)), limit  # przerwa po odmowie; `time.sleep` z chwili wywołania
        # wspólna pula cyklu, pula procesu odsiewu albo własna z czujka.toml (bez pliku: wartości domyślne)
        self.pula = zamek if zamek is not None else (_PROCES.get("pula") or PulaLinkedin.z_ustawien(ustawienia_z_pliku(toml)))
        self.statystyki = Statystyki() if zamek is not None else _PROCES.get("statystyki") or Statystyki()
        self.uzyte, self.stop = 0, ""

    def opis(self, row: dict):
        """(tekst opisu, 'opis') albo (None, powód zaczynający się od „BŁĄD”)."""
        opis, info, _ = self.opis_z_dlugoscia(row)
        return opis, info

    def podsumowanie(self) -> str:
        """Miary zapytań do Dziennika; pusty napis, gdy żadne zapytanie nie wyszło."""
        return self.statystyki.podsumowanie() if self.statystyki.zapytania else ""

    def opis_z_dlugoscia(self, row: dict):
        """Opis, komunikat i liczba znaków pobranej strony."""
        if self.stop:
            return None, f"BŁĄD LinkedIn wstrzymany w tym biegu ({self.stop})", 0
        if self.uzyte >= self.limit:
            return None, "BŁĄD limit zapytań LinkedIna na bieg", 0
        nr = numer_oferty(row)
        if not nr:
            return None, "BŁĄD brak numeru oferty LinkedIna", 0
        self.uzyte += 1

        def zapytanie():
            return self.http.tekst(
                BAZA_OFERTA + nr, naglowki=NAGLOWKI, puste_404=True, odrzuc=sciana_logowania, odstep_s=0, blokada_od_razu=True,
            )  # fmt: skip

        try:
            tresc = self.pula.wykonaj(zapytanie, rodzaj="opis", czekaj=self.spij, stat=self.statystyki)
        except (Blokada, BladHttp) as e:
            self.stop = str(e)[:80]
            return None, f"BŁĄD LinkedIn: {self.stop}", 0
        return parsuj_oferte(tresc)["opis"], "opis", len(tresc or "")
