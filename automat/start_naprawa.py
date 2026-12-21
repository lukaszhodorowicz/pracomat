"""„Napraw” przy pozycji „Panel” na powitaniu kreatora: brakujące i uszkodzone pliki ustawień oraz magazyn ofert.

Brakujący plik zakłada `instaluj.zaloz_pliki` od wzoru. Plik, którego nie da się odczytać (błędny TOML, zły zapis znaków),
odkładam obok jako kopię `<nazwa>.uszkodzony-<czas>` — nic z niego nie ginie — i zakładam na jego miejscu nowy od wzoru.
Dla `automat.toml` wracają wartości, z którymi panel wystartował (token, port, ścieżki, magazyn), żeby adres panelu
i dane zostały te same. Po naprawie sprawdzenie biegnie jeszcze raz: gdy plik wciąż jest czerwony, wraca zdanie z przyczyną.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from automat import instaluj
from automat import ustawienia_schemat as us
from automat import ustawienia_zapis as uz

PLIKI_PANELU = ("A", "C", "O", "M")
SEKCJE_AUTOMATU = ("strona", "wysylka", "sciezki", "sqlite", "magazyn")  # wartości z działającego panelu po naprawie


def _splaszcz(dane, przedrostek: tuple = ()) -> dict:
    if not isinstance(dane, dict):
        return {przedrostek: dane}
    wynik = {}
    for k, v in dane.items():
        wynik.update(_splaszcz(v, (*przedrostek, k)))
    return wynik


def uszkodzone(kon) -> dict:
    """{litera: ścieżka} plików panelu, które istnieją, ale nie dają się odczytać."""
    wynik = {}
    for litera, plik in us.sciezki_plikow(kon).items():
        if litera not in PLIKI_PANELU or not plik.exists():
            continue
        try:
            us.wczytaj(plik)
        except us.BladPliku:
            wynik[litera] = plik
    return wynik


def _przywroc_automat(kon, plik: Path) -> None:
    zmiany = {}
    for sekcja in SEKCJE_AUTOMATU:
        if sekcja in kon.dane:
            zmiany.update(_splaszcz(kon.dane[sekcja], (sekcja,)))
    if zmiany:
        uz.zapisz(plik, zmiany, litera="A")


def napraw(kon, zegar=time.strftime) -> str:
    """Odkłada uszkodzone pliki, zakłada brakujące, przywraca wartości panelu; zwraca zdanie błędu albo pusty napis."""
    katalog = Path(kon.katalog)
    odlozone = {}
    for litera, plik in uszkodzone(kon).items():
        if plik.parent.resolve() != katalog.resolve() or plik.name not in instaluj.PLIKI:
            return f"Plik ustawień {plik.name} ma błąd i leży poza katalogiem panelu. Popraw go albo usuń, a założę nowy."
        kopia = plik.with_name(f"{plik.name}.uszkodzony-{zegar('%Y%m%d-%H%M%S')}")
        n = 1
        while kopia.exists():  # wcześniejsza kopia z tej samej sekundy zostaje nietknięta
            kopia, n = kopia.with_name(f"{kopia.name.split('~')[0]}~{n}"), n + 1
        os.replace(plik, kopia)
        odlozone[litera] = kopia
    instaluj.zaloz_pliki(katalog, int(kon["strona.port"]))
    if "A" in odlozone:
        _przywroc_automat(kon, us.sciezki_plikow(kon)["A"])
    instaluj.zaloz_magazyn(kon)
    if zostaly := uszkodzone(kon):
        return f"Plik ustawień {next(iter(zostaly.values())).name} nadal ma błąd po naprawie."
    return ""
