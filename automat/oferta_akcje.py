"""Karta „Decyzja i wysyłka” na ekranie Teczka oferty: główny przycisk, siatka akcji drugorzędnych i strefa odrzucenia.

Wszystkie opisy działania przycisków trafiają do `data-tooltip` (bez widocznych podpisów `<small>` pod opcjami).
Odrzucenie otwiera modal z klikalnymi kafelkami powodów (zero `<select>`).
"""

from __future__ import annotations

from html import escape
from pathlib import Path

from automat import agent_oferty, odrzuc_modal, oferta_wybor_linku as owl, oferty_karta as k, oferty_magazyn as om
from automat import oferta_wysle_sam as wsam, poprawa_cv, rama, wysylka_obsluga as wo
from automat import stan as st
from automat import stan_oferty_opis as opis_stanu
from automat.ikony import ikona

# akcja -> (etykieta przycisku, nazwa ikony, czy pełna szerokość primary)
AKCJA_WYGLAD = {
    "wyslij": ("Wyślij zgłoszenie", "send", True),
    "napisz": ("Napisz CV", "file-cv", True),
    "mimo": ("Napisz mimo to", "file-cv", True),
    poprawa_cv.AKCJA: ("Popraw CV", "pencil", False),
    "aktualizuj": ("Zaktualizuj CV", "refresh", True),
    "wznow": ("Wznów pisanie", "refresh", True),
    "pisz_mimo_to": ("Pisz mimo to", "file-cv", True),
    "zalicz": ("Zalicz system", "check", True),
    "przywroc_odlozona": ("Cofnij odłożenie", "refresh", True),
    "reczna": ("Wyślę sam", "user-check", False),
    "proba": ("Próba wysyłki", "player-play", False),
    "cofnij": ("Cofnij", "refresh", False),
    "poszlo": ("Poszło", "check", False),
    "nie_poszlo": ("Nie poszło", "alert-triangle", False),
    "zapytaj": ("Zapytaj agenta", "spark", False),
}

_KOLEJNOSC_DRUGORZEDNYCH = {"reczna": 0, "proba": 1, "poszlo": 2, "nie_poszlo": 3, "cofnij": 4}


def _ukryte_pola(akcja: str, o: dict, zn: str) -> str:
    return "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(val), quote=True)}">'
        for n, val in (("akcja", akcja), ("tab", o["tab"]), ("wiersz", o["id"]), ("znacznik", zn))
    )


def _formularz_przycisk(
    akcja: str,
    o: dict,
    zn: str,
    aktywna: bool,
    napis: str = "",
    glowny: bool = False,
    opis_domyslny: str = "",
) -> str:
    etykieta, ik, _ = AKCJA_WYGLAD.get(akcja, (napis or akcja, "check", False))
    if akcja in ("zalicz", "wznow", "pisz_mimo_to") and napis:
        etykieta = napis[:1].upper() + napis[1:]
    etykieta = wo.etykieta_akcji(akcja, napis, etykieta)
    opis = k.OPISY.get(akcja, opis_domyslny)
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    zaczynam = ' data-zaczynam="Zaczynam…"' if akcja in ("napisz", "mimo", "aktualizuj", "wznow", "pisz_mimo_to", poprawa_cv.AKCJA) else ""
    klasa = "cv-btn-primary hero cv-act-main" if glowny else "cv-btn-outline cv-act-btn"
    rozmiar = 16 if glowny else 15
    tip = rama.atrybuty_podpowiedzi(opis) if opis else ""
    return (
        f'<form method="post" action="klik" class="cv-act-form">'
        f"{_ukryte_pola(akcja, o, zn)}"
        f'<button type="submit" class="{klasa}"{zaczynam}{wyl}{tip}>'
        f"{ikona(ik, rozmiar)}<span>{escape(etykieta)}</span></button></form>"
    )


def _formularz_odrzuc(o: dict, zn: str, aktywna: bool, powody: list) -> str:
    """Przycisk „Odrzuć ofertę” (ikona `x`) w strefie destrukcyjnej z modalem wyboru powodu (bez `<select>`)."""
    modal_id = odrzuc_modal.id_modala(o)
    tip = rama.atrybuty_podpowiedzi("Przenosi ofertę do odrzuconych bez wysyłania zgłoszenia.")
    btn = odrzuc_modal.przycisk(modal_id, aktywna, klasa="btn-danger-ghost", rozmiar_ikony=15)
    if tip and 'data-tooltip=' not in btn:
        btn = btn.replace("<button ", f"<button{tip} ", 1)
    return (
        f'<div class="destructive-zone">{btn}</div>'
        + odrzuc_modal.modal(o, zn, aktywna, powody, modal_id)
    )


def _przyciski_wysylki_bez_linku() -> list[str]:
    """„Wyślę sam” i „Próba wysyłki” przed wyborem adresu: otwierają okienko wyboru linku, nic nie wysyłają."""
    tip = rama.atrybuty_podpowiedzi("Najpierw wybierz link")
    return [
        (
            f'<button type="button" class="cv-btn-outline cv-act-btn" '
            f'data-modal-otworz="{owl.MODAL_ID}" aria-haspopup="dialog" aria-controls="{owl.MODAL_ID}"{tip}>'
            f'{ikona(ik, 15)}<span>{escape(etykieta)}</span></button>'
        )
        for etykieta, ik in (AKCJA_WYGLAD["reczna"][:2], AKCJA_WYGLAD["proba"][:2])
    ]


