"""Koordynacja równoległych kroków cyklu: arbiter modelu lokalnego z priorytetem, sygnalizacja i czasy pracy/czekania."""

from __future__ import annotations

import heapq
import threading
import time
import tomllib
from contextlib import contextmanager
from pathlib import Path

from automat import cykl_postep, konfiguracja
from automat.cykl_linkedin import miejsce_miedzy_procesami
from czujka.pula_linkedin import PulaLinkedin

PRIORYTET_WYMOGI = 0
PRIORYTET_ODSIEW = 1


class KolejkaModeluLokalnego:
    """Jedno miejsce dostępu do lokalnego modelu (llama.cpp -np 1) z pierwszeństwem kroku wymogów nad odsiewem."""

    def __init__(self, zegar=time.monotonic):
        self._zegar = zegar
        self._cond = threading.Condition()
        self._zajety = False
        self._kolejka: list[tuple[int, int]] = []
        self._seq = 0
        self.aktywne = 0
        self.maks_rownoleglych = 0
        self.wywolania = 0

    def ile_czeka(self) -> int:
        with self._cond:
            return len(self._kolejka)

    @contextmanager
    def zajmij(self, priorytet: int):
        """Blokuje wyłączny dostęp do modelu lokalnego i zwraca czas czekania w sekundach."""
        start = self._zegar()
        with self._cond:
            if not self._zajety and not self._kolejka:
                self._zajety = True
            else:
                self._seq += 1
                bilet = (int(priorytet), self._seq)
                heapq.heappush(self._kolejka, bilet)
                while self._zajety or self._kolejka[0] != bilet:
                    self._cond.wait()
                heapq.heappop(self._kolejka)
                self._zajety = True
            self.aktywne += 1
            if self.aktywne > self.maks_rownoleglych:
                self.maks_rownoleglych = self.aktywne
            self.wywolania += 1
        czekal_s = max(0.0, self._zegar() - start)
        try:
            yield czekal_s
        finally:
            with self._cond:
                self.aktywne -= 1
                self._zajety = False
                self._cond.notify_all()


