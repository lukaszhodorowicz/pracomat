"""Elementy ekranu Teczka oferty: kanał wysyłki, statyczna plakietka stanu i 6-etapowy pasek postępu."""

from __future__ import annotations

import datetime
import json
from html import escape
from pathlib import Path

from automat import odswiez, postep_pisania, rama
from automat import oferty_filtry as of
from automat import oferty_karta as k
from automat import oferty_magazyn as om
from automat import stan as st
from automat import stan_oferty_etapy
from automat import stan_oferty_opis as opis_stanu
from automat import oferta_naglowek_wymogi as onw
from automat.ikony import ikona
from automat.oferta_podglad import pliki_wysylki_teczki
from automat.oferta_wymogi import blok_wymogow as blok_wymogow  # noqa: F401 — część interfejsu ekranu oferty
from automat.strona_karty import NAZWY_PORTALI

NAZWY_SYSTEMOW = {
    "pracuj": f"formularz {NAZWY_PORTALI['pracuj']}",
    "linkedin": f"formularz {NAZWY_PORTALI['linkedin']}",
    "ashby": "formularz Ashby",
    "lever": "formularz Lever",
    "greenhouse": "formularz Greenhouse",
    "workday": "formularz Workday",
    "smartrecruiters": "formularz SmartRecruiters",
    "recruitee": "formularz Recruitee",
    "teamtailor": "formularz Teamtailor",
    "bamboohr": "formularz BambooHR",
    "personio": "formularz Personio",
    "justjoin": f"formularz {NAZWY_PORTALI['justjoin']}",
    "nofluffjobs": f"formularz {NAZWY_PORTALI['nofluffjobs']}",
    "rocketjobs": f"formularz {NAZWY_PORTALI['rocketjobs']}",
}

_TON_PLAKIETKI = {
    "bg-green-lt": "green",
    "bg-yellow-lt": "amber",
    "bg-azure-lt": "blue",
    "bg-blue-lt": "blue",
    "bg-purple-lt": "purple",
    "bg-red-lt": "red",
    "bg-secondary-lt": "gray",
}

_ETAP_STAN_OPIS = {
    "gotowe": "Zakończono",
    "trwa": "W trakcie",
    "decyzja": "Czeka na Twoją decyzję",
    "blad": "Wymaga uwagi / błąd",
    "czeka": "Oczekuje",
}


def ton_plakietki(klasa_znaczka: str) -> str:
    """Zamienia klasę plakietki ze `stan_oferty_opis` na ton semantyczny `.static-badge`."""
    return _TON_PLAKIETKI.get(str(klasa_znaczka or "").strip(), "gray")


def _format_system(nazwa: str) -> str:
    n = str(nazwa or "").strip()
    if not n:
        return ""
    if n.lower().startswith("formularz"):
        return n
    return NAZWY_SYSTEMOW.get(n.lower(), f"formularz {n}")


def kanal_wysylki(o: dict, kat: Path | None, z: dict | None) -> str:
    """Nazwa kanału wysyłki do nagłówka oferty (z `do-wysylki.json`, `formularz.json`, zadania wysyłki albo `kanal_url`)."""
    wys = pliki_wysylki_teczki(kat)
    if wys["kanal"]:
        return "Brak linku do wysyłki" if (wys["kanal"] == "brak formularza" and not wys["kanal_url"]) else wys["kanal"]
    if kat and (kat / "formularz.json").is_file():
        try:
            f = json.loads((kat / "formularz.json").read_text(encoding="utf-8"))
            if isinstance(f, dict) and f.get("system"):
                return _format_system(f["system"])
        except (OSError, ValueError):
            pass
    if z and z.get("system"):
        return _format_system(z["system"])
    if o.get("kanal"):
        return _format_system(o["kanal"])
    if o.get("kanal_url"):
        return _format_system(of.nazwa_portalu(of.portal({"url": o["kanal_url"]})))
    return ""


