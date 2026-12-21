"""Dostawca `chatgpt` bramy modelu cv-match: konto ChatGPT użytkownika przez program Codex (OpenAI).

Pytanie bez narzędzi i krok z agentem idą przez `codex exec --json` (zadanie standardowym wejściem, odpowiedź =
ostatnia wiadomość agenta). Płaci abonament ChatGPT (Plus, Pro) zalogowany w programie, nie klucz API: zmienne
OPENAI_API_KEY i CODEX_API_KEY nie trafiają do procesu codex.

Logowanie konta Codex czyta z katalogu CODEX_HOME. Brama ustawia go zawsze na własny katalog automatu
(`CV_MATCH_CODEX_HOME`, domyślnie `~/.codex-cv-match`), nigdy na `~/.codex`: na serwerze tam leży konto
pracowników Dyspozytora (koderów). Panel uruchamia logowanie kodem urządzenia w tym samym katalogu
(automat/strona_chatgpt_codex.py).

Wybór `default` i zapisane wcześniej nazwy `claude-…` uruchamiają domyślny model konta.
Pozostałe nazwy trafiają do codex jako `-m`. Wysiłek: `model_reasoning_effort` (max → xhigh). Każde wywołanie codex pracuje
w piaskownicy `read-only` z wyłączoną wbudowaną powłoką (`--disable shell_tool`, `--disable unified_exec`).
Agent z narzędziami dostaje wyłącznie serwer MCP `vps/codex_narzedzia_mcp.py`, który technicznie wymusza
reguły ze spisu `vps/model_narzedzia.py` w kodzie Pythona.
"""

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from automat.cykl_pula_modelu import katalog_oferty, sprawdz_odmowe
from automat import limit_konta, slad

import model_cli
import model_codex_proces as proces_codex
import model_koszty
import model_codex_sladu
from model_api import BladModelu, CzekaNaLimit
from model_codex_katalog import BLAD_LIMITU, termin_protokolu
from model_codex_katalog import lista_modeli as _lista_modeli
from model_domyslny import DOMYSLNY, DOMYSLNY_CHATGPT
from model_narzedzia import NiedozwoloneNarzedzia, sprawdz

ZMIENNA_KATALOGU = "CV_MATCH_CODEX_HOME"
KATALOG_DOMYSLNY = "~/.codex-cv-match"

_pauza = time.sleep  # osobne odwołanie: testy podmieniają pauzę tylko tego modułu
_BEZ_KLUCZY = ("OPENAI_API_KEY", "CODEX_API_KEY")
_ZNAKI_LIMITU = ("usage limit", "rate limit", "429", "too many requests")
_ZNAKI_LOGOWANIA = ("401 unauthorized", "not logged in", "missing bearer", "refresh token", "403 forbidden")
ODMOWA_MCP = "ChatGPT nie dostał zgody na użycie narzędzi."


class _BezPonowien(BladModelu):
    """Odmowa, której kolejna próba za kilka sekund nie zmieni (limit konta, brak zalogowania, brak programu)."""


def katalog_logowania() -> Path:
    """Katalog CODEX_HOME konta ChatGPT automatu (nigdy ~/.codex koderów)."""
    return Path(os.environ.get(ZMIENNA_KATALOGU, "").strip() or KATALOG_DOMYSLNY).expanduser()


def sciezka_codex() -> str:
    """CODEX_BIN, potem `codex` z PATH; brak programu to _BezPonowien."""
    kandydat = os.environ.get("CODEX_BIN", "").strip()
    if kandydat and os.path.exists(kandydat):
        return kandydat
    znaleziony = model_cli.znajdz_program("codex")  # także katalogi npm i Homebrew spoza PATH usługi
    if znaleziony:
        return znaleziony
    raise _BezPonowien("nie znaleziono polecenia `codex` (ani CODEX_BIN, ani w PATH)")


def srodowisko() -> dict:
    """Środowisko procesu codex: własny CODEX_HOME, bez kluczy API OpenAI, HOME gdy brak (usługa systemd)."""
    env = {k: v for k, v in os.environ.items() if k not in _BEZ_KLUCZY}
    if not env.get("HOME") and os.path.isdir(os.path.expanduser("~")):
        env["HOME"] = os.path.expanduser("~")  # bez HOME: katalog domowy użytkownika procesu z bazy kont
    env["CODEX_HOME"] = str(katalog_logowania())
    return env


def _wersja_auth(plik: Path) -> str:
    try:
        stan = plik.stat()
    except OSError:
        return ""
    return f"{stan.st_dev}:{stan.st_ino}:{stan.st_mtime_ns}:{stan.st_size}"


def _znacznik_wygasniecia(plik: Path) -> Path:
    return plik.with_name("cv-match-sesja-odrzucona")


def _odrzucona_sesja(plik: Path) -> bool:
    try:
        return _znacznik_wygasniecia(plik).read_text(encoding="ascii") == _wersja_auth(plik)
    except (OSError, UnicodeError):
        return False


