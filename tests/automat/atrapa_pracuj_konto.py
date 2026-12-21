"""Atrapa strony Dokumenty konta pracuj.pl zbudowana z fixture'ów zwiadu (20.11.2026): kafelki CV, menu „Więcej”, okna.

Kafelki (nazwa, data, domyślne) i limit czytamy z `fixtures/pracuj-konto/dokumenty.html`, pozycje menu „Więcej”
z `menu.html`, spis i tekst strony z `dokumenty-spis.json` i `dokumenty-tekst.txt` (dane zastępcze, bez skryptów).
Atrapa odpowiada na skrypty `pracuj_konto` (LISTA, OKNA, menu) i `safari_js` (SPIS, TEKST, klik, plik) jak strona:
„Więcej” otwiera menu kafelka, „Usuń” zdejmuje kafelek, „Ustaw jako domyślne” przenosi znaczek, „Dodaj CV” otwiera
okno z polem pliku, a plik w tym polu dodaje kafelek z dzisiejszą datą na górze listy. Każde działanie trafia do `zdarzenia`.
"""

import base64
import datetime
import json
import re
from pathlib import Path

from automat import pracuj_konto as pk
from automat import safari_js as sj

KATALOG = Path(__file__).parent / "fixtures" / "pracuj-konto"
ADRES = "https://www.pracuj.pl/konto/dokumenty"


def kafelki_z_fixture(plik: str = "dokumenty.html") -> tuple:
    """(kafelki, limit) z sekcji „CV” zapisanej strony: nazwa, data, domyślne, kreator."""
    html = (KATALOG / plik).read_text(encoding="utf-8")
    sekcja = html.split('<h2 class="UserFilesSection_heading__WoOxb">CV</h2>', 1)[
        1
    ].split("</section>", 1)[0]
    wynik = []
    for kawalek in sekcja.split("<li ")[1:]:
        nazwa = re.search(r"<h3[^>]*>(.*?)</h3>", kawalek)
        if not nazwa:
            continue  # kafelek „Dodaj CV”
        data = re.search(r"editedDate[^>]*>(\d{2}\.\d{2}\.\d{4})<", kawalek)
        wynik.append(
            {
                "nazwa": nazwa.group(1),
                "data": data.group(1) if data else "",
                "domyslne": 'aria-label="Domyślne do aplikowania"' in kawalek,
                "kreator": ">Edytuj<" in kawalek,
            }
        )
    limit = int(re.search(r"liczba plików \d+/(\d+)", sekcja).group(1))
    return wynik, limit


def pozycje_menu_z_fixture() -> list:
    """Napisy pozycji menu „Więcej” niedomyślnego CV z zapisanej strony z otwartym menu."""
    return re.findall(
        r'<span class="_item__label_a3s_1">(.*?)</span>',
        (KATALOG / "menu.html").read_text(encoding="utf-8"),
    )


