"""Logowanie do portalu pracy w oknie Chrome automatu: otwiera stronę logowania, czeka na koniec, sprawdza sesję.

Uruchomienie: `python3 -m automat.chrome_logowanie --config <wysylka-mac.toml> --system pracuj|linkedin [--start|--sprawdz]`.
Człowiek loguje się sam w otwartym oknie (2FA, kod SMS i captcha też tam). Trzy tryby:
bez flagi czeka na Enter w terminalu; `--start` (z panelu, bez terminala) czeka, aż panel położy znacznik „gotowe”
(`logowanie-<system>.gotowe` w `sciezki.stan`; odpytuje co 2 s, limit `[przegladarka] limit_logowania_s`, domyślnie 900);
`--sprawdz` tylko otwiera Chrome i sprawdza sesję (błąd przeglądarki nie zmienia stanu, tylko dopisuje pole `blad`). Sesję ocenia na stronie sprawdzenia (`adres_sprawdzenia_sesji`; bez niej na
stronie, na której zostało okno, a w `--sprawdz` na stronie logowania). Wynik trafia do `sesje.json` (`sesje_portali`).
Na końcu zamyka Chrome czysto, żeby ciasteczka zapisały się w profilu. Bierze tę samą blokadę `wysylka.lock` co bieg wysyłki.
Kody wyjścia: 0 sesja żyje, 1 brak sesji albo błąd, 2 trwa bieg wysyłki (stan sesji bez zmian).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automat import blokada
from automat import konfiguracja_mac as km
from automat import safari_js as sj
from automat import sesja_portalu
from automat import sesje_portali as sesje
from automat.chrome import Chrome
from automat.konfiguracja import BladKonfiguracji
from automat.przegladarka import BladPrzegladarki


def sprawdz_sesje(chrome, system, spij=time.sleep) -> str:
    """Powód braku sesji (ekran logowania, odmowa portalu) albo pusty tekst, gdy sesja żyje."""
    if system.adres_sprawdzenia_sesji:
        chrome.idz(system.adres_sprawdzenia_sesji)
    for _ in range(20):
        spij(1)
        try:
            if not chrome.czy_laduje():
                break
        except BladPrzegladarki:
            continue
    spis, tekst = chrome.js(sj.SPIS), chrome.js(sj.TEKST).get("tekst", "")
    return sesja_portalu.powod_sesji(spis, tekst, system.nazwa)


LIMIT_LOGOWANIA_S = 900  # domyślny czas na logowanie w oknie (tryb --start)
CO_S = 2  # co ile sekund --start sprawdza, czy panel położył znacznik „gotowe”


def limit_logowania(kon) -> int:
    """Limit czekania w `--start` z `[przegladarka] limit_logowania_s`; zła albo brakująca wartość to domyślne 900 s."""
    v = kon.dane["przegladarka"].get("limit_logowania_s", LIMIT_LOGOWANIA_S)
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else LIMIT_LOGOWANIA_S


def czekaj_na_znacznik(plik: Path, limit_s: int, spij=time.sleep) -> bool:
    """True, gdy znacznik pojawił się przed upływem limitu (odpytuje co `CO_S` s)."""
    for _ in range(max(1, limit_s // CO_S)):
        if plik.exists():
            return True
        spij(CO_S)
    return plik.exists()


def _w_oknie(chrome, system, kat, tryb, wejscie, spij, wypisz, limit_s) -> tuple:
    """Część z oknem Chrome: (stan, powód) wg trybu. Błędy przeglądarki puszcza wyżej."""
    nazwa = system.nazwa
    if tryb == "sprawdz":  # świeżo uruchomiony Chrome nie ma karty okna: bez `otworz` nie zadziała ani `idz`, ani `js`
        chrome.otworz(system.adres_sprawdzenia_sesji or system.adres_logowania)  # bez adresu sprawdzenia: strona logowania, nie pusta karta
    else:
        chrome.otworz(system.adres_logowania)
    doszlo = True
    if tryb == "start":
        sesje.zapisz(kat, nazwa, sesje.LOGOWANIE_TRWA)
        wypisz(f"Zaloguj się do {nazwa} w oknie Chrome (kod SMS, 2FA i captcha też tam). Gdy skończysz, kliknij „Gotowe” w panelu.")
        doszlo = czekaj_na_znacznik(sesje.znacznik(kat, nazwa), limit_s, spij)
    elif tryb == "enter":
        wypisz(f"Zaloguj się do {nazwa} w oknie Chrome (kod SMS, 2FA i captcha też tam). Gdy skończysz, wciśnij Enter.")
        wejscie()
    powod = sprawdz_sesje(chrome, system, spij)
    if not doszlo:
        return sesje.NIE_DOKONCZONO, f"nie kliknięto „Gotowe” w ciągu {max(1, limit_s // 60)} min"
    return (sesje.NIEZALOGOWANE, powod) if powod else (sesje.ZALOGOWANE, "")


def zaloguj(
    kon,
    nazwa: str,
    wejscie=input,
    fabryka=Chrome.uruchom,
    spij=time.sleep,
    wypisz=print,
    tryb: str = "enter",
) -> int:
    """Całe logowanie albo sprawdzenie jednego systemu (`tryb`: enter, start, sprawdz); zwraca kod wyjścia (0, 1 albo 2)."""
    system = kon.systemy.get(nazwa)
    if system is None:
        wypisz(
            f"brak systemu {nazwa} w systemy.toml (jest: {', '.join(sorted(kon.systemy))})"
        )
        return 1
    if not system.adres_logowania:
        wypisz(f"system {nazwa}: w systemy.toml brak adres_logowania")
        return 1
    if kon.dane["przegladarka"]["rodzaj"] != "chrome":
        wypisz(
            'logowanie dotyczy Chrome: ustaw [przegladarka] rodzaj = "chrome" (Safari: zaloguj się w nim ręcznie)'
        )
        return 1
    kat = Path(kon["sciezki.stan"]).expanduser()
    zamek = blokada.zajmij(kat / "wysylka.lock")
    if zamek is None:
        wypisz("inny bieg wysyłki trwa: spróbuj po jego końcu")
        return 2
    chrome, powod = None, "przerwane"
    stan = None if tryb == "sprawdz" else sesje.NIE_DOKONCZONO  # None: nie ma werdyktu o sesji (błąd przeglądarki w --sprawdz)
    try:
        if tryb == "start":
            sesje.znacznik(kat, nazwa).unlink(missing_ok=True)  # znacznik sprzed tego logowania nie może go skończyć
        chrome = fabryka(kon.dane["przegladarka"])
        stan, powod = _w_oknie(chrome, system, kat, tryb, wejscie, spij, wypisz, limit_logowania(kon))
    except (BladPrzegladarki, EOFError, KeyboardInterrupt) as e:
        powod = f"przerwane ({type(e).__name__}: {e})"
        stan = None if tryb == "sprawdz" else sesje.NIE_DOKONCZONO  # błąd przeglądarki nie jest werdyktem o sesji
        wypisz(f"sesja {nazwa}: {powod}")
    finally:
        if chrome is not None:
            chrome.sprzatnij()  # Browser.close: ciasteczka lądują w profilu dopiero po czystym wyjściu
        try:
            if stan is None:
                sesje.zapisz_blad(kat, nazwa, powod)  # poprzedni stan sesji zostaje, powód błędu idzie do osobnego pola
            else:
                sesje.zapisz(kat, nazwa, stan, powod)
        except OSError as e:
            wypisz(f"sesja {nazwa}: nie zapisałem stanu ({e})")
        zamek.close()
        if tryb == "start":
            sesje.znacznik(kat, nazwa).unlink(missing_ok=True)
    if stan == sesje.ZALOGOWANE:
        wypisz(f"sesja {nazwa}: zalogowana")
        return 0
    if stan == sesje.NIEZALOGOWANE and not powod.startswith("przerwane"):
        wypisz(f"sesja {nazwa}: NIEzalogowana: {powod}")
    elif stan == sesje.NIE_DOKONCZONO and not powod.startswith("przerwane"):
        wypisz(f"sesja {nazwa}: nie dokończono logowania: {powod}")
    return 1


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument(
        "--config", help="wysylka-mac.toml (albo zmienna CV_MATCH_MAC_CONFIG)"
    )
    a.add_argument(
        "--system",
        required=True,
        help="nazwa systemu z systemy.toml, np. pracuj albo linkedin",
    )
    tryb = a.add_mutually_exclusive_group()
    tryb.add_argument("--start", action="store_true", help="tryb panelu: czeka na znacznik „gotowe” zamiast na Enter")
    tryb.add_argument("--sprawdz", action="store_true", help="tylko sprawdza, czy sesja żyje")
    arg = a.parse_args(argv)
    try:
        kon = km.wczytaj(arg.config)
    except BladKonfiguracji as e:
        print(f"konfiguracja: {e}")
        return 1
    return zaloguj(kon, arg.system, tryb="start" if arg.start else "sprawdz" if arg.sprawdz else "enter")


if __name__ == "__main__":
    sys.exit(main())
