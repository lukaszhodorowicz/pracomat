"""Karta „Zdrowie i skuteczność portali” (lejek) oraz karta „Koszty według etapu i modelu” ekranu Automat."""

from __future__ import annotations

from html import escape

from automat import rama
from automat.ikony import ikona
from automat.strona_dziennik_koszty import opis_kursu, pln
from automat.strona_dziennik_tabele import (
    adres_dziennika,
    liczba,
    naglowek_z_podpowiedzia,
    pusto_karta,
    usd,
)

LIMIT_PORTALI = 6


def karta_portale(
    dane: list[dict],
    okno: str,
    etykieta_okna: str,
    filtr: str,
    rozwin: bool,
    zakladka: str,
    formatuj_czas,
) -> str:
    """Sekcja „Zdrowie i skuteczność portali” z filtrami, tabelą lejka i rozwijaniem ponad 6 portali."""
    uwagi = [p for p in dane if p["stan"] == "uwaga"]
    razem = len(dane)
    nag = naglowek_z_podpowiedzia(
        "h2",
        "cv-card-title",
        "",
        "Zdrowie i skuteczność portali",
        f"{razem} źródeł · okres: {etykieta_okna}. Lejek dla każdego portalu: Pobrane → Po filtrach → Nowe. Odrzucone w czujce nie zużywają płatnych modeli AI.",
    )
    if not dane:
        return (
            '<section class="cv-card" id="portale" aria-label="Zdrowie i skuteczność portali">'
            f'<div class="card-head">{nag}</div>{pusto_karta("Brak danych portali w wybranym okresie.")}</section>'
        )

    url_wsz = adres_dziennika(okno, "wszystkie", "wszystkie" if rozwin else "", zakladka, "portale")
    url_uwg = adres_dziennika(okno, "uwaga", "", zakladka, "portale")
    filtry_html = (
        '<div class="filter-pills cv-dz-filtry" role="group" aria-label="Filtr portali">'
        f'<a class="filter-pill{" active" if filtr != "uwaga" else ""}" href="{url_wsz}"'
        f'{" aria-current=\"page\"" if filtr != "uwaga" else ""}'
        f'{rama.atrybuty_podpowiedzi(f"Pokaż wszystkie {razem} monitorowanych portali w okresie: {etykieta_okna}.")}>Wszystkie ({razem})</a>'
        f'<a class="filter-pill warn-pill{" active" if filtr == "uwaga" else ""}" href="{url_uwg}"'
        f'{" aria-current=\"page\"" if filtr == "uwaga" else ""}'
        f'{rama.atrybuty_podpowiedzi("Pokaż tylko portale z błędami lub bez nowych ofert.")}>'
        f'<span class="pill-dot-amber" aria-hidden="true"></span><span>Wymagające uwagi ({len(uwagi)})</span></a>'
        "</div>"
    )

    przefiltrowane = uwagi if filtr == "uwaga" else dane
    widoczne = przefiltrowane[:LIMIT_PORTALI] if (filtr != "uwaga" and not rozwin) else przefiltrowane
    ukryte = len(przefiltrowane) - len(widoczne)
    max_nowe = max((int(p["nowe"]) for p in dane), default=0) or 1

    if not widoczne:
        cialo = pusto_karta("Wszystkie portale działają poprawnie — brak źródeł wymagających uwagi.")
    else:
        wiersze_html = []
        for p in widoczne:
            jest_uwaga = p["stan"] == "uwaga"
            ton = "amber" if jest_uwaga else "green"
            pasek_ton = " amber" if jest_uwaga else ""
            pct = max(10, round(int(p["nowe"]) / max_nowe * 100)) if int(p["nowe"]) > 0 else 0
            kiedy = formatuj_czas(p["ostatni_czas"]) if p.get("ostatni_czas") else "brak danych"
            tip_portalu = f"{p['nazwa']} · Ostatnie pobranie: {kiedy}." + (f" {p['alert']}." if p["alert"] else " Portal odpowiada poprawnie.")
            tip_statusu = p["alert"] if p["alert"] else f"Portal działa poprawnie. Ostatnie sprawdzenie: {kiedy}."
            powody_czesci = []
            if p["alert"]:
                powody_czesci.append(f'<span class="reasons-alert">{escape(p["alert"])}</span>')
            if p["odrzucone_tekst"]:
                powody_czesci.append(f'<span>{escape(p["odrzucone_tekst"])}</span>')
            powody_html = "".join(powody_czesci) or '<span class="num-muted">—</span>'
            wiersze_html.append(
                f'<tr class="{"row-warn" if jest_uwaga else ""}">'
                f'<td><span class="portal-name tip-inline" tabindex="0"{rama.atrybuty_podpowiedzi(tip_portalu)}>{escape(p["nazwa"])}</span></td>'
                f'<td><span class="static-badge {ton}" tabindex="0"{rama.atrybuty_podpowiedzi(tip_statusu)}>'
                f'<span class="badge-dot" aria-hidden="true"></span><span>{escape(p["status_etykieta"])}</span></span></td>'
                f'<td class="num{" num-muted" if not p["pobrane"] else ""}">{liczba(p["pobrane"])}</td>'
                f'<td class="num{" num-muted" if not p["po_filtrach"] else ""}">{liczba(p["po_filtrach"])}</td>'
                '<td class="num"><div class="bar-num-cell">'
                f'<div class="mini-bar-track" aria-hidden="true"><div class="mini-bar-fill{pasek_ton}" style="width:{pct}%"></div></div>'
                f'<span class="bar-num-val{" zero" if not p["nowe"] else ""}">{liczba(p["nowe"])}</span></div></td>'
                f'<td class="num{" num-muted" if not p["odrzucone_suma"] else ""}">{liczba(p["odrzucone_suma"])}</td>'
                f'<td class="reasons-cell" tabindex="0"{rama.atrybuty_podpowiedzi(p["szczegoly"])}>{powody_html}</td></tr>'
            )
        cialo = (
            '<div class="table-scroll"><table class="data-table"><thead><tr>'
            f'<th tabindex="0"{rama.atrybuty_podpowiedzi("Źródło ogłoszeń. Najedź na nazwę, aby sprawdzić czas ostatniego pobrania.")}>Portal</th>'
            f'<th tabindex="0"{rama.atrybuty_podpowiedzi("Stan połączenia z portalem w wybranym okresie.")}>Status</th>'
            f'<th class="num" tabindex="0"{rama.atrybuty_podpowiedzi("Wszystkie ogłoszenia pobrane z portalu w wybranym okresie.")}>Pobrane</th>'
            f'<th class="num" tabindex="0"{rama.atrybuty_podpowiedzi("Ogłoszenia spełniające Twoje filtry wstępne.")}>Po filtrach</th>'
            f'<th class="num" tabindex="0"{rama.atrybuty_podpowiedzi("Nowe oferty dodane po odrzuceniu powtórzeń.")}>Nowe</th>'
            f'<th class="num" tabindex="0"{rama.atrybuty_podpowiedzi("Ogłoszenia odrzucone przez filtry zanim trafiły do płatnych modeli AI.")}>Odrzucone w czujce</th>'
            f'<th tabindex="0"{rama.atrybuty_podpowiedzi("Najczęstsze powody odrzuceń i bieżące ostrzeżenia z portalu.")}>Powody odrzuceń i uwagi</th>'
            f"</tr></thead><tbody>{''.join(wiersze_html)}</tbody></table></div>"
        )

    lewa_stopka = ""
    if filtr == "uwaga":
        url_pokaz = adres_dziennika(okno, "wszystkie", "", zakladka, "portale")
        lewa_stopka = (
            f'<a class="btn-expand-rows" href="{url_pokaz}"'
            f'{rama.atrybuty_podpowiedzi(f"Wyłącz filtr i pokaż wszystkie {razem} monitorowanych portali.")}>'
            f"Pokaż wszystkie {razem} portali</a>"
        )
    elif len(dane) > LIMIT_PORTALI:
        ile_reszty = len(dane) - LIMIT_PORTALI
        if rozwin:
            url_zwin = adres_dziennika(okno, "wszystkie", "", zakladka, "portale")
            lewa_stopka = (
                f'<a class="btn-expand-rows is-open" href="{url_zwin}" aria-expanded="true"'
                f'{rama.atrybuty_podpowiedzi(f"Zwiń tabelę do {LIMIT_PORTALI} najważniejszych portali.")}>'
                f'<span>Zwiń pozostałe {ile_reszty} portali</span>{ikona("chevron-down", 14)}</a>'
            )
        else:
            url_roz = adres_dziennika(okno, "wszystkie", "wszystkie", zakladka, "portale")
            lewa_stopka = (
                f'<a class="btn-expand-rows" href="{url_roz}" aria-expanded="false"'
                f'{rama.atrybuty_podpowiedzi(f"Rozwiń pełną listę wszystkich {razem} portali.")}>'
                f'<span>Pokaż pozostałe {ukryte} portali</span>{ikona("chevron-down", 14)}</a>'
            )

    s_pob = sum(int(p["pobrane"]) for p in dane)
    s_fil = sum(int(p["po_filtrach"]) for p in dane)
    s_now = sum(int(p["nowe"]) for p in dane)
    s_odr = sum(int(p["odrzucone_suma"]) for p in dane)
    stopka = (
        '<div class="table-footer-bar">'
        f"<div>{lewa_stopka}</div>"
        f'<div class="table-summary-strip">Suma ze wszystkich {razem} źródeł: '
        f"<strong>{liczba(s_pob)}</strong> pobranych → <strong>{liczba(s_fil)}</strong> po filtrach → "
        f"<strong>{liczba(s_now)}</strong> nowych ({liczba(s_odr)} odrzuconych w czujce)</div>"
        "</div>"
    )
    return (
        '<section class="cv-card" id="portale" aria-label="Zdrowie i skuteczność portali">'
        f'<div class="card-head"><div class="card-title-group">{nag}</div>{filtry_html}</div>'
        f"{cialo}{stopka}</section>"
    )


