"""Nowy wygląd zakładek ustawień część 1 (profil, szukanie, ocena, samodzielność) wg makiety `docs/wyglad-2026-12/ustawienia.html`.

Układ, karty wyboru, grupy przycisków, przełączniki, chipy, suwak i przyciski −/+ opierają się na `wyglad.css` i `ustawienia.css`.
Pola spoza sekcji głównych trafiają do zwijanego bloku `.collapsible-card` „Ustawienia dodatkowe” (otwiera się sam przy błędzie).
Opisy opcji i sekcji siedzą w `data-tooltip` (bez widocznych podpisów pod opcjami).
"""

from __future__ import annotations

from html import escape
from pathlib import Path

from automat import rama
from automat import ustawienia_filtry_widok as ufw
from automat import ustawienia_kontrolki as ctl
from automat import ustawienia_odsiew_widok as uow
from automat import ustawienia_podpowiedzi as upod
from automat import ustawienia_rama as ur
from automat import ustawienia_schemat as us
from automat import ustawienia_widok_cz2 as cz2
from automat import ustawienia_ocena_widok as uow2
from automat.ustawienia_agent_widok import modele
from automat.ikony import ikona

ZAKLADKI_NOWE = ("profil", "szukanie", "filtry", "ocena", "odsiew", "samodzielnosc", "modele", "konta", "harmonogram")
USTAWIENIA_CSS = (Path(__file__).parent / "ustawienia.css").read_text(encoding="utf-8")
_sekcja, _dodatkowe_blok = ur.sekcja, ur.dodatkowe_blok

O_TOBIE_POLA = (
    ("stale_odpowiedzi.prawo_do_pracy", "Prawo do pracy w UE"),
    ("stale_odpowiedzi.sponsoring_wizy", "Potrzebuję wizy"),
)
KONTAKT_POLA = ("imie", "nazwisko", "email", "telefon", "linkedin", "kraj")
PROFIL_DOD = ("stale_odpowiedzi.zrodlo_ogloszenia", "stale_odpowiedzi.pensja", "stopka.pl", "stopka.en")
ILE_SZUKAM_POLA = ("portale.pracuj.dni", "portale.nofluffjobs.max_stron", "portale.justjoin.max_stron", "portale.rocketjobs.max_stron", "portale.remoterocketship.limit", "agregatory.okno_h")
LINKEDIN_DOD_POLA = (
    "portale.linkedin.wspolne.location", "portale.linkedin.wspolne.f_E", "portale.linkedin.tryb_listingu",
    "portale.linkedin.okno_zasiew_s", "portale.linkedin.okno_sufit_s",
)
# Pula zapytań LinkedIna (D-2026-12-17-02): własny pod-nagłówek „LinkedIn” (sekcja kluczy w schemacie).
PULA_LINKEDIN_POLA = ("portale.linkedin.zapytan_naraz", "portale.linkedin.przerwa_po_odmowie_s", "portale.linkedin.odmow_pod_rzad")


def _render_pole(k, dane: dict, wprowadzone, bledy: dict, info: dict) -> str:
    if k.typ == "grupy":
        return upod.grupy_linkedin(ctl.grupy_linkedin(dane[k.plik], wprowadzone, bledy))
    return upod.przystosuj_pole(
        ctl.pole(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""), info.get(k.nazwa)), k
    )


def _siatka(lista, dane: dict, wprowadzone, bledy: dict, info: dict, tytul: str = "") -> str:
    if not lista:
        return ""
    pola = "".join(_render_pole(k, dane, wprowadzone, bledy, info) for k in lista)
    nag = f'<h3 class="ust-sub-h3">{escape(tytul)}</h3>' if tytul else ""
    return f'<div>{nag}<div class="ust-grid-kontakt form-grid-2">{pola}</div></div>'


