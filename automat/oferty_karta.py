"""Karta oferty w wyglądzie projektu ze Stitcha i przyciski akcji: te same formularze POST `klik` co dziś, nowe etykiety.

Nazwy przycisków bez zmian (`strona_karty.WYGLAD`); opisy, zdania o stanie i powody pominięcia jako zwykłe etykiety
bez pierwszej osoby. Każdy tekst z danych przechodzi przez `escape`. Karta nie zna bazy: dostaje gotową ofertę
(`tab`, `id`, tytuł, firma, adres, miejsce, tryb, wynagrodzenie, portal, dzień znalezienia) i gotowe kawałki HTML.
"""

from __future__ import annotations

import datetime
import re
from html import escape
from pathlib import Path

from automat import oferta_tresc, oferta_wysle_sam as wysle_sam, stan as st, wysylka_obsluga as wo
from automat import stan_oferty_opis as opis_stanu
from automat.oferty_filtry import nazwa_portalu
from automat.strona_karty import WYGLAD
from automat.strona_slowa import etykieta_powodu, zdanie_zdjetego_ogloszenia
from automat.strona_szablon import formatuj_date, ikona

OPISY = {
    "zapytaj": "Otwiera rozmowę z agentem o tej ofercie.",
    "napisz": "Powstanie CV i list do tej oferty. Nic nie zostanie wysłane.",
    "mimo": "Powstanie CV i list, choć automat pominął tę ofertę.",
    "aktualizuj": "Powstanie CV dla tego wiersza oferty. Stare CV zostaje w swojej teczce.",
    "wznow": "Wznawia przygotowanie dokumentów od kroku, na którym wystąpił błąd.",
    "pisz_mimo_to": "Powstanie CV i list mimo tego zatrzymania. Pisanie rusza od następnego kroku, nic nie zostanie wysłane.",
    "odrzuc": "Oferta zostanie ukryta. Nic nie zostanie wysłane.",
    "wyslij": "Wysyła CV i list przez formularz firmy i robi zdjęcie potwierdzenia.",
    "proba": "Formularz firmy zostanie wypełniony bez wysyłania. Powstanie zdjęcie ekranu.",
    "reczna": "Formularz zostanie wypełniony, a wysyłkę klikasz samodzielnie w oknie przeglądarki.",
    "cofnij": "Oferta wraca z kolejki wysyłki.",
    "poszlo": "Zgłoszenie zostanie zapisane jako doręczone do firmy.",
    "nie_poszlo": "Zgłoszenie zostanie zapisane jako niewysłane.",
    "zalicz": "Wysyłka przez ten system zostanie zapisana jako działająca.",
    "sam": "Zlecenie, którego nikt nie przyjął, zostanie zamknięte; formularz wyślesz sam.",
    "sam_formularz": "Otwiera kartę wysyłki z formularzem pracodawcy i plikami do pobrania.",
}
GLOWNE = ("napisz", "mimo", "aktualizuj", "wznow", "pisz_mimo_to", "wyslij", "sam", "sam_formularz")
_STANY_MAPA = (
    st.WYBRANA,
    st.ZWIAD,
    st.CV_W_TOKU,
    st.CV_GOTOWE,
    st.ZATRZYMANA,
    st.DECYZJA,
    st.CZEKA,
    st.DO_WYSYLKI,
    st.W_WYSYLCE,
    st.PROBA,
    st.ODRZUCONA,
)
STAN_ETYKIETA = {s: opis_stanu.opisz(s).znaczek for s in _STANY_MAPA}
STAN_KROTKO = {
    **STAN_ETYKIETA,
    st.WYSLANA: opis_stanu.opisz(st.WYSLANA).znaczek,
    st.WYSLANA_NIEPOTW: opis_stanu.opisz(st.WYSLANA_NIEPOTW).znaczek,
}
POWODY = (
    ("już w toku", "oferta jest już w przygotowaniu"),
    ("bramka a", "oferta była już wcześniej przejrzana"),
    ("ocena wstępna poniżej", "słabo pasuje do Twojego CV"),
    ("duplikat", "Duplikat ogłoszenia"),
    ("firma dostała już zgłoszenie", "do tej firmy poszło już dziś zgłoszenie"),
    ("masowy nadawca", "firma wystawia bardzo dużo ofert naraz"),
    ("limit dnia", "dzienny limit zgłoszeń osiągnięty"),
    ("kanał: brak adresu", "brak formularza do wysłania"),
    ("kanał:", "wysyłka przez ten formularz nie jest jeszcze obsługiwana"),
)


def powod(tekst: str) -> str:
    """Powód pominięcia jako zwykła etykieta; nieznany zostaje bez nawiasów z liczbami."""
    p = (tekst or "").strip()
    for poczatek, etykieta in POWODY:
        if p.lower().startswith(poczatek):
            return etykieta
    return re.sub(r"\s*\(.*", "", p) or "inny powód"


