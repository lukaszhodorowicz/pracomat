"""Karta „Formularz i próba” na ekranie Teczka oferty: specyfikacja formularza i miniatury zrzutów 16:9.

Źródła danych (bez zmyślonych wartości): `formularz.json`, `do-wysylki.json`, ostatnie zadanie z tabeli `wysylki`
oraz zdjęcia z katalogu `_wysylka/<czas>-<tryb>/`. Każdy obrazek `<img>` leży w osobnej linii HTML.
"""

from __future__ import annotations

import json
from html import escape
from pathlib import Path

from automat import cv_sklad
from automat import oferta_brak_linku as obl
from automat import oferta_podglad as op
from automat import rama
from automat import serwer_pliki as sp
from automat import stan as st
from automat.ikony import ikona
from automat.kroki_formularz import NAZWA_ZRZUTU_ZWIADU
from automat.strona_oferta import ZDJECIA, katalog_dowodu
from automat.strona_szablon import liczebnik

_NAZWY_SYSTEMOW_ETYKIETY = {
    "pracuj": "Pracuj.pl",
    "pracuj.pl": "Pracuj.pl",
    "linkedin": "LinkedIn",
    "workday": "Workday",
    "erecruiter": "eRecruiter",
    "ashby": "Ashby",
    "lever": "Lever",
    "greenhouse": "Greenhouse",
    "smartrecruiters": "SmartRecruiters",
    "recruitee": "Recruitee",
    "teamtailor": "Teamtailor",
    "bamboohr": "BambooHR",
    "personio": "Personio",
    "workable": "Workable",
    "justjoin": "Just Join IT",
    "nofluffjobs": "No Fluff Jobs",
    "rocketjobs": "RocketJobs",
    "theprotocol": "the:protocol",
    "bulldogjob": "Bulldogjob",
    "sii": "Sii",
    "mail": "E-mail",
}


def _format_system_plakietka(txt: str) -> str:
    n = str(txt or "").strip()
    if n.lower().startswith("formularz "):
        n = n[10:].strip()
    if not n:
        return "Przed zwiadem"
    kl = n.lower()
    if kl in _NAZWY_SYSTEMOW_ETYKIETY:
        return _NAZWY_SYSTEMOW_ETYKIETY[kl]
    return n[:1].upper() + n[1:] if n[:1].islower() else n


def _czytaj_formularz(kat: Path | None) -> dict:
    if not kat or not (kat / "formularz.json").is_file():
        return {}
    try:
        dane = json.loads((kat / "formularz.json").read_text(encoding="utf-8"))
        return dane if isinstance(dane, dict) else {}
    except (OSError, ValueError):
        return {}


def _nazwa_systemu(o: dict, form: dict, wys: dict, z: dict | None, brak_linku) -> str:
    if brak_linku:
        return "Brak linku"
    for surowe in (form.get("system"), (z or {}).get("system"), wys.get("kanal"), o.get("kanal")):
        txt = str(surowe or "").strip()
        if txt and txt.lower() != "brak formularza":
            return _format_system_plakietka(txt)
    return "Przed zwiadem"


def _stan_obslugi(a: dict | None, z: dict | None, form: dict, brak_linku) -> tuple[str, str]:
    """(opis obsługi, ton plakietki: green|amber|blue|purple|gray)."""
    stan = a["stan"] if a else ""
    if brak_linku:
        return "Wymaga wklejenia linku", "amber"
    if stan == st.WYSLANA:
        potw = bool(z and (z.get("potwierdzenie") or (z.get("dowod") or {}).get("potwierdzenie", {}).get("cytat")))
        return ("Wysłano i potwierdzono" if potw else "Wysłano"), "purple"
    if stan == st.WYSLANA_NIEPOTW:
        return "Wysłano (bez potwierdzenia)", "amber"
    if stan == st.W_WYSYLCE:
        return "Wysyłanie w toku", "blue"
    if stan == st.DO_WYSYLKI:
        return "Czeka na wysłanie", "blue"
    if stan == st.PROBA or (z and z.get("wynik") == st.PROBA):
        return "Próba zakończona", "green"
    if z and z.get("wynik") == st.ZATRZYMANA:
        return "Zatrzymano na formularzu", "amber"
    if form.get("system") and form.get("system") != "brak formularza":
        return "Zwiad zakończony", "green" if stan == st.CV_GOTOWE else "blue"
    return "Brak danych zwiadu", "gray"


