"""Dosłowne nakładanie odpowiedzi użytkownika na dokumenty teczki oraz zapis do bazy wyłącznie przez `baza_zapis.py`."""

from __future__ import annotations

import re
from pathlib import Path

from automat import baza_czytaj as bc, baza_pytania as bp, baza_pytania_lista as bpl, baza_zapis as bz, cv_tekst, rozstrzygniecia as roz, rozstrzygniecia_baza as rb, rozstrzygniecia_kroki as rk, teczka
from automat.kroki_modelu import katalog_danych
from automat.magazyn import ZRODLO_STRONA
from automat.rozstrzygniecia_baza_zapis import _id_oferty
from automat.weryfikacja_dokumenty import dokumenty_do_sprawdzenia
from automat.weryfikacja_fakty_cytaty import ma_wielokropek, przesun_koniec_nakladki, rozwin_cytat_w_dokumentach
from automat.weryfikacja_html import WidokHTML
from automat.weryfikacja_protokol import zaktualizuj_protokol  # noqa: F401


def znajdz_plik_bazy(dane: Path | None, nazwa: str) -> str:
    """Zamienia nazwę pliku np. `technologie-dev.md` na ścieżkę względną `10-umiejetnosci/technologie-dev.md`."""
    if not dane or not nazwa:
        return ""
    try:
        for p in bc.pliki_bazy(dane):
            if p.name == nazwa:
                return p.relative_to(bc.katalog_bazy(dane)).as_posix()
    except bc.BladBazy:
        return ""
    return ""


def _wzorzec_szukania(fraza: str, html_tryb: bool = False) -> re.Pattern:
    czesci = []
    for znak in " ".join(fraza.split()):
        if znak in "„”\"»«":
            czesci.append(r"[„”\"»«]" if html_tryb else r"(?:[„”\"»«]|&quot;|&#34;)")
        elif znak in "'’":
            czesci.append(r"['’]" if html_tryb else r"(?:['’]|&#39;|&apos;)")
        elif znak in "-–—":
            czesci.append(r"[-–—]")
        elif znak.isspace():
            czesci.append(r"\s+")
        else:
            czesci.append(re.escape(znak))
    return re.compile("".join(czesci))


def _rozwin_propozycje_z_wielokropkiem(sporna: str, zastepnik: str) -> str:
    """Gdy propozycja zaczyna się od `…`, łączy ją z początkiem spornego zdania w punkcie wspólnej frazy."""
    t = zastepnik.strip()
    if not t.startswith(("…", "...")):
        return t
    ogon = t.lstrip("…. ").strip()
    slowa = ogon.split()
    for n in range(min(5, len(slowa)), 0, -1):
        pref = " ".join(slowa[:n])
        m = _wzorzec_szukania(pref).search(sporna)
        if m:
            return sporna[: m.start()] + ogon
    return ogon


def _granice_zdania(tekst: str, start: int, koniec: int, html_tryb: bool) -> tuple[int, int]:
    """Rozszerza (start, koniec) do pełnego zdania w obrębie akapitu albo punktu listy."""
    lewo = start
    while lewo > 0:
        ch = tekst[lewo - 1]
        if ch == "\n" or (not html_tryb and ch == ">"):
            break
        if ch in ".!?" and tekst[lewo:lewo + 1].isspace():
            break
        lewo -= 1
    while lewo < start and (tekst[lewo].isspace() or tekst[lewo] in "-*•"):
        lewo += 1
    if tekst[koniec - 1] in ".!?" and tekst[koniec:koniec + 1].isspace():
        return lewo, koniec
    prawo = koniec
    while prawo < len(tekst):
        ch = tekst[prawo]
        if ch == "\n" or (not html_tryb and ch == "<"):
            break
        if ch in ".!?":
            if prawo + 1 == len(tekst) or tekst[prawo + 1].isspace() or tekst[prawo + 1] in "<)\"”»":
                prawo += 1
                break
        prawo += 1
    return lewo, prawo


def czy_w_tekscie(tekst: str, sporna: str, html_tryb: bool = False) -> bool:
    """Sprawdza, czy sporne zdanie występuje dosłownie w dokumencie (ten sam wzorzec co `zmien_tekst`)."""
    if not (sporna or "").strip():
        return False
    widok = WidokHTML(tekst).tekst if html_tryb else tekst
    return bool(_wzorzec_szukania(sporna, html_tryb).search(widok))