def plakietka_stanu(
    o: dict,
    a: dict | None,
    z: dict | None,
    klucz: str | None,
    dzis: datetime.date,
    *,
    kat: Path | None = None,
    kroki: list[dict] | None = None,
    kon=None,
    zlecone: bool = False,
    wybor_linku=None,
) -> tuple[str, str]:
    """(HTML statycznej plakietki stanu do nagłówka, HTML szczegółowej linii stanu `<p class="r-state">`)."""
    if nadpisana := onw.plakietka(onw.stan_naglowka(o, a, zlecone=zlecone)):
        return nadpisana
    if a and a["stan"] not in (st.NOWA, st.POMINIETA):
        d = opis_stanu.opisz(
            a["stan"],
            str(a.get("powod") or ""),
            kroki,
            kat,
            o=o,
            z=z,
            dzis=dzis,
            zmieniono=str(a.get("zmieniono") or ""),
        )
        bez_linii = d.krok_kanal or a["stan"] in (st.DECYZJA, st.WYSLANA) or (a["stan"] == st.CV_GOTOWE and not d.brak_linku)
        linia = "" if bez_linii else k.stan_html(a, z, dzis, kat=kat)[0]
        if wybor_linku is not None:
            ton, etykieta = "amber", wybor_linku.plakietka_naglowka
        else:
            ton = ton_plakietki(d.klasa_znaczka)
            etykieta = "CV gotowe do wysyłki" if (a["stan"] == st.CV_GOTOWE and not d.brak_linku) else d.znaczek
        return (
            f'<span class="static-badge {ton} cv-state-badge">{escape(etykieta)}</span>',
            linia,
        )
    if klucz == "pominiete" or (a and a["stan"] == st.POMINIETA):
        d = opis_stanu.opisz(st.POMINIETA, o=o, klucz=klucz)
        powod_txt = str((a or {}).get("powod") or o.get("powod") or "")
        powod = escape(k.powod(powod_txt))
        ton = ton_plakietki(d.klasa_znaczka)
        return (
            f'<span class="static-badge {ton} cv-state-badge">{escape(d.znaczek)}</span>',
            f'<p class="r-state">{ikona("info-circle", 16)}Pominięta przez automat: {powod}</p>',
        )
    if not klucz and om.zajeta(o):
        d = opis_stanu.opisz(st.NOWA, o=o, dzis=dzis)
        ton = ton_plakietki(d.klasa_znaczka)
        return (
            f'<span class="static-badge {ton} cv-state-badge">{escape(d.znaczek)}</span>',
            f'<p class="r-state">{ikona(d.ikona, 16)}{escape(d.co_sie_stalo or d.znaczek)}</p>',
        )
    slowo = om.ocena_oferty(o, kon) if o.get("triaz") else ""
    if slowo == "Poniżej progu":
        return "", ""
    if slowo:
        ton = "green" if slowo == "Pasuje" else ("amber" if slowo == "Do potwierdzenia" else "gray")
        return f'<span class="static-badge {ton} cv-state-badge">{escape(slowo)}</span>', ""
    return "", ""


def _etapy_potoku(w, a: dict | None, o: dict, kat: Path | None, z: dict | None) -> list[tuple[str, str]]:
    """6 etapów paska kroków z danych oferty i historii kroków: [(nazwa, 'gotowe'|'trwa'|'blad'|'czeka'|'decyzja')]."""
    stan = a["stan"] if a else ""
    powod = str((a or {}).get("powod") or "")
    mapa = {k["krok"]: k for k in postep_pisania.kroki(w.s, o["tab"], o["id"])} if a else {}
    return stan_oferty_etapy.etapy_potoku(stan, powod, mapa, o, kat, z)


def _pozycje_z_etapow(etapy: list[tuple[str, str, str]]) -> str:
    pozycje = []
    for i, (nazwa, stan, meta) in enumerate(etapy, 1):
        znak = {"gotowe": "✓", "trwa": "▶", "blad": "✗", "decyzja": "!", "czeka": str(i)}[stan]
        prev_done = i > 1 and etapy[i - 2][1] == "gotowe" and stan == "czeka"
        kl = f"step-item cv-step is-{stan}" + (" prev-done" if prev_done else "")
        opis_kroku = meta or _ETAP_STAN_OPIS.get(stan, stan)
        tip = rama.atrybuty_podpowiedzi(f"{nazwa} · {opis_kroku}")
        pozycje.append(
            f'<li class="{kl}" tabindex="0"{tip} data-tooltip-title="{escape(nazwa, quote=True)}">'
            f'<span class="step-circle cv-step-dot" aria-hidden="true">{znak}</span>'
            f'<span class="step-name">{escape(nazwa)}</span></li>'
        )
    return "".join(pozycje)


