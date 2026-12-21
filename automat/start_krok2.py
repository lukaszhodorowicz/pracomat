"""Widok kroku „Czego szukasz” (krok 4 z 7, adres `/start/2`): wyłącznie okno rozmowy z asystentem, 1:1 z makietą
`cv-match-generator-fraz-2026-12-18/makieta-4-rozmowa.html`.

Komponent rozmowy Asystenta (dymki i awatary z `agent_oferty_wiadomosci`, pole pisania i style `agent_oferty.css`)
osadzony w karcie kroku. Pod pytaniem przyciski odpowiedzi: wybory jednokrotne wysyłają od razu, wielokrotne mają
„Gotowe”, wybrane są zaznaczone, a przycisk „napiszę” przenosi do pola pisania. Bez formularza, chipów ani tabel
ustawień: wszystko ustala rozmowa (`start_rozmowa`). Bez połączonego modelu krok pokazuje odesłanie do kroku „Model AI”.
Gdy asystent pisze, rozmowa odświeża się sama (`fragment/start/2`), a po odpowiedzi cały ekran (przyciski, „Dalej”).
"""

from __future__ import annotations

from html import escape

from automat import agent_oferty_wiadomosci as aw
from automat import odswiez
from automat import start_rozmowa as sr
from automat import start_rozmowa_koniec as rk
from automat import start_rozmowa_model as rm
from automat import start_rozmowa_pytania as rp
from automat import start_rozmowa_stan as rs
from automat import start_zapis as sz
from automat.ikony import ikona

ADRES_FRAGMENTU = "fragment/start/2"
CO_S = 2
POLE = "kr-rozmowa-tekst"
PODPIS = "Zna Twoje CV · ustawia szukanie ofert"
NIEZAPISANE = "Najpierw ustal z asystentem, czego szukasz, i kliknij „Zapisz” pod podsumowaniem. Potem przejdziesz dalej."
BEZ_SZUKANIA = "Najpierw ustal w kroku „Czego szukasz”, czego i gdzie szukać. Bez tego próba nie ma czego szukać."
URWANE = "Rozmowa urwała się, zanim asystent odpowiedział. Kliknij „Spróbuj jeszcze raz”."


def _naglowek() -> str:
    return (
        '<header class="cv-agent-head"><div class="cv-agent-identity">'
        f'<div class="cv-agent-icon-badge" aria-hidden="true">{ikona("assistant-ai", 21)}</div>'
        '<div class="cv-agent-title-wrap"><span class="cv-agent-title">Asystent cv-match</span>'
        f'<span class="kr-czat-pomoc">{escape(PODPIS)}</span></div></div></header>'
    )


def _chip(etykieta: str, *, wybrany: bool = False) -> str:
    klasa = "cv-agent-chip kr-wyb" if wybrany else "cv-agent-chip"
    return f'<span class="{klasa}">{"✓ " if wybrany else ""}{escape(etykieta)}</span>'


def _przycisk(etykieta: str, wartosc: str, *, wybrany: bool = False) -> str:
    klasa = "cv-agent-chip kr-wyb" if wybrany else "cv-agent-chip"
    return (
        f'<button type="submit" class="{klasa}" name="odp" value="{escape(wartosc, quote=True)}" formnovalidate>'
        f'{"✓ " if wybrany else ""}{escape(etykieta)}</button>'
    )


def _pisz(etykieta: str) -> str:
    return f'<label class="cv-agent-chip" for="{POLE}">{escape(etykieta)}</label>'


def _wiersz_aktywny(w: dict, wybor: dict) -> str:
    """Przyciski pytania czekającego na odpowiedź."""
    elementy = []
    for e, v in w["opcje"]:
        if v == rp.PISZ:
            elementy.append(_pisz(e))
        elif w["wiele"]:
            zazn = " checked" if v in (w.get("zaznaczone") or ()) else ""
            elementy.append(
                f'<label class="cv-agent-chip"><input type="checkbox" name="wyb.{escape(w["pole"], quote=True)}" '
                f'value="{escape(v, quote=True)}"{zazn}>{escape(e)}</label>'
            )
        else:
            elementy.append(_przycisk(e, f'{w["pole"]}={v}', wybrany=wybor.get(w["pole"]) == v))
    elementy += [_przycisk(e, f'{w["pole"]}={v}') for e, v in w["dodatkowe"]]
    return f'<div class="kr-guziki-wiersz">{"".join(elementy)}</div>'


