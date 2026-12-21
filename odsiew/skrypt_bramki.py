"""Odsiew skryptem, krok 1: bramki duplikatu wysłanej, czarnej listy firm i długości opisu jako oceny kroku.

Wejście to rekord jednego formatu pól z etapu 1 (oferta, zrodlo, tytul, firma, opis, url). Każda bramka woła
istniejący kod odsiewu (`odsiew/bramki.py`, `odsiew/slad_etapu.py`) na ustawieniach konta z panelu:
`wzorce.klucze_duplikatu.odsiew_wyslane` (pusta lista wyłącza bramkę), `wzorce.firmy_blokowane`
z nadpisaniem `wzorce_portali.<źródło>.firmy_blokowane` oraz `progi.prog_opisu_znakow` z nadpisaniem
`progi_portali.<źródło>.prog_opisu_znakow`. Opis do progu włącznie daje „do sprawdzenia”. Trzy bramki
liczą się dla każdej oferty, bez przerywania po pierwszym trafieniu. Zwykły bieg sprawdza duplikat i czarną listę na wierszach magazynu przed uruchomieniem skryptu.
"""

from automat import polityka_duplikatow as dedup
from automat import slad
from odsiew import filtry_zrodla, ustawienia as ust
from odsiew.bramki import duplikat_wyslanego, firmy_blokowane
from odsiew.skrypt_ocena import DO_SPRAWDZENIA, ODPADA, PRZECHODZI, do_sladu, ocena
from odsiew.slad_etapu import czarna_lista
from odsiew.wzorce import czysc

KROK = 1
DUPLIKAT = "duplikat wysłanej"
CZARNA_LISTA = "czarna lista firm"
DLUGOSC = "długość opisu"


def wiersz_z_rekordu(rekord):
    """Wiersz bazy ofert złożony z rekordu dla bramek liczonych na wierszu."""
    return {
        "Company": rekord.get("firma") or "",
        "Job Title": rekord.get("tytul") or "",
        "Job URL": rekord.get("url") or "",
        "Job ID": "",
        "Job Description": rekord.get("opis") or "",
        "zrodlo": rekord.get("zrodlo") or "",
    }


@slad.wezel("Odsiew skryptem: duplikat wysłanej", pomin=("wyslane",))
def duplikat(rekord, wyslane=(), wiersz=None):
    """Oferta o tym samym kluczu co wysłana (tytuł i firma po normalizacji albo inne klucze z panelu) odpada."""
    regula = "wzorce.klucze_duplikatu.odsiew_wyslane"
    aktywne = dedup.klucze(ust.DANE, "odsiew_wyslane")
    if not aktywne:
        return do_sladu(ocena(DUPLIKAT, PRZECHODZI, "kryterium wyłączone: pusta lista kluczy duplikatu", krok=KROK), regula)
    w = wiersz or wiersz_z_rekordu(rekord)
    wyslane = list(wyslane)
    ident = duplikat_wyslanego(w, wyslane)
    if ident is not None:
        o = ocena(DUPLIKAT, ODPADA, f"ta sama oferta wysłana wcześniej: {ident}",
                  f"{w.get('Job Title') or ''} · {w.get('Company') or ''}", krok=KROK)
    else:
        o = ocena(DUPLIKAT, PRZECHODZI, f"brak tej oferty wśród {len(wyslane)} wysłanych", krok=KROK)
    return do_sladu(o, regula, klucze=list(aktywne), wyslanych=len(wyslane))


@slad.wezel("Odsiew skryptem: czarna lista firm")
def czarna_lista_firm(rekord, wiersz=None):
    """Firma pasująca do wpisu czarnej listy (wspólnej albo nadpisanej dla źródła) odpada."""
    w = wiersz or wiersz_z_rekordu(rekord)
    lista = filtry_zrodla.wzorce(w).get("firmy_blokowane")
    regula = "wzorce.firmy_blokowane" if lista is None else f"wzorce_portali.{filtry_zrodla.portal(w)}.firmy_blokowane"
    wpisy = ust.FIRMY_BLOKOWANE if lista is None else lista
    trafienie = czarna_lista(w, firmy_blokowane())
    firma = str(w.get("Company") or "")
    if trafienie:
        nazwa, powod = trafienie
        o = ocena(CZARNA_LISTA, ODPADA, f"firma na czarnej liście: {nazwa}" + (f" ({powod})" if powod else ""), firma, krok=KROK)
    else:
        o = ocena(CZARNA_LISTA, PRZECHODZI, f"firmy nie ma na czarnej liście ({len(wpisy)} wpis(y))", krok=KROK)
    return do_sladu(o, regula, wpisow=len(wpisy))


@slad.wezel("Odsiew skryptem: długość opisu")
def dlugosc_opisu(rekord, wiersz=None):
    """Opis do progu znaków włącznie (próg wspólny albo dla źródła) daje „do sprawdzenia”: trzeba dociągnąć treść."""
    opis = czysc(wiersz.get("Job Description")) if wiersz is not None else rekord.get("opis") or ""
    dlugosc = len(opis.strip())
    zrodlo_progu = rekord if wiersz is None else wiersz
    prog = filtry_zrodla.prog(zrodlo_progu, "prog_opisu_znakow", ust.PROG_OPISU)
    zrodlo = filtry_zrodla.portal(zrodlo_progu)
    nadpisany = "prog_opisu_znakow" in ((ust.DANE.get("progi_portali") or {}).get(zrodlo) or {})
    regula = f"progi_portali.{zrodlo}.prog_opisu_znakow" if nadpisany else "progi.prog_opisu_znakow"
    if dlugosc <= prog:
        o = ocena(DLUGOSC, DO_SPRAWDZENIA, f"opis ma {dlugosc} znaków, próg {prog}: dociągnij pełny opis z adresu oferty",
                  opis[:300], krok=KROK)
    else:
        o = ocena(DLUGOSC, PRZECHODZI, f"opis ma {dlugosc} znaków (próg {prog})", krok=KROK)
    return do_sladu(o, regula, prog=prog, dlugosc=dlugosc)


def bramki(rekord, wyslane=(), wiersz=None):
    """Oceny trzech bramek kroku 1 dla jednej oferty."""
    return [duplikat(rekord, wyslane, wiersz), czarna_lista_firm(rekord, wiersz), dlugosc_opisu(rekord)]
