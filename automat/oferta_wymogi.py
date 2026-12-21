"""Karta „Wymogi ogłoszenia” na ekranie Teczka oferty: oceny wymogów z koszyków jako tabela (makieta `teczka-oferty-wymogi.html`, wariant A).

Stan karty wynika z kolumn oferty: „Dopasowanie wymogów” (`odsiew.dopasowanie_magazyn`), „Wymogi”
(`odsiew.wymogi_magazyn`), „Ocena wstępna” starszych ofert i zatrzymania oceny z powodem „brak procentu”.
Wymogi są obcą treścią z ogłoszenia, więc do HTML-a trafiają wyłącznie po `html.escape`.
W stanie zatrzymania karta ma przycisk „Pisz mimo to” (ta sama akcja `pisz_mimo_to` co pod krokiem ocena), a po kliknięciu
(`zlecone`) wyłączony „Zlecono pisanie CV”.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from html import escape
from pathlib import Path

from automat import odswiez, oferta_wymogi_baza as owb, rama
from automat import oferty_filtry as of
from automat import stan as st
from automat.dopasowanie_wymogow import BRAK, CZESCIOWE, MOCNE, NIE_DOTYCZY, znak
from automat.ikony import ikona
from odsiew import dopasowanie_magazyn, wymogi_magazyn
from odsiew.duble import DOPISEK_DUBLA
from odsiew.wymogi_wynik import STAN_ZA_DLUGIE, TYP_KLUCZOWY, czy_gotowe, jako_lista

RODZAJ_ZYWY = "oferta-wymogi"
POWOD_ZATRZYMANIA = "brak procentu"

# znak oceny -> (klasa ikony, znak ikony, opis) jak `OCENY_WYMOGOW` w makiecie
OCENY = {
    MOCNE: ("ok", "✓", "Pełne"),
    CZESCIOWE: ("warn", "!", "Częściowe"),
    BRAK: ("fail", "✕", "Brak"),
    NIE_DOTYCZY: ("neutral", "−", "Nie dotyczy"),
    None: ("pending", "…", "Bez oceny"),
}
RODZAJE = {TYP_KLUCZOWY: "Kluczowy", "mile_widziany": "Mile widziany"}

# teksty stanów z `STANY_WYMOGOW` makiety: (etykieta, opis)
OCZEKUJE = ("Czeka na ocenę", "Wymogi są gotowe do oceny.")
BLAD_OCENY = ("Błąd oceny", "Ocena wróci w następnym cyklu.")
PUSTE = ("Brak wymogów", "W ogłoszeniu nie ma wymogów.")
BLAD_ODCZYTU = ("Wymogi niedostępne", "Nie udało się odczytać wymogów z ogłoszenia.")
ZA_DLUGIE = ("Wymogi niedostępne", "Ogłoszenie jest za długie, żeby odczytać wymogi.")
STARSZA = ("Starsza oferta", "Wynik pochodzi z wcześniejszej oceny. Lista wymogów nie została zapisana.")
BLIZNIAK = "Bliźniacza oferta"
ZATRZYMANA = "Czeka na Twoją decyzję"
AKCJA_PISANIA = "pisz_mimo_to"
NAPIS_PRZYCISKU = "Pisz mimo to"
NAPIS_ZLECONO = "Zlecono pisanie CV"

_DUBEL = re.compile(re.escape(DOPISEK_DUBLA) + r"\s+(?:\d+/)?(\d+)")


@dataclass
class Widok:
    """Dane karty w jednym stanie makiety (`klucz` to nazwa stanu z przełącznika makiety)."""

    klucz: str
    procent: float | None = None
    etykieta: str = ""
    opis: str = ""
    wiersze: list = field(default_factory=list)  # [(tekst, typ, znak albo None, koszyk)]
    ocenione: bool = False
    liczby: dict = field(default_factory=dict)
    zlecone: bool = False
    meta_wierszy: list = field(default_factory=list)
    wyslana: bool = False
    wersja_koszykow: str = ""


def _wiersze_ocen(wynik: dict, mapa_koszykow: dict[str, str] | None = None) -> tuple[list, list]:
    pozycje = [p for p in wynik.get("pozycje") or [] if isinstance(p, dict)]
    pozycje.sort(key=lambda p: (p.get("typ") != TYP_KLUCZOWY, p.get("nr") if isinstance(p.get("nr"), int) else 0))
    wiersze, meta = [], []
    for i, p in enumerate(pozycje, 1):
        koszyk = owb.nazwa_koszyka(str(p.get("koszyk") or ""), mapa_koszykow)
        nr = p.get("nr") if isinstance(p.get("nr"), int) else i
        wiersze.append((str(p.get("wymog") or ""), p.get("typ"), znak(p.get("znak")), koszyk))
        meta.append({"nr": nr, "podpowiedzi": list(p.get("podpowiedzi") or [])})
    return wiersze, meta


def _wiersze_bez_ocen(wymogi: dict | None) -> list:
    if not czy_gotowe(wymogi):
        return []
    return [(w["tekst"], w["typ"], None, "") for w in jako_lista(wymogi)]


def _wymogi_niedostepne(wymogi: dict) -> tuple[str, str]:
    return ZA_DLUGIE if wymogi.get("stan") == STAN_ZA_DLUGIE else BLAD_ODCZYTU


def _zdanie(tekst: str) -> str:
    t = str(tekst or "").strip().rstrip(".")
    return f"{t[:1].upper()}{t[1:]}." if t else ""


def _zatrzymana_na_ocenie(a: dict | None) -> bool:
    return bool(a) and a.get("stan") == st.ZATRZYMANA and POWOD_ZATRZYMANIA in str(a.get("powod") or "").lower()


def _opis_zatrzymania(wynik: dict | None, wymogi: dict | None, a: dict | None) -> str:
    """Powód braku procentu z danych oferty; bez danych zostaje tekst makiety."""
    if wymogi and not czy_gotowe(wymogi):
        return _wymogi_niedostepne(wymogi)[1]
    if wynik and wynik.get("stan") == "brak_procentu":
        return PUSTE[1] if not wynik.get("pozycje") else _zdanie(wynik.get("powod"))
    if not wynik and not wymogi:
        return "Lista wymogów nie została zapisana."
    powod = str((a or {}).get("powod") or "").lower()
    reszta = powod.split(POWOD_ZATRZYMANIA, 1)[1].strip(" :;—-") if POWOD_ZATRZYMANIA in powod else ""
    return _zdanie(reszta) or BLAD_ODCZYTU[1]


def stan_karty(oferta: dict, a: dict | None = None, zlecone: bool = False, *, dane: Path | None = None) -> Widok | None:
    """Stan karty (a–g z karty makiety) albo None, gdy oferta nie ma żadnych danych o wymogach.

    `zlecone`: po „Pisz mimo to” (kontrola „ocena” zdjęta, pisanie w toku) karta zostaje w stanie zatrzymania z wyłączonym przyciskiem.
    """
    wynik = dopasowanie_magazyn.odczytaj(oferta)
    wymogi = wymogi_magazyn.odczytaj(oferta)
    ocena = str(oferta.get("ocena") or "")
    stan_wyniku = (wynik or {}).get("stan")
    bez_procentu = not (stan_wyniku == "ok" and wynik.get("procent") is not None)
    if _zatrzymana_na_ocenie(a) or (zlecone and bez_procentu):
        opis = _opis_zatrzymania(wynik, wymogi, a)
        return Widok("zatrzymana", etykieta=ZATRZYMANA, opis=opis, zlecone=zlecone)
    if stan_wyniku == "ok" or (stan_wyniku == "brak_procentu" and wynik.get("pozycje")):
        liczby = wynik.get("liczby") or {}
        mapa_k = owb.nazwy_koszykow(dane)
        wiersze, meta = _wiersze_ocen(wynik, mapa_k)
        wykl = owb.wykluczone_wymogi(dane)
        cofalne = (
            owb.cofalne_braki_oferty(dane, int(oferta["tab"]), int(oferta["id"]))
            if dane and oferta.get("tab") is not None and oferta.get("id") is not None
            else {}
        )
        for (tekst, _, _, _), m in zip(wiersze, meta):
            kl = owb.klucz_wymogu(tekst)
            m["wykluczony"] = kl in wykl
            m["cofnij_id"] = cofalne.get(kl, "")
            m["mapa_koszykow"] = mapa_k
        return Widok(
            "ocenione", wynik.get("procent"), wiersze=wiersze, ocenione=True, liczby=liczby,
            meta_wierszy=meta, wyslana=owb.czy_wyslana(oferta, a),
            wersja_koszykow=str(wynik.get("wersja_koszykow") or ""),
        )
    if stan_wyniku == "brak_procentu":
        return Widok("puste", None, *PUSTE)
    if stan_wyniku == "blad_oceny":
        return Widok("blad-oceny", None, *BLAD_OCENY, wiersze=_wiersze_bez_ocen(wymogi) or _wiersze_ocen(wynik)[0])
    if not wynik and (dubel := _DUBEL.search(ocena)):
        procent = of.ocena_procent(oferta)
        opis = f"Przepisano z oferty #{dubel.group(1)}. Ta oferta nie ma własnej listy ocen."
        return Widok("blizniak", procent if procent >= 0 else None, BLIZNIAK, opis)
    if wymogi and czy_gotowe(wymogi):
        return Widok("oczekuje", None, *OCZEKUJE, wiersze=_wiersze_bez_ocen(wymogi))
    if wymogi:
        return Widok("za-dlugie" if wymogi.get("stan") == STAN_ZA_DLUGIE else "blad-odczytu", None, *_wymogi_niedostepne(wymogi))
    procent = of.ocena_procent(oferta)
    if procent >= 0:
        return Widok("starsza", procent, *STARSZA)
    return None


def _procent(procent: float | None) -> str:
    return "Brak" if procent is None else f"{round(procent)}%"


def _wiersz(
    tekst: str, typ: str | None, z: str | None, koszyk: str, ocenione: bool,
    *, meta: dict | None = None, wyslana: bool = False, aktywna: bool = True,
) -> str:
    klasa, ikona_znak, opis = OCENY[z if ocenione else None]
    pominiety = klasa == "neutral"
    if pominiety:
        dymek = "Ten wymóg nie liczy się do procentu dopasowania."
    elif ocenione:
        dymek = f"Koszyk „{koszyk}”" if koszyk else opis
    else:
        dymek = "Ten wymóg czeka na ocenę."
    dodatek, atryb_uzup = "", ""
    if meta and ocenione:
        atryb_uzup = f' data-wymog-nr="{int(meta["nr"])}"'
        if not wyslana and z in (CZESCIOWE, BRAK):
            from automat import serwer_wymogi_uzup as swu  # noqa: PLC0415

            dane_u = swu.dane_wiersza(meta["nr"], z, koszyk, meta.get("podpowiedzi") or [], mapa_koszykow=meta.get("mapa_koszykow"))
            atryb_uzup += f' data-uzup-wiersz="{escape(json.dumps(dane_u, ensure_ascii=False), quote=True)}"'
            if meta.get("cofnij_id"):
                cid = escape(str(meta["cofnij_id"]), quote=True)
                wyl = "" if aktywna else " disabled"
                dodatek = f'<br><span class="uzup-nota">Zapisane: nie masz tego.<button type="button" data-uzup-cofnij="{cid}"{wyl}>Cofnij</button></span>'
            elif not meta.get("wykluczony"):
                wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
                dodatek = f'<br><button type="button" class="uzup-otworz" data-uzup-otworz="{int(meta["nr"])}"{wyl}>+ Uzupełnij</button>'
    atrybuty = (
        f' tabindex="0"{rama.atrybuty_podpowiedzi(f"{opis} · {dymek}")}'
        f' data-tooltip-title="{escape(opis, quote=True)}"{atryb_uzup}'
    )
    ik = f'<span class="status-icon-circle {klasa}" role="img" aria-label="{escape(opis, quote=True)}">{ikona_znak}</span>'
    rodzaj = escape(RODZAJE.get(str(typ), str(typ or "")))
    klasy = "wymog poza-ocena" if pominiety else "wymog"
    return (
        f'<tr class="{klasy}"{atrybuty}><td>{escape(tekst)}{dodatek}</td>'
        f'<td><span class="wymog-rodzaj">{rodzaj}</span></td><td>{ik}</td></tr>'
    )


def _podsumowanie(v: Widok) -> str:
    if not v.ocenione:
        return escape(v.opis)
    n = v.liczby
    return escape(
        f"{n.get('mocne', 0)} pełne, {n.get('czesciowe', 0)} częściowe, "
        f"{n.get('braki', 0)} brak, {n.get('nie_dotyczy', 0)} nie dotyczy"
    )


def _przycisk(v: Widok, oferta: dict, zn: str, aktywna: bool) -> str:
    """„Pisz mimo to” pod podsumowaniem w stanie zatrzymania; po kliknięciu wyłączony „Zlecono pisanie CV”."""
    if v.klucz != "zatrzymana" or oferta.get("tab") is None or oferta.get("id") is None:
        return ""
    sufiks = f'{ikona("file-text", 14)} '
    if v.zlecone:
        return f'<button type="button" class="cv-btn-primary wymogi-akcja" disabled>{sufiks}{NAPIS_ZLECONO}</button>'
    pola = "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(x), quote=True)}">'
        for n, x in (("akcja", AKCJA_PISANIA), ("tab", oferta["tab"]), ("wiersz", oferta["id"]), ("znacznik", zn))
    )
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    return (
        f'<form method="post" action="klik" class="wymogi-akcja-form">{pola}'
        f'<button type="submit" class="cv-btn-primary wymogi-akcja" data-zaczynam="Zaczynam…"{wyl}>{sufiks}{NAPIS_PRZYCISKU}</button></form>'
    )


def html_karty(v: Widok, oferta: dict | None = None, zn: str = "", aktywna: bool = True) -> str:
    """HTML karty dla gotowego stanu (tabela wymogów, wynik dopasowania, etykieta, opis stanu i przycisk zatrzymania)."""
    tabela = ""
    if v.wiersze:
        meta_lista = v.meta_wierszy if len(v.meta_wierszy) == len(v.wiersze) else [None] * len(v.wiersze)
        wiersze = "".join(
            _wiersz(t, typ, z, k, v.ocenione, meta=m, wyslana=v.wyslana, aktywna=aktywna)
            for (t, typ, z, k), m in zip(v.wiersze, meta_lista)
        )
        tabela = (
            '<table class="wymogi-tabela" aria-label="Oceny wymogów">'
            '<thead><tr><th scope="col">Wymóg</th><th scope="col">Rodzaj</th><th scope="col">Ocena</th></tr></thead>'
            f"<tbody>{wiersze}</tbody></table>"
        )
    etykieta = f"<strong>{escape(v.etykieta)}</strong>" if v.etykieta else ""
    o = oferta or {}
    atryb_uzup = ""
    if o.get("tab") is not None and o.get("id") is not None:
        atryb_uzup = (
            f' data-uzup-oferta="{int(o["tab"])}/{int(o["id"])}"'
            f' data-uzup-zn="{escape(zn, quote=True)}"'
            f' data-uzup-aktywna="{"1" if aktywna else "0"}"'
        )
    if v.wersja_koszykow:
        atryb_uzup += f' data-wymogi-wersja="{escape(v.wersja_koszykow, quote=True)}"'
    return (
        f'<section class="cv-card wymogi-card" id="wymogi-ogloszenia" aria-labelledby="wymogi-tytul" data-wymogi-stan="{v.klucz}"{atryb_uzup}>'
        '<div class="card-head wymogi-head"><div class="card-title-row">'
        f'<span class="card-icon mint">{ikona("list-check", 15)}</span>'
        '<h2 class="card-title" id="wymogi-tytul">Wymogi ogłoszenia</h2></div>'
        '<div class="wymogi-wynik"><span>Dopasowanie</span>'
        f'<strong class="wymogi-procent tabular">{_procent(v.procent)}</strong></div></div>'
        f'<div class="wymogi-body">{etykieta}<p class="wymogi-podsumowanie">{_podsumowanie(v)}</p>{tabela}{_przycisk(v, o, zn, aktywna)}</div>'
        "</section>"
    )


def karta_wymogow(
    oferta: dict, a: dict | None = None, *, zlecone: bool = False, zn: str = "", aktywna: bool = True, dane: Path | None = None,
) -> str:
    """HTML karty „Wymogi ogłoszenia” albo pusty tekst, gdy oferta nie ma danych o wymogach ani ocenie."""
    v = stan_karty(oferta, a, zlecone, dane=dane)
    return html_karty(v, oferta, zn, aktywna) if v else ""


def blok_wymogow(
    oferta: dict, a: dict | None = None, *, zlecone: bool = False, zn: str = "", aktywna: bool = True, dane: Path | None = None,
) -> str:
    """Karta w opakowaniu odświeżanym razem ze stanem oferty (`odswiez.stan_zywy`, wpis `oferta-wymogi`)."""
    karta = karta_wymogow(oferta, a, zlecone=zlecone, zn=zn, aktywna=aktywna, dane=dane)
    if oferta.get("tab") is None or oferta.get("id") is None:
        return karta
    return odswiez.stan_zywy(int(oferta["tab"]), int(oferta["id"]), RODZAJ_ZYWY, karta, tag="div")
