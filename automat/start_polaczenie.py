"""„Połącz” z kroku 3 kreatora: jedna praca w tle na instalację, od instalacji programu do próbnej odpowiedzi modelu.

Droga „Konto Claude”: instalacja `claude`, gdy go brak → próbna odpowiedź → gdy konto nie jest zalogowane,
`claude setup-token` (link i kod w panelu, `logowanie_claude`) → token w pliku 0600 → próbna odpowiedź.
Droga „Konto ChatGPT”: instalacja Codex, gdy go brak → logowanie kodem jak w Ustawieniach (`strona_chatgpt_codex`)
→ próbna odpowiedź. Droga „Klucz API”: próbna odpowiedź z zapisanym kluczem. Dostawca trafia do `modele.toml`, a krok
zalicza się dopiero po udanej odpowiedzi (`start_stan.zapisz_polaczenie`). Stan pracy żyje w pamięci procesu panelu.
"""

from __future__ import annotations

import hashlib
import queue
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field

from automat import agent_ai_test, logowanie_claude as lc
from automat import sekret
from automat import start_stan as ss
from automat import ustawienia_schemat as us
from automat import ustawienia_zapis as uz

DROGI = {"claude-cli": "Konto Claude", "chatgpt": "Konto ChatGPT", "api": "Klucz API"}
PACZKA_CODEX = "@openai/codex"
LIMIT_KODU_S = 15 * 60
TRWAJACE = ("instalacja", "proba", "start", "wymiana", "chatgpt")  # fazy, w których panel sam się odświeża
OPISY = {
    "instalacja": "Instaluję program na tym komputerze. Trwa to zwykle poniżej minuty.",
    "start": "Przygotowuję logowanie do konta Claude…",
    "kod": "Otwórz stronę logowania Claude, zaloguj się kontem z abonamentem i wklej tutaj kod, który pokaże strona.",
    "wymiana": "Sprawdzam kod i zapisuję logowanie…",
    "chatgpt": "Otwórz stronę OpenAI, zaloguj się i wpisz poniższy kod.",
    "proba": "Wysyłam próbne pytanie do modelu…",
}
_ZAMEK = threading.Lock()
_PRACE: dict = {}  # katalog konfiguracji -> Praca


@dataclass
class Praca:
    """Bieżąca albo ostatnia praca „Połącz” jednej instalacji."""

    dostawca: str
    faza: str = "instalacja"  # instalacja, proba, start, kod, wymiana, chatgpt, polaczone, blad
    opis: str = ""
    link: str = ""
    kod: str = ""  # kod urządzenia ChatGPT do przepisania (nie sekret Claude)
    kody: queue.Queue = field(default_factory=queue.Queue)
    czeka_na_kod: threading.Event = field(default_factory=threading.Event)  # sygnał: link jest na ekranie, można podać kod
    watek: threading.Thread | None = None

    @property
    def trwa(self) -> bool:
        return self.faza not in ("polaczone", "blad")


def _codex():
    import model_codex  # noqa: PLC0415 — moduł bramy, ładowany dopiero przy łączeniu

    return model_codex


