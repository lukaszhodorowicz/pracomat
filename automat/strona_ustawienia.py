"""Strona `/ustawienia/<zakładka>`: formularze ze schematu kluczy (GET) i zapis zakładki (POST) w nowym wyglądzie.

Układ i nawigacja 7 grup leżą w `ustawienia_rama.py`. POST: znacznik formularza, sprawdzenie pól, zapis przez
`ustawienia_zapis` (kopia, podmiana atomowa); zmiana zakresu daje 400, nieaktualny czas pliku 409.
"""

from __future__ import annotations

import hmac
from collections import namedtuple
from html import escape

from automat import harmonogram, model_lokalny_panel as mlp, rama, sekret, slownik_portali_widok, ustawienia_import_firm
from automat import strona_agent_ai as sai
from automat import strona_agent_tokeny as sat
from automat import strona_chatgpt_codex as scc
from automat import strona_konta_portali as skp
from automat import ustawienia_filtry_akcje as ufa
from automat import ustawienia_fragmenty as uf
from automat import ustawienia_klucze as uk
from automat import ustawienia_modele as um
from automat import ustawienia_polaczenie as upol
from automat import ustawienia_poziom as up
from automat import ustawienia_rama as ur
from automat import ustawienia_schemat as us
from automat import ustawienia_widok as uw
from automat import ustawienia_widok_cz2 as uw2
from automat import ustawienia_zapis as uz
from automat.ikony import ikona as ikona_tabler
from automat.konfiguracja import modele_plik
from automat.strona_widok import Widok

Odp = namedtuple("Odp", "kod tresc html location", defaults=("", False, ""))
ADRESY = tuple(a for a, _, _ in uk.ZAKLADKI)
ZAPISANO = ("ok", "Zapisane. Zmiana zadziała od następnego szukania.")
BEZ_ZMIAN = ("ok", "Wszystko jest już zapisane.")
zloz_uklad = ur.zloz_uklad
def _baner(baner: tuple | None, tabler: bool = True) -> str:
    """Komunikat nad formularzem; `tabler` zostaje dla kreatora (/start), który podaje go jawnie."""
    if not baner:
        return ""
    typ = baner[0]
    kolor, ikona = {"ok": ("success", "check"), "info": ("info", "info-circle")}.get(typ, ("danger", "alert-triangle"))
    return (
        f'<div class="alert alert-{kolor} ust-baner" role="{"status" if typ != "blad" else "alert"}">'
        f'{ikona_tabler(ikona, 18)}<span>{escape(baner[1])}</span></div>'
    )


