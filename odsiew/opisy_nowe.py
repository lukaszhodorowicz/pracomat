"""Krok 0 odsiewu dla ofert pobranych po wprowadzeniu jednego formatu pól: pobranie danych ogłoszenia i zapis rekordu.

Celem jest wiersz z pustym `Oferta pola`, rozpoznanym źródłem i bez statusu aplikacji. Wiersze sprzed migracji
zachowują dotychczasowe warunki dociągania. Udany rekord kończy pobieranie danych ogłoszenia; zapis zastępczy po
nieudanym pobraniu kończy je tylko przy pełnym opisie, a przy pustym albo krótkim oferta wraca w następnym biegu na
drogę swojego źródła (opis i pola razem). Zapytania do LinkedIna (nowe, ponawiane i sprzed migracji) dzielą jeden
limit na bieg z rotacją `wybierz_na_bieg`; oferta spoza wyboru nie jest odpytywana i czeka na swoją kolej.
"""

from __future__ import annotations

from automat.magazyn_wspolne import POLE_STATUSU
from odsiew import oferta_pobranie, opisy_linkedin, slad_etapu, wiersze
from odsiew.oferta_rekord import POLE_OFERTA_POLA, po_nieudanym_pobraniu, zapisano_pola
from odsiew.sprzecznosci_triazu import TRIAZ as TRIAZ_SPRZECZNOSC


def nowa(row) -> bool:
    """Czy wiersz ma kolumnę na nowy rekord, rozpoznane źródło i pusty status."""
    return (
        POLE_OFERTA_POLA in row
        and not str(row[POLE_OFERTA_POLA] or "").strip()
        and not str(row.get(POLE_STATUSU) or "").strip()
        and bool(oferta_pobranie.zrodlo(row))
    )


def do_ponowienia(row) -> bool:
    """Czy wiersz bez statusu ma zapis zastępczy po nieudanym pobraniu (o krótkim opisie rozstrzyga wołający)."""
    return (
        not str(row.get(POLE_STATUSU) or "").strip()
        and po_nieudanym_pobraniu(row)
        and bool(oferta_pobranie.zrodlo(row))
    )


def podziel_linkedin(nowe: list, stare_linkedin: list, limit: int):
    """Wspólny wybór zapytań do LinkedIna na bieg: (wiersze nowej drogi, wybrane sprzed migracji, id poza limitem).

    O limit konkurują wiersze nowej drogi z pustym opisem i wiersze sprzed migracji. Niewybrana oferta bez rekordu
    dostaje zapis zastępczy bez zapytania; niewybrana z zapisem zastępczym jest w tym biegu pomijana.
    """
    pyta = [r for r in nowe if oferta_pobranie.zrodlo(r) == "linkedin"
            and not str(r.get("Job Description") or "").strip()]
    wybrane = {r["id"] for r in opisy_linkedin.wybierz_na_bieg(pyta + stare_linkedin, limit)}
    poza = {r["id"] for r in pyta} - wybrane
    nowe = [r for r in nowe if r["id"] not in poza or not zapisano_pola(r)]
    return nowe, [r for r in stare_linkedin if r["id"] in wybrane], poza


def wyczysc_triaz(tab: int, row: dict, patch: dict, wynik: dict) -> str:
    """Czyści worek DO_POTWIERDZENIA z powodem braku treści, gdy wiersz dostał nowy opis; zwraca opis akcji do logu."""
    triaz = str(row.get("Triaż") or "").strip()
    powod = str(row.get("Powód odsiewu") or "").casefold()
    # Worek WYMOGU wyłączony: jego blokadą jest brak narzędzia u kandydata, nie brak treści.
    if (
        not wiersze.zarezerwowany(tab, row)
        and triaz.startswith("DO_POTWIERDZENIA")
        and "WYMOG" not in triaz
        and triaz != TRIAZ_SPRZECZNOSC
        and any(s in powod for s in ("brak", "krótki", "opis"))
        and not str(row.get(POLE_STATUSU) or "").strip()
    ):
        patch["Triaż"], patch["Powód odsiewu"] = "", ""
        wynik["wyczyszczono_triaz"] += 1
        return "opis+triaż"
    return "opis (triaż bez zmian)"


def pobierz_nowe(tab, cele, *, strona=None, dociagacz, poza_limitem=(), min_opis, wynik, patches, log, przerwa,
                 uzupelnij_z_kolumn):
    """Pobiera dane ogłoszenia każdej nowej oferty i dopisuje wpis (opis + `Oferta pola`) do `patches`.

    `strona(url)` pobiera HTML (domyślnie `oferta_pobranie.strona_dla_zrodla` na źródło), `min_opis(row)` daje
    próg zapasowej ekstrakcji, `przerwa(row)` czeka między ofertami, które poszły do sieci (oferty z samych kolumn
    i z LinkedIna nie czekają: LinkedIna rozkłada w czasie pula zapytań). Wiersze z `poza_limitem` nie pytają LinkedIna w tym biegu.
    """
    wspolny = dociagacz
    for row in cele:
        dociagacz = opisy_linkedin.PozaLimitem() if row["id"] in poza_limitem else wspolny
        zr = oferta_pobranie.zrodlo(row)
        pobierz_html = strona if strona is not None else oferta_pobranie.strona_dla_zrodla(zr)
        zapytania = []

        def licz(url, _z=zapytania, _p=pobierz_html):
            _z.append(url)
            return _p(url)

        with slad_etapu.sledz(tab, row):
            pobrane, patch = oferta_pobranie.pobierz_i_zloz_wpis(
                row, strona=licz, dociagacz=dociagacz, min_opis=min_opis(row),
                uzupelnij_z_kolumn=lambda: uzupelnij_z_kolumn(row),
            )
        metoda, _, _, blad = pobrane
        if blad:
            wynik["blad"] += 1
            akcja = f"zapis z bazy: {blad[:80]}"
        else:
            wynik["ok"] += 1
            nowy = patch["Job Description"] != str(row.get("Job Description") or "")
            akcja = wyczysc_triaz(tab, row, patch, wynik) if nowy else "pola (opis bez zmian)"
        patches.append(patch)
        log(f"[pobranie] {row['id']} {zr:<16} {len(patch['Job Description'])} zn. "
            f"({akcja}; {metoda[:60]})")
        if (zapytania or zr in ("nofluffjobs", "workingnomads")) and not opisy_linkedin.przez_pule(row):
            przerwa(row)
