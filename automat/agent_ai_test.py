"""Sprawdzenie połączenia z dostawcą AI zapisanym w ustawieniach i zdanie wyniku po polsku.

Ustawienia modelu czytane są z pliku przy każdym sprawdzeniu. Próba idzie modelem głównym z limitem 60 s.
Konto ChatGPT dostaje odczyt przez MCP, pozostali dostawcy krótkie pytanie. Każda awaria wraca jako `Wynik` ze stanem
i zdaniem bez śladu stosu, bez klucza i bez miejsca, w którym klucz leży. Jedno sprawdzenie naraz na proces panelu.
"""

from __future__ import annotations

import re
import secrets
import tempfile
import threading
import time
from collections import namedtuple
from pathlib import Path

from automat import sekret
from automat import ustawienia_schemat as us
from automat.konfiguracja import modele_plik
from automat.narzedzia_agentow import uprawnienia
from automat.ustawienia_klucze_modele import DOSTAWCY_OPIS
from model_codex import ODMOWA_MCP
from model_domyslny import DOMYSLNY, DOMYSLNY_CHATGPT

Wynik = namedtuple("Wynik", "stan zdanie")
LIMIT_S = 60
MAX_KOMUNIKAT = 200
UKRYTE = "[ukryte]"
KROK = "agent-ai-test"
SYSTEM = "Odpowiadasz jednym słowem, bez wyjaśnień."
PYTANIE = "To sprawdzenie połączenia. Odpisz jednym słowem: OK"
_BLOKADA = threading.Lock()
_RX_KLUCZ = re.compile(r"sk-[A-Za-z0-9_-]{8,}")
_RX_PROBY = re.compile(r"^model nie odpowiedział po \d+ próbach — ")
_RX_LIMIT = re.compile(
    r"\b429\b|usage limit|rate limit|hit your limit|limit reached|credit balance"
)
_RX_CZAS = re.compile(r"limit czasu|timed out|timeout")
_RX_ODMOWA = re.compile(r"\b40[13]\b")
_RX_LOGOWANIE = re.compile(
    r"\b40[13]\b|bez klucza|wymaga klucza|wymaga pola|^(?:klucz|sekret)\b|api[ -]?key|authentication|"
    r"nie znaleziono polecenia|not logged in|oauth|/login|subscription access"
)

NA_SUCHO = "Panel działa w trybie na sucho, więc nie pytam dostawcy. Uruchom panel zwyczajnie, żeby sprawdzić połączenie."
ZAJETE = (
    "Sprawdzanie już trwa. Poczekaj na jego wynik i dopiero wtedy kliknij ponownie."
)
LIMIT = (
    "Dostawca odmawia: skończył się limit. Automat nie oceni ofert, dopóki limit nie wróci "
    "albo nie wybierzesz innego dostawcy."
)
BRAK_PROGRAMU = (
    "Nie znalazłem programu claude na tym komputerze. Zainstaluj go i zaloguj się w nim na konto z abonamentem "
    "albo wybierz innego dostawcę."
)
BRAK_LOGOWANIA = (
    "Program claude nie jest zalogowany albo abonament nie daje dostępu. Zaloguj się w programie claude "
    "na tym komputerze i sprawdź ponownie."
)
ODRZUCONY_KLUCZ = (
    "Dostawca odrzucił klucz API. Sprawdź, czy klucz jest aktualny i ma uprawnienia; miejsce, w którym leży, "
    "ustawiasz w polu „Skąd wziąć klucz API”."
)
BRAK_KLUCZA = (
    "Nie mogę odczytać klucza API. Wpisz w polu „Skąd wziąć klucz API”, gdzie leży klucz, zapisz "
    "i sprawdź go przyciskiem „Sprawdź” obok pola."
)
BRAK_CODEX = (
    "Nie znalazłem programu codex na tym komputerze. Zainstaluj go (npm install -g @openai/codex) i zaloguj się "
    "w nim kontem ChatGPT albo wybierz innego dostawcę."
)
BRAK_LOGOWANIA_CHATGPT = (
    "Konto ChatGPT nie jest zalogowane. Otwórz Ustawienia → Modele → Konto ChatGPT, zaloguj się kodem i sprawdź ponownie."
)
ZLE_USTAWIENIA = "Nie mogę sprawdzić połączenia: ustawienia modelu mają błąd albo nie ma ich na tym komputerze."
PUSTA = "Dostawca odpowiedział pustą wiadomością, więc nie uznaję połączenia za działające. Spróbuj ponownie."


