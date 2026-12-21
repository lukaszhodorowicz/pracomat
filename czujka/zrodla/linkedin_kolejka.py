"""Kolejka zadań biegu LinkedIna: `zapytan_naraz` wątków pobiera listy i opisy, a rozstrzyga jeden stały porządek stron.

Decyzja D-2026-12-17-02 (kolejność rund z D-2026-12-16-08 zostaje). Porządek stron to strona 1 każdej frazy w kolejności
`linkedin_frazy.kolejnosc_fraz`, potem strona 2 każdej frazy, która ma ciąg dalszy, itd. Z tego porządku wynikają trzy reguły:

1. Runda: lista strony r+1 rusza dopiero, gdy przyszły listy strony r wszystkich fraz (także wolne i ponawiane po odmowie).
2. Przyjęcie: dedup, filtry i koniec frazy liczą się strona po stronie w tym porządku, bez względu na to, która odpowiedź
   przyszła pierwsza. Opis wspólnej oferty należy więc do tej samej frazy co przy N = 1 i pobiera się raz.
3. Zapis: bezpieczniki grup, bufor, znaczniki i liczniki (`Bieg.zakoncz_strone`) idą w tym samym porządku.

Opisy przyjętych stron mają pierwszeństwo przed kolejną listą, więc przy jednym wątku kolejność zapytań jest dokładnie dawna.
Sieć idzie poza zamkiem, a reguły pod jednym zamkiem biegu. Błąd zapytania albo kodu kończy bieg na swojej pozycji
w porządku: wcześniejsze strony dochodzą do końca, późniejsze odpadają, jak przy N = 1. Odmowa (limit puli, budżet czasu)
kończy bieg od razu, a przyjęte strony oddają opisy, które już mają.
"""

from __future__ import annotations

import contextvars
import threading
from collections import deque
from dataclasses import dataclass, field

from automat.magazyn import BladMagazynu
from czujka.http import BladHttp, Blokada
from czujka.oferta import Wynik
from czujka.pula_linkedin import LinkedinZatrzymany


@dataclass(eq=False)
class Strona:
    """Jedna strona listy frazy w drodze do zapisu: odpowiedź, karty do opisów i wiersze z już pobranymi opisami."""

    grupa: str
    fraza: str
    nr: int
    poz: int = 0  # miejsce w porządku biegu
    lista: tuple | None = None  # (treść, karty) odpowiedzi, zanim strona zostanie przyjęta
    karty: list = field(default_factory=list)
    atrapa: int = 0
    koniec_frazy: bool = False
    blad_rezerwy: str = ""
    liczby: Wynik | None = None  # liczniki dedupu i filtrów tej strony; do wyniku biegu wchodzą przy zapisie strony
    wiersze: dict = field(default_factory=dict)  # indeks karty -> wiersz oferty
    przerwano: bool = False
    blad: str = ""  # błąd listy albo opisu karty `blad_karty`
    blad_karty: int = -1

    def gotowa(self) -> bool:
        return len(self.wiersze) == len(self.karty)


