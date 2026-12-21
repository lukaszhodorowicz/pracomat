"""Zapisuje pełne zapytania i odpowiedzi oraz stan poszczególnych prób modelu.

Zapis prób pozwala wznowić przerwane wywołanie bez powtarzania go: poprawna odpowiedź zapisana
przed przerwaniem zostaje użyta, a błędne odpowiedzi liczą się do limitu jednej ponownej próby.
Po wyczerpaniu limitu seria zostaje zamknięta, więc kolejny bieg może zapytać model od nowa.
"""

import json
from itertools import count

from automat.brama import BladOdpowiedzi

PROBY = 2


class Proby:
    """Przechwytuje wejście z bramy i wynik walidacji zapisywany przez baza_model."""

    def __init__(self, postep, dziennik, zapisz):
        self.postep = postep
        self.dziennik = dziennik
        self.zapisz = zapisz
        self.katalog = postep.cel / "wyniki" / "proby"
        ostatnia = max((int(p.stem) for p in self.katalog.glob("*.json") if p.stem.isdecimal()), default=0)
        self.numery = count(ostatnia + 1)
        self.plik = None
        self.rekord = {}

    def rozpocznij(self, etap, system, tresc, model):
        krok = self.postep.krok
        self.plik = self.katalog / f"{next(self.numery):04}.json"
        self.rekord = {"podkrok": krok, "etap": etap, "model": model, "system": system, "tresc": tresc}
        self.zapisz(self.plik, self.rekord)

    def _pliki_kroku(self, krok):
        pliki = sorted(p for p in self.katalog.glob("*.json") if p.stem.isdecimal())
        wynik = []
        for plik in pliki:
            try:
                rekord = json.loads(plik.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(rekord, dict) and rekord.get("podkrok") == krok:
                wynik.append((plik, rekord))
        return wynik

    def rekordy(self, krok):
        """Zapisane próby wywołania o etykiecie `krok`, w kolejności wykonania."""
        return [rekord for _, rekord in self._pliki_kroku(krok)]

    def uzupelnij(self, **pola):
        self.rekord.update(pola)
        self.zapisz(self.plik, self.rekord)

    def zamknij_serie(self, krok):
        """Oznacza koniec wyczerpanej serii prób, by kolejny bieg mógł zapytać model od nowa."""
        if self.plik is not None and self.rekord.get("podkrok") == krok:
            self.uzupelnij(koniec_serii=True)
            return
        zapisy = self._pliki_kroku(krok)
        if zapisy:
            plik, rekord = zapisy[-1]
            rekord["koniec_serii"] = True
            self.zapisz(plik, rekord)

    def zapisz_krok(self, uid, tabela, wpis):
        self.uzupelnij(**wpis)
        self.postep(self.postep.krok)
        if self.dziennik is not None:
            self.dziennik.zapisz_krok(uid, tabela, wpis)


class BramaProb:
    """Zachowuje oryginalną bramę i zapisuje pełną treść każdej próby."""

    def __init__(self, brama, proby):
        self.brama, self.proby = brama, proby
        self.BladModelu = brama.BladModelu

    def zapytaj(self, etap, system, tresc, model, limit, **opcje):
        self.proby.rozpocznij(etap, system, tresc, model)
        try:
            odpowiedz, zuzycie = self.brama.zapytaj(etap, system, tresc, model, limit, **opcje)
        except (Exception, KeyboardInterrupt) as exc:
            self.proby.uzupelnij(wynik="blad", powod=str(exc) or type(exc).__name__, blad_modelu=True)
            raise
        self.proby.uzupelnij(odpowiedz=odpowiedz, uzycie=zuzycie)
        return odpowiedz, zuzycie


def _dotychczasowe(proby, krok, odczytaj):
    """(poprawna odpowiedź albo None, liczba błędnych odpowiedzi w bieżącej serii, ostatni błąd)."""
    bledy, ostatni = 0, None
    for rekord in proby.rekordy(krok) if proby is not None else ():
        if rekord.get("koniec_serii"):
            bledy, ostatni = 0, None
            continue
        if rekord.get("blad_modelu") or not isinstance(rekord.get("odpowiedz"), str):
            continue  # przerwanie albo awaria bramy przed odpowiedzią: wywołanie do powtórzenia
        if rekord.get("wynik") == "blad":
            bledy, ostatni = bledy + 1, BladOdpowiedzi(rekord.get("powod") or f"{krok}: błędna odpowiedź")
            continue
        try:
            return odczytaj(rekord["odpowiedz"]), bledy, ostatni
        except BladOdpowiedzi as exc:
            bledy, ostatni = bledy + 1, exc
    return None, bledy, ostatni


def z_ponowieniem(krok, zapytaj, odczytaj, postep=None):
    """Zwraca poprawną odpowiedź wywołania `krok`, licząc też próby sprzed przerwania biegu.

    `zapytaj()` pyta model i zwraca sprawdzony słownik albo zgłasza BladOdpowiedzi;
    `odczytaj(tekst)` sprawdza zapisaną surową odpowiedź tak samo jak `zapytaj`.
    Najwyżej dwie błędne odpowiedzi w serii, potem zamknięcie serii i zatrzymanie z powodem.
    """
    proby = getattr(postep, "proby", None)
    gotowa, bledy, ostatni = _dotychczasowe(proby, krok, odczytaj)
    if gotowa is not None:
        return gotowa
    for _ in range(PROBY - bledy):
        if postep:
            postep(krok)
        try:
            return zapytaj()
        except BladOdpowiedzi as exc:
            ostatni = exc
    if postep and bledy >= PROBY:
        postep(krok)
    if proby is not None:
        proby.zamknij_serie(krok)
    raise ostatni