def _wiersz_zamkniety(w: dict, wybrane: list[str]) -> str:
    """Przyciski pytania z odpowiedzią: wybrane zaznaczone, nic nie da się kliknąć."""
    elementy = [_chip(e, wybrany=v in wybrane) for e, v in [*w["opcje"], *w["dodatkowe"]]]
    return f'<div class="kr-guziki-wiersz">{"".join(elementy)}</div>'


def guziki(pytanie: dict, wybrane: list[str] | None, *, aktywne: bool = True) -> str:
    """Wiersze przycisków pod pytaniem; `wybrane` None i `aktywne` True = pytanie czeka na odpowiedź."""
    wiersze = pytanie["wiersze"]
    if wybrane is None and aktywne:
        html = "".join(_wiersz_aktywny(w, pytanie.get("wybor") or {}) for w in wiersze)
        if any(w["wiele"] for w in wiersze):
            html += f'<div class="kr-guziki-wiersz">{_przycisk("Gotowe", "gotowe")}</div>'
    else:
        zazn = wybrane if wybrane is not None else [
            *(str(v) for v in (pytanie.get("wybor") or {}).values()),
            *(str(v) for w in wiersze for v in (w.get("zaznaczone") or ())),
        ]
        html = "".join(_wiersz_zamkniety(w, zazn) for w in wiersze)
        if any(w["wiele"] for w in wiersze):
            html += f'<div class="kr-guziki-wiersz">{_chip("Gotowe")}</div>'
    return f'<div class="kr-guziki">{html}</div>'


def _stan(r: dict, kon, *, aktywne: bool = True) -> str:
    if r["pisze"] and rm.trwa(kon):
        kropki = '<span class="cv-agent-typing-dots">' + '<span class="cv-agent-typing-dot"></span>' * 3 + "</span>"
        return f'<div class="kr-stan" role="status">{kropki}Asystent pisze…</div>'
    blad = r["blad"] or (URWANE if r["pisze"] else "")
    if blad:
        ponow = (
            '<button type="submit" class="cv-agent-chip" name="akcja" value="ponow" formnovalidate>'
            "Spróbuj jeszcze raz</button>"
            if aktywne
            else ""
        )
        return f'<div class="kr-stan" role="alert">{escape(blad)}{ponow}</div>'
    return ""


def log(kon, r: dict, *, aktywne: bool = True) -> str:
    """Wnętrze dziennika rozmowy: dymki, przyciski pod pytaniami i wskaźnik „Asystent pisze…” albo błąd."""
    czesci = []
    for m in r["wiadomosci"]:
        czesci.append(aw.dymki([m]))
        if m.get("pytanie"):
            czesci.append(guziki(m["pytanie"], m.get("wybrane"), aktywne=aktywne))
    czesci.append(_stan(r, kon, aktywne=aktywne))
    return "".join(czesci) + '<span id="kr-rozmowa-koniec"></span>'


def pisze(kon, r: dict | None) -> bool:
    return bool(r and r["pisze"] and rm.trwa(kon))


def _brak_modelu_tresc(blad: str) -> str:
    return (
        '<div class="kr-czat-brak"><div class="callout-box amber" role="note">'
        f'{ikona("wizard-alert-circle", 18, grubosc=2.2)}<span>{escape(blad)}</span></div>'
        '<a class="cv-btn-outline cv-btn-sm" href="start/3">Przejdź do kroku „Model AI”</a></div>'
    )


def _brak_modelu(blad: str) -> str:
    return f'<div class="cv-card">{_brak_modelu_tresc(blad)}</div>'