def _opis_plikow(form: dict, wys: dict) -> str:
    if wys["cv_pdf"] and wys["list_pdf"]:
        return "CV (PDF) + List motywacyjny"
    if wys["cv_pdf"] and wys["list_pominiety"]:
        return "Tylko CV (PDF)"
    if wys["cv_pdf"]:
        return "CV (PDF)"
    werdykt = str(form.get("werdykt_kanalu") or "").upper()
    if "TYLKO CV" in werdykt:
        return "Tylko CV (PDF)"
    if "LIST" in werdykt:
        return "CV (PDF) + List"
    return "Po zwiadzie formularza"


def _opis_pol(form: dict, z: dict | None) -> str:
    dowod = (z or {}).get("dowod") or {}
    if dowod.get("pola"):
        pelne = sum(1 for p in dowod["pola"] if p.get("wartosc"))
        if z and z.get("wynik") in (st.WYSLANA, st.WYSLANA_NIEPOTW):
            return f"{pelne} / {len(dowod['pola'])} wysłanych"
        return f"{pelne} / {len(dowod['pola'])} wypełnionych"
    pola_form = form.get("pola") or []
    if pola_form:
        wym = sum(1 for p in pola_form if p.get("wymagane"))
        return f"{len(pola_form)} pól ({wym} wymaganych)" if wym else f"{len(pola_form)} pól"
    return "Nie uruchomiono"


def _cv_ma_rodo(kat: Path | None) -> bool:
    if not kat or not kat.is_dir():
        return False
    for nazwa in ("cv-dopasowane.md", "cv-dopasowane-en.md", "cv-dopasowane.html"):
        p = kat / nazwa
        if p.is_file():
            try:
                if cv_sklad._RX_RODO_TRESC.search(p.read_text(encoding="utf-8")):
                    return True
            except OSError:
                continue
    return False


def _opis_zgod(form: dict, z: dict | None, brak_linku, kat: Path | None = None) -> str:
    if brak_linku:
        return "Po dodaniu linku"
    pola_form = form.get("pola") or []
    zgody = [p for p in pola_form if p.get("kategoria") == "zgoda"]
    if zgody:
        if z and z.get("wynik") in (st.WYSLANA, st.WYSLANA_NIEPOTW):
            return "Potwierdzone"
        if len(zgody) == 1:
            return "Zgoda bieżąca"
        n = len(zgody)
        return f"{n} {liczebnik(n, 'zgoda', 'zgody', 'zgód')}"
    if _cv_ma_rodo(kat):
        return "Klauzula w CV"
    return "Brak w formularzu"


def _podpis_zrzutu(nazwa: str, domyslny: str, z: dict | None) -> str:
    if nazwa == "zrzut-po.png" and z and z.get("wynik") not in (st.WYSLANA, st.WYSLANA_NIEPOTW):
        return "Podsumowanie pól"
    return domyslny


def _karta_miniatury(url: str, podpis: str, opis_tip: str) -> str:
    tip = rama.atrybuty_podpowiedzi(opis_tip)
    return (
        f'<a class="thumb-card" href="{url}" target="_blank" rel="noopener" '
        f'aria-label="Powiększ zrzut: {escape(podpis, quote=True)}"{tip}>'
        '<div class="thumb-frame">\n'
        f'<img src="{url}" alt="{escape(podpis, quote=True)}" loading="lazy">\n'
        '<span class="thumb-zoom-pill">Powiększ</span>'
        "</div>"
        f'<div class="thumb-caption">{escape(podpis)}</div></a>'
    )


def _zrzut_zwiadu_url(kat: Path | None, form: dict, tab: int, wiersz: int) -> str:
    if not kat:
        return ""
    kandydaci = []
    if isinstance(form.get("zrzut"), str) and form["zrzut"].strip():
        kandydaci.append(form["zrzut"].strip())
    if NAZWA_ZRZUTU_ZWIADU not in kandydaci:
        kandydaci.append(NAZWA_ZRZUTU_ZWIADU)
    for nazwa in kandydaci:
        if sp.NAZWA_OBRAZU.match(nazwa) and ".." not in nazwa and (kat / "_zwiad" / nazwa).is_file():
            return f"teczka/{tab}/{wiersz}/_zwiad/{nazwa}"
    return ""


