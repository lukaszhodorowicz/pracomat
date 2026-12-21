"""Karta nagłówka oferty na ekranie Teczka oferty: mini-karta oceny, plakietka stanu, linki, metadane i 6 etapów."""

from __future__ import annotations

import hashlib
import json
from html import escape
from pathlib import Path

from automat import (
    odswiez,
    oferta_czesci as oc,
    oferta_naglowek_wymogi as onw,
    oferta_publikacja as opublikowana,
    oferta_podglad as op,
    oferta_wybor_linku as owl,
    oferty_filtry as of,
    oferty_liczniki as olic,
    oferty_magazyn as om,
    oferta_tryb_karta as otk,
    pracuj_aplikacja as pa,
    rama,
    strona_cykl as sc,
    wysylka_adres as wa,
)
from automat.ikony import ikona
from automat.oferta_stan_zywy import blok_stanu

_KOLORY_FIRM = ("#0f766e", "#2563eb", "#7c3aed", "#d97706", "#059669", "#dc2626", "#0284c7", "#4f46e5")
_KOLORY_PORTALI = {
    "pracuj": "#2563eb",
    "linkedin": "#0a66c2",
    "justjoin": "#ec4899",
    "nofluffjobs": "#0f766e",
    "rocketjobs": "#7c3aed",
    "theprotocol": "#1d4ed8",
    "bulldogjob": "#ea580c",
    "welcome": "#d97706",
    "otta": "#d97706",
}


def _kolor_firmy(firma: str) -> str:
    if not firma:
        return "#111827"
    idx = int(hashlib.sha256(firma.lower().encode("utf-8")).hexdigest()[:8], 16) % len(_KOLORY_FIRM)
    return _KOLORY_FIRM[idx]


def _kolor_portalu(klucz_portalu: str) -> str:
    kl = str(klucz_portalu or "").lower()
    for pref, kol in _KOLORY_PORTALI.items():
        if pref in kl:
            return kol
    return "#475569"


def _adres_formularza(o: dict, kat: Path | None) -> str:
    wys = op.pliki_wysylki_teczki(kat)
    if wys["kanal_url"].startswith(("http://", "https://")):
        return wys["kanal_url"]
    if kat and (kat / "formularz.json").is_file():
        try:
            f = json.loads((kat / "formularz.json").read_text(encoding="utf-8"))
            adres = str((f or {}).get("adres") or "").strip()
            if adres.startswith(("http://", "https://")):
                return adres
        except (OSError, ValueError):
            pass
    if wybrany := owl.wybrany_adres_z_rozstrzygniec(kat):
        return wybrany
    kanal_url = str(o.get("kanal_url") or "").strip()
    return kanal_url if kanal_url.startswith(("http://", "https://")) else ""


def _procent_oferty(o: dict, kat: Path | None) -> float:
    procent = of.ocena_procent(o)
    if procent >= 0:
        return procent
    return olic.ocena_z_pliku(kat)


def _karta_oceny_mini(o: dict, kon, kat: Path | None = None) -> str:
    procent = _procent_oferty(o, kat)
    if procent < 0:
        etykieta = om.etykieta_oceny(o, kon) or "Bez oceny"
        return (
            f'<div class="score-card below" aria-label="Ocena dopasowania: brak — {escape(etykieta, quote=True)}">'
            '<div class="score-card-top">'
            '<span class="score-card-val">—</span>'
            f'<span class="score-card-icon">{ikona("info-circle", 15)}</span></div>'
            f'<div class="score-card-label">{escape(etykieta)}</div>'
            '<div class="score-card-bar"><div class="score-card-bar-fill" style="width:0%;"></div></div>'
            "</div>"
        )
    gorny, dolny = of.progi_oceny(kon)
    if procent >= gorny:
        ton, ik, dom_et = "fit", "check", "Pasuje"
    elif procent >= dolny:
        ton, ik, dom_et = "confirm", "alert-circle", "Do potwierdzenia"
    else:
        ton, ik, dom_et = "below", "info-circle", "Poniżej progu"
    etykieta = om.etykieta_oceny(o, kon) or dom_et
    if etykieta in ("Bez oceny", ""):
        etykieta = dom_et
    if etykieta.startswith("Poniżej progu"):
        etykieta = "Poniżej progu"
    szer = max(0, min(100, int(round(procent))))
    return (
        f'<div class="score-card {ton}" aria-label="Ocena dopasowania: {procent:.0f}% — {escape(etykieta, quote=True)}">'
        '<div class="score-card-top">'
        f'<span class="score-card-val">{procent:.0f}%</span>'
        f'<span class="score-card-icon">{ikona(ik, 15)}</span></div>'
        f'<div class="score-card-label">{escape(etykieta)}</div>'
        f'<div class="score-card-bar"><div class="score-card-bar-fill" style="width:{szer}%;"></div></div>'
        "</div>"
    )


