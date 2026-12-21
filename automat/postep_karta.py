"""Karta postępu pisania CV na żywo: kroki potoku ze wskaźnikiem pracy w toku oraz karta końcowa ze `stan_oferty_opis`.

Wspólna dla ekranu oferty (`/oferta/<tab>/<wiersz>`), ekranu Dziś (`/`) i listy Wszystkich ofert (`/oferty`),
oraz dla trasy odświeżania `fragment/postep/<tab>/<wiersz>`.
"""

from __future__ import annotations

import json
from html import escape
from pathlib import Path

from automat import odswiez, postep_pisania, postep_zatrzymanie, powrot, teczka
from automat import oferty_magazyn as om
from automat import oferty_sekcje as os_
from automat import stan as st
from automat import stan_oferty_opis as opis_stanu
from automat import stan_wysylki as sv
from automat.ikony import ikona
from automat.oferta_kanal_karta import wynik_postepu
from automat.strona_szablon import liczebnik

ZNAKI_KROKU = {"gotowe": "✓", "trwa": "▶", "czeka": "○", "blad": "✗", "decyzja": "!"}
ETYKIETA_ZNALEZIONY = "Znalazłem tę stronę, sprawdź ją"
ETYKIETA_BRAK = "Nie znalazłem formularza zgłoszeniowego. Jeśli masz link, wklej go:"
AKCJE_PISANIA = ("napisz", "mimo", "aktualizuj", "wznow", "pisz_mimo_to", "pisz_z_linkiem", "popraw_cv_fakty", "pisz_po_odrzuceniu")


def _wiersz_kroku(kr: dict, kon, decyzja: str = "") -> str:
    stan_k = kr["stan"]
    czas = f" · {kr['czas_s']:.0f} s" if kr["czas_s"] is not None else ""
    if stan_k == "trwa":
        wsk = (
            '<span class="spinner-border spinner-border-sm cv-postep-spin" '
            'role="status" aria-label="krok w toku"></span>'
        )
        opis = postep_pisania.szczegoly(kr, kon)
        stan_pracy = json.dumps([kr["ident"], kr["podkroki"], "⚠" in opis], ensure_ascii=False)
        biezacy = f' aria-current="step" data-praca="{escape(stan_pracy, quote=True)}"'
        czas = " · " + escape(opis)
    else:
        wsk = f'<span class="cv-postep-znak" aria-hidden="true">{ZNAKI_KROKU[stan_k]}</span>'
        biezacy = ""
        if kr.get("powod"):
            czas += " · " + escape(kr["powod"])
    return (
        f'<li class="cv-postep-krok is-{stan_k}"{biezacy}>'
        f'{wsk} <span>{escape(kr["nazwa"])}{czas}{decyzja if stan_k == "decyzja" else ""}</span></li>'
    )


def _adres_ze_zwiadu(kat: Path | None) -> str:
    """Adres strony, którą znalazł zwiad kanału (`_surowe/zwiad-kanalu.json`); pusty tekst, gdy go nie ma."""
    try:
        zwiad = json.loads((kat / "_surowe" / "zwiad-kanalu.json").read_text(encoding="utf-8")) if kat else None
    except (OSError, ValueError):
        return ""
    if not isinstance(zwiad, dict):
        return ""
    url = str(zwiad.get("kanal_url") or zwiad.get("url") or "").strip()
    return url if url.startswith(("http://", "https://")) else ""


def _link_pod_krokiem(w, tab: int, wiersz: int, a: dict | None) -> tuple[str, str] | None:
    """(napis nad polem, adres ze zwiadu) dla formularza `pisz_z_linkiem` pod krokiem `kanal`; None, gdy to inne zatrzymanie."""
    if not a or not opis_stanu.czy_pokazac_link_w_postepie(a["stan"], str(a.get("powod") or "")):
        return None
    url = _adres_ze_zwiadu(w.teczki_ofert.get((tab, wiersz)))
    napis = f"{ETYKIETA_ZNALEZIONY}. {ETYKIETA_BRAK}" if url else ETYKIETA_BRAK
    return napis, url


def _kroki(w, tab: int, wiersz: int, link) -> list[dict]:
    """Kroki z tabeli biegu; przy formularzu linku krok `kanal` ma znak ✗ także w starej teczce bez wpisów kroków."""
    kroki = postep_pisania.kroki(w.s, tab, wiersz)
    if link and not any(kr["stan"] == "blad" for kr in kroki):
        kroki = [{**kr, "stan": "blad"} if kr["krok"] == "kanal" else kr for kr in kroki]
    return kroki


def _opis(w, tab: int, wiersz: int, a: dict | None):
    """(opis stanu, oferta) dla karty końcowej: te same napisy co na pozostałych ekranach."""
    m = om.oferta(w.kon, tab, wiersz)
    o = {**(m or {}), **(os_.z_aplikacji(w, a) if a else {"tab": tab, "id": wiersz})}
    d = opis_stanu.opisz(
        a["stan"] if a else st.NOWA,
        str((a or {}).get("powod") or ""),
        w.s.kroki_oferty(tab, wiersz),
        w.teczki_ofert.get((tab, wiersz)),
        o=o,
        z=sv.Wysylki(w.s).ostatnie(tab, wiersz) if a else None,
        dzis=w.dzis_warszawa,
        zmieniono=str((a or {}).get("zmieniono") or ""),
    )
    return d, o