class AtrapaKonta:
    """Strona Dokumenty w pamięci; przełączniki psują wybrane kroki (wgranie, domyślne, usunięcie, sesja)."""

    def __init__(
        self,
        kafelki=None,
        dzis=None,
        zalogowany=True,
        wgranie=True,
        domyslne=True,
        usuwanie=True,
        pyta_o_usuniecie=False,
    ):
        kaf, self.limit = kafelki_z_fixture()
        self.kafelki = [dict(k) for k in (kaf if kafelki is None else kafelki)]
        self.pozycje = pozycje_menu_z_fixture()
        self.dzis = dzis or datetime.datetime.now().astimezone().strftime("%d.%m.%Y")  # jak data wgrania w pracuj_konto
        self.zalogowany = zalogowany
        self.wgranie, self.domyslne, self.usuwanie, self.pyta = (
            wgranie,
            domyslne,
            usuwanie,
            pyta_o_usuniecie,
        )
        self.okno, self.menu_kafelka, self.okno_dodaj, self.pytanie = (
            None,
            None,
            False,
            False,
        )
        self.zdarzenia = []

    def otworz(self, adres):
        self.okno = 3
        self.zdarzenia.append(("otworz", adres))
        return self.okno

    def idz(self, adres):
        self.zdarzenia.append(("idz", adres))
        self.menu_kafelka, self.okno_dodaj = None, False

    def czy_laduje(self):
        return False

    def adres(self):
        return ADRES if self.zalogowany else "https://www.pracuj.pl/logowanie"

    def _lista(self) -> dict:
        kaf = [
            {**k, "wiecej": f'[data-cvk="w{i}"]'} for i, k in enumerate(self.kafelki)
        ]
        return {
            "adres": ADRES,
            "sekcja": True,
            "kafelki": kaf,
            "limit": self.limit,
            "dodaj": '[data-cvk="dodaj"]',
            "dodaj_wylaczone": len(self.kafelki) >= self.limit,
        }

    def _menu(self, sel: str) -> dict:
        i = int(sel.split('"w')[1].rstrip('"]'))
        if self.menu_kafelka != i:
            return {"ok": False, "blad": "menu się nie otworzyło"}
        poz = [
            t
            for t in self.pozycje
            if not (t == pk.DOMYSLNE and self.kafelki[i]["domyslne"])
        ]
        return {
            "ok": True,
            "pozycje": [
                {"tekst": t, "sel": f'[data-cvk="m{j}"]', "wylaczone": False}
                for j, t in enumerate(poz)
            ],
        }

    def _klik(self, sel: str) -> dict:
        if sel.startswith('[data-cvk="w'):
            self.menu_kafelka = int(sel.split('"w')[1].rstrip('"]'))
        elif sel == '[data-cvk="dodaj"]':
            self.okno_dodaj = len(self.kafelki) < self.limit
        elif sel.startswith('[data-cvk="m') and self.menu_kafelka is not None:
            k = self.kafelki[self.menu_kafelka]
            poz = [t for t in self.pozycje if not (t == pk.DOMYSLNE and k["domyslne"])]
            akcja = poz[int(sel.split('"m')[1].rstrip('"]'))]
            self.zdarzenia.append(("menu", akcja, k["nazwa"]))
            if akcja == pk.USUN and self.pyta:
                self.pytanie = True
            elif akcja == pk.USUN and self.usuwanie:
                self.kafelki.remove(k)
            elif akcja == pk.DOMYSLNE and self.domyslne:
                for x in self.kafelki:
                    x["domyslne"] = x is k
            self.menu_kafelka = None
        else:
            return {"ok": False, "blad": "brak elementu " + sel}
        return {"ok": True}

    def _okna(self) -> dict:
        if self.pytanie:
            return {
                "okna": ["Czy na pewno chcesz usunąć to CV? Tak, usuń Anuluj"],
                "plik": "",
                "pola_plikow": 0,
            }
        if self.okno_dodaj:
            return {
                "okna": ["Jak chcesz zacząć? Dodaj CV do konta"],
                "plik": '[data-cvk="plik"]',
                "pola_plikow": 1,
            }
        return {"okna": [], "plik": "", "pola_plikow": 0}

    def _plik(self, sel: str, b64: str, nazwa: str) -> dict:
        if not (self.okno_dodaj and sel == '[data-cvk="plik"]'):
            return {"ok": False, "blad": "to nie jest pole pliku"}
        rozmiar = len(base64.b64decode(b64))
        self.zdarzenia.append(("wgraj", nazwa, rozmiar))
        if self.wgranie:
            self.kafelki.insert(
                0,
                {
                    "nazwa": nazwa,
                    "data": self.dzis,
                    "domyslne": False,
                    "kreator": False,
                },
            )
            self.okno_dodaj = False
        return {"ok": True, "pliki": [{"nazwa": nazwa, "rozmiar": rozmiar}]}

    def js(self, kod: str) -> dict:
        if kod == sj.SPIS:
            spis = json.loads(
                (KATALOG / "dokumenty-spis.json").read_text(encoding="utf-8")
            )
            return (
                spis
                if self.zalogowany
                else {**spis, "adres": self.adres(), "haslo": True}
            )
        if kod == sj.HTML:
            return {"html": (KATALOG / "dokumenty.html").read_text(encoding="utf-8")}
        if kod == sj.TEKST:
            return {
                "adres": self.adres(),
                "tekst": (KATALOG / "dokumenty-tekst.txt").read_text(encoding="utf-8"),
            }
        if kod == pk.LISTA:
            return self._lista()
        if kod == pk.OKNA:
            return self._okna()
        for funkcja, obsluga in (
            (pk._MENU, self._menu),
            (sj._KLIK, self._klik),
            (sj._PLIK, self._plik),
        ):
            if kod.startswith(funkcja):
                return obsluga(*json.loads("[" + kod[len(funkcja) + 1 : -1] + "]")[:3])
        raise AssertionError(f"atrapa konta nie zna skryptu: {kod[:60]}")
