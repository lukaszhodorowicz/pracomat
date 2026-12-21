"""Sprawdzenie, czy sesja w portalu żyje: ekran logowania albo odmowa portalu zamiast zalogowanej strony.

Czysta funkcja nad spisem strony (`safari_js.SPIS`) i tekstem: używa jej polecenie logowania
(`chrome_logowanie`) po Enterze oraz bieg wysyłki przed otwarciem ogłoszenia. Inne ostrzeżenia ze spisu
(komunikaty błędu, captcha) tu nie liczą się jako brak sesji: zalogowany kanał LinkedIna ma elementy `role=alert`.
"""

from __future__ import annotations

from automat import kontrola_formularza as kf
from automat import odmowa_portalu as op


def polecenie_logowania(nazwa: str) -> str:
    """Polecenie, którym człowiek loguje się ponownie."""
    return f"python3 -m automat.chrome_logowanie --system {nazwa}"


def powod_sesji(spis: dict, tekst: str, nazwa: str) -> str:
    """Powód zatrzymania, gdy strona to odmowa portalu albo ekran logowania; pusty tekst, gdy sesja żyje."""
    odmowa = op.powod(spis.get("tytul", ""), tekst)
    if odmowa:
        return odmowa
    adres = spis.get("adres", "")
    if spis.get("haslo") or kf.LOGOWANIE.search(adres):
        return f"sesja {nazwa} wygasła: uruchom {polecenie_logowania(nazwa)} ({adres[:80]})"
    return ""