def _zapisz_odrzucenie(plik: Path, wersja: str) -> None:
    # Wynik starego biegu nie blokuje sesji odnowionej w trakcie jego pracy.
    if not wersja or wersja != _wersja_auth(plik):
        return
    try:
        _znacznik_wygasniecia(plik).write_text(wersja, encoding="ascii")
    except OSError:
        pass


def gotowosc() -> tuple:
    """(gotowy, tekst) dla kafelka panelu bez uruchamiania codex: program na komputerze i plik logowania konta."""
    try:
        sciezka_codex()
    except BladModelu:
        return False, "Niegotowy: nie znalazłem programu codex na tym komputerze."
    auth = katalog_logowania() / "auth.json"
    if not auth.is_file() or _odrzucona_sesja(auth):
        return False, "Niegotowy: konto ChatGPT nie jest zalogowane w programie codex."
    return True, "Gotowy: program codex ma zapisane logowanie konta ChatGPT."


class BrakLogowania(_BezPonowien):
    """Codex odrzucił sesję konta ChatGPT."""


def _niezalogowany(szczegol: str = "") -> BrakLogowania:
    dopisek = f" ({szczegol[:100]})" if szczegol else ""
    return BrakLogowania(
        f"codex: konto ChatGPT nie jest zalogowane (not logged in){dopisek}; zaloguj się kodem w Ustawienia → Modele → Konto ChatGPT."
    )


def sprawdz_logowanie(*, timeout=30, termin=None) -> None:
    """`codex login status` z katalogu automatu; brak zalogowania to _BezPonowien z odnośnikiem do ustawień."""
    katalog = katalog_logowania()
    if _odrzucona_sesja(katalog / "auth.json"):
        raise _niezalogowany()
    try:
        katalog.mkdir(parents=True, exist_ok=True)
        if termin is not None:
            timeout = min(timeout, max(0, termin - time.monotonic()))
        w = proces_codex.wykonaj(
            [sciezka_codex(), "login", "status"], text=True, env=srodowisko(),
            timeout=timeout, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        komunikat = BLAD_LIMITU if termin is not None else "codex login status przekroczył limit czasu"
        raise BladModelu(komunikat) from None
    except OSError as e:
        raise BladModelu(f"codex login status nie zadziałał: {type(e).__name__}") from None
    if w.returncode != 0:
        raise _niezalogowany(" ".join(((w.stderr or "") + (w.stdout or "")).split()))


def katalog_modeli():
    """Katalog Codexa z wydzielonego logowania automatu."""
    termin = termin_protokolu()
    sprawdz_logowanie(termin=termin)
    if time.monotonic() >= termin:
        raise BladModelu(BLAD_LIMITU)
    with tempfile.TemporaryDirectory(prefix="cv-match-katalog-codex-") as katalog:
        return _lista_modeli(sciezka_codex(), srodowisko(), katalog, termin)


def lista_modeli():
    return tuple((m.id, m.nazwa) for m in katalog_modeli())


class _OdmowaMCP(_BezPonowien):
    def __init__(self, odpowiedz: str):
        super().__init__(ODMOWA_MCP)
        self.odpowiedz_agenta = odpowiedz


def czy_odmowa_mcp(tekst: str) -> bool:
    """Rozpoznaje odmowę zgody na narzędzie, także w opisie agenta zapisanym przez starszy Codex."""
    tekst = " ".join(tekst.lower().split())
    return any(fraza in tekst for fraza in (
        ODMOWA_MCP.lower(), "approval policy is never", "approval policy is set to never",
        "approval is required", "requires approval", "wymagają akceptacji",
    ))


@slad.wezel("Codex: wywołanie modelu", typ="generation", pomin=("plik_polityki",))
def uruchom(prompt, model, wysilek, timeout, rodzaj, plik_polityki=None):
    """Jedno `codex exec` w trybie read-only bez wbudowanej powłoki; każda awaria to BladModelu.

    Do zapisanego terminu limitu konta (`automat/limit_konta.py`) codex nie startuje wcale.
    """
    limit_konta.przed_wywolaniem("chatgpt")
    auth = katalog_logowania() / "auth.json"
    wersja_auth = _wersja_auth(auth)
    sprawdz_logowanie()
    model_jawny = model if model and model != DOMYSLNY and not model.startswith("claude-") else ""
    start = time.time()
    try:
        # Codex dołącza cwd do kontekstu, więc używamy stałego katalogu (teczka jest dostępna wyłącznie przez MCP).
        katalog = Path(katalog_oferty.get()) if katalog_oferty.get() else katalog_logowania().resolve() / "kontekst"
        katalog.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="cv-match-codex-") as tmp:
            plik = Path(tmp) / "wynik.txt"
            cmd = proces_codex.polecenie(
                sciezka_codex(), model_jawny, wysilek, str(katalog), str(plik), plik_polityki
            )
            w = proces_codex.wykonaj(
                cmd, input=prompt, text=True, env=model_codex_sladu.srodowisko(srodowisko()),
                timeout=timeout, cwd=katalog
            )
            z_pliku = plik.read_text(encoding="utf-8").strip() if plik.is_file() else ""
    except subprocess.TimeoutExpired:
        model_koszty.zapisz(rodzaj, None, time.time() - start, True)
        raise BladModelu(f"codex przekroczył limit czasu {timeout}s") from None
    except OSError as e:
        model_koszty.zapisz(rodzaj, None, time.time() - start, True)
        raise BladModelu(f"codex nie wystartował: {e}") from None
    tekst, usage, komunikat, wykonany_model, odmowa_mcp = model_codex_sladu.zdarzenia(w.stdout, czy_odmowa_mcp)
    stderr = w.stderr or ""
    if slad.aktywny():
        model_sesji, stderr = model_codex_sladu.diagnostyka(stderr)
        wykonany_model = wykonany_model or model_sesji
    model_sladu = wykonany_model or model_jawny
    tekst = z_pliku or tekst
    odmowa_mcp = bool(plik_polityki) and (
        odmowa_mcp or czy_odmowa_mcp(komunikat) or czy_odmowa_mcp(stderr)
    )
    blad = odmowa_mcp or w.returncode != 0 or bool(komunikat and not tekst) or not tekst
    if not wykonany_model and (tekst or usage is not None):
        wykonany_model = model_jawny or DOMYSLNY_CHATGPT
    model_koszty.zapisz(
        rodzaj, model_codex_sladu.zuzycie(usage), time.time() - start, blad,
        model=wykonany_model, model_sladu=model_sladu,
    )
    if odmowa_mcp:
        raise _OdmowaMCP(tekst)
    if not blad:
        return tekst
    sprawdz_odmowe("\n".join((komunikat or "", stderr)), dostawca="chatgpt")
    opis = " ".join((komunikat or stderr or w.stdout or "").split())[:200]
    maly = opis.lower()
    if any(z in maly for z in _ZNAKI_LIMITU):
        raise _BezPonowien(f"codex: limit konta ChatGPT (usage limit): {opis}")
    if any(z in maly for z in _ZNAKI_LOGOWANIA):
        _zapisz_odrzucenie(auth, wersja_auth)
        raise _niezalogowany(opis)
    raise BladModelu(f"codex błąd (kod {w.returncode}): {opis or 'pusta odpowiedź'}")


