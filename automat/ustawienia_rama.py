"""Rama ekranu Ustawienia (nowy wygląd `docs/wyglad-2026-12/ustawienia.html`): menu 7 grup, nagłówek, pasek zapisu, bloki.

Wydzielone ze `strona_ustawienia.py`, żeby każdy moduł mieścił się w limicie 300 linii i był wspólny dla zakładek
ustawień oraz `/zaawansowane` (Bezpieczniki).
"""

from __future__ import annotations

from datetime import datetime
from html import escape

from automat import harmonogram, rama, strona_konta_portali
from automat import ustawienia_klucze as uk
from automat import ustawienia_klucze_szukanie as uks
from automat import ustawienia_schemat as us
from automat import ustawienia_status_modelu
from automat.ikony import ikona as ikona_tabler
from automat.strona_widok import Widok

TYTULY_ZAKLADEK = {a: t for a, t, _ in uk.ZAKLADKI}
OPISY_ZAKLADEK = {a: o for a, _, o in uk.ZAKLADKI}

# 7 logicznych grup makiety obejmujących 9 zakładek kodu + /zaawansowane (Bezpieczniki tylko do odczytu)
# (id_grupy, etykieta, strefa, ikona, zakladki_kodu, slowa_kluczowe_szukania, opis_grupy)
GRUPY_USTAWIEN = (
    ("profil", "Profil i preferencje", "main", "user", ("profil",),
     "profil preferencje imię nazwisko email telefon linkedin kraj tryb pracy stanowiska stawka stopka",
     "Kim jesteś i jakiej pracy szukasz. Te dane trafiają do formularzy i listów."),
    ("szukanie", "Szukanie i filtry", "main", "search", ("szukanie", "filtry", "odsiew"),
     "wyszukiwanie szukanie portale linkedin pracuj frazy filtry słowa firmy blokowane progi wzorce odsiew alarm ai",
     "Gdzie i czego szukam, filtry tytułów i treści oraz wzorce odsiewu."),
    ("ocena", "Ocena i samodzielność", "main", "shield-check", ("samodzielnosc", "ocena"),
     "ocena kolejka próg okno dni przełom samodzielność poziom limit cv rundy poprawek strony wysyłka agent tokeny mcp",
     "Które oferty trafiają do Ciebie oraz co automat robi sam, a co czeka na Twoje kliknięcie."),
    ("modele", "Agent AI", "main", "cpu", ("modele",),
     "agent ai modele dostawca claude api chatgpt codex klucz nadpisania wysiłek zapytaj agenta",
     "Czym zasilany jest automat i który model pracuje przy poszczególnych etapach."),
    ("konta", "Wysyłka i konta", "main", "send", ("konta",),
     "wysyłka konta portali chrome safari przeglądarka poczta smtp mail systemy rekrutacyjne proxy",
     "Jak wysyłam zgłoszenia: konta portali, przeglądarka, poczta i systemy rekrutacyjne."),
    ("harmonogram", "Harmonogram i powiadomienia", "main", "clock", ("harmonogram",),
     "harmonogram rytm co ile godziny powiadomienia raport plik webhook alarmy",
     "Jak często szukam i gdzie zostawiam raporty oraz alarmy."),
    ("bezpieczniki", "Bezpieczniki", "readonly", "lock", ("zaawansowane",),
     "bezpieczniki zaawansowane tylko odczyt limity poza ekranem ścieżki magazyn ochrona",
     "Stałe ograniczenia techniczne i klucze poza ekranem — tylko do odczytu."),
)

GRUPA_DLA_ZAKLADKI = {z: g[0] for g in GRUPY_USTAWIEN for z in g[4]}