def _sekcja_zakladki(
    w: Widok, adres: str, *, wprowadzone=None, bledy=None, info=None, baner=None, polaczenie=None,
    zrodlo: str = "", lista_modeli=None, nowy_token_agenta=None, blad_tokena_agenta: str = "", aktywna: bool = True, dol=None,
) -> str:
    klucze = ur.klucze_formularza(adres, None)
    dane, czasy, problemy = ur.wczytaj(w.kon, {k.plik for k in klucze} | ({"A"} if adres == "modele" else set()))
    baner_id = "ust-baner" if aktywna else f"ust-baner-{adres}"
    czesci = [f'<div id="{baner_id}" data-ust-baner>{_baner(baner)}</div>']
    czesci += [_baner(("blad", f"Ustawienia z tej części mają błąd i nie mogę ich pokazać: {p}")) for p in problemy]
    komunikat_listy = ""
    if adres == "modele" and "M" in dane:
        dostawca = us.pobierz(dane.get("M", {}), ("model", "dostawca"))
        nowy = modele_plik.migruj_dostawce(dostawca)
        if nowy != dostawca:
            dane["M"]["model"]["dostawca"] = nowy
            czesci.append(_baner(("info", "Zmieniono dostawcę na Konto ChatGPT. Zaloguj się kodem w sekcji poniżej.")))
        dostepne = lista_modeli if lista_modeli is not None else um.lista(dane["M"], wprowadzone)
        komunikat_listy = dostepne.komunikat
        klucze, wprowadzone = um.do_widoku(klucze, dane["M"], wprowadzone, dostepne)
    if adres == "konta":
        ustawienia_kont = skp.wczytaj(w.kon)
        czesci.append(skp.sekcja(w, ustawienia_kont))
    if not problemy and (not dane or adres == "profil" and "K" not in dane):
        czesci.append('<div class="cv-card ust-pusto"><p class="m-0">Tych ustawień nie ma jeszcze na tym komputerze.</p></div>')
    if dane:
        mt_id = "ust-mt" if aktywna else f"ust-mt-{adres}"
        ukryte = f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">' + uf.mt_html(czasy, id_=mt_id)
        domyslny = '<button type="submit" name="zapisz" value="1" class="ust-domyslny" tabindex="-1" aria-hidden="true">Zapisz</button>'
        nast_cel = w.nastepne_szukanie if adres == "harmonogram" and "A" in dane else None
        formularz = uw.formularz_nowy(
            adres, klucze, dane, wprowadzone, bledy or {}, info or {}, polaczenie=polaczenie,
            aktywna=w.aktywna, zrodlo=zrodlo, nastepne=harmonogram.formatuj_nastepne(*nast_cel) if nast_cel else "",
            kon=w.kon, komunikat_listy=komunikat_listy, sekcja_id="ust-odsiew-sekcja", start_limitu=nast_cel[0] if nast_cel else None,
        )
        if adres == "modele":
            formularz = formularz.replace("<!-- konto-chatgpt -->", scc.sekcja(w), 1)
        if adres == "samodzielnosc":
            tokeny = sat.sekcja(w, nowy_token=nowy_token_agenta, blad=blad_tokena_agenta)
            formularz = formularz.replace("<!-- tokeny-agenta -->", tokeny, 1)
            if nowy_token_agenta or blad_tokena_agenta:
                formularz = formularz.replace('class="collapsible-card ust-zaaw">', 'class="collapsible-card ust-zaaw" open>', 1)
        etykieta_zapisu = "Zapisz ustawienia" if aktywna else f"Zapisz: {ur.TYTULY_ZAKLADEK[adres]}"
        form_id = f"ust-form-{adres}"
        pasek_dol = ur.pasek_zapisu(bledy, etykieta=etykieta_zapisu, formularz=form_id, czas=max(czasy.values(), default=0))
        if aktywna and dol is not None:
            dol.append(pasek_dol)
            pasek_dol = ""
        czesci.append(
            f'<form method="post" action="ustawienia/{adres}" class="ust-form" id="{form_id}" data-ust-auto="1" data-ust-js="savebar">'
            f"{ukryte}{domyslny}{formularz}{pasek_dol}</form>"
        )
        if adres == "modele":
            czesci.append(scc.formularz(w) + mlp.sekcja(w))
    czesci.append(ustawienia_import_firm.formularz(w, adres, dane, czasy))
    if adres == "samodzielnosc":
        czesci.append(sat.formularze(w))
    if adres == "konta":
        mac, _ = ustawienia_kont
        czesci.append(uw2.systemy_sekcja(mac.systemy if mac is not None else w.kon.systemy))
    return "".join(czesci)


def _bloki_zakladek(w: Widok, zakladki: tuple, aktywny: str = "", **stan) -> str:
    return "".join(
        (slownik_portali_widok.sekcja(w) if z == "szukanie" else "")  # karta słownika nad zakładką, jak na makiecie
        + f'<section class="ust-blok-zakladki" id="tab-{z}" aria-label="{escape(ur.TYTULY_ZAKLADEK[z], quote=True)}">'
        + _sekcja_zakladki(w, z, aktywna=z == aktywny, **(stan if z == aktywny else {})) + "</section>"
        for z in zakladki
    )