def _kwota_kosztu(kwota: float, notowanie) -> str:
    opis = opis_kursu(notowanie)
    if notowanie:
        opis = f"{pln(kwota, notowanie[0])}. {opis}"
    return f'<span class="num-strong tip-inline" tabindex="0"{rama.atrybuty_podpowiedzi(opis)}>{usd(kwota)}</span>'


def karta_koszty(koszty: dict, etykieta_okna: str) -> str:
    """Lewa karta dolnej sekcji: koszty w USD według etapu i modelu z udziałem cache."""
    nag = naglowek_z_podpowiedzia(
        "h2",
        "cv-card-title",
        "",
        "Koszty według etapu i modelu",
        "Rozbicie wydatków modeli AI w USD na etapy pracy automatu w wybranym okresie. Najedź na etap, aby zobaczyć opis.",
    )
    wiersze = koszty["wiersze"]
    if not wiersze:
        return (
            '<section class="cv-card" id="koszty-etapy" aria-label="Koszty według etapu i modelu">'
            f'<div class="card-head"><div class="card-title-group">{nag}</div></div>'
            f'{pusto_karta("Brak zarejestrowanych kosztów modeli w wybranym okresie.")}</section>'
        )

    body = []
    notowanie = koszty["kurs_nbp"]
    for c in wiersze:
        tip_etap = (f"Model: {c['model']}. " if c["model"] else "") + f"{c['opis']} Koszt: {usd(c['usd'])}."
        pct = c["cache_pct"]
        wypelnienie = f'<div class="mini-bar-fill mint" style="width:{pct}%"></div>' if pct is not None else ""
        cache_wartosc = f'<span class="bar-num-val">{pct}%</span>' if pct is not None else '<span class="bar-num-val zero">—</span>'
        cache_html = (
            '<div class="bar-num-cell">'
            f'<div class="mini-bar-track mini-bar-sm" aria-hidden="true">{wypelnienie}</div>'
            f'{cache_wartosc}</div>'
        )
        wyw_html = liczba(c["wywolania"]) if c["wywolania"] is not None else '<span class="num-muted">—</span>'
        body.append(
            "<tr>"
            f'<td><span class="stage-name tip-inline" tabindex="0"{rama.atrybuty_podpowiedzi(tip_etap)}>{escape(c["etap"])}</span></td>'
            f'<td class="num">{wyw_html}</td>'
            f'<td class="num">{cache_html}</td>'
            f'<td class="num">{_kwota_kosztu(c["usd"], notowanie)}</td></tr>'
        )

    sr_cache = f'{koszty["cache_pct"]}% śr.' if koszty["cache_pct"] is not None else "—"
    wyw_razem_html = liczba(koszty["wywolania_razem"]) if koszty["wywolania_razem"] else "—"
    tabela_html = (
        '<div class="table-scroll"><table class="data-table"><thead><tr>'
        f'<th tabindex="0"{rama.atrybuty_podpowiedzi("Etap pracy automatu. Najedź na nazwę, aby zobaczyć opis.")}>Etap</th>'
        f'<th class="num" tabindex="0"{rama.atrybuty_podpowiedzi("Liczba wywołań modelu w wybranym okresie.")}>Wywołania</th>'
        f'<th class="num cost-cache" tabindex="0"{rama.atrybuty_podpowiedzi("Udział tokenów wejściowych odczytanych z pamięci podręcznej.")}>Cache</th>'
        f'<th class="num" tabindex="0"{rama.atrybuty_podpowiedzi("Łączny koszt etapu w dolarach (USD). Najedź na kwotę, aby sprawdzić przeliczenie na PLN.")}>Koszt (USD)</th>'
        f"</tr></thead><tbody>{''.join(body)}</tbody>"
        f'<tfoot><tr><td>Razem ({escape(etykieta_okna)})</td>'
        f'<td class="num">{wyw_razem_html}</td>'
        f'<td class="num">{sr_cache}</td>'
        f'<td class="num">{_kwota_kosztu(koszty["razem_usd"], notowanie)}</td></tr></tfoot></table></div>'
    )
    return (
        '<section class="cv-card" id="koszty-etapy" aria-label="Koszty według etapu i modelu">'
        f'<div class="card-head"><div class="card-title-group">{nag}</div></div>{tabela_html}</section>'
    )
