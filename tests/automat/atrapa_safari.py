"""Atrapy dla testów agenta wysyłki (faza 3): Safari bez przeglądarki, teczka testowa, bramka agenta, klient serwera.

`AtrapaSafari` udaje okno: odpowiada na skrypty z `safari_js` (spis, tekst, ustaw, klik, plik) na
podstawie słownika strony i zapisuje każde wywołanie. Kliknięcie elementu z `po_kliku` zmienia adres
i tekst (np. ekran potwierdzenia). Nikt tu nie uruchamia osascript ani modelu.
"""

import base64
import hashlib
import json
import tempfile
from pathlib import Path

from automat import safari_js as sj
from automat.safari import BladSafari

TRESC_WIADOMOSCI = (
    "Dzień dobry, prowadzę e-mail marketing od 5 lat. Pozdrawiam, Anna Przykładowa"
)
KANDYDAT = {
    "imie": "Anna",
    "nazwisko": "Przykładowa",
    "email": "anna@example.test",
    "stale_odpowiedzi": {"angielski": "tak"},
}


def _argumenty(kod: str, funkcja: str) -> list:
    return json.loads("[" + kod[len(funkcja) + 1 : -1] + "]")


def pole(sel, typ="text", etykieta="", wymagane=False, **kw):
    return {
        "sel": sel,
        "typ": typ,
        "etykieta": etykieta,
        "wymagane": wymagane,
        "widoczne": True,
        "readOnly": False,
        **kw,
    }


class AtrapaSafari:
    """Okno Safari w pamięci: `strona` = {adres, tekst, pola, przyciski, captcha, bledy}."""

    def __init__(self, strona: dict, po_kliku: dict | None = None):
        self.strona = {
            "captcha": [],
            "bledy": [],
            "przyciski": [],
            "wybrane_pliki": [],
            "haslo": False,
            "tytul": "",
            **strona,
        }
        self.po_kliku = po_kliku or {}
        self.okno = None
        self.wywolania = []

    def otworz(self, adres):
        self.okno = 7
        self.wywolania.append(("otworz", adres))
        return self.okno

    def adres(self):
        return self.strona["adres"]

    def czy_laduje(self):
        return False

    def granice(self):
        raise BladSafari("atrapa: bez zrzutu")

    def _element(self, sel):
        for p in [*self.strona["pola"], *self.strona["przyciski"]]:
            if p["sel"] == sel:
                return p
        return None

    def js(self, kod: str) -> dict:
        if kod == sj.SPIS:
            self.wywolania.append(("spis",))
            return json.loads(
                json.dumps(
                    {
                        k: self.strona[k]
                        for k in (
                            "adres",
                            "tytul",
                            "pola",
                            "przyciski",
                            "captcha",
                            "bledy",
                            "wybrane_pliki",
                            "haslo",
                        )
                    }
                )
            )
        if kod == sj.TEKST:
            return {"adres": self.strona["adres"], "tekst": self.strona["tekst"]}
        if kod == sj.HTML:
            return {"html": "<html>atrapa</html>"}
        for nazwa, funkcja in (
            ("ustaw", sj._USTAW),
            ("wybierz", sj._WYBIERZ),
            ("zaznacz", sj._ZAZNACZ),
            ("klik", sj._KLIK),
            ("plik", sj._PLIK),
            ("podmiana", sj._PODMIANA),
        ):
            if kod.startswith(funkcja):
                a = _argumenty(kod, funkcja)
                self.wywolania.append((nazwa, *[str(x)[:60] for x in a]))
                return self._akcja(nazwa, a)
        raise AssertionError(f"atrapa nie zna skryptu: {kod[:60]}")

    def _akcja(self, nazwa, a) -> dict:
        if nazwa == "podmiana":
            return {"ok": True}
        el = self._element(a[0])
        if el is None:
            return {"ok": False, "blad": "brak elementu"}
        if nazwa == "ustaw":
            el["wartosc"] = a[1]
            return {"ok": True, "wartosc": a[1], "dlugosc": len(a[1])}
        if nazwa == "wybierz":
            el["wartosc"] = a[1]
            return {"ok": True, "wartosc": a[1]}
        if nazwa == "zaznacz":
            el["zaznaczone"] = a[1]
            return {"ok": True, "zaznaczone": a[1]}
        if nazwa == "plik":
            el["pliki"] = [{"nazwa": a[2], "rozmiar": len(base64.b64decode(a[1]))}]
            self.strona["tekst"] += f"\n{a[2]}"
            return {"ok": True, "pliki": el["pliki"]}
        zmiana = self.po_kliku.get(a[0])
        if zmiana:
            self.strona.update(zmiana)
        return {"ok": True, "tekst": el.get("tekst", "")}