def _format_znaleziona(wartosc: str) -> str:
    txt = str(wartosc or "").strip()
    if not txt:
        return "Nie podano"
    if len(txt) > 10 and ("T" in txt or " " in txt):
        if skrot := sc.skrot_czasu(txt):
            return skrot
    try:
        m = int(txt[5:7])
        d = int(txt[8:10])
        if 1 <= m <= 12:
            return f"{d} {sc.MIESIACE_SKROT[m - 1]}"
    except (ValueError, IndexError):
        pass
    return txt


def _wspolpraca(o: dict) -> str:
    et = str(o.get("employment_type") or "").strip()
    if et:
        return et
    sal = str(o.get("salary") or "").strip()
    low = sal.lower()
    for wzor, nazwa in (
        ("b2b", "B2B"),
        ("uop", "UoP"),
        ("umowa o pracę", "UoP"),
        ("umowa o prace", "UoP"),
        ("zlecenie", "Umowa zlecenie"),
        ("kontrakt", "Kontrakt"),
    ):
        if wzor in low:
            dopisek = " · netto" if "netto" in low else (" · brutto" if "brutto" in low else "")
            return f"{nazwa}{dopisek}"
    return "Nie podano"


def _pasek_metadanych(o: dict, portal: str, portal_kol: str, kiedy: str, cykl_trwa: bool = False) -> str:
    firma = str(o.get("firma") or "").strip()
    kolor_f = _kolor_firmy(firma)
    inicjal = firma[:1].upper() if firma else "?"
    wspolpraca = _wspolpraca(o)
    pensja = str(o.get("salary") or "").strip() or "Nie podano"
    kl_pensja = "meta-val tabular" if pensja != "Nie podano" else "meta-val muted"

    komorki = [
        (
            '<div class="meta-cell">'
            f'<span class="meta-icon company" style="background:{kolor_f};" aria-hidden="true">{escape(inicjal)}</span>'
            f'<div class="meta-text"><span class="meta-label">Firma</span><span class="meta-val">{escape(firma or "Nie podano")}</span></div></div>'
        ),
        (
            '<div class="meta-cell">'
            f'<span class="meta-icon" style="color:{portal_kol}; border-color:{portal_kol}26; background:{portal_kol}0d;" aria-hidden="true">{ikona("world", 14)}</span>'
            f'<div class="meta-text"><span class="meta-label">Portal</span><span class="meta-val muted">{escape(portal or "Nie podano")}</span></div></div>'
        ),
        otk.komorka(o, cykl_trwa=cykl_trwa),
        (
            '<div class="meta-cell">'
            f'<span class="meta-icon" aria-hidden="true">{ikona("briefcase", 14)}</span>'
            f'<div class="meta-text"><span class="meta-label">Współpraca</span><span class="meta-val muted">{escape(wspolpraca)}</span></div></div>'
        ),
        (
            '<div class="meta-cell">'
            f'<span class="meta-icon salary" aria-hidden="true">{ikona("cash", 14)}</span>'
            f'<div class="meta-text"><span class="meta-label">Widełki</span><span class="{kl_pensja}">{escape(pensja)}</span></div></div>'
        ),
        (
            '<div class="meta-cell">'
            f'<span class="meta-icon" aria-hidden="true">{ikona("clock", 14)}</span>'
            f'<div class="meta-text"><span class="meta-label">Znaleziona</span><span class="meta-val muted tabular">{escape(kiedy)}</span></div></div>'
        ),
        opublikowana.komorka_naglowka(o),
    ]
    return f'<div class="meta-grid">{"".join(komorki)}</div>'


