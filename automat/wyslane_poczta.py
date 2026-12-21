"""Pigułka sprawdzania poczty na ekranie Wysłane: wyświetlanie czasu, POST `/wyslane/sprawdz-poczte` i odświeżanie fragmentu."""

from __future__ import annotations

import datetime
import hmac
from html import escape

from automat import odswiez, powrot, rama, stan as st, strona
from automat import stan_poczty as sp
from automat.harmonogram import STREFA
from automat.ikony import ikona
from automat.magazyn import ZRODLO_STRONA
from automat.strona_cykl import MIESIACE_SKROT
from automat.strona_widok import Widok

CO_SPRAWDZENIE_POCZTY = 3  # sekundy między odpytaniami fragmentu pigułki podczas sprawdzania na Macu
TIP_PRZYCISK = "Sprawdź skrzynkę teraz, aby odświeżyć potwierdzenia i odpowiedzi firm."
KOMUNIKAT_NIEUSTAWIONE = "Mac nie ma ustawionego sprawdzania poczty"


def formatuj_czas_sprawdzenia(iso: str, dzis: datetime.date) -> str:
    """Formatuje czas ostatniego udanego sprawdzenia jak w makiecie: `dziś, 06:00`, `wczoraj, 18:15` albo `6 gru, 06:00`."""
    try:
        t = datetime.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    if t.tzinfo is not None:
        t = t.astimezone(STREFA)
    dzien = t.date()
    if dzien == dzis:
        return f"dziś, {t:%H:%M}"
    if dzien == dzis - datetime.timedelta(days=1):
        return f"wczoraj, {t:%H:%M}"
    return f"{dzien.day} {MIESIACE_SKROT[dzien.month - 1]}, {t:%H:%M}"


def pigulka_poczty_dane(w: Widok, wroc: str = "wyslane") -> tuple[str, str, str, bool]:
    """Zwraca `(klasa_css, tresc_tooltipu, wnetrze_html, czy_trwa)` dla pigułki `#mailStatusPill`."""
    stan = sp.SprawdzaniePoczty(w.s).podsumowanie(w.kon)
    trwa = bool(stan["trwa"])
    nieustawione = stan["mac_ustawione"] is False and not trwa
    czas = formatuj_czas_sprawdzenia(stan["ostatnie_udane"], w.dzis_warszawa) if stan["ostatnie_udane"] else ""
    ostatnie = stan["ostatnie"] or {}
    blad = (ostatnie.get("wynik") == sp.WYNIK_BLAD) and not trwa
    komunikat = stan["komunikat"]

    stan_atryb = "nieustawione" if nieustawione else ("blad" if blad else "")

    if nieustawione:
        tresc_tekst = f"<span>{KOMUNIKAT_NIEUSTAWIONE}</span>"
        szczegol = f" {komunikat}" if komunikat and KOMUNIKAT_NIEUSTAWIONE not in komunikat else ""
        poprzednio = f" Ostatnie udane sprawdzenie: {czas}." if czas else ""
        tip = (
            f"{KOMUNIKAT_NIEUSTAWIONE}.{szczegol}{poprzednio} "
            "Ustaw polecenie odświeżania migawki i ścieżkę pliku dump.jsonl w konfiguracji na Macu."
        )
        przycisk = ""
    else:
        if czas:
            tresc_tekst = f'<span>Poczta sprawdzona <strong id="mailCheckTime">{escape(czas)}</strong></span>'
        elif stan["w_toku"]:
            tresc_tekst = '<span>Poczta: <strong id="mailCheckTime">sprawdzam na Macu</strong></span>'
        elif trwa:
            tresc_tekst = '<span>Poczta: <strong id="mailCheckTime">czeka na Maca</strong></span>'
        elif blad:
            tresc_tekst = '<span>Poczta: <strong id="mailCheckTime">błąd sprawdzenia</strong></span>'
        else:
            tresc_tekst = '<span>Poczta: <strong id="mailCheckTime">jeszcze nie sprawdzono</strong></span>'

        if stan["w_toku"]:
            tip = "Mac właśnie sprawdza skrzynkę — szuka potwierdzeń wysyłki i odpowiedzi firm."
        elif trwa:
            tip = "Zlecenie czeka na najbliższy bieg na Macu — szuka potwierdzeń wysyłki i odpowiedzi firm."
        elif blad and komunikat:
            tip = f"Ostatnie sprawdzenie poczty nie udało się: {komunikat}."
        else:
            tip = "Sprawdzanie skrzynki na Macu szuka potwierdzeń wysyłki i odpowiedzi firm."

        if trwa:
            przycisk = (
                '<button type="button" class="mail-refresh-btn spinning" id="btnCheckMail" disabled'
                f'{rama.atrybuty_podpowiedzi("Sprawdzanie skrzynki jest już w toku.", "bottom")}>'
                f'{ikona("rotate-cw", 12)}<span>Sprawdzam…</span></button>'
            )
        elif not w.aktywna:
            przycisk = (
                '<button type="button" class="mail-refresh-btn" id="btnCheckMail" disabled'
                f'{rama.atrybuty_podpowiedzi("W podglądzie nie można sprawdzić poczty.", "bottom")}>'
                f'{ikona("rotate-cw", 12)}<span>Sprawdź</span></button>'
            )
        else:
            cel_wroc = wroc if wroc.partition("?")[0] == "wyslane" else "wyslane"
            przycisk = (
                '<form method="post" action="wyslane/sprawdz-poczte" class="mail-refresh-form">'
                f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
                f'<input type="hidden" name="wroc" value="{escape(cel_wroc, quote=True)}">'
                '<button type="submit" class="mail-refresh-btn" id="btnCheckMail"'
                f'{rama.atrybuty_podpowiedzi(TIP_PRZYCISK, "bottom")}>'
                f'{ikona("rotate-cw", 12)}<span>Sprawdź</span></button></form>'
            )

    wnetrze = f'{ikona("clock", 14)}{tresc_tekst}{przycisk}'
    return stan_atryb, tip, wnetrze, trwa