def zrob_brame(modele: dict):
    """Prawdziwa brama modelu ustawiona podanymi wartościami (dostawca, wysiłek, klucz), jak w `baza_model.brama_z_pliku`."""
    from automat import baza_wyciag as bw  # noqa: PLC0415 — brama ładowana dopiero przy sprawdzeniu
    from automat.brama import Brama  # noqa: PLC0415

    return Brama(bw._Ustawienia(modele=modele))


def nazwa_dostawcy(dostawca: str) -> str:
    """Nazwa dostawcy zwykłym językiem z listy `DOSTAWCY_OPIS` (nieznany identyfikator wraca bez zmian)."""
    return next((p[1] for p in DOSTAWCY_OPIS if p[0] == dostawca), dostawca)


def _tajne(modele: dict) -> list:
    """Teksty do ukrycia w komunikacie: wskazanie klucza, ścieżka z niego, sam klucz."""
    tajne = []
    wskazanie = str(modele.get("klucz") or "").strip()
    if wskazanie:
        cel = wskazanie.partition(":")[2].strip()
        tajne.extend([wskazanie, cel])
        if wskazanie.startswith("plik:") and cel:
            tajne.append(str(Path(cel).expanduser()))
        if modele.get("dostawca") == "api":
            try:
                tajne.append(sekret.odczytaj(wskazanie))
            except Exception:  # noqa: BLE001  # nieczytelny klucz: nie ma czego ukrywać
                pass
    return sorted({t for t in tajne if len(t) >= 4}, key=len, reverse=True)


def _oczysc(komunikat: str, modele: dict) -> str:
    """Komunikat w jednej linii, bez sekretów; maska idzie przed przycięciem, żeby nie został kawałek klucza."""
    tekst = _RX_PROBY.sub("", " ".join(str(komunikat).split()))
    for t in _tajne(modele):
        tekst = tekst.replace(t, UKRYTE)
    return _RX_KLUCZ.sub(UKRYTE, tekst)[:MAX_KOMUNIKAT]


def _z_bledu(komunikat: str, modele: dict) -> Wynik:
    """Stan i zdanie z komunikatu błędu dostawcy albo bramy."""
    maly = _RX_PROBY.sub("", str(komunikat).strip()).lower()
    if modele.get("dostawca") == "chatgpt" and maly == ODMOWA_MCP.lower():
        return Wynik("blad", ODMOWA_MCP)
    if _RX_LIMIT.search(maly):
        return Wynik("limit", LIMIT)
    if _RX_CZAS.search(maly):
        return Wynik(
            "czas",
            f"Dostawca nie odpowiedział w {LIMIT_S} s. Spróbuj ponownie za chwilę. Komunikat: {_oczysc(komunikat, modele)}",
        )
    if modele.get("dostawca") == "chatgpt" and _RX_LOGOWANIE.search(maly):
        if "nie znaleziono polecenia" in maly:
            return Wynik("logowanie", BRAK_CODEX)
        return Wynik("logowanie", BRAK_LOGOWANIA_CHATGPT)
    if _RX_LOGOWANIE.search(maly):
        if "nie znaleziono polecenia" in maly:
            return Wynik("logowanie", BRAK_PROGRAMU)
        if modele.get("dostawca") != "api" and "klucz" not in maly:
            return Wynik("logowanie", BRAK_LOGOWANIA)
        return Wynik(
            "logowanie", ODRZUCONY_KLUCZ if _RX_ODMOWA.search(maly) else BRAK_KLUCZA
        )
    return Wynik(
        "blad",
        f"Połączenie nie działa. Komunikat dostawcy: {_oczysc(komunikat, modele)}",
    )


def _ustawienia(kon, nadpisz: dict | None = None) -> tuple:
    """(model główny, ustawienia bramy) z pliku modeli (opcjonalnie z nadpisaniem wyborów z formularza)."""
    plik = us.sciezki_plikow(kon)["M"]
    surowe, _ = us.wczytaj(plik)
    if nadpisz is None:
        d = modele_plik.wczytaj(plik)
        model = str((surowe.get("model") or {}).get("model", "")).strip()
    else:
        sekcja = surowe.get("model") if isinstance(surowe.get("model"), dict) else {}

        def pole(klucz: str, domyslna: str = "") -> str:
            if klucz in nadpisz:
                return str(nadpisz[klucz] or "").strip() or domyslna
            return str(sekcja.get(klucz, domyslna) or "").strip() or domyslna

        model = pole("model")
        if not model:
            raise modele_plik.BladPlikuModeli("brak pola [model].model")
        dostawca = modele_plik.migruj_dostawce(pole("dostawca", "claude-cli"))
        if dostawca not in modele_plik.DOSTAWCY:
            raise modele_plik.BladPlikuModeli(f"nieznany dostawca {dostawca!r}")
        wysilek = pole("wysilek", "medium")
        klucz = pole("klucz_openai" if dostawca == "openai" else "klucz")
        if klucz and not klucz.startswith(modele_plik.PREFIKSY_KLUCZA):
            if dostawca in ("api", "openai"):
                raise modele_plik.BladPlikuModeli(
                    "klucz musi zaczynać się od keychain:, plik: albo env:"
                )
            klucz = ""
        if dostawca in ("api", "openai") and not klucz:
            raise modele_plik.BladPlikuModeli("dostawca api wymaga pola [model].klucz")
        d = {"dostawca": dostawca, "wysilek": wysilek, "klucz": klucz}
        if dostawca == "ollama":
            d["ollama_url"] = pole("ollama_url", modele_plik.DOMYSLNY_ADRES_OLLAMA)
    modele = {k: d[k] for k in ("dostawca", "wysilek", "klucz")}
    if d["dostawca"] == "ollama":
        modele["ollama_url"] = d["ollama_url"]
    return model, modele


