"""Wspólne miejsce w karcie postępu: pod krokiem ✗, na którym potok się zatrzymał, zdanie „co się stało i dlaczego” i przyciski tej decyzji.

Napisy pochodzą ze `stan_oferty_opis` (bez technicznych nazw). Krok `kanal` dostaje tu kartę z linkami i polem na właściwy
adres, ocena poniżej progu: wynik, próg, braki i mocne strony z `ocena.md` oraz „Pisz pomimo niskiego dopasowania”,
błąd techniczny: „Wznów pisanie”. Każde zatrzymanie ma też „Odrzuć ofertę” z oknem wyboru powodu.
"""

from __future__ import annotations

from html import escape

from automat import odrzuc_modal
from automat.kontrole_pominiecia import etykieta_pominiecia
from automat.ikony import ikona
from automat.oferta_kanal_karta import karta_zatrzymania_kanalu
from automat.stan_oferty_opis import OpisStanu

# akcja -> (napis, ikona, klasa przycisku); „pisz_mimo_to” przy ocenie ma własny napis
PRZYCISKI = {
    "pisz_mimo_to": ("Pisz mimo to", "file-cv", "btn btn-primary"),
    "wznow": ("Wznów pisanie", "refresh", "btn btn-primary"),
}
NAPIS_OCENA = "Pisz pomimo niskiego dopasowania"
MOCNE_NAJWYZEJ = 5  # ile mocnych stron mieści jedno zdanie pod krokiem (tylko wygląd)


def _formularz(akcja: str, napis: str, ik: str, klasa: str, tab: int, wiersz: int, zn: str, aktywna: bool) -> str:
    ukryte = "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(v), quote=True)}">'
        for n, v in (("akcja", akcja), ("tab", tab), ("wiersz", wiersz), ("znacznik", zn))
    )
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    return (
        f'<form method="post" action="klik">{ukryte}'
        f'<button type="submit" class="{klasa}" data-zaczynam="Zaczynam…"{wyl}>{ikona(ik, 18)}{escape(napis)}</button></form>'
    )


def _tresc_oceny(d: OpisStanu) -> str:
    oc = d.ocena
    braki = (
        '<p class="cv-postep-pod-lbl">Czego brakuje:</p><ul class="cv-postep-braki">'
        + "".join(f"<li>{escape(b)}</li>" for b in oc.braki)
        + "</ul>"
        if oc.braki
        else ""
    )
    mocne = (
        f'<p class="cv-postep-mocne">Mocne strony: {escape(", ".join(oc.mocne[:MOCNE_NAJWYZEJ]))}.</p>' if oc.mocne else ""
    )
    return f'<p class="cv-postep-pod-co"><strong>{escape(oc.wynik_i_prog)}.</strong> {escape(d.co_zrobic)}</p>{braki}{mocne}'


def pod_krokiem(
    d: OpisStanu, o: dict, zn: str, aktywna: bool, powody: list, *, id_prefiks: str = "postep", link: tuple[str, str] | None = None,
) -> str:
    """HTML pod zatrzymanym krokiem: powód zwykłym zdaniem i przyciski decyzji (formularze POST `klik`).

    `link` = (napis, adres ze zwiadu) dla pola `pisz_z_linkiem` pod krokiem `kanal` (por. `karta_zatrzymania_kanalu`).
    """
    tab, wiersz = int(o["tab"]), int(o["id"])
    if d.krok_kanal:
        karta = karta_zatrzymania_kanalu(d, tab, wiersz, zn, aktywna, powody, jako_karta=False, id_prefiks=f"{id_prefiks}-kanal", link=link)
        return f'<div class="cv-postep-pod">{karta}</div>'
    if d.ocena:
        tresc = _tresc_oceny(d)
    else:
        tresc = f'<p class="cv-postep-pod-co">{escape(" ".join(c for c in (d.co_sie_stalo, d.co_zrobic) if c))}</p>'
    przyciski, okno = [], ""
    for akcja in d.akcje:
        if akcja in PRZYCISKI:
            napis, ik, klasa = PRZYCISKI[akcja]
            if akcja == "pisz_mimo_to":
                napis = NAPIS_OCENA if d.ocena and d.ocena.wynik is not None else etykieta_pominiecia(d.kontrola)
            przyciski.append(_formularz(akcja, napis, ik, klasa, tab, wiersz, zn, aktywna))
        elif akcja == "zaloguj_ponownie":
            przyciski.append(
                '<a href="ustawienia/modele#chatgpt-codex" class="btn btn-primary">Zaloguj ponownie</a>'
            )
        elif akcja == "odrzuc":
            modal_id = f"cv-modal-odrzuc-{id_prefiks}-{tab}-{wiersz}"
            przyciski.append(odrzuc_modal.przycisk(modal_id, aktywna, klasa="btn btn-ghost-danger", rozmiar_ikony=18))
            okno = odrzuc_modal.modal(o, zn, aktywna, powody, modal_id)
    przyciski.append(f'<a class="btn btn-sm" href="oferta/{tab}/{wiersz}">Pokaż ofertę</a>')
    return f'<div class="cv-postep-pod">{tresc}<div class="cv-postep-pod-acts">{"".join(przyciski)}</div>{okno}</div>'
