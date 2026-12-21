"""Nagłówek, karty KPI i stan pusty ekranu Automat (`/dziennik`)."""

from __future__ import annotations

from html import escape

from automat import cykl_postep, rama
from automat import strona_szablon as sz
from automat.cykl import KROKI
from automat.dziennik_slowa import KROKI_SZUKANIA
from automat.ikony import ikona
from automat.odswiez import CO_PASEK, CO_POSTEP, atrybuty as odswiez_atrybuty
from automat.strona_dziennik_koszty import opis_kursu, pln
from automat.strona_dziennik_tabele import adres_dziennika, liczba, naglowek_z_podpowiedzia, usd
from automat.strona_karty import NAZWY_PORTALI
from odsiew.model_krok_stan import formatuj_podkrok

ETYKIETY_OKIEN = (("dzis", "Dziś"), ("7", "7 dni"), ("30", "30 dni"))
OPISY_OKIEN = {
    "dzis": "Statystyki portali, kosztów modeli AI i cykli z dzisiejszego dnia.",
    "7": "Statystyki portali, kosztów modeli AI i cykli z ostatnich 7 dni.",
    "30": "Statystyki portali, kosztów modeli AI i cykli z ostatnich 30 dni.",
}


def tokeny_skrot(n: int) -> str:
    """Zwięzły zapis liczby tokenów (np. `1,84 mln`, `292 tys.`, `850`)."""
    n = int(n)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f} mln".replace(".", ",")
    if n >= 1_000:
        tekst = f"{n / 1_000:.1f}".replace(".", ",")
        return f"{tekst[:-2] if tekst.endswith(',0') else tekst} tys."
    return liczba(n)


def przelacznik_okresu(okno: str, filtr: str = "wszystkie", rozwin: bool = False, zakladka: str = "cykle") -> str:
    """Przełącznik okresu Dziś / 7 dni / 30 dni z opisami w `data-tooltip`."""
    przyciski = []
    for k, n in ETYKIETY_OKIEN:
        akt = k == okno
        href = adres_dziennika(k, filtr, "wszystkie" if rozwin else "", zakladka)
        cur = ' aria-current="page"' if akt else ""
        przyciski.append(
            f'<a class="seg-btn{" active" if akt else ""}" href="{href}"{cur}'
            f'{rama.atrybuty_podpowiedzi(OPISY_OKIEN[k], "bottom")}>{n}</a>'
        )
    return f'<div class="segmented-control cv-dz-okna" role="group" aria-label="Okres">{"".join(przyciski)}</div>'


def stan_paska_cyklu(aktywny: dict | None, ostatni: dict | None, nastepne: str, formatuj_kiedy) -> tuple[str, str, str, bool]:
    """Zwraca `(klasa, podpowiedz, wnetrze_html, trwa)` dla pigułki stanu cyklu na ekranie Automat."""
    if aktywny:
        nr = int(aktywny["krok_nr"])
        postep = aktywny.get("postep") or {}
        opis = aktywny.get("opis_liczb") or cykl_postep.opis_liczb(postep)
        pobr = int(postep.get("pobrane") or 0)
        spr = int(postep.get("sprawdzone") or 0)
        proc = int(postep.get("z_procentem") or 0)
        if pobr > 0:
            pct = min(95, max(15, round((spr + proc) / (2 * max(pobr, spr, 1)) * 75 + 15)))
        else:
            pct = min(100, max(15, round(nr / len(KROKI) * 100)))
        od = aktywny.get("od") or ""
        podkrok = aktywny.get("podkrok")
        opis_podkroku = f" · {formatuj_podkrok(podkrok)}" if podkrok else ""
        tip = f"Trwa cykl szukania ({opis}{opis_podkroku})" + (f", start o {od}." if od else ".")
        wnetrze = (
            '<span class="status-dot-sm blue" aria-hidden="true"></span>'
            f'<span><strong>Trwa cykl</strong> · {escape(opis)}{escape(opis_podkroku)}</span>'
            f'<span class="inline-progress-track" aria-hidden="true"><span class="inline-progress-fill" style="width:{pct}%"></span></span>'
        )
        return "cycle-status-pill running", tip, wnetrze, True
    if not ostatni:
        tip = "Automat jest gotowy. Jeszcze nie było żadnego szukania."
        wnetrze = (
            '<span class="status-dot-sm gray" aria-hidden="true"></span><span>Brak wykonanych cykli</span>'
            f'<span class="cycle-status-sep">·</span><span>Gotowe <strong>{len(NAZWY_PORTALI)} portali</strong></span>'
        )
        return "cycle-status-pill empty", tip, wnetrze, False
    kiedy = formatuj_kiedy(ostatni)
    if ostatni["bledy"]:
        n = len(ostatni["bledy"])
        wynik, kropka = ("zakończone z błędem" if n == 1 else f"zakończone z {n} błędami"), " red"
    elif "ostrzezenie" in ostatni["kroki"].values():
        wynik, kropka = "zakończone z ostrzeżeniem", ""
    else:
        wynik, kropka = "zakończone bez błędu", ""
    tip = f"Ostatni cykl: {kiedy}, {wynik}." + (f" Następny: {nastepne}." if nastepne else "")
    nast_html = f'<span class="cycle-status-sep">·</span><span>Następny: <strong class="tabular">{escape(nastepne)}</strong></span>' if nastepne else ""
    wnetrze = (
        f'<span class="status-dot-sm{kropka}" aria-hidden="true"></span>'
        f'<span>Ostatni cykl: <strong class="tabular">{escape(kiedy)}</strong></span>'
        f"{nast_html}"
    )
    return "cycle-status-pill", tip, wnetrze, False


