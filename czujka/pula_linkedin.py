"""Jedna pula równoczesnych zapytań do LinkedIna (listy fraz i opisy ofert) z ponowieniem po odmowie.

Decyzja D-2026-12-17-02: najwyżej `zapytan_naraz` zapytań w tej samej chwili i bez przerwy po udanym zapytaniu. Odmowa
(403, 429, ściana logowania, czyli `Blokada`) wraca po `przerwa_po_odmowie_s`, a `odmow_pod_rzad` odmów tego samego
zapytania pod rząd zatrzymuje całą pulę: żadne inne zapytanie (nowe, po pauzie ani czekające na miejsce) już nie wychodzi,
więc czujka i dociąganie opisów kończą LinkedIna z tym samym powodem. Błąd 5xx i błąd sieci (`BladPrzejsciowy`) wraca
od razu, bez przerwy, i zeruje serię odmów; takich ponowień jednego zapytania jest najwyżej `ponowien_bledu`.
Pula jest wspólna dla czujki i dociągania opisów w równoległym cyklu (`KoordynatorCyklu.zamek_linkedin`); poza cyklem
każdy bieg ma własną. Czekanie przed ponowieniem idzie przez funkcję wołającego (`czekaj`), więc budżet czasu czujki
i atrapa zegara w testach działają jak przy dawnych pauzach. `Statystyki` liczą zapytania wysłane w sieć, odmowy, najdłuższą serię odmów
oraz czas list i opisów (czas zegara, w którym trwało choć jedno zapytanie danego rodzaju).
"""

from __future__ import annotations

import sys
import threading
import time
import tomllib
from contextlib import contextmanager, nullcontext
from functools import lru_cache

from czujka.http import BladPrzejsciowy, Blokada, NieWyslano, PrzekroczonyBudzet

DOMYSLNE = {"zapytan_naraz": 5, "przerwa_po_odmowie_s": 3, "odmow_pod_rzad": 20}
GRANICE = {"zapytan_naraz": (1, 20), "przerwa_po_odmowie_s": (0, 600), "odmow_pod_rzad": (1, 1000)}
PONOWIEN_BLEDU = 2  # ile razy jedno zapytanie czujki wraca po 5xx albo błędzie sieci (jak dawniej dwa odczekania klienta)


class LinkedinZatrzymany(Blokada):
    """Zapytanie nie wyszło, bo pula już stoi (limit odmów innego zapytania) albo bieg się skończył; tekst to powód zatrzymania."""


@lru_cache(maxsize=None)
def _ostrzez(klucz: str) -> None:
    print(f"OSTRZEŻENIE: {klucz} jest wycofany i nie zmienia tempa LinkedIna (pula zapytań: zapytan_naraz, "
          "przerwa_po_odmowie_s, odmow_pod_rzad).", file=sys.stderr)


def pomin_wycofane(ust: dict, sekcja: str = "portale.linkedin") -> dict:
    """Usuwa z ustawień LinkedIna wycofane `tempo_s` i `backoff_s` (z jednym ostrzeżeniem na klucz); zwraca te same ustawienia."""
    for klucz in ("tempo_s", "backoff_s"):  # dawne tempo i odczekania LinkedIna: czytane tylko po to, żeby ostrzec
        if klucz in ust:
            del ust[klucz]
            _ostrzez(f"{sekcja}.{klucz}")
    return ust


def sprawdz_pule(ust: dict, sekcja: str = "portale.linkedin") -> str:
    """Pusty napis, gdy liczby puli mieszczą się w granicach panelu, inaczej opis błędu (po polsku)."""
    for klucz, (od, do) in GRANICE.items():
        v = ust.get(klucz, DOMYSLNE[klucz])
        calkowita = klucz != "przerwa_po_odmowie_s"
        if isinstance(v, bool) or not isinstance(v, (int, float)) or (calkowita and not isinstance(v, int)) or not od <= v <= do:
            rodzaj = "liczbą całkowitą" if calkowita else "liczbą"
            return f"{sekcja}.{klucz} musi być {rodzaj} od {od} do {do}, jest: {v!r}"
    return ""