def _reszta(klucze, uzyte: set, dane: dict, wprowadzone, bledy: dict, info: dict) -> tuple[str, bool, int]:
    poz = [k for k in klucze if k.plik in dane and k.nazwa not in uzyte]
    return _siatka(poz, dane, wprowadzone, bledy, info), any(k.nazwa in bledy for k in poz), len(poz)


def _profil(klucze, dane: dict, wprowadzone, bledy: dict, info: dict) -> str:
    mapa = {k.nazwa: k for k in klucze if k.plik in dane}
    uzyte: set[str] = set()
    czesci: list[str] = []

    def wez(n: str):
        k = mapa.get(n)
        if k is not None:
            uzyte.add(n)
        return k

    kontakt = [k for n in KONTAKT_POLA if (k := wez(n)) is not None]
    if kontakt:
        pola_k = "".join(_render_pole(k, dane, wprowadzone, bledy, info) for k in kontakt)
        czesci.append(_sekcja("user", "Dane kontaktowe", f'<div class="cv-card ust-card"><div class="ust-grid-kontakt form-grid-2">{pola_k}</div></div>', opis="Dane umieszczane w nagłówku CV i wpisywane do formularzy rekrutacyjnych."))

    if k := wez("preferencje.tryb_pracy"):
        dojazd = "".join(_render_pole(p, dane, wprowadzone, bledy, info) for n in
                          ("preferencje.miasto_pracy", "preferencje.maks_dojazd_km") if (p := wez(n)))
        czesci.append(
            _sekcja(
                "map-pin",
                "Gdzie chcesz pracować",
                f'<div class="cv-card ust-card tryb-i-dojazd">{upod.tryb_pracy(ctl.tryb_pracy(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, "")), k.opis)}<div class="pola-dojazdu">{dojazd}</div></div>',
                opis="Wybierz jeden lub kilka akceptowanych trybów pracy.",
            )
        )

    switche = [
        upod.wybor_tak_nie_karta(
            ctl.wybor_tak_nie_karta(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""), etykieta=etyk),
            k.opis,
        )
        for n, etyk in O_TOBIE_POLA
        if (k := wez(n)) is not None
    ]
    if switche:
        czesci.append(_sekcja("list-check", "O Tobie", f'<div class="ust-grid-sw">{"".join(switche)}</div>', opis="Stałe odpowiedzi wpisywane automatycznie w formularzach rekrutacyjnych."))

    para_kart = []
    if k := wez("preferencje.stanowiska"):
        para_kart.append(upod.chipy_lista(ctl.chipy_lista(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""), karta=True, ikona_naglowka="briefcase", tytul="Stanowiska")))
    if k := wez("preferencje.prog_stawki"):
        para_kart.append(upod.stawka_suwak(ctl.stawka_suwak(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""))))
    if para_kart:
        czesci.append(f'<div class="ust-grid-2">{"".join(para_kart)}</div>')

    dod = [k for n in PROFIL_DOD if (k := wez(n)) is not None]
    reszta_html, reszta_bl, reszta_n = _reszta(klucze, uzyte, dane, wprowadzone, bledy, info)
    czesci.append(_dodatkowe_blok(_siatka(dod, dane, wprowadzone, bledy, info) + reszta_html, otwarte=any(k.nazwa in bledy for k in dod) or reszta_bl, ile=len(dod) + reszta_n, opis="Zawiera: stałe odpowiedzi o źródle i pensji oraz stopki listu (PL / EN)."))
    return "".join(czesci)


