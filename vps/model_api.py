"""Dostawca `api` bramy modelu cv-match: płaci z puli kredytów API Anthropic, nie z abonamentu Claude.

Messages API obsługuje pytania oraz agentów z wydzielonym prefiksem i narzędziami MCP.
Wywołania agentów przekazujące sam tekst korzystają z `claude-agent-sdk`. Klucz czyta `odczytaj_klucz` ze wskazania `keychain:`, `plik:` albo `env:` w
modele.toml; klucz nigdy nie trafia do logów, wyjątków ani wyników. Tu mieszka też wyjątek
`BladModelu`, który brama `vps/model.py` re-eksportuje (jedna klasa dla obu modułów, bez cyklu).
"""

import json

import os
import subprocess
import time
import urllib.error
import urllib.request
from functools import lru_cache
from urllib.parse import urlencode

from automat.cykl_pula_modelu import LimitDostawcy, sprawdz_odmowe
from automat import slad

import model_koszty
import model_mcp
from model_cennik import (  # noqa: F401 — re-eksport
    CENNIK,
    CENNIK_DATA,
    CENNIK_DLUGI,
    koszt_usd,
)
from model_domyslny import DOMYSLNY, ModelKatalogu
from model_pamiec import bloki_systemu, wiadomosci_z_pamiecia
from model_prompt import ZadanieAgenta

ADRES = "https://api.anthropic.com/v1/messages"
WERSJA_API = "2023-06-01"
WERSJA_KATALOGU = "2026-10-21"
# Najdłuższa odpowiedź: CV w HTML zapisane w JSON (07.11 przekroczyło 16000) plus myślenie, które wlicza się do limitu.
MAX_TOKENS = 64000
CZAS_MAX = 900
_DOMYSLNY_LIMIT = object()
# Zmienne, które w Claude Code wygrywają z ANTHROPIC_API_KEY albo kierują rachunek na abonament
# (https://code.claude.com/docs/en/authentication, „Authentication precedence”).
ZMIENNE_ABONAMENTU = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN") + tuple(
    f"CLAUDE_CODE_USE_{x}" for x in ("BEDROCK", "VERTEX", "FOUNDRY")
)
ZMIENNA_CZYSZCZENIA = "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"
NAGLOWKI = {"anthropic-version": WERSJA_API, "content-type": "application/json"}

class BladModelu(RuntimeError):
    """Wywołanie modelu nie dało odpowiedzi (limit abonamentu, logowanie, czas, pusty wynik).

    To NIE jest „model nic nie znalazł”: kod nad bramą nie może liczyć tego jako wyniku ani
    zużywać prób na wiersz (lekcja z przeglądu 04.11.2026, LEARNED.md).
    """


class CzekaNaLimit(BladModelu):
    """Do terminu odnowienia limitu konta dostawca nie dostaje żadnego wywołania (`automat/limit_konta.py`)."""

    def __init__(self, tekst, termin, dostawca):
        super().__init__(tekst)
        self.termin = termin
        self.dostawca = dostawca


class _Ponow(BladModelu):
    """Błąd przejściowy (429, 529, 5xx, sieć, czas): ma sens kolejna próba."""

    def __init__(self, tekst, czekaj=0):
        super().__init__(tekst)
        self.czekaj = czekaj


def odczytaj_klucz(spec, *, zmienna="ANTHROPIC_API_KEY"):
    """Klucz API ze wskazania `keychain:<nazwa>`, `plik:<ścieżka>` albo `env:<ZMIENNA>`."""
    spec = (spec or "").strip()
    if not spec:
        raise BladModelu("dostawca api bez klucza: ustaw [model].klucz w modele.toml")
    rodzaj, _, cel = spec.partition(":")
    if rodzaj not in ("keychain", "plik", "env"):
        raise BladModelu(f"klucz: nieznane wskazanie {rodzaj!r} (keychain/plik/env)")
    try:
        klucz = _surowy_klucz(rodzaj, cel.strip(), zmienna)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise BladModelu(f"klucz {spec}: błąd odczytu ({type(e).__name__})") from None
    if not klucz:
        raise BladModelu(f"klucz {spec}: pusty albo nie znaleziono")
    return klucz


