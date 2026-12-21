"""Części wspólne magazynu ofert: wyjątki, bramka zapisu statusu, mapa pól i klasa bazowa obu wejść (Baserow, SQLite).

Bramka `sprawdz_zapis` i kolejność kontroli w `ustaw_status` są tylko tutaj, więc oba wejścia
odmawiają tak samo. Wejście dostarcza odczyt i fizyczny zapis (`_zapisz_status`, `_zapisz_werdykt`,
`_dodaj`), a wspólne reguły (pusty status, tabela z listy, tylko-do-odczytu, lista pól werdyktu)
pilnuje klasa bazowa. Faza 1: WYSŁANE zawsze odmowa (zapisuje tylko wysyłka zlecona na stronie).
"""

from __future__ import annotations

import re

from odsiew.oferta_rekord import POLE_OFERTA_POLA

from automat.zapisy_wlasciciela import ZRODLO_STRONA, ZRODLO_WYSYLKA, opis_decyzji

# Klucz oferty w kodzie automatu -> nazwa kolumny w Baserow (tabele 625 i 624).
POLA_CZUJKI = {  # 13 kolumn, które wpisuje czujka (tak jak w tabeli 625)
    "tytul": "Job Title",
    "firma": "Company",
    "lokalizacja": "Location",
    "salary": "Salary",
    "seniority": "Seniority Level",
    "employment_type": "Employment Type",
    "posted": "Posted",
    "url": "Job URL",
    "job_id": "Job ID",
    "opis": "Job Description",
    "applicants": "Applicants",
    "job_function": "Job Function",
    "industry": "Industry type",
}
POLA_ODSIEWU = {  # wynik nocnego odsiewu: jedyne pola, które zapisuje `zapisz_werdykt`
    "triaz": "Triaż",
    "ocena": "Ocena wstępna",
    "powod_odsiewu": "Powód odsiewu",
    "kanal": "Kanał",
    "kanal_url": "Kanał URL",
    "research_szkic": "Research szkic",
    "kryteria": "Kryteria",
    "wymogi": "Wymogi",
    "dopasowanie": "Dopasowanie wymogów",
    "ocena_trybu": "Ocena trybu pracy",
}
# Stawka od/do: zł miesięcznie z cytatu stawki (czujka LinkedIna); w Baserow tylko tabela 625 ma te kolumny (liczby).
POLA_INNE = {"work_mode": "Work Mode", "pobrano": "Pobrano", "stawka_od": "Stawka od", "stawka_do": "Stawka do"}
POLE_STATUSU = "Status aplikacji"
POLA_WSZYSTKIE = {**POLA_CZUJKI, **POLA_ODSIEWU, **POLA_INNE}
# Pola oferty w kolejce wyboru (bez opisu, szkicu i trybu pracy).
POLA = {
    k: POLA_WSZYSTKIE[k]
    for k in (
        "firma tytul url job_id kanal kanal_url triaz ocena posted pobrano "
        "lokalizacja salary powod_odsiewu kryteria ocena_trybu"
    ).split()
}
# Pełny wiersz dla potoku CV (faza 2): opis, wynik odsiewu i tryb pracy.
POLA_PELNE = {
    **POLA,
    "dopasowanie": POLA_ODSIEWU["dopasowanie"],
    "wymogi": POLA_ODSIEWU["wymogi"],
    "opis": "Job Description",
    "research_szkic": "Research szkic",
    "work_mode": "Work Mode",
}
KLUCZE_WERDYKTU = tuple(k for k in POLA_ODSIEWU if k not in ("wymogi", "dopasowanie"))
# Kolumny, które wolno zapisać pakietowi odsiew/ (zapisz_odsiew): wynik odsiewu, dociągnięty opis
# (krok 0 i etap 3b), pola oferty etapu 1 (tylko SQLite) i status aplikacji (tylko ODRZUCONE albo POMINIĘTE, tylko na pusty).
KOLUMNY_ODSIEWU_SKRYPT = frozenset({"odsiew_skryptem"})
KOLUMNY_ODSIEWU = frozenset({*POLA_ODSIEWU.values(), POLA_CZUJKI["opis"], POLE_STATUSU, POLE_OFERTA_POLA}) | KOLUMNY_ODSIEWU_SKRYPT
ZRODLO_ODSIEWU = "odsiew"