def _zainstaluj_codex(uruchom=subprocess.run, ktory=shutil.which) -> None:
    if not ktory("npm"):
        raise lc.BladLogowania("Do instalacji Codex potrzebny jest Node.js (npm). Zainstaluj Node.js i kliknij „Połącz” jeszcze raz.")
    try:
        w = uruchom(["npm", "install", "-g", PACZKA_CODEX], capture_output=True, timeout=lc.LIMIT_INSTALACJI_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise lc.BladLogowania(f"Instalacja Codex nie powiodła się ({type(e).__name__}).") from e
    if w.returncode != 0:
        raise lc.BladLogowania(f"Instalacja Codex nie powiodła się (npm zakończył się kodem {w.returncode}).")


def _codex_jest() -> bool:
    try:
        return bool(_codex().sciezka_codex())
    except Exception:  # noqa: BLE001 — każdy błąd bramy znaczy tu „nie ma programu”
        return False


def _codex_zalogowany() -> bool:
    from automat import logowanie_chatgpt  # noqa: PLC0415

    return _codex().gotowosc()[0] and not logowanie_chatgpt.wylogowany("chatgpt")


def _logowanie_chatgpt(w, praca: Praca, spij) -> None:
    """Logowanie kodem urządzenia tym samym kodem co Ustawienia → Modele; kod i link przepisuje do pracy."""
    from automat import strona_chatgpt_codex as scc  # noqa: PLC0415

    scc.obsluz(w, "zaloguj")
    termin = time.monotonic() + 17 * 60
    while time.monotonic() < termin:
        faza, link, kod = scc.stan_logowania()
        praca.link, praca.kod = link, kod
        if faza != "trwa":
            break
        spij(1)
    if not _codex_zalogowany():
        raise lc.BladLogowania("Logowanie do konta ChatGPT nie powiodło się albo kod wygasł. Kliknij „Połącz” jeszcze raz.")


@dataclass
class Zaleznosci:
    """Czynności zewnętrzne pracy; testy podmieniają je atrapami."""

    znajdz_claude: object = lc.znajdz
    zainstaluj_claude: object = lc.zainstaluj
    logowanie_claude: object = lc.rozpocznij
    zapisz_token: object = lc.zapisz_token
    codex_jest: object = _codex_jest
    zainstaluj_codex: object = _zainstaluj_codex
    codex_zalogowany: object = _codex_zalogowany
    logowanie_chatgpt: object = _logowanie_chatgpt
    proba: object = agent_ai_test.sprawdz_polaczenie
    spij: object = time.sleep
    limit_kodu_s: float = LIMIT_KODU_S


def _claude(praca: Praca, kon, z: Zaleznosci):
    if not z.znajdz_claude():
        z.zainstaluj_claude()
    praca.faza = "proba"
    wynik = z.proba(kon, nadpisz={"dostawca": "claude-cli"})
    if wynik.stan != "logowanie":
        return wynik
    praca.faza = "start"
    logowanie = z.logowanie_claude()
    try:
        praca.link, praca.faza = logowanie.link(), "kod"
        praca.czeka_na_kod.set()
        try:
            kod = praca.kody.get(timeout=z.limit_kodu_s)
        except queue.Empty:
            raise lc.BladLogowania("Kod nie został wklejony na czas. Kliknij „Połącz” jeszcze raz.") from None
        praca.faza = "wymiana"
        z.zapisz_token(logowanie.wymien(kod))
    finally:
        logowanie.zakoncz()
    praca.faza, praca.link = "proba", ""
    return z.proba(kon, nadpisz={"dostawca": "claude-cli"})


def _chatgpt(praca: Praca, w, z: Zaleznosci):
    if not z.codex_jest():
        z.zainstaluj_codex()
    if not z.codex_zalogowany():
        praca.faza = "chatgpt"
        z.logowanie_chatgpt(w, praca, z.spij)
    praca.faza, praca.link, praca.kod = "proba", "", ""
    return z.proba(w.kon, nadpisz={"dostawca": "chatgpt"})


def _zapisz_dostawce(kon, dostawca: str) -> None:
    plik = us.sciezki_plikow(kon)["M"]
    dane, czas = us.wczytaj(plik)
    if us.pobierz(dane, ("model", "dostawca")) != dostawca:
        uz.zapisz(plik, {("model", "dostawca"): dostawca}, czas, litera="M")


def _bieg(w, praca: Praca, z: Zaleznosci) -> None:
    kon = w.kon
    try:
        if praca.dostawca == "claude-cli":
            wynik = _claude(praca, kon, z)
        elif praca.dostawca == "chatgpt":
            wynik = _chatgpt(praca, w, z)
        else:
            praca.faza = "proba"
            wynik = z.proba(kon, nadpisz={"dostawca": "api"})
        if wynik.stan != "dziala":
            raise lc.BladLogowania(wynik.zdanie)
        _zapisz_dostawce(kon, praca.dostawca)
        ss.zapisz_polaczenie(kon, praca.dostawca, wynik.zdanie, odcisk_zapisanego(kon) if praca.dostawca == "api" else "")
        praca.opis, praca.faza = wynik.zdanie, "polaczone"
    except lc.BladLogowania as e:
        praca.opis, praca.faza = str(e), "blad"
    except Exception as e:  # noqa: BLE001 — praca w tle zawsze kończy się zdaniem dla użytkownika
        praca.opis, praca.faza = f"Połączenie nie powiodło się ({type(e).__name__}). Kliknij „Połącz” jeszcze raz.", "blad"
    finally:
        praca.link, praca.kod = "", ""


def stan(kon) -> Praca | None:
    """Bieżąca albo ostatnia praca tej instalacji (None, gdy od startu panelu nikt nie klikał „Połącz”)."""
    with _ZAMEK:
        return _PRACE.get(str(kon.katalog))


def rozpocznij(w, dostawca: str, zaleznosci: Zaleznosci | None = None, *, w_tle: bool = True) -> bool:
    """Startuje pracę „Połącz” dla drogi `dostawca`; False, gdy inna praca tej instalacji jeszcze trwa."""
    if dostawca not in DROGI:
        raise ValueError(dostawca)
    with _ZAMEK:
        obecna = _PRACE.get(str(w.kon.katalog))
        if obecna and obecna.trwa and obecna.watek is not None and obecna.watek.is_alive():
            return False
        praca = _PRACE[str(w.kon.katalog)] = Praca(dostawca)
        ss.zapisz_polaczenie(w.kon, None)  # nowa próba unieważnia poprzednią: „Dalej” czeka na jej wynik
        praca.watek = threading.Thread(target=_bieg, args=(w, praca, zaleznosci or Zaleznosci()), daemon=True)
    if w_tle:
        praca.watek.start()
    else:
        _bieg(w, praca, zaleznosci or Zaleznosci())
    return True


def podaj_kod(kon, kod: str) -> bool:
    """Przekazuje kod ze strony Claude czekającej pracy; False, gdy żadna praca na kod nie czeka."""
    praca = stan(kon)
    if not praca or praca.faza != "kod" or not kod.strip():
        return False
    praca.faza = "wymiana"
    praca.kody.put(kod)
    return True


def odcisk(klucz: str) -> str:
    """Skrót klucza API zapisywany przy udanej próbie zamiast samego klucza (pusty dla pustego klucza)."""
    klucz = klucz.strip()
    return hashlib.sha256(klucz.encode("utf-8")).hexdigest()[:24] if klucz else ""


def odcisk_zapisanego(kon) -> str:
    """Skrót klucza API wskazanego w `modele.toml` (pusty, gdy klucza brak albo nie da się go odczytać)."""
    try:
        dane, _ = us.wczytaj(us.sciezki_plikow(kon)["M"])
        return odcisk(sekret.odczytaj(us.pobierz(dane, ("model", "klucz")) or ""))
    except (us.BladPliku, sekret.BladSekretu, OSError):
        return ""


def polaczony(kon, dostawca: str) -> bool:
    """Czy ostatnia próbna odpowiedź udała się dla tej drogi i bieżących danych (klucz API zmieniony od próby: nie)."""
    p = ss.polaczenie(kon)
    if p.get("dostawca") != dostawca:
        return False
    return dostawca != "api" or bool(p.get("odcisk")) and p.get("odcisk") == odcisk_zapisanego(kon)