def klucze_formularza(adres, pola):
    klucze = uk.dla_zakladki(adres)
    if adres == "modele" and pola is not None and "agent_oferty.prompt" in pola:
        return (*klucze, uk.po_nazwie()["agent_oferty.prompt"])
    if adres == "profil" and pola is not None:
        return tuple(k for k in klucze if k.nazwa != "agent_oferty.prompt" or k.nazwa in pola)
    if adres == "samodzielnosc":
        klucze = tuple(k for k in klucze if pola is None or k.nazwa != "potok.uklad_pdf" or k.nazwa in pola)
        dodatkowe = tuple(k for k in uk.dla_zakladki("ocena") if pola is None or k.nazwa in pola)
        return (*klucze, *dodatkowe)
    return klucze


def odmiana_opcji(n: int) -> str:
    return _liczba_z_odmiana(n, "opcja", "opcje", "opcji")


def sekcja(ik: str, tytul: str, wnetrze: str, opis: str = "", plakietka: str = "") -> str:
    tip = rama.atrybuty_podpowiedzi(opis, kotwica=".ust-sec-h2")
    ik_tip = rama.ikona_podpowiedzi() if opis else ""
    return (
        f'<section class="ust-sec"><h2 class="ust-sec-h2"{tip}>'
        f'<span>{escape(tytul)}</span>{plakietka}{ik_tip}</h2>{wnetrze}</section>'
    )


def dodatkowe_blok(
    wnetrze: str, otwarte: bool = False, etykieta: str = "Ustawienia dodatkowe", ile: int = 0, opis: str = ""
) -> str:
    if not wnetrze:
        return ""
    licznik = f'<span class="collapsible-count">{escape(odmiana_opcji(ile))}</span>' if ile > 0 else ""
    blad_badge = '<span class="static-badge red"><span class="badge-dot" aria-hidden="true"></span>Wymaga poprawy</span>' if otwarte else ""
    tip = rama.atrybuty_podpowiedzi(opis, kotwica=".collapsible-title-row")
    ik_tip = rama.ikona_podpowiedzi() if opis else ""
    return (
        f'<details class="collapsible-card ust-zaaw{" has-error" if otwarte else ""}"{" open" if otwarte else ""}>'
        f'<summary class="collapsible-trigger ust-zaaw-sum"{tip}>'
        '<span class="collapsible-title-row">'
        f'<span class="collapsible-title">{escape(etykieta)}</span>'
        f"{licznik}{ik_tip}{blad_badge}</span>"
        f'<span class="collapsible-chevron ust-zaaw-chev" aria-hidden="true">{ikona_tabler("chevron-down", 16)}</span></summary>'
        f'<div class="collapsible-body ust-zaaw-body">{wnetrze}</div></details>'
    )


def wczytaj(kon, litery) -> tuple:
    """(dane, czasy, problemy): odczytane pliki po literze i komunikaty o plikach z błędem (brak pliku to nie problem)."""
    pliki, dane, czasy, problemy = us.sciezki_plikow(kon), {}, {}, []
    for litera in sorted(litery):
        try:
            dane[litera], czasy[litera] = us.wczytaj(pliki[litera])
        except us.BrakPliku:
            continue
        except us.BladPliku as e:
            problemy.append(str(e))
    return dane, czasy, problemy


def _liczba_z_odmiana(n, pojedyncza, mnoga, dopelniacz):
    if n == 1:
        return f"{n} {pojedyncza}"
    rzeczownik = mnoga if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else dopelniacz
    return f"{n} {rzeczownik}"


def _opis_harmonogramu(dane_a):
    if not dane_a:
        return "Brak pliku"
    ustawienia = harmonogram.odczytaj_ustawienia(dane_a.get("harmonogram"))
    if ustawienia["tryb"] == "godziny":
        opis = f'O {", ".join(ustawienia["godziny"][:2])}'
    else:
        minuty = harmonogram.interwal_minut(ustawienia)
        godziny = f"{minuty / 60:g}".replace(".", ",")
        opis = f"Co {godziny} godz." if minuty >= 60 else f"Co {minuty} min"
    return f"{opis} · 7 dni"