class OdmowaZapisu(Exception):
    """Bramka magazynu odmówiła zapisu statusu."""


class BladMagazynu(Exception):
    """Nie da się odczytać albo zapisać magazynu (token, sieć, plik, odpowiedź)."""


def klucz_oferty(o: dict) -> str:
    """Klucz do wykrywania dubli: `job_id`, a gdy go brak (pracuj.pl) adres oferty; pusty, gdy brak obu."""
    return str(o.get("job_id") or "").strip() or str(o.get("url") or "").strip()


NAZWY_AGENTA_WYSYLKI = frozenset({"mac", "serwer", "wysylka"})


def czy_zrodlo_agenta_decyzji(zrodlo: str) -> bool:
    """Czy źródło należy do zewnętrznego agenta decyzji (`agent:<nazwa>`), z wyłączeniem agenta wysyłki."""
    s = str(zrodlo or "").strip()
    if not s.startswith("agent:"):
        return False
    nazwa = s[len("agent:") :].strip()
    return bool(nazwa) and nazwa.casefold() not in NAZWY_AGENTA_WYSYLKI


def sprawdz_zapis(status: str, zrodlo: str, auto_powody) -> None:
    """Bramka zapisu: WYSŁANE tylko z wysyłki zleconej na stronie; ODRZUCONE tylko ze strony, od agenta albo z powodu z listy."""
    s = " ".join(str(status or "").split())
    if not s:
        raise OdmowaZapisu("pusty status")
    prefiks = s.split(" ", 1)[0].casefold()
    if prefiks.startswith("wys"):
        # Faza 3: tylko wysyłka zlecona przez właściciela na stronie, z dopiskiem „automat” w nawiasie.
        if zrodlo == ZRODLO_WYSYLKA and re.search(r"\(.*\bautomat\b.*\)\s*$", s):
            return
        raise OdmowaZapisu(
            "WYSŁANE odmowa: zapisuje tylko wysyłka zlecona na stronie (źródło "
            f"{ZRODLO_WYSYLKA!r}) z dopiskiem „automat”; dostał źródło {zrodlo!r}"
        )
    if not prefiks.startswith("odrz"):
        raise OdmowaZapisu(
            f"adapter zapisuje w fazie 1 tylko ODRZUCONE, dostał: {s.split(' ', 1)[0]}"
        )
    if zrodlo == ZRODLO_STRONA or czy_zrodlo_agenta_decyzji(zrodlo):
        return
    m = re.search(r"\(auto:\s*(.*)\)\s*$", s)
    powod = m.group(1).strip() if m else ""
    if zrodlo == "automat" and powod and any(powod.startswith(p) for p in auto_powody):
        return
    raise OdmowaZapisu(
        f"ODRZUCONE odmowa: źródło {zrodlo!r} i powód {powod!r} spoza listy auto_odrzut_powody"
    )


def sprawdz_status_odsiewu(status: str) -> None:
    """Bramka statusu z odsiewu: wolno tylko ODRZUCONE i POMINIĘTE; WYSŁANE i każdy inny to odmowa."""
    prefiks = " ".join(str(status or "").split()).split(" ", 1)[0].casefold()
    if not (prefiks.startswith("odrz") or prefiks.startswith("pomi")):
        raise OdmowaZapisu(
            f"odsiew zapisuje tylko ODRZUCONE albo POMINIĘTE, dostał: {prefiks!r}"
        )