def _szukanie(klucze, dane: dict, wprowadzone, bledy: dict, info: dict) -> str:
    mapa = {k.nazwa: k for k in klucze if k.plik in dane}
    uzyte: set[str] = set()
    czesci: list[str] = []

    def wez(n: str):
        k = mapa.get(n)
        if k is not None:
            uzyte.add(n)
        return k

    portale = [k for k in klucze if k.plik in dane and k.nazwa.endswith(".wlaczony")]
    uzyte.update(k.nazwa for k in portale)
    if portale:
        wlaczone = sum(1 for k in portale if us.obecna(k, dane[k.plik]))
        kafle = "".join(
            upod.portal_karta(
                ctl.portal_karta(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""), idx),
                k.opis,
            )
            for idx, k in enumerate(portale)
        )
        plak = (
            f'<span class="static-badge {"green" if wlaczone > 0 else "red"} tabular">'
            f'<span class="badge-dot" aria-hidden="true"></span>{wlaczone} z {len(portale)} włączonych</span>'
        )
        czesci.append(
            _sekcja(
                "world",
                "Gdzie szukam ofert",
                f'<div class="cv-card ust-card"><div class="ust-grid-portale portal-toggle-grid">{kafle}</div></div>',
                opis="Wyłącz portale, z których nie chcesz pobierać ogłoszeń.",
                plakietka=plak,
            )
        )

    frazy_karty = [
        upod.chipy_lista(
            ctl.chipy_lista(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""), karta=True, ikona_naglowka=ik)
        )
        for n, ik in (("portale.pracuj.frazy", "search"), ("agregatory.frazy", "world"))
        if (k := wez(n)) is not None
    ]
    if frazy_karty:
        czesci.append(f'<div class="ust-grid-2">{"".join(frazy_karty)}</div>')

    if k := wez("portale.linkedin.grupy"):
        tip = rama.atrybuty_podpowiedzi(k.opis, kotwica=".ust-sec-h2")
        czesci.append(
            f'<section class="cv-card ust-card"{tip}>'
            f'<h2 class="ust-sec-h2">{ikona("briefcase", 18)}<span>{escape(k.etykieta)}</span>{rama.ikona_podpowiedzi()}</h2>'
            f'<div id="ust-grupy-linkedin">{upod.grupy_linkedin(ctl.grupy_linkedin(dane[k.plik], wprowadzone, bledy))}</div></section>'
        )

    ile = [k for n in ILE_SZUKAM_POLA if (k := wez(n)) is not None]
    li = [k for n in LINKEDIN_DOD_POLA if (k := wez(n)) is not None]
    pula = [k for n in PULA_LINKEDIN_POLA if (k := wez(n)) is not None]
    reszta_html, reszta_bl, reszta_n = _reszta(klucze, uzyte, dane, wprowadzone, bledy, info)
    dod_html = (_siatka(ile, dane, wprowadzone, bledy, info, "Ile szukam")
                + _siatka(li, dane, wprowadzone, bledy, info, "LinkedIn, ustawienia dodatkowe")
                + _siatka(pula, dane, wprowadzone, bledy, info, pula[0].sekcja if pula else ""))
    czesci.append(
        _dodatkowe_blok(
            dod_html + reszta_html,
            otwarte=any(k.nazwa in bledy for k in (*ile, *li, *pula)) or reszta_bl,
            ile=len(ile) + len(li) + len(pula) + reszta_n,
            opis="Zawiera: limity stron i świeżości dla portali oraz szczegółowe parametry LinkedIn.",
        )
    )
    return "".join(czesci)


def _ocena(klucze, dane: dict, wprowadzone, bledy: dict, info: dict) -> str:
    sekcje: dict[str, list] = {}
    for k in klucze:
        if k.plik in dane:
            sekcje.setdefault(k.sekcja, []).append(k)
    ikony = {
        "Które oferty trafiają do kolejki": "list-check",
        "Wstępne przeglądanie ofert": "search",
        "Wzorce trybu pracy i odsiewu": "adjustments",
        "Alarm ofert AI": "sparkles",
        "Progi wstępnego przeglądania": "list-check",
    }
    czesci = []
    for nazwa, lista in sekcje.items():
        zwykle, zaaw = [k for k in lista if not k.zwiniete], [k for k in lista if k.zwiniete]
        glowne = (
            '<div class="cv-card ust-card">'
            '<div class="ust-grid-kontakt form-grid-2">'
            + "".join(_render_pole(k, dane, wprowadzone, bledy, info) for k in zwykle)
            + "</div></div>"
            if zwykle
            else ""
        )
        dod = _dodatkowe_blok(
            _siatka(zaaw, dane, wprowadzone, bledy, info),
            otwarte=any(k.nazwa in bledy for k in zaaw),
            ile=len(zaaw),
        )
        czesci.append(_sekcja(ikony.get(nazwa, "adjustments"), nazwa, f"{glowne}{dod}"))
    return "".join(czesci)