def podsumowania(kon) -> tuple[dict[str, str], str]:
    """Zwraca `(meta_po_grupie, pasek_statusu_html)` z prawdziwych plików konfiguracji (odporne na brak/błąd pliku)."""
    dane, _, _ = wczytaj(kon, {"A", "C", "K", "M", "W"})
    dane_a, dane_c, dane_k, dane_m, dane_w = (dane.get(l) or {} for l in "ACKMW")

    from automat.preferencje_trybu import tryby

    etykiety_trybow = {'zdalna': 'Zdalnie', 'hybrydowa': 'Hybrydowo', 'stacjonarna': 'Stacjonarnie'}
    tryb_etyk = ' / '.join(etykiety_trybow[t] for t in tryby(us.pobierz(dane_k, ('preferencje', 'tryb_pracy'))))
    umowy = us.pobierz(dane_k, ("preferencje", "forma_umowy"))
    stanowiska = us.pobierz(dane_k, ("preferencje", "stanowiska")) or []
    aktywne_portale = sum(1 for kod, _ in uks.PORTALE if us.pobierz(dane_c, ("portale", kod, "wlaczony")) is not False) if dane_c else 0
    poziom = us.pobierz(dane_a, ("poziom",)) or 1
    limit_cv = us.pobierz(dane_a, ("limit_cv_dziennie",)) or 3
    prog = us.pobierz(dane_a, ("potok", "prog_oceny"))
    profil = f"{tryb_etyk} · {'/'.join(umowy)}" if isinstance(umowy, list) and umowy and all(isinstance(u, str) for u in umowy) else tryb_etyk
    model = ustawienia_status_modelu.odczytaj(us.sciezki_plikow(kon)["M"], dane_m)
    konta = strona_konta_portali.liczba_polaczonych(kon)
    smtp_wl = bool(us.pobierz(dane_w, ("poczta", "wlaczona")))
    role = _liczba_z_odmiana(len(stanowiska), "rola", "role", "ról")
    liczba_kont = _liczba_z_odmiana(konta, "konto", "konta", "kont")
    meta = {
        "profil": profil if dane_k else "Brak pliku",
        "szukanie": f"{aktywne_portale}/{len(uks.PORTALE)} portali · {role}" if dane_c else "Brak pliku",
        "ocena": f"Poziom {poziom} · {limit_cv} CV/d · {40 if prog is None else prog}%" if dane_a else "Brak pliku",
        "modele": model.menu,
        "konta": f"{liczba_kont} · {'SMTP wł.' if smtp_wl else 'SMTP wył.'}" if dane_w else "Tylko podgląd",
        "harmonogram": _opis_harmonogramu(dane_a),
        "bezpieczniki": f"{len(uk.POZA)} ograniczeń",
    }
    pasek = (
        '<div class="config-status-pill" id="headerStatusPill" role="status" aria-live="polite">'
        f'<span class="status-dot-sm{"" if model.gotowy else " amber"}" aria-hidden="true"></span>'
        f"<span>Poziom <strong>{escape(str(poziom))}</strong></span>"
        f'<span class="status-sep">·</span><span>{escape(model.naglowek)}</span>'
        f'<span class="status-sep">·</span><span class="tabular"><strong>{aktywne_portale}/{len(uks.PORTALE)}</strong> portali</span>'
        "</div>"
    )
    return meta, pasek


def podpis_grupy(gid: str, tekst: str) -> str:
    return f'<span id="ust-meta-{gid}" class="settings-nav-meta">{escape(tekst)}</span>'