class Statystyki:
    """Liczniki jednego biegu: zapytania wysłane w sieć (także odrzucone i ponowione), odmowy, najdłuższa seria odmów i czas każdego rodzaju zapytań."""

    def __init__(self, zegar=time.monotonic):
        self._zegar = zegar
        self._zamek = threading.Lock()
        self.zapytania = 0
        self.odmowy = 0
        self.najdluzsza_seria = 0
        self.czas_s: dict[str, float] = {}
        self._trwa: dict[str, int] = {}
        self._od: dict[str, float] = {}

    def poczatek(self, rodzaj: str) -> None:
        with self._zamek:
            if not self._trwa.get(rodzaj):
                self._od[rodzaj] = self._zegar()
            self._trwa[rodzaj] = self._trwa.get(rodzaj, 0) + 1

    def koniec(self, rodzaj: str) -> None:
        with self._zamek:
            self._trwa[rodzaj] -= 1
            if not self._trwa[rodzaj]:
                self.czas_s[rodzaj] = self.czas_s.get(rodzaj, 0.0) + max(0.0, self._zegar() - self._od[rodzaj])

    def zapytanie(self) -> None:
        with self._zamek:
            self.zapytania += 1

    def odmowa(self, seria: int) -> None:
        with self._zamek:
            self.odmowy += 1
            self.najdluzsza_seria = max(self.najdluzsza_seria, seria)

    def podsumowanie(self) -> str:
        """Np. „zapytań: 171, odmów: 189, najdłuższa seria odmów: 4, czas list: 216 s, czas opisów: 0 s”."""
        return (f"zapytań: {self.zapytania}, odmów: {self.odmowy}, najdłuższa seria odmów: {self.najdluzsza_seria}, "
                f"czas list: {round(self.czas_s.get('lista', 0.0))} s, czas opisów: {round(self.czas_s.get('opis', 0.0))} s")


