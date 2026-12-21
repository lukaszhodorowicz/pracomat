"""Pobranie informacji o trybie pracy przez agenta odsiewu, w budżecie jednego biegu."""

import json
import sqlite3
from contextlib import closing
from contextvars import ContextVar
from threading import Lock
from functools import cached_property, lru_cache
from pathlib import Path

from automat import obca_tresc
from automat import sekret
from automat.narzedzia import czytaj_strone
from automat.narzedzia_agentow import uprawnienia
from odsiew import filtry_zrodla, log, ustawienia as ust
from odsiew.tryb_pracy import z_dowodow
from odsiew.ustawienia import brama_modelu
from odsiew.werdykt import wyciag_json
from odsiew.wzorce import czysc, fragmenty, wzorzec
from automat import slad


class AgentTrybu:
    def __init__(self, budzet=None):
        self.budzet = budzet
        self.uzyto = 0
        self._zamek = Lock()
        self._uzyto_w_ofercie = ContextVar("uzyto_w_ofercie", default=0)

    def uzyto_w_ofercie(self):
        return self._uzyto_w_ofercie.get()

    def _zajmij_budzet(self):
        with self._zamek:
            wykorzystano = self.uzyto
            if self.budzet is not None:
                wykorzystano = int(self.budzet.read_text(encoding="ascii")) if self.budzet.exists() else 0
            if wykorzystano >= brama_modelu.USTAWIENIA["limit_agentow_3b"]:
                return False
            if self.budzet is not None:
                self.budzet.write_text(str(wykorzystano + 1), encoding="ascii")
            self.uzyto += 1
        self._uzyto_w_ofercie.set(self.uzyto_w_ofercie() + 1)
        return True

    @cached_property
    def tytuly_ofert(self):
        """Tytuły z całego magazynu SQLite, także z ofert spoza bieżącej puli."""
        konfiguracja = ust.KON.dane
        plik = konfiguracja.get('sqlite', {}).get('plik')
        if konfiguracja.get('magazyn', 'sqlite') != 'sqlite' or not plik or plik == ':memory:':
            return frozenset()
        adres = Path(plik).expanduser().resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(adres, uri=True)) as baza:
            return frozenset(czysc(tytul).casefold() for tytul, in baza.execute(
                "SELECT DISTINCT tytul FROM oferty WHERE tytul <> ''"))

    @slad.wezel('Agent trybu pracy')
    def __call__(self, oferta, wstepny):
        if not self._zajmij_budzet():
            return wstepny
        dane = {k: oferta.get(k) for k in ('Job URL', 'Company', 'Job Title', 'Location', 'Work Mode', 'Kanał URL')}
        opis = str(oferta.get('Job Description') or '')
        dane['opis'] = opis
        wzorce = filtry_zrodla.wzorce(oferta)
        dane['fragmenty'] = [fragmenty(opis, wzorzec(nazwa, wzorce.get(nazwa)))
                            for nazwa in ('tryb_pracy', 'geo')]
        dane['lokalny_cytat'] = wstepny['cytat']
        polecenie = czytaj_strone.polecenie(ust.KORZEN)
        zadanie = f'''{obca_tresc.REGULA}

Sprawdź tryb pracy tej konkretnej roli. Najpierw pobierz stronę oferty narzędziem {polecenie} URL.
Sprawdź też stronę kariery właściwej firmy i poszukaj tam tej samej roli (łącznie do 6 pobrań). Jeśli brak adresu strony
kariery, szukaj odnośników na stronie oferty lub użyj publicznej wyszukiwarki przez to samo narzędzie.
Ogólna polityka firmy, strona innej roli i miasto siedziby nie wystarczają. Nie zgaduj.
Zwróć JSON z kluczami: tryby (lista wszystkich potwierdzonych: zdalna, hybrydowa, stacjonarna),
cytat (dosłowny fragment o trybie z pobranej strony), zrodlo (jej URL), pewnosc (wysoka lub niska).
Przy pracy w biurze dodaj miasta (lista miejsc pracy tej roli na stronie z cytatem) i cytat_miejsca
(dosłowne wiersze z etykietą miejsca pracy i miastem, po jednym na miasto). Dla innych miast niż miasto dojazdu w Profilu
ustal najmniejszą odległość drogową z tego miasta do miejsc pracy. Podaj km (liczba), zrodlo_km
(URL) i cytat_km (dosłowny fragment z oboma miastami i odległością trasy). Gdy źródła się wykluczają
albo brakuje dowodu, zwróć niską pewność. Nie oceniaj dopasowania: kod porówna ustalenia z Profilem.

Profil (dane): {json.dumps(wstepny['profil'], ensure_ascii=False)}
{obca_tresc.opakuj(json.dumps(dane, ensure_ascii=False), 'ogłoszenie do sprawdzenia')}
'''
        narz = uprawnienia('odsiew-3b', ust.KORZEN)
        try:
            tekst = brama_modelu.uruchom_agenta(zadanie, narz.narzedzia, timeout=420, rodzaj='3b', log=log,
                                        dozwolone=narz.dozwolone, env=czytaj_strone.srodowisko(ust.OPISY, bez_plikow=True))
        except brama_modelu.BladModelu as e:
            log(f'  [tryb] {oferta.get("id")}: agent niedostępny ({str(e)[:120]})')
            return wstepny
        try:
            dane = next(iter(wyciag_json(tekst)), {})
        except ValueError:
            dane = {}
        if not isinstance(dane, dict):
            dane = {}
        pobierz = lru_cache(maxsize=3)(_pobierz)
        try:
            tytuly = self.tytuly_ofert
        except sqlite3.Error as e:
            log(f'  [tryb] nie można odczytać tytułów ofert ({e})')
            return wstepny
        return z_dowodow(wstepny, dane, pobierz, oferta=oferta, inne_tytuly=tytuly)


@slad.wezel('Czytnik strony dla agenta trybu')
def _pobierz(url):
    from odsiew.opisy import token_crawl4ai

    try:
        token = token_crawl4ai()
    except sekret.BladSekretu as e:
        log(f'  [tryb] nie można odczytać tokenu Crawl4AI ({e})')
        token = ''
    wynik = czytaj_strone.czytaj(url, ust.OPISY.get('crawl4ai_url', ''), token,
                                 zachowaj_naglowki=True)
    return wynik.get('markdown', '')