def menu_grup(w: Widok, aktywny: str, *, wszystkie: bool = False) -> str:
    """Lewe menu 7 grup ustawień z polem wyszukiwania, podzakładkami i sekcją Bezpieczniki (tylko do odczytu)."""
    meta, _ = podsumowania(w.kon)
    aktywna_grupa = GRUPA_DLA_ZAKLADKI.get(aktywny, "modele")

    def _href_z(z: str) -> str:
        return "zaawansowane" if z == "zaawansowane" else f"ustawienia/{z}"

    def _pozycja(grupa: tuple) -> str:
        gid, etykieta, strefa, ik, zakladki, slowa, _ = grupa
        akt_g = (not wszystkie) and (gid == aktywna_grupa)
        href = f"#section-{gid}" if wszystkie else _href_z(zakladki[0])
        kl = "settings-nav-btn active" if akt_g else "settings-nav-btn"
        cur = ' aria-current="page"' if akt_g else ""
        ind = '<span class="readonly-pill-mini">Tylko odczyt</span>' if strefa == "readonly" else ""
        skok = f' data-ust-skok="section-{gid}"' if wszystkie else ""
        przycisk = (
            f'<a class="{kl}" href="{href}" data-group-id="{gid}"{cur}{skok}>'
            f'<span class="settings-nav-btn-left"><span class="settings-nav-icon" aria-hidden="true">{ikona_tabler(ik, 17)}</span>'
            f'<span class="settings-nav-copy"><span class="settings-nav-text">{escape(etykieta)}</span>'
            f'{podpis_grupy(gid, meta[gid])}</span></span>'
            f'<span class="settings-nav-indicators">{ind}</span></a>'
        )
        return (
            f'<div class="settings-nav-item-wrap" data-ust-grupa-nav="{gid}" '
            f'data-ust-strefa="{strefa}" data-ust-szukaj-tekst="{escape(f"{etykieta} {slowa}".lower(), quote=True)}">'
            f"{przycisk}</div>"
        )

    glowne = "".join(_pozycja(g) for g in GRUPY_USTAWIEN if g[2] == "main")
    tech = "".join(_pozycja(g) for g in GRUPY_USTAWIEN if g[2] == "readonly")
    szukaj = (
        '<div class="settings-search-wrap">'
        f'<span class="settings-search-icon" aria-hidden="true">{ikona_tabler("search", 14)}</span>'
        '<label for="settingsSearchInput" class="visually-hidden">Szukaj ustawienia w 7 grupach</label>'
        '<input id="settingsSearchInput" type="text" class="settings-search-input" '
        'placeholder="Szukaj ustawienia…" autocomplete="off" data-ust-szukaj-pole>'
        f'<button type="button" class="settings-search-clear" aria-label="Wyczyść wyszukiwanie" data-ust-szukaj-wyczysc hidden>{ikona_tabler("x", 13)}</button>'
        "</div>"
        '<div class="settings-search-empty" data-ust-szukaj-pusto hidden>'
        "Nie znaleźliśmy takiego ustawienia. Spróbuj wpisać np. <strong>portale</strong>, <strong>SMTP</strong> albo <strong>poziom</strong>."
        "</div>"
    )
    return (
        '<nav class="settings-nav-card" id="settingsNav" aria-label="Grupy ustawień" data-ust-js="szukaj-menu">'
        f'{szukaj}<span class="settings-nav-label" data-ust-label-main>Konfiguracja</span>'
        f'<div class="settings-nav-list">{glowne}</div>'
        '<div class="settings-nav-divider" data-ust-divider-tech role="separator"></div>'
        '<span class="settings-nav-label" data-ust-label-tech>Strefa techniczna</span>'
        f'<div class="settings-nav-list">{tech}</div></nav>'
    )


def etykieta_czasu(czas: int) -> str:
    if not czas:
        return "—"
    zapis = datetime.fromtimestamp(czas / 1e9)
    dzien = "dziś" if zapis.date() == datetime.now().date() else zapis.strftime("%d.%m.%Y")
    return f"{dzien}, {zapis:%H:%M}"