def pozycje_krokow(w, a: dict | None, o: dict, kat: Path | None, z: dict | None, *, zlecone: bool = False) -> str:
    """Pozycje `<li>` paska 6 etapów potoku (wnętrze `<ol aria-label="Kroki">`)."""
    etapy, _ = onw.dopasuj_etapy(_etapy_potoku(w, a, o, kat, z), onw.stan_naglowka(o, a, zlecone=zlecone))
    return _pozycje_z_etapow(etapy)


def _podsumowanie_etapow(etapy: list[tuple[str, str, str]]) -> tuple[str, str]:
    gotowe = sum(1 for _, s, _ in etapy if s == "gotowe")
    razem = len(etapy)
    if any(s == "blad" for _, s, _ in etapy):
        return f"{gotowe} / {razem} · Wstrzymane", "amber"
    if any(s == "decyzja" for _, s, _ in etapy):
        return f"{gotowe} / {razem} · Czeka na decyzję", "amber"
    if any(s == "trwa" for _, s, _ in etapy):
        return f"{gotowe} / {razem} · W trakcie", "blue"
    if gotowe == razem:
        return f"{razem} / {razem} · Wysłane", "purple"
    if gotowe == razem - 1:
        return f"{gotowe} / {razem} · Gotowe", "green"
    return f"{gotowe} / {razem}", "gray"


def wnetrze_paska_krokow(
    w, a: dict | None, o: dict, kat: Path | None, z: dict | None, *, zlecone: bool = False, wybor_linku=None,
) -> str:
    """Nagłówek z plakietką podsumowania i lista `<ol aria-label="Kroki">` (odświeżane razem przez `oferta-kroki`)."""
    nag = onw.stan_naglowka(o, a, zlecone=zlecone)
    etapy, nadpisane = onw.dopasuj_etapy(_etapy_potoku(w, a, o, kat, z), nag)
    podsum, ton = nadpisane if nadpisane else _podsumowanie_etapow(etapy)
    szczegoly = ""
    if a and (trwa := postep_pisania.aktywny(w.s, o["tab"], o["id"])):
        szczegoly = (
            '<p class="cv-head-note"><span class="spinner-border spinner-border-sm" '
            'role="status" aria-label="krok w toku"></span> '
            f'{escape(trwa["nazwa"])} · {escape(postep_pisania.szczegoly(trwa, w.kon))}</p>'
        )
    elif not nadpisane and a and a["stan"] in postep_pisania.W_TOKU and ton == "amber":
        podsum, ton = f'{sum(s == "gotowe" for _, s, _ in etapy)} / {len(etapy)} · W trakcie', "blue"
    elif not nadpisane and wybor_linku is not None and not postep_pisania.w_toku(w.s, a):
        etapy = [
            (nazwa, stan_e, wybor_linku.meta_zwiadu if nazwa == "Zwiad formularza" else meta_e)
            for nazwa, stan_e, meta_e in etapy
        ]
        podsum, ton = wybor_linku.podsumowanie_krokow
    return (
        '<div class="stepper-head">'
        "<span><strong>Postęp przygotowania</strong></span>"
        f'<span class="static-badge {ton} tabular">{escape(podsum)}</span></div>'
        f'<ol class="stepper-list cv-steps" aria-label="Kroki">{_pozycje_z_etapow(etapy)}</ol>{szczegoly}'
    )


def pasek_krokow(
    w, a: dict | None, o: dict, kat: Path | None, z: dict | None, *, zlecone: bool = False, wybor_linku=None,
) -> str:
    """Pasek 6 etapów w stopce karty nagłówka (`<ol aria-label="Kroki">` + plakietka podsumowania)."""
    zywy = (
        odswiez.atrybuty_stanu(o["tab"], o["id"], "oferta-kroki")
        if o.get("tab") is not None and o.get("id") is not None
        else ""
    )
    return (
        f'<div class="stepper-wrap cv-steps-wrap" aria-label="Postęp przygotowania oferty"{zywy}>'
        f"{wnetrze_paska_krokow(w, a, o, kat, z, zlecone=zlecone, wybor_linku=wybor_linku)}"
        "</div>"
    )
