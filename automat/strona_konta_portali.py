"""Sekcja „Konta portali” na ekranie Ustawienia → Przeglądarka i konta w stylu Tabler 1.4.0 + Tabler Icons 3.34.0.

Panel nie zna przeglądarki: czyta `wysylka-mac.toml` (to samo miejsce co formularz tej zakładki: `CV_MATCH_MAC_CONFIG`
albo plik obok automat.toml), stan z `sesje.json` w `sciezki.stan` wysyłki, a logowanie
uruchamia jako osobny proces w tle (`sesje_portali.uruchom_w_tle`). „Gotowe” tworzy znacznik, na który czeka `--start`.
Brak pliku wysyłki, błąd w nim albo przeglądarka inna niż Chrome to jedno zdanie zamiast przycisków.
"""

from __future__ import annotations

import datetime
from html import escape
from pathlib import Path

from automat import chrome_logowanie as cl
from automat import rama
from automat import sesje_portali as sesje
from automat import ustawienia_schemat as us
from automat.ikony import ikona
from automat.konfiguracja import BladKonfiguracji
from automat.konfiguracja_mac import wczytaj as wczytaj_wysylke
from automat.ustawienia_klucze_szukanie import NAZWY_PORTALI

OPIS = "Zalogowanie do portalu pracy raz, w oknie Chrome na tym komputerze; potem wysyłka korzysta z zapisanej sesji."
JAK_WLACZYC = "Logowanie do portali będzie dostępne po skonfigurowaniu wysyłki z Chrome na tym komputerze."
BLAD_USTAWIEN = (
    "Logowanie do portali wymaga poprawnych ustawień wysyłki. Sprawdź ustawienia poniżej."
)
AKCJE = {
    "zaloguj": "start",
    "sprawdz": "sprawdz",
}  # przycisk → tryb polecenia logowania


def sciezka_wysylki(kon) -> Path:
    """Plik wysylka-mac.toml tą samą drogą co formularz tej zakładki: `CV_MATCH_MAC_CONFIG` albo plik obok automat.toml."""
    return us.sciezki_plikow(kon)["W"]


def wczytaj(kon) -> tuple:
    """Zwraca ustawienia wysyłki oraz ewentualny komunikat blokujący logowanie z panelu."""
    plik = sciezka_wysylki(kon)
    if not plik.is_file():
        return None, JAK_WLACZYC
    try:
        mac = wczytaj_wysylke(str(plik))
    except (BladKonfiguracji, OSError, ValueError):
        # Treść błędu zawiera nazwy plików i kluczy, a tych ekran ustawień nie pokazuje: zdanie ogólne, szczegół da polecenie z README.
        return None, BLAD_USTAWIEN
    if mac.dane["przegladarka"]["rodzaj"] != "chrome":
        return (
            mac,
            "Logowanie z panelu działa tylko z Chrome. Wybierz poniżej Chrome jako przeglądarkę do wysyłki.",
        )
    return mac, ""


def _czas(iso: str) -> str:
    try:
        t = datetime.datetime.fromisoformat(iso).astimezone()
        return f"{t.day}.{t.month}.{t.year} {t.strftime('%H:%M')}"
    except (ValueError, TypeError):
        return ""


def krotki_blad(surowy: str) -> str:
    """Zamienia techniczny błąd przeglądarki na krótkie zdanie po polsku (bez nazw wyjątków i zrzutów logu)."""
    t = " ".join(str(surowy or "").split())
    if not t:
        return ""
    low = t.lower()
    if "chrome nie wystartował" in low:
        return "Przeglądarka nie uruchomiła się na czas."
    if "profil zajęty" in low:
        return "Profil przeglądarki jest zajęty przez inne okno Chrome."
    if "no-sandbox" in low or "bez_piaskownicy" in low:
        return "Chrome nie może wystartować bez wyłączenia piaskownicy."
    if "za mało pamięci" in low or "za mało wolnej pamięci" in low:
        return "Za mało wolnej pamięci, żeby uruchomić przeglądarkę."
    if "no such file" in low or "nie znaleziono" in low:
        return "Nie znaleziono programu Chrome pod wskazaną ścieżką."
    if "chrome zakończył się" in low:
        return "Przeglądarka zamknęła się przed sprawdzeniem."
    if low == "brak sieci":
        return "Brak połączenia z siecią."
    return "Spróbuj ponownie."


