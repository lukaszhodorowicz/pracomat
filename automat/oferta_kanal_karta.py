"""Karta zatrzymania na kroku `kanal`: jasny powód, oba klikalne linki z tytułem i firmą obok siebie oraz akcje.

Używana jednakowo na ekranie oferty, w szczegółach na Dziś i w karcie postępu po zatrzymaniu.
Wszystkie linki zewnętrzne mają `target="_blank" rel="noopener noreferrer"`, a w trybie `--na-sucho`
(`aktywna=False`) przyciski i pola formularzy są wyłączone.
"""

from __future__ import annotations

from html import escape

from automat import odrzuc_modal
from automat.ikony import ikona
from automat.stan_oferty_opis import OpisStanu, PorownanieKanalu


def _ukryte(akcja: str, tab: int, wiersz: int, zn: str) -> str:
    return "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(v), quote=True)}">'
        for n, v in (("akcja", akcja), ("tab", tab), ("wiersz", wiersz), ("znacznik", zn))
    )


def _kolumna_linku(naglowek: str, tytul: str, firma: str, url: str, brak_url: str) -> str:
    t = escape(tytul) if tytul else '<span class="text-secondary">Nie odczytano tytułu</span>'
    f_html = f'<div class="cv-kanal-firm text-secondary">{escape(firma)}</div>' if firma else ""
    if url.startswith(("http://", "https://")):
        u_esc = escape(url, quote=True)
        link = (
            f'<a href="{u_esc}" target="_blank" rel="noopener noreferrer" class="cv-kanal-url">'
            f'{escape(url)}{ikona("external-link", 14)}</a>'
        )
    else:
        link = f'<span class="text-secondary cv-kanal-url">{escape(brak_url)}</span>'
    return (
        '<div class="cv-kanal-col">'
        f'<div class="cv-kanal-lbl">{escape(naglowek)}</div>'
        f'<div class="cv-kanal-title">{t}</div>{f_html}{link}</div>'
    )


def _porownanie_html(por: PorownanieKanalu | None) -> str:
    if not por:
        return ""
    lewa = _kolumna_linku(
        "Zapisane ogłoszenie",
        por.wiersz_tytul,
        por.wiersz_firma,
        por.wiersz_url,
        "Brak adresu ogłoszenia",
    )
    prawa = _kolumna_linku(
        "Strona, na którą trafił automat",
        por.strona_tytul,
        por.strona_firma,
        por.strona_url,
        "Nie znaleziono adresu formularza",
    )
    return f'<div class="cv-kanal-grid">{lewa}{prawa}</div>'


def _odrzuc_html(
    tab: int,
    wiersz: int,
    zn: str,
    aktywna: bool,
    powody: list[str],
    id_prefiks: str = "kanal",
    por: PorownanieKanalu | None = None,
) -> tuple[str, str]:
    modal_id = f"cv-modal-odrzuc-{id_prefiks}-{int(tab)}-{int(wiersz)}"
    o = {
        "tab": int(tab),
        "id": int(wiersz),
        "tytul": por.wiersz_tytul if por else "",
        "firma": por.wiersz_firma if por else "",
    }
    przycisk = odrzuc_modal.przycisk(modal_id, aktywna, klasa="btn btn-ghost-danger", rozmiar_ikony=18)
    okno = odrzuc_modal.modal(o, zn, aktywna, powody, modal_id)
    return przycisk, okno


def formularz_linku(
    tab: int, wiersz: int, zn: str, aktywna: bool, id_prefiks: str, *,
    etykieta: str = "Właściwy link do formularza", url: str = "",
) -> str:
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    pole_id = f"{id_prefiks}-url-{int(tab)}-{int(wiersz)}"
    return (
        f'<form method="post" action="klik" class="cv-kanal-link-form">'
        f'{_ukryte("pisz_z_linkiem", tab, wiersz, zn)}'
        f'<label class="form-label cv-kanal-link-lbl" for="{escape(pole_id, quote=True)}">{escape(etykieta)}</label>'
        '<div class="input-group">'
        f'<input id="{escape(pole_id, quote=True)}" type="url" name="kanal_url" class="form-control" '
        f'placeholder="https://..." value="{escape(url, quote=True)}" required{wyl}>'
        f'<button type="submit" class="btn" data-zaczynam="Zaczynam…"{wyl}>{ikona("send", 16)}Pisz z tym linkiem</button>'
        "</div></form>"
    )