def tresc_wszystkie(w: Widok, *, aktywny: str) -> str:
    """Widok „Wszystkie (7)” — wszystkie 7 grup ustawień na jednym ekranie."""
    from automat import strona_zaawansowane as sz  # noqa: PLC0415

    powrot_href = "zaawansowane" if aktywny == "zaawansowane" else f"ustawienia/{aktywny}"
    baner_tip = rama.atrybuty_podpowiedzi(
        "Możesz edytować dowolną sekcję poniżej. Kliknięcie grupy w menu po lewej przewinie od razu do wybranej sekcji."
    )
    bloki = [
        f'<div class="all-mode-banner" role="note"{baner_tip}>'
        f'<span style="display:inline-flex;align-items:center;gap:7px;"><strong>Wszystkie 7 sekcji</strong> {rama.ikona_podpowiedzi()}</span>'
        f'<a class="cv-btn-outline cv-btn-sm" href="{powrot_href}">Wróć do jednej grupy</a></div>'
    ]
    for idx, grupa in enumerate(ur.GRUPY_USTAWIEN):
        gid, _, strefa, _, zakladki, _, _ = grupa
        if gid == "ocena":
            zakladki = ("samodzielnosc",)
        divider = '<div class="settings-group-divider" role="separator"></div>' if idx > 0 else ""
        if strefa == "readonly":
            wnetrze = sz.sekcja_bezpieczniki(w)
        else:
            wnetrze = ur.naglowek_grupy_i_podzakladki(zakladki[0], wszystkie=True) + _bloki_zakladek(w, zakladki)
        bloki.append(f'{divider}<div class="settings-group-block" id="section-{gid}">{wnetrze}</div>')
    return ur.zloz_uklad(w, aktywny=aktywny, prawa="".join(bloki), wszystkie=True)


def _tresc(
    w: Widok, adres: str, wprowadzone=None, bledy=None, info=None, baner=None, polaczenie=None,
    zrodlo: str = "", lista_modeli=None, nowy_token_agenta=None, blad_tokena_agenta: str = "", wszystkie: bool = False,
) -> str:
    tytul = ur.TYTULY_ZAKLADEK[adres]
    if wszystkie:
        tresc_html = tresc_wszystkie(w, aktywny=adres)
    else:
        gid = ur.GRUPA_DLA_ZAKLADKI.get(adres, "modele")
        zakladki = (adres,) if gid == "ocena" else next(g[4] for g in ur.GRUPY_USTAWIEN if g[0] == gid)
        dol = []
        prawa = (
            f'<div class="settings-group-block" id="section-{gid}">'
            f"{ur.naglowek_grupy_i_podzakladki(adres)}"
            + _bloki_zakladek(
                w, zakladki, adres, wprowadzone=wprowadzone, bledy=bledy, info=info, baner=baner, polaczenie=polaczenie,
                zrodlo=zrodlo, lista_modeli=lista_modeli, nowy_token_agenta=nowy_token_agenta,
                blad_tokena_agenta=blad_tokena_agenta, dol=dol,
            )
            + "</div>"
        )
        tresc_html = ur.zloz_uklad(w, aktywny=adres, prawa=prawa, wszystkie=False, dol="".join(dol))
    pasek_lewa, pasek_prawa = ur.pasek_gorny(w, adres, wszystkie=wszystkie)
    d = w.dane_ramy()
    return rama.strona_html(
        f"Ustawienia: {tytul}", "ustawienia", tresc_html, w.token, d["liczniki"], d["ostatnie"],
        d["nastepne"], d["wskaznik"], d["trwa"], dodatkowy_css=uw.USTAWIENIA_CSS, agent_aktywny=w.aktywna,
        pasek_lewa=pasek_lewa, pasek_prawa=pasek_prawa, stan_automatu=d["stan_automatu"],
    )


def strona(w: Widok, adres: str, zapytanie: dict) -> str | None:
    """HTML zakładki albo None, gdy takiej zakładki nie ma."""
    if adres not in ADRESY:
        return None
    baner = ZAPISANO if "zapisano" in zapytanie else BEZ_ZMIAN if "bez" in zapytanie else None
    if adres == "modele" and "zapisano" in zapytanie:
        reset = (zapytanie.get("przestawiono") or [""])[0].split(",")
        if komunikat := um.komunikat_reset(uk.dla_zakladki(adres), reset):
            baner = ("ok", ZAPISANO[1] + " " + komunikat)
    zrodlo = (zapytanie.get("sekcja" if adres == "odsiew" else "zrodlo") or [""])[0]
    return _tresc(w, adres, baner=baner, zrodlo=zrodlo, wszystkie=(zapytanie.get("widok") or [""])[0] == "wszystkie")