def _pasek_statusu_cyklu(aktywny: dict | None, ostatni: dict | None, nastepne: str, formatuj_kiedy) -> str:
    klasa, tip, wnetrze, trwa = stan_paska_cyklu(aktywny, ostatni, nastepne, formatuj_kiedy)
    live = ' aria-live="polite"' if trwa else ""
    co = CO_POSTEP if (aktywny and (aktywny.get("podkrok") or aktywny.get("zywy_postep"))) else CO_PASEK
    odswiez = odswiez_atrybuty("fragment/pasek/dziennik", co) if trwa else ""
    return (
        f'<div class="{klasa}" id="cv-cykl" role="status"{live} tabindex="0"'
        f'{odswiez}{rama.atrybuty_podpowiedzi(tip, "bottom")}>{wnetrze}</div>'
    )


def pasek_gorny(
    okno: str, aktywny: dict | None, ostatni: dict | None, nastepne: str, formatuj_kiedy,
    filtr: str = "wszystkie", rozwin: bool = False, zakladka: str = "cykle",
) -> tuple[str, str]:
    """`(pasek_lewa, pasek_prawa)` dla górnego paska ekranu Automat (bez ikony przed tytułem)."""
    tytul = (
        '<div class="page-title-row">'
        '<h1 class="page-h1 tip-heading" tabindex="0"'
        f'{rama.atrybuty_podpowiedzi("Stan portali z ogłoszeniami, zużycie modeli AI oraz dziennik cykli w tle.", "bottom")}>'
        f'<span>Praca automatu i koszty</span>{rama.ikona_podpowiedzi()}</h1></div>'
    )
    status = _pasek_statusu_cyklu(aktywny, ostatni, nastepne, formatuj_kiedy)
    return tytul, f"{status}{przelacznik_okresu(okno, filtr, rozwin, zakladka)}"


def naglowek_strony(
    okno: str, aktywny: dict | None, ostatni: dict | None, nastepne: str, formatuj_kiedy,
    filtr: str = "wszystkie", rozwin: bool = False, zakladka: str = "cykle",
) -> str:
    """Złożony nagłówek ekranu (zostawiony dla zgodności wywołań)."""
    lewa, prawa = pasek_gorny(okno, aktywny, ostatni, nastepne, formatuj_kiedy, filtr, rozwin, zakladka)
    return f'<header class="cv-dz-head"><div class="cv-dz-head-left">{lewa}</div><div class="cv-dz-head-right">{prawa}</div></header>'