def render(w) -> str:
    """Karta kroku: okno rozmowy albo odesłanie do logowania modelu (zapisaną rozmowę widać, ale bez modelu nic nie jest aktywne).

    Zepsuty plik danych albo ustawień szukania to `us.BladPliku` (strona kroku pokazuje komunikat): rozmowa i tak by go nie zapisała.
    """
    sz.wczytaj(w.kon, "K", "C")
    r = rs.wczytaj(w.kon)
    blad = sr.blad_modelu(w.kon)
    if not (r and r["wiadomosci"]):
        if blad:
            return _brak_modelu(blad)
        if w.aktywna:
            sr.rozpocznij(w.kon)
        r = rs.wczytaj(w.kon) or rs.nowa()
    odsw = odswiez.atrybuty(ADRES_FRAGMENTU, CO_S) if (not blad and pisze(w.kon, r)) else ""
    aktywne = w.aktywna and not blad
    if blad:
        stopka = f'<div class="cv-agent-footer">{_brak_modelu_tresc(blad)}</div>'
    else:
        wyl = " disabled" if not w.aktywna else ""
        stopka = (
            '<div class="cv-agent-footer"><div class="cv-agent-composer">'
            f'<textarea class="cv-agent-textarea" id="{POLE}" name="tekst" rows="1" maxlength="1000" '
            f'placeholder="Kliknij przycisk albo napisz odpowiedź…" aria-label="Napisz odpowiedź"{wyl}></textarea>'
            f'<button type="submit" class="cv-agent-send" name="akcja" value="napisz" formnovalidate{wyl}>'
            f'<span>Wyślij</span>{ikona("send", 14, grubosc=2.4)}</button></div></div>'
        )
    nr = f'<input type="hidden" name="nr" value="{rs.wersja(r)}">'  # odpowiedź dotyczy tej wersji rozmowy
    return (
        f'<div class="cv-card kr-czat-karta">{nr}<div class="cv-agent kr-czat"><div class="cv-agent-shell">'
        f"{_naglowek()}"
        f'<div class="cv-agent-log" role="log" aria-live="polite" id="kr-rozmowa"{odsw}>{log(w.kon, r, aktywne=aktywne)}</div>'
        f"{stopka}"
        "</div></div></div>"
    )


def fragment(w) -> dict:
    """Dziennik rozmowy, póki asystent pisze; po odpowiedzi albo utracie modelu odświeża się cały ekran (przyciski, stopka)."""
    r = rs.wczytaj(w.kon) or rs.nowa()
    blad = sr.blad_modelu(w.kon)
    if not blad and pisze(w.kon, r):
        return {"html": log(w.kon, r, aktywne=w.aktywna), "dalej": True}
    return {"html": log(w.kon, r, aktywne=w.aktywna and not blad), "dalej": False, "odswiez_ekran": True}


def obsluz(w, pola: dict) -> str:
    """POST rozmowy (przycisk, „Gotowe”, „Wyślij”, „Spróbuj jeszcze raz”); zwraca komunikat błędu albo pusty napis.

    Przycisk i pisana odpowiedź niosą wersję rozmowy z ekranu (`nr`): odpowiedź z innego okna albo starego ekranu
    (np. „Dodaj mimo to” pod sporem, który w międzyczasie zastąpiła nowa prośba) jest odrzucana i niczego nie zmienia.
    """
    if blad := sr.blad_modelu(w.kon):
        return blad
    akcja = (pola.get("akcja") or [""])[-1]
    if akcja == "ponow":
        sr.ponow(w.kon)
        return ""
    nr = (pola.get("nr") or [""])[-1]  # bez wersji (stary ekran) odpowiedź też jest nieaktualna
    if akcja == "napisz":
        return sr.napisz(w.kon, (pola.get("tekst") or [""])[-1], nr)
    return sr.kliknij(w.kon, pola, nr)


def czy_akcja(pola: dict) -> bool:
    """Czy POST kroku to ruch w rozmowie (a nie „Dalej” ani „Wstecz”)."""
    return bool(pola.get("akcja") or pola.get("odp"))


def post(w, pola: dict) -> tuple[str, str]:
    """(komunikat błędu, adres po POST): ruch w rozmowie wraca na jej koniec, „Dalej” po zapisie idzie do kroku 4."""
    from automat import start_stan as ss

    if czy_akcja(pola):
        return obsluz(w, pola), "2#kr-rozmowa-koniec"
    if sr.spor_otwarty(w.kon):
        return rk.SPOR, ""
    if not sr.zapisano(w.kon):
        return NIEZAPISANE, ""
    ss.oznacz(w.kon, sr.KROK)
    ss.zapamietaj_krok(w.kon, ss.nastepny(sr.KROK))
    return "", str(ss.nastepny(sr.KROK))
