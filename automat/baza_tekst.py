"""Treść plików tematów do przekazania modelowi, z adresami źródeł."""

from automat import baza_czytaj as bc


def wczytaj(dane):
    pliki = bc.pliki_bazy(dane)
    if not pliki:
        raise bc.BladBazy(f"brak plików tematów w {bc.katalog_bazy(dane)}")
    return "".join(
        f"\n\n<!-- plik: {plik.parent.name}/{plik.name} -->\n"
        + plik.read_text(encoding="utf-8")
        for plik in pliki
    )