def _sprawdz_sekret(w: Widok, adres: str, pola: dict, fragment: bool = False) -> Odp:
    """Przycisk „Sprawdź” przy wskazaniu sekretu: odpowiada tylko „OK, n znaków” albo treścią błędu."""
    nazwa = (pola.get("sprawdz") or [""])[-1]
    k = uk.po_nazwie().get(nazwa)
    if k is None or k.typ != "sekret" or k.zakladka != adres:
        return Odp(400, uf.komunikat(False, "nieznane pole do sprawdzenia") if fragment else "nieznane pole do sprawdzenia", fragment)
    wskazanie = (pola.get(nazwa) or [""])[-1].strip()
    rzecz = "hasło" if "haslo" in nazwa else "klucz"
    if not wskazanie:
        info = ("blad", f"Wpisz najpierw, skąd wziąć {rzecz}.")
    else:
        try:
            info = ("ok", f"OK, znalazłem {rzecz} ({len(sekret.odczytaj(wskazanie))} znaków).")
        except sekret.BladSekretu as e:
            info = ("blad", str(e))
        except UnicodeDecodeError:
            info = ("blad", "błąd odczytu: plik nie jest zwykłym plikiem tekstowym")
    if fragment:
        return Odp(200, uf.komunikat(info[0] == "ok", info[1], pole=nazwa), True)
    return Odp(200, _tresc(w, adres, wprowadzone=pola, info={nazwa: info}), True)