def _karta_koszt(etykieta_okna: str, koszty: dict) -> str:
    notowanie = koszty["kurs_nbp"]
    kurs = notowanie[0] if notowanie else None
    suma = koszty["razem_usd"]
    wartosc = pln(suma, kurs) if kurs else usd(suma)
    nag = naglowek_z_podpowiedzia(
        "span", "kpi-label", "", f"Koszt AI ({etykieta_okna})",
        opis_kursu(notowanie),
        rozmiar=15,
    )
    podpis = f"{usd(suma)} łącznie" if kurs else "Brak kursu NBP"
    etykiety = ("Odsiew ofert", "Pisanie i kontrola CV", "Baza faktów i Asystent")
    wiersze = []
    for etykieta, kwota in zip(etykiety, koszty["rozbicie_usd"]):
        tip = rama.atrybuty_podpowiedzi(f"{etykieta}: {usd(kwota)}.")
        kwota_txt = pln(kwota, kurs) if kurs else usd(kwota)
        wiersze.append(
            f'<div class="kpi-breakdown-row" tabindex="0"{tip}>'
            f'<span class="kpi-breakdown-key">{etykieta}</span><span class="kpi-breakdown-val">{kwota_txt}</span></div>'
        )
    return (
        f'<article class="kpi-card"><div class="kpi-head"><div class="kpi-label-wrap">{nag}</div></div>'
        f'<div class="kpi-value-row"><div class="kpi-value">{wartosc}</div>'
        f'<span class="kpi-sub-inline">{podpis}</span></div>'
        f'<div class="kpi-breakdown">{"".join(wiersze)}</div></article>'
    )


def _karta_cache(koszty: dict) -> str:
    nag = naglowek_z_podpowiedzia(
        "span", "kpi-label", "", "Pamięć podręczna (cache)",
        "Pamięć podręczna przechowuje stałe fragmenty Twojego profilu i zasad, żeby model nie liczył ich od nowa.",
        rozmiar=15,
    )
    pct = koszty["cache_pct"]
    wartosc, pasek_pct = (f"{pct}%", pct) if pct is not None else ("—", 0)
    odczyt_txt = f'{tokeny_skrot(koszty["we_odczyt"])} / {tokeny_skrot(koszty["we_razem"])}' if koszty["we_razem"] else "—"
    tip_odczyt = f"Odczytano {liczba(koszty['we_odczyt'])} z {liczba(koszty['we_razem'])} tokenów wejściowych." if koszty["we_razem"] else "Brak zarejestrowanych tokenów w wybranym okresie."
    oszczednosc = koszty["oszczednosc_usd"]
    notowanie = koszty["kurs_nbp"]
    oszczednosc_txt = "—"
    if oszczednosc is not None:
        oszczednosc_txt = (
            f"~{pln(oszczednosc, notowanie[0])} ({usd(oszczednosc)})"
            if notowanie else f"~{usd(oszczednosc)} (brak kursu NBP)"
        )
    tip_oszczednosc = (
        "Szacunkowa oszczędność na odczytach z cache dla modeli z dostępnym cennikiem. "
        + opis_kursu(notowanie)
    )
    return (
        f'<article class="kpi-card"><div class="kpi-head"><div class="kpi-label-wrap">{nag}</div></div>'
        f'<div class="kpi-value-row"><div class="kpi-value">{wartosc}</div><span class="kpi-sub-inline">tokenów z pamięci</span></div>'
        f'<div class="kpi-meter-track" aria-hidden="true"><div class="kpi-meter-fill cache" style="width:{pasek_pct}%"></div></div>'
        '<div class="kpi-breakdown">'
        f'<div class="kpi-breakdown-row" tabindex="0"{rama.atrybuty_podpowiedzi(tip_oszczednosc)}><span class="kpi-breakdown-key">Zaoszczędzono</span><span class="kpi-breakdown-val">{oszczednosc_txt}</span></div>'
        f'<div class="kpi-breakdown-row" tabindex="0"{rama.atrybuty_podpowiedzi(tip_odczyt)}><span class="kpi-breakdown-key">Odczyt z cache</span><span class="kpi-breakdown-val">{escape(odczyt_txt)}</span></div>'
        "</div></article>"
    )


