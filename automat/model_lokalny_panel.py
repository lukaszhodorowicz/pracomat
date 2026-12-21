"""Karta „Model lokalny” w Ustawieniach (Agent AI) i w kreatorze (krok 3): stan na żywo oraz przyciski „Zainstaluj” i „Uruchom ponownie”.

Stan (działa, nie działa, pobieranie N%) składa `model_lokalny.stan` z odpowiedzi /health i plików instalacji; ten sam
kod daje go na pełnej stronie i we fragmencie `fragment/model-lokalny`, który panel odpytuje co kilka sekund.
„Zainstaluj” startuje `python3 -m automat.model_lokalny zainstaluj` w tle, „Uruchom ponownie” restartuje usługę.
"""

from __future__ import annotations

import time
from html import escape

from automat import model_lokalny as ml
from automat import model_lokalny_pobranie as mp
from automat import odswiez
from automat import ustawienia_fragmenty as uf
from automat import ustawienia_schemat as us

POLE = "model_lokalny"
ID = "ust-model-lokalny"
ADRES_FRAGMENTU = "fragment/model-lokalny"
CO_S = 3
POWROTY = ("ustawienia/modele", "start/3")
KROPKI = {"dziala": "", "pobieranie": " amber", "nie_dziala": " red"}
OPIS = "Odczytuje pola ogłoszeń na tym komputerze. Pobranie zajmuje ok. 3,6 GB na dysku."


def _plik_modeli(w):
    return us.sciezki_plikow(w.kon)["M"]


def stan_html(s: ml.Stan) -> str:
    """Wiersz stanu: kropka, „Model lokalny: …” i zdanie o powodzie (to samo na stronie i we fragmencie)."""
    opis = f'<span class="text-secondary">{escape(s.opis)}</span>' if s.opis else ""
    return (
        f'<span class="status-dot-sm{KROPKI[s.kod]}" aria-hidden="true"></span>'
        f'<strong data-model-lokalny="{s.kod}">{escape(s.tekst)}</strong>{opis}'
    )


def _przycisk(akcja: str, tekst: str, wylaczony: bool) -> str:
    return (
        f'<button type="submit" class="cv-btn-outline cv-btn-sm" name="{POLE}" value="{akcja}"'
        f'{" disabled" if wylaczony else ""}>{escape(tekst)}</button>'
    )


def sekcja(w, powrot: str = POWROTY[0], stan_fn=None) -> str:
    """Karta z odświeżanym stanem i przyciskami; `powrot` to ekran, na który wraca zwykły POST bez skryptu."""
    s = (stan_fn or ml.stan)(_plik_modeli(w))
    wylaczony = not w.aktywna or not s.obslugiwany
    uklad = "display:flex;align-items:center;gap:10px;flex-wrap:wrap"
    return (
        f'<section class="ust-sec" id="{ID}"><div class="cv-card ust-card">'
        f'<p class="text-secondary">{escape(OPIS)}</p>'
        f'<form method="post" action="ustawienia/modele" style="{uklad}">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<input type="hidden" name="powrot" value="{escape(powrot, quote=True)}">'
        f'<span role="status" style="{uklad};flex:1 1 260px"{odswiez.atrybuty(ADRES_FRAGMENTU, CO_S)}>{stan_html(s)}</span>'
        f'{_przycisk("zainstaluj", "Zainstaluj", wylaczony)}{_przycisk("uruchom", "Uruchom ponownie", wylaczony)}'
        "</form></div></section>"
    )


def fragment_odswiezania(w, stan_fn=None) -> dict:
    """JSON dla `fragment/model-lokalny`: bieżący wiersz stanu; odpytywanie trwa, póki karta jest na ekranie."""
    return {"html": stan_html((stan_fn or ml.stan)(_plik_modeli(w))), "dalej": True}


def obsluz(w, akcja: str, *, w_tle=None, ponownie=None, trwa=None, spij=time.sleep) -> tuple:
    """Przycisk karty: (kod, komunikat błędu); 303 = zrobione, stan pokaże odświeżona karta."""
    kat = mp.katalog(ml.platform.system())
    trwa = trwa or (lambda: ml.instalacja_trwa(kat))
    if akcja not in ("zainstaluj", "uruchom"):
        return 400, "Nieznana czynność modelu lokalnego."
    if trwa():
        return 409, "Instalacja modelu lokalnego już trwa."
    try:
        if akcja == "uruchom":
            (ponownie or ml.uruchom_ponownie)()
            return 303, ""
        (w_tle or ml.uruchom_w_tle)("zainstaluj", _plik_modeli(w))
    except (ml.BladInstalacji, OSError) as e:
        return 409, str(e) if isinstance(e, ml.BladInstalacji) else "Nie udało się uruchomić instalacji modelu lokalnego."
    for _ in range(20):  # karta po kliknięciu ma już pokazać pobieranie, a nie stan sprzed startu procesu
        if trwa():
            break
        spij(0.1)
    return 303, ""


def odpowiedz(w, pola: dict, odp, fragment: bool, **zaleznosci):
    """Odpowiedź POST `ustawienia/modele` z polem `model_lokalny` (znacznik formularza sprawdzony wyżej)."""
    kod, tresc = obsluz(w, (pola.get(POLE) or [""])[-1], **zaleznosci)
    powrot = (pola.get("powrot") or [""])[-1]
    powrot = powrot if powrot in POWROTY else POWROTY[0]
    if fragment:
        if kod != 303:
            return odp(kod, uf.komunikat(False, tresc), True)
        return odp(200, sekcja(w, powrot).replace(f'id="{ID}"', f'id="{ID}" data-podmien="{ID}"', 1), True)
    return odp(303, location=f"/{w.token}/{powrot}") if kod == 303 else odp(kod, tresc)
