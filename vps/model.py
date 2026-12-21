"""Brama modelu odsiewu i oceny cv-match: jedyne miejsce, które woła dostawcę modelu.

Cały kod odsiewu (`vps/odsiew-nocny.py`, `bin/ocen-oferte.py`) używa tylko
dwóch funkcji publicznych: `zapytaj_model(system, tresc, model, wysilek)` (bez narzędzi, tekst
do tekstu: triaż, ocena) i `uruchom_agenta(zadanie, narzedzia, model, wysilek, katalog)` (agent z
narzędziami, np. Bash dla zwiadu kanału). Zmiana dostawcy (zlecenie 2026-11-04, decyzja właściciela)
to dopisanie implementacji obok `claude-cli` i wpis w DOSTAWCY, bez zmian w wołającym kodzie.

Dostawcy: `claude-cli` (abonament Claude przez `claude -p`), `api` (kredyty API Anthropic z
kluczem, `vps/model_api.py`, D-2026-11-06-01) i `chatgpt` (konto ChatGPT przez program codex,
`vps/model_codex.py`, logowanie w osobnym CODEX_HOME). Wyjątek `BladModelu` mieszka w `model_api`.

Ustawienia z sekcji `model` w odsiew.json (dostawca, prosty, agent, wysilek, limit_agentow_3b;
brak sekcji = wartości domyślne) trzyma `vps/model_ustawienia.py`; nieznany dostawca kończy skrypt
przy starcie jasnym błędem z listą obsługiwanych. Błąd wywołania modelu to zawsze wyjątek
`BladModelu`, nigdy pusty wynik.

Zużycie (tokeny, koszt w USD, czas, liczba wywołań) liczy `vps/model_koszty.py`; wiersz biegu w
`koszty.jsonl` dostaje je polami z `pola_kosztow()`.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# Starsze skrypty wywołujące bramę dodają do ścieżki importów tylko katalog vps/.
_korzen = str(Path(__file__).resolve().parents[1])
if _korzen not in sys.path:
    sys.path.insert(0, _korzen)

from model_pamiec import ttl_etapu
from model_prompt import ZadanieAgenta, czesci_zadania, polacz

import model_api
import model_zgodny
import model_codex
import model_koszty
import model_funkcje
import model_mcp
from model_api import BladModelu  # jedna klasa błędu dla bramy i dostawcy api
from model_cli import _RX_BLAD, _katalog_cli, _sciezka_cli, _srodowisko_cli
from model_koszty import (  # noqa: F401 — wołający czyta UZYCIE["odwroty"]
    RODZAJE,
    UZYCIE,
)
from model_koszty import zapisz as _zapisz
from model_narzedzia import NiedozwoloneNarzedzia, sprawdz as _sprawdz_narzedzia
from model_ustawienia import (  # noqa: F401 — re-eksport: ustawienia są częścią bramy
    DOMYSLNE,
    DOSTAWCY,
    USTAWIENIA,
    skonfiguruj,
    skonfiguruj_z_plikow,
    wczytaj_plik,
)
from automat import cykl_pula_modelu as pula, slad, slad_podproces

CZAS_MAX = 900  # s, górny limit jednego wywołania, gdy wołający nie poda swojego
_DOMYSLNY_LIMIT = object()

# Reguła formatu jest częścią instrukcji kroku.
SUFIKS_JSON = (
    "\n\nFORMAT ODPOWIEDZI: zwróć WYŁĄCZNIE jeden obiekt JSON — bez markdownu, "
    "bez bloku ``` i bez komentarza przed ani po nim."
)

# Claude Code wyprowadza część nagłówka rozliczeń z początku pierwszej wiadomości.
_WSTEP_CLI = "Wykonaj zadanie automatu cv-match opisane poniżej."

# ---------- dostawca `claude-cli` ----------

@slad.wezel("Claude CLI: wywołanie modelu", typ="generation", pomin=("env",))
def _cli_uruchom(
    prompt, system, model, wysilek, narzedzia, timeout, rodzaj, katalog=None, dozwolone=None, env=None
):
    """Jedno wywołanie `claude -p`. Zwraca tekst odpowiedzi; błąd = wyjątek BladModelu.

    Zgody `dozwolone` interpretuje pośrednik MCP, a sesja nie ma wbudowanych narzędzi.
    System idzie plikiem tymczasowym (`--system-prompt-file`), treść standardowym wejściem.
    """
    from automat import limit_konta  # noqa: PLC0415

    limit_konta.przed_wywolaniem("claude-cli")
    cmd = [
        _sciezka_cli(),
        "-p",
        "--model",
        model,
        "--effort",
        wysilek,
        "--output-format",
        "json",
        "--permission-mode",
        "dontAsk",
        "--no-session-persistence",
        "--settings", model_mcp.USTAWIENIA,
        "--setting-sources", "",
        "--strict-mcp-config",
        "--tools", "",
    ]
    plik = None
    if system:
        with tempfile.NamedTemporaryFile(
            "w", suffix=".md", delete=False, encoding="utf-8"
        ) as f:
            f.write(system)
            plik = f.name
        cmd += ["--system-prompt-file", plik]
    prompt = f"{_WSTEP_CLI}\n\n{prompt}"
    limit = CZAS_MAX if timeout is _DOMYSLNY_LIMIT else timeout
    start = time.time()
    try:
        srodowisko = {**_srodowisko_cli(), "ENABLE_TOOL_SEARCH": "false"}
        if not USTAWIENIA["cache_promptow"]:
            srodowisko["DISABLE_PROMPT_CACHING"] = "1"
        roboczy = pula.katalog_oferty.get() or _katalog_cli(srodowisko)
        with model_mcp.sesja(narzedzia, dozwolone, katalog, env) as (_, serwery, zgody):
            if serwery:
                cmd += ["--mcp-config", json.dumps({"mcpServers": serwery}), "--allowedTools", *zgody]
                prompt += model_mcp.INSTRUKCJA
            else:
                cmd += ["--safe-mode"]
            slad.model(model)
            slad.wejscie_modelu({"system": system, "wiadomości": [{"role": "user", "content": prompt}]})
            w = subprocess.run(
                cmd, input=prompt, capture_output=True, text=True,
                env=srodowisko, timeout=limit, cwd=roboczy,
            )
    except subprocess.TimeoutExpired:
        _zapisz(rodzaj, None, time.time() - start, True)
        raise BladModelu(f"claude -p przekroczył limit czasu {limit}s")
    except OSError as e:
        _zapisz(rodzaj, None, time.time() - start, True)
        raise BladModelu(f"claude -p nie wystartował: {e}")
    finally:
        if plik:
            try:
                os.unlink(plik)
            except OSError:
                pass
    czas = time.time() - start
    surowy = (w.stdout or "").strip()
    try:
        odp = json.loads(surowy)
    except ValueError:
        odp = None
    if not isinstance(odp, dict):
        _zapisz(rodzaj, None, czas, True)
        pula.sprawdz_odmowe(w.stderr or surowy, dostawca="claude-cli")
        raise BladModelu(
            f"claude -p bez JSON (kod {w.returncode}): {(surowy or w.stderr or '')[:120]!r}"
        )
    tekst = str(odp.get("result") or "").strip()
    blad = (
        w.returncode != 0
        or bool(odp.get("is_error"))
        or not tekst
        or bool(_RX_BLAD.search(tekst))
    )
    _zapisz(rodzaj, odp, czas, blad)
    if blad:
        odmowa = tekst if odp.get("is_error") else (w.stderr or "")
        pula.sprawdz_odmowe(odmowa, dostawca="claude-cli")
        raise BladModelu(
            f"claude -p błąd (kod {w.returncode}, {odp.get('subtype')}): {tekst[:120]!r}"
        )
    return tekst


def _cli_zapytaj(
    system, tresc, model, wysilek, prob, rodzaj, log, timeout=_DOMYSLNY_LIMIT, system_staly="", format_json=True
):
    """Rozmowa bez narzędzi z ponowieniami (pauza 8 s, 16 s, 24 s); zwraca tekst odpowiedzi.

    Stały system jest osobnym blokiem CLI. Instrukcja kroku i dane są w pierwszej wiadomości.
    """
    limit = CZAS_MAX if timeout is _DOMYSLNY_LIMIT else timeout
    instrukcja = system + (SUFIKS_JSON if format_json else "")
    if system_staly:
        system = polacz(system_staly, "")
        tresc = f"{instrukcja}\n\n# Treść\n\n{tresc}"
    else:
        system = instrukcja
    ostatni = ""
    for i in range(prob):
        try:
            return _cli_uruchom(
                tresc, system, model, wysilek, "", limit, rodzaj
            )
        except (pula.LimitDostawcy, model_api.CzekaNaLimit):
            raise
        except Exception as e:  # noqa: BLE001 — każdy błąd wywołania ma prowadzić do ponowienia
            ostatni = f"{type(e).__name__}: {str(e)[:100]}"
            if i < prob - 1:
                if log:
                    log(f"  [model] próba {i + 1} nieudana: {ostatni} — ponawiam")
                time.sleep(8 * (i + 1))
    raise BladModelu(f"model nie odpowiedział po {prob} próbach — {ostatni}")


def _cli_agent(
    zadanie, narzedzia, model, wysilek, katalog, timeout, rodzaj, log, dozwolone=None, env=None
):
    """Agent z narzędziami: tekst odpowiedzi; awaria dostawcy to BladModelu (nigdy pusty tekst)."""
    system, tresc = czesci_zadania(zadanie)
    try:
        return _cli_uruchom(
            tresc, system, model, wysilek, narzedzia, timeout, rodzaj, katalog, dozwolone, env=env
        )
    except BladModelu as e:
        if log:
            log(f"  [model] agent {rodzaj}: {str(e)[:140]}")
        raise


# ---------- dostawca `api` (kredyty API Anthropic, vps/model_api.py) ----------


def _api_zapytaj(
    system, tresc, model, wysilek, prob, rodzaj, log, timeout=_DOMYSLNY_LIMIT, system_staly="", format_json=True
):
    """Jak `_cli_zapytaj`, przez Messages API z kluczem z modele.toml (stały prefiks osobnym blokiem)."""
    limit = CZAS_MAX if timeout is _DOMYSLNY_LIMIT else timeout
    return model_api.zapytaj(
        system + (SUFIKS_JSON if format_json else ""), tresc, model, wysilek, prob, rodzaj, log,
        limit, klucz_spec=USTAWIENIA["klucz"],
        system_staly=system_staly, ttl=ttl_etapu(rodzaj) if USTAWIENIA["cache_promptow"] else None,
    )


def _api_agent(
    zadanie, narzedzia, model, wysilek, katalog, timeout, rodzaj, log, dozwolone=None, env=None
):
    """Jak `_cli_agent`, przez claude-agent-sdk z kluczem API (bez abonamentu)."""
    return model_api.agent(
        zadanie, narzedzia, model, wysilek, katalog, timeout, rodzaj, log,
        dozwolone=dozwolone, klucz_spec=USTAWIENIA["klucz"], env=env,
        cache_promptow=USTAWIENIA["cache_promptow"],
    )


def _chatgpt_zapytaj(
    system, tresc, model, wysilek, prob, rodzaj, log, timeout=_DOMYSLNY_LIMIT, system_staly="", format_json=True
):
    """Jak `_cli_zapytaj`, przez konto ChatGPT w programie codex (`vps/model_codex.py`)."""
    limit = CZAS_MAX if timeout is _DOMYSLNY_LIMIT else timeout
    system = polacz(system_staly, system)
    return model_codex.zapytaj(
        system + (SUFIKS_JSON if format_json else ""), tresc, model, wysilek, prob, rodzaj, log, limit
    )


def _zgodny_zapytaj(
    system, tresc, model, wysilek, prob, rodzaj, log, timeout=_DOMYSLNY_LIMIT, system_staly="", format_json=True
):
    dostawca = USTAWIENIA["dostawca"]
    klucz = model_api.odczytaj_klucz(USTAWIENIA["klucz"], zmienna="OPENAI_API_KEY") if dostawca == "openai" else ""
    limit = CZAS_MAX if timeout is _DOMYSLNY_LIMIT else timeout
    tekst = model_zgodny.pytanie(
        dostawca, klucz, model, polacz(system_staly, system) + (SUFIKS_JSON if format_json else ""),
        tresc, prob, limit, rodzaj, ollama_url=USTAWIENIA["ollama_url"],
    )
    return model_api._bez_klucza(tekst, klucz) if klucz else tekst


def _zgodny_agent(zadanie, narzedzia, model, wysilek, katalog, timeout, rodzaj, log, **kw):
    dostawca = USTAWIENIA["dostawca"]
    klucz = model_api.odczytaj_klucz(USTAWIENIA["klucz"], zmienna="OPENAI_API_KEY") if dostawca == "openai" else ""
    system, tresc = czesci_zadania(zadanie)
    try:
        tekst = model_zgodny.agent(
            dostawca, klucz, model, system, tresc,
            narzedzia, katalog, timeout, rodzaj, ollama_url=USTAWIENIA["ollama_url"], **kw,
        )
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        raise BladModelu(f"{dostawca}: nie udało się ukończyć pracy agenta ({type(e).__name__})") from None
    return model_api._bez_klucza(tekst, klucz) if klucz else tekst


_IMPLEMENTACJE = {
    "claude-cli": (_cli_zapytaj, _cli_agent),
    "api": (_api_zapytaj, _api_agent),
    "chatgpt": (_chatgpt_zapytaj, model_codex.agent),
    "openai": (_zgodny_zapytaj, _zgodny_agent),
    "ollama": (_zgodny_zapytaj, _zgodny_agent),
}


# ---------- interfejs publiczny ----------


def rozmowa_funkcyjna(agent, system, wiadomosci, model, timeout, wykonaj, *, ustawienia, rodzaj, log):
    """Pytanie z lokalnymi funkcjami ze spisu i ze wspólnym limitem na wszystkie tury."""
    dostawca = ustawienia["dostawca"]
    if dostawca == "api":
        tura = model_funkcje.api(agent, ustawienia, model, rodzaj)
    else:
        tura = model_funkcje.cli(agent, _IMPLEMENTACJE[dostawca][0], model, ustawienia["wysilek"], rodzaj, log)
    return model_funkcje.rozmowa(system, wiadomosci, wykonaj, timeout, tura)


@slad.wezel('MODEL: zapytanie', pomin=("env", "log"))
def zapytaj_model(
    system, tresc, model=None, wysilek=None, prob=4, rodzaj="inne", log=None, timeout=_DOMYSLNY_LIMIT,
    system_staly="", format_json=True,
):
    """Pytanie bez narzędzi: system + treść użytkownika → tekst odpowiedzi (z ponowieniami).

    `model` i `wysilek` None = ustawienia `prosty` i `wysilek` z odsiew.json. Po wyczerpaniu prób
    rzuca BladModelu (wołający decyduje o odwrocie na zapasowy silnik). `timeout` (s) to limit
    jednej próby; brak argumentu = CZAS_MAX, `None` = bez limitu. `system_staly`: prefiks systemu wspólny dla wielu wywołań
    (pisanie CV: baza faktów); api trzyma go w pamięci podręcznej, claude-cli dokleja przed `system`.
    `format_json=False` pomija końcową instrukcję formatu JSON przy rozmowach tekstowych.
    `tresc` może być listą wiadomości tekstowych w kolejności rozmowy (role, content).
    """
    if isinstance(tresc, list) and USTAWIENIA["dostawca"] != "api":
        tresc = "\n\n".join(
            f"{'Agent' if m['role'] == 'assistant' else 'Użytkownik'}:\n{m['content']}"
            for m in tresc
        )
    limit = CZAS_MAX if timeout is _DOMYSLNY_LIMIT else timeout
    zapytaj, _ = _IMPLEMENTACJE[USTAWIENIA["dostawca"]]
    return pula.wywolaj(
        zapytaj, system,
        tresc,
        model or USTAWIENIA["prosty"],
        USTAWIENIA["wysilek"] if wysilek is None else wysilek,
        prob,
        rodzaj,
        log,
        None if pula.katalog_oferty.get() else limit,
        system_staly=system_staly,
        **({} if format_json else {"format_json": False}),
    )


@slad.wezel('MODEL: agent z narzędziami', pomin=("env", "log"))
def uruchom_agenta(
    zadanie, narzedzia="", model=None, wysilek=None, katalog=None, timeout=600, rodzaj="zwiad",
    log=None, dozwolone=None, env=None,
):
    """Agent z narzędziami: zadanie → tekst końcowy agenta.

    `timeout` (s) to limit wywołania; domyślnie 600, `None` = bez limitu.
    `dozwolone` to wzorzec zgody (albo ich lista) dla `--allowedTools`, np. `Bash(python3 skrypt.py:*)`.
    Wolny `Bash`, `Write` czy `Edit` bez wzorca to BladModelu (spis: `model_narzedzia.py`).
    Awaria dostawcy, limit czasu i pusty wynik to wyjątek BladModelu, tak samo jak w `zapytaj_model`.
    """
    try:
        _sprawdz_narzedzia(narzedzia, dozwolone)
    except NiedozwoloneNarzedzia as e:
        raise BladModelu(f"agent {rodzaj}: {e}") from None
    _, agent = _IMPLEMENTACJE[USTAWIENIA["dostawca"]]
    dostawca = USTAWIENIA["dostawca"]
    narzedzia_z_podprocesu = dostawca == "claude-cli" or (dostawca == "api" and not isinstance(zadanie, ZadanieAgenta))
    with slad_podproces.odbierz(env, narzedzia=narzedzia_z_podprocesu) as env:
        return pula.wywolaj(
            agent, zadanie, narzedzia, model or USTAWIENIA["agent"], USTAWIENIA["wysilek"] if wysilek is None else wysilek,
            katalog or pula.katalog_oferty.get(), None if pula.katalog_oferty.get() else timeout, rodzaj, log,
            **({"dozwolone": dozwolone} if dozwolone else {}),
            **({"env": env} if env else {}),
        )


def pola_kosztow():
    """Pola do wiersza biegu w koszty.jsonl (claude_*, model_dostawca, podział na rodzaje)."""
    return model_koszty.pola_kosztow(USTAWIENIA)


def linia_raportu():
    """Jedna linia do raportu biegu; pusta, gdy nie było wywołań."""
    return model_koszty.linia_raportu(USTAWIENIA)
