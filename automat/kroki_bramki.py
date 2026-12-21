"""Kroki potoku bez modelu (bramki 0, 0.1, 0.5, 0.6 skilla `dopasuj-cv`): wiersz, tryb, kanał, żywotność.

Krok kanału (bramka 0.5) leży w `kroki_kanal.py`. Każdy krok dostaje `Kontekst` i albo kończy się bez wyjątku, albo rzuca `Zatrzymanie` (powód i
cytat, stan ZATRZYMANA) albo `RolaWygasla` (cytat; potok zapisuje odrzut przez magazyn albo
zatrzymuje ofertę przy `auto_odrzut_zapis = false`). Narzędzia z `bin/` i `skills/` dochodzą
przez `Narzedzia`, które testy podmieniają atrapą. Zasady: `skills/dopasuj-cv/references/tryb-samodzielny.md`.
"""

from __future__ import annotations

import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from automat import cykl_linkedin, slad
from automat import rozstrzygniecia as roz
from automat import polityka_oceny, teczka, zwiad_api
from automat.dane import katalog as katalog_danych
from automat import wybor_trybu
from odsiew import filtry_zrodla, tryb_pracy

DOPISEK = re.compile(r"\n*\[DOCIĄGNIĘTE[^\]]*\]")


class Zatrzymanie(Exception):
    """Oferta kończy w stanie ZATRZYMANA z jednym powodem i cytatem."""

    def __init__(self, powod: str, cytat: str = ""):
        super().__init__(powod)
        self.powod, self.cytat = powod, cytat


class RolaWygasla(Exception):
    """Twardy dowód wygaśnięcia z cytatem: jedyny odrzut automatu."""

    def __init__(self, cytat: str):
        super().__init__(cytat)
        self.cytat = cytat


def _modul(sciezka: Path, nazwa: str):
    """Ładuje skrypt z myślnikiem w nazwie jako moduł (bez uruchamiania jego `main`)."""
    spec = importlib.util.spec_from_file_location(nazwa, sciezka)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m