def _alert_stanu(a: dict | None, opis_st, w_toku: bool, wybor_linku=None) -> str:
    if wybor_linku is not None and not w_toku:
        return owl.alert_decyzji(wybor_linku)
    if not a or not opis_st:
        return ""
    stan = a["stan"]
    tip_txt = " ".join(c for c in (opis_st.co_sie_stalo, opis_st.co_zrobic) if c)
    tip = rama.atrybuty_podpowiedzi(tip_txt) if tip_txt else ""
    if stan == st.WYSLANA:
        return (
            f'<div class="inline-alert-box purple" tabindex="0"{tip}>'
            '<span class="status-icon-circle ok sm" aria-hidden="true">✓</span>'
            '<span><strong>Wysłano i potwierdzono</strong></span></div>'
        )
    if stan == st.WYSLANA_NIEPOTW:
        return (
            f'<div class="inline-alert-box amber" tabindex="0"{tip}>'
            '<span class="status-icon-circle warn sm" aria-hidden="true">!</span>'
            '<span><strong>Wysłane, bez potwierdzenia</strong></span></div>'
        )
    if stan == st.ODRZUCONA:
        return (
            f'<div class="inline-alert-box red" tabindex="0"{tip}>'
            '<span class="status-icon-circle fail sm" aria-hidden="true">✕</span>'
            '<span><strong>Oferta odrzucona</strong></span></div>'
        )
    if opis_st.brak_linku:
        return (
            f'<div class="inline-alert-box amber" tabindex="0"{tip}>'
            '<span class="status-icon-circle warn sm" aria-hidden="true">!</span>'
            '<span><strong>Brak linku formularza</strong></span></div>'
        )
    if w_toku:
        return (
            f'<div class="inline-alert-box blue" tabindex="0"{tip}>'
            '<span class="status-icon-circle pending sm" aria-hidden="true">…</span>'
            f'<span><strong>{escape(opis_st.znaczek)}</strong></span></div>'
        )
    if stan in (st.DECYZJA, st.CZEKA, st.ZATRZYMANA):
        return (
            f'<div class="inline-alert-box amber" tabindex="0"{tip}>'
            '<span class="status-icon-circle warn sm" aria-hidden="true">!</span>'
            f'<span><strong>{escape(opis_st.znaczek)}</strong></span></div>'
        )
    return ""


