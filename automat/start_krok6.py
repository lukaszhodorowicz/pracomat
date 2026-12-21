"""Krok 6 kreatora („Samodzielność i rytm”): karta „Włącz szukanie co godzinę”, która sama rejestruje usługę w systemie.

Na Macu i Linuksie przycisk zapisuje rytm „co godzinę” w ustawieniach i rejestruje usługę (`start_usluga`), bez plików
do pobrania i poleceń w terminalu. Na Windowsie zostają pliki do pobrania (`start_widok.karta_harmonogramu_systemu`).
Poziom samodzielności i dzienny limit CV są w tym samym formularzu co dotąd.
"""

from __future__ import annotations

from html import escape

from automat import start_harmonogram as harm
from automat import start_podpowiedzi as sp
from automat import start_usluga as usluga
from automat import start_widok as sw
from automat import start_zapis as sz
from automat import ustawienia_kontrolki as ctl
from automat import ustawienia_schemat as us
from automat.ikony import ikona

POLE = "usluga"
OPIS = (
    f"Usługa systemu budzi cv-match co {harm.BUDZENIE_MIN} minut, a program sam pilnuje rytmu ustawionego wyżej. "
    "Działa, gdy komputer jest włączony. Wyłączysz ją tym samym przyciskiem."
)


def karta(w, blad: str = "", *, wlaczona=None, system: str | None = None) -> str:
    """Karta usługi harmonogramu: stan i przycisk „Włącz szukanie co godzinę” albo „Wyłącz”."""
    system = system or harm.wykryty_system()
    if system not in usluga.SYSTEMY:
        return sw.karta_harmonogramu_systemu()
    jest = usluga.wlaczona(system) if wlaczona is None else wlaczona
    wyl = "" if w.aktywna else " disabled"
    if jest:
        stan = '<span class="status-dot-sm" aria-hidden="true"></span><strong>Szukanie co godzinę jest włączone</strong>'
        przycisk = (
            f'<button type="submit" class="cv-btn-outline cv-btn-sm" name="{POLE}" value="wylacz" formnovalidate{wyl}>'
            "Wyłącz</button>"
        )
    else:
        stan = '<span class="status-dot-sm red" aria-hidden="true"></span><strong>Szukanie samo jeszcze nie rusza</strong>'
        przycisk = (
            f'<button type="submit" class="cv-btn-primary kr-btn-usluga" name="{POLE}" value="wlacz" formnovalidate{wyl}>'
            f'{ikona("calendar-time", 16)}<span>Włącz szukanie co godzinę</span></button>'
        )
    blad_html = f'<p class="blad ust-blad" role="alert">{escape(blad)}</p>' if blad else ""
    return (
        '<section class="cv-card kr-harm" id="kr-usluga">'
        f'<h2 class="section-h2">{ikona("calendar-time", 18)}<span>Szukanie w tle</span></h2>'
        f'<div class="kr-lista-wiersz"><span class="kr-lista-tekst kr-usluga-stan" role="status">{stan}</span>{przycisk}</div>'
        f'<p class="meta-note m-0">{escape(OPIS)} Wykryty system: {escape(harm.NAZWY_UKLADOW[system])}.</p>'
        f"{blad_html}</section>"
    )


def obsluz(kon, akcja: str) -> str:
    """Włącza albo wyłącza usługę; zwraca zdanie o błędzie albo pusty napis."""
    try:
        if akcja == "wlacz":
            usluga.zarejestruj(kon)
        elif akcja == "wylacz":
            usluga.wylacz()
        else:
            return "Nieznana czynność usługi."
    except usluga.BladUslugi as e:
        return str(e)
    return ""


def render(w, wprowadzone, bledy: dict) -> str:
    """Pola kroku 6: poziom samodzielności, dzienny limit CV, rytm szukania i karta usługi w tle."""
    dane, _, _ = sz.wczytaj(w.kon, "A")
    dane_a = dane.get("A", {})
    mapa = {k.nazwa: k for k in sz.klucze(6)}
    k_poz, k_lim = mapa["poziom"], mapa["limit_cv_dziennie"]
    poziom = (
        '<div class="field"><span class="field-label">Poziom samodzielności na start</span>'
        + sp.kafle_poziomu_z_tooltipem(
            ctl.poziom_kafle(k_poz, us.obecna(k_poz, dane_a), wprowadzone, bledy.get(k_poz.nazwa, ""))
        )
        + "</div>"
    )
    limit = sp.stepper_z_tooltipem(
        ctl.stepper_liczba(
            k_lim, us.obecna(k_lim, dane_a), wprowadzone, bledy.get(k_lim.nazwa, ""),
            karta=True, etykieta="Dzienny limit nowych CV",
        )
    )
    rytm = sp.harmonogram_z_tooltipem(ctl.harmonogram_karta(mapa, dane_a, wprowadzone, bledy))
    karta_glowna = (
        f'<div class="cv-card">{poziom}<div class="card-section-divider"></div>'
        f'{limit}<div class="card-section-divider"></div>{rytm}</div>'
    )
    return karta_glowna + karta(w, bledy.get(POLE, ""))