class Narzedzia:
    """Istniejące narzędzia repozytorium wołane przez kroki; testy dają własną atrapę."""

    def __init__(
        self,
        repo: Path,
        dane: str | None = None,
        opisy: dict | None = None,
        kon=None,
    ):
        self.repo = Path(repo)
        self.opisy = dict(opisy or {})  # `[opisy]` z automat.toml: crawl4ai_url, crawl4ai_klucz, flaresolverr_url
        self._kon = kon
        self.dane = katalog_danych({"dane": dane}, self.repo)
        if dane:
            os.environ["CV_MATCH_DANE"] = str(self.dane)
        sys.path.insert(0, str(self.repo / "bin"))

    def zywotnosc(self, url: str) -> dict:
        sprawdz = _modul(self.repo / "bin/sprawdz-zywotnosc.py", "sprawdz_zywotnosc").sprawdz
        with cykl_linkedin.dla_adresu(url, self._kon):  # pisanie trwa obok pobierania: miejsce we wspólnej puli LinkedIna
            return sprawdz(url)

    @slad.wezel("Kanał: zwiad")
    def zwiad_kanalu(self, firma: str, tytul: str, url: str) -> dict:
        return _modul(self.repo / "bin/zwiad-kanal-bez-ai.py", "zwiad_kanal").zwiad(firma, tytul, url)

    @slad.wezel("Kanał: sprawdzenie adresu")
    def sprawdz_link_kanalu(self, url: str, firma: str, tytul: str) -> dict:
        return _modul(self.repo / "bin/zwiad-kanal-bez-ai.py", "zwiad_kanal").sprawdz_link(url, firma, tytul)

    def dociagnij(self, wiersz: dict) -> tuple:
        import dociagnij_opisy  # moduł z bin/, ładowany dopiero przy potrzebie

        if self.opisy.get("crawl4ai_url"):  # adresy i klucz z konfiguracji, nie z zasobów autora
            dociagnij_opisy.CRAWL4AI_URL = self.opisy["crawl4ai_url"]
            dociagnij_opisy.CRAWL4AI_KLUCZ = self.opisy.get("crawl4ai_klucz", "")
            dociagnij_opisy._TOKEN_CRAWL4AI = None
        if self.opisy.get("flaresolverr_url"):
            dociagnij_opisy.FLARESOLVERR_URL = self.opisy["flaresolverr_url"]

        row = {"Job ID": wiersz.get("job_id"), "Job URL": wiersz.get("url"), "zrodlo": wiersz.get("zrodlo")}
        dane = polityka_oceny.wczytaj_dane_konta(self._kon)
        minimum = filtry_zrodla.prog_opisu(row, "min_pobrany_opis", dane=dane)
        return dociagnij_opisy.opis_dla(row, min_opis=minimum)

    def zwiad_api(self, url: str) -> dict | None:
        return zwiad_api.zwiad(url)

    def _crawl4ai_klucz(self) -> str:
        from automat import sekret

        if not (self.opisy.get("crawl4ai_url") and self.opisy.get("crawl4ai_klucz")):
            return ""
        try:
            return sekret.odczytaj(self.opisy["crawl4ai_klucz"])
        except sekret.BladSekretu:
            return ""

    def czytaj_strone(self, url: str) -> dict:
        """Strona jako tekst pobrana kodem (Crawl4AI z `[opisy]`, gdy ustawiony): `{status, markdown, error, …}`."""
        from automat.narzedzia import czytaj_strone as cs
        return cs.czytaj(url, self.opisy.get("crawl4ai_url", ""), self._crawl4ai_klucz())

    def czytaj_tryb_strony(self, url: str, *, html: str = "", zwiad_api_dane: dict | None = None, tytuly=(), pole_rozstrzyga=None,
                           tekst_ma_tryb=None) -> dict:
        """Pola trybu i odizolowana treść ogłoszenia ze strony pracodawcy (Crawl4AI najwyżej raz dla pustej strony)."""
        from automat import tryb_strony
        from automat.narzedzia import czytaj_strone as cs

        crawl_url = str(self.opisy.get("crawl4ai_url") or "").strip()
        crawl_fn = (lambda u: cs.html_przez_crawl4ai(u, crawl_url, self._crawl4ai_klucz(), timeout=60)) if crawl_url else None
        return tryb_strony.pobierz_dane_strony(url, html=html, zwiad_api_dane=zwiad_api_dane, tytuly=tytuly, crawl4ai_fn=crawl_fn,
                                               pole_rozstrzyga=pole_rozstrzyga, tekst_ma_tryb=tekst_ma_tryb)

    def zrzut_strony(self, url: str) -> bytes | None:
        """Prawdziwy zrzut ekranu PNG strony formularza przez Crawl4AI; None, gdy niedostępny."""
        from automat.narzedzia import czytaj_strone as cs
        return cs.zrzut(url, self.opisy.get("crawl4ai_url", ""), self._crawl4ai_klucz())

    def baza(self) -> str:
        """Cała baza faktów (`<dane>/baza-nowa/`)."""
        from automat import baza_tekst

        return baza_tekst.wczytaj(self.dane)


@dataclass
class Kontekst:
    """Wszystko, czego krok potrzebuje: ustawienia, magazyn, teczka, pytania, wiersz oferty."""

    kon: object
    magazyn: object
    narzedzia: object
    kat: Path
    pytania: teczka.Pytania
    oferta: dict
    dane: dict = field(default_factory=dict)  # wyniki kroków dla kolejnych (kanał, formularz)
    brama: object = None  # automat.brama.Brama (kroki modelu)
    uzycie: dict = field(default_factory=dict)  # zużycie bieżącego kroku (zeruje potok)
    model: str = ""  # model ostatniego wywołania w bieżącym kroku
    krok: str = ""  # nazwa bieżącego kroku
    stan: object = None  # automat.stan.Stan (historia rozstrzygnięć i decyzji)


def rozdziel_opis(opis: str) -> tuple:
    """(treść ogłoszenia, dopiski odsiewu). Dopiski zaczynają się od znacznika „[DOCIĄGNIĘTE …]”."""
    m = DOPISEK.search(opis or "")
    if not m:
        return (opis or "").strip(), ""
    return opis[: m.start()].strip(), opis[m.start() :].strip()


