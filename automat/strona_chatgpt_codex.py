"""Logowanie kodem urządzenia przez Codex CLI, w katalogu używanym przez bramę."""

from __future__ import annotations

import base64
import json
import re
import subprocess
import threading
import time
from html import escape

from automat import agent_ai_test, logowanie_chatgpt, odswiez, strona_agent_ai
from automat import ustawienia_schemat as us, ustawienia_zapis as uz
from automat.konfiguracja import modele_plik
from automat.ustawienia_klucze_modele import DOMYSLNY_MODEL
from automat.ustawienia_typy import USUN

import model_codex as codex  # noqa: E402
import model_codex_proces as proces_codex  # noqa: E402

_ADRES = "ustawienia/modele#chatgpt-codex"
_LINK_BEZPIECZENSTWO = "https://chatgpt.com/#settings/Security"
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_LINK = re.compile(r"^\s*(https://(?:auth\.openai\.com|chatgpt\.com)/codex/device)\s*$", re.M)
_KOD = re.compile(r"^\s*([A-Z0-9]{3,8}-[A-Z0-9]{3,8})\s*$", re.M)
_ZAMEK = threading.Lock()
_DOSTAWCA = ("model", "dostawca")
_POPRZEDNIE = ("przed_chatgpt",)
# Panel i brama używają jednego konta Codex, wspólnego dla zakładek przeglądarki.
_katalog = None
_stan = ("", "", "")


def zapisz_modele(pliki, zmiany, czasy, dane):
    """Zapis zakładki pod tą samą blokadą co wylogowanie."""
    with _ZAMEK:
        zmiany_modeli = zmiany.get("M", {})
        dostawca = zmiany_modeli.get(_DOSTAWCA)
        if dostawca == "chatgpt":
            if not codex.gotowosc()[0]:
                raise uz.BladZapisu("Najpierw zaloguj się kontem ChatGPT")
            try:
                codex.sprawdz_logowanie(timeout=5)
            except codex.BladModelu:
                raise uz.BladZapisu("Najpierw zaloguj się kontem ChatGPT") from None
            model = dane.get("model", {})
            stary = modele_plik.migruj_dostawce(model.get("dostawca", "claude-cli"))
            if stary != "chatgpt":
                zmiany_modeli[_POPRZEDNIE] = {
                    "dostawca": stary,
                    "model": model.get("model") or DOMYSLNY_MODEL[0],
                    "klucz": model.get("klucz", ""),
                    "nadpisania": dane.get("nadpisania", {}),
                }
        elif dostawca and _POPRZEDNIE[0] in dane:
            zmiany_modeli[_POPRZEDNIE] = USUN
        uz.zapisz_wiele(pliki, zmiany, czasy)


def _przywroc_dostawce(kon):
    plik = us.sciezki_plikow(kon)["M"]
    try:
        dane, czas = us.wczytaj(plik)
    except us.BrakPliku:
        if kon["modele"]["dostawca"] == "chatgpt":
            raise
        return
    if modele_plik.migruj_dostawce(us.pobierz(dane, _DOSTAWCA)) != "chatgpt":
        return
    model = dane["model"]
    poprzednie = dane.get(_POPRZEDNIE[0], {})
    poprzednie = poprzednie if isinstance(poprzednie, dict) else {}
    dostawca = poprzednie.get("dostawca")
    if dostawca not in modele_plik.DOSTAWCY or dostawca == "chatgpt":
        dostawca = "claude-cli"
    klucz = model.get("klucz") or poprzednie.get("klucz", "")
    if (dostawca == "api" and not klucz) or (dostawca == "openai" and not model.get("klucz_openai")):
        dostawca = "claude-cli"

    def model_claude(nazwa, domyslny):
        return nazwa if isinstance(nazwa, str) and nazwa.startswith("claude-") else domyslny

    zmiany = {
        _DOSTAWCA: dostawca,
        ("model", "model"): poprzednie.get("model") or model_claude(model.get("model"), DOMYSLNY_MODEL[0]),
        _POPRZEDNIE: USUN,
    }
    if dostawca == "api" and not model.get("klucz"):
        zmiany[("model", "klucz")] = klucz
    obecne = dane.get("nadpisania", {})
    stare = poprzednie.get("nadpisania", {})
    for etap in modele_plik.ETAPY:
        if etap in obecne or etap in stare:
            zmiany[("nadpisania", etap)] = (
                stare.get(etap, "") if poprzednie else model_claude(obecne.get(etap), "")
            )
    uz.zapisz(plik, zmiany, czas, litera="M")


