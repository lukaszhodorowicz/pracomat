"""Jedyne miejsce automatu, które sięga do bramy modelu `vps/model.py` (D-2026-11-04-04).

Ustawia bramę z sekcji `[modele]` automat.toml albo modele.toml (dostawca, wysiłek, klucz), woła `zapytaj_model` i
`uruchom_agenta` z osobnym rodzajem dla każdego wywołania i zwraca tekst razem ze zużyciem tego
jednego wywołania (różnica w `model_koszty.RODZAJE`). Błąd dostawcy to wyjątek `BladModelu`
przekazywany dalej; potok zapisuje go jako krok z wynikiem `blad`, nigdy jako pusty wynik.
"""

from __future__ import annotations

import itertools
import json
import re
import sys
from pathlib import Path

from automat import katalog_modeli
from model_domyslny import DOMYSLNY

_licznik = itertools.count(1)


class BladOdpowiedzi(Exception):
    """Model odpowiedział, ale nie w umówionym kształcie (brak JSON albo brak pola)."""


def wyciag_json(tekst: str) -> dict:
    """Pierwszy obiekt JSON z odpowiedzi (także w bloku ```); brak obiektu to BladOdpowiedzi."""
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (tekst or "").strip())
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        raise BladOdpowiedzi(f"odpowiedź bez obiektu JSON: {t[:120]!r}")
    try:
        d = json.loads(t[a : b + 1])
    except ValueError as e:
        raise BladOdpowiedzi(f"nieczytelny JSON w odpowiedzi: {e}") from e
    if not isinstance(d, dict):
        raise BladOdpowiedzi("odpowiedź JSON nie jest obiektem")
    return d


class Brama:
    """Wywołania modelu dla kroków potoku; `model` to moduł `vps/model.py` (testy dają atrapę)."""

    def __init__(self, kon, model=None, log=None):
        self.kon = kon
        self.log = log
        if model is None:
            sys.path.insert(0, str(Path(kon["sciezki.repo"]).expanduser() / "vps"))
            import model as model_vps  # noqa: PLC0415 — brama ładowana dopiero, gdy potok jej potrzebuje

            model = model_vps
        self.m = model
        m = kon["modele"]
        ust = {"dostawca": m["dostawca"], "wysilek": m["wysilek"], "klucz": m.get("klucz", "")}
        ust.update({k: m[k] for k in ("cache_promptow", "ollama_url") if k in m})
        self.m.skonfiguruj(ust)
        self.BladModelu = self.m.BladModelu

    def _wysilek(self, model: str) -> str:
        m = self.kon["modele"]
        dostawca, zapisany = m["dostawca"], m["wysilek"]
        if dostawca not in ("api", "chatgpt"):
            return zapisany
        katalog = katalog_modeli.KATALOG.pobierz(dostawca, m.get("klucz", ""))
        if dostawca == "chatgpt" and (not model or model.startswith("claude-")):
            model = DOMYSLNY
        pozycja = katalog.model(model)
        return pozycja.wysilek(zapisany) if pozycja else zapisany

    def _uzycie(self, rodzaj: str) -> dict:
        r = self.m.RODZAJE.get(rodzaj) or {}
        uzycie = {
            k: r.get(k, 0)
            for k in ("we", "we_cache_odczyt", "we_cache_zapis", "wy", "usd")
        }
        if "model" in r or self.kon["modele"]["dostawca"] == "chatgpt":
            uzycie["model"] = r.get("model", "")
        return uzycie

    def zapytaj(
        self,
        krok: str,
        system: str,
        tresc: str | list[dict],
        model: str,
        timeout: int | None = None,
        prob: int = 1,
        system_staly: str | tuple[str, ...] = "",
    ) -> tuple:
        """(tekst, zużycie) z pytania bez narzędzi; BladModelu po wyczerpaniu prób.

        `timeout=None` oznacza brak limitu czasu wywołania.
        `system_staly`: prefiks systemu wspólny dla wielu wywołań; dostawca api trzyma go w pamięci
        podręcznej modelu, a klienci CLI umieszczają go przed instrukcją kroku.
        """
        rodzaj = f"{krok}#{next(_licznik)}"
        try:
            tekst = self.m.zapytaj_model(
                system,
                tresc,
                model=model,
                wysilek=self._wysilek(model),
                prob=prob,
                rodzaj=rodzaj,
                log=self.log,
                timeout=timeout,
                **({"format_json": False} if krok == "agent_oferty" else {}),
                **({"system_staly": system_staly} if system_staly else {}),
            )
        except self.m.BladModelu as e:
            e.uzycie = self._uzycie(rodzaj)
            raise
        return tekst, self._uzycie(rodzaj)

    def z_narzedziami(self, krok, system, wiadomosci, model, timeout, wykonaj) -> tuple:
        """Pytanie z lokalnymi funkcjami i łącznym zużyciem wszystkich tur."""
        rodzaj = f"{krok}#{next(_licznik)}"
        try:
            tekst = self.m.rozmowa_funkcyjna(
                krok, system, wiadomosci, model, timeout, wykonaj,
                ustawienia={**self.kon["modele"], "wysilek": self._wysilek(model)}, rodzaj=rodzaj, log=self.log,
            )
        except self.BladModelu as e:
            e.uzycie = self._uzycie(rodzaj)
            raise
        return tekst, self._uzycie(rodzaj)

    def agent(
        self,
        krok: str,
        zadanie: str,
        narzedzia: str,
        model: str,
        katalog: Path,
        timeout: int | None = None,
        dozwolone: str | tuple | None = None,
        env: dict | None = None,
    ) -> tuple:
        """(tekst, zużycie) z agenta z narzędziami w katalogu teczki; BladModelu przy awarii.

        `timeout=None` oznacza brak limitu czasu wywołania.
        `dozwolone`: wzorzec zgody na narzędzie (agent wysyłki: jedno polecenie Bash).
        `env`: dodatkowe zmienne środowiskowe przekazywane wyłącznie do procesu tego agenta.
        """
        rodzaj = f"{krok}#{next(_licznik)}"
        try:
            tekst = self.m.uruchom_agenta(
                zadanie,
                narzedzia=narzedzia,
                model=model,
                wysilek=self._wysilek(model),
                katalog=str(katalog),
                timeout=timeout,
                rodzaj=rodzaj,
                log=self.log,
                **({"dozwolone": dozwolone} if dozwolone else {}),
                **({"env": env} if env else {}),
            )
        except self.m.BladModelu as e:
            e.uzycie = self._uzycie(rodzaj)
            raise
        return tekst, self._uzycie(rodzaj)
