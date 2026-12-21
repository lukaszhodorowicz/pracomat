"""Składa stronę przeglądu automatu: jeden plik HTML bez zależności sieciowych, jasny i ciemny motyw.

Sekcje: do decyzji dziś, do potwierdzenia, pominięte przez automat (z powodem), w kolejce do
potoku, sekcje potoku CV z `strona_teczki.py` (faza 2, parametr `fazy2`), ostatni bieg. Przyciski poziomu 1: „napisz CV”, „odrzuć” (powód z listy), „mimo to”.
"""

from __future__ import annotations

import hashlib
import hmac
from html import escape

from automat import stan as st

POWODY_ODRZUTU = [
    "tryb pracy: nie w pełni zdalna",
    "dziedzina poza profilem",
    "poziom stanowiska",
    "rola wygasła",
    "konkurent albo zakaz AI u pracodawcy",
    "kanał płatny lub martwy",
    "inny powód",
]
LIMIT_WIERSZY = 150
CSS = """
:root{--bg:#fff;--fg:#141414;--mut:#6b6b6b;--lin:#e6e6e6;--acc:#0b5cad;--pas:#f6f8fa}
@media(prefers-color-scheme:dark){:root{--bg:#15171a;--fg:#e9e9e9;--mut:#9aa0a6;--lin:#2b2f34;--acc:#7fb2ee;--pas:#1c1f23}}
*{box-sizing:border-box}
body{margin:0;padding:24px;font:14px/1.5 -apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,sans-serif;background:var(--bg);color:var(--fg)}
h1{font-size:20px;margin:0 0 4px} h2{font-size:16px;margin:28px 0 8px} .meta{color:var(--mut);font-size:12px}
.wrap{overflow-x:auto;border:1px solid var(--lin);border-radius:8px;margin-bottom:8px}
table{border-collapse:collapse;width:100%} th{text-align:left;font-size:11px;text-transform:uppercase;color:var(--mut);padding:8px 10px;background:var(--pas);border-bottom:1px solid var(--lin)}
td{padding:7px 10px;border-bottom:1px solid var(--lin);vertical-align:top} tr:last-child td{border-bottom:0}
.num{color:var(--mut);white-space:nowrap} a{color:var(--acc);text-decoration:none} a:hover{text-decoration:underline}
.tag{display:inline-block;font-size:11px;padding:1px 8px;border-radius:99px;border:1px solid var(--lin);margin-right:4px;color:var(--mut)}
form{display:inline-flex;gap:4px;margin:0 4px 0 0} button,select{font:12px inherit;padding:4px 8px;border:1px solid var(--lin);border-radius:6px;background:var(--bg);color:var(--fg)}
button{cursor:pointer} button:disabled{opacity:.5;cursor:not-allowed} details{margin-bottom:8px} summary{cursor:pointer;padding:6px 0}
.pusto{padding:16px;color:var(--mut)} .blad{color:#b42318}
"""


def znacznik(token: str) -> str:
    """Znacznik formularza kliknięć: wyprowadzony z tokenu strony, sprawdzany przy każdym POST."""
    return hmac.new(token.encode(), b"klik", hashlib.sha256).hexdigest()[:16]


def _link(url: str, tekst: str) -> str:
    t = escape(tekst or "(bez tytułu)")
    if str(url).startswith(("http://", "https://")):
        return f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{t}</a>'
    return t


def _formularz(
    akcja: str, o: dict, zn: str, napis: str, aktywna: bool, powody=None
) -> str:
    pola = "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(w), quote=True)}">'
        for n, w in (
            ("akcja", akcja),
            ("tab", o["tab"]),
            ("wiersz", o["id"]),
            ("znacznik", zn),
        )
    )
    lista = ""
    if powody:
        opcje = "".join(f"<option>{escape(p)}</option>" for p in powody)
        lista = f'<select name="powod">{opcje}</select>'
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    return f'<form method="post" action="klik">{pola}{lista}<button type="submit"{wyl}>{escape(napis)}</button></form>'


def _tabela(oferty: list, przyciski, naglowek_powodu: bool = False) -> str:
    if not oferty:
        return '<div class="pusto">brak</div>'
    wiersze = []
    for nr, o in enumerate(oferty[:LIMIT_WIERSZY], 1):
        tagi = "".join(
            f'<span class="tag">{escape(t)}</span>'
            for t in (o.get("grupa"), o.get("etykieta"))
            if t
        )
        ocena = f"{o['ocena']:.0f}%" if o.get("ocena", -1) >= 0 else "?"
        powod = f"<td>{escape(o.get('powod', ''))}</td>" if naglowek_powodu else ""
        wiersze.append(
            f'<tr><td class="num">{nr}</td><td class="num">{ocena}<br>{escape(o.get("data", ""))}</td>'
            f"<td>{_link(o.get('url') or o.get('kanal_url', ''), o['tytul'])}<br>"
            f'<span class="meta">{escape(o["firma"])} · tab {o["tab"]}/{o["id"]}</span></td>'
            f"<td>{tagi}</td>{powod}<td>{przyciski(o)}</td></tr>"
        )
    reszta = len(oferty) - LIMIT_WIERSZY
    uwaga = (
        f'<div class="meta">…i {reszta} kolejnych (pokazano {LIMIT_WIERSZY})</div>'
        if reszta > 0
        else ""
    )
    glowa = (
        "<th>#</th><th>ocena, data</th><th>oferta</th><th>etykiety</th>"
        + ("<th>powód</th>" if naglowek_powodu else "")
        + "<th></th>"
    )
    return f'<div class="wrap"><table><tr>{glowa}</tr>{"".join(wiersze)}</table></div>{uwaga}'


