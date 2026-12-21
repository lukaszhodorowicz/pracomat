"""Krok powitalny kreatora (`/start/0`): lista sprawdzeń instalacji z przyciskiem „Napraw” i jednym zdaniem przy każdym.

Sprawdzenia: panel (pliki ustawień i magazyn ofert), model lokalny (odczyt pól ogłoszeń, `model_lokalny`) i Chrome do
składania PDF (ta sama lista miejsc co `bin/zrob-pdf.py`). Dalej przepuszcza dopiero komplet zielonych pozycji; lista
odświeża się sama fragmentem `fragment/start/0`, więc pobieranie modelu widać bez przeładowania strony.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from html import escape
from pathlib import Path

from automat import odswiez, start_naprawa
from automat import model_lokalny as ml
from automat import model_lokalny_panel as mlp
from automat import start_stan as ss
from automat import ustawienia_schemat as us
from automat.ikony import ikona

REPO = Path(__file__).resolve().parents[1]
ADRES_FRAGMENTU = "fragment/start/0"
CO_S = 3
ADRES_CHROME = "https://www.google.com/chrome/"
PLIKI_PANELU = ("A", "C", "O", "M")
TYTUL = "Sprawdźmy, czy wszystko jest na miejscu"
OPIS = "Zanim zaczniemy, sprawdzam trzy rzeczy potrzebne do pracy. Każdą czerwoną naprawisz jednym przyciskiem."
_chrome_watek: threading.Thread | None = None


@dataclass(frozen=True)
class Sprawdzenie:
    """Jedna pozycja listy: `stan` to ok, trwa albo brak; `napraw` to etykieta przycisku (pusta = bez przycisku)."""

    id: str
    nazwa: str
    stan: str
    zdanie: str
    napraw: str = ""
    adres: str = ""  # „Napraw” jako odnośnik (gdy naprawy nie da się zrobić z panelu)


def kandydaci_chrome() -> list:
    """Miejsca, w których `bin/zrob-pdf.py` szuka przeglądarki do PDF (jedno źródło prawdy)."""
    spec = importlib.util.spec_from_file_location("zrob_pdf", REPO / "bin" / "zrob-pdf.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return list(modul.CHROME_KANDYDACI)


def znajdz_chrome(kandydaci=None) -> str:
    return next((k for k in (kandydaci or kandydaci_chrome()) if Path(k).exists()), "")


def _panel(kon) -> Sprawdzenie:
    pliki = us.sciezki_plikow(kon)
    for litera in PLIKI_PANELU:
        try:
            us.wczytaj(pliki[litera])
        except us.BladPliku as e:
            return Sprawdzenie("panel", "Panel", "brak", f"Brakuje pliku ustawień albo ma błąd: {e}.", "Napraw")
    magazyn = Path(str((kon.dane.get("sqlite") or {}).get("plik") or "")).expanduser()
    if kon.dane.get("magazyn") == "sqlite" and not magazyn.is_file():
        return Sprawdzenie("panel", "Panel", "brak", "Brakuje magazynu ofert na tym komputerze.", "Napraw")
    return Sprawdzenie("panel", "Panel", "ok", "Panel działa, a ustawienia i magazyn ofert są na miejscu.")


def _model(w, stan_fn=None) -> Sprawdzenie:
    s = (stan_fn or ml.stan)(us.sciezki_plikow(w.kon)["M"])
    if s.kod == "dziala":
        return Sprawdzenie("model", "Model lokalny", "ok", "Model lokalny działa i odczyta pola ogłoszeń na tym komputerze.")
    if not s.obslugiwany:
        return Sprawdzenie("model", "Model lokalny", "brak", s.opis or "Na tym systemie nie instaluję modelu lokalnego.")
    if s.kod == "pobieranie" or s.trwa:
        zdanie = f"Pobieram model lokalny: {s.procent}%." if s.kod == "pobieranie" else (s.opis or "Model lokalny się uruchamia.")
        return Sprawdzenie("model", "Model lokalny", "trwa", zdanie)
    if s.usluga:
        return Sprawdzenie("model", "Model lokalny", "brak", s.opis or "Model lokalny nie odpowiada.", "Uruchom ponownie")
    return Sprawdzenie(
        "model", "Model lokalny", "brak", f"{s.opis or 'Nie jest zainstalowany.'} Pobranie zajmuje ok. 3,6 GB.", "Zainstaluj"
    )


def _chrome(znajdz=znajdz_chrome, ktory=shutil.which, platforma: str | None = None) -> Sprawdzenie:
    if znajdz():
        return Sprawdzenie("chrome", "Chrome do PDF", "ok", "Chrome jest na tym komputerze i złoży CV w PDF.")
    if _chrome_watek is not None and _chrome_watek.is_alive():
        return Sprawdzenie("chrome", "Chrome do PDF", "trwa", "Instaluję Chrome. Trwa to zwykle minutę.")
    if (platforma or sys.platform) == "darwin" and ktory("brew"):
        return Sprawdzenie("chrome", "Chrome do PDF", "brak", "Bez Chrome nie złożę CV w PDF. Zainstaluję go sam.", "Zainstaluj")
    return Sprawdzenie(
        "chrome", "Chrome do PDF", "brak",
        "Bez Chrome nie złożę CV w PDF. Pobierz go, zainstaluj i wróć tutaj: lista odświeży się sama.",
        "Pobierz Chrome", ADRES_CHROME,
    )


def sprawdzenia(w, *, stan_modelu=None, chrome=None) -> list:
    """Bieżąca lista sprawdzeń (panel, model lokalny, Chrome)."""
    return [_panel(w.kon), _model(w, stan_modelu), (chrome or _chrome)()]


def wszystko_zielone(lista) -> bool:
    return all(s.stan == "ok" for s in lista)


def napraw(w, co: str, *, popen=subprocess.Popen, model=None) -> str:
    """Naprawa pozycji `co`; zwraca komunikat błędu albo pusty napis, gdy naprawa ruszyła lub się udała."""
    global _chrome_watek
    if co == "panel":
        try:
            if blad := start_naprawa.napraw(w.kon):  # uszkodzone pliki odkłada jako kopię, brakujące zakłada
                return blad
        except Exception as e:  # noqa: BLE001 — przyczyna trafia na ekran zdaniem
            return f"Nie udało się naprawić plików panelu ({type(e).__name__})."
        po = _panel(w.kon)
        return "" if po.stan == "ok" else po.zdanie
    if co == "model":
        s = ml.stan(us.sciezki_plikow(w.kon)["M"])
        kod, tresc = (model or mlp.obsluz)(w, "uruchom" if s.usluga and not s.trwa else "zainstaluj")
        return "" if kod == 303 else tresc
    if co == "chrome":
        if not shutil.which("brew"):
            return "Chrome trzeba pobrać ze strony Google: kliknij „Pobierz Chrome”."
        if _chrome_watek is None or not _chrome_watek.is_alive():
            proces = popen(["brew", "install", "--cask", "google-chrome"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            _chrome_watek = threading.Thread(target=proces.wait, daemon=True)
            _chrome_watek.start()
        return ""
    return "Nieznane sprawdzenie."


def _pozycja(w, s: Sprawdzenie) -> str:
    kropka = {"ok": "", "trwa": " amber", "brak": " red"}[s.stan]
    slowo = {"ok": "gotowe", "trwa": "w toku", "brak": "do naprawy"}[s.stan]
    przycisk = ""
    if s.napraw and s.adres:
        przycisk = (
            f'<a class="cv-btn-outline cv-btn-sm" href="{escape(s.adres, quote=True)}" target="_blank" rel="noopener noreferrer">'
            f'{ikona("external-link", 15)}<span>{escape(s.napraw)}</span></a>'
        )
    elif s.napraw:
        wyl = "" if w.aktywna else " disabled"
        przycisk = (
            f'<button type="submit" class="cv-btn-outline cv-btn-sm" name="napraw" value="{escape(s.id, quote=True)}"{wyl}>'
            f"{escape(s.napraw)}</button>"
        )
    return (
        f'<li class="kr-lista-wiersz" data-sprawdzenie="{s.id}" data-stan="{s.stan}">'
        f'<span class="status-dot-sm{kropka}" aria-hidden="true"></span>'
        f'<span class="kr-lista-tekst"><strong>{escape(s.nazwa)}: {slowo}</strong>'
        f'<span class="meta-note">{escape(s.zdanie)}</span></span>{przycisk}</li>'
    )


def wnetrze(w, lista=None) -> tuple[str, bool]:
    """(HTML listy z przyciskiem „Zaczynamy”, czy komplet jest zielony)."""
    lista = sprawdzenia(w) if lista is None else lista
    zielone = wszystko_zielone(lista)
    wyl = "" if zielone and w.aktywna else ' disabled aria-disabled="true"'
    podpis = "Wszystko gotowe." if zielone else "Dalej przejdziesz, gdy wszystkie pozycje będą zielone."
    return (
        f'<ul class="kr-lista">{"".join(_pozycja(w, s) for s in lista)}</ul>'
        '<div class="kr-lista-dalej">'
        f'<span class="meta-note">{podpis}</span>'
        f'<button class="cv-btn-primary kr-btn-dalej" type="submit" name="dalej" value="1"{wyl}>'
        f'<span>Zaczynamy</span>{ikona("wizard-arrow-right", 15, grubosc=2.5)}</button></div>',
        zielone,
    )


def fragment(w) -> dict:
    html, zielone = wnetrze(w)
    return {"html": html, "dalej": not zielone}


def karta(w, lista=None) -> str:
    """Formularz kroku powitalnego z listą odświeżaną na żywo."""
    html, zielone = wnetrze(w, lista)
    odsw = "" if zielone else odswiez.atrybuty(ADRES_FRAGMENTU, CO_S)
    return (
        '<form method="post" action="start/0" class="kr-form" novalidate>'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<div class="cv-card"><div id="kr-powitanie"{odsw}>{html}</div></div></form>'
    )


def zalicz(w, lista=None) -> bool:
    """Zalicza powitanie, gdy komplet sprawdzeń jest zielony; inaczej nic nie zapisuje."""
    if not wszystko_zielone(sprawdzenia(w) if lista is None else lista):
        return False
    ss.oznacz(w.kon, ss.POWITANIE)
    return True