def katalog_modeli(klucz):
    """Modele dostępne dla klucza API Anthropic, od najnowszego."""
    opcje, kursory = [], set()
    parametry = {"limit": 100}
    while True:
        zadanie = urllib.request.Request(
            "https://api.anthropic.com/v1/models?" + urlencode(parametry),
            headers={"x-api-key": klucz, "anthropic-version": WERSJA_KATALOGU},
        )
        with urllib.request.urlopen(zadanie, timeout=10) as odp:
            strona = json.load(odp)
        if not isinstance(strona, dict) or not isinstance(strona.get("data"), list):
            raise BladModelu("API Anthropic: nieczytelna lista modeli")
        for model in strona["data"]:
            if not isinstance(model, dict) or not isinstance(model.get("id"), str):
                raise BladModelu("API Anthropic: nieczytelny identyfikator modelu")
            # https://platform.claude.com/docs/en/api/models/list
            mozliwosci = model.get("capabilities")
            wysilek = (mozliwosci or {}).get("effort") or {}
            poziomy = None if mozliwosci is None else ()
            if wysilek.get("supported") is True:
                poziomy = tuple(
                    poziom for poziom, cecha in wysilek.items()
                    if isinstance(cecha, dict) and cecha.get("supported") is True
                )
            opcje.append(ModelKatalogu(
                model["id"], model.get("display_name") or model["id"], poziomy, polecany=not opcje,
            ))
        if not strona.get("has_more"):
            return tuple(opcje)
        kursor = strona.get("last_id")
        if not isinstance(kursor, str) or not kursor or kursor in kursory:
            raise BladModelu("API Anthropic: nieczytelny kursor listy modeli")
        kursory.add(kursor)
        parametry["after_id"] = kursor


def lista_modeli(klucz):
    return tuple((m.id, m.nazwa) for m in katalog_modeli(klucz))


@lru_cache(maxsize=8)
def _pierwszy_model(klucz, _okno):
    # Messages API wymaga jawnego modelu. Lista jest uporządkowana od najnowszego.
    try:
        opcje = lista_modeli(klucz)
    except (OSError, ValueError, BladModelu):
        raise BladModelu("API Anthropic: nie udało się pobrać domyślnego modelu") from None
    if not opcje:
        raise BladModelu("API Anthropic: nie ma modeli dostępnych dla tego klucza")
    return opcje[0][0]