class BazaMagazynu:
    """Wspólny interfejs: kandydaci, wyslane, status, wiersz, ustaw_status, znane_klucze, dodaj_oferty, zapisz_werdykt, wiersze_odsiewu, zapisz_odsiew."""

    _kolumny_odsiewu = KOLUMNY_ODSIEWU - {POLE_OFERTA_POLA} - KOLUMNY_ODSIEWU_SKRYPT

    def __init__(self, kon, tylko_odczyt: bool = False):
        self.kon = kon
        self.tylko_odczyt = tylko_odczyt

    # --- odczyt: dostarcza wejście ---
    def kandydaci(self) -> list:
        """Oferty z pustym statusem aplikacji ze wszystkich tabel, z polami kolejki wyboru."""
        raise NotImplementedError

    def wyslane(self) -> list:
        """Wszystkie WYSŁANE ze wszystkich tabel (do wykrywania dubli)."""
        raise NotImplementedError

    def status(self, tab: int, wiersz: int) -> str:
        """Bieżący status aplikacji jednego wiersza (pusty tekst, gdy brak)."""
        raise NotImplementedError

    def wiersz(self, tab: int, wiersz: int) -> dict:
        """Pełny wiersz oferty dla potoku: pola kolejki plus opis, szkic researchu i tryb pracy."""
        raise NotImplementedError

    def znane_klucze(self) -> set:
        """Klucze (`klucz_oferty`) wszystkich ofert w magazynie, do pomijania dubli przy dopisywaniu."""
        raise NotImplementedError

    # --- zapis: fizyczne operacje dostarcza wejście ---
    def _zapisz_status(self, tab: int, wiersz: int, status: str, zrodlo: str) -> None:
        raise NotImplementedError

    def _wyczysc_status(self, tab: int, wiersz: int, obecny: str) -> None:
        raise NotImplementedError

    def _zapisz_werdykt(self, tab: int, wiersz: int, pola: dict) -> None:
        raise NotImplementedError

    def _dodaj(self, tab: int, oferty: list) -> None:
        raise NotImplementedError

    def _wiersze_odsiewu(self, tab: int, wyslane: bool) -> list:
        raise NotImplementedError

    def _zapisz_odsiew(self, tab: int, wpisy: list) -> int:
        raise NotImplementedError

    def wiersze_odsiewu(self, tab: int, wyslane: bool = False) -> list:
        """Wiersze jednej tabeli dla odsiewu, z kluczami jak kolumny Baserow i `id`.

        Domyślnie wiersze z pustym statusem aplikacji; `wyslane=True` daje WYSŁANE (bramka dubli).
        """
        self._sprawdz_tabele(tab)
        return self._wiersze_odsiewu(tab, wyslane)

    def zapisz_odsiew(self, tab: int, wpisy: list) -> int:
        """Zapis wyniku odsiewu: wpisy `{"id", <kolumna>: wartość}` tylko z KOLUMNY_ODSIEWU; zwraca liczbę pominiętych.

        Status aplikacji przechodzi bramkę `sprawdz_status_odsiewu`. Cały wpis trafia tylko do wiersza, który
        w chwili zapisu nadal ma pusty status: wiersz, który w trakcie biegu dostał status (np. WYSŁANE
        z ręcznej aplikacji), jest pomijany w całości, bez nadpisania statusu, triażu ani opisu.
        """
        self._sprawdz_zapis_dozwolony()
        self._sprawdz_tabele(tab)
        # Magazyn bez kolumn zapisu odsiewu skryptem (Baserow) pomija je; reszta wpisu idzie jak zwykle.
        bez = KOLUMNY_ODSIEWU_SKRYPT - self._kolumny_odsiewu
        wpisy = [{k: v for k, v in w.items() if k not in bez} for w in wpisy] if bez else wpisy
        for w in wpisy:
            obce = sorted(set(w) - self._kolumny_odsiewu - {"id"})
            if obce or "id" not in w:
                raise OdmowaZapisu(
                    f"wpis odsiewu z polami spoza listy albo bez id: {obce}"
                )
            if POLE_STATUSU in w:
                sprawdz_status_odsiewu(w[POLE_STATUSU])
        return self._zapisz_odsiew(tab, wpisy) if wpisy else 0

    def _sprawdz_tabele(self, tab: int) -> None:
        if tab not in self.kon.tabele:
            raise OdmowaZapisu(f"tabela {tab} nie jest na liście tabel magazynu")

    def _sprawdz_zapis_dozwolony(self) -> None:
        if self.tylko_odczyt:
            raise OdmowaZapisu("magazyn w trybie tylko do odczytu (--na-sucho)")

    def ustaw_status(self, tab: int, wiersz: int, status: str, zrodlo: str) -> None:
        """Zapisuje status po przejściu bramki; odmawia, gdy wiersz ma już jakikolwiek status."""
        sprawdz_zapis(status, zrodlo, self.kon.dane.get("auto_odrzut_powody", []))
        self._sprawdz_zapis_dozwolony()
        self._sprawdz_tabele(tab)
        obecny = self.status(tab, wiersz)
        if obecny:
            raise OdmowaZapisu(f"wiersz {tab}/{wiersz} ma już status: {obecny[:60]}")
        self._zapisz_status(tab, wiersz, status, zrodlo)

    def cofnij_odrzucenie(self, tab: int, wiersz: int, zrodlo: str) -> None:
        """Zdejmuje status „ODRZUCONE … (decyzja właściciela: strona, …)” po „Cofnij” na stronie; inny status to odmowa.

        Cofnąć można wyłącznie odrzucenie zapisane decyzją ze strony (źródło `ZRODLO_STRONA`); WYSŁANE i odrzucenia
        automatu (odsiew, auto-kanał) zostają. Wiersz bez statusu to nic do zrobienia.
        """
        if zrodlo != ZRODLO_STRONA:
            raise OdmowaZapisu(f"cofnięcie odrzucenia odmowa: tylko ze strony (źródło {ZRODLO_STRONA!r}), dostał {zrodlo!r}")
        self._sprawdz_zapis_dozwolony()
        self._sprawdz_tabele(tab)
        obecny = self.status(tab, wiersz)
        s = opis_decyzji(" ".join(str(obecny or "").split()))
        if not s:
            return
        if not (s.casefold().startswith("odrz") and ("decyzja właściciela" in s.casefold() or "decyzja agent:" in s.casefold())):
            raise OdmowaZapisu(f"wiersz {tab}/{wiersz}: cofnąć można tylko odrzucenie decyzją ze strony, jest: {s[:60]}")
        self._wyczysc_status(tab, wiersz, obecny)

    def zapisz_werdykt(self, tab: int, wiersz: int, werdykt: dict) -> None:
        """Zapisuje wynik odsiewu (triaż, ocena, powód, kanał, szkic); status aplikacji tą drogą nie przechodzi."""
        obce = sorted(set(werdykt) - set(KLUCZE_WERDYKTU))
        if obce:
            raise OdmowaZapisu(
                f"werdykt zawiera pola spoza listy {KLUCZE_WERDYKTU}: {obce}"
            )
        if not werdykt:
            raise OdmowaZapisu("pusty werdykt")
        self._sprawdz_zapis_dozwolony()
        self._sprawdz_tabele(tab)
        self._zapisz_werdykt(tab, wiersz, {k: "" if v is None else str(v) for k, v in werdykt.items()})

    @staticmethod
    def _nowe(oferty: list, znane: set) -> list:
        """Oferty, których klucza nie ma w `znane` (także powtórzone w paczce); bez klucza to BladMagazynu."""
        nowe = []
        for o in oferty:
            k = klucz_oferty(o)
            if not k:
                raise BladMagazynu("oferta bez job_id i bez adresu: nie da się wykryć dubla")
            if k not in znane:
                znane.add(k)
                nowe.append(o)
        return nowe

    def _dopisz(self, tab: int, oferty: list) -> int:
        """Odczyt znanych kluczy i zapis nowych; wejście z transakcją może to nadpisać jedną atomową operacją."""
        nowe = self._nowe(oferty, self.znane_klucze())
        if nowe:
            self._dodaj(tab, nowe)
        return len(nowe)

    def dodaj_oferty(self, oferty: list, tab: int | None = None) -> int:
        """Dopisuje oferty, których klucza (`job_id` albo adres) magazyn jeszcze nie zna; zwraca liczbę dopisanych.

        Status aplikacji nowej oferty jest zawsze pusty: statusy zapisuje wyłącznie `ustaw_status` (bramka).
        """
        self._sprawdz_zapis_dozwolony()
        cel = tab if tab is not None else self.kon.tabele[0]
        self._sprawdz_tabele(cel)
        return self._dopisz(cel, [{**o, "status": ""} for o in oferty])
