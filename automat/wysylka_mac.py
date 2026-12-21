"""Agent wysyłki na Macu (faza 3): bieg pobiera zadanie z serwera strony, przejmuje je, wysyła albo próbuje, odsyła wynik.

Uruchomienie ręczne: `python3 -m automat.wysylka_mac --config <wysylka-mac.toml> --raz` (launchd co
5 minut dopiero po zgodzie; wzór plist w config/przyklad). Przed przejęciem sprawdza teczkę w lokalnym
`wyniki/` (Syncthing) i sha256 plików; bez tego zadania nie rusza. Dziennik `<stan>/dziennik.jsonl`
trzyma przejęcia, „klikam” i wyniki nieodesłane; przy starcie najpierw odsyła zaległe wyniki, a zadanie
z „klikam” bez wyniku kończy jako WYSLANA_NIEPOTWIERDZONA. Status w Baserow zapisuje tylko serwer.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automat import konfiguracja_mac as km
from automat import poczta_skan
from automat import przegladarka
from automat import stan as st
from automat import teczka as tk
from automat import zywotnosc_ogloszenia as zo
from automat.agent_wysylki import Stop
from automat.klient_serwera import BladSerwera, Klient
from automat.odmowy import DOMYSLNE_MIN, Odmowy, system_zadania
from automat.przegladarka import BladPrzegladarki
from automat.przebieg_wysylki import Przebieg, pliki_teczki


class Dziennik:
    """Plik JSONL zdarzeń biegu na Macu: przyjete, klikam, wynik (odeslany true/false)."""

    def __init__(self, katalog: Path):
        katalog.mkdir(parents=True, exist_ok=True)
        self.plik = katalog / "dziennik.jsonl"

    def dopisz(self, zdarzenie: str, id_: int, **dane) -> None:
        wpis = {"czas": st.teraz(), "zdarzenie": zdarzenie, "id": id_, **dane}
        with open(self.plik, "a", encoding="utf-8") as f:
            f.write(json.dumps(wpis, ensure_ascii=False) + "\n")

    def stan_zadan(self) -> dict:
        """id → ostatnie zdarzenia (przyjete, klikam, wynik z polem odeslany)."""
        wynik: dict = {}
        if not self.plik.is_file():
            return wynik
        for linia in self.plik.read_text(encoding="utf-8").splitlines():
            try:
                w = json.loads(linia)
            except ValueError:
                continue
            wynik.setdefault(w["id"], {})[w["zdarzenie"]] = w
        return wynik


class KlientZDziennikiem:
    """Klient serwera: „klikam” najpierw na serwerze, potem w dzienniku Maca (przeżyje awarię Maca)."""

    def __init__(self, klient: Klient, dziennik: Dziennik):
        self.k, self.d = klient, dziennik

    def klikam(self, id_: int) -> None:
        """Najpierw serwer (błąd = BladSerwera i brak kliknięcia), potem dziennik Maca."""
        self.k.klikam(id_)
        self.d.dopisz("klikam", id_)


def odeslij_zalegle(klient: Klient, dz: Dziennik, log) -> None:
    """Wyniki nieodesłane i „klikam” bez wyniku: odsyła na serwer (409 = serwer już ma wynik)."""
    for id_, z in dz.stan_zadan().items():
        if "odeslany_pozniej" in z:
            continue
        w = z.get("wynik")
        if w and not w.get("odeslany"):
            dane = (w["stan"], w["powod"], w.get("dowod", {}))
        elif "klikam" in z and not w:
            dane = (
                st.WYSLANA_NIEPOTW,
                "bieg przerwany po kliknięciu wysyłki",
                {"kliknieto_wyslij": True},
            )
        elif "przyjete" in z and not w:  # bieg padł przed kliknięciem: bezpieczne zatrzymanie
            dane = (st.ZATRZYMANA, "bieg agenta przerwany przed kliknięciem wysyłki", {})
        else:
            continue
        try:
            klient.wynik(id_, *dane)
        except BladSerwera as e:
            if e.kod != 409:
                log(f"zadanie {id_}: wynik dalej nieodesłany ({e})")
                continue
        dz.dopisz("odeslany_pozniej", id_, stan=dane[0])
        log(f"zadanie {id_}: odesłany zaległy wynik {dane[0]}")


def gotowa_teczka(kon, z: dict) -> Path | None:
    """Teczka oferty w lokalnym wyniki/ z plikami zgodnymi z do-wysylki.json; inaczej None (czekamy na sync)."""
    kat = tk.znajdz(
        Path(kon["sciezki.wyniki"]).expanduser(), int(z["tab"]), int(z["wiersz"])
    )
    if kat is None or not (kat / "do-wysylki.json").is_file():
        return None
    try:
        d, _ = pliki_teczki(kat)
    except (Stop, OSError, ValueError):
        return None
    if z.get("sha256") and z["sha256"] != (d.get("sha256") or {}):
        return None  # Syncthing nie dowiózł jeszcze wersji z serwera
    return kat


def bieg(
    kon,
    klient: Klient,
    dz: Dziennik,
    fabryka,
    log,
    tylko: int | None = None,
    odmowy: Odmowy | None = None,
    zywotnosc=None,
) -> int:
    """Jedno zadanie: przejęcie, przebieg, wynik. Zwraca liczbę obsłużonych zadań (0 albo 1).

    Po odmowie portalu system stoi przez `odczekanie_po_odmowie_min` (plik `odmowy.json` obok dziennika).
    `zywotnosc(url)` (werdykt ZYWA/MARTWA/NIEPEWNA/BLAD) sprawdza ogłoszenie przed startem przeglądarki:
    MARTWA kończy zadanie bez przeglądarki i bez wysyłki; None wyłącza sprawdzenie (testy bez sieci).
    """
    odeslij_zalegle(klient, dz, log)
    poczta_wykonana = False
    if tylko is None:
        poczta_wykonana = poczta_skan.obsluz_zlecenie(kon, klient, log)
    odm = odmowy or Odmowy(dz.plik.parent / "odmowy.json")
    for z in klient.zadania():
        if tylko is not None and int(z["id"]) != tylko:
            continue
        teczka = gotowa_teczka(kon, z)
        if teczka is None:
            log(
                f"zadanie {z['id']} ({z['tab']}/{z['wiersz']}): teczki albo zgodnych plików jeszcze nie ma"
            )
            continue
        system = system_zadania(kon, teczka)
        czeka = odm.pozostalo_min(system) if system else 0
        if czeka:
            log(
                f"zadanie {z['id']}: system {system} stoi po odmowie portalu, jeszcze około {czeka} min"
            )
            continue
        zdjete = zo.zdjete_przed_przegladarka(teczka, zywotnosc) if zywotnosc else None
        if zdjete:
            log(f"zadanie {z['id']}: ogłoszenie zdjęte ({zdjete.cytat[:80]}), przeglądarka nie startuje")
            sterownik = brama = kandydat = None
        else:
            try:  # przeglądarka przed przejęciem: gdy nie wystartuje (np. za mało pamięci), zadanie zostaje na serwerze
                sterownik, brama, kandydat = fabryka(kon)
            except BladPrzegladarki as e:
                log(f"zadanie {z['id']}: przeglądarka nie wystartowała, zadania nie przejmuję ({e})")
                raise  # to porażka biegu, nie „brak zadań”: main kończy kodem ≠ 0, żeby harmonogram ją widział
        try:
            try:
                zadanie = klient.przyjmij(int(z["id"]), kon["kto"])
            except BladSerwera as e:
                if e.kod != 409:
                    raise
                log(f"zadanie {z['id']}: przejął je już ktoś inny")
                continue
            dz.dopisz("przyjete", zadanie["id"], tryb=zadanie["tryb"], teczka=str(teczka))
            p = Przebieg(
                kon,
                zadanie,
                teczka,
                sterownik,
                brama,
                KlientZDziennikiem(klient, dz),
                kandydat,
                dziennik_mac=str(dz.plik),
                zdjete=zdjete,
            )
            stan, powod, wynik = p.uruchom()
            if system and Odmowy.po_odmowie(powod):
                minuty = int(
                    (kon.dane.get("przegladarka") or {}).get(
                        "odczekanie_po_odmowie_min", DOMYSLNE_MIN
                    )
                )
                try:
                    odm.zapisz(system, minuty)
                except OSError as e:  # wynik zadania ważniejszy niż odczekanie
                    log(f"odmowy.json: zapis nieudany ({e})")
                log(f"system {system}: portal odmówił, nie biorę jego zadań przez {minuty} min")
            dz.dopisz(
                "wynik", zadanie["id"], stan=stan, powod=powod, dowod=wynik, odeslany=False
            )
            try:
                klient.wynik(zadanie["id"], stan, powod, wynik)
                dz.dopisz("odeslany_pozniej", zadanie["id"], stan=stan)
            except BladSerwera as e:
                log(
                    f"zadanie {zadanie['id']}: wynik {stan} nieodesłany, ponowię w następnym biegu ({e})"
                )
            log(f"zadanie {zadanie['id']}: {stan} — {powod[:160]}")
            return 1
        finally:
            if sterownik is not None:
                przegladarka.sprzatnij(sterownik)  # Chrome żyje tylko w biegu (Safari: nic do zrobienia)
    return 1 if poczta_wykonana else 0


def fabryka_prawdziwa(kon) -> tuple:
    """Przeglądarka z `[przegladarka]` (Safari albo Chrome), bramka modelu z vps/model.py, dane kandydata."""
    from automat.brama import Brama  # ładuje vps/model dopiero tutaj

    brama, kandydat = Brama(kon, log=print), km.kandydat(kon)
    return przegladarka.nowa(kon), brama, kandydat  # przeglądarka na końcu: nic jej nie zostawia, gdy wcześniejsze kroki padną


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument(
        "--config", help="wysylka-mac.toml (albo zmienna CV_MATCH_MAC_CONFIG)"
    )
    a.add_argument(
        "--raz",
        action="store_true",
        help="jedno zadanie i koniec (tak działa też launchd)",
    )
    a.add_argument("--zadanie", type=int, help="tylko zadanie o tym numerze")
    a.add_argument(
        "--lista", action="store_true", help="pokaż zadania czekające i nic nie rób"
    )
    a.add_argument(
        "--sprawdz-poczte", action="store_true", help="odśwież migawkę poczty i wyślij wynik do panelu"
    )
    arg = a.parse_args(argv)
    kon = km.wczytaj(arg.config)
    katalog = Path(kon["sciezki.stan"]).expanduser()
    dz = Dziennik(katalog)
    klient = Klient(kon["serwer"], km.api_token(kon))
    if arg.lista:
        print(json.dumps(klient.zadania(), ensure_ascii=False, indent=1))
        return 0
    with open(katalog / "wysylka.lock", "w") as blokada:
        try:
            fcntl.flock(blokada, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("inny bieg wysyłki trwa: koniec")
            return 0

        def log(t):
            print(f"{time.strftime('%H:%M:%S')} {t}", flush=True)

        try:
            if arg.sprawdz_poczte:
                wyn = poczta_skan.skanuj_i_wyslij(kon, klient, log)
                return 0 if wyn.get("wynik") == "ok" else 1
            n = bieg(
                kon, klient, dz, fabryka_prawdziwa, log, arg.zadanie, zywotnosc=zo.sprawdz
            )
        except BladSerwera as e:
            log(f"serwer strony: {e}")
            return 1
        except BladPrzegladarki as e:
            log(f"przeglądarka nie wystartowała, bieg bez wysyłki: {e}")
            return 1
    if not n:
        print("brak zadań do wysyłki")
    return 0


if __name__ == "__main__":
    sys.exit(main())
