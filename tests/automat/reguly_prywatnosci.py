"""Reguły danych prywatnych dla skanu paczki wydania (`bin/zbuduj-wydanie.py`) i testów instalatora.

Wersja publiczna: ogólne znaczniki ścieżek i wzorce adresów e-mail oraz telefonów. Prywatne repozytorium autora ma tu
dodatkowo jego dane (imię, nazwisko, firmy z historii aplikacji), których to repozytorium nie zawiera.
"""

import re

IMIONA: tuple = ()
ZNACZNIKI = ("/Us" + "ers/", "/ro" + "ot", "~/.cl" + "aude")
NAZWISKA: tuple = ()
FIRMY: tuple = ()
DOZWOLONE_DOMENY = {"example.com", "example.test", "email.com"}
RX_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
RX_TELEFON = re.compile(r"(?:\+48|\b48)[ -]?(\d{3})[ -]?(\d{3})[ -]?(\d{3})\b")
