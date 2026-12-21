"""Cztery pola adresów w zunifikowanej ofercie z adresów znalezionych w danych (`odsiew/oferta_adresy.py`).

Pola `strona_firmy`, `strona_firmy_zrodlo`, `adres_aplikowania`, `adres_aplikowania_zrodlo` (puste, gdy brak)
i powody pominięcia adresów. Reguły jak w prototypie etapu 1 (`pola_adresow.py`), bez zgadywania:
- adres_aplikowania: `apply_url` z API źródła; link w opisie do systemu rekrutacyjnego albo opisany jako adres
  aplikowania; e-mail rekrutacyjny w opisie, gdy obok jest prośba o przesłanie zgłoszenia,
- strona_firmy: strona z bloku danych ogłoszenia; główna strona domeny z linku w opisie albo z e-maila
  rekrutacyjnego, gdy nazwa domeny zawiera słowo z nazwy firmy,
- pominięte: e-maile nierekrutacyjne i domeny linków niepasujące do nazwy firmy.
Słowa i domeny pochodzą z ustawień panelu (`odsiew/oferta_adresy_ustawienia.py`). Pola są dowodem z ogłoszenia:
nie zmieniają kanału aplikowania (`kanal`, `kanal_url`) ani zwiadu kanału.
"""

from __future__ import annotations

from urllib.parse import SplitResult, urlsplit

from automat import slad
from odsiew.oferta_adresy import SKAD_API, SKAD_BLOK, SKAD_LINK, SKAD_MAIL, adresy_w_danych
from odsiew.oferta_adresy_ustawienia import ListyAdresow, domena_firmy, listy

PUSTE_POLA = {"strona_firmy": "", "strona_firmy_zrodlo": "", "adres_aplikowania": "", "adres_aplikowania_zrodlo": ""}
POWOD_DOMENA = "domena nie zawiera nazwy firmy"
POWOD_MAIL = "adres nierekrutacyjny"
POWOD_URL = "nieprawidłowy adres URL"


def _ustaw(pola: dict, pole: str, adres: str, zrodlo: str) -> None:
    if not pola[pole]:
        pola[pole], pola[f"{pole}_zrodlo"] = adres, zrodlo


def _mail_ze_zrodla(skad: str) -> str:
    return skad[skad.index("(") + 1:skad.rindex(")")]


def _link(pola: dict, pominiete: list, a: dict, czesci: SplitResult, firma: str, ust: ListyAdresow) -> None:
    adres, kontekst = a["adres"], a.get("kontekst", "")
    ats = ust.system_rekrutacyjny(adres)
    aplikowanie = ust.opisany_jako_aplikowanie(kontekst)
    if ats or aplikowanie:
        _ustaw(pola, "adres_aplikowania", adres, f"link w opisie: …{kontekst}…")
    if domena_firmy(czesci.netloc, firma, ust) and not ats:
        _ustaw(pola, "strona_firmy", f"{czesci.scheme}://{czesci.netloc}", f"domena linku w opisie ({adres})")
    elif not ats and not aplikowanie:
        pominiete.append(f"{adres}: {POWOD_DOMENA}")


def _mail(pola: dict, pominiete: list, a: dict, czesci: SplitResult, firma: str, ust: ListyAdresow) -> None:
    mail = _mail_ze_zrodla(a["skad"])
    if not ust.skrzynka_rekrutacyjna(mail.split("@")[0]):
        pominiete.append(f"{mail}: {POWOD_MAIL}")
        return
    kontekst = a.get("kontekst", "")
    if ust.prosba_o_zgloszenie(kontekst):
        _ustaw(pola, "adres_aplikowania", f"mailto:{mail}", f"e-mail w opisie: …{kontekst}…")
    if domena_firmy(czesci.netloc, firma, ust):
        _ustaw(pola, "strona_firmy", a["adres"], f"domena e-maila rekrutacyjnego ({mail})")


@slad.wezel("Oferta: pola adresów", pomin=("rekord", "ustawienia"))
def ustal(rekord: dict, adresy: list[dict], ustawienia: ListyAdresow | None = None) -> tuple[dict, list[str]]:
    """(cztery pola adresów, pominięte adresy z powodem) z listy adresów oferty; pierwszy pasujący adres wygrywa."""
    ust = ustawienia or listy(rekord)
    pola, pominiete = dict(PUSTE_POLA), []
    firma = rekord.get("firma") or ""
    for a in adresy:
        adres = a["adres"]
        try:
            czesci = urlsplit(adres)
            if czesci.scheme in ("http", "https") and not czesci.hostname:
                raise ValueError("brak hosta")
        except ValueError:
            pominiete.append(f"{adres}: {POWOD_URL}")
            continue
        skad = a["skad"]
        if skad == SKAD_API:
            _ustaw(pola, "adres_aplikowania", a["adres"], skad)
        elif skad.startswith(SKAD_BLOK):
            _ustaw(pola, "strona_firmy", a["adres"], skad)
        elif skad == SKAD_LINK:
            _link(pola, pominiete, a, czesci, firma, ust)
        elif skad.startswith(SKAD_MAIL):
            _mail(pola, pominiete, a, czesci, firma, ust)
    if slad.aktywny():
        slad.dane({**pola, "pominięte": pominiete}, wejscie={"adresy z danych": adresy})
    return pola, pominiete


def pola_adresow(rekord: dict, surowe: dict | None) -> tuple[dict, list[str]]:
    """Cztery pola adresów oferty i pominięte adresy z surowych danych kroku pobrania (do zapisu w `oferta_pola`).

    `rekord` to zunifikowana oferta (`opis`, `firma`, `zrodlo`); listy słów są czytane raz na ofertę.
    """
    ust = listy(rekord)
    adresy, _ = adresy_w_danych(rekord, surowe, ust)
    return ustal(rekord, adresy, ust)
