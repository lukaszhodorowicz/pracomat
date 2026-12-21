"""Spór o adres oferty znaleziony w kroku kanału cyklu rozstrzyga właściciel (zasada 3, D-2026-12-16-07).

Gdy zapamiętana tablica, skrypt albo strona podana przez ChatGPT pokazują sprzeczność (formularz innej roli, ta sama
rola u innej firmy), szukanie staje, a ten moduł zakłada w teczce oferty pytanie kanału z przyciskami
(`automat/rozstrzygniecia.py`, krok `kanal`) z oboma linkami: ogłoszeniem i spornym adresem z powodem. Oferta
przechodzi do decyzji jak przy sporze o tryb: „To ta sama oferta, pisz” uruchamia potok z tym adresem, „Właściwy
link” z adresem właściciela, „Odrzuć ofertę” ją odrzuca. Ten sam sporny adres nie tworzy drugiego pytania.
"""

from __future__ import annotations

import datetime
import re
from pathlib import Path
from types import SimpleNamespace

from automat import blokada, rozstrzygniecia as roz, rozstrzygniecia_historia as rh, stan as st, teczka
from automat.rozstrzygniecia_kroki import rozstrzygniecie_kanalu
from automat.tryb_spor import oferta_pytania
from odsiew import log

PYTANIE = "czeka na decyzję: adres formularza do potwierdzenia (przed pisaniem)"
BIEG = "kanal-cyklu"
SPORNY_FORMULARZ = "kanał prowadzi do innej oferty lub firmy"
NIEPEWNY = "kanał: zwiad znalazł niepewny adres"


def _url_pytania(r: dict) -> str:
    return str(((r.get("linki") or {}).get("strona") or {}).get("url") or "")


def _nastepny_nr(lista: list[dict]) -> int:
    numery = (int(m[1]) for r in lista if (m := re.fullmatch(r"kanal-(\d+)", str(r.get("id") or ""))))
    return max(numery, default=0) + 1


def pytanie(oferta: dict, spor: dict, lista: list[dict]) -> dict:
    """Pytanie kanału z dowodami sporu: adres strony, powód, rola i firma odczytane ze strony."""
    opis = SPORNY_FORMULARZ if spor.get("sprzeczny_formularz") else NIEPEWNY
    strona = {"tytul": spor.get("tytul") or "", "firma": spor.get("firma") or "",
              "wymaga_potwierdzenia": True, **({"zwiad_api": spor["zwiad_api"]} if spor.get("zwiad_api") else {})}
    return rozstrzygniecie_kanalu(SimpleNamespace(oferta=oferta), opis, str(spor.get("powod") or ""), strona,
                                  str(spor.get("adres") or ""), _nastepny_nr(lista))


def zglos(kon, stan, wiersz: dict, spor: dict, *, kto: str = "automat", dzis=None) -> bool:
    """Zakłada pytanie o sporny adres i przenosi ofertę do decyzji; False, gdy pytanie już jest albo nie trzeba."""
    oferta = oferta_pytania(wiersz)
    tab, nr = oferta["tab"], oferta["id"]
    if not str(spor.get("adres") or "").startswith(("http://", "https://")):
        return False
    if stan.stan_wiersza(tab, nr) not in (st.NOWA, st.POMINIETA, st.DECYZJA):
        return False
    wyniki = Path(kon["sciezki.wyniki"]).expanduser()
    zamek = blokada.zajmij(wyniki / ".spor-kanalu" / f"{tab}-{nr}.lock")
    if zamek is None:
        return False
    with zamek:
        kat = teczka.znajdz(wyniki, tab, nr)
        if kat:
            rh.odtworz(kat)
        lista = roz.wczytaj(kat)
        if any(_url_pytania(r) == spor["adres"] for r in roz.otwarte(lista, "kanal")):
            return False
        if kat is None:
            kat = teczka.zaloz(wyniki, oferta, BIEG, dzis or datetime.date.today())
        roz.zapisz(kat, [*lista, pytanie(oferta, spor, lista)])
        if stan.stan_wiersza(tab, nr) != st.DECYZJA and stan.mozna(tab, nr, st.DECYZJA):
            stan.przejdz(tab, nr, st.DECYZJA, kto, PYTANIE, oferta)
    return True


def zglos_z_cyklu(kon, tab: int, wiersz: dict, spor: dict) -> bool:
    """Wywołanie z kroku kanału w cyklu: własne połączenie ze stanem; błąd nie przerywa szukania kanałów."""
    try:
        stan = st.Stan(kon["sciezki.stan_db"], kon.poziom)
    except Exception as e:  # noqa: BLE001
        log(f"[kanał] tab {tab} #{wiersz.get('id')}: pytanie o sporny adres nie powstało ({type(e).__name__})")
        return False
    try:
        return zglos(kon, stan, {**wiersz, "tab": tab}, spor)
    except Exception as e:  # noqa: BLE001 — oferta zostaje z „do potwierdzenia”, potok zapyta przy wyborze
        log(f"[kanał] tab {tab} #{wiersz.get('id')}: pytanie o sporny adres nie powstało ({type(e).__name__}: {e})")
        return False
    finally:
        stan.zamknij()