def _ustaw(katalog, faza, link="", kod=""):
    global _katalog, _stan
    _katalog, _stan = katalog, (faza, link, kod)


def _wyjscie(surowe):
    return _ANSI.sub("", (surowe or b"").decode("utf-8", errors="replace"))


def _blad_logowania(tekst):
    tekst = tekst.lower()
    if any(fragment in tekst for fragment in (
        "device code login is not enabled", "device code request failed with status 403",
        "device code request failed with status 404", "device code authorization is disabled",
    )):
        return "odmowa"
    if "timed out" in tekst or "expired" in tekst:
        return "wygaslo"
    return "przerwano"


def _loguj(katalog, program, env):
    faza = "przerwano"
    try:
        katalog.mkdir(mode=0o700, parents=True, exist_ok=True)
        with proces_codex.uruchom(
            [program, "login", "--device-auth"], env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        ) as proces:
            termin = time.monotonic() + 45
            pokazano_kod = False
            while True:
                try:
                    wyjscie, _ = proces.communicate(timeout=1)
                except subprocess.TimeoutExpired as e:
                    tekst = _wyjscie(e.output)
                    link = _LINK.search(tekst)
                    kod = _KOD.search(tekst, link.end()) if link else None
                    if kod and not pokazano_kod:
                        with _ZAMEK:
                            _ustaw(katalog, "trwa", link[1], kod[1])
                        pokazano_kod = True
                        termin = time.monotonic() + 16 * 60  # Codex czeka 15 min na wpisanie kodu.
                    if time.monotonic() < termin:
                        continue
                    faza = "wygaslo" if pokazano_kod else "przerwano"
                    break
                faza = (
                    "" if proces.returncode == 0 and (katalog / "auth.json").is_file()
                    else _blad_logowania(_wyjscie(wyjscie))
                )
                break
    except OSError:
        pass
    finally:
        with _ZAMEK:
            _ustaw(katalog, faza)


def _email(katalog):
    # Wyłącznie etykieta konta zapisanego przez Codex. Decyzję o autoryzacji podejmuje Codex.
    try:
        dane = json.loads((katalog / "auth.json").read_text(encoding="utf-8"))
        ladunek = dane["tokens"]["id_token"].split(".")[1]
        email = json.loads(base64.urlsafe_b64decode(ladunek + "=" * (-len(ladunek) % 4)))["email"]
        return email if isinstance(email, str) else ""
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        return ""


def formularz(w):
    return (
        '<form id="ust-chatgpt-logowanie" method="post" action="ustawienia/modele" data-bez-fragmentu="1">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}"></form>'
    )


def _przycisk(w, akcja, etykieta, klasa):
    wyl = "" if w.aktywna else " disabled"
    btn_kl = "cv-btn-primary" if klasa == "btn-primary" else "cv-btn-outline"
    return (
        f'<button type="submit" form="ust-chatgpt-logowanie" name="chatgpt_codex" value="{akcja}" class="{btn_kl}"{wyl}>'
        f'{etykieta}</button>'
    )


def stan_logowania() -> tuple:
    """(faza, link, kod) logowania kodem urządzenia dla bieżącego katalogu konta; kreator pokazuje je w kroku 3."""
    with _ZAMEK:
        return _stan if codex.katalog_logowania() == _katalog else ("", "", "")