def _lista(kroki: list[dict], kon, pod_krokiem: str = "", *, decyzja: str = "") -> tuple[str, bool]:
    """(lista kroków, czy `pod_krokiem` trafił pod ostatni krok ✗): wspólne miejsce na powód i przyciski zatrzymania."""
    zly = max((i for i, kr in enumerate(kroki) if kr["stan"] == "blad"), default=-1) if pod_krokiem else -1
    wiersze = [
        _wiersz_kroku(kr, kon, decyzja) + (f'<li class="cv-postep-pod-li">{pod_krokiem}</li>' if i == zly else "")
        for i, kr in enumerate(kroki)
    ]
    return '<ul class="cv-postep-list">' + "".join(wiersze) + "</ul>", zly >= 0


def postep_wnetrze(w, tab: int, wiersz: int, w_toku: bool = True, a: dict | None = None, id_prefiks: str = "postep", *, wroc: str = "") -> str:
    """Karta postępu potoku (✓ gotowe, wskaźnik pracy dla trwa, ○ czeka, ✗ błąd, ! decyzja); po zakończeniu wynik ze `stan_oferty_opis`.

    Po zatrzymaniu powód i przyciski decyzji stoją pod krokiem ✗ (`postep_zatrzymanie.pod_krokiem`), a gdy żaden krok
    nie ma znaku ✗, pod listą. Pod krokiem `kanal` bez darmowej ścieżki jest też pole na link (`pisz_z_linkiem`).
    """
    a = a or w.s.aplikacja(tab, wiersz)
    link = None if w_toku else _link_pod_krokiem(w, tab, wiersz, a)
    kroki = _kroki(w, tab, wiersz, link)
    pod = decyzja = ""
    klasa_karty = ""
    if w_toku:
        co = odswiez.co_postep(w.kon)
        ik, tytul, koniec = "list-check", "Piszę CV", ""
        jednostka = liczebnik(co, "sekundę", "sekundy", "sekund")
        if not any(kr["stan"] == "trwa" for kr in kroki):
            koniec = '<p role="status">Oczekuję na rozpoczęcie kroku</p>'
        prawa = (
            f'<span class="text-secondary cv-head-note">'
            f"Dodatkowe odświeżanie karty co {co} {jednostka}.</span>"
        )
    else:
        d, o = _opis(w, tab, wiersz, a)
        if d.stan == st.ZATRZYMANA and "wyslij" not in d.akcje:
            pod = postep_zatrzymanie.pod_krokiem(
                d, {**o, "tab": tab, "id": wiersz}, w.zn, w.aktywna, w.powody, id_prefiks=id_prefiks, link=link,
            )
            ik, tytul, koniec = d.ikona, d.znaczek, f'<div class="cv-postep-done">{pod}</div>'
        elif d.stan == st.DECYZJA and any(kr["stan"] == "decyzja" for kr in kroki):
            liczba = f" ({d.liczba_decyzji})" if d.liczba_decyzji else ""
            adres_decyzji = powrot.do_oferty(tab, wiersz, wroc, "#cv-rozstrzygniecia")
            decyzja = f' · <a href="{escape(adres_decyzji, quote=True)}">Czeka na Twoją decyzję{liczba}</a>'
            ik, tytul, koniec = d.ikona, d.znaczek, ""
        else:
            ik, tytul, koniec = wynik_postepu(d, tab, wiersz, w.zn, w.aktywna, w.powody)
        klasa_karty = f" is-{d.klasa_karty}" if d.klasa_karty else ""
        prawa = ""
    lista, pod_krokiem = _lista(kroki, w.kon, pod, decyzja=decyzja)
    if pod_krokiem:
        koniec = ""
    return (
        f'<section class="card cv-postep{klasa_karty}">'
        f'<div class="card-header cv-card-head"><span class="cv-postep-head">{ikona(ik, 20)}<h2>{escape(tytul)}</h2></span>{prawa}</div>'
        f'<div class="card-body">{lista}{koniec}</div></section>'
    )


def blok_postepu(w, tab: int, wiersz: int, a: dict | None = None, *, wroc: str = "") -> str:
    """Blok postępu pisania CV; sam odświeża zawartość co `strona.co_postep_s` sekund, dopóki pisanie trwa."""
    a = a or w.s.aplikacja(tab, wiersz)
    w_toku = postep_pisania.w_toku(w.s, a)
    if not w_toku:
        return f'<div id="postep">{postep_wnetrze(w, tab, wiersz, False, a, wroc=wroc)}</div>'
    adres = f"fragment/postep/{tab}/{wiersz}"
    co = odswiez.co_postep(w.kon)
    return f'<div id="postep"{odswiez.atrybuty(adres, co)}>{postep_wnetrze(w, tab, wiersz, True, a)}</div>'


def blok_zatrzymania(w, tab: int, wiersz: int, a: dict | None, id_prefiks: str) -> str:
    """Karta postępu oferty zatrzymanej w potoku (powód i przyciski pod krokiem ✗) dla ekranu oferty i podglądu Dziś.

    Pusty tekst, gdy oferta nie jest zatrzymana, zatrzymała ją wysyłka albo ostatni bieg nie ma kroku ze znakiem ✗.
    """
    if not a or a["stan"] != st.ZATRZYMANA:
        return ""
    if "wyslij" in _opis(w, tab, wiersz, a)[0].akcje or not any(kr["stan"] == "blad" for kr in _kroki(w, tab, wiersz, _link_pod_krokiem(w, tab, wiersz, a))):
        return ""
    return f'<div id="postep">{postep_wnetrze(w, tab, wiersz, False, a, id_prefiks)}</div>'


def fragment_postepu(w, tab: int, wiersz: int) -> dict | None:
    """Odpowiedź trasy odświeżania postępu: {"html", "dalej"}; None, gdy oferta nie ma wpisu w stanie automatu."""
    a = w.s.aplikacja(tab, wiersz)
    if not a:
        return None
    w_toku = postep_pisania.w_toku(w.s, a)
    return {"html": postep_wnetrze(w, tab, wiersz, w_toku, a), "dalej": w_toku}
