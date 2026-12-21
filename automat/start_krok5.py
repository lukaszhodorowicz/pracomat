"""Krok 5 kreatora („Twoje CV”): wgranie pliku CV, stan bazy faktów nad kartą i warunek przejścia dalej.

Plik (PDF, DOCX albo profil LinkedIn w PDF) trafia formularzem `multipart/form-data` pod `/start/5/plik`; tekst wyciąga
`cv_plik` i pokazuje go w polu „Treść CV”, więc użytkownik widzi, co pójdzie do modelu. Plik nie jest zapisywany.
„Dalej” pojawia się dopiero, gdy baza faktów ma choć jeden zatwierdzony fakt.
"""

from __future__ import annotations

from html import escape

from automat import cv_plik
from automat import start_stan as ss
from automat.ikony import ikona
from automat.strona_szablon import liczebnik

TYPY = ".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
BRAK_FAKTOW = (
    "Dalej przejdziesz, gdy w bazie będzie choć jeden zatwierdzony fakt: wgraj albo wklej CV, kliknij „Wyciągnij fakty” "
    "i zatwierdź te, które się zgadzają."
)


def pole_pliku(znacznik: str, akcja: str, z_pliku: str = "") -> str:
    """Formularz wgrania pliku CV nad polem tekstu; `z_pliku` to nazwa właśnie wczytanego pliku."""
    wczytano = (
        f'<p class="meta-note m-0 kr-plik-ok" role="status">{ikona("check", 15)}<span>Wczytałem tekst z pliku '
        f"{escape(z_pliku)}. Sprawdź go niżej i kliknij „Wyciągnij fakty”.</span></p>"
        if z_pliku
        else ""
    )
    return (
        f'<form method="post" action="{escape(akcja, quote=True)}/plik" enctype="multipart/form-data" '
        'class="cv-fact-form kr-plik" data-bez-fragmentu="1">'
        f'<input type="hidden" name="znacznik" value="{escape(znacznik, quote=True)}">'
        f'<label class="field-label" for="plik-cv">{ikona("upload", 16)}<span>Wgraj plik CV</span></label>'
        '<div class="field-input-row kr-plik-wiersz">'
        f'<input type="file" class="form-control" id="plik-cv" name="plik" required accept="{TYPY}">'
        f'<button class="cv-btn-outline" type="submit">{ikona("file-text", 15)}<span>Wczytaj plik</span></button></div>'
        '<p class="meta-note m-0">PDF, DOCX albo profil LinkedIn zapisany jako PDF. Możesz też wkleić tekst niżej.</p>'
        f'{wczytano}</form><div class="card-section-divider"></div>'
    )


def stan_bazy(kon, zapisano: str = "") -> tuple[str, str | None]:
    """(komunikat o stanie bazy nad kartą, adres „Dalej” albo None, gdy baza nie ma jeszcze zatwierdzonych faktów)."""
    ile = ss.fakty_w_bazie(kon)
    if not ile:
        return (
            f'<div class="callout-box amber" role="note">{ikona("wizard-alert-circle", 18, grubosc=2.2)}'
            f"<span>{escape(BRAK_FAKTOW)}</span></div>",
            None,
        )
    teraz = f"Zapisano {int(zapisano)} {liczebnik(int(zapisano), 'fakt', 'fakty', 'faktów')}. " if zapisano.isdigit() else ""
    return (
        f'<div class="callout-box green" role="status">{ikona("wizard-check", 18, grubosc=2.4)}'
        f'<span>{teraz}W bazie masz {ile} {liczebnik(ile, "zatwierdzony fakt", "zatwierdzone fakty", "zatwierdzonych faktów")}. '
        "Możesz dodać kolejne CV albo przejść dalej.</span></div>",
        f"start/{ss.nastepny(5)}",
    )


def tekst_z_formularza(pola: dict) -> tuple[str, str]:
    """(tekst CV, nazwa pliku) z pól żądania `multipart`; kłopot z plikiem to `cv_plik.BladPliku`."""
    dane = (pola.get("plik") or [b""])[-1]
    nazwa = str((pola.get("plik.nazwa") or [""])[-1])[:120]
    if not isinstance(dane, bytes):
        raise cv_plik.BladPliku("Wybierz plik z CV (PDF albo DOCX), a potem kliknij „Wczytaj plik”.")
    return cv_plik.tekst_z_pliku(nazwa, dane), nazwa