def naglowek_oferty(
    w, o: dict, a: dict | None, kat: Path | None, z: dict | None, klucz: str | None, napis_dubla: str, kroki: list[dict], opis_st,
    *, zlecone: bool = False, wybor_linku=None,
) -> str:
    """Karta nagłówka z kartą oceny, plakietką stanu, linkami zewnętrznymi, polami z ikonami i 6-etapowym paskiem."""
    klucz_port = o.get("portal") or of.portal(o)
    portal = of.nazwa_portalu(klucz_port)
    portal_kol = _kolor_portalu(klucz_port)
    kiedy = _format_znaleziona(o.get("pobrano") or (a or {}).get("utworzono") or o.get("dzien") or "")
    firma = str(o.get("firma") or "").strip()
    kolor_f = _kolor_firmy(firma)
    inicjal = firma[:1].upper() if firma else "?"

    nag_wymogi = onw.stan_naglowka(o, a, zlecone=zlecone)
    plakietka, linia_stanu = oc.plakietka_stanu(
        o, a, z, klucz, w.dzis_warszawa, kat=kat, kroki=kroki, kon=w.kon, zlecone=zlecone, wybor_linku=wybor_linku,
    )
    if not (nag_wymogi and nag_wymogi.niegotowe):
        etykieta = om.etykieta_oceny(o, w.kon)
        if etykieta.startswith("Poniżej progu"):
            plakietka += f'<span class="static-badge red">{escape(etykieta)}</span>'
    kafelek = onw.karta_oceny_mini(nag_wymogi) if nag_wymogi else _karta_oceny_mini(o, w.kon, kat)

    stan_blok = blok_stanu(linia_stanu, napis_dubla)
    if o.get("tab") is not None and o.get("id") is not None:
        tab_i, wiersz_i = int(o["tab"]), int(o["id"])
        plakietka = odswiez.stan_zywy(tab_i, wiersz_i, "oferta-plakietka", plakietka)
        stan_blok = odswiez.stan_zywy(tab_i, wiersz_i, "oferta-linia", stan_blok, tag="div")

    url = str(o.get("url") or o.get("kanal_url") or "")
    linki_zew: list[str] = []
    if url.startswith(("http://", "https://")):
        tip_ogl = rama.atrybuty_podpowiedzi(f"Otwiera źródłowe ogłoszenie na portalu {portal}.")
        linki_zew.append(
            f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer" class="ext-link-btn"{tip_ogl}>'
            f'Oryginalne ogłoszenie{ikona("external-link", 13)}</a>'
        )
    form_url = _adres_formularza(o, kat)
    if pa.czy_pracuj(form_url) and (zew := wa.adres_formularza(w.s, int(o["tab"]), int(o["id"]), kat)):
        form_url = zew  # dowód wysyłki zna formularz pracodawcy za ogłoszeniem Pracuj.pl
    if wybor_linku is not None:
        linki_zew.append(owl.przycisk_naglowka(wybor_linku))
    elif form_url:
        tip_form = rama.atrybuty_podpowiedzi("Otwiera formularz pracodawcy w nowej karcie.")
        linki_zew.append(
            f'<a href="{escape(form_url, quote=True)}" target="_blank" rel="noopener noreferrer" class="ext-link-btn"{tip_form}>'
            f'Formularz pracodawcy{ikona("external-link", 13)}</a>'
        )

    firma_html = (
        f'<span class="company-inline">'
        f'<span class="company-logo-chip" style="background:{kolor_f};" aria-hidden="true">{escape(inicjal)}</span>'
        f"{escape(firma)}</span>"
        if firma
        else ""
    )
    portal_html = (
        f'<span class="portal-inline"><span class="portal-dot" style="background:{portal_kol};"></span>{escape(portal)}</span>'
        if portal
        else ""
    )

    return (
        '<section class="cv-card offer-header-card" aria-label="Nagłówek oferty">'
        '<div class="offer-header-top">'
        '<div class="offer-identity">'
        f'<span style="display:contents" data-uzup-ocena-karta="1">{kafelek}</span>'
        '<div class="offer-title-wrap">'
        '<div class="offer-badges-row">'
        f"{plakietka}"
        f'<span class="offer-id-pill">Oferta #{o["id"]}</span>'
        "</div>"
        f'<h1 class="offer-h1">{escape(o.get("tytul") or "Oferta")}</h1>'
        f'<div class="offer-company-line">{firma_html}{portal_html}</div>'
        "</div></div>"
        f'{f"<div class=header-external-links>{"".join(linki_zew)}</div>" if linki_zew else ""}'
        "</div>"
        f"{_pasek_metadanych(o, portal, portal_kol, kiedy, otk.cykl_trwa(w))}"
        f"{stan_blok}"
        f"{oc.pasek_krokow(w, a, o, kat, z, zlecone=zlecone, wybor_linku=wybor_linku)}"
        "</section>"
    )