def _sprawdz_mcp(brama, model: str) -> tuple:
    """Jednorazowy kod jest dostępny dla agenta wyłącznie przez odczyt pliku próbnego."""
    kod = secrets.token_hex(16)
    with tempfile.TemporaryDirectory(prefix="cv-match-proba-mcp-") as katalog:
        teczka = Path(katalog)
        (teczka / "proba-mcp.txt").write_text(kod, encoding="utf-8")
        narz = uprawnienia(KROK, None, teczka)
        tekst, uzycie = brama.agent(
            KROK, "Użyj narzędzia MCP read z argumentem sciezka: proba-mcp.txt. "
            "Zwróć wyłącznie zawartość pliku, bez cudzysłowów i formatowania.",
            narz.narzedzia, model, teczka, LIMIT_S, dozwolone=narz.dozwolone,
        )
    return str(tekst or "").strip() == kod, uzycie


def _sprawdz(kon, fabryka, zegar, nadpisz: dict | None = None) -> Wynik:
    try:
        model, modele = _ustawienia(kon, nadpisz)
    except modele_plik.BladPlikuModeli as e:
        w = _z_bledu(str(e), {})
        return w if w.stan == "logowanie" else Wynik("blad", ZLE_USTAWIENIA)
    except us.BladPliku:
        return Wynik("blad", ZLE_USTAWIENIA)
    try:
        brama = fabryka(modele)
        przed = zegar()
        if modele["dostawca"] == "chatgpt":
            odczyt, uzycie = _sprawdz_mcp(brama, model)
            if not odczyt:
                return Wynik("blad", "ChatGPT nie potwierdził odczytu pliku próbnego przez narzędzie MCP.")
        else:
            tekst, uzycie = brama.zapytaj(
                KROK, SYSTEM, PYTANIE, model=model, timeout=LIMIT_S, prob=1
            )
            if not str(tekst or "").strip():
                return Wynik("blad", PUSTA)
        po = zegar()
    except (Exception, SystemExit) as e:  # noqa: BLE001  # każda awaria bramy i dostawcy to zdanie, nie wyjątek
        return _z_bledu(str(e) or type(e).__name__, modele)
    wykonany = (uzycie or {}).get("model")
    if wykonany == DOMYSLNY_CHATGPT:
        model_opis = "domyślny konta"
    elif wykonany:
        model_opis = wykonany
    elif model == DOMYSLNY or (modele["dostawca"] == "chatgpt" and model.startswith("claude-")):
        model_opis = "domyślny konta"  # codex nie zna modeli Claude, bierze model domyślny konta ChatGPT
    else:
        model_opis = model
    return Wynik(
        "dziala",
        f"Działa. {nazwa_dostawcy(modele['dostawca'])}, model {model_opis}, odpowiedź po {max(0, int(po - przed))} s.",
    )


def sprawdz_polaczenie(
    kon, brama_fabryka=None, zegar=None, na_sucho: bool = False, nadpisz: dict | None = None
) -> Wynik:
    """Jedno pytanie do dostawcy (z pliku modeli albo z `nadpisz`); `brama_fabryka(modele)` domyślnie `zrob_brame`."""
    if na_sucho:
        return Wynik("na_sucho", NA_SUCHO)
    if not _BLOKADA.acquire(blocking=False):
        return Wynik("zajete", ZAJETE)
    try:
        return _sprawdz(kon, brama_fabryka or zrob_brame, zegar or time.monotonic, nadpisz)
    except (Exception, SystemExit) as e:  # noqa: BLE001  # funkcja nigdy nie rzuca
        return Wynik("blad", f"Sprawdzenie nie mogło się odbyć ({type(e).__name__}).")
    finally:
        _BLOKADA.release()