def _model_api(model, klucz):
    return _pierwszy_model(klucz, int(time.monotonic() // 86400)) if model == DOMYSLNY else model



def _surowy_klucz(rodzaj, cel, zmienna="ANTHROPIC_API_KEY"):
    """Pęk kluczy (macOS `security`), plik (`ZMIENNA=wartość` albo sama wartość) lub zmienna."""
    if rodzaj == "env":
        return os.environ.get(cel, "").strip()
    if rodzaj == "keychain":
        polecenie = ["security", "find-generic-password", "-s", cel, "-w"]
        w = subprocess.run(polecenie, capture_output=True, text=True, timeout=30)  # noqa: PLW1510
        return (w.stdout or "").strip() if w.returncode == 0 else ""
    with open(os.path.expanduser(cel), encoding="utf-8") as f:
        linie = [x.strip().removeprefix("export ").strip() for x in f]
    pary = [x.partition("=") for x in linie if x[:1] not in ("", "#")]
    if len(pary) > 1:  # kilka linii ZMIENNA=wartość: tylko ANTHROPIC_API_KEY
        pary = [p for p in pary if p[0].strip() == zmienna][:1]
    if not pary:
        return ""
    nazwa, znak, wartosc = pary[0]
    nazwa_ok = znak and nazwa.strip().replace("_", "").isalnum()
    return (wartosc if nazwa_ok else nazwa + znak + wartosc).strip().strip("\"'")


def _bez_klucza(tekst, klucz):
    """Tekst do komunikatu z kluczem zamaskowanym (gdyby usługa go odbiła)."""
    tekst = str(tekst)
    return tekst.replace(klucz, "***") if klucz else tekst


@slad.wezel("Anthropic: wywołanie modelu", typ="generation", pomin=("klucz",))
def _wyslij(klucz, cialo, timeout):
    """Jedno zapytanie POST; zwraca słownik odpowiedzi albo rzuca _Ponow/BladModelu."""
    from automat import limit_konta  # noqa: PLC0415 — limit_konta importuje stąd CzekaNaLimit

    limit_konta.przed_wywolaniem("api")
    zadanie = urllib.request.Request(
        ADRES,
        data=json.dumps(cialo).encode("utf-8"),
        method="POST",
        headers={"x-api-key": klucz, **NAGLOWKI},
    )
    try:
        with urllib.request.urlopen(zadanie, timeout=timeout) as odp:
            wynik = json.loads(odp.read().decode("utf-8"))
            if slad.aktywny() and isinstance(wynik, dict):
                slad.model(wynik.get("model") or cialo.get("model"),
                           model_koszty.tokeny_sladu(wynik.get("usage") or {}))
            return wynik
    except urllib.error.HTTPError as e:
        try:
            tresc = (
                json.loads(e.read().decode("utf-8")).get("error", {}).get("message", "")
            )
        except Exception:  # noqa: BLE001 — treść błędu jest tylko do komunikatu
            tresc = ""
        opis = _bez_klucza(f"API {e.code}: {tresc[:150]}", klucz)
        if e.code == 429:
            sprawdz_odmowe(tresc, e.headers, http_429=True, dostawca="api")
        if e.code == 429 or e.code >= 500:
            try:
                czekaj = min(float(e.headers.get("retry-after") or 0), 60.0)
            except (TypeError, ValueError, AttributeError):
                czekaj = 0
            raise _Ponow(opis, czekaj) from None
        raise BladModelu(opis) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        opis = f"API sieć: {type(e).__name__}: {str(e)[:100]}"
        raise _Ponow(_bez_klucza(opis, klucz)) from None
    except ValueError:
        raise _Ponow("API: odpowiedź nie jest JSON") from None


def zapytaj(
    system, tresc, model, wysilek, prob, rodzaj, log, timeout=_DOMYSLNY_LIMIT, klucz_spec="",
    system_staly="", ttl="5m",
):
    """Pytanie bez narzędzi: tekst odpowiedzi; ponowienia przy 429/529/5xx (pauza 8 s, 16 s, 24 s).

    `system_staly`: prefiks systemu wspólny dla wielu wywołań (blok z pamięcią podręczną).
    """
    klucz = odczytaj_klucz(klucz_spec)
    model = _model_api(model, klucz)
    cialo = {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "messages": wiadomosci_z_pamiecia(tresc, ttl) if isinstance(tresc, list) else [{"role": "user", "content": tresc}],
    }
    bloki = bloki_systemu(system, system_staly, ttl)
    if bloki:
        cialo["system"] = bloki
    if wysilek:
        # https://platform.claude.com/docs/en/build-with-claude/effort: `output_config.effort`
        cialo["output_config"] = {"effort": wysilek}
    ostatni = ""
    limit = CZAS_MAX if timeout is _DOMYSLNY_LIMIT else timeout
    for i in range(max(1, prob)):
        start = time.time()
        try:
            odp = _wyslij(klucz, cialo, limit)
        except _Ponow as e:
            model_koszty.zapisz(rodzaj, None, time.time() - start, True)
            ostatni = str(e)
            if i < prob - 1:
                if log:
                    log(f"  [model] próba {i + 1} nieudana: {ostatni} — ponawiam")
                time.sleep(max(8 * (i + 1), e.czekaj))
            continue
        except BladModelu:
            model_koszty.zapisz(rodzaj, None, time.time() - start, True)
            raise
        usage = odp.get("usage") or {}
        bloki = [b for b in odp.get("content") or [] if b.get("type") == "text"]
        tekst = "".join(b.get("text", "") for b in bloki).strip()
        powod = odp.get("stop_reason")
        blad = not tekst or powod in ("max_tokens", "refusal")
        wykonany = odp.get("model") or model
        zuzycie = {"usage": usage, "total_cost_usd": koszt_usd(wykonany, usage)}
        model_koszty.zapisz(rodzaj, zuzycie, time.time() - start, blad, model=wykonany)
        if blad:
            raise BladModelu(f"API bez odpowiedzi ({powod}): {tekst[:120]!r}")
        return tekst
    raise BladModelu(f"model nie odpowiedział po {prob} próbach — {ostatni}")


def srodowisko_agenta(klucz, dodatkowe=None):
    """Zmienne dla procesu agenta: klucz API, zmienne abonamentu wyzerowane.

    SDK nakłada `env` na odziedziczone środowisko (nie umie usunąć zmiennej), więc zmienne
    abonamentu dostają pustą wartość, którą Claude Code traktuje jak brak.
    """
    # ZMIENNA_CZYSZCZENIA=1: Claude Code zabiera poświadczenia (w tym klucz)
    # procesom, które agent uruchamia przez Bash; wymusza też tryb zgody `default`.
    env = {str(k): str(v) for k, v in (dodatkowe or {}).items()}
    env.update({"ANTHROPIC_API_KEY": klucz, "IS_SANDBOX": "1", ZMIENNA_CZYSZCZENIA: "1"})
    env.update({k: "" for k in ZMIENNE_ABONAMENTU})
    if not os.environ.get("HOME") and os.path.isdir(os.path.expanduser("~")):
        env["HOME"] = os.path.expanduser("~")  # bez HOME: katalog domowy użytkownika procesu z bazy kont
    return env


def _opcje(sdk, model, wysilek, katalog, klucz, serwery, zgody, cache_promptow=True):
    """Sesja SDK z narzędziami wyłącznie ze wskazanego serwera MCP."""
    extra = {"no-session-persistence": None}
    if not serwery:
        extra["safe-mode"] = None
    env = {"ENABLE_TOOL_SEARCH": "false"}
    if not cache_promptow:
        env["DISABLE_PROMPT_CACHING"] = "1"
    return sdk.ClaudeAgentOptions(
        model=model,
        effort=wysilek or None,
        system_prompt={"type": "preset", "preset": "claude_code"},
        tools=[],
        allowed_tools=zgody,
        permission_mode="dontAsk",
        cwd=katalog,
        setting_sources=[],  # bez ustawień użytkownika, projektu i lokalnych
        settings=model_mcp.USTAWIENIA,
        mcp_servers=serwery,
        strict_mcp_config=True,
        extra_args=extra,
        env=srodowisko_agenta(klucz, env),
    )


async def _przebieg(sdk, zadanie, opcje):
    """Ostatni ResultMessage i modele wiadomości asystenta z przebiegu agenta."""
    wynik, modele = None, set()
    async for wiad in sdk.query(prompt=zadanie, options=opcje):
        if isinstance(wiad, sdk.ResultMessage):
            wynik = wiad
        elif isinstance(wiad, sdk.AssistantMessage) and wiad.model and wiad.model != "<synthetic>":
            modele.add(wiad.model)
    return wynik, "+".join(sorted(modele))


def agent(zadanie, narzedzia, model, wysilek, katalog, timeout, rodzaj, log, **kw):
    """Zadanie z wydzielonym prefiksem idzie przez Messages, prosty tekst przez SDK.

    `kw`: `dozwolone` (wzorzec zgody na narzędzie) i `klucz_spec` (wskazanie klucza).
    """
    from automat import limit_konta  # noqa: PLC0415

    limit_konta.przed_wywolaniem("api")
    if isinstance(zadanie, ZadanieAgenta):
        from model_api_agent import agent_messages

        return agent_messages(zadanie, narzedzia, model, wysilek, katalog, timeout, rodzaj, log, **kw)

    return _agent_sdk(zadanie, narzedzia, model, wysilek, katalog, timeout, rodzaj, log, **kw)


@slad.wezel("Anthropic SDK: agent", typ="generation", pomin=("kw", "log"))
def _agent_sdk(zadanie, narzedzia, model, wysilek, katalog, timeout, rodzaj, log, **kw):
    """Uruchamia pojedynczą sesję SDK."""
    import asyncio

    try:
        import claude_agent_sdk as sdk  # potrzebny tylko dostawcy api
    except ImportError:
        raise BladModelu(
            "brak pakietu claude-agent-sdk (dostawca api, agent): "
            "pip install -r requirements.txt"
        ) from None
    klucz = odczytaj_klucz(kw.get("klucz_spec", ""))
    model = _model_api(model, klucz)
    dozw = kw.get("dozwolone")
    limit = CZAS_MAX if timeout is _DOMYSLNY_LIMIT else timeout
    start = time.time()
    wynik, wykonany = None, ""
    try:
        with model_mcp.sesja(narzedzia, dozw, katalog, kw.get("env")) as (roboczy, serwery, zgody):
            opcje = _opcje(sdk, model, wysilek, roboczy, klucz, serwery, zgody, kw.get("cache_promptow", True))
            prompt = zadanie + model_mcp.INSTRUKCJA if serwery else zadanie
            slad.wejscie_modelu({"wiadomości": [{"role": "user", "content": prompt}]})
            wynik, wykonany = asyncio.run(asyncio.wait_for(_przebieg(sdk, prompt, opcje), limit))
        tekst = str(getattr(wynik, "result", "") or "").strip()
        if wynik is None or wynik.is_error or wynik.subtype != "success" or not tekst:
            status = getattr(wynik, "api_error_status", None)
            sprawdz_odmowe(tekst, http_429=str(status) == "429", dostawca="api")
            opis = f"({getattr(wynik, 'subtype', None)}, {status}): {tekst[:120]!r}"
            raise BladModelu(f"agent api błąd {opis}")
    except LimitDostawcy:
        _zapisz_agenta(rodzaj, wynik, start, True, wykonany)
        raise
    except Exception as ex:  # noqa: BLE001 — każda awaria SDK to BladModelu
        naglowki = getattr(getattr(ex, "response", None), "headers", None)
        sprawdz_odmowe(str(ex), naglowki, http_429=getattr(ex, "status_code", None) == 429, dostawca="api")
        if isinstance(ex, (asyncio.TimeoutError, TimeoutError)):
            ex = BladModelu(f"agent api przekroczył limit czasu{f' {limit}s' if limit is not None else ''}")
        elif not isinstance(ex, BladModelu):
            ex = BladModelu(f"agent api: {type(ex).__name__}: {str(ex)[:120]}")
        _zapisz_agenta(rodzaj, wynik, start, True, wykonany)
        if log:
            log(f"  [model] agent {rodzaj}: {_bez_klucza(ex, klucz)[:140]}")
        raise BladModelu(_bez_klucza(ex, klucz)) from None
    _zapisz_agenta(rodzaj, wynik, start, False, wykonany or model)
    return _bez_klucza(tekst, klucz)  # agent mógł wypisać klucz ze środowiska


def _zapisz_agenta(rodzaj, wynik, start, blad, model):
    """Zużycie i koszt z ResultMessage SDK do model_koszty (brak wyniku = samo zliczenie błędu)."""
    odp = wynik and {"usage": wynik.usage, "total_cost_usd": wynik.total_cost_usd}
    model_koszty.zapisz(rodzaj, odp, time.time() - start, blad, model=model)