def dzien(d: str, dzis: datetime.date) -> str:
    """„dziś”, „wczoraj” albo „9.11.2026”; pusty tekst, gdy dnia nie ma."""
    try:
        x = datetime.date.fromisoformat(str(d)[:10])
    except ValueError:
        return ""
    if x == dzis:
        return "dziś"
    if x == dzis - datetime.timedelta(days=1):
        return "wczoraj"
    return formatuj_date(x)


def zrodlo(o: dict, dzis: datetime.date) -> str:
    kiedy = dzien(o.get("dzien", ""), dzis)
    return f"znalezione na {nazwa_portalu(o.get('portal', ''))}" + (
        f", {kiedy}" if kiedy else ""
    )


def miejsce(o: dict) -> str:
    """„Wrocław · Praca zdalna” z miejsca i trybu pracy (puste części pomija)."""
    czesci = [str(o.get(k) or "").strip() for k in ("lokalizacja", "work_mode")]
    return " · ".join(c for c in czesci if c)


def fakty(o: dict) -> str:
    gdzie = escape(miejsce(o))
    pensja = escape(str(o.get("salary") or "").strip())
    punkty = f"<li>{ikona('pin', 'i-sm')}{gdzie}</li>" if gdzie else ""
    punkty += (
        f"<li>{ikona('money', 'i-sm')}"
        + (pensja or '<span class="r-none">Firma nie podała wynagrodzenia</span>')
        + "</li>"
    )
    return f'<ul class="r-facts">{punkty}</ul>'


def link_ogloszenia(o: dict, klasa: str = "r-ext") -> str:
    url = str(o.get("url") or o.get("kanal_url") or "")
    if not url.startswith(("http://", "https://")):
        return ""
    return (
        f'<a href="{escape(url, quote=True)}" class="{klasa}" target="_blank" rel="noopener noreferrer">'
        f"Otwórz ogłoszenie{ikona('ext', 'i-xs')}</a>"
    )


def _ukryte(akcja: str, o: dict, zn: str) -> str:
    return "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(w), quote=True)}">'
        for n, w in (
            ("akcja", akcja),
            ("tab", o["tab"]),
            ("wiersz", o["id"]),
            ("znacznik", zn),
        )
    )


def przycisk(
    akcja: str,
    o: dict,
    zn: str,
    aktywna: bool,
    napis: str = "",
    powody=None,
    opis: bool = False,
) -> str:
    """Jeden formularz POST `klik`; „Nie interesuje mnie” z listą „Dlaczego?”, `opis` dokłada zdanie pod przyciskiem."""
    if akcja == "sam_formularz":  # odnośnik do karty wysyłki w Teczce oferty, pod nim zdanie dlaczego
        return f'<div class="r-sam">{wysle_sam.odnosnik(o, "r-btn main")}<small>{escape(napis)}</small></div>'
    etykieta = WYGLAD[akcja][0]
    if akcja == "zalicz" and napis:
        etykieta = napis[:1].upper() + napis[1:]
    etykieta = wo.etykieta_akcji(akcja, napis, etykieta)
    lista = ""
    if powody:
        opcje = "".join(
            f'<option value="{escape(p, quote=True)}">{escape(etykieta_powodu(p))}</option>'
            for p in powody
        )
        lista = f'<select name="powod" aria-label="Dlaczego?">{opcje}</select>'
    klasa = "main" if akcja in GLOWNE else "ghost" if akcja == "odrzuc" else ""
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    pod = f"<small>{escape(OPISY[akcja])}</small>" if opis else ""
    przyc = f'<button type="submit" class="r-btn {klasa}"{wyl}>{escape(etykieta)}</button>'
    srodek = przyc + lista if opis else lista + przyc  # strona oferty: przycisk na górze, lista „Dlaczego?” pod nim
    return (
        f'<form method="post" action="klik" title="{escape(OPISY[akcja], quote=True)}">{_ukryte(akcja, o, zn)}'
        f"{srodek}{pod}</form>"
    )


def przyciski(
    akcje: list, o: dict, zn: str, aktywna: bool, powody: list, siatka: bool = False
) -> str:
    """Pasek przycisków karty (`siatka`: strona oferty, każdy przycisk z opisem pod spodem)."""
    if not akcje:
        return ""
    forms = "".join(
        przycisk(a, o, zn, aktywna, n, powody if a == "odrzuc" else None, siatka)
        for a, n in akcje
    )
    return f'<div class="{"r-grid-acts" if siatka else "r-acts"}">{forms}</div>'


