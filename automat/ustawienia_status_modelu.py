"""Gotowość konfiguracji AI bez wywołań modelu z nagłówka panelu."""

from dataclasses import dataclass

from automat import strona_agent_ai
from automat.konfiguracja import modele_plik
from automat.ustawienia_klucze_modele import DOSTAWCY_OPIS

# Krótkie nazwy paska i menu oraz komunikaty dostawców, których konfiguracja nie jest jeszcze gotowa.
ETYKIETY = {
    "claude-cli": ("Claude", "Wymaga programu Claude"),
    "api": ("Claude", "Wymaga klucza"),
    "openai": ("OpenAI", "Wymaga klucza"),
    "ollama": ("Ollama", "Lokalny"),
    "chatgpt": ("ChatGPT", "Wymaga logowania"),
}
WYMAGANIA = {kod: wymaga for kod, _, _, wymaga in DOSTAWCY_OPIS}


@dataclass(frozen=True)
class Status:
    nazwa: str
    opis: str
    gotowy: bool = False

    @property
    def menu(self) -> str:
        return f"{self.nazwa} · {self.opis}" if self.nazwa else self.opis

    @property
    def naglowek(self) -> str:
        if not self.nazwa:
            return self.opis
        separator = " " if self.gotowy else ": "
        opis = {"Lokalny": "niepołączona", "Połączony": "gotowa"}.get(self.opis, self.opis.lower())
        return f"{self.nazwa}{separator}{opis}"


def odczytaj(plik, dane) -> Status:
    if not plik.is_file():
        return Status("", "Brak konfiguracji AI")
    model = dane.get("model")
    if not isinstance(model, dict):
        return Status("", "Błąd konfiguracji AI")
    kod = modele_plik.migruj_dostawce(str(model.get("dostawca", "")).strip() or "claude-cli")
    if kod not in ETYKIETY:
        return Status("", "Błąd konfiguracji AI")
    nazwa, brak_gotowosci = ETYKIETY[kod]
    wymaga = WYMAGANIA[kod]
    if wymaga in ("klucz", "klucz_openai") and not str(model.get(wymaga) or "").strip():
        return Status(nazwa, brak_gotowosci)
    try:
        modele_plik.wczytaj(plik)
    except (ValueError, AttributeError, TypeError):
        return Status(nazwa, "Błąd konfiguracji")
    if not strona_agent_ai.gotowosc(wymaga, dane)[0]:
        return Status(nazwa, brak_gotowosci)
    return Status(nazwa, "Połączony" if kod == "ollama" else "Gotowy", True)
