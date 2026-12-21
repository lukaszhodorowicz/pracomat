"""Jednorazowe przeniesienie starych zatrzymań kontroli (sprzed cv-match-36) do `_rozstrzygniecia.json`.

Oferta w stanie `ZATRZYMANA` zatrzymana na kroku `weryfikacja` bez pliku `_rozstrzygniecia.json` dostaje rozstrzygnięcia
wyczytane z najnowszych plików `_filtry/` (`cv-filtr-faktow`, `cv-filtr-deklaracji`) oraz z nieodpowiedzianych pytań w
`pytania.md`, razem z punktem wznowienia od kroku `weryfikacja`. Bieżące oferty w `CZEKA_NA_ODPOWIEDZI` nie są migrowane
— korzystają ze ścieżki `/baza/pytania`.
"""

from __future__ import annotations

import re
from pathlib import Path

from automat import (
    baza_pytania as bp,
    baza_pytania_lista as bpl,
    filtry_ustawienia as fu,
    ocena_pytania as op,
    potok_wznowienie as pw,
    rozstrzygniecia as roz,
    rozstrzygniecia_baza as rb,
    rozstrzygniecia_kroki as rk,
    stan as st,
    teczka,
    weryfikacja as wr,
    weryfikacja_fakty_parser as wfp,
    weryfikacja_fakty_ponow as wpon,
    weryfikacja_uwagi as wu,
)

_RX_RUNDA = re.compile(r"^r(\d+)-")
_WERYFIKACJA_POCZATKI = (
    "spór filtrów",
    "filtr ",
    "skrócenie cv:",
    "cv: profil w trzeciej osobie",
)


def czy_zatrzymanie_weryfikacji(powod: str, kroki: list[dict] | None = None, kat: Path | None = None) -> bool:
    """Czy oferta zatrzymała się na kroku kontroli CV (`weryfikacja`), więc można ją zmigrować albo wznowić od kontroli."""
    ostatni = pw.ostatni_krok_potoku(kroki)
    if ostatni and ostatni.get("wynik") != "ok":
        return ostatni.get("krok") == "weryfikacja"
    low = " ".join(str(powod or "").split()).lower()
    if any(low.startswith(p) for p in _WERYFIKACJA_POCZATKI):
        return True
    if kat and (kat / "weryfikacja.md").is_file():
        try:
            tekst = (kat / "weryfikacja.md").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        return "DO POPRAWY" in tekst.upper()
    return False


def _ostatni_plik_filtra(kat: Path, nazwa: str) -> Path | None:
    filtry_kat = kat / "_filtry"
    if not filtry_kat.is_dir():
        return None
    pliki = sorted(filtry_kat.glob(f"r*-{nazwa}.md"))
    if not pliki:
        return None
    return max(pliki, key=lambda p: int(m.group(1)) if (m := _RX_RUNDA.match(p.name)) else 0)


def _odpowiedzi_blokujacego(opcje: list[str]) -> list[dict]:
    wynik = []
    for i, et in enumerate(opcje, 1):
        czysta = " ".join(str(et or "").split())
        if not czysta:
            continue
        wynik.append(
            {
                "dzialanie": f"deklaracja_opcja_{i}",
                "etykieta": wfp.skroc_po_slowach(czysta, 140),
                "wartosc": czysta,
                "skutek": "Zapisze wybraną odpowiedź w teczce oferty i wznowi dokończenie dokumentów.",
            }
        )
    wynik.append(
        {
            "dzialanie": "deklaracja_wlasne",
            "etykieta": "Wpiszę własną odpowiedź" if wynik else "Odpowiem na pytanie",
            "skutek": "Zapisze wpisaną odpowiedź w teczce oferty i wznowi dokończenie dokumentów.",
            "wymaga_wlasne": True,
        }
    )
    return wynik


def _rozstrzygniecia_z_pytan(
    sekcje: list[dict],
    *,
    istniejace: list[dict] = (),
    start_nr: int = 1,
    odpowiedzi_stan: dict | None = None,
) -> list[dict]:
    stany = odpowiedzi_stan or {}
    wynik: list[dict] = []
    nr = start_nr
    for sek in sekcje:
        pyt = " ".join(str(sek.get("pytanie") or "").split())
        rodzaj = str(sek.get("rodzaj") or "").strip().lower()
        if not pyt or rodzaj == "flaga":
            continue
        id_pyt = sek["id"]
        if stany.get(id_pyt, {}).get("stan") in ("zapisane", "pominiete"):
            continue
        if rodzaj == "uzupełnij bazę":
            if any(op.te_same_pytania(pyt, r.get("sporna_rzecz", "")) for r in [*istniejace, *wynik]):
                continue
            wynik.append(op.utworz_luke(nr, pyt, "Brak jednoznacznej informacji w Twojej bazie faktów."))
            nr += 1
        elif rodzaj == "blokuje":
            if any(r.get("id_pytania_bazy") == id_pyt for r in wynik):
                continue
            wynik.append(
                roz.utworz(
                    id=f"pytanie-{nr}",
                    krok="weryfikacja",
                    zrodlo="pytania.md",
                    rodzaj="pytanie_oferty",
                    dokument="odpowiedzi",
                    plik=bp.PLIK_DEKLARACJI,
                    sporna_rzecz=pyt,
                    z_czym_sie_kloci={
                        "uwaga_filtra": "Wymaga Twojej decyzji",
                        "cytat_bazy": "Pytanie wymagające Twojej odpowiedzi przed wysłaniem dokumentów.",
                    },
                    odpowiedzi=_odpowiedzi_blokujacego(list(sek.get("opcje") or ())),
                    pole_wlasne=True,
                    dodatkowe={
                        "etykieta_wlasne": "Twoja odpowiedź",
                        "placeholder_wlasne": "Wpisz odpowiedź…",
                        "id_pytania_bazy": id_pyt,
                    },
                    wstrzymuje=True,
                )
            )
            nr += 1
    return wynik