def _pominiete(lista: list, przyciski) -> str:
    grupy: dict = {}
    for o in lista:
        grupy.setdefault(o["powod"], []).append(o)
    if not grupy:
        return '<div class="pusto">brak</div>'
    czesci = [
        f"<details><summary>{escape(p)} — <b>{len(oo)}</b></summary>{_tabela(oo, przyciski)}</details>"
        for p, oo in sorted(grupy.items(), key=lambda x: -len(x[1]))
    ]
    return "".join(czesci)


def _bieg(bieg: dict | None) -> str:
    if not bieg:
        return '<div class="pusto">brak zapisanego biegu</div>'
    l = bieg["wynik"]["liczby"]
    wiersze = "".join(
        f"<tr><td>{escape(k.replace('_', ' '))}</td><td>{v}</td></tr>"
        for k, v in l.items()
        if k != "powody"
    )
    powody = "".join(
        f"<tr><td>pominięte: {escape(k)}</td><td>{v}</td></tr>"
        for k, v in l["powody"].items()
    )
    bledy = (
        f'<p class="blad">{escape(bieg["bledy"])}</p>'
        if bieg.get("bledy")
        else '<p class="meta">błędów nie było</p>'
    )
    return (
        f'<p class="meta">bieg: {escape(bieg["czas"])}, poziom {bieg["poziom"]}</p>'
        f'<div class="wrap"><table>{wiersze}{powody}</table></div>{bledy}'
    )


def zloz(
    bieg: dict | None,
    stany: dict,
    wybrane: list,
    zn: str,
    aktywna: bool = True,
    powody_odrzutu: list | None = None,
    fazy2: str = "",
) -> str:
    """Strona z ostatniego biegu; oferty, które mają już stan poza NOWA i POMINIETA, znikają z list."""
    powody_odrzutu = powody_odrzutu or POWODY_ODRZUTU
    wynik = (
        bieg["wynik"]
        if bieg
        else {
            "kolejka": [],
            "pominiete": [],
            "do_potwierdzenia": [],
            "data": "brak biegu",
        }
    )

    def wolna(o: dict) -> bool:
        return stany.get((o["tab"], o["id"]), st.NOWA) in (st.NOWA, st.POMINIETA)

    def decyzja(o: dict) -> str:
        return _formularz("napisz", o, zn, "napisz CV", aktywna) + _formularz(
            "odrzuc", o, zn, "odrzuć", aktywna, powody_odrzutu
        )

    def mimo(o: dict) -> str:
        if o["powod"].startswith("już w toku"):
            return ""
        return _formularz("mimo", o, zn, "mimo to", aktywna)

    kolejka = [o for o in wynik["kolejka"] if wolna(o)]
    potw = [o for o in wynik["do_potwierdzenia"] if wolna(o)]
    pom = [o for o in wynik["pominiete"] if wolna(o)]
    w_toku = [
        {
            "tab": a["tab"],
            "id": a["wiersz"],
            "tytul": a["tytul"],
            "firma": a["firma"],
            "url": a["url"],
            "etykieta": a.get("powod", "") if a.get("powod", "").startswith("czeka") else "w kolejce do potoku",
            "data": a["zmieniono"][:10],
        }
        for a in wybrane
    ]
    return f"""<!doctype html>
<html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Automat cv-match: przegląd</title><style>{CSS}</style></head><body>
<h1>Automat cv-match: przegląd</h1>
<div class="meta">kolejka na dzień: <b>{escape(str(wynik.get("data", "")))}</b> · poziom {bieg["poziom"] if bieg else "?"}</div>
<h2>Do decyzji, kolejka na {escape(str(wynik.get("data", "")))} ({len(kolejka)})</h2>{_tabela(kolejka, decyzja)}
<h2>W kolejce do potoku ({len(w_toku)})</h2>{_tabela(w_toku, lambda o: "")}{fazy2}
<h2>Do potwierdzenia ({len(potw)})</h2><details><summary>pokaż listę</summary>{_tabela(potw, decyzja)}</details>
<h2>Pominięte przez automat ({len(pom)})</h2>{_pominiete(pom, mimo)}
<h2>Ostatni bieg</h2>{_bieg(bieg)}
</body></html>
"""