def zmien_tekst(
    tekst: str,
    sporna: str,
    nowy: str | None,
    html_tryb: bool = False,
    *,
    pelne_zdanie: bool = False,
) -> tuple[str, bool]:
    """Podmienia albo usuwa (`nowy=None`) sporne zdanie dosłownie; zwraca (wynik, czy_zmieniono)."""
    if not (sporna or "").strip():
        return tekst, False
    dokument = WidokHTML(tekst) if html_tryb else None
    widok = dokument.tekst if dokument else tekst
    m = _wzorzec_szukania(sporna, html_tryb).search(widok)
    if not m:
        return tekst, False
    s, e = m.start(), m.end()
    if nowy is None:
        ls, le = _granice_zdania(widok, s, e, html_tryb)
        odstep = r"[^\S\r\n]*" if html_tryb else r" *"
        le += re.match(odstep, widok[le:]).end()
        wynik = dokument.podmien(ls, le, "") if dokument else tekst[:ls] + tekst[le:]
        if html_tryb:
            wynik = re.sub(r"<li>\s*</li>", "", wynik)
            wynik = re.sub(r"<p>\s*</p>", "", wynik)
        else:
            wynik = re.sub(r"(?m)^-\s*\n", "", wynik)
            wynik = re.sub(r" {2,}", " ", wynik)
        return wynik, True
    nowy_cz = str(nowy).strip()
    if not nowy_cz:
        return tekst, False
    z_wielokropka = nowy_cz.startswith(("…", "..."))
    zast = _rozwin_propozycje_z_wielokropkiem(sporna, nowy_cz)
    ls, le = _granice_zdania(widok, s, e, html_tryb)
    cala_faza = not z_wielokropka and bool(zast) and (
        (pelne_zdanie and not zast[0].islower())
        or (zast[0].isupper() and zast.endswith((".", "!", "?")))
    )
    if cala_faza:
        s = ls
        e = max(e, le)
        if e == le and le > ls and widok[le - 1] in ".!?" and not zast.endswith((".", "!", "?")):
            e = le - 1
    elif zast.endswith((".", "!", "?")):
        e = max(e, le)
    else:
        e = przesun_koniec_nakladki(widok, s, ls, e, le, zast)
    if e < len(widok) and widok[e] == "." and zast.endswith("."):
        e += 1
    if dokument:
        return dokument.podmien(s, e, zast), True
    return tekst[:s] + zast + tekst[e:], True


def _cel_bazy(dane: Path, r: dict, zakaz: bool) -> str:
    """Wybiera istniejący plik bazy z cytatu albo domyślny plik w `00-rdzen/`."""
    kandydat = r.get("z_czym_sie_kloci", {}).get("plik_bazy") or ""
    if kandydat:
        pelny = kandydat if "/" in kandydat else znajdz_plik_bazy(dane, kandydat)
        if pelny and (dane / bc.BAZA / pelny).is_file():
            return pelny
    return "00-rdzen/swiadome-braki.md" if zakaz else "00-rdzen/doswiadczenie.md"


def _zapisz_w_bazie(dane: Path, plik: str, tresc: str, znacznik: str, zrodlo: str, **meta) -> None:
    if (dane / bc.BAZA).is_dir():
        bz.dodaj(dane, plik, tresc, znacznik=znacznik, zrodlo=zrodlo, **meta)


def nanies_zmiane(sciezka: Path, sporna: str, nowy: str | None, *, pelne_zdanie: bool) -> bool:
    jest_html = sciezka.suffix == ".html"
    stary = sciezka.read_text(encoding="utf-8")
    zmieniony, ok = zmien_tekst(stary, sporna, nowy, html_tryb=jest_html, pelne_zdanie=pelne_zdanie)
    if ok:
        if jest_html:
            cv_tekst.zapisz_cv(sciezka.parent, zmieniony)
        else:
            teczka.zapisz(sciezka.parent, sciezka.name, zmieniony)
    return ok


def nowe_brzmienie(r: dict) -> str | None:
    dz = r["odpowiedz"]
    if dz in ("usun", "usun_deklaracje"):
        return None
    return r.get("wlasne_brzmienie", "") if dz == "wlasne" else r.get("propozycja", "")