def pasek_zapisu(bledy: dict | None = None, *, etykieta: str = "Zapisz ustawienia", formularz: str = "", czas: int = 0) -> str:
    """Przypięty do dołu pasek zapisu z „Odrzuć zmiany” i „Zapisz ustawienia”."""
    ma_bledy = bool(bledy)
    klasa = "save-bar has-errors" if ma_bledy else "save-bar"
    kropka = "status-dot-sm red" if ma_bledy else "status-dot-sm"
    tytul = (
        f"Popraw zaznaczone pola ({len(bledy)}), zanim zapiszesz"
        if ma_bledy
        else "Wszystkie ustawienia są zapisane"
    )
    form = f' form="{formularz}"' if formularz else ""
    return (
        '<div class="save-bar-anchor">'
        f'<div class="{klasa}" role="region" aria-label="Zapisywanie ustawień" data-ust-savebar>'
        f'<div class="save-bar-status" data-ust-savebar-status><span class="{kropka}" aria-hidden="true" data-ust-savebar-dot></span>'
        f'<span class="save-bar-title" data-ust-savebar-title>{escape(tytul)}</span>'
        f'<span class="save-bar-meta">Ostatni zapis: <strong data-ust-czas>{etykieta_czasu(czas)}</strong></span></div>'
        '<div class="save-bar-actions">'
        f'<button type="reset" class="cv-btn-outline" data-ust-odrzuc{form}>Odrzuć zmiany</button>'
        f'<button class="cv-btn-primary ust-zapisz" type="submit" name="zapisz" value="1"{form}>'
        f'<span>{escape(etykieta)}</span></button></div></div></div>'
    )


def pasek_gorny(w: Widok, aktywny: str, *, wszystkie: bool = False) -> tuple[str, str]:
    """`(pasek_lewa, pasek_prawa)` dla wspólnego `.cv-topbar` na ekranach Ustawienia i Bezpieczniki."""
    _, status_pill = podsumowania(w.kon)
    baza_href = "zaawansowane" if aktywny == "zaawansowane" else f"ustawienia/{aktywny}"
    h1_tip = rama.atrybuty_podpowiedzi("Zasady szukania ofert, samodzielność automatu, modele AI i konta portali", "bottom")
    przelacznik = (
        '<div class="segmented-control" role="tablist" aria-label="Tryb przeglądania ustawień">'
        f'<a class="seg-btn{"" if wszystkie else " active"}" role="tab" aria-selected="{"false" if wszystkie else "true"}" href="{baza_href}">Jedna grupa</a>'
        f'<a class="seg-btn{" active" if wszystkie else ""}" role="tab" aria-selected="{"true" if wszystkie else "false"}" href="{baza_href}?widok=wszystkie">Wszystkie (7)</a>'
        "</div>"
    )
    lewa = f'<div class="page-title-row"><h1 class="page-h1" tabindex="0"{h1_tip}><span>Ustawienia</span>{rama.ikona_podpowiedzi()}</h1></div>'
    return lewa, f"{status_pill}{przelacznik}"


def naglowek_ekranu(w: Widok, aktywny: str, *, wszystkie: bool = False) -> str:
    """Złożony nagłówek ekranu (zostawiony dla zgodności wywołań)."""
    lewa, prawa = pasek_gorny(w, aktywny, wszystkie=wszystkie)
    return f'<div class="ust-top-bar"><div class="ust-top-left">{lewa}</div><div class="ust-top-right">{prawa}</div></div>'


def naglowek_grupy_i_podzakladki(adres: str, *, wszystkie: bool = False) -> str:
    gid = GRUPA_DLA_ZAKLADKI.get(adres, "modele")
    _, etykieta, _, _, _, _, opis_grupy = next(g for g in GRUPY_USTAWIEN if g[0] == gid)
    tip = rama.atrybuty_podpowiedzi(opis_grupy if wszystkie else OPISY_ZAKLADEK.get(adres, opis_grupy))
    return (
        '<div class="section-intro">'
        f'<h2 class="section-h2"{tip}><span>{escape(etykieta)}</span>{rama.ikona_podpowiedzi()}</h2>'
        "</div>"
    )


def zloz_uklad(w: Widok, *, aktywny: str, prawa: str, wszystkie: bool = False, dol: str = "") -> str:
    """Wspólny 2-kolumnowy układ ustawień wewnątrz `.cv-canvas` (lewe menu 7 grup + prawa kolumna)."""
    return (
        '<div class="ust-page"><div class="settings-layout">'
        f"{menu_grup(w, aktywny, wszystkie=wszystkie)}"
        f'<div class="settings-content" id="settingsContent" role="region" aria-live="polite">{prawa}</div>'
        f"</div>{dol}</div>"
    )