def krok_wiersz(k: Kontekst) -> None:
    """Pełny wiersz z Baserow, pusty status, czysty opis (624 z krótkim opisem: dociągnięcie)."""
    w = k.magazyn.wiersz(k.oferta["tab"], k.oferta["id"])
    k.oferta.update(w)
    if w["status"]:
        raise Zatrzymanie("status w Baserow już jest", w["status"][:200])
    opis, dopiski = rozdziel_opis(w["opis"])
    if w["tab"] == 624 and len(opis) < int(k.kon["potok"]["min_dlugosc_opisu"]):
        nowy, blad = k.narzedzia.dociagnij(w)
        if nowy and len(nowy) > len(opis):
            opis = nowy.strip()
        else:
            k.pytania.dodaj(
                "wiersz",
                f"Opis z pracuj.pl ma {len(opis)} znaków, dociągnięcie nieudane ({blad}).",
            )
    if len(opis) < k.kon["potok"]["min_opis_potoku"]:
        raise Zatrzymanie(
            "opis oferty za krótki do pracy", f"{len(opis)} znaków w Job Description"
        )
    k.dane["opis"] = opis
    teczka.zapisz(k.kat, "_surowe/opis-oferty.txt", opis)
    teczka.zapisz(
        k.kat,
        "_surowe/wiersz-baserow.json",
        {**w, "opis": opis, "dopiski_odsiewu": dopiski},
    )

def krok_tryb(k: Kontekst) -> None:
    """Zachowuje werdykt odsiewu w teczce. Pytania obsługuje wybór oferty."""
    wynik = tryb_pracy.odczytaj(k.oferta)
    if wynik:
        teczka.zapisz(k.kat, "_surowe/tryb-pracy.json", wynik)
    if (wynik.get('werdykt') == tryb_pracy.NIE_PASUJE
            and not wybor_trybu.potwierdzony(roz.wczytaj(k.kat))
            and 'tryb' not in (k.dane.get('pomin_kontrole') or set())):
        raise Zatrzymanie('tryb pracy nie pasuje do Profilu', wynik['cytat'])


def sprawdz_zywotnosc(k: Kontekst, url: str) -> dict:
    """Wynik kroku żywotności dla `url` zapisany w teczce; MARTWA z cytatem kończy się wyjątkiem `RolaWygasla`."""
    w = k.narzedzia.zywotnosc(url)
    teczka.zapisz(k.kat, "_surowe/zywotnosc.json", w)
    if w.get("werdykt") == "MARTWA":
        raise RolaWygasla(w.get("cytat") or ", ".join(w.get("znaczniki") or []))
    return w


def sprawdz_zywotnosc_ogloszenia(k: Kontekst) -> None:
    """Przy braku ścieżki aplikowania sprawdza samo ogłoszenie i przekazuje wyłącznie dowód wygaśnięcia."""
    adres = str(k.oferta.get("url") or k.oferta.get("kanal_url") or "").strip()
    if not adres.startswith(("http://", "https://")):
        return
    try:
        sprawdz_zywotnosc(k, adres)
    except RolaWygasla:
        raise
    except Exception:  # noqa: BLE001 — błąd pomocniczego sprawdzenia zachowuje pierwotny powód zatrzymania
        return


def krok_zywotnosc(k: Kontekst) -> None:
    """Zapisuje flagę do sprawdzenia przy wysyłce, jeśli żywotność strony jest niepotwierdzona."""
    url = str(k.dane.get("kanal_url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return
    w = sprawdz_zywotnosc(k, url)
    if w.get("werdykt") in ("NIEPEWNA", "BLAD"):
        k.pytania.dodaj(
            "0.6 żywotność",
            "Nie udało się potwierdzić żywotności strony ogłoszenia. Sprawdź ogłoszenie przy wysyłce.",
            f"{w.get('werdykt', '')}: {w.get('szczegol', '')}".strip(": ") or url,
        )
