"""Nowy wygląd zakładek ustawień część 2 (modele, konta, harmonogram) oraz tabela systemów wg `docs/wyglad-2026-12/ustawienia.html`.

Wszystkie klucze zachowują swoje nazwy pól formularza i ścieżki TOML.
Opisy opcji i sekcji trafiają wyłącznie do `data-tooltip` z ikoną `.tip-indicator` (bez widocznych podpisów pod opcjami).
"""

from __future__ import annotations

from html import escape

from automat import rama
from automat import ustawienia_klucze_modele as ukm
from automat import ustawienia_kontrolki as ctl
from automat import ustawienia_podpowiedzi as upod
from automat import ustawienia_rama as ur
from automat import ustawienia_schemat as us
from automat.ustawienia_klucze_szukanie import NAZWY_PORTALI

_sekcja, _dodatkowe_blok = ur.sekcja, ur.dodatkowe_blok

WYSYLKA_DOD_POLA = ("wysylka.milczenie_min", "limity.czekaj_na_potwierdzenie_s", "pracuj.usuwaj_najstarsze_cv")
POCZTA_DOD_POLA = ("poczta.host", "poczta.port", "poczta.nadawca", "poczta.haslo")
CHROME_DOD_POLA = (
    "przegladarka.program", "przegladarka.profil", "przegladarka.ekran", "przegladarka.proxy",
    "przegladarka.proxy_adres_oczekiwany", "przegladarka.adres_sprawdzenia_adresu",
    "przegladarka.min_wolna_pamiec_mb", "przegladarka.limit_startu_s",
    "przegladarka.odczekanie_po_odmowie_min", "przegladarka.bez_piaskownicy",
)
POWIADOM_KARTY = (
    ("powiadomienie.plik", "Raport szukania do pliku", "Zapisuje raport po każdym szukaniu w pliku na dysku"),
    ("powiadomienie.webhook_url", "Raport szukania na adres", "Wysyła raport po każdym szukaniu na wskazany adres HTTP"),
    ("powiadomienie.polecenie", "Alarmy z przeglądania ofert", "Uruchamia program, gdy przeglądanie ofert zgłosi alarm"),
)


def _siatka(lista, dane: dict, wprowadzone, bledy: dict, info: dict, tytul: str = "") -> str:
    if not lista:
        return ""
    pola = "".join(
        upod.przystosuj_pole(
            ctl.pole(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""), info.get(k.nazwa)), k
        )
        for k in lista
    )
    nag = f'<h3 class="ust-sub-h3">{escape(tytul)}</h3>' if tytul else ""
    return f'<div>{nag}<div class="ust-grid-kontakt form-grid-2">{pola}</div></div>'


def _reszta(klucze, uzyte: set, dane: dict, wprowadzone, bledy: dict, info: dict) -> tuple[str, bool, int]:
    poz = [k for k in klucze if k.plik in dane and k.nazwa not in uzyte]
    return _siatka(poz, dane, wprowadzone, bledy, info), any(k.nazwa in bledy or k.nazwa in info for k in poz), len(poz)


def _grupa_inline(
    k, wartosc, wprowadzone, blad: str, etykieta: str | None = None, opcje_dozwolone=None, *,
    bez_pustej: bool = False, limit: int = 0, tagi=None,
) -> str:
    """Kompaktowa grupa przycisków radio `.opt-btn` (bez `<select>`)."""
    t = ctl.teksty(k, wartosc, wprowadzone)
    aktualna, n = (t[-1] if t else ""), ctl._a(k.nazwa)
    opcje = list(k.opcje if opcje_dozwolone is None else opcje_dozwolone)
    niedostepna = ""
    if aktualna and aktualna not in [str(o[0]) for o in opcje]:
        nazwa_obca = dict(k.opcje).get(aktualna, aktualna)
        if opcje_dozwolone is None:
            opcje.append((aktualna, f"{nazwa_obca} (ustawione poza tym ekranem)"))
        else:
            zapisana = str(wartosc or "")
            niedostepna = (
                f'<input type="hidden" name="{n}" value="{ctl._a(zapisana)}">'
                f'<span class="static-badge amber">{escape(nazwa_obca)} niedostępna na tym komputerze</span>'
            )
    def przycisk(opcja):
        wartosc_opcji, nazwa = opcja
        dopisek = (tagi or {}).get(wartosc_opcji)
        tag = f'<span class="opt-btn-tag">{escape(dopisek)}</span>' if dopisek else ""
        return (
            '<label class="opt-btn ust-radio-btn">'
            f'<input class="ust-sr-input" type="radio" name="{n}" value="{ctl._a(wartosc_opcji)}"'
            f'{" checked" if str(wartosc_opcji) == aktualna else ""}>'
            f'<span>{escape(nazwa)}</span>{tag}</label>'
        )

    if limit and len(opcje) > limit:
        glowne = opcje[:limit]
        zaznaczona = next((o for o in opcje[limit:] if str(o[0]) == aktualna), None)
        if zaznaczona:
            glowne = [*glowne[:-1], zaznaczona]
        inne = [o for o in opcje if o not in glowne]
        przyciski = "".join(map(przycisk, glowne)) + (
            f'<details class="ust-wiecej-opcji"><summary class="opt-btn">+ {len(inne)} innych</summary>'
            f'<div class="ust-btn-row">{"".join(map(przycisk, inne))}</div></details>'
        )
    else:
        przyciski = "".join(map(przycisk, opcje))
    domyslna = ""
    if opcje_dozwolone is not None:
        domyslna = dict(opcje_dozwolone).get(k.domyslna, opcje_dozwolone[0][1])
    if not bez_pustej and "" not in dict(opcje):
        przyciski += upod.zamien_radio_btn(ctl.przycisk_nie_wybrano(k, aktualna, domyslna))
    tytul = etykieta if etykieta is not None else k.etykieta
    return f'<div class="ust-btn-row cv-btn-group" data-pole="{n}" role="radiogroup" aria-label="{ctl._a(tytul)}">{niedostepna}{przyciski}{ctl._blad_html(blad)}</div>'


