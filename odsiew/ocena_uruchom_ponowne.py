"""Ponowne drugie sprawdzenie ofert z ⚠️ i ❌ po zmianie bazy faktów (`wersja_koszykow`), z pamięcią wymogów w cyklu."""

from __future__ import annotations

import datetime
import sqlite3
from pathlib import Path
from contextlib import ExitStack

from automat.cykl_pula_modelu import PraceOfert, wywolaj
from automat import bezpiecznik, konfiguracja, slad, stan as st, teczka, wybor
from automat.dopasowanie_wymogow import BRAK, CZESCIOWE, policz, znak
from automat.magazyn_wspolne import POLE_STATUSU
from automat.oferta_podglad import pliki_wysylki_teczki
from automat.stan_oferty_etapy import PO_CV
from odsiew import dopasowanie_magazyn as zapis
from odsiew import kopie, wymogi_magazyn, zapis_oceny
from odsiew.ocena_wymogow_drugie import sprawdz_wymogi, zastosuj_wyniki
from odsiew.skrypt_zapis import w_grze
from odsiew.ustawienia import brama_modelu
from odsiew.wymogi_wynik import czy_gotowe, jako_lista

BladModelu = brama_modelu.BladModelu


def klucz_brzmienia(tekst: str) -> str:
    """Klucz porównania brzmienia wymogu w ramach jednego cyklu."""
    return " ".join(str(tekst or "").split())


def oferty_z_napisanym_cv(kon) -> set[tuple[int, int]]:
    """Zbiór `(tab, id)` ofert, które mają już napisane CV w `stan.db` albo w teczce `wyniki/`."""
    wynik: set[tuple[int, int]] = set()
    sciezki = (kon.dane or {}).get("sciezki") or {}
    stan_db = sciezki.get("stan_db")
    if stan_db and Path(stan_db).expanduser().is_file():
        baza = st.Stan(stan_db, tylko_odczyt=True)
        try:
            wynik.update(klucz for klucz, stan in baza.stany().items() if stan in PO_CV)
        except sqlite3.OperationalError as e:
            if "no such table" not in str(e):
                raise
        finally:
            baza.zamknij()

    katalog_wynikow = sciezki.get("wyniki")
    if katalog_wynikow and Path(katalog_wynikow).expanduser().is_dir():
        for klucz, kat in teczka.indeks(Path(katalog_wynikow).expanduser()).items():
            wys = pliki_wysylki_teczki(kat)
            if (kat / "cv-dopasowane.md").is_file() or wys.get("cv_pdf"):
                wynik.add(klucz)
    return wynik


def _ma_niepelne(wynik: dict | None) -> bool:
    return any(znak(p.get("znak")) in (CZESCIOWE, BRAK) for p in (wynik or {}).get("pozycje") or [])


def stara_wersja(w: dict, wersja: str) -> bool:
    """Czy procent oferty z ⚠️/❌ policzono na innej wersji koszyków, więc drugie sprawdzenie może go zmienić."""
    dop = zapis.odczytaj(w) or {}
    return dop.get("wersja_koszykow") != wersja and _ma_niepelne(dop)


def do_ponowienia(
    wiersze: dict,
    wersja: str,
    kon,
    *,
    wskazane: dict | None = None,
    dzis: datetime.date | None = None,
) -> list[tuple[int, dict]]:
    """Wybiera oferty do drugiego sprawdzenia po zmianie bazy: z ⚠️/❌, w `okno_dni`, bez statusu i bez napisanego CV."""
    dzis = dzis or datetime.date.today()
    okno_dni = int((kon.dane or {}).get("okno_dni", 7))
    z_cv = oferty_z_napisanym_cv(kon)
    cele: list[tuple[int, dict]] = []
    for tab, rekordy in wiersze.items():
        for w in rekordy:
            if wskazane is not None and w["id"] not in wskazane.get(tab, ()):
                continue
            if (tab, w["id"]) in z_cv:
                continue
            if str(w.get(POLE_STATUSU) or w.get("status") or "").strip() or not w_grze(w):
                continue
            if not wybor.w_oknie({"posted": w.get("Posted"), "pobrano": w.get("Pobrano")}, okno_dni, dzis):
                continue
            wymogi = wymogi_magazyn.odczytaj(w)
            dop = zapis.odczytaj(w)
            if not czy_gotowe(wymogi) or not zapis.aktualny(dop, jako_lista(wymogi)):
                continue
            if not stara_wersja(w, wersja):
                continue
            cele.append((tab, w))
    return cele


def _przelicz(pozycje: list[dict], punktacja: dict) -> dict:
    wymogi = [{"typ": p["typ"], "tekst": p["wymog"]} for p in pozycje]
    oceny = [{"nr": p["nr"], "ocena": p["znak"]} for p in pozycje]
    return policz(wymogi, oceny, **punktacja)