@bp.pod_zamkiem
def przenies_teczke(
    kat: Path | None,
    *,
    stan_oferty: str = "",
    powod: str = "",
    kroki: list[dict] | None = None,
    dane: Path | None = None,
    zapisz: bool = True,
) -> list[dict]:
    """Jednorazowo buduje `_rozstrzygniecia.json` ze starych zatrzymań kontroli CV (`ZATRZYMANA` na kroku `weryfikacja`)."""
    if not kat or not kat.is_dir():
        return []
    if (kat / roz.PLIK).is_file():
        return wpon.przelicz_ogolne_fakty(kat, roz.wczytaj(kat), dane=dane, zapisz=zapisz)
    if stan_oferty != st.ZATRZYMANA or not czy_zatrzymanie_weryfikacji(powod, kroki, kat):
        return []

    try:
        pytania = bpl.czytaj_pytania(kat)
    except (OSError, UnicodeError):
        return []

    nowe: list[dict] = []
    for filtr in wr.FILTRY_DECYZJI:
        plik = _ostatni_plik_filtra(kat, filtr)
        if not plik:
            continue
        try:
            tekst = plik.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            # Częściowa migracja mogłaby pozwolić zamknąć kontrolę mimo brakującej uwagi.
            return []
        if wr.werdykt(tekst) != "POPRAW":
            continue
        nr = len(nowe) + 1
        if filtr == fu.FAKTY:
            bez_sprzecznosci = rb.tekst_bez_sprzecznosci_bazy(tekst)
            _, nierozlozone = wfp.analizuj_pozycje_faktow(bez_sprzecznosci, dane=dane)
            uwagi = wu.parsuj_filtr_faktow(bez_sprzecznosci, dane=dane, istniejace=nowe, start_nr=nr, kat=kat)
            analiza = rb.analizuj_sprzecznosci_bazy(
                tekst, dane=dane, istniejace=nowe + uwagi, start_nr=nr + len(uwagi),
                stosuj_rejestr=zapisz,
            )
            uwagi.extend(analiza["nowe"])
            skrot = rk.skrot_odpowiedzi(bez_sprzecznosci or tekst)
            if nierozlozone:
                uwagi.append(
                    rk.rozstrzygniecie_ponownej_kontroli(
                        filtr, wpon.NIEPODZIELONE_FAKTY, nr + len(uwagi), link_protokolu=True, skrot_odpowiedzi=skrot
                    )
                )
            elif not uwagi and analiza["pominiete"] and not analiza["niewskazane"]:
                continue
        else:
            uwagi = wu.parsuj_filtr_deklaracji(tekst, istniejace=nowe, start_nr=nr)
        if uwagi:
            nowe.extend(uwagi)
        elif filtr == fu.FAKTY:
            nowe.append(
                rk.rozstrzygniecie_ponownej_kontroli(
                    filtr, wpon.NIEPODZIELONE_FAKTY, nr, link_protokolu=True, skrot_odpowiedzi=rk.skrot_odpowiedzi(bez_sprzecznosci or tekst)
                )
            )
        else:
            nowe.append(
                rk.rozstrzygniecie_ponownej_kontroli(
                    filtr, wr.sedno_uwag(roz.usun_wstep_procedury(tekst)), nr, skrot_odpowiedzi=rk.skrot_odpowiedzi(tekst)
                )
            )

    if pytania:
        nowe.extend(
            _rozstrzygniecia_z_pytan(
                pytania,
                istniejace=nowe,
                start_nr=len(nowe) + 1,
                odpowiedzi_stan=bpl.stan_odpowiedzi(kat),
            )
        )

    if nowe and zapisz:
        roz.zapisz(kat, nowe)
        if any(r.get("wstrzymuje", True) for r in nowe) and not teczka.czytaj_znacznik(kat).get("wstrzymany_krok"):
            pw.ustaw_wznowienie_od_kroku(kat, "weryfikacja")
    return nowe
