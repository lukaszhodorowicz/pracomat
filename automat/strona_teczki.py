"""Sekcje strony przeglądu dla potoku CV (faza 2): w toku, gotowe do wysyłki, czeka na odpowiedzi, zatrzymane.

Każda oferta pokazuje teczkę (raport, CV, pytania), powód stanu, czas i koszt z tabeli `kroki`.
Przyciski: „wyślij” (CV_GOTOWE → DO_WYSYLKI, od poziomu 2 albo przy `wysylka.z_panelu`), przyciski wysyłki z `strona_wysylki.py`
(faza 3: próba, wyślij z mojej ręki, cofnij, zalicz system) i „odrzuć” (powód z listy). Pliki teczki serwuje `serwer_strony.py` pod `teczka/<tab>/<wiersz>/<plik>`.
"""

from __future__ import annotations

import json
from html import escape
from pathlib import Path
from urllib.parse import quote

from automat import kontrole_pominiecia as kp
from automat import oferta_brak_linku as obl
from automat import potok_wznowienie as pw
from automat import rozstrzygniecia as roz
from automat import rozstrzygniecia_migracja as rm
from automat import stan as st
from automat import strona_wysylki as sw
from automat import teczka
from automat import weryfikacja_styl as styl
from automat import wysylka_obsluga as wo
from automat.konfiguracja import wysylka_dozwolona
from automat.strona import _formularz, _link
from automat.tekst_odsylacze import bez_odsylaczy_i_plikow
from automat.tekst_odwolania_bazy import bez_odwolan_bazy

PLIKI = ("raport.html", "pytania.md", "weryfikacja.md", "jak-aplikowac.md")
SEKCJE = (
    ("W toku", (st.ZWIAD, st.CV_W_TOKU)),
    ("Gotowe do wysyłki", (st.CV_GOTOWE,)),
    ("Czeka na Twoją decyzję", (st.DECYZJA,)),
    ("Czeka na Twoje odpowiedzi", (st.CZEKA,)),
    ("Zatrzymane przez automat", (st.ZATRZYMANA,)),
    ("Czeka na agenta wysyłki", (st.DO_WYSYLKI,)),
    ("W wysyłce (agent na Macu)", (st.W_WYSYLCE,)),
    ("Po próbie wypełnienia", (st.PROBA,)),
    ("Wysłane", (st.WYSLANA, st.WYSLANA_NIEPOTW)),
)
MAKS_PYTAN = 1500
_NIE_SPRAWDZONO = object()
BEZ_PRZYCISKOW = (st.NOWA, st.POMINIETA, st.WYBRANA, st.ZWIAD, st.CV_W_TOKU)



def akcje_oferty(
    s: st.Stan, o: dict, poziom: int, milczenie: int, z_panelu: bool = False, *, kat=_NIE_SPRAWDZONO, kon=None,
) -> list:
    """Akcje oferty z potoku CV jako [(akcja, napis)]: wysyłka wg stanu, „wyślij”, „wznów” przy błędzie technicznym i „odrzuć”.

    Oferta, którą automat dopiero bierze (WYBRANA, ZWIAD, CV_W_TOKU), nie ma przycisków, tak jak na dawnej stronie.
    Z `kon` przyciski programu wysyłki zostają tylko wtedy, gdy program wyśle tę ofertę; inaczej „Wyślę sam” (`wysylka_obsluga`).
    """
    teraz = s.stan_wiersza(o["tab"], o["id"])
    if teraz in BEZ_PRZYCISKOW:
        return []
    szukaj_teczki = kat is _NIE_SPRAWDZONO
    if szukaj_teczki:
        kat = None
    a_teraz = s.aplikacja(o["tab"], o["id"])
    if teraz == st.CV_GOTOWE and obl.odczytaj(kat, str((a_teraz or {}).get("powod") or "")):
        return [("odrzuc", "odrzuć")]
    wys = sw.akcje(s, o, teraz, poziom, milczenie, z_panelu)
    if wys and teraz == st.ZATRZYMANA:
        if szukaj_teczki and s.wyniki:
            kat = teczka.znajdz(s.wyniki, o["tab"], o["id"])
        if styl.czeka_na_wyjscie(kat):
            wys = []
    if wys and teraz in (st.CV_GOTOWE, st.PROBA, st.ZATRZYMANA):
        if wysylka_dozwolona(poziom, z_panelu):
            wys = [("wyslij", "wyślij"), *wys]
    if teraz == st.ZATRZYMANA and not wys:
        a = s.aplikacja(o["tab"], o["id"])
        powod_a = str((a or {}).get("powod") or "")
        kroki_a = s.kroki_oferty(o["tab"], o["id"])
        if pw.czy_blad_techniczny(powod_a, kroki_a, kat):
            wys = [("wznow", "wznów pisanie")]
        elif rm.czy_zatrzymanie_weryfikacji(powod_a, kroki_a, kat) and not roz.otwarte(kat, wstrzymuje=True):
            wys = [("wznow", "Wznów od kontroli")]
        elif (kontrola := kp.kontrola_do_pominiecia(powod_a)) and not kp.czy_kanalu(kontrola):
            wys = [("pisz_mimo_to", kp.etykieta_pominiecia(kontrola))]  # zatrzymanie-decyzja (ocena, research, tryb); kanał ma własną kartę
    if kon is not None and wys:
        wys = wo.akcje_wysylki(kon, s, o, teraz, wys, kat)
    if teraz in (st.W_WYSYLCE, st.WYSLANA, st.WYSLANA_NIEPOTW, st.ODRZUCONA):
        return wys
    return [*wys, ("odrzuc", "odrzuć")]