def zapytaj(system, tresc, model, wysilek, prob, rodzaj, log, timeout):
    """Pytanie bez narzędzi z ponowieniami (pauza 8 s, 16 s, 24 s); limit i brak logowania bez ponowień."""
    prompt = (
        f"{system}\n\n"
        "Odpowiedz od razu na podstawie podanego tekstu. Nie uruchamiaj poleceń i nie czytaj plików.\n\n"
        f"# Treść\n\n{tresc}"
    )
    ostatni = ""
    for i in range(max(1, prob)):
        try:
            return uruchom(prompt, model, wysilek, timeout, rodzaj)
        except (_BezPonowien, CzekaNaLimit):
            raise
        except BladModelu as e:
            ostatni = str(e)[:100]
            if i < prob - 1:
                if log:
                    log(f"  [model] próba {i + 1} nieudana: {ostatni} — ponawiam")
                _pauza(8 * (i + 1))
    raise BladModelu(f"model nie odpowiedział po {prob} próbach — {ostatni}")


def agent(zadanie, narzedzia, model, wysilek, katalog, timeout, rodzaj, log, dozwolone=None, env=None):
    """Agent w katalogu `katalog` przez serwer MCP `cv_match_narzedzia` (read-only, bez powłoki); awaria to BladModelu."""
    try:
        lista_zgod = sprawdz(narzedzia, dozwolone)
    except NiedozwoloneNarzedzia as e:
        raise BladModelu(f"agent {rodzaj}: {e}") from None
    katalog_rob = str(Path(katalog or tempfile.gettempdir()).resolve())
    fd, plik_polityki = tempfile.mkstemp(prefix="codex-polityka-", suffix=".json")
    os.close(fd)
    try:
        Path(plik_polityki).write_text(
            json.dumps(
                {
                    "katalog": katalog_rob,
                    "narzedzia": narzedzia or "",
                    "dozwolone": lista_zgod,
                    "env": dict(env or {}),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        if lista_zgod:
            zadanie += (
                "\n\nNARZĘDZIA: używaj narzędzi serwera MCP `cv_match_narzedzia` "
                "(odpowiednio `bash`, `read`, `write`, `glob`, `grep` — wyłącznie przyznanych temu zadaniu)."
            )
        return uruchom(zadanie, model, wysilek, timeout, rodzaj, plik_polityki=plik_polityki)
    except BladModelu as e:
        if log:
            log(f"  [model] agent {rodzaj}: {str(e)[:140]}")
        raise
    finally:
        try:
            os.unlink(plik_polityki)
        except OSError:
            pass
