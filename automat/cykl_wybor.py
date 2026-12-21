"""Wybór i pisanie CV w trakcie równoległego cyklu (D-2026-12-16-05): oferta idzie do pisania zaraz po policzeniu procentu.

Reguły wyboru są te same co w kroku `wybor` (`uruchom.policz`), liczone na ofertach, których los jest już znany.
Oferta czeka tylko wtedy, gdy oferta jeszcze nieustalona może zmienić jej wynik:
- bliźniak bez procentu (ta sama firma i tytuł), bo do kolejki wejdzie lepszy z nich;
- firma, która z nieustalonymi ofertami przekracza `prog_masowy`; w trakcie pobierania firma dostaje najwyżej tyle CV,
  ile wolno jej przy wielu ofertach, bo liczby jej ofert jeszcze nie znamy;
- dzienny limit mniejszy niż liczba możliwych ofert: wtedy wybiera dopiero krok `wybor` na końcu, najlepsze z całości.
Cały wybór idzie pod jednym zamkiem, więc dwa procenty zapisane w tej samej chwili dają jedno CV dla bliźniaków.
Krok `wybor` po ocenach dostaje listę wziętych ofert (`wybor_wziete.py`) i układa pełną kolejkę z powodami dla panelu.
"""

from __future__ import annotations

import threading
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from automat import agent_tokeny, bezpiecznik, blokada, dane as dane_mod, limit_konta, logowanie_chatgpt, potok_kolejnosc, stan as st
from automat import polityka_duplikatow, uruchom, wybor, wybor_bieg, wybor_trybu, wybor_wziete
from automat.cykl_nieustalone import STANY_PRZED_PISANIEM, nieustalone
from automat.dedup import firma_klucz, klucze_wiersza
from automat.konfiguracja import BEZ_LIMITU_CV, DOMYSLNE
from automat.kolejka_kryteria import ocena
from odsiew import log

KROKI_OCEN = ("czujka", "odsiew", "pytania_trybu", "kanal", "wymogi", "ocena")
PLIK_WZIETYCH = "wziete-w-cyklu.json"
CO_ILE_S = 30
POWOD_LIMITU = "limit dnia:"


def gotowe_do_pisania(wynik: dict, czekaja: list[dict], wziete, kon, zuzyte: int, pobieranie: bool) -> list[dict]:
    """Oferty z kolejki, których nie zmieni już żadna nieustalona oferta; od najwyższego procentu."""
    limit = kon.dane["limit_cv_dziennie"]
    kolejka = kon.dane.get("kolejka", {})
    mozliwe = len(wynik["kolejka"]) + len(czekaja) + sum(o["powod"].startswith(POWOD_LIMITU) for o in wynik["pominiete"])
    if mozliwe > max(limit - zuzyte, 0) or (pobieranie and limit < BEZ_LIMITU_CV):
        return []  # liczba możliwych ofert przekracza limit albo nie jest jeszcze znana: najlepsze wybierze koniec cyklu
    aktywne = polityka_duplikatow.klucze(kon.dane, "kolejka_dnia")

    def klucze(o):
        return polityka_duplikatow.pasujace(klucze_wiersza(o["job_id"], o["url"], o["firma"], o["tytul"]), aktywne)

    klucze_czekajacych = set().union(*(klucze(o) for o in czekaja))
    czekaja_firmy = Counter(firma_klucz(o["firma"]) for o in czekaja)
    w_oknie = Counter(firma_klucz(o["firma"]) for o in (*wynik["kolejka"], *wynik["pominiete"]))
    prog, na_firme = kon.dane["prog_masowy"], kolejka.get("limit_dzienny_masowego", DOMYSLNE["kolejka"]["limit_dzienny_masowego"])
    z_firmy = Counter(firma_klucz(o["firma"]) for o in wynik["kolejka"] if (o["tab"], o["id"]) in wziete)
    gotowe = []
    for o in sorted(wynik["kolejka"], key=ocena, reverse=True):
        firma = firma_klucz(o["firma"])
        if (o["tab"], o["id"]) in wziete or klucze(o) & klucze_czekajacych:
            continue
        if w_oknie[firma] + czekaja_firmy[firma] > prog and (czekaja_firmy[firma] or pobieranie):
            continue
        if pobieranie and z_firmy[firma] >= na_firme:
            continue
        z_firmy[firma] += 1
        gotowe.append(o)
    return gotowe