def pigulka_poczty(w: Widok, wroc: str = "wyslane") -> str:
    """Cały element `.mail-status-pill` do prawej części górnego paska ekranu Wysłane."""
    stan_atryb, tip, wnetrze, trwa = pigulka_poczty_dane(w, wroc)
    odsw = odswiez.atrybuty("fragment/pasek/wyslane", CO_SPRAWDZENIE_POCZTY) if trwa else ""
    stan_html = f' data-stan="{stan_atryb}"' if stan_atryb else ""
    return (
        f'<div class="mail-status-pill" id="mailStatusPill"{stan_html} tabindex="0"'
        f'{rama.atrybuty_podpowiedzi(tip, "bottom")}{odsw}>{wnetrze}</div>'
    )


def fragment_paska(w: Widok) -> dict:
    """JSON dla `/<token>/fragment/pasek/wyslane`: odświeża pigułkę na żywo i tabelę po zakończeniu skanu."""
    stan_atryb, tip, wnetrze, trwa = pigulka_poczty_dane(w)
    return {
        "html": wnetrze,
        "dalej": trwa,
        "stan_poczty": stan_atryb,
        "podpowiedz": tip,
        "odswiez_ekran": not trwa,
    }


def obsluz_post(kon, s: st.Stan, pola: dict) -> tuple[int, str, str]:
    """Obsługuje POST `/wyslane/sprawdz-poczte`: kolejkuje zlecenie w `stan.db` albo zwraca 409, gdy Mac nie ma konfiguracji."""
    if not hmac.compare_digest(pola.get("znacznik", ""), strona.znacznik(kon["strona.token"])):
        return 403, "zły znacznik formularza", ""
    poczta = sp.SprawdzaniePoczty(s)
    pod = poczta.podsumowanie(kon)
    if pod["mac_ustawione"] is False:
        return 409, f"{KOMUNIKAT_NIEUSTAWIONE}.", ""
    poczta.zlec(ZRODLO_STRONA)
    cel = powrot.bezpieczny(pola.get("wroc"))
    if cel.partition("?")[0] != "wyslane":
        cel = "wyslane"
    return 303, "ok", cel


def fragment_po_sprawdzeniu(w: Widok, adres_ekranu: str) -> str:
    """Fragment HTML zwracany dla POST `/wyslane/sprawdz-poczte` z `X-Fragment: 1`."""
    from automat import serwer_fragmenty, wyslane_ekran  # noqa: PLC0415

    _, zap = serwer_fragmenty._rozbij_adres(adres_ekranu if adres_ekranu != "__brak__" else "wyslane")
    html = wyslane_ekran.strona(w, zap)
    return serwer_fragmenty.wytnij_wiele(html, "mailStatusPill", "cv-wyslane")


def fragment_po_akcji(w: Widok, seg: list[str], pola: dict, adres_ekranu: str) -> str:
    """Fragment HTML dla `X-Fragment: 1` po POST `/klik`, `/wyslane/stan` albo `/wyslane/sprawdz-poczte`."""
    from automat import serwer_fragmenty  # noqa: PLC0415

    if seg == ["wyslane", "sprawdz-poczte"]:
        return fragment_po_sprawdzeniu(w, adres_ekranu)
    return serwer_fragmenty.fragment_po_kliku(w, pola, adres_ekranu)


def obsluz_wyslane_post(kon, s: st.Stan, seg: list[str], pola: dict) -> tuple[int, str, str]:
    """Wspólny punkt obsługi POST dla `/wyslane/stan` oraz `/wyslane/sprawdz-poczte`."""
    from automat import stan_odpowiedzi  # noqa: PLC0415

    if seg == ["wyslane", "sprawdz-poczte"]:
        return obsluz_post(kon, s, pola)
    return stan_odpowiedzi.obsluz_post(kon, s, pola)