def obsluz_post(w: Widok, seg: list, pola: dict, fragment: bool = False, pole_auto: str = "") -> Odp:
    """Zapis zakładki: `pola` to {nazwa: [wartości]} z formularza; dla `fragment=True` zwraca fragment HTML (200/400/409)."""
    if len(seg) != 1 or seg[0] not in ADRESY:
        return Odp(404, uf.komunikat(False, "nie ma takiej strony") if fragment else "nie ma takiej strony", fragment)
    if not hmac.compare_digest((pola.get("znacznik") or [""])[-1], w.zn):
        return Odp(403, uf.komunikat(False, "zły znacznik formularza") if fragment else "zły znacznik formularza", fragment)
    adres = seg[0]
    if (akcja := next((m for m in (ustawienia_import_firm, slownik_portali_widok) if m.AKCJA in pola), None)) is not None:
        return akcja.obsluz(w, adres, pola, Odp, **({"fragment": fragment} if akcja is slownik_portali_widok else {}))  # import firm / słownik
    if adres == "modele" and "chatgpt_codex" in pola:
        return Odp(303, location=cel) if (cel := scc.obsluz(w, pola["chatgpt_codex"][-1])) else Odp(400, "Nieznana akcja logowania.")
    if adres == "modele" and mlp.POLE in pola:
        return mlp.odpowiedz(w, pola, Odp, fragment)
    if adres == "samodzielnosc" and "agent_token_akcja" in pola:
        return sat.odpowiedz_post(w, adres, pola, _tresc, Odp, fragment=fragment)
    if adres == "konta" and "portal" in pola:
        kod, tresc = skp.obsluz(w, pola)
        if fragment:
            if kod == 303:
                return Odp(200, skp.sekcja(w).replace('id="ust-konta-portali"', 'id="ust-konta-portali" data-podmien="ust-konta-portali"', 1), True)
            return Odp(kod, uf.komunikat(False, tresc), True)
        return Odp(303, location=f"/{w.token}/ustawienia/konta") if kod == 303 else Odp(kod, tresc)
    if "sprawdz" in pola:
        return _sprawdz_sekret(w, adres, pola, fragment=fragment)
    if sai.PRZYCISK in pola and uk.po_nazwie()[sai.POLE].zakladka == adres:
        dane = ur.wczytaj(w.kon, {"M"})[0].get("M", {})
        oczekiwanie = upol.rozpocznij(w, pola, dane, fragment)
        html = oczekiwanie if fragment else _tresc(
            w, adres, wprowadzone=pola, polaczenie=oczekiwanie, lista_modeli=um.lista(dane, pola, tylko_z_pamieci=True)
        )
        return Odp(200, html, True)
    klucze = ur.klucze_formularza(adres, pola)
    if adres == "modele" and (not fragment or pole_auto not in {k.nazwa for k in klucze}):
        pole_auto = ""
    dane, _, _ = ur.wczytaj(w.kon, {k.plik for k in klucze})
    akcja_filtra = ufa.czy_akcja_filtra(adres, pola)
    akt_zrodlo = (
        ufa.norm_zrodlo((pola.get("_zrodlo") or [""])[-1])
        if adres == "filtry"
        else ((pola.get("_sekcja") or [""])[-1] if adres == "odsiew" else "")
    )
    pole_kom, reset, odswiez_modele = pole_auto, [], False
    if akcja_filtra:
        zmiany, bledy, akt_zrodlo, pole_kom = ufa.przygotuj_akcje(adres, klucze, pola, dane)
    else:
        if adres == "modele" and "M" in dane:
            zmiany, bledy, odswiez_modele, reset = um.zbierz_zmiany(klucze, pola, dane, pole_auto)
        else:
            zmiany, bledy = us.zbierz_zmiany(uf.klucze_do_zapisu(klucze, pole_auto) if fragment else klucze, pola, dane)
        bledy = {**up.blad_poziomu(zmiany, w.kon), **bledy}
    if bledy:
        if fragment:
            return Odp(400, uf.bledy(bledy, "Nic nie zapisałem. Popraw zaznaczone pola."), True)
        return Odp(400, _tresc(w, adres, pola, bledy, baner=("blad", "Nic nie zapisałem. Popraw zaznaczone pola."), zrodlo=akt_zrodlo), True)
    try:
        czasy = {l: int((pola.get(f"mt.{l}") or [""])[-1]) for l, zm in zmiany.items() if zm}
    except ValueError:
        msg = "w formularzu brakuje czasu pliku, odśwież stronę"
        return Odp(400, uf.komunikat(False, msg) if fragment else msg, fragment)
    try:
        pliki = us.sciezki_plikow(w.kon)
        if adres == "modele":
            scc.zapisz_modele(pliki, zmiany, czasy, dane.get("M", {}))
        else:
            uz.zapisz_wiele(pliki, zmiany, czasy)
    except uz.KonfliktCzasu:
        txt = "Ustawienia zmieniły się w tym samym czasie. Nic nie zapisałem. Odśwież stronę i wprowadź zmianę jeszcze raz."
        return Odp(409, f'<div id="ust-baner" data-podmien="ust-baner"></div>{uf.komunikat(False, txt)}' if fragment else _tresc(w, adres, baner=("blad", txt), zrodlo=akt_zrodlo), True)
    except uz.BladZapisu as e:
        return Odp(400, f'<div id="ust-baner" data-podmien="ust-baner"></div>{uf.komunikat(False, f"Nic nie zapisałem: {e}")}' if fragment else _tresc(w, adres, pola, baner=("blad", f"Nic nie zapisałem: {e}"), zrodlo=akt_zrodlo), True)
    uz.odswiez_kon_a(w.kon, zmiany.get("A"))
    komunikat_reset = um.komunikat_reset(klucze, reset)
    if fragment:
        _, czasy_po, _ = ur.wczytaj(w.kon, {k.plik for k in klucze})
        ban = _baner(ZAPISANO if any(zmiany.values()) else BEZ_ZMIAN)
        tresc = uf.po_zapisie(
            adres, czasy_po, zmiany, pole_kom, ban, lambda: _tresc(w, adres, zrodlo=akt_zrodlo),
            odswiez_filtry=akcja_filtra, odswiez_modele=odswiez_modele, kon=w.kon,
        )
        if any(zmiany.values()):
            tresc += f'<span data-ust-zapisano hidden>{ur.etykieta_czasu(max(czasy_po.values(), default=0))}</span>'
        if komunikat_reset:
            tresc += uf.komunikat(True, komunikat_reset, pole=pole_kom)
        return Odp(200, tresc, True)
    stan_q = "zapisano=1" if any(zmiany.values()) else "bez=1"
    zrodlo_q = ufa.parametr_zrodla(adres, akt_zrodlo)
    reset_q = "&przestawiono=" + ",".join(reset) if reset else ""
    return Odp(303, location=f"/{w.token}/ustawienia/{adres}?{zrodlo_q}{stan_q}{reset_q}")