def _karta_zdrowie_portali(portale: list[dict], okno: str, zakladka: str) -> str:
    uwagi = [p for p in portale if p["stan"] == "uwaga"]
    razem, ok_n = len(portale), len(portale) - len(uwagi)
    nag = naglowek_z_podpowiedzia("span", "kpi-label", "", "Zdrowie portali", "Liczba portali, które odpowiedziały poprawnie bez błędów w wybranym okresie.", rozmiar=15)
    if uwagi:
        href = adres_dziennika(okno, "uwaga", "", zakladka, "portale")
        prawa = (
            f'<a class="kpi-link-btn" href="{href}"'
            f'{rama.atrybuty_podpowiedzi("Przejdź do tabeli i pokaż tylko portale z błędami lub bez nowych ofert.")}>'
            f'<span class="pill-dot-amber" aria-hidden="true"></span><span>{len(uwagi)} do uwagi</span></a>'
        )
    elif razem:
        prawa = f'<span class="static-badge green" tabindex="0"{rama.atrybuty_podpowiedzi("Wszystkie monitorowane portale działają bez uwag.")}><span class="badge-dot" aria-hidden="true"></span>Wszystkie OK</span>'
    else:
        prawa = f'<span class="static-badge gray" tabindex="0"{rama.atrybuty_podpowiedzi("Brak biegów portali w wybranym okresie.")}>Brak danych</span>'
    if uwagi:
        pozycje = "".join(
            f'<div class="kpi-issue-item" tabindex="0"{rama.atrybuty_podpowiedzi(p["nazwa"] + ": " + p["szczegoly"])}>'
            f'<span>{escape(p["nazwa"])}</span><span class="kpi-issue-reason">{escape(p["powod_krotki"])}</span></div>'
            for p in uwagi[:2]
        )
        pozostale = len(uwagi) - 2
        if pozostale > 0:
            pozycje += (
                f'<a class="kpi-issue-more" href="{href}" '
                f'aria-label="Pokaż wszystkie portale z uwagami, w tym pozostałe {pozostale}">+ {pozostale}</a>'
            )
        dol = f'<div class="kpi-issue-list">{pozycje}</div>'
    else:
        dol = (
            '<div class="kpi-breakdown">'
            f'<div class="kpi-breakdown-row" tabindex="0"{rama.atrybuty_podpowiedzi("Łączna liczba ogłoszeń pobranych ze wszystkich portali w wybranym okresie.")}>'
            f'<span class="kpi-breakdown-key">Pobrane razem</span><span class="kpi-breakdown-val">{liczba(sum(int(p["pobrane"]) for p in portale))}</span></div></div>'
        )
    return (
        f'<article class="kpi-card"><div class="kpi-head"><div class="kpi-label-wrap">{nag}</div>{prawa}</div>'
        f'<div class="kpi-value-row"><div class="kpi-value">{f"{ok_n} / {razem}" if razem else "—"}</div>'
        f'<span class="kpi-sub-inline">działa poprawnie</span></div>{dol}</article>'
    )


def _karta_cykle(podsumowanie: dict, portale: list[dict]) -> str:
    ile_c, bledy, wyslane = podsumowanie["cykle"], podsumowanie["bledne"], podsumowanie["wyslane"]
    nowe_razem = sum(int(p["nowe"]) for p in portale)
    opis = (
        "Wszystkie cykle w tym okresie ukończono bez błędów krytycznych."
        if not bledy
        else f"W wybranym okresie {bledy} {sz.liczebnik(bledy, 'cykl zakończył', 'cykle zakończyły', 'cykli zakończyło')} się błędem."
    )
    nag = naglowek_z_podpowiedzia("span", "kpi-label", "", "Cykle i wysyłki", opis, rozmiar=15)
    if not bledy:
        badge = f'<span class="static-badge green" tabindex="0"{rama.atrybuty_podpowiedzi(opis)}><span class="badge-dot" aria-hidden="true"></span>0 błędów krytycznych</span>'
        stan_txt, stan_klasa = "Bez przerw", ""
    else:
        badge = f'<span class="static-badge red" tabindex="0"{rama.atrybuty_podpowiedzi(opis)}><span class="badge-dot" aria-hidden="true"></span>{bledy} {sz.liczebnik(bledy, "błąd", "błędy", "błędów")}</span>'
        stan_txt, stan_klasa = f"{bledy} z błędem", " cv-dz-err-ink"
    return (
        f'<article class="kpi-card"><div class="kpi-head"><div class="kpi-label-wrap">{nag}</div>{badge}</div>'
        f'<div class="kpi-value-row"><div class="kpi-value">{liczba(ile_c)} {sz.liczebnik(ile_c, "cykl", "cykle", "cykli")}</div>'
        f'<span class="kpi-sub-inline">{liczba(wyslane)} wysłanych</span></div>'
        '<div class="kpi-breakdown">'
        f'<div class="kpi-breakdown-row" tabindex="0"{rama.atrybuty_podpowiedzi("Nowe oferty znalezione na portalach w wybranym okresie.")}>'
        f'<span class="kpi-breakdown-key">Nowe oferty w bazie</span><span class="kpi-breakdown-val">{liczba(nowe_razem)}</span></div>'
        f'<div class="kpi-breakdown-row" tabindex="0"{rama.atrybuty_podpowiedzi(opis)}>'
        f'<span class="kpi-breakdown-key">Stan wykonania</span><span class="kpi-breakdown-val{stan_klasa}">{escape(stan_txt)}</span></div>'
        "</div></article>"
    )


