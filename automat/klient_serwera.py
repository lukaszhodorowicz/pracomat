"""Klient API wysyłki na stronie przeglądu (komputer wysyłki → serwer strony): zadania, przejęcie, „klikam”, wynik, potwierdzenie.

Adres to adres strony z tokenem w ścieżce (`http://<adres VPN>:8898/<token>`), a każde żądanie niesie
nagłówek `Authorization: Bearer <api_token>`. Błąd sieci albo kod inny niż 2xx to `BladSerwera`
(z kodem HTTP w polu `kod`, 409 = konflikt stanu).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request


class BladSerwera(RuntimeError):
    """Serwer nie odpowiedział albo odmówił (kod HTTP w `kod`, 0 = sieć)."""

    def __init__(self, komunikat: str, kod: int = 0):
        super().__init__(komunikat)
        self.kod = kod


def otworz_http(
    metoda: str, url: str, dane: dict | None, naglowki: dict, limit: int = 30
) -> tuple:
    """Domyślny transport: (kod, słownik z JSON)."""
    tresc = json.dumps(dane).encode() if dane is not None else None
    req = urllib.request.Request(url, data=tresc, method=metoda, headers=naglowki)
    try:
        with urllib.request.urlopen(req, timeout=limit) as r:  # noqa: S310 — adres z konfiguracji (VPN)
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            tresc_bledu = json.loads(e.read().decode() or "{}")
        except ValueError:
            tresc_bledu = {}
        return e.code, tresc_bledu
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise BladSerwera(f"serwer strony nie odpowiada: {e}") from e


class Klient:
    """Wywołania API wysyłki; `otworz(metoda, url, dane, naglowki)` → (kod, dict) da się podmienić w testach."""

    def __init__(self, adres: str, api_token: str, otworz=otworz_http):
        self.adres = adres.rstrip("/")
        self.token = api_token
        self.otworz = otworz

    def _zadaj(self, metoda: str, sciezka: str, dane: dict | None = None) -> dict:
        naglowki = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }
        kod, odp = self.otworz(metoda, f"{self.adres}/api/{sciezka}", dane, naglowki)
        if not 200 <= kod < 300:
            raise BladSerwera(
                f"{metoda} api/{sciezka}: {kod} {odp.get('blad', '')}", kod
            )
        return odp

    def zadania(self) -> list:
        """Zadania czekające na przejęcie."""
        return self._zadaj("GET", "wysylki").get("zadania", [])

    def przyjmij(self, id_: int, kto: str) -> dict:
        return self._zadaj("POST", "przyjmij", {"id": id_, "kto": kto})["zadanie"]

    def klikam(self, id_: int) -> None:
        self._zadaj("POST", "klikam", {"id": id_})

    def wynik(self, id_: int, stan: str, powod: str, dowod: dict) -> dict:
        return self._zadaj(
            "POST", "wynik", {"id": id_, "stan": stan, "powod": powod, "dowod": dowod}
        )

    def do_potwierdzenia(self) -> list:
        """Wysłane bez potwierdzenia z poczty (ostatnie 7 dni)."""
        return self._zadaj("GET", "do-potwierdzenia").get("wysylki", [])

    def potwierdzenie(self, tab: int, wiersz: int, cytat: str) -> dict:
        return self._zadaj(
            "POST", "potwierdzenie", {"tab": tab, "wiersz": wiersz, "cytat": cytat}
        )

    def pobierz_zlecenie_poczty(self, kto: str, ustawione: bool, komunikat: str = "") -> dict | None:
        return self._zadaj(
            "POST",
            "poczta/pobierz",
            {"kto": kto, "ustawione": bool(ustawione), "komunikat": komunikat},
        ).get("zlecenie")

    def do_sprawdzenia_poczty(self) -> dict:
        return self._zadaj("GET", "poczta/do-sprawdzenia")

    def odpowiedz_wyslanej(self, tab: int, wiersz: int, stan: str, *, data: str = "") -> dict:
        return self._zadaj(
            "POST", "odpowiedz", {"tab": tab, "wiersz": wiersz, "stan": stan, "data": data}
        )

    def wynik_poczty(
        self,
        id_: int | None,
        wynik: str,
        *,
        sprawdzono_o: str = "",
        komunikat: str = "",
        potwierdzenia: int = 0,
        odpowiedzi: int = 0,
        kto: str = "mac",
    ) -> dict:
        return self._zadaj(
            "POST",
            "poczta/wynik",
            {
                "id": id_,
                "wynik": wynik,
                "sprawdzono_o": sprawdzono_o,
                "komunikat": komunikat,
                "potwierdzenia": potwierdzenia,
                "odpowiedzi": odpowiedzi,
                "kto": kto,
            },
        )