def fragment_odswiezania(w):
    katalog = codex.katalog_logowania()
    with _ZAMEK:
        faza, link, kod = _stan if katalog == _katalog else ("", "", "")
    trwa = faza == "trwa"
    gotowosc = None
    if trwa:
        if kod:
            tresc = (
                '<p class="m-0">Otwórz stronę OpenAI, zaloguj się i wpisz poniższy kod, '
                'aby dokończyć logowanie rozpoczęte w tym panelu.</p>'
                f'<p class="m-0"><code class="fs-1 fw-bold user-select-all">{escape(kod)}</code></p>'
                f'<div><a href="{escape(link, quote=True)}" target="_blank" rel="noopener noreferrer" '
                'class="btn btn-primary">Otwórz stronę logowania OpenAI</a></div>'
            )
        else:
            tresc = '<p class="m-0" role="status">Pobieram kod logowania…</p>'
    else:
        gotowy, opis = codex.gotowosc()
        if gotowy and logowanie_chatgpt.wylogowany("chatgpt"):
            gotowy, opis = False, logowanie_chatgpt.BLOKADA
        gotowosc = {"gotowy": gotowy, "html": strona_agent_ai.znaczek_gotowosci(gotowy, "Gotowy" if gotowy else "Niepołączony", opis)}
        tresc = ""
        if faza == "wylogowano":
            dostawca = logowanie_chatgpt.dostawca_na_biezaco(w.kon)
            if dostawca != "chatgpt":
                nazwa = agent_ai_test.nazwa_dostawcy(dostawca)
                tresc = (
                    '<p class="alert alert-success m-0" role="status">'
                    f'Wylogowano. Automat pracuje teraz na: {escape(nazwa)}</p>'
                )
        elif faza:
            bledy = {
                "wygaslo": "Kod logowania wygasł.",
                "przerwano": "Logowanie przerwano lub połączenie z OpenAI się nie powiodło.",
                "odmowa": "OpenAI odrzuciło logowanie kodem. Włącz logowanie kodem urządzenia w "
                f'<a href="{_LINK_BEZPIECZENSTWO}" target="_blank" rel="noopener noreferrer">'
                "ChatGPT → Ustawienia → Bezpieczeństwo</a> lub poproś administratora obszaru roboczego o włączenie tej opcji.",
                "brak": opis,
                "wylogowanie": "Wylogowanie nie powiodło się. Spróbuj ponownie.",
                "zapis": "Wylogowano. Nie udało się przełączyć dostawcy. Wybierz innego dostawcę w Ustawieniach → Modele.",
            }
            tresc = f'<p class="alert alert-danger m-0" role="alert">{bledy[faza]}</p>'
        if gotowy:
            email = escape(_email(katalog) or "konto ChatGPT")
            tresc += f'<p class="m-0" role="status"><strong>Zalogowano: {email}</strong></p>'
            tresc += _przycisk(w, "wyloguj", "Wyloguj", "")
        if not gotowy:
            ponow_logowanie = faza in ("wygaslo", "przerwano", "odmowa", "brak")
            etykieta = "Spróbuj jeszcze raz" if ponow_logowanie else "Zaloguj się kontem ChatGPT"
            tresc += _przycisk(w, "zaloguj", etykieta, "btn-primary")
    return {
        "html": f'<div class="ust-card-stack">{tresc}</div>',
        "dalej": trwa,
        "gotowosc_codex": gotowosc,
    }


def sekcja(w):
    fragment = fragment_odswiezania(w)
    atrybuty = odswiez.atrybuty("fragment/chatgpt-codex", 2) if fragment["dalej"] else ""
    return f'<section class="ust-sec" id="chatgpt-codex"{atrybuty}>{fragment["html"]}</section>'


def obsluz(w, akcja):
    if akcja not in ("zaloguj", "wyloguj"):
        return ""
    katalog = codex.katalog_logowania()
    with _ZAMEK:
        if _stan[0] != "trwa":
            faza = "brak"
            try:
                program = codex.sciezka_codex()
            except codex.BladModelu:
                _ustaw(katalog, faza)
            else:
                env = codex.srodowisko()
                if akcja == "zaloguj":
                    if not logowanie_chatgpt.wylogowany("chatgpt"):
                        return f"/{w.token}/{_ADRES}"
                    _ustaw(katalog, "trwa")
                    threading.Thread(target=_loguj, args=(katalog, program, env), daemon=True).start()
                else:
                    faza = "wylogowanie"
                    try:
                        wynik = proces_codex.wykonaj(
                            [program, "logout"], env=env, stdin=subprocess.DEVNULL,
                            timeout=10,
                        )
                        if wynik.returncode == 0:
                            try:
                                _przywroc_dostawce(w.kon)
                            except (us.BladPliku, uz.BladZapisu):
                                faza = "zapis"
                            else:
                                faza = "wylogowano"
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                    _ustaw(katalog, faza)
    return f"/{w.token}/{_ADRES}"
