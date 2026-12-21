"""Katalogi modeli połączeń w panelu Agent AI."""

from dataclasses import dataclass
from functools import partial
from hashlib import sha256
import json
from threading import Lock
from time import monotonic

from automat.konfiguracja import modele_plik  # ładuje wspólne moduły z vps/
import model_api
import model_codex
import model_zgodny
from model_domyslny import DOMYSLNY, ModelKatalogu
from model_ustawienia import DOMYSLNY_ADRES_OLLAMA

# Claude Code nie dokumentuje polecenia listującego modele dla `claude`.
# https://code.claude.com/docs/en/cli-reference
# Aliasy i nazwy Claude Code, aktualizacja 2026-12-04.
# https://code.claude.com/docs/en/model-config
MODELE_CLAUDE_CLI = (
    ("claude-sonnet-5-5", "Claude Sonnet 5.5"),
    ("claude-opus-5-5", "Claude Opus 5.5"),
    ("claude-haiku-5-5", "Claude Haiku 5.5"),
    ("claude-fable-5-2", "Claude Fable 5.2"),
    ("claude-fable-5-1", "Claude Fable 5.1"),
    ("sonnet", "Sonnet (alias)"),
    ("opus", "Opus (alias)"),
    ("haiku", "Haiku (alias)"),
    ("fable", "Fable (alias)"),
)
TTL = 24 * 60 * 60


def _claude_cli(_klucz):
    return MODELE_CLAUDE_CLI


def _chatgpt(_klucz):
    return model_codex.katalog_modeli()


def _tozsamosc_chatgpt():
    katalog = model_codex.katalog_logowania()
    try:
        logowanie = json.loads((katalog / "auth.json").read_text(encoding="utf-8"))
        konto = (logowanie.get("tokens") or {}).get("account_id") or ""
    except (OSError, ValueError, AttributeError):
        konto = ""
    return str(katalog), konto


@dataclass(frozen=True)
class Lista:
    modele: tuple[ModelKatalogu, ...] = ()
    komunikat: str = ""

    @property
    def opcje(self):
        return tuple((m.id, m.nazwa) for m in self.modele)

    def model(self, nazwa):
        if nazwa == DOMYSLNY:
            return next((m for m in self.modele if m.polecany), None)
        return next((m for m in self.modele if m.id == nazwa), None)


class Katalog:
    def __init__(self):
        self.zrodla = {
            "claude-cli": _claude_cli,
            "api": model_api.katalog_modeli,
            "chatgpt": _chatgpt,
            "openai": partial(model_zgodny.katalog, "openai"),
            "ollama": lambda adres: model_zgodny.katalog("ollama", ollama_url=adres),
        }
        self._pamiec = {}
        self._zakresy_api = {}
        self._blokada = Lock()

    def pobierz(self, dostawca, wskazanie="", odswiez=False, tylko_z_pamieci=False):
        dostawca = modele_plik.migruj_dostawce(dostawca)
        if dostawca not in self.zrodla:
            return Lista(komunikat="Wybierz połączenie, aby pobrać listę modeli.")
        klucz = ""
        zakres = dostawca,
        if dostawca in ("api", "openai") and tylko_z_pamieci:
            with self._blokada:
                zakres = self._zakresy_api.get((dostawca, wskazanie))
                _, lista, blad = self._pamiec.get(zakres, (0, (), ""))
                return Lista(lista, blad)
        if dostawca in ("api", "openai"):
            try:
                klucz = (model_api.odczytaj_klucz(wskazanie, zmienna="OPENAI_API_KEY")
                         if dostawca == "openai" else model_api.odczytaj_klucz(wskazanie))
            except (model_api.BladModelu, ValueError):
                with self._blokada:
                    poprzedni = self._zakresy_api.get((dostawca, wskazanie))
                    lista = self._pamiec.get(poprzedni, (0, (), ""))[1]
                komunikat = "Nie można pobrać listy modeli. Sprawdź wskazanie klucza API."
                if lista:
                    komunikat += " Wyświetlam ostatnią znaną listę."
                return Lista(lista, komunikat)
            zakres += (sha256(klucz.encode()).hexdigest(),)
        elif dostawca == "ollama":
            klucz = wskazanie or DOMYSLNY_ADRES_OLLAMA
            zakres += (klucz,)
        elif dostawca == "chatgpt":
            zakres += _tozsamosc_chatgpt()
        with self._blokada:
            if dostawca in ("api", "openai"):
                self._zakresy_api[dostawca, wskazanie] = zakres
            chwila, lista, blad = self._pamiec.get(zakres, (float("-inf"), (), ""))
            if tylko_z_pamieci or (not odswiez and monotonic() - chwila < (60 if blad else TTL)):
                if tylko_z_pamieci and dostawca == "claude-cli" and not lista:
                    return Lista(tuple(ModelKatalogu(*m) for m in MODELE_CLAUDE_CLI))
                return Lista(lista, blad)
        try:
            opcje = self.zrodla[dostawca](klucz)
            if not opcje:
                raise ValueError("pusta lista")
            modele = (m if isinstance(m, ModelKatalogu) else ModelKatalogu(*m) for m in opcje)
            lista = tuple({m.id: m for m in modele}.values())
        except (OSError, ValueError, model_api.BladModelu):
            with self._blokada:
                _, lista, _ = self._pamiec.get(zakres, (0, (), ""))
                blad = "Nie udało się pobrać listy modeli. Sprawdź połączenie."
                if lista:
                    blad += " Wyświetlam ostatnią znaną listę."
                self._pamiec[zakres] = (monotonic(), lista, blad)
                return Lista(lista, blad)
        with self._blokada:
            self._pamiec[zakres] = (monotonic(), lista, "")
        return Lista(lista)


KATALOG = Katalog()
