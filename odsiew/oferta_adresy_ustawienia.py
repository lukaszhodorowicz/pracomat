"""Listy słów do adresów w ofercie z ustawień panelu: zakładka „Wzorce odsiewu”, grupa „Adresy w ofercie”.

Każda lista ma wartość wspólną (`[wzorce]` w odsiew.toml, domyślnie `odsiew/wzorce_domyslne.toml`, wartości
z prototypu etapu 1) i opcjonalne nadpisanie dla źródła ofert (`[wzorce_portali.<portal>]`). Listy są czytane
przy każdej ofercie, więc zmiana w panelu działa od następnego biegu. W kodzie nie ma słów ani domen.

- `adresy_portale`, `adresy_poczta`: fragmenty domen (portale i usługi techniczne; dostawcy poczty ogólnej),
- `adresy_ats`, `adresy_link_aplikowania`, `adresy_aplikuj`, `adresy_mail_rekrutacja`, `adresy_szum_firmy`:
  frazy w składni list odsiewu (`odsiew/wzorce.py`: `*` znosi granicę słowa).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from odsiew import filtry_zrodla
from odsiew.wzorce import frazy, wzorzec_slow


@dataclass(frozen=True)
class ListyAdresow:
    """Listy jednej oferty po wyborze między nadpisaniem źródła a wartością wspólną."""

    portale: tuple[str, ...]
    poczta: tuple[str, ...]
    ats: tuple[str, ...]
    link_aplikowania: tuple[str, ...]
    aplikuj: tuple[str, ...]
    mail_rekrutacja: tuple[str, ...]
    szum_firmy: tuple[str, ...]

    def portal(self, tekst: str) -> bool:
        """Czy adres albo domena należy do portalu lub usługi technicznej (fragment domeny, bez wielkości liter)."""
        t = str(tekst or "").casefold()
        return any(p.strip() and p.strip().casefold() in t for p in self.portale)

    def poczta_ogolna(self, domena: str) -> bool:
        """Czy domena e-maila należy do dostawcy poczty ogólnej (nazwa przed kropką albo cała domena)."""
        d = str(domena or "").casefold()
        return any((w := p.strip().casefold()) and (d == w or d.startswith(w + ".")) for p in self.poczta)

    @staticmethod
    def _trafia(slowa: tuple[str, ...], tekst: str) -> bool:
        rx = wzorzec_slow(slowa)
        return bool(rx and tekst and rx.search(tekst))

    def system_rekrutacyjny(self, adres: str) -> bool:
        return self._trafia(self.ats, adres)

    def opisany_jako_aplikowanie(self, kontekst: str) -> bool:
        return self._trafia(self.link_aplikowania, kontekst)

    def prosba_o_zgloszenie(self, kontekst: str) -> bool:
        return self._trafia(self.aplikuj, kontekst)

    def skrzynka_rekrutacyjna(self, lokalna: str) -> bool:
        return self._trafia(self.mail_rekrutacja, lokalna)

    def bez_szumu(self, firma: str) -> str:
        """Nazwa firmy małymi literami z szumem (formy prawne, kraje) zamienionym na spacje."""
        rx = wzorzec_slow(self.szum_firmy)
        nazwa = str(firma or "").lower()
        return rx.sub(" ", nazwa) if rx else nazwa


def _wybor(wlasna, klucz: str) -> tuple[str, ...]:
    return tuple(frazy(klucz) if wlasna is None else wlasna)


def listy(oferta=None) -> ListyAdresow:
    """Listy adresów dla oferty (`zrodlo` wybiera nadpisanie źródła; bez nadpisania wartość wspólna)."""
    portal = filtry_zrodla.wzorce(oferta or {})
    return ListyAdresow(
        portale=_wybor(portal.get("adresy_portale"), "adresy_portale"),
        poczta=_wybor(portal.get("adresy_poczta"), "adresy_poczta"),
        ats=_wybor(portal.get("adresy_ats"), "adresy_ats"),
        link_aplikowania=_wybor(portal.get("adresy_link_aplikowania"), "adresy_link_aplikowania"),
        aplikuj=_wybor(portal.get("adresy_aplikuj"), "adresy_aplikuj"),
        mail_rekrutacja=_wybor(portal.get("adresy_mail_rekrutacja"), "adresy_mail_rekrutacja"),
        szum_firmy=_wybor(portal.get("adresy_szum_firmy"), "adresy_szum_firmy"),
    )


def slowa_firmy(firma: str, ustawienia: ListyAdresow) -> list[str]:
    """Słowa nazwy firmy (co najmniej 3 znaki) po usunięciu szumu z ustawień."""
    return [s for s in re.findall(r"[a-ząćęłńóśźż0-9]+", ustawienia.bez_szumu(firma)) if len(s) >= 3]


def domena_firmy(host: str, firma: str, ustawienia: ListyAdresow) -> bool:
    """Czy nazwa domeny zawiera słowo z nazwy firmy."""
    nazwa = str(host or "").lower().removeprefix("www.")
    return any(s in nazwa for s in slowa_firmy(firma, ustawienia))
