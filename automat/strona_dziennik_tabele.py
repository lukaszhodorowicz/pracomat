"""Wspólne elementy tabel, podpowiedzi, kroki tokenów i dziennik decyzji ekranu Automat."""

from __future__ import annotations

from html import escape

from automat import oferta_agent_widok as oaw
from automat import rama
from automat.dziennik_slowa import opis_dziennika
from automat.ikony import ikona
from automat.magazyn_wspolne import czy_zrodlo_agenta_decyzji


def liczba(n: int) -> str:
    return f"{int(n):,}".replace(",", "\u00a0")


def usd(kwota: float) -> str:
    return f"${float(kwota):.2f}"


def naglowek_z_podpowiedzia(
    tag: str,
    klasa: str,
    ikona_nazwa: str,
    tytul: str,
    podpowiedz: str,
    pozycja: str = "top",
    rozmiar: int = 18,
) -> str:
    tip = rama.atrybuty_podpowiedzi(podpowiedz, pozycja)
    ik = ikona(ikona_nazwa, rozmiar) if ikona_nazwa else ""
    return f'<{tag} class="{klasa} tip-heading" tabindex="0"{tip}>{ik}<span>{escape(tytul)}</span>{rama.ikona_podpowiedzi()}</{tag}>'


def adres_dziennika(okno: str, filtr: str = "wszystkie", portale: str = "", zakladka: str = "cykle", kotwica: str = "") -> str:
    czesci = [f"okno={okno}"]
    if filtr == "uwaga":
        czesci.append("filtr=uwaga")
    if portale == "wszystkie":
        czesci.append("portale=wszystkie")
    if zakladka in ("modele", "wysylki"):
        czesci.append(f"zakladka={zakladka}")
    return f"dziennik?{'&'.join(czesci)}" + (f"#{kotwica}" if kotwica else "")


def pusto_karta(tekst: str) -> str:
    return f'<div class="empty-inline-box"><strong>{escape(tekst)}</strong></div>'


def tabela(naglowki: tuple, wiersze: list) -> str:
    if not wiersze:
        return pusto_karta("Nic tu jeszcze nie ma.")
    glowa = "".join(f"<th>{escape(n)}</th>" for n in naglowki)
    return (
        '<div class="table-scroll"><table class="data-table">'
        f"<thead><tr>{glowa}</tr></thead><tbody>{''.join(wiersze)}</tbody></table></div>"
    )


def komorki(*wartosci) -> str:
    return "".join(f"<td>{w}</td>" for w in wartosci)


def powod(tekst: str, etykieta: str = "Pokaż powód") -> str:
    if not tekst:
        return ""
    return (
        f'<details class="cv-dziennik-powod"><summary>{escape(etykieta)}</summary>'
        f'<div>{escape(opis_dziennika(tekst))}</div></details>'
    )


def zwijana_karta(symbol: str, tytul: str, opis: str, tresc: str) -> str:
    tip = rama.atrybuty_podpowiedzi(opis, "top") if opis else ""
    ind = rama.ikona_podpowiedzi() if opis else ""
    return (
        '<details class="cv-card cv-dziennik-karta"><summary class="cv-dz-karta-sum">'
        f'<span class="cv-dz-karta-tytul"{tip}>{ikona(symbol, 18)}<h2 class="cv-card-title">{escape(tytul)}</h2>{ind}</span>'
        '<span class="cv-dziennik-toggle"><span class="cv-dziennik-pokaz">Pokaż</span>'
        f'<span class="cv-dziennik-zwin">Zwiń</span>{ikona("chevron-down", 16)}</span></summary>'
        f'<div class="cv-dziennik-karta-cialo">{tresc}</div></details>'
    )