def wykonaj_ponowne(
    mag,
    cele: list[tuple[int, dict]],
    kon,
    indeks_zdan: dict[int, dict],
    wersja: str,
    model: str,
    brama,
    punktacja: dict,
    *,
    cache_brzmien: dict[str, dict] | None = None,
    sprawdz_serwer=None,
    zamek=None,
    pula=None,
) -> dict:
    """Powtarza tylko drugie sprawdzenie dla wybranych ofert; ten sam wymóg oceniany jest raz na cykl.

    `sprawdz_serwer` podaje równoległy cykl: czeka na wolny serwer zamiast kończyć krok przy zajętym.
    `zamek` (równoległy cykl) obejmuje świeży odczyt wiersza i zapis wspólnie z krokiem kanału i oceny.
    """
    liczby = {"ponowione_oferty": 0, "poprawione_oferty": 0, "poprawione_wymogi": 0}
    brama_wyw = brama_modelu if brama is None else brama
    if not cele or not indeks_zdan or not callable(getattr(brama_wyw, "zapytaj_model", None)):
        return dict(liczby, status="ok")

    pamiec = {} if cache_brzmien is None else cache_brzmien
    def policz(cel):
        tab, w = cel
        dop = zapis.odczytaj(w)
        pozycje = list(dop.get("pozycje") or [])
        niepelne = [p for p in pozycje if znak(p.get("znak")) in (CZESCIOWE, BRAK)]

        with ExitStack() as rezerwacje:
            for klucz in sorted({klucz_brzmienia(p["wymog"]) for p in niepelne}):
                rezerwacje.enter_context(kopie.KOORDYNATOR.rezerwuj("drugie_sprawdzenie", klucz))
            wyniki_oferty = sprawdz_braki(tab, w, niepelne)
        if wyniki_oferty is None:
            return False, 0
        nowe_pozycje, ile_podniesionych = zastosuj_wyniki(pozycje, wyniki_oferty, indeks_zdan)
        wyliczenie = _przelicz(nowe_pozycje, punktacja)
        nowy_wynik = zapis.zaktualizuj_wynik(dop, nowe_pozycje, wyliczenie, wersja=wersja)
        tekst = zapis.tekst_oceny(nowy_wynik)
        if zapis_oceny.zapisz_ocene(mag, tab, w, nowy_wynik, tekst, zamek=zamek) != zapis_oceny.ZAPISANA:
            return False, 0
        return True, ile_podniesionych

    def sprawdz_braki(tab, w, niepelne):
        do_modelu: list[dict] = []
        klucze_w_paczce: dict[int, str] = {}
        widziane: set[str] = set()
        for p in niepelne:
            kb = klucz_brzmienia(p["wymog"])
            if kb not in pamiec and kb not in widziane:
                widziane.add(kb)
                nr_paczki = len(do_modelu) + 1
                do_modelu.append({"nr": nr_paczki, "wymog": p["wymog"]})
                klucze_w_paczce[nr_paczki] = kb

        if do_modelu:
            try:
                with slad.oferta(tab, w["id"], w.get("Company", "")):
                    if brama is None:
                        odp = sprawdz_wymogi(do_modelu, indeks_zdan, model, brama=brama_wyw)
                    else:
                        odp = wywolaj(sprawdz_wymogi, do_modelu, indeks_zdan, model, brama=brama_wyw)
            except BladModelu:
                raise
            except Exception:  # noqa: BLE001 — niepoprawna odpowiedź zostawia starą ocenę
                return None
            for nr_paczki, kb in klucze_w_paczce.items():
                if nr_paczki in odp:
                    pamiec[kb] = odp[nr_paczki]

        return {
            p["nr"]: pamiec[kb]
            for p in niepelne
            if (kb := klucz_brzmienia(p["wymog"])) in pamiec
        }
    pozostalo, powod = 0, ""
    def gotowe():
        nonlocal pozostalo, powod
        for i, cel in enumerate(cele):
            powod = (
                sprawdz_serwer() if sprawdz_serwer is not None
                else bezpiecznik.sprawdz((kon.dane or {}).get("potok", konfiguracja.POTOK_DOMYSLNE))
            )
            pozostalo = len(cele) - i
            if powod:
                return
            yield cel

    def podsumuj(wyniki):
        for zapisano, podniesiono in wyniki:
            liczby["ponowione_oferty"] += zapisano
            liczby["poprawione_oferty"] += bool(podniesiono)
            liczby["poprawione_wymogi"] += podniesiono

    try:
        if pula is None:
            podsumuj(map(policz, gotowe()))
        else:
            with PraceOfert(pula) as prace:
                podsumuj(prace.wykonaj(policz, gotowe()))
    except BladModelu as e:
        return dict(liczby, status="blad", pozostalo=pozostalo, powod=str(e))
    if powod:
        return dict(liczby, status="pominiety", pozostalo=pozostalo, powod=powod)
    return dict(liczby, status="ok")
