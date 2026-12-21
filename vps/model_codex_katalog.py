"""Lista modeli konta z protokołu Codex App Server, bez rozpoczynania sesji modelu.

https://developers.openai.com/codex/app-server#list-models-modellist
"""

import json
import subprocess
import time

import model_codex_proces as proces_codex
from model_api import BladModelu
from model_codex_rury import Rury
from model_domyslny import ModelKatalogu

LIMIT_LISTY = 12
BLAD_LIMITU = f"Codex przekroczył limit {LIMIT_LISTY} s na pobranie listy modeli"


def _wyslij(rury, **wiadomosc):
    rury.wyslij((json.dumps(wiadomosc) + "\n").encode())


def _odpowiedz(linie, numer, termin):
    for linia in linie:
        if time.monotonic() >= termin:
            raise BladModelu(BLAD_LIMITU)
        z = json.loads(linia)
        if isinstance(z, dict) and z.get("id") == numer:
            if isinstance(z.get("result"), dict):
                return z["result"]
            break
    raise BladModelu("Codex nie zwrócił listy modeli konta")


def _protokol(proces, termin, watki=None):
    """Rury na wątkach, gdy `watki` (domyślnie na Windowsie, gdzie `select` nie obsługuje rur)."""
    rury = Rury(proces, termin, BLAD_LIMITU, proces_codex.windows() if watki is None else watki)
    linie = rury.linie()
    _wyslij(rury, id=1, method="initialize", params={
        "clientInfo": {"name": "cv_match", "title": "cv-match", "version": "1"},
    })
    _odpowiedz(linie, 1, termin)
    _wyslij(rury, method="initialized")
    modele, kursory = [], set()
    parametry = {"includeHidden": False, "limit": 100}
    for numer in range(2, 102):
        _wyslij(rury, id=numer, method="model/list", params=parametry)
        strona = _odpowiedz(linie, numer, termin)
        for model in strona["data"]:
            if not model.get("hidden") and "text" in (model.get("inputModalities") or ("text",)):
                poziomy = model.get("supportedReasoningEfforts")
                modele.append(ModelKatalogu(
                    model["model"],
                    model.get("displayName") or model["model"],
                    None if poziomy is None else tuple(p["reasoningEffort"] for p in poziomy),
                    model.get("defaultReasoningEffort") or "",
                    model.get("isDefault") is True,
                ))
        kursor = strona.get("nextCursor")
        if not kursor:
            return tuple(modele)
        if kursor in kursory:
            break
        kursory.add(kursor)
        parametry["cursor"] = kursor
    raise BladModelu("Codex zwrócił nieczytelne strony listy modeli")


def termin_protokolu():
    # Wspólny budżet na status logowania, protokół i zamknięcie grupy.
    return time.monotonic() + LIMIT_LISTY - proces_codex.CZAS_SIGTERM - 0.2


def lista_modeli(program, env, katalog, termin=None):
    if termin is None:
        termin = termin_protokolu()
    modele = None
    try:
        with proces_codex.uruchom(
            [program, "app-server", "--listen", "stdio://", "-c", 'model_provider="openai"'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            bufsize=0, env=env, cwd=katalog,
        ) as proces:
            modele = _protokol(proces, termin)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        if modele is None:
            raise BladModelu("Nie udało się odczytać listy modeli z Codex App Server") from None
        # Błąd przy sprzątaniu po Codexie nie unieważnia listy, którą Codex już oddał.
    return modele