def konta(klucze, dane: dict, wprowadzone, bledy: dict, info: dict, **_) -> str:
    """Zakładka Przeglądarka i konta (`/ustawienia/konta`): przełącznik maila, przeglądarka i blok dodatkowy."""
    mapa, uzyte, czesci = {k.nazwa: k for k in klucze if k.plik in dane}, set(), []

    def wez(n: str):
        if (k := mapa.get(n)) is not None:
            uzyte.add(n)
        return k

    glowne = []
    if k := wez("poczta.wlaczona"):
        glowne.append(
            upod.przelacznik_karta(
                ctl.przelacznik_karta(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""), opis="Gdy ogłoszenie podaje adres zamiast formularza")
            )
        )
    if k := wez("przegladarka.rodzaj"):
        dostepne = ukm.dostepne_przegladarki()
        tip = rama.atrybuty_podpowiedzi(k.opis, kotwica=".control-label")
        ik_tip = rama.ikona_podpowiedzi() if k.opis else ""
        glowne.append(
            f'<div class="cv-card ust-card"{tip}><div class="ust-browser-body">'
            f'<span class="control-label">Przeglądarka do wysyłki{ik_tip}</span>'
            f'{_grupa_inline(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""), "Przeglądarka do wysyłki", opcje_dozwolone=dostepne)}</div></div>'
        )
    if glowne:
        czesci.append(_sekcja("send", "Wysyłka i przeglądarka", f'<div class="ust-grid-2">{"".join(glowne)}</div>'))

    wys = [k for n in WYSYLKA_DOD_POLA if (k := wez(n)) is not None]
    pocz = [k for n in POCZTA_DOD_POLA if (k := wez(n)) is not None]
    chr_ = [k for n in CHROME_DOD_POLA if (k := wez(n)) is not None]
    reszta_html, reszta_bl, reszta_n = _reszta(klucze, uzyte, dane, wprowadzone, bledy, info)
    dod_html = (
        _siatka(wys, dane, wprowadzone, bledy, info, "Wysyłka zgłoszeń")
        + _siatka(pocz, dane, wprowadzone, bledy, info, "Wysyłanie maili")
        + _siatka(chr_, dane, wprowadzone, bledy, info, "Chrome do wysyłki")
        + reszta_html
    )
    otwarte = any(k.nazwa in bledy or k.nazwa in info for k in (*wys, *pocz, *chr_)) or reszta_bl or not glowne
    czesci.append(
        _dodatkowe_blok(
            dod_html,
            otwarte=otwarte,
            ile=len(wys) + len(pocz) + len(chr_) + reszta_n,
            opis="Zawiera: limity wysyłki, dane serwera poczty SMTP oraz ustawienia Chrome i proxy.",
        )
    )
    return "".join(czesci)