def karta_akcji(
    w,
    o: dict,
    a: dict | None,
    kat: Path | None,
    akcje: list,
    *,
    bez_zaloguj: bool = False,
    opis_st=None,
    w_toku: bool = False,
    pokaz_agenta: bool = False,
    wybor_linku=None,
    ponow_przycisk: str = "",
    ponow_wynik: str = "",
) -> str:
    """Karta „Decyzja i wysyłka” z hierarchią akcji, opisami w `data-tooltip` i odrzuceniem kliknięciem (bez `<select>`)."""
    glowne_html: list[str] = []
    drugorzedne: list[tuple[str, str]] = []
    ma_odrzuc = False
    czeka_na_link = wybor_linku is not None and not w_toku

    for akcja, napis in akcje:
        if akcja == "odrzuc":
            ma_odrzuc = True
            continue
        if czeka_na_link and akcja in ("wyslij", "reczna", "proba"):
            continue
        if akcja in wo.AKCJE_SAM:
            glowne_html.append(wsam.przycisk(w, o, kat, akcja, napis))
            continue
        jest_glowny = AKCJA_WYGLAD.get(akcja, ("", "", False))[2]
        if jest_glowny:
            glowne_html.append(_formularz_przycisk(akcja, o, w.zn, w.aktywna, napis, glowny=True))
        else:
            drugorzedne.append((akcja, napis))

    drugorzedne.sort(key=lambda para: _KOLEJNOSC_DRUGORZEDNYCH.get(para[0], 99))
    siatka_html: list[str] = (_przyciski_wysylki_bez_linku() if czeka_na_link else []) + [
        _formularz_przycisk(akcja, o, w.zn, w.aktywna, napis, glowny=False) for akcja, napis in drugorzedne
    ]

    stan = a["stan"] if a else ""
    if not bez_zaloguj and stan == st.ZATRZYMANA and opis_stanu.czy_odwolana_zgoda_chatgpt(str((a or {}).get("powod") or "")):
        tip_zal = rama.atrybuty_podpowiedzi("Przechodzi do ustawień modeli, aby ponownie połączyć konto ChatGPT.")
        glowne_html.insert(
            0,
            f'<a href="ustawienia/modele#chatgpt-codex" class="cv-btn-primary hero cv-act-main"{tip_zal}>'
            f'{ikona("user", 16)}<span>Zaloguj ponownie</span></a>',
        )
    elif wybor_linku is not None and not w_toku:
        glowne_html.insert(0, owl.przycisk_decyzji(wybor_linku))
    elif opis_st and opis_st.brak_linku and not glowne_html:
        tip_link = rama.atrybuty_podpowiedzi("Przejdź do pola wklejenia linku formularza, aby odblokować wysyłkę.")
        glowne_html.append(
            f'<a href="#oferta-brak-linku" class="cv-btn-primary hero cv-act-main"{tip_link}>'
            f'{ikona("plus", 16)}<span>Dodaj link do formularza</span></a>'
        )

    zakonczona = stan in (st.WYSLANA, st.WYSLANA_NIEPOTW, st.ODRZUCONA, st.W_WYSYLCE) or bool(om.zajeta(o))
    if stan == st.CZEKA:
        tip_pyt = rama.atrybuty_podpowiedzi("Otwiera listę pytań z ofert do uzupełnienia.")
        siatka_html.append(
            f'<a href="baza/pytania" class="cv-btn-outline cv-act-btn"{tip_pyt}>'
            f'{ikona("message-question", 15)}<span>Odpowiedz na pytania</span></a>'
        )
    elif poprawa_cv.kwalifikuje_sie(stan, kat) and not zakonczona:
        siatka_html.append(_formularz_przycisk(
            poprawa_cv.AKCJA, o, w.zn, w.aktywna,
            opis_domyslny="Przepisuje CV i list w tej teczce według bieżącej bazy faktów.",
        ))

    elif opis_stanu.ma_cv(kat) and not zakonczona:
        tip_baza = rama.atrybuty_podpowiedzi("Otwiera bazę „Moje CV”, aby dopisać lub poprawić fakty do CV.")
        siatka_html.append(
            f'<a href="baza" class="cv-btn-outline cv-act-btn"{tip_baza}>'
            f'{ikona("pencil", 14)}<span>Popraw CV</span></a>'
        )

    if ponow_przycisk:
        siatka_html.append(ponow_przycisk)

    if pokaz_agenta:
        siatka_html.append(
            agent_oferty.przycisk(
                o,
                w.zn,
                w.aktywna,
                klasa="cv-btn-outline cv-act-btn",
                tooltip=k.OPISY.get("zapytaj", "Otwiera panel Asystenta AI z kontekstem tej oferty."),
                ikona_nazwa="spark",
            )
        )

    alert_html = _alert_stanu(a, opis_st, w_toku, wybor_linku)
    siatka = f'<div class="secondary-actions-grid cv-act-grid">{"".join(siatka_html)}</div>' if siatka_html else ""
    odrzuc = _formularz_odrzuc(o, w.zn, w.aktywna, w.powody) if ma_odrzuc else ""
    if not (alert_html or glowne_html or siatka or ponow_wynik or odrzuc):
        return ""
    return (
        '<section id="oferta-decyzja" class="cv-card decision-card" aria-label="Decyzja i wysyłka">'
        '<div class="card-head">'
        '<div class="card-title-row">'
        f'<span class="card-icon mint">{ikona("send", 15)}</span>'
        '<h2 class="card-title">Decyzja i wysyłka</h2></div></div>'
        f"{alert_html}"
        f'{"".join(glowne_html)}'
        f"{siatka}"
        f"{ponow_wynik}"
        f"{odrzuc}</section>"
    )


def karta_niegotowej(w, o: dict, *, ponow_przycisk: str = "", ponow_wynik: str = "") -> str:
    """Karta „Decyzja i wysyłka” w stanach niegotowych (b–g): „Oceń ponownie” (jeśli pasuje), „Zapytaj agenta” i „Odrzuć ofertę”."""
    return karta_akcji(
        w, o, None, None, [("odrzuc", "Odrzuć ofertę")], pokaz_agenta=True,
        ponow_przycisk=ponow_przycisk, ponow_wynik=ponow_wynik,
    )


def karta_odlozonej(w, o: dict, *, pokaz_agenta: bool = False) -> str:
    """Karta „Odłożona” z przywróceniem oferty na listę bieżącą i (przy pobranej treści) przyciskiem „Zapytaj agenta”."""
    przywroc = _formularz_przycisk(
        "przywroc_odlozona",
        o,
        w.zn,
        w.aktywna,
        glowny=True,
        opis_domyslny="Przywraca ofertę z odłożonych na listę bieżącą.",
    )
    siatka = ""
    if pokaz_agenta:
        siatka = (
            '<div class="secondary-actions-grid cv-act-grid">'
            + agent_oferty.przycisk(
                o,
                w.zn,
                w.aktywna,
                klasa="cv-btn-outline cv-act-btn",
                tooltip=k.OPISY.get("zapytaj", "Otwiera rozmowę z agentem o tej ofercie."),
                ikona_nazwa="spark",
            )
            + "</div>"
        )
    return (
        '<section class="cv-card decision-card" aria-label="Odłożona">'
        '<div class="card-head"><div class="card-title-row">'
        f'<span class="card-icon">{ikona("clock", 15)}</span>'
        '<h2 class="card-title">Odłożona</h2></div></div>'
        f"{przywroc}{siatka}</section>"
    )