def teczka(
    firma="Alfa Studio sp. z o.o.",
    tytul="Marketing Automation Specialist",
    kanal="https://jobs.ashbyhq.com/alfa/1",
    list_=True,
    test=None,
    katalog=None,
) -> Path:
    """Teczka testowa: _automat.json, CV i list PDF, do-wysylki.json z sha256, odpowiedzi do formularza."""
    if katalog is not None:
        baza = Path(katalog)
    elif test is not None:
        t = tempfile.TemporaryDirectory()
        test.addCleanup(t.cleanup)
        baza = Path(t.name)
    else:
        raise ValueError("podaj test (unittest.TestCase) albo katalog, żeby posprzątać po teście")
    kat = baza / "alfa-teczka"  # osobny katalog wyników na teczkę
    kat.mkdir()
    (kat / "_automat.json").write_text(
        json.dumps({"tab": 625, "wiersz": 7, "firma": firma, "tytul": tytul})
    )
    pliki = {
        "cv": "CV-Anna-Alfa.pdf",
        **({"list": "List-Anna-Alfa.pdf"} if list_ else {}),
    }
    sha = {}
    for rola, nazwa in pliki.items():
        (kat / nazwa).write_bytes(f"%PDF-1.4 {rola}".encode())
        sha[nazwa] = hashlib.sha256((kat / nazwa).read_bytes()).hexdigest()
    (kat / "do-wysylki.json").write_text(
        json.dumps({"kanal_url": kanal, **pliki, "sha256": sha})
    )
    (kat / "odpowiedzi-formularza-alfa.md").write_text(
        f"# Odpowiedzi\n\n## Wiadomość do pracodawcy (maks. 500 znaków)\n\n{TRESC_WIADOMOSCI}\n\n"
        "Długość: ok. 80 znaków.\n\n### Skąd fakty\n- baza\n",
        encoding="utf-8",
    )
    return kat


class AtrapaKlienta:
    """Klient serwera: zapisuje klikam i wyniki."""

    def __init__(self, zadania=None, blad_wyniku=None):
        self.kliki, self.wyniki, self.przejete = [], [], []
        self._zadania = zadania or []
        self.blad_wyniku = blad_wyniku

    def zadania(self):
        return list(self._zadania)

    def przyjmij(self, id_, kto):
        self.przejete.append(id_)
        return next(z for z in self._zadania if z["id"] == id_)

    def klikam(self, id_):
        self.kliki.append(id_)

    def wynik(self, id_, stan, powod, dowod):
        if self.blad_wyniku:
            raise self.blad_wyniku
        self.wyniki.append((id_, stan, powod))
        return {"stan": stan}


class BladModelu(RuntimeError):
    """Jak vps/model.BladModelu."""


class AtrapaBramyAgenta:
    """Bramka z metodą `agent`: wywołuje funkcję testu `dzialanie(zadanie, dozwolone)` → tekst raportu."""

    BladModelu = BladModelu

    def __init__(self, dzialanie):
        self.dzialanie = dzialanie
        self.wywolania = []

    def agent(self, krok, zadanie, narzedzia, model, katalog, timeout, dozwolone=None, env=None):
        self.wywolania.append(
            {
                "krok": krok,
                "narzedzia": narzedzia,
                "model": model,
                "dozwolone": dozwolone,
                "env": dict(env or {}),
            }
        )
        wynik = self.dzialanie(zadanie, dozwolone)
        if isinstance(wynik, Exception):
            raise wynik
        return wynik, {"usd": 0.1}