def opis_stanu(wpis: dict) -> str:
    """Stan zwykłymi słowami."""
    if wpis.get("sprawdzanie"):
        return "Sprawdzam logowanie…"
    stan, powod, czas = (
        wpis.get("stan"),
        (wpis.get("powod") or "").split(": uruchom ")[0],
        _czas(wpis.get("czas", "")),
    )
    if stan == sesje.ZALOGOWANE:
        return f"Zalogowane, sprawdzone {czas}" if czas else "Zalogowane"
    if stan == sesje.NIEZALOGOWANE:
        return f"Niezalogowane: {powod}" if powod else "Niezalogowane"
    if stan == sesje.LOGOWANIE_TRWA:
        return "Trwa logowanie: zaloguj się w oknie Chrome, potem kliknij Gotowe"
    if stan == sesje.NIE_DOKONCZONO:
        return (
            f"Nie dokończono logowania: {powod}"
            if powod
            else "Nie dokończono logowania"
        )
    return "Nie sprawdzono"


def _kropka(stan: str | None, sprawdzanie: bool = False) -> str:
    if sprawdzanie or stan == sesje.LOGOWANIE_TRWA:
        return '<span class="status-dot status-dot-animated status-yellow ust-konto-dot-trwa" aria-hidden="true"></span>'
    if stan == sesje.ZALOGOWANE:
        return '<span class="ust-konto-dot ust-konto-dot-ok" aria-hidden="true"></span>'
    if stan in (sesje.NIEZALOGOWANE, sesje.NIE_DOKONCZONO):
        return '<span class="ust-konto-dot ust-konto-dot-nie" aria-hidden="true"></span>'
    return '<span class="ust-konto-dot ust-konto-dot-brak" aria-hidden="true"></span>'


def _przycisk(w, system: str, akcja: str, tekst: str, klasa: str, ik: str, zaczynam: str = "") -> str:
    atryb = f' data-zaczynam="{escape(zaczynam, quote=True)}"' if zaczynam else ""
    kl = "cv-btn-primary cv-btn-sm" if klasa == "btn-primary" else "cv-btn-outline cv-btn-sm"
    return (
        '<form method="post" action="ustawienia/konta">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<input type="hidden" name="system" value="{escape(system, quote=True)}">'
        f'<button class="{kl}" type="submit" name="portal" value="{akcja}"{atryb}>'
        f"{ikona(ik, 15)}{escape(tekst)}</button></form>"
    )


def _karta(w, system: str, wpis: dict) -> str:
    stan = wpis.get("stan")
    trwa = stan == sesje.LOGOWANIE_TRWA
    sprawdzanie = bool(wpis.get("sprawdzanie"))
    zalogowany = stan == sesje.ZALOGOWANE
    if trwa:
        przyciski = _przycisk(w, system, "gotowe", "Gotowe", "btn-primary", "check")
    elif sprawdzanie:
        przyciski = (
            '<button class="btn" type="button" disabled aria-busy="true">'
            '<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span> Sprawdzam…</button>'
        )
    else:
        przyciski = (
            _przycisk(w, system, "zaloguj", "Zaloguj się", "" if zalogowany else "btn-primary", "user")
            + _przycisk(w, system, "sprawdz", "Sprawdź logowanie", "", "refresh", zaczynam="Sprawdzam…")
        )
    blad_txt = krotki_blad(wpis.get("blad") or "")
    blad = (
        f'<span class="ust-blad ust-konto-blad">Nie udało się sprawdzić: {escape(blad_txt)}</span>'
        if blad_txt and not sprawdzanie
        else ""
    )
    return (
        f'<div class="card ust-card ust-konto-card" data-portal="{escape(system, quote=True)}">'
        '<div class="card-body ust-konto-body">'
        f"{_kropka(stan, sprawdzanie)}"
        '<div class="ust-konto-info">'
        f'<span class="ust-konto-nazwa">{escape(NAZWY_PORTALI.get(system, system))}</span>'
        f'<span class="text-secondary ust-konto-stan">{escape(opis_stanu(wpis))}</span>'
        f"{blad}</div>"
        f'<div class="ust-konto-akcje">{przyciski}</div>'
        "</div></div>"
    )


def _stany_kont(mac):
    nazwy = sorted(n for n, s in mac.systemy.items() if s.adres_logowania)
    kat, limit = Path(mac["sciezki.stan"]).expanduser(), cl.limit_logowania(mac)
    stany = sesje.wczytaj(kat)
    return [(n, sesje.aktualny(stany.get(n), limit)) for n in nazwy]


