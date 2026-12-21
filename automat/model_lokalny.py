"""Model lokalny odczytu pól ofert jako część cv-match: instalacja, usługa i stan jednym poleceniem na Macu i Linuksie.

Użycie: python3 -m automat.model_lokalny zainstaluj | uruchom-ponownie | stan [--modele PLIK]
`zainstaluj` pobiera llama.cpp i model do katalogu danych użytkownika (sumy SHA-256, wznowienie po przerwaniu,
sprawdzenie miejsca na dysku), zakłada usługę użytkownika i czeka na odpowiedź /health. Port bierze z `[model_pol]`
w modele.toml (domyślnie config/modele.toml w repozytorium). Wołają je `automat.instaluj` i przyciski panelu.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

if __package__ in (None, ""):  # uruchomienie jako skrypt
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from automat import konfiguracja
from automat import model_lokalny_pobranie as mp
from automat import model_lokalny_usluga as mu
from automat.model_lokalny_pobranie import BladInstalacji

REPO = Path(__file__).resolve().parents[1]
PLIK_STANU, BLOKADA, LOG_INSTALACJI = "instalacja.json", "instalacja.lock", "instalacja.log"
LIMIT_GOTOWOSCI_S = 300
DZIALA, WCZYTUJE, BRAK = "dziala", "wczytuje", "brak"
modele_plik = konfiguracja.modele_plik
_popen = subprocess.Popen  # osobna nazwa: testy blokują start prawdziwej instalacji bez ruszania `subprocess`


@dataclass(frozen=True)
class Stan:
    """Stan modelu dla panelu: `kod` to dziala, pobieranie albo nie_dziala; `opis` dopowiada powód."""

    kod: str
    opis: str = ""
    procent: int = 0
    usluga: bool = False  # jest plik usługi cv-match: można uruchomić ponownie
    trwa: bool = False  # instalacja w toku
    obslugiwany: bool = True  # system, na którym cv-match instaluje model sam

    @property
    def tekst(self) -> str:
        nazwa = {"dziala": "działa", "pobieranie": f"pobieranie {self.procent}%"}.get(self.kod, "nie działa")
        return f"Model lokalny: {nazwa}"


def adres_modelu(plik_modeli=None) -> str:
    """Adres z `[model_pol]`; brak pliku modele.toml daje adres domyślny.

    Czyta samą sekcję `[model_pol]`: błąd w innej części pliku (np. klucz wpisany wprost) nie trafia do komunikatu.
    """
    plik = modele_plik.znajdz(katalog_obok=REPO / "config", sciezka=plik_modeli)
    if not plik or not Path(plik).is_file():
        return modele_plik.model_pol(None)["adres"]
    try:
        sekcja = tomllib.loads(Path(plik).read_text(encoding="utf-8")).get("model_pol")
    except (OSError, ValueError):
        raise BladInstalacji("Plik ustawień modeli ma błąd i nie mogę odczytać adresu modelu lokalnego.") from None
    try:
        return modele_plik.model_pol(sekcja, Path(plik).name)["adres"]
    except modele_plik.BladPlikuModeli as e:
        raise BladInstalacji(f"Nie mogę odczytać adresu modelu lokalnego: {e}") from None


def zdrowie(adres: str, limit_s: float = 1.5) -> str:
    """Odpowiedź /health serwera modelu: działa, wczytuje model (503) albo brak odpowiedzi."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(adres + "/health", timeout=limit_s) as odp:
            return DZIALA if json.load(odp).get("status") == "ok" else BRAK
    except urllib.error.HTTPError as e:
        return WCZYTUJE if e.code == 503 else BRAK
    except (OSError, ValueError, AttributeError):
        return BRAK


def _zapisz_etap(kat: Path, etap: str, blad: str = "") -> None:
    kat.mkdir(parents=True, exist_ok=True)
    roboczy = kat / (PLIK_STANU + ".nowy")
    roboczy.write_text(json.dumps({"etap": etap, "blad": blad}, ensure_ascii=False), encoding="utf-8")
    roboczy.replace(kat / PLIK_STANU)