class WyborWCyklu:
    """Dwa wątki obok kroków ocen: `wybieraj` po każdej zmianie, `pisz` jedno CV naraz (poziom 2 i wyżej)."""

    def __init__(self, cykl, magazyn, koord, *, pisz_fn=None, zatrzymaj_fn=None):
        self.cykl, self.kon, self.magazyn, self.koord = cykl, cykl.kon, magazyn, koord
        self.wziete: dict[tuple[int, int], dict] = {}
        self.napisane = 0
        self._pisz = pisz_fn or self._potok_oferty
        self._zatrzymaj = zatrzymaj_fn or wybor_trybu.zatrzymaj
        self._zamek = threading.RLock()
        self._pokaz = wybor_bieg.BiegWTrakcie()
        self._sprawdzone: set[tuple[int, int]] = set()
        self._bez_pisania = self._zamkniety = False
        self._watki: list[threading.Thread] = []

    def pisze(self) -> bool:
        """Poziom 1 pisze tylko po kliknięciu; model lokalny jako dostawca ma jedno miejsce, więc pisanie czeka na koniec ocen."""
        return self.kon.poziom >= 2 and self.kon["modele"]["dostawca"] != "ollama"

    def start(self, start_watku) -> None:
        self._watki.append(start_watku("wybor", lambda: self._bezpiecznie(self.wybieraj)))
        if self.pisze():
            self._watki.append(start_watku("potok", lambda: self._bezpiecznie(self.pisz)))

    def _bezpiecznie(self, praca) -> None:
        """Błąd wyboru w trakcie cyklu nie psuje ocen: resztę wybierze krok `wybor`, który zapisze go w Dzienniku."""
        try:
            praca()
        except (Exception, SystemExit) as e:  # noqa: BLE001
            log(f"[wybór] przerwany do końca ocen: {type(e).__name__}: {str(e)[:160]}")

    @contextmanager
    def _stan(self):
        stan = st.Stan(
            self.kon["sciezki.stan_db"], self.kon.poziom, wyniki=self.kon["sciezki.wyniki"],
            dane=dane_mod.katalog(self.kon["sciezki"], self.kon["sciezki.repo"]),
        )
        try:
            yield stan
        finally:
            stan.zamknij()

    def _koniec(self) -> bool:
        return self._zamkniety or self.koord.przerwany() or self.koord.wszystkie_zakonczone(KROKI_OCEN)

    def _gotowe(self, stan) -> list[dict]:
        """Przegląd pod zamkiem: wybór na ustalonych ofertach, pokazanie nowych w panelu i pytania o tryb pracy."""
        if self.koord.ktorys_padl(KROKI_OCEN):
            return []  # po błędzie kroku o dalszych ofertach decyduje krok `wybor`, jak przy liczeniu po kolei
        pobieranie = not self.koord.zakonczony("czujka")
        dzien = wybor.dzien_kolejki(self.kon)
        czekaja = nieustalone(self.magazyn, self.kon, self.koord, stan.stany(), dzien)
        klucze = {(o["tab"], o["id"]) for o in czekaja} - set(self.wziete)
        oferty, reszta = uruchom.wejscie(self.kon, self.magazyn, stan, dzien, self.wziete)
        surowe = {(o["tab"], o["id"]): o for o in oferty}
        # Ślad Langfuse zapisuje pełny wybór na końcu cyklu, nie każdy przegląd.
        wynik = wybor.wybierz.bez_sladu([o for k, o in surowe.items() if k not in klucze], **reszta)
        gotowe = gotowe_do_pisania(
            wynik, [o for o in czekaja if (o["tab"], o["id"]) in klucze], self.wziete, self.kon, reszta["zuzyte_dzis"], pobieranie,
        )
        self._pokaz.dopisz(stan, wynik, gotowe)
        if self.kon.poziom < 2:
            return gotowe
        return [
            {**surowe[(o["tab"], o["id"])], "procent": ocena(o)} for o in gotowe
            if (o["tab"], o["id"]) in self._sprawdzone or self._wolna(stan, surowe[(o["tab"], o["id"])], dzien)
        ]

    def _wolna(self, stan, o: dict, dzien) -> bool:
        """Czy tryb pracy pozwala pisać; pytanie do właściciela powstaje od razu i zajmuje miejsce oferty w kolejce."""
        tab, wiersz = klucz = (o["tab"], o["id"])
        if stan.stan_wiersza(tab, wiersz) not in STANY_PRZED_PISANIEM:
            return False
        if powod := self._zatrzymaj(self.kon, self.magazyn, stan, stan.wyniki, o, "automat", dzis=dzien):
            if powod == wybor_trybu.PYTANIE:
                self.wziete[klucz] = o
            return False
        self._sprawdzone.add(klucz)
        return True

    def przejrzyj(self) -> None:
        with self._zamek, self._stan() as stan:
            if not self._zamkniety:
                self._gotowe(stan)

    def zamknij(self) -> None:
        """Koniec wybierania w trakcie cyklu, zanim zamknie się wspólny magazyn; zaczęte CV pisze się dalej."""
        with self._zamek:
            self._zamkniety = True

    def nastepna(self) -> tuple[int, int] | None:
        """Następna oferta do pisania: decyzja właściciela, potem najwyższy procent spośród czekających."""
        with self._zamek, self._stan() as stan:
            if self._zamkniety or self.koord.ktorys_padl(KROKI_OCEN):
                return None
            czekaja = potok_kolejnosc.wybrane_z_procentem(stan)
            if czekaja and agent_tokeny.czy_decyzja_wlasciciela(czekaja[0][0], stan):
                return czekaja[0][1]
            gotowe = self._gotowe(stan)
            if czekaja and (not gotowe or czekaja[0][2] >= gotowe[0]["procent"]):
                return czekaja[0][1]  # wybrana wcześniej, jeszcze nie zaczęta (np. serwer był zajęty)
            for o in gotowe:
                klucz = (o["tab"], o["id"])
                o = {k: v for k, v in o.items() if k != "procent"}
                if not self._wolna(stan, o, wybor.dzien_kolejki(self.kon)):
                    continue  # stan albo tryb zmienił się od przeglądu
                stan.przejdz(*klucz, st.WYBRANA, "automat", f"kolejka dnia (poziom {stan.poziom})", o)
                self.wziete[klucz] = o
                return klucz
        return None

    def wybieraj(self) -> None:
        """Przegląd po każdej zmianie w cyklu: oferta po procencie jest w panelu bez czekania na resztę."""
        while not self._koniec():
            wersja = self.koord.wersja()
            self.przejrzyj()
            self.koord.czekaj_na_zmiane(wersja, KROKI_OCEN)

    def pisz(self) -> None:
        """Pisze po jednym CV do końca ocen; zaczęte CV kończy, resztę kolejki bierze krok `potok`."""
        while not self._koniec() and not self._bez_pisania:
            wersja = self.koord.wersja()
            if self._przeszkoda():
                self._odczekaj()
                continue
            cel = self.nastepna()
            if cel is None:
                self.koord.czekaj_na_zmiane(wersja, KROKI_OCEN)
                continue
            self.koord.oznacz_prace("potok", True)
            try:
                self._pisz(*cel)
            finally:
                self.koord.oznacz_prace("potok", False)
            with self._stan() as stan:
                zostala = stan.stan_wiersza(*cel) == st.WYBRANA
            self.napisane += not zostala
            if zostala:
                self._odczekaj()  # potok oddał ofertę bez pracy: zajęty serwer, wylogowane konto albo bieg z kliknięcia

    def _przeszkoda(self) -> str:
        if logowanie_chatgpt.wylogowany(self.kon["modele"]["dostawca"]):
            return logowanie_chatgpt.BLOKADA
        if termin := limit_konta.termin(self.kon["modele"]["dostawca"]):
            return limit_konta.zdanie(termin, self.kon["modele"]["dostawca"])
        if blokada.zajeta(Path(self.kon["sciezki.stan_db"]).expanduser().parent / "potok.lock"):
            return "trwa pisanie z kliknięcia"
        return bezpiecznik.sprawdz(self.kon["potok"])

    def _odczekaj(self) -> None:
        for _ in range(CO_ILE_S * 2):
            if self._koniec():
                return
            self.koord.odczekaj(0.5)

    def _potok_oferty(self, tab: int, wiersz: int) -> None:
        from automat import cykl as cykl_mod  # noqa: PLC0415 — cykl ładuje równoległą część dopiero w biegu

        kod = cykl_mod.podproces(["automat.uruchom", "potok", "--config", str(self.cykl.a.config), "--oferta", f"{tab}/{wiersz}"])
        if kod:
            log(f"[potok] {tab}/{wiersz}: kod {kod}, resztę kolejki weźmie krok potok po ocenach")
            self._bez_pisania = True

    def argumenty_wyboru(self) -> list[str]:
        """Dodatkowe argumenty kroku `wybor`: plik z ofertami wziętymi w trakcie cyklu."""
        with self._zamek:
            if not self.wziete:
                return []
            plik = self.cykl.tmp / PLIK_WZIETYCH
            wybor_wziete.zapisz(plik, self.wziete)
        return ["--wziete-w-cyklu", str(plik)]

    def dokoncz(self) -> int:
        """Czeka na zaczęte CV i usuwa wynik pośredni, gdy zastąpił go pełny; zwraca liczbę ofert napisanych w trakcie."""
        for watek in self._watki:
            watek.join()
        if self._pokaz.ident is not None:
            with self._stan() as stan:
                self._pokaz.usun_zastapiony(stan)
        return self.napisane