def _powiadom_switch(k, wartosc, tytul: str, opis: str) -> str:
    cel_id = ctl._id(k.nazwa)
    wl, sw_id = bool(str(wartosc or "").strip()), f"sw-{cel_id}"
    tip = rama.atrybuty_podpowiedzi(opis, kotwica=".switch-card-title")
    ik_tip = rama.ikona_podpowiedzi() if opis else ""
    return (
        f'<div class="ust-sw-wrap" data-ust-js="powiadom-sw" data-ust-powiadom-sw="{ctl._a(k.nazwa)}">'
        f'<label class="ust-sw-card switch-card{" on" if wl else ""}" for="{sw_id}"{tip}>'
        '<span class="switch-card-main">'
        f'<span class="switch-card-title">{escape(tytul)}{ik_tip}</span>'
        "</span>"
        '<span class="ust-sw-ctl">'
        f'<input class="ust-switch-input" type="checkbox" role="switch" id="{sw_id}"'
        f'{" checked" if wl else ""} data-ust-cel="{cel_id}" aria-label="{ctl._a(tytul)}">'
        "</span></label></div>"
    )


def harmonogram(klucze, dane: dict, wprowadzone, bledy: dict, info: dict, nastepne: str = "", start_limitu=None, **_) -> str:
    """Zakładka Harmonogram i powiadomienia (`/ustawienia/harmonogram`): rytm, przełączniki w kartach, ścieżki w bloku."""
    mapa, uzyte, czesci = {k.nazwa: k for k in klucze if k.plik in dane}, set(), []

    def wez(n: str):
        if (k := mapa.get(n)) is not None:
            uzyte.add(n)
        return k

    harm_klucze = {
        n: k
        for n in ("harmonogram.tryb", "harmonogram.co", "harmonogram.jednostka", "harmonogram.godziny")
        if (k := wez(n)) is not None
    }
    if len(harm_klucze) == 4:
        czesci.append(
            _sekcja(
                "clock",
                "Rytm szukania",
                upod.harmonogram_karta(ctl.harmonogram_karta(harm_klucze, dane["A"], wprowadzone, bledy, nastepne=nastepne, start_limitu=start_limitu)),
            )
        )

    switche, pola_dod = [], []
    for nazwa, tytul, opis in POWIADOM_KARTY:
        if (k := wez(nazwa)) is not None:
            switche.append(_powiadom_switch(k, us.obecna(k, dane[k.plik]), tytul, opis))
            pola_dod.append(k)
    if k := wez("powiadomienie.max_ofert"):
        pola_dod.append(k)
    if switche:
        czesci.append(
            _sekcja(
                "mail",
                "Powiadomienia",
                f'<div class="ust-grid-sw">{"".join(switche)}</div>',
                opis="Włącz kanały powiadomień; szczegółowe ścieżki i adresy znajdziesz w bloku poniżej.",
            )
        )

    reszta_html, reszta_bl, reszta_n = _reszta(klucze, uzyte, dane, wprowadzone, bledy, info)
    czesci.append(
        _dodatkowe_blok(
            _siatka(pola_dod, dane, wprowadzone, bledy, info) + reszta_html,
            otwarte=any(k.nazwa in bledy for k in pola_dod) or reszta_bl,
            etykieta="Adresy, ścieżki i szczegóły powiadomień",
            ile=len(pola_dod) + reszta_n,
            opis="Zawiera: ścieżkę pliku raportu, adres webhooka, limit ofert w raporcie i program alarmów.",
        )
    )
    return "".join(czesci)


def systemy_sekcja(systemy) -> str:
    """Tabela systemów rekrutacyjnych tylko do odczytu w nowej karcie `.table-card`."""
    wiersze = []
    for s in sorted(systemy.values(), key=lambda x: x.nazwa):
        wysylka = "Ręczna: klikasz Ty" if s.tryb_wysylki == "reczna" else "Automatyczna"
        logowanie = (
            '<span class="static-badge amber"><span class="badge-dot" aria-hidden="true"></span>Tak</span>'
            if (s.wymaga_logowania or s.adres_logowania)
            else '<span class="static-badge gray">Nie</span>'
        )
        proba = (
            '<span class="static-badge green"><span class="badge-dot" aria-hidden="true"></span>Tak</span>'
            if s.zaliczony
            else '<span class="static-badge gray">Jeszcze nie</span>'
        )
        wiersze.append(f"<tr><td><strong>{escape(NAZWY_PORTALI.get(s.nazwa, s.nazwa))}</strong></td><td>{wysylka}</td><td>{logowanie}</td><td>{proba}</td></tr>")
    tabela = (
        '<div class="table-card"><div class="table-scroll"><table class="cv-table ust-table">'
        f"<thead><tr><th>System</th><th>Wysyłka</th><th>Wymaga logowania</th><th>Sprawdzony w próbie</th></tr></thead><tbody>{''.join(wiersze)}</tbody></table></div></div>"
    )
    return _sekcja(
        "briefcase",
        "Systemy rekrutacyjne",
        tabela,
        opis="Tylko do podglądu. Logowanie do serwisów robisz sam, w oknie przeglądarki.",
    )