def _miniatury_html(form: dict, kat: Path | None, z: dict | None, tab: int, wiersz: int) -> str:
    tip_powieksz = "Kliknij zdjęcie, żeby otworzyć w pełnym rozmiarze w nowej karcie."
    url_zw = _zrzut_zwiadu_url(kat, form, tab, wiersz)
    karta_zw = (
        _karta_miniatury(url_zw, "Przed wysłaniem", "Zrzut strony formularza zapisany podczas zwiadu. " + tip_powieksz)
        if url_zw else ""
    )
    if z and kat:
        dowod = katalog_dowodu(kat, z)
        nazwy = [n for n in (dowod.iterdir() if dowod else []) if n.name.endswith(".png")]
        wybrane = [(n, _podpis_zrzutu(n, p, z)) for n, p in ZDJECIA if dowod and (dowod / n).is_file()] or (
            [("zrzut.png", "Zdjęcie ekranu z wysyłki")]
            if dowod and (dowod / "zrzut.png").is_file()
            else []
        )
        if wybrane:
            karty = [
                _karta_miniatury(f"teczka/{tab}/{wiersz}/_wysylka/{dowod.name}/{n}", podpis, tip_powieksz)
                for n, podpis in wybrane
            ]
            if karta_zw and [n for n, _ in wybrane] == ["zrzut-po.png"]:
                karty.insert(0, karta_zw)
            return '<div class="thumbs-grid">' + "\n".join(karty) + "</div>"
        if nazwy and not karta_zw:
            return '<p class="text-secondary cv-empty-note">Zdjęcia ekranu mają niespodziewane nazwy.</p>'
    if karta_zw:
        return f'<div class="thumbs-grid">{karta_zw}</div>'
    tip_po = rama.atrybuty_podpowiedzi("Podsumowanie pól zapisze się automatycznie po uruchomieniu próby formularza.")
    tip_przed = rama.atrybuty_podpowiedzi("Zrzut zapisze się automatycznie podczas zwiadu lub próby formularza.")
    return (
        '<div class="thumbs-grid">'
        f'<div class="thumb-empty" tabindex="0"{tip_przed}><strong>Przed wysłaniem</strong></div>'
        f'<div class="thumb-empty" tabindex="0"{tip_po}><strong>Podsumowanie pól</strong></div>'
        "</div>"
    )


def karta_formularza(
    w, o: dict, a: dict | None, kat: Path | None, z: dict | None, tab: int, wiersz: int, *, wybor_linku=None,
) -> str:
    """Karta „Formularz i próba” z parametrami formularza (system, obsługa, pliki, pola, zgody) i miniaturami 16:9."""
    form = _czytaj_formularz(kat)
    wys = op.pliki_wysylki_teczki(kat)
    brak_linku = wybor_linku or (obl.odczytaj(kat, str((a or {}).get("powod") or "")) if a and a["stan"] == st.CV_GOTOWE else None)
    system = _nazwa_systemu(o, form, wys, z, brak_linku)
    obsluga, ton = _stan_obslugi(a, z, form, brak_linku)
    pliki = _opis_plikow(form, wys)
    pola = _opis_pol(form, z)
    zgody = _opis_zgod(form, z, brak_linku, kat=kat)

    wiersze = [
        ("cpu", "Obsługa", obsluga, False),
        ("paperclip", "Pliki", pliki, False),
        ("check-square", "Pola", pola, True),
        ("lock", "RODO", zgody, False),
    ]

    spec_html = "".join(
        '<div class="form-spec-row">'
        f'<span class="form-spec-label">{ikona(ik, 14)}{escape(etyk)}</span>'
        f'<strong{" class=\"tabular\"" if tab_num else ""}>{escape(wart)}</strong></div>'
        for ik, etyk, wart, tab_num in wiersze
    )

    dowod = (z or {}).get("dowod") or {}
    uwaga_html = ""
    if (dowod.get("zatrzymanie") or {}).get("powod"):
        powod_z = str(dowod["zatrzymanie"]["powod"])[:200]
        uwaga_html = (
            f'<div class="inline-alert-box amber" tabindex="0"{rama.atrybuty_podpowiedzi(powod_z)}>'
            '<span class="status-icon-circle warn sm" aria-hidden="true">!</span>'
            f'<span><strong>Zatrzymano na formularzu</strong></span></div>'
        )
    elif z and z.get("potwierdzenie"):
        potw = str(z["potwierdzenie"])[:200]
        uwaga_html = (
            f'<div class="inline-alert-box purple" tabindex="0"{rama.atrybuty_podpowiedzi(potw)}>'
            '<span class="status-icon-circle ok sm" aria-hidden="true">✓</span>'
            '<span><strong>Potwierdzenie z poczty</strong></span></div>'
        )

    return (
        '<section class="cv-card" aria-label="Formularz i próba">'
        '<div class="card-head">'
        '<div class="card-title-row">'
        f'<span class="card-icon">{ikona("layout", 15)}</span>'
        '<h2 class="card-title">Formularz i próba</h2></div>'
        f'<span class="static-badge {ton}">{escape(system)}</span></div>'
        f'<div class="form-spec-list">{spec_html}</div>'
        f"{uwaga_html}"
        f"{_miniatury_html(form, kat, z, tab, wiersz)}"
        "</section>"
    )