def _samodzielnosc(klucze, dane: dict, wprowadzone, bledy: dict, info: dict) -> str:
    mapa = {k.nazwa: k for k in klucze if k.plik in dane}
    uzyte: set[str] = set()
    czesci: list[str] = []

    def wez(n: str):
        k = mapa.get(n)
        if k is not None:
            uzyte.add(n)
        return k

    czesci.append(uow2.karty(wez, dane, wprowadzone, bledy))
    dodatkowe = []
    if k := wez("wysylka.z_panelu"):
        dodatkowe.append(upod.przelacznik_karta(ctl.przelacznik_karta(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, "")), k.opis))
    if k := wez("auto_odrzut_powody"):
        dodatkowe.append(upod.przystosuj_pole(ctl.podzbior_kafle(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, "")), k))

    liczba_osobnych = len(dodatkowe)
    agent = [k for n in ("agent.tryb", "agent.cykle_dziennie") if (k := wez(n)) is not None]
    if agent:
        dodatkowe.append(_siatka(agent, dane, wprowadzone, bledy, info, "Zewnętrzny agent"))

    reszta_html, reszta_bl, reszta_n = _reszta(klucze, uzyte, dane, wprowadzone, bledy, info)
    czesci.append(
        _dodatkowe_blok(
            "".join(dodatkowe) + reszta_html + "<!-- tokeny-agenta -->",
            otwarte=any(n in bledy for n in ("wysylka.z_panelu", "auto_odrzut_powody", "agent.tryb", "agent.cykle_dziennie")) or reszta_bl,
            ile=liczba_osobnych + len(agent) + reszta_n,
            opis="Zawiera ustawienia wysyłki, zewnętrznego agenta i odświeżania postępu.",
        )
    )
    return "".join(czesci)


RENDEROWANIE = {
    "profil": _profil,
    "szukanie": _szukanie,
    "filtry": ufw.widok_filtry,
    "ocena": _ocena,
    "odsiew": uow.widok_odsiew,
    "samodzielnosc": _samodzielnosc,
    "modele": modele,
    "konta": cz2.konta,
    "harmonogram": cz2.harmonogram,
}


def formularz_nowy(
    adres: str, klucze, dane: dict, wprowadzone, bledy: dict, info: dict,
    polaczenie=None, aktywna: bool = True, zrodlo: str = "", nastepne: str = "", kon=None, komunikat_listy="",
    sekcja_id: str = "ust-filtry-sekcja", start_limitu=None,
) -> str:
    """Składa sekcje formularza dla dowolnej zakładki ustawień w nowym układzie."""
    if adres == "modele":
        return modele(klucze, dane, wprowadzone, bledy, info, polaczenie=polaczenie, aktywna=aktywna, kon=kon, komunikat_listy=komunikat_listy)
    if adres == "harmonogram":
        return cz2.harmonogram(klucze, dane, wprowadzone, bledy, info, nastepne=nastepne, start_limitu=start_limitu)
    if adres == "filtry":
        return ufw.widok_filtry(klucze, dane, wprowadzone, bledy, info, zrodlo=zrodlo)
    if adres == "odsiew":
        return uow.widok_odsiew(klucze, dane, wprowadzone, bledy, info, sekcja=zrodlo, sekcja_id=sekcja_id)
    return RENDEROWANIE[adres](klucze, dane, wprowadzone, bledy, info)