def tabela_tokenow(stan, formatuj_czas) -> str:
    """Tabela ostatnich 50 kroków z modelem: czas, oferta, etap, model, tokeny (wejście / odczyt / zapis), koszt USD."""
    lista = stan.w_zamku(lambda db: db.execute(
        "SELECT tab, wiersz, koniec, krok, model, we, we_cache_odczyt, we_cache_zapis, usd "
        "FROM kroki WHERE model <> '' ORDER BY id DESC LIMIT 50"
    ).fetchall())
    if not lista:
        return ""
    wiersze = []
    for r in lista:
        we_razem = int(r["we"]) + int(r["we_cache_odczyt"]) + int(r["we_cache_zapis"])
        pct = round(int(r["we_cache_odczyt"]) / we_razem * 100) if we_razem > 0 else 0
        oferta_html = f'<a href="oferta/{r["tab"]}/{r["wiersz"]}">{r["tab"]}/{r["wiersz"]}</a>' if r["tab"] else "—"
        tok_tip = (
            f"Tokeny wejścia: {liczba(we_razem)} · odczyt z pamięci: {liczba(r['we_cache_odczyt'])} ({pct}%) · "
            f"zapis do pamięci: {liczba(r['we_cache_zapis'])}."
        )
        wiersze.append(
            "<tr>"
            f'<td class="tabular cv-dz-time">{escape(formatuj_czas(r["koniec"]))}</td>'
            f"<td>{oferta_html}</td>"
            f'<td><span class="stage-name">{escape(r["krok"])}</span></td>'
            f'<td><span class="model-tag">{escape(r["model"])}</span></td>'
            f'<td class="num"><span class="tip-inline" tabindex="0"{rama.atrybuty_podpowiedzi(tok_tip)}>'
            f'{liczba(we_razem)} <span class="num-muted">({liczba(r["we_cache_odczyt"])} / {liczba(r["we_cache_zapis"])})</span></span></td>'
            f'<td class="num num-strong">{usd(r["usd"])}</td></tr>'
        )
    return (
        '<div class="table-scroll"><table class="data-table"><thead><tr>'
        f'<th tabindex="0"{rama.atrybuty_podpowiedzi("Czas zakończenia wywołania modelu.")}>Czas</th>'
        f'<th tabindex="0"{rama.atrybuty_podpowiedzi("Powiązana oferta, jeśli krok dotyczył oferty.")}>Oferta</th>'
        f'<th tabindex="0"{rama.atrybuty_podpowiedzi("Etap wywołania modelu AI.")}>Etap</th>'
        f'<th tabindex="0"{rama.atrybuty_podpowiedzi("Model AI użyty w kroku.")}>Model</th>'
        f'<th class="num" tabindex="0"{rama.atrybuty_podpowiedzi("Tokeny wejścia razem (odczyt z pamięci / zapis do pamięci).")}>Tokeny (cache)</th>'
        f'<th class="num" tabindex="0"{rama.atrybuty_podpowiedzi("Koszt pojedynczego wywołania w USD.")}>Koszt</th>'
        f"</tr></thead><tbody>{''.join(wiersze)}</tbody></table></div>"
    )


def tabela_decyzji(stan, formatuj_czas) -> str:
    """Tabela ostatnich 50 decyzji z autora (`agent:<nazwa>`, `wlasciciel:strona`, `automat`) i uzasadnieniem."""
    lista = stan.ostatnie_decyzje(50)
    if not lista:
        return ""
    wiersze = []
    for r in lista:
        opis, uzas = oaw._opis_wpisu_decyzji(r)
        oferta_html = (
            f'<a href="oferta/{r["tab"]}/{r["wiersz"]}">{r["tab"]}/{r["wiersz"]}</a>'
            if r.get("tab") is not None and r.get("wiersz") is not None
            else "—"
        )
        zrodlo = str(r.get("zrodlo") or "")
        kto_html = (
            f'<span class="static-badge blue">{escape(zrodlo)}</span>'
            if czy_zrodlo_agenta_decyzji(zrodlo)
            else escape(zrodlo or "—")
        )
        wiersze.append(
            "<tr>" + komorki(escape(formatuj_czas(r["czas"])), oferta_html, kto_html, escape(opis), escape(uzas) if uzas else "—") + "</tr>"
        )
    return tabela(("kiedy", "oferta", "kto", "decyzja", "uzasadnienie"), wiersze)