class Kolejka:
    """Wspólny stan wątków jednego biegu; reguły `przyjmij_liste` i `zakoncz_strone` (pod zamkiem) ma `linkedin_rundy.Bieg`."""

    def __init__(self, bieg, naraz: int):
        self.bieg = bieg
        self.naraz = max(1, int(naraz))
        self.cond = threading.Condition(threading.RLock())
        self.strony: list[Strona] = []  # wszystkie strony biegu w stałym porządku
        self.przyjete = self.zapisane = 0  # ile pierwszych stron przeszło przyjęcie i zapis
        self.listy: deque[Strona] = deque()  # strony bieżącej rundy, których listy nikt jeszcze nie wziął
        self.opisy: deque[tuple[Strona, int]] = deque()
        self.nastepna_runda: list[tuple[str, str]] = []
        self.bez_nowych_list = False
        self.w_toku = 0
        self.stop = False
        self.wtorny = ""  # opis zatrzymania z wątku, który trafił na pulę zatrzymaną przez kogoś innego
        self.wyjatek: BaseException | None = None
        self.wziete: list[tuple[str, int]] = []  # (fraza, strona) list w kolejności wzięcia z kolejki (do podglądu i testów)

    def przerwij(self, opis: str) -> None:
        """Pod zamkiem: pierwszy błąd biegu trafia do wyniku, bieg jest przerwany i nie bierze nowych zadań."""
        if not self.stop:
            self.bieg.w.bledy.append(opis)
            self.bieg.w.przerwany = True
        self.zatrzymaj()

    def zatrzymaj(self) -> None:
        self.stop = True
        self.cond.notify_all()

    def zaleglych_opisow(self) -> int:
        """Ile opisów czeka jeszcze na pobranie na stronach już przyjętych (do rezerwy budżetu)."""
        return sum(len(s.karty) - len(s.wiersze) for s in self.strony[self.zapisane:self.przyjete])

    def cos_po(self, strona: Strona) -> bool:
        """Czy w porządku biegu jest jeszcze praca po tej stronie (inna strona albo następna runda)."""
        return strona.poz < len(self.strony) - 1 or bool(self.nastepna_runda)

    def uruchom(self, pary: list) -> None:
        self._nowa_runda(pary, 0)
        if self.naraz == 1:
            self._pracuj()
        else:
            watki = [threading.Thread(target=contextvars.copy_context().run, args=(self._pracuj,), name=f"linkedin-{i + 1}")
                     for i in range(self.naraz)]
            for t in watki:
                t.start()
            for t in watki:
                t.join()
        if self.wyjatek is not None:
            raise self.wyjatek
        if self.wtorny:
            self.bieg.w.bledy.append(self.wtorny)
            self.bieg.w.przerwany = True

    def _nowa_runda(self, pary: list, nr: int) -> None:
        nowe = [Strona(g, f, nr, poz=len(self.strony) + i) for i, (g, f) in enumerate(pary)]
        self.strony.extend(nowe)
        self.listy.extend(nowe)

    def _pracuj(self) -> None:
        while True:
            with self.cond:
                while not (self.opisy or self.listy or self.stop) and self.w_toku:
                    self.cond.wait()
                if self.stop or not (self.opisy or self.listy):
                    self.cond.notify_all()
                    return
                if self.opisy:
                    strona, karta = self.opisy.popleft()
                else:
                    strona, karta = self.listy.popleft(), -1
                    self.wziete.append((strona.fraza, strona.nr))
                self.w_toku += 1
            try:
                self._pobierz(strona, karta)
            except BaseException as e:  # noqa: BLE001 — błąd magazynu i kodu wraca do wątku biegu po zakończeniu pozostałych
                with self.cond:
                    self.wyjatek = self.wyjatek or e
                    self.stop = True
            finally:
                with self.cond:
                    self.w_toku -= 1
                    self.cond.notify_all()

    def _pobierz(self, strona: Strona, karta: int) -> None:
        """Lista strony (`karta` = -1) albo opis jednej karty; wynik trafia na stronę, a reguły idą dalej w porządku."""
        b, wynik, blad = self.bieg, None, None
        try:
            if karta < 0:
                tresc = b.pobierz_liste(strona.grupa, strona.fraza, strona.nr)
                wynik = (tresc, b.li.parsuj_liste(tresc))
            else:
                wynik = b.li.opis_karty(b.k, b.w, strona.karty[karta])
        except BladMagazynu:
            raise
        except Exception as e:  # noqa: BLE001 — oferty stron zakończonych sukcesem muszą dojść do magazynu
            blad = e
        with self.cond:
            if isinstance(blad, Blokada):  # limit odmów puli albo budżet czasu: koniec dla wszystkich od razu
                if self.stop and not self.wtorny:
                    return  # bieg skończył się wcześniej z własnym powodem
                opis = self._opis_bledu(strona, karta, blad)
                if isinstance(blad, LinkedinZatrzymany):
                    self.wtorny = self.wtorny or opis
                else:  # sprawca zatrzymania: jego opis wygrywa z wątkiem, który wcześniej zobaczył zatrzymaną pulę
                    self.wtorny = ""
                    self.bieg.w.bledy.append(opis)
                    self.bieg.w.przerwany = True
                self.zatrzymaj()
                return
            if blad is not None:
                self._zaznacz_blad(strona, self._opis_bledu(strona, karta, blad), karta)
            elif karta < 0:
                strona.lista = wynik
            else:
                strona.wiersze[karta] = wynik
            if not self.stop:
                self._przyjmij_kolejne()
                self._zapisz_kolejne()

    @staticmethod
    def _opis_bledu(strona: Strona, karta: int, e: Exception) -> str:
        if karta < 0:
            return f"{strona.grupa}: lista przerwana ({e})" if isinstance(e, (Blokada, BladHttp)) else f"{strona.grupa}: {type(e).__name__}: {e}"
        tekst = f"strona ogłoszenia przerwana ({e})" if isinstance(e, (Blokada, BladHttp)) else f"{type(e).__name__}: {e}"
        zostaje = len(strona.karty) - sum(i != karta for i in strona.wiersze)
        return f"{strona.grupa}: {tekst}; bez opisu zostaje {zostaje} kart do następnego biegu"

    def _zaznacz_blad(self, strona: Strona, opis: str, karta: int = -1) -> None:
        """Pod zamkiem: błąd zostaje na swojej pozycji, a zadania położone za nim w porządku wypadają z kolejki."""
        if strona.blad and strona.blad_karty < karta:
            return
        strona.blad, strona.blad_karty = opis, karta
        self.bez_nowych_list = True
        self.listy.clear()
        self.opisy = deque((s, i) for s, i in self.opisy if (s.poz, i) < (strona.poz, karta))

    def _przyjmij_kolejne(self) -> None:
        """Pod zamkiem: przyjmuje w porządku biegu strony, których listy już są, a po całej rundzie wpuszcza następną."""
        while self.przyjete < len(self.strony):
            s = self.strony[self.przyjete]
            if s.lista is None or s.blad or any(p.blad or p.blad_rezerwy for p in self.strony[self.zapisane:self.przyjete]):
                return
            tresc, karty = s.lista
            try:
                self.bieg.przyjmij_liste(s, tresc, karty, self.zaleglych_opisow())
            except BladMagazynu:
                raise
            except Exception as e:  # noqa: BLE001 — błąd filtra kończy bieg, a zebrane wcześniej oferty idą do zapisu
                self._zaznacz_blad(s, f"{s.grupa}: {type(e).__name__}: {e}")
                return
            s.lista = ()  # treść strony już niepotrzebna
            self.przyjete += 1
            self.opisy.extend((s, i) for i in range(len(s.karty)))
            if s.blad_rezerwy:
                self.bez_nowych_list = True
                self.listy.clear()
            elif not s.koniec_frazy:
                self.nastepna_runda.append((s.grupa, s.fraza))
        if self.nastepna_runda and not self.bez_nowych_list:
            pary, self.nastepna_runda = self.nastepna_runda, []
            self._nowa_runda(pary, self.strony[-1].nr + 1)

    def _zapisz_kolejne(self) -> None:
        """Pod zamkiem: oddaje do zapisu w porządku biegu strony z kompletem opisów; na pozycji błędu kończy bieg."""
        while self.zapisane < len(self.strony) and not self.stop:
            s = self.strony[self.zapisane]
            if s.blad:
                if any(i not in s.wiersze for i in range(max(0, s.blad_karty))):
                    return  # wcześniejsze opisy tej strony jeszcze idą
                s.wiersze = {i: w for i, w in s.wiersze.items() if i < s.blad_karty}
                self.przyjete = self.zapisane + (s.blad_karty >= 0)  # strony za błędem odpadają, jak przy jednym wątku
                self.przerwij(s.blad)
                return
            if self.zapisane >= self.przyjete or not s.gotowa():
                return
            self.zapisane += 1
            self.bieg.zakoncz_strone(self, s)

    def zamknij_otwarte(self) -> None:
        """Po zatrzymaniu: przyjęte strony oddają gotowe oferty do bufora w porządku biegu.

        Od pierwszej strony bez kompletu opisów żadna dalsza strona nie daje znacznika frazy ani grupy (karty bez opisu
        wrócą w następnym biegu z tym samym oknem `f_TPR`), jak przy N = 1, gdzie po takiej stronie nic już nie przychodzi.
        """
        with self.cond:
            luka = False
            while self.zapisane < self.przyjete and not self.bieg.w.wstrzymany:
                s = self.strony[self.zapisane]
                self.zapisane += 1
                luka = luka or not s.gotowa()
                s.przerwano = luka
                self.bieg.zakoncz_strone(self, s)