def liczba_polaczonych(kon) -> int:
    mac, komunikat = wczytaj(kon)
    if komunikat:
        return 0
    return sum(wpis.get("stan") == sesje.ZALOGOWANE for _, wpis in _stany_kont(mac))


def _wnetrze_sekcji(w, ustawienia=None) -> tuple[str, bool]:
    """(wnętrze sekcji „Konta portali”, czy trwa logowanie lub sprawdzanie)."""
    mac, komunikat = wczytaj(w.kon) if ustawienia is None else ustawienia
    aktualne = [] if komunikat else _stany_kont(mac)
    if not aktualne:
        komunikat = komunikat or "Żaden serwis nie ma skonfigurowanego adresu logowania."
        tip = rama.atrybuty_podpowiedzi(OPIS, kotwica=".ust-sec-h2")
        return (
            f'<h2 class="ust-sec-h2"{tip}>{ikona("user", 20)}<span>Konta portali</span>{rama.ikona_podpowiedzi()}</h2>'
            f'<div class="cv-card ust-card ust-pusto"><p class="m-0">{escape(komunikat)}</p></div>',
            False,
        )
    trwa_cos = any(wp.get("sprawdzanie") or wp.get("stan") == sesje.LOGOWANIE_TRWA for _, wp in aktualne)
    karty = "".join(_karta(w, n, wp) for n, wp in aktualne)
    tip = rama.atrybuty_podpowiedzi(OPIS, kotwica=".ust-sec-h2")
    return (
        f'<h2 class="ust-sec-h2"{tip}>{ikona("user", 20)}<span>Konta portali</span> '
        f'<span class="static-badge gray tabular">{len(aktualne)}</span>{rama.ikona_podpowiedzi()}</h2>'
        f'<div class="ust-grid-konta account-list">{karty}</div>',
        trwa_cos,
    )


def sekcja(w, ustawienia=None) -> str:
    """Sekcja „Konta portali” (karta na portal z kropką stanu) albo komunikat, jak ją włączyć."""
    wnetrze, trwa_cos = _wnetrze_sekcji(w, ustawienia)
    odswiez = ' data-odswiez="fragment/konta-portali" data-co="2"' if trwa_cos else ""
    return f'<section class="ust-sec" id="ust-konta-portali"{odswiez}>{wnetrze}</section>'


def fragment_odswiezania(w) -> dict:
    """JSON dla `/fragment/konta-portali`: odświeża sekcję na żywo podczas sprawdzania lub logowania."""
    wnetrze, trwa_cos = _wnetrze_sekcji(w)
    return {"html": wnetrze, "dalej": trwa_cos}


def obsluz(w, pola: dict) -> tuple:
    """POST przycisku (pola `portal` i `system`, znacznik formularza sprawdzony wyżej): (kod, treść); 303 = wróć na Ustawienia."""
    mac, komunikat = wczytaj(w.kon)
    if komunikat:
        return 409, komunikat
    akcja, system = (pola.get("portal") or [""])[-1], (pola.get("system") or [""])[-1]
    if akcja not in (*AKCJE, "gotowe") or not getattr(
        mac.systemy.get(system), "adres_logowania", ""
    ):
        return 400, "nieznana akcja albo system bez adresu logowania"
    kat = Path(mac["sciezki.stan"]).expanduser()
    wpis = sesje.aktualny(sesje.wczytaj(kat).get(system), cl.limit_logowania(mac))
    trwa = wpis.get("stan") == sesje.LOGOWANIE_TRWA
    sprawdzanie_rozpoczete = False
    try:
        if akcja == "gotowe":
            if not trwa:
                return (
                    409,
                    "to logowanie już się skończyło albo nie ruszyło: kliknij „Zaloguj się”",
                )
            sesje.znacznik(kat, system).touch()
        elif not trwa and not wpis.get("sprawdzanie"):
            if akcja == "sprawdz":
                sesje.zapisz_sprawdzanie(kat, system)
                sprawdzanie_rozpoczete = True
            sesje.uruchom_w_tle(
                mac["sciezki.repo"], sciezka_wysylki(w.kon), system, AKCJE[akcja], kat
            )
    except OSError:
        if akcja == "sprawdz":
            if sprawdzanie_rozpoczete:
                try:
                    sesje.zapisz_blad(kat, system, "Nie udało się uruchomić przeglądarki.")
                except OSError:
                    pass
            return 500, "Nie udało się rozpocząć sprawdzania logowania."
        return 500, "Nie udało się uruchomić logowania."
    return 303, ""