def ocena(dlaczego: str, braki: str, inne: str = "") -> str:
    """Ramka „Dlaczego pasuje / Czego może brakować”; bez oceny jedno zdanie, `inne` to uzasadnienie oceny automatu."""
    wiersze = ""
    if dlaczego:
        wiersze += f'<div class="r-eval-row"><span class="r-l why">Dlaczego pasuje:</span>{oferta_tresc.tresc_oceny(dlaczego, "tresc r-eval-val")}</div>'
    if braki:
        wiersze += f'<p><span class="r-l gap">Czego może brakować:</span><span>{escape(braki)}</span></p>'
    if inne and not wiersze:
        wiersze = f'<p><span class="r-l plain">Uzasadnienie oceny:</span><span>{escape(inne)}</span></p>'
    if not wiersze:
        wiersze = '<p class="plain">Szczegółowa ocena powstanie razem z CV.</p>'
    return f'<div class="r-eval">{wiersze}</div>'


def stan_html(
    a: dict | None, z: dict | None, dzis: datetime.date, link_cv: str = "", *, kat: Path | None = None
) -> tuple:
    """(HTML linii stanu, klasa karty) dla aplikacji z potoku; napisy wyłącznie ze `stan_oferty_opis`."""
    if not a:
        return "", ""
    s = a["stan"]
    surowy = str(a.get("powod") or "").strip()
    d = opis_stanu.opisz(s, surowy, kat=kat, z=z, dzis=dzis, zmieniono=str(a.get("zmieniono") or ""))
    if s in (st.ZWIAD, st.CV_W_TOKU, st.WYBRANA):
        podpis = surowy if s == st.WYBRANA else ""
        chip = f'<span class="r-chip">{escape(d.znaczek)}</span>'
        return (
            f'<p class="r-state">{chip}{f"<small>{escape(podpis)}</small>" if podpis else ""}{link_cv}</p>',
            "",
        )
    if s == st.ODRZUCONA:
        podpis = d.co_sie_stalo
        tekst, klasa = d.znaczek, ""
    elif s == st.WYSLANA:
        tekst, klasa, podpis = d.co_sie_stalo, "ok", ""
    elif s == st.WYSLANA_NIEPOTW:
        tekst, klasa, podpis = d.co_sie_stalo.rstrip("."), "ask", d.co_zrobic
    elif s == st.CV_GOTOWE:
        if d.brak_linku:
            tekst, klasa, podpis = d.znaczek, "ask", d.co_sie_stalo
        else:
            tekst, klasa, podpis = d.co_sie_stalo.rstrip("."), "ok", ""
    elif s in (st.ZATRZYMANA, st.DECYZJA, st.CZEKA):
        tekst, klasa = d.znaczek, "ask"
        podpis = " ".join(c for c in (d.co_sie_stalo, d.co_zrobic) if c)
    else:
        tekst = d.znaczek
        klasa = ""
        podpis = d.co_zrobic if s == st.DO_WYSYLKI else ""
    szczegoly = (
        f'<details class="r-raw"><summary>Szczegóły techniczne</summary><code>{escape(surowy)}</code></details>'
        if s == st.ZATRZYMANA and surowy and surowy != podpis
        else ""
    )
    ik = {"ok": "check", "ask": "warn"}.get(klasa, "clock")
    sep = " · " if link_cv else ""
    html = (
        f'<p class="r-state {klasa}">{ikona(ik, "i-sm")}{escape(tekst)}{sep}{link_cv}'
        f"{f'<small>{escape(podpis)}</small>' if podpis else ''}</p>{szczegoly}"
    )
    return html, {"ok": "hot", "ask": "ask"}.get(klasa, "") if s in (
        st.CV_GOTOWE,
        st.DECYZJA,
        st.CZEKA,
        st.ZATRZYMANA,
        st.PROBA,
    ) else ""


def karta(
    o: dict,
    dzis: datetime.date,
    srodek: str,
    stopka: str,
    nowa: bool = False,
    klasa: str = "",
) -> str:
    """Karta: firma, „Nowa dziś”, skąd i kiedy, tytuł (odnośnik do strony oferty), fakty, `srodek` i `stopka`."""
    znak = '<span class="r-new">Nowa dziś</span>' if nowa else ""
    meta = (
        f'<div class="r-meta"><span>{escape(o.get("firma") or "")}</span>{znak}'
        f'<span class="r-src">· {escape(zrodlo(o, dzis))}</span></div>'
    )
    tytul = f'<h3><a href="oferta/{int(o["tab"])}/{int(o["id"])}">{escape(o.get("tytul") or "(bez tytułu)")}</a></h3>'
    return (
        f'<article class="r-card {klasa}"><div class="r-card-top"><div>{meta}{tytul}{fakty(o)}</div>'
        f"{link_ogloszenia(o)}</div>{srodek}"
        f"{f'<div class=r-foot>{stopka}</div>' if stopka else ''}</article>"
    )