def _pliki(kat: Path | None, tab: int, wiersz: int) -> str:
    if not kat:
        return '<span class="meta">teczki jeszcze nie ma</span>'
    nazwy = [n for n in PLIKI if (kat / n).is_file()]
    try:  # pliki do wysyłki z do-wysylki.json (CV, list „Cover-Letter-…” albo „List-…”), inaczej po wzorcu nazwy
        d = json.loads((kat / "do-wysylki.json").read_text(encoding="utf-8"))
        nazwy += [p for p in (d.get("cv"), d.get("list")) if p and (kat / p).is_file()]
    except (OSError, ValueError):
        nazwy += sorted(p.name for p in kat.glob("CV-*.pdf"))[:1]
        nazwy += sorted(
            p.name for p in [*kat.glob("*Letter*.pdf"), *kat.glob("List-*.pdf")]
        )[:1]
    linki = " · ".join(
        f'<a href="teczka/{tab}/{wiersz}/{quote(n, safe="")}" target="_blank">{escape(n)}</a>'
        for n in nazwy
    )
    return f'<span class="meta">{escape(kat.name)}</span><br>{linki}'


def _pytania(kat: Path | None) -> str:
    p = kat / "pytania.md" if kat else None
    if not p or not p.is_file():
        return ""
    t = p.read_text(encoding="utf-8")
    t = t[:MAKS_PYTAN] + ("…" if len(t) > MAKS_PYTAN else "")
    t = "\n".join(bez_odsylaczy_i_plikow(bez_odwolan_bazy(linia)) for linia in t.splitlines())
    return f'<details><summary>pytania automatu</summary><pre style="white-space:pre-wrap">{escape(t)}</pre></details>'


def _koszt(s: st.Stan, a: dict) -> str:
    k = s.koszt_oferty(a["tab"], a["wiersz"])
    if not k["n"]:
        return ""
    return f"{k['n']} kroków · {k['czas_s'] / 60:.0f} min · {k['usd']:.2f} USD"


def _wiersz(s, a, kat, przyciski) -> str:
    o = {"tab": a["tab"], "id": a["wiersz"]}
    return (
        f'<tr><td>{_link(a["url"], a["tytul"])}<br><span class="meta">{escape(a["firma"])} · tab {a["tab"]}/'
        f"{a['wiersz']} · {escape(a['zmieniono'][:16])}</span></td><td>{escape(a['powod'])}{_pytania(kat)}"
        f"{sw.podsumowanie(sw.Wysylki(s).ostatnie(a['tab'], a['wiersz']))}</td>"
        f'<td>{_pliki(kat, a["tab"], a["wiersz"])}<br><span class="meta">{_koszt(s, a)}</span></td>'
        f"<td>{przyciski(o, kat)}</td></tr>"
    )


def zloz(
    s: st.Stan, wyniki: str, zn: str, aktywna: bool, powody: list, poziom: int, milczenie: int = 45,
    z_panelu: bool = False,
) -> str:
    """HTML sekcji fazy 2 (pusty tekst, gdy żadna oferta nie weszła jeszcze do potoku)."""
    teczki = teczka.indeks(Path(wyniki).expanduser())
    czesci = []
    for tytul, stany in SEKCJE:
        apki = [a for x in stany for a in s.aplikacje(x)]
        if not apki and tytul != "Gotowe do wysyłki":
            continue

        def przyciski(o, kat):
            akcje = akcje_oferty(s, o, poziom, milczenie, z_panelu, kat=kat)
            return "".join(
                _formularz(a, o, zn, n, aktywna, powody if a == "odrzuc" else None) for a, n in akcje
            )

        wiersze = "".join(
            _wiersz(s, a, teczki.get((a["tab"], a["wiersz"])), przyciski)
            for a in apki
        )
        tabela = (
            (
                f'<div class="wrap"><table><tr><th>oferta</th><th>powód</th><th>teczka</th><th></th></tr>'
                f"{wiersze}</table></div>"
            )
            if apki
            else '<div class="pusto">brak</div>'
        )
        czesci.append(f"<h2>{escape(tytul)} ({len(apki)})</h2>{tabela}")
    return "".join(czesci)