def zastosuj_rozstrzygniecia(k, lista: list[dict]) -> tuple[list[str], list[str]]:
    """Nakłada odpowiedzi użytkownika dosłownie na dokumenty i bazę (`baza_zapis.py`).

    Zwraca `(podsumowanie, niezastosowane)`. Brak zdania w teczce domyka decyzję
    wpisem do protokołu, bez zmiany dokumentów i bazy.
    """
    firma = str(k.oferta.get("firma") or "").strip() or "oferta"
    stanowisko = str(k.oferta.get("tytul") or "").strip() or "stanowisko"
    oferta_id, dane = _id_oferty(k), katalog_danych(k)
    zastosowane_ids, podsumowanie, niezastosowane = [], [], []

    for r in lista:
        dz = r.get("odpowiedz")
        if not dz or r.get("zastosowano") or r.get("do_recznej_poprawki"):
            continue
        data = str(r.get("kiedy") or "")[:10] or bz.dzis()
        zrodlo = f"decyzja w panelu: {firma}, {stanowisko}, {data}"
        sporna = r["sporna_rzecz"]
        meta = dict(
            kto=str(r.get("kto") or "").strip() or ZRODLO_STRONA,
            uzasadnienie=str(r.get("uzasadnienie") or "").strip() or f"rozstrzygnięcie ({dz}): {sporna[:160]}",
            decyzja_id=str(r.get("id") or "").strip(), oferta=oferta_id,
        )

        if r.get("rodzaj") == "pytanie_oferty":
            if dz in roz.DZIALANIA_ODRZUTU:
                continue
            odp_tekst = bp.odpowiedz_pytania_oferty(r)
            if not odp_tekst:
                niezastosowane.append(f"odpowiedzi: brak treści odpowiedzi dla pytania „{sporna[:120]}”")
                continue
            bp.zapisz_deklaracje(k.kat, sporna, odp_tekst, data=data)
            if id_pyt := str(r.get("id_pytania_bazy") or "").strip():
                bpl.zapisz_stan(k.kat, id_pyt, stan="zapisane", odpowiedz=odp_tekst, gdzie="oferta", propozycja=None)
            podsumowanie.append(f"odpowiedzi: zapisano odpowiedź na pytanie oferty w {bp.PLIK_DEKLARACJI}")
            zastosowane_ids.append(r["id"])
            continue

        if dz == "zostaw_mimo_uwagi":
            podsumowanie.append(f"{r['dokument']}: zostawiono dokument bez zmian mimo uwagi z kontroli")
            zastosowane_ids.append(r["id"])
            continue

        if dz not in ("zostaw", "potwierdz", "usun", "usun_deklaracje", "zmien", "wlasne"):
            continue
        sciezki = list(dokumenty_do_sprawdzenia(k, r))
        for sciezka in sciezki:
            jest_html = sciezka.suffix == ".html"
            stary = sciezka.read_text(encoding="utf-8")
            if czy_w_tekscie(stary, sporna, html_tryb=jest_html):
                break
        else:
            if ma_wielokropek(sporna) or r.get("dopasowanie_cytatu") in ("wiele", "brak"):
                dop = rozwin_cytat_w_dokumentach(sciezki, sporna)
                if dop.status == "jedno" and dop.sciezka is not None:
                    sciezka, sporna = dop.sciezka, dop.zdania[0]
                elif dop.status == "wiele":
                    niezastosowane.append(
                        f"{r['dokument']}: skrócony cytat „{sporna[:120]}” pasuje do {len(dop.zdania)} zdań w dokumencie — wymaga wskazania pełnego zdania"
                    )
                    continue
                else:
                    niezastosowane.append(
                        f"{r['dokument']}: nie znaleziono w dokumencie zdania dla skróconego cytatu „{sporna[:120]}”"
                    )
                    continue
            else:
                podsumowanie.append(f"{r['dokument']}: decyzja „{dz}” dla „{sporna}” nie dotyczy bieżących dokumentów")
                zastosowane_ids.append(r["id"])
                continue

        nazwa = sciezka.name
        if dz in ("zostaw", "potwierdz"):
            if dz == "zostaw":
                _zapisz_w_bazie(dane, _cel_bazy(dane, r, zakaz=False), sporna, "", zrodlo, **meta)
                podsumowanie.append(f"{nazwa}: zostawiono zdanie i dopisano fakt do bazy")
            else:
                _zapisz_w_bazie(dane, "00-rdzen/deklaracje-ogolne.md", sporna, "", zrodlo, **meta)
                podsumowanie.append(f"{nazwa}: potwierdzono deklarację i zapisano w bazie")
        else:
            if not nanies_zmiane(sciezka, sporna, nowe_brzmienie(r), pelne_zdanie=(dz == "wlasne")):
                niezastosowane.append(f"{nazwa}: brak treści zmiany dla „{sporna[:120]}”")
                continue
            if dz == "usun":
                _zapisz_w_bazie(dane, _cel_bazy(dane, r, zakaz=True), f"NIE pisać: {sporna}", bc.ZAKAZ, zrodlo, **meta)
                podsumowanie.append(f"{nazwa}: usunięto zdanie i dopisano zakaz ⛔ do bazy")
            elif dz == "usun_deklaracje":
                podsumowanie.append(f"{nazwa}: usunięto niepotwierdzoną deklarację")
            else:
                podsumowanie.append(f"{nazwa}: podmieniono zdanie według decyzji")
        zastosowane_ids.append(r["id"])

    if zastosowane_ids:
        roz.oznacz_zastosowane(k.kat, zastosowane_ids)
    pod_b, bl_b = rb.zastosuj_sprzecznosci_bazy(k, lista)
    pod_o, bl_o = rk.zastosuj_odrzucone_uwagi(k, lista)
    return podsumowanie + pod_b + pod_o, niezastosowane + bl_b + bl_o