def _etap(kat: Path) -> dict:
    try:
        dane = json.loads((kat / PLIK_STANU).read_text(encoding="utf-8"))
        return dane if isinstance(dane, dict) else {}
    except (OSError, ValueError):
        return {}


def _zablokuj(kat: Path):
    """Blokada jednej instalacji naraz (flock znika razem z procesem); None, gdy trzyma ją inny proces."""
    import fcntl  # noqa: PLC0415 — tylko Mac i Linux

    kat.mkdir(parents=True, exist_ok=True)
    plik = open(kat / BLOKADA, "a+")  # noqa: SIM115 — uchwyt trzyma blokadę do końca instalacji
    try:
        fcntl.flock(plik, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        plik.close()
        return None
    return plik


def instalacja_trwa(kat: Path) -> bool:
    if not (kat / BLOKADA).is_file():
        return False
    blokada = _zablokuj(kat)
    if blokada is None:
        return True
    blokada.close()
    return False


def stan(plik_modeli=None, *, system=None, procesor=None, dom=None, zdrowie_fn=None, trwa_fn=instalacja_trwa) -> Stan:
    """Bieżący stan z plików instalacji i odpowiedzi /health; nic nie zapisuje."""
    system, procesor = system or platform.system(), procesor or platform.machine()
    try:
        paczka, adres = mp.archiwum(system, procesor), adres_modelu(plik_modeli)
    except BladInstalacji as e:
        return Stan("nie_dziala", str(e), obslugiwany=False)
    kat, usluga = mp.katalog(system, dom), mu.plik_uslugi(system, dom).is_file()
    trwa, etap = trwa_fn(kat), _etap(kat)
    if trwa and etap.get("etap") != "uruchamianie":
        jest = mp.pobrane(kat, mp.MODEL) + (paczka.rozmiar if mp.program(kat).is_file() else mp.pobrane(kat, paczka))
        return Stan("pobieranie", procent=min(99, jest * 100 // (mp.MODEL.rozmiar + paczka.rozmiar)), usluga=usluga, trwa=True)
    odpowiedz = (zdrowie_fn or zdrowie)(adres)
    if odpowiedz == DZIALA:
        return Stan("dziala", "" if usluga else "Uruchomiony poza cv-match pod tym samym adresem.", usluga=usluga, trwa=trwa)
    if trwa or odpowiedz == WCZYTUJE:
        opis = "Uruchamia się: wczytanie modelu trwa do kilku minut."
    elif etap.get("etap") == "blad":
        opis = str(etap.get("blad") or "Instalacja nie powiodła się.")
    elif etap.get("etap") in ("pobieranie", "uruchamianie"):
        opis = "Instalacja została przerwana. „Zainstaluj” dokończy ją od miejsca przerwania."
    elif not usluga:
        opis = "Nie jest zainstalowany na tym komputerze."
    else:
        opis = "Usługa nie odpowiada. Uruchom ją ponownie."
    return Stan("nie_dziala", opis, usluga=usluga, trwa=trwa)


def _czekaj_na_gotowosc(adres: str, kat: Path, zdrowie_fn, spij, limit_s: int) -> None:
    for _ in range(max(1, limit_s // 2)):
        if zdrowie_fn(adres) == DZIALA:
            return
        spij(2)
    raise BladInstalacji(
        f"Usługa modelu jest założona, ale model nie odpowiedział w {limit_s} s pod adresem {adres}. Log: {kat / mu.LOG}"
    )


def zainstaluj(
    plik_modeli=None, *, system=None, procesor=None, dom=None, otworz=None, uruchom=None, wolne=None,
    zdrowie_fn=None, spij=time.sleep, rdzenie=None, pisz=print, limit_s=LIMIT_GOTOWOSCI_S,
) -> str:
    """Pobiera brakujące pliki, zakłada usługę i czeka na /health; zwraca zdanie o wyniku albo rzuca `BladInstalacji`."""
    system, procesor = system or platform.system(), procesor or platform.machine()
    paczka, adres = mp.archiwum(system, procesor), adres_modelu(plik_modeli)
    numer_portu, kat, zdrowie_fn = mu.port(adres), mp.katalog(system, dom), zdrowie_fn or zdrowie
    blokada = _zablokuj(kat)
    if blokada is None:
        raise BladInstalacji("Instalacja modelu lokalnego już trwa.")
    try:
        if not mu.plik_uslugi(system, dom).is_file() and zdrowie_fn(adres) == DZIALA:
            return f"Model lokalny już działa pod adresem {adres} (uruchomiony poza cv-match). Niczego nie instaluję."
        _zapisz_etap(kat, "pobieranie")
        gotowy_program = mp.program(kat).is_file()
        mp.sprawdz_miejsce(kat, ([] if gotowy_program else [paczka]) + [mp.MODEL], wolne)
        if not gotowy_program:
            pisz(f"Pobieram llama.cpp {mp.WERSJA} ({paczka.nazwa})…")
            mp.rozpakuj(mp.pobierz(paczka, kat, otworz), kat)
            (kat / paczka.nazwa).unlink(missing_ok=True)
        if not (kat / mp.MODEL.nazwa).is_file():
            pisz(f"Pobieram model {mp.MODEL.nazwa} ({mp.gb(mp.MODEL.rozmiar)}, pobrane {mp.gb(mp.pobrane(kat, mp.MODEL))})…")
        model = mp.pobierz(mp.MODEL, kat, otworz, _postep(pisz))
        _zapisz_etap(kat, "uruchamianie")
        usluga = mu.zainstaluj(system, kat, mu.srodowisko(mp.program(kat), model, numer_portu, rdzenie), uruchom, dom, spij)
        pisz(f"Usługa założona ({usluga}); czekam na model…")
        _czekaj_na_gotowosc(adres, kat, zdrowie_fn, spij, limit_s)
        _zapisz_etap(kat, "gotowe")
        return f"Model lokalny działa pod adresem {adres} i wstaje sam po zalogowaniu."
    except BladInstalacji as e:
        _zapisz_etap(kat, "blad", str(e))
        raise
    finally:
        blokada.close()


def _postep(pisz):
    """Wypisuje postęp pobierania co 5% (terminal i log instalacji z panelu)."""
    ostatni = [-1]

    def zglos(plik, jest: int) -> None:
        procent = jest * 100 // plik.rozmiar
        if procent // 5 > ostatni[0]:
            ostatni[0] = procent // 5
            pisz(f"  {plik.nazwa}: {procent}%")

    return zglos


def uruchom_ponownie(*, system=None, dom=None, uruchom=None) -> str:
    system = system or platform.system()
    mu.uruchom_ponownie(system, uruchom, dom)
    _zapisz_etap(mp.katalog(system, dom), "gotowe")  # stary błąd instalacji nie zostaje na ekranie po ponownym starcie
    return "Uruchamiam model lokalny ponownie."


def uruchom_w_tle(polecenie: str, plik_modeli=None, popen=None) -> None:
    """Startuje polecenie tego modułu jako osobny proces; wyjście idzie do logu w katalogu modelu."""
    kat = mp.katalog(platform.system())
    kat.mkdir(parents=True, exist_ok=True)
    argumenty = [sys.executable, "-m", "automat.model_lokalny", polecenie]
    if plik_modeli:
        argumenty += ["--modele", str(plik_modeli)]
    with open(kat / LOG_INSTALACJI, "ab") as wyjscie:
        (popen or _popen)(argumenty, cwd=REPO, stdin=subprocess.DEVNULL, stdout=wyjscie, stderr=subprocess.STDOUT, start_new_session=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("polecenie", choices=("zainstaluj", "uruchom-ponownie", "stan"))
    ap.add_argument("--modele", help="plik modele.toml z sekcją [model_pol] (domyślnie config/modele.toml)")
    a = ap.parse_args(argv)
    try:
        if a.polecenie == "zainstaluj":
            print(zainstaluj(a.modele, pisz=lambda t: print(t, flush=True)))
        elif a.polecenie == "uruchom-ponownie":
            print(uruchom_ponownie())
        else:
            s = stan(a.modele)
            print(f"{s.tekst}{'. ' + s.opis if s.opis else ''}")
            return 0 if s.kod == "dziala" else 1
    except BladInstalacji as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Przerwano. Pobrane części plików zostają: to samo polecenie dokończy instalację.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
