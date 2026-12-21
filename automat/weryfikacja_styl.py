"""Rundy stylu, zapis ostatnich uwag i rozstrzygnięcia językowe."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from automat import filtry_ustawienia as fu, rozstrzygniecia as roz, rozstrzygniecia_baza as rb, rozstrzygniecia_kroki as rk, teczka, weryfikacja_historia as wh, weryfikacja_uwagi as wu
from automat.kroki_modelu import katalog_danych
from automat.kroki_pisanie import plik_odpowiedzi, poprawka
from automat.straznik_krokow import etap
from automat.rozstrzygniecia_historia import nastepny_nr

JEZYK = "cv-filtr-jezyka"
FILTRY_STYLU = (JEZYK, "cv-filtr-jasnosci", "cv-krytyk-dopasowania")
MAKS_UWAG = 60000  # nie ucinaj początku listy, gdzie zwykle stoją uwagi do poprawy
AKCJA = "popraw_styl"
ETYKIETA = "Popraw styl jeszcze raz"
UWAGI = "uwagi_stylu"
DODATKOWA = "dodatkowy_styl"
PDF_PO_STYLU = "pdf_po_stylu"
POPRAW_PONOWNIE = "popraw_jeszcze_raz"


def czeka_na_wyjscie(kat: Path | None) -> bool:
    """Po zleceniu poprawki do wysyłki potrzebny jest odświeżony pakiet dokumentów."""
    if kat is None:
        return False
    znak = teczka.czytaj_znacznik(kat)
    return bool((znak.get("dane_biegu") or {}).get(PDF_PO_STYLU)
                and "wyjscie" not in (znak.get("kroki_ok") or ()))


def dokumenty(k) -> list[str]:
    return [n for n in ("cv-dopasowane.md", "list-motywacyjny.md", plik_odpowiedzi(k), "jak-aplikowac.md") if (k.kat / n).is_file()]


def pytanie_o_jezyk(wyniki, nr):
    werdykt, uwaga = wyniki.get(JEZYK, ("OK", ""))
    if werdykt == "POPRAW":
        return roz.utworz(
            id=f"weryfikacja-{nr}", krok="weryfikacja", zrodlo=JEZYK,
            rodzaj="ponowna_kontrola", dokument="CV", z_czym_sie_kloci={},
            sporna_rzecz=uwaga[:MAKS_UWAG],
            odpowiedzi=[
                {"dzialanie": "zostaw_mimo_uwagi", "etykieta": "Zostaw mimo uwagi",
                 "skutek": "Dokumenty zostaną w obecnej wersji."},
                {"dzialanie": POPRAW_PONOWNIE, "etykieta": "Popraw jeszcze raz",
                 "skutek": "Automat wykona jedną dodatkową poprawkę stylu i sprawdzi jej wynik."},
            ],
        )
    return None


def nierozwiazane(wyniki: dict) -> dict[str, str]:
    return {n: t[:MAKS_UWAG] for n, (w, t) in wyniki.items() if w == "POPRAW" and n != JEZYK}


def zlec_poprawke_jezyka(k, decyzja):
    if k.dane.get(DODATKOWA, {}).get("decyzja") == decyzja["id"]:
        return
    k.dane[DODATKOWA] = {
        "runda": kolejna_runda(k.kat), "decyzja": decyzja["id"], "uwaga_jezyka": decyzja["sporna_rzecz"],
    }
    k.dane[PDF_PO_STYLU] = True


def linie_uwagi(tekst: str) -> list[str]:
    return [x.strip() for x in tekst.splitlines() if x.strip() and not wu.czy_linia_werdyktu(x)] or ["Filtr nie podał szczegółów."]


def _pliki_filtra(kat, nazwa):
    for plik in (kat / "_filtry").glob(f"r*-{nazwa}.md"):
        if m := re.match(r"r(\d+)-", plik.name):
            yield int(m[1]), plik


def kolejna_runda(kat) -> int:
    return 1 + max((nr for n in FILTRY_STYLU for nr, _ in _pliki_filtra(kat, n)), default=0)


def odtworz_starsze_wyniki(k) -> dict:
    """Wznowienie decyzji rozpoczętej przed zapisywaniem uwag w znaczniku."""
    filtry, _ = wu.odczytaj_spor_stylu(k, FILTRY_STYLU, lambda t: "")
    wyniki = {}
    for n in filtry:
        _, plik = max(_pliki_filtra(k.kat, n), default=(0, None))
        wyniki[n] = ("POPRAW", plik.read_text(encoding="utf-8", errors="replace") if plik else "")
    return wyniki


def _kopia(k, nr: int) -> None:
    for n in dokumenty(k) + ["cv-dopasowane.html"]:
        if (k.kat / n).is_file():
            (k.kat / f"_runda{nr}").mkdir(exist_ok=True)
            shutil.copy2(k.kat / n, k.kat / f"_runda{nr}" / n)


def _popraw(k, nr, uwagi, odrzucone, nazwa, koszt, etykieta, *, tylko_styl=False, popraw_jezyk=False):
    _kopia(k, nr)
    przed = dict(k.uzycie)
    with etap(k, etykieta):
        p = poprawka(k, nazwa, uwagi, odrzucone, tylko_styl=tylko_styl, popraw_jezyk=popraw_jezyk)
    fu.zapisz_koszt(k, koszt, nr, k.kon["modele"]["cv"], {x: k.uzycie.get(x, 0) - przed.get(x, 0) for x in fu.POLA})
    return p


def rozstrzygniecia_poprawki(k, p, uwagi, istniejace):
    nowe, odrzucone = rk.rozstrzygniecia_z_odrzuconych(p["odrzucono"], uwagi=uwagi, krok="weryfikacja", istniejace=istniejace, start_nr=nastepny_nr(istniejace))
    an = rb.analizuj_sprzecznosci_z_pisania(p.get("sprzecznosci_bazy"), krok="weryfikacja", dane=katalog_danych(k), istniejace=istniejace + nowe, start_nr=nastepny_nr(istniejace + nowe))
    return nowe + an["nowe"], odrzucone, an["niewskazane"]


def _wejscie(uwagi: dict) -> list[dict]:
    return [{"filtr": n, "uwagi": t} for n, t in uwagi.items()]


def _zmieniono_cv_lub_list(k, nr):
    for n in ("cv-dopasowane.md", "list-motywacyjny.md"):
        plik, kopia = k.kat / n, k.kat / f"_runda{nr}" / n
        if plik.is_file() and (not kopia.is_file() or plik.read_bytes() != kopia.read_bytes()):
            return True
    return False


def rundy(k, runda, protokol, istniejace):
    """Pierwsza kontrola i zaplanowane poprawki według werdyktów filtrów."""
    poprawki, odrzucone, rozstrzygniecia, niewskazane = [], [], [], []
    ostatnia = 1
    wyniki = runda(k, ostatnia, FILTRY_STYLU, odrzucone)
    for n, (w, _) in wyniki.items():
        protokol[n].append(w)
    for nr in range(1, int(k.kon["potok"]["rundy_poprawek"]) + 1):
        uwagi = _wejscie({n: t[:MAKS_UWAG] for n, (w, t) in wyniki.items() if w == "POPRAW"})
        if not uwagi:
            break
        p = _popraw(
            k, nr, uwagi, odrzucone, f"poprawka-{nr}", f"poprawka r{nr}",
            f'Runda poprawek {nr} z {k.kon["potok"]["rundy_poprawek"]}',
        )
        poprawki.append((nr, p["poprawiono"]))
        nowe, styl_odrz, niewsk = rozstrzygniecia_poprawki(k, p, uwagi, istniejace + rozstrzygniecia)
        rozstrzygniecia.extend(nowe)
        odrzucone.extend(styl_odrz)
        niewskazane.extend(niewsk)
        ostatnia = nr + 1
        do_sprawdzenia = {u["filtr"] for u in uwagi}
        if _zmieniono_cv_lub_list(k, nr):
            do_sprawdzenia.add(JEZYK)
        nowe_wyniki = runda(k, ostatnia, sorted(do_sprawdzenia), odrzucone)
        for n, (w, _) in nowe_wyniki.items():
            protokol[n].extend(["—"] * (nr - len(protokol[n])) + [w])
        wyniki.update(nowe_wyniki)
    return wyniki, ostatnia, poprawki, odrzucone, rozstrzygniecia, niewskazane


def dodatkowa_runda(k, runda, istniejace):
    """Jedna poprawka z panelu. Wznowienie po pytaniu lub błędzie kontroli nie powtarza pisania."""
    stan = k.dane[DODATKOWA]
    nr = stan["runda"]
    if "poprawka" not in stan:
        wejscie = k.dane[UWAGI].copy()
        wejscie.pop(JEZYK, None)
        if "uwaga_jezyka" in stan:
            wejscie[JEZYK] = stan["uwaga_jezyka"]
        stan["uwagi"] = _wejscie({n: t for n, t in wejscie.items() if fu.wlaczony(k, n)})
        stan["poprawka"] = _popraw(
            k, nr - 1, stan["uwagi"], [], "poprawka-styl", "poprawka stylu", "Poprawka stylu",
            tylko_styl=True, popraw_jezyk=any(u["filtr"] == JEZYK for u in stan["uwagi"]),
        ) if stan["uwagi"] else {"poprawiono": [], "odrzucono": []}
    p, uwagi = stan["poprawka"], stan["uwagi"]
    nowe, odrzucone, niewskazane = rozstrzygniecia_poprawki(k, p, uwagi, istniejace)
    wh.zastosuj(k, po_poprawkach=bool(uwagi))
    wyniki = runda(k, nr, FILTRY_STYLU, odrzucone)
    return wyniki, nr, [(nr - 1, p["poprawiono"])], odrzucone, nowe, niewskazane