def karty_kpi(okno: str, etykieta_okna: str, koszty: dict, portale: list[dict], podsumowanie: dict, zakladka: str) -> str:
    """Cztery główne karty KPI na górze ekranu Automat."""
    return (
        '<section class="kpi-grid" aria-label="Podsumowanie pracy i kosztów">'
        + _karta_koszt(etykieta_okna, koszty)
        + _karta_cache(koszty)
        + _karta_zdrowie_portali(portale, okno, zakladka)
        + _karta_cykle(podsumowanie, portale)
        + "</section>"
    )


def widok_pusty(komunikat: str) -> str:
    """Stan pusty ekranu Automat przed pierwszym cyklem (4 puste karty KPI i karta informacyjna)."""
    n_portali = len(NAZWY_PORTALI)
    return (
        '<section class="kpi-grid" aria-label="Podsumowanie pracy i kosztów — brak danych">'
        f'<article class="kpi-card"><div class="kpi-head"><div class="kpi-label-wrap">{naglowek_z_podpowiedzia("span", "kpi-label", "", "Koszt AI", "Wydatki w USD pojawią się po pierwszym sprawdzeniu ofert.", rozmiar=15)}</div></div><div class="kpi-value">—</div></article>'
        f'<article class="kpi-card"><div class="kpi-head"><div class="kpi-label-wrap">{naglowek_z_podpowiedzia("span", "kpi-label", "", "Pamięć podręczna (cache)", "Udział odczytów z pamięci podręcznej pojawi się po pierwszych wywołaniach modeli.", rozmiar=15)}</div></div><div class="kpi-value">—</div></article>'
        f'<article class="kpi-card"><div class="kpi-head"><div class="kpi-label-wrap">{naglowek_z_podpowiedzia("span", "kpi-label", "", "Zdrowie portali", f"Wszystkie {n_portali} źródeł czeka na pierwsze pobranie ogłoszeń.", rozmiar=15)}</div><span class="static-badge gray" tabindex="0"{rama.atrybuty_podpowiedzi("Portale są gotowe do pierwszego uruchomienia.")}>Gotowe</span></div><div class="kpi-value">{n_portali} portali</div></article>'
        f'<article class="kpi-card"><div class="kpi-head"><div class="kpi-label-wrap">{naglowek_z_podpowiedzia("span", "kpi-label", "", "Cykle i wysyłki", "Automat nie uruchomił jeszcze żadnego cyklu w tle.", rozmiar=15)}</div></div><div class="kpi-value">0 cykli</div></article>'
        "</section>"
        '<section class="empty-state-card" aria-label="Brak historii pracy automatu">'
        f'<div class="empty-icon-wrap" aria-hidden="true">{ikona("activity", 24)}</div>'
        f'{naglowek_z_podpowiedzia("h2", "empty-state-title", "", komunikat, "Po pierwszym cyklu zobaczysz tu skuteczność portali, koszty modeli AI w USD oraz dziennik wszystkich kroków cyklu.")}'
        '<div class="empty-state-actions">'
        f'<a class="cv-btn-outline" href="ustawienia/szukanie"{rama.atrybuty_podpowiedzi("Otwórz ustawienia źródeł ofert i wyszukiwania.")}>'
        f'{ikona("settings", 15)}<span>Sprawdź ustawienia portali</span></a></div></section>'
    )