def karta_zatrzymania_kanalu(
    opis: OpisStanu,
    tab: int,
    wiersz: int,
    zn: str,
    aktywna: bool,
    powody: list[str],
    *,
    jako_karta: bool = True,
    id_prefiks: str = "kanal",
    link: tuple[str, str] | None = None,
) -> str:
    """Składa blok zatrzymania na kroku `kanal`: co się stało, oba linki, co sprawdzić i trzy akcje.

    `link` = (napis nad polem, adres do wpisania w pole) zmienia pole „Właściwy link do formularza”, gdy zwiad coś znalazł.
    """
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    pisz_mimo = (
        f'<form method="post" action="klik" class="cv-kanal-act-form">'
        f'{_ukryte("pisz_mimo_to", tab, wiersz, zn)}'
        f'<button type="submit" class="btn btn-primary" data-zaczynam="Zaczynam…"{wyl}>{ikona("file-cv", 18)}Pisz mimo to</button></form>'
    )
    odrzuc_przycisk, odrzuc_okno = _odrzuc_html(tab, wiersz, zn, aktywna, powody, id_prefiks, opis.porownanie_kanalu)
    napis, adres = link or ("Właściwy link do formularza", "")
    link_form = formularz_linku(tab, wiersz, zn, aktywna, id_prefiks, etykieta=napis, url=adres)
    co_zrobic = f'<p class="cv-kanal-todo">{escape(opis.co_zrobic)}</p>' if opis.co_zrobic else ""
    wnetrze = (
        f'<p class="cv-kanal-head">{ikona(opis.ikona, 20)}<span>{escape(opis.znaczek)}</span></p>'
        f'<p class="cv-kanal-what">{escape(opis.co_sie_stalo)}</p>'
        f"{_porownanie_html(opis.porownanie_kanalu)}"
        f"{co_zrobic}"
        f'<div class="cv-kanal-acts">{pisz_mimo}{odrzuc_przycisk}</div>'
        f"{link_form}"
        f"{odrzuc_okno}"
    )
    if jako_karta:
        return f'<section class="card cv-kanal-card"><div class="card-body cv-kanal-body">{wnetrze}</div></section>'
    return f'<div class="cv-kanal-box">{wnetrze}</div>'


def wynik_postepu(
    opis: OpisStanu, tab: int, wiersz: int, zn: str, aktywna: bool, powody: list[str],
) -> tuple[str, str, str]:
    """(ikona, tytuł, HTML wyniku) dla karty postępu po zakończeniu biegu — napisy z `stan_oferty_opis`."""
    from automat import stan as st

    if opis.stan == st.CV_GOTOWE:
        if opis.brak_linku:
            return (
                opis.ikona,
                opis.znaczek,
                f'<div class="cv-postep-done"><p><strong>{escape(opis.znaczek)}.</strong> '
                f'{escape(opis.co_sie_stalo)}</p>'
                f'<a class="btn btn-primary btn-sm" href="oferta/{tab}/{wiersz}">Podaj link do formularza</a></div>',
            )
        return (
            "check",
            "CV i list gotowe",
            f'<p class="cv-postep-done"><strong>CV i list gotowe.</strong> '
            f'<a class="btn btn-primary btn-sm" href="oferta/{tab}/{wiersz}">Pokaż wynik</a></p>',
        )
    if opis.krok_kanal:
        karta = karta_zatrzymania_kanalu(opis, tab, wiersz, zn, aktywna, powody, jako_karta=False, id_prefiks="postep-kanal")
        return opis.ikona, opis.znaczek, f'<div class="cv-postep-done">{karta}</div>'
    txt = " ".join(c for c in (opis.co_sie_stalo, opis.co_zrobic) if c)
    if opis.stan == st.DECYZJA:
        return (
            opis.ikona,
            opis.znaczek,
            f'<div class="cv-postep-done"><p>{escape(txt)}</p>'
            f'<a class="btn btn-primary btn-sm" href="oferta/{tab}/{wiersz}#cv-rozstrzygniecia">Rozstrzygnij</a></div>',
        )
    if opis.stan == st.CZEKA:
        return (
            opis.ikona,
            opis.znaczek,
            f'<div class="cv-postep-done"><p>{escape(txt)}</p>'
            '<a class="btn btn-primary btn-sm" href="baza/pytania">Odpowiedz na pytania</a> '
            f'<a class="btn btn-sm" href="oferta/{tab}/{wiersz}">Pokaż ofertę</a></div>',
        )
    return (
        opis.ikona,
        opis.znaczek,
        f'<div class="cv-postep-done"><p>{escape(txt)}</p>'
        f'<a class="btn btn-sm" href="oferta/{tab}/{wiersz}">Pokaż ofertę</a></div>',
    )