class KoordynatorCyklu:
    """Wspólny stan równoległej fazy cyklu: powiadomienia między krokami, priorytet nowych ofert i żywy postęp."""

    def __init__(
        self,
        cykl_id: str,
        *,
        katalog_postepu: Path | None = None,
        na_sucho: bool = False,
        zegar=time.monotonic,
        max_id_przed: dict[int, int] | None = None,
    ):
        self.cykl_id = cykl_id
        self.katalog_postepu = None if na_sucho else katalog_postepu
        self.na_sucho = na_sucho
        self.zegar = zegar
        self.arbiter = KolejkaModeluLokalnego(zegar=zegar)
        # Jedna pula zapytań LinkedIna dla czujki i dociągania opisów (liczby ustawia czujka.toml przed biegiem).
        self.zamek_linkedin = PulaLinkedin()
        if self.katalog_postepu is not None:  # pisanie CV obok cyklu bierze te same miejsca (`cykl_linkedin.dla_adresu`)
            pula, katalog = self.zamek_linkedin, self.katalog_postepu
            pula.miejsce_procesow = lambda: miejsce_miedzy_procesami(katalog, lambda: pula.naraz, stop=lambda: pula.zatrzymana)
        self.zamek_dziennika = threading.Lock()
        # Odczyt-sprawdzenie-zapis kolumn oferty wspólnych dla kanału, oceny i drugiego sprawdzenia.
        self.zamek_oferty = threading.RLock()
        # Oferty, którym zwiad kanału padł w tym cyklu: NIEOCENIONA czeka do następnego cyklu, odsiew ich nie bierze.
        self.kanal_do_ponowienia: set[tuple[int, int]] = set()
        self.max_id_przed: dict[int, int] = dict(max_id_przed or {})
        # Wersja koszyków z kroku oceny: oferta z ⚠️/❌ policzona na starszej wersji czeka na drugie sprawdzenie.
        self.wersja_koszykow = ""

        self._przerwany = threading.Event()
        self._cond = threading.Condition()
        self._wersja = 0
        self._zakonczone: dict[str, str] = {}
        self._aktywne: list[str] = []
        self._pobrane = 0
        self._sprawdzone = 0
        self._z_procentem = 0
        self._liczby_krokow: dict[str, dict] = {}

    def oznacz_kanal_do_ponowienia(self, tab: int, row_id: int) -> None:
        """Zapamiętuje ofertę z błędem zwiadu kanału w bieżącym cyklu (wołane pod `zamek_oferty`, przed zapisem)."""
        self.kanal_do_ponowienia.add((int(tab), int(row_id)))

    def czy_z_tego_cyklu(self, tab: int, row_id: int) -> bool:
        """Prawda, gdy oferta została dopisana do magazynu w trakcie bieżącego cyklu."""
        return int(row_id) > int(self.max_id_przed.get(int(tab), 0))

    def _zapisz_postep_pod_zamkiem(self) -> None:
        if self.katalog_postepu is None:
            return
        cykl_postep.zapisz(
            self.katalog_postepu,
            self.cykl_id,
            pobrane=self._pobrane,
            sprawdzone=self._sprawdzone,
            z_procentem=self._z_procentem,
            aktywne_kroki=list(self._aktywne),
            kroki=dict(self._liczby_krokow),
        )

    def rozpocznij_krok(self, krok: str) -> None:
        from automat import limit_konta  # noqa: PLC0415 — limit_konta wymaga bramy modelu

        limit_konta.zacznij_krok()  # odmowy bramy w tym wątku liczą się do tego kroku
        with self._cond:
            if krok not in self._aktywne:
                self._aktywne.append(krok)
            self._liczby_krokow[krok] = {"stan": "trwa", "liczba": 0}
            self._zapisz_postep_pod_zamkiem()

    def zakoncz_krok(self, krok: str, status: str) -> None:
        with self._cond:
            self._zakonczone[krok] = status
            if krok in self._aktywne:
                self._aktywne.remove(krok)
            wpis = self._liczby_krokow.setdefault(krok, {"liczba": 0})
            wpis["stan"] = status
            self._wersja += 1
            self._zapisz_postep_pod_zamkiem()
            self._cond.notify_all()

    def oznacz_prace(self, krok: str, trwa: bool) -> None:
        """Krok pracujący z przerwami obok pozostałych (pisanie CV): pokazuje w żywym postępie, czy teraz pracuje."""
        with self._cond:
            if trwa and krok not in self._aktywne:
                self._aktywne.append(krok)
            elif not trwa and krok in self._aktywne:
                self._aktywne.remove(krok)
            self._zapisz_postep_pod_zamkiem()

    def przerwij(self) -> None:
        """Cykl jest przerywany: budzi kroki czekające na serwer i nie pozwala im brać kolejnych ofert."""
        self._przerwany.set()
        with self._cond:
            self._cond.notify_all()

    def przerwany(self) -> bool:
        return self._przerwany.is_set()

    def odczekaj(self, sekundy: float) -> None:
        """Czeka podany czas albo krócej, gdy cykl zostanie przerwany."""
        self._przerwany.wait(sekundy)

    def ustaw_czekanie(self, krok: str, powod: str) -> None:
        """Zapisuje do żywego postępu, na co czeka krok; pusty `powod` kończy czekanie."""
        with self._cond:
            self._liczby_krokow.setdefault(krok, {"stan": "trwa", "liczba": 0})["czeka"] = powod
            self._zapisz_postep_pod_zamkiem()

    def zakonczony(self, krok: str) -> bool:
        with self._cond:
            return krok in self._zakonczone

    def status_kroku(self, krok: str) -> str | None:
        with self._cond:
            return self._zakonczone.get(krok)

    def wszystkie_zakonczone(self, kroki: tuple[str, ...]) -> bool:
        with self._cond:
            return all(k in self._zakonczone for k in kroki)

    def ktorys_padl(self, kroki: tuple[str, ...]) -> bool:
        with self._cond:
            return any(self._zakonczone.get(k) in ("blad", "zalezny") for k in kroki)

    def powiadom_nowe(self, krok: str, *, pobrane: int = 0, sprawdzone: int = 0, z_procentem: int = 0, liczba: int = 0) -> None:
        with self._cond:
            self._pobrane += int(pobrane)
            self._sprawdzone += int(sprawdzone)
            self._z_procentem += int(z_procentem)
            if liczba:
                wpis = self._liczby_krokow.setdefault(krok, {"stan": "trwa", "liczba": 0})
                wpis["liczba"] = int(wpis.get("liczba", 0)) + int(liczba)
            self._wersja += 1
            self._zapisz_postep_pod_zamkiem()
            self._cond.notify_all()

    def wersja(self) -> int:
        with self._cond:
            return self._wersja

    def czekaj_na_zmiane(self, od_wersji: int, poprzedniki: tuple[str, ...], *, timeout: float = 0.5) -> tuple[bool, float]:
        """Czeka aż pojawi się nowa oferta albo wszystkie poprzedniki zakończą pracę.

        Zwraca `(czy_kontynuowac, czas_czekania_s)`. Gdy poprzedniki skończyły i nic nowego się nie pojawiło,
        zwraca `(False, czas_czekania_s)`.
        """
        start = self.zegar()
        with self._cond:
            while not self.przerwany() and self._wersja == od_wersji and not all(k in self._zakonczone for k in poprzedniki):
                self._cond.wait(timeout=timeout)
            kontynuuj = not self.przerwany() and (self._wersja != od_wersji or not all(k in self._zakonczone for k in poprzedniki))
        return kontynuuj, max(0.0, self.zegar() - start)

    def wyczysc_postep(self) -> None:
        with self._cond:
            if self.katalog_postepu is not None:
                cykl_postep.wyczysc(self.katalog_postepu)
            self.katalog_postepu = None  # kończące się pisanie CV nie odtwarza pliku po zamknięciu równoległej części

    def zapisz_wynik_kroku(
        self,
        cykl,
        wyniki_krokow: dict,
        krok: str,
        status: str,
        kod,
        uwagi: str,
        czas_pracy: float,
        czas_czekania: float,
    ) -> None:
        """Zapisuje wynik kroku do Dziennika natychmiast po jego zakończeniu, potem budzi kroki zależne.

        Krok, któremu brama odmówiła dostawcy do terminu limitu konta, kończy się stanem „czeka na limit”.
        """
        from automat import limit_konta  # noqa: PLC0415

        status, kod, uwagi = limit_konta.wynik_kroku(status, kod, uwagi)
        pelne_uwagi = formatuj_czasy(uwagi, czas_pracy, czas_czekania)
        with self.zamek_dziennika:
            if krok not in wyniki_krokow:
                wyniki_krokow[krok] = (status, kod, pelne_uwagi, czas_pracy, czas_czekania)
                cykl.statusy[krok] = status
                cykl.zapisz(
                    krok,
                    status,
                    kod,
                    czas_pracy + czas_czekania,
                    pelne_uwagi,
                    czas_pracy_s=czas_pracy,
                    czas_czekania_s=czas_czekania,
                )
        self.zakoncz_krok(krok, status)


def blad_kroku(exc: BaseException) -> tuple[int, str]:
    """Kod wyjścia (2 dla błędów konfiguracji, 1 dla pozostałych) i opis wyjątku kroku."""
    tekst = str(exc).strip()
    if isinstance(exc, SystemExit):
        opis = tekst or f"SystemExit({exc.code})"
        kod = 2 if "konfiguracji" in opis.casefold() else 1
        return kod, opis
    if isinstance(exc, (konfiguracja.BladKonfiguracji, tomllib.TOMLDecodeError)):
        return 2, f"{type(exc).__name__}: {tekst}"
    return 1, f"{type(exc).__name__}: {tekst}" if tekst else type(exc).__name__


def formatuj_czasy(uwagi: str, czas_pracy_s: float, czas_czekania_s: float) -> str:
    """Dopisuje do uwag kroku czytelny rozdział na czas pracy i czas czekania."""
    czasy = f"praca: {round(max(0.0, czas_pracy_s))} s, czekanie: {round(max(0.0, czas_czekania_s))} s"
    tekst = str(uwagi or "").strip()
    return f"{tekst}; {czasy}" if tekst else czasy
