"""Blokada pracy automatu przy wylogowanym koncie ChatGPT."""

from automat.konfiguracja import modele_plik

import model_codex as codex

BLOKADA = "Konto ChatGPT jest wylogowane"


def wylogowany(dostawca):
    if modele_plik.migruj_dostawce(dostawca) != "chatgpt":
        return False
    if not (codex.katalog_logowania() / "auth.json").is_file():
        return True
    try:
        codex.sprawdz_logowanie(timeout=5)
    except codex.BrakLogowania:
        return True
    except codex.BladModelu:
        # Awaria programu Codex i brak logowania to różne usterki.
        return False
    return False


def odmowa(dostawca, blad):
    """Rozpoznaje także błąd Codexa zwrócony przez podproces oceny."""
    return dostawca == "chatgpt" and (
        isinstance(blad, codex.BrakLogowania) or "not logged in" in str(blad).casefold()
    )


def dostawca_na_biezaco(kon):
    plik = modele_plik.znajdz(katalog_obok=kon.katalog)
    if plik:
        try:
            return modele_plik.wczytaj(plik)["dostawca"]
        except modele_plik.BladPlikuModeli:
            pass
    return kon["modele"]["dostawca"]
