"""Wiadomości agenta w panelu, zapisanym podglądzie i zapytaniu do modelu."""

import re
from hashlib import sha256
from html import escape
from itertools import groupby

from automat import obca_tresc as obca
from automat import oferty_stan
from automat.ikony import ikona

_ETYKIETY_STANOW = dict(oferty_stan.OPCJE)


def awatar(uzytkownik: bool) -> str:
    """Awatar przy wypowiedzi: ikona człowieka przy użytkowniku, sympatyczne AI przy asystencie."""
    if uzytkownik:
        return (
            '<div class="cv-agent-avatar is-user" aria-hidden="true" '
            f'data-tooltip="Ty" data-tooltip-pos="top">{ikona("assistant-user", 18)}</div>'
        )
    return (
        '<div class="cv-agent-avatar is-assistant" aria-hidden="true" '
        f'data-tooltip="Asystent AI" data-tooltip-pos="top">{ikona("assistant-ai", 21)}</div>'
    )


def _akapity(tekst: str) -> str:
    bloki = []
    for akapit in re.split(r"\n[ \t]*\n", tekst.strip()):
        for lista, wiersze in groupby(akapit.splitlines(), lambda wiersz: wiersz.startswith("- ")):
            if lista:
                elementy = "".join(f"<li>{escape(wiersz[2:])}</li>" for wiersz in wiersze)
                bloki.append(f"<ul>{elementy}</ul>")
            else:
                tresc = "<br>".join(escape(wiersz) for wiersz in wiersze)
                bloki.append(f"<p>{tresc}</p>")
    return "".join(bloki)


def _krotka_ocena(ocena: str) -> str:
    tekst = str(ocena or "").strip()
    if not tekst:
        return ""
    m = re.match(r"(\d{1,3}%)", tekst)
    return m.group(1) if m else tekst[:24]


def _linki(oferty: list[dict]) -> str:
    karty = []
    for o in oferty:
        ident = o.get("id", "")
        if not (isinstance(ident, str) and re.fullmatch(r"[0-9]+/[0-9]+", ident)):
            continue
        tytul = str(o.get("tytul") or ident).strip()
        firma = str(o.get("firma") or "").strip()
        ocena = _krotka_ocena(o.get("ocena") or "")
        zrodlo = str(o.get("zrodlo") or "").strip()
        stan_klucz = str(o.get("stan") or "").strip()
        stan_opis = _ETYKIETY_STANOW.get(stan_klucz, "")
        stopka = " · ".join(c for c in (zrodlo, stan_opis) if c)
        firma_html = f"<span>{escape(firma)}</span>" if firma else ""
        ocena_html = f'<span class="cv-agent-offer-score">{escape(ocena)}</span>' if ocena else ""
        karty.append(
            f'<a href="oferta/{ident}" class="cv-agent-offer-card" '
            f'data-tooltip="Otwórz teczkę oferty {ident}" data-tooltip-pos="top">'
            '<span class="cv-agent-offer-top">'
            f'<span class="cv-agent-offer-company">{firma_html}'
            f'<span class="cv-agent-offer-id">{ident}</span></span>'
            f"{ocena_html}</span>"
            f'<span class="cv-agent-offer-title">{escape(tytul)}</span>'
            '<span class="cv-agent-offer-foot">'
            f'<span>{escape(stopka)}</span>'
            '<span class="cv-agent-offer-open">Otwórz →</span></span></a>'
        )
    return '<div class="cv-agent-offer-refs">' + "".join(karty) + "</div>" if karty else ""


def dymki(rozmowa: list[dict]) -> str:
    bloki = []
    for m in rozmowa:
        rola = m["rola"]
        uzytkownik = rola == "Ty"
        klasa = " cv-agent-ty" if uzytkownik else ""
        linki = _linki(m.get("oferty") or [])
        dymek = (
            f'<div class="cv-agent-dymek{klasa}">'
            f'<span class="sr-only">{escape(rola)}</span>'
            f'{_akapity(m["tekst"])}{linki}</div>'
        )
        if uzytkownik:
            bloki.append(f'<div class="cv-agent-row is-user">{dymek}{awatar(True)}</div>')
        else:
            bloki.append(f'<div class="cv-agent-row is-assistant">{awatar(False)}{dymek}</div>')
    return "".join(bloki)


def zapisana_rozmowa(rozmowa: list[dict]) -> str:
    if not rozmowa:
        return ""
    return (
        '<section class="card" id="agent">'
        '<div class="card-header cv-card-head"><h2 class="card-title cv-card-title">'
        'Rozmowa z agentem</h2></div>'
        f'<div class="cv-agent-log">{dymki(rozmowa)}</div></section>'
    )


def _opakuj_stale(tekst: str, zrodlo: str) -> str:
    # Granice nadal usuwa się z danych w obca.opakuj. Stabilny znacznik zachowuje identyczny prefiks.
    znacznik = sha256(tekst.encode("utf-8")).hexdigest()[:12]
    return obca.opakuj(tekst, zrodlo, znacznik=znacznik)


def do_modelu(ogloszenie: str, rozmowa: list[dict], pytanie: str, limit: int) -> list[dict]:
    pary = []
    rozmiar = 0
    i = len(rozmowa)
    while i >= 2:
        pyt, odp = rozmowa[i - 2:i]
        if (pyt["rola"], odp["rola"]) != ("Ty", "Agent"):
            i -= 1
            continue
        pytanie_stare = _opakuj_stale(pyt["tekst"], "wcześniejsze pytanie")
        odpowiedz_stara = _opakuj_stale(odp["tekst"], "wcześniejsza odpowiedź")
        rozmiar += len(pytanie_stare) + len(odpowiedz_stara)
        if rozmiar > limit:
            break
        pary.append((pytanie_stare, odpowiedz_stara))
        i -= 2

    wiadomosci = [{"role": "user", "content": _opakuj_stale(ogloszenie, "ogłoszenie o pracę")}]
    for pyt, odp in reversed(pary):
        wiadomosci.extend((
            {"role": "user", "content": pyt},
            {"role": "assistant", "content": odp},
        ))
    wiadomosci.append({"role": "user", "content": pytanie})
    return wiadomosci