class PulaLinkedin:
    """Najwyżej `naraz` równoczesnych zapytań; odmowa wraca po przerwie, `odmow_pod_rzad` odmów pod rząd zatrzymuje pulę."""

    def __init__(self, naraz: int = DOMYSLNE["zapytan_naraz"], przerwa_po_odmowie_s: float = DOMYSLNE["przerwa_po_odmowie_s"],
                 odmow_pod_rzad: int = DOMYSLNE["odmow_pod_rzad"]):
        self._cond = threading.Condition()
        self._aktywne = 0
        self.zatrzymana = ""  # powód po `odmow_pod_rzad` odmowach; niepusty = pula nie wypuszcza już żadnego zapytania
        self.maks_naraz = 0  # najwięcej zapytań w tej samej chwili od utworzenia puli
        # Miejsce wspólne z innymi procesami (pisanie CV obok cyklu), brane po miejscu w puli: () -> menedżer kontekstu.
        self.miejsce_procesow = None
        self.ustaw(naraz, przerwa_po_odmowie_s, odmow_pod_rzad)

    @classmethod
    def z_ustawien(cls, ust: dict) -> PulaLinkedin:
        pula = cls()
        pula.ustaw_z(ust)
        return pula

    def ustaw(self, naraz: int, przerwa_po_odmowie_s: float, odmow_pod_rzad: int) -> None:
        with self._cond:
            self.naraz = max(1, int(naraz))
            self.przerwa_po_odmowie_s = max(0.0, float(przerwa_po_odmowie_s))
            self.odmow_pod_rzad = max(1, int(odmow_pod_rzad))
            self._cond.notify_all()

    def ustaw_z(self, ust: dict) -> None:
        """Liczby puli z ustawień portalu LinkedIn (`czujka.toml`, uzupełnione domyślnymi przez `konfiguracja`)."""
        self.ustaw(ust["zapytan_naraz"], ust["przerwa_po_odmowie_s"], ust["odmow_pod_rzad"])

    def ustaw_z_pliku(self, plik) -> None:
        """Liczby puli z `[portale.linkedin]` pliku czujka.toml; plik nieczytelny albo liczby spoza granic = domyślne."""
        self.ustaw_z(ustawienia_z_pliku(plik))

    def zatrzymaj(self, powod: str) -> None:
        """Koniec LinkedIna dla wszystkich, którzy dzielą pulę; budzi czekających na miejsce, żeby nie wysłali zapytania."""
        with self._cond:
            self.zatrzymana = self.zatrzymana or powod or "limit odmów LinkedIna"
            self._cond.notify_all()

    @contextmanager
    def miejsce(self):
        """Jedno miejsce w puli na czas jednego zapytania (bez czekania po odmowie); zatrzymana pula rzuca `LinkedinZatrzymany`."""
        with self._cond:
            while self._aktywne >= self.naraz and not self.zatrzymana:
                self._cond.wait()
            if self.zatrzymana:
                raise LinkedinZatrzymany(self.zatrzymana)
            self._aktywne += 1
            self.maks_naraz = max(self.maks_naraz, self._aktywne)
        try:
            with self.miejsce_procesow() if self.miejsce_procesow is not None else nullcontext():
                yield
        finally:
            with self._cond:
                self._aktywne -= 1
                self._cond.notify_all()

    def wykonaj(self, zapytanie, *, rodzaj: str = "lista", czekaj=time.sleep, stat: Statystyki | None = None,
                ponowien_bledu: int = 0, koniec_biegu=None):
        """Wynik `zapytanie()` (jedna próba w sieci); odmowę ponawia po `czekaj(przerwa)` poza pulą, błąd przejściowy od razu.

        Ostatnia z `odmow_pod_rzad` odmów pod rząd zatrzymuje pulę, zanim zwolni miejsce. `koniec_biegu()` prawdziwe
        (bieg wołającego przerwany z innego powodu) kończy ponawianie bez kolejnej próby.
        """
        stat = Statystyki() if stat is None else stat
        seria = bledy = 0
        stat.poczatek(rodzaj)
        try:
            while True:
                with self.miejsce():
                    if koniec_biegu is not None and koniec_biegu():
                        raise LinkedinZatrzymany("bieg LinkedIna już się zakończył")
                    try:
                        wynik = zapytanie()
                    except (PrzekroczonyBudzet, NieWyslano):
                        raise  # próba nie wyszła w sieć
                    except Blokada as e:
                        stat.zapytanie()
                        seria += 1
                        stat.odmowa(seria)
                        if seria >= self.odmow_pod_rzad:
                            self.zatrzymaj(str(e))
                            raise
                    except BladPrzejsciowy:
                        stat.zapytanie()
                        seria, bledy = 0, bledy + 1
                        if bledy > ponowien_bledu:
                            raise
                        continue
                    except Exception:
                        stat.zapytanie()
                        raise
                    else:
                        stat.zapytanie()
                        return wynik
                if not self.zatrzymana and not (koniec_biegu is not None and koniec_biegu()):
                    czekaj(self.przerwa_po_odmowie_s)
        finally:
            stat.koniec(rodzaj)


def ustawienia_z_pliku(plik) -> dict:
    """`zapytan_naraz`, `przerwa_po_odmowie_s` i `odmow_pod_rzad` z czujka.toml; brak pliku, błąd albo wartość spoza granic = domyślne."""
    try:
        with open(plik, "rb") as f:
            surowe = ((tomllib.load(f).get("portale") or {}).get("linkedin") or {})
    except (OSError, TypeError, tomllib.TOMLDecodeError):
        return dict(DOMYSLNE)
    ust = {**DOMYSLNE, **{k: surowe[k] for k in DOMYSLNE if k in surowe}} if isinstance(surowe, dict) else dict(DOMYSLNE)
    return dict(DOMYSLNE) if sprawdz_pule(ust) else ust
