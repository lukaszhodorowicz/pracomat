"""Rozmowa uzupełniająca bazę faktów: lista pytań, ekrany po 5, stan w `<dane>/_rozmowa.json`, wznowienie i API dla ekranu.

Przebieg dla ekranu (strona robi tylko formularze, logika jest tu):
  r = zacznij(dane, stanowiska, brama, model, stan)   # pierwszy raz układa pytania (1-4 kodem, 5 modelem), potem wczytuje
  n = biezacy_ekran(r)                                 # pierwszy ekran z pytaniem bez odpowiedzi; None = koniec
  for p in ekran(r, n): …                              # do 5 pytań: {id, paczka, rodzaj, typ, tresc, opcje, kontekst, stan}
  props = odpowiedz(dane, id, odp, brama, model, stan) # propozycje faktów do pokazania, NIC nie zapisuje
  zatwierdz(dane, wybrane_props)                       # zapis do bazy po kliknięciu „zapisz” + pytanie „zapisane”
  pomin(dane, id)                                      # „pomiń”, „nie dotyczy” albo odrzucone propozycje
Typy pytań: "tekst" (odpowiedź: napis), "wybor" (jedna opcja), "wybor_wiele" (lista opcji),
"jezyk" ({"poziom": jedna z opcji, "codziennie": bool}). Limit całej rozmowy: 25 pytań, 5 na ekran.

Użycie: python3 -m automat.baza_rozmowa <dane> zacznij [--stanowiska S …] [--modele M] [--stan stan.db] [--od-nowa]
        | pokaz | odpowiedz ID ODPOWIEDZ [--modele M] [--stan stan.db]   (odpowiedz tylko pokazuje propozycje)
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import tempfile
from pathlib import Path

from automat.zapisy_wlasciciela import ZRODLO_STRONA
from automat import baza_granice as bg
from automat import baza_model as bm
from automat import baza_odpowiedz as bo
from automat import baza_paczki as bpk
from automat import baza_propozycja as bp
from automat import konfiguracja
from automat import ocena_pytania as op
from automat import stan as st

PLIK = "_rozmowa.json"
LIMIT = 25
NA_EKRAN = 5
STANY = ("nowe", "zapisane", "pominiete")


class BladRozmowy(Exception):
    """Brak rozmowy albo pytania o podanym numerze."""


def sciezka(dane) -> Path:
    return Path(dane).expanduser() / PLIK


def wczytaj(dane) -> dict | None:
    """Zapisana rozmowa albo None, gdy jeszcze jej nie ma."""
    p = sciezka(dane)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def zapisz_stan(dane, r: dict) -> None:
    """Zapis atomowy `_rozmowa.json` (przerwanie w połowie nie psuje pliku)."""
    p = sciezka(dane)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def uloz(pytania: list[dict]) -> list[dict]:
    """Najwyżej LIMIT pytań z numerami `p01`… i stanem „nowe”."""
    return [
        {**p, "id": f"p{i:02d}", "stan": "nowe"}
        for i, p in enumerate(pytania[:LIMIT], start=1)
    ]


def zacznij(
    dane,
    stanowiska=(),
    brama=None,
    model: str = "",
    stan=None,
    wysilek: str = "",
    od_nowa: bool = False,
) -> dict:
    """Wczytuje rozmowę albo układa nową: paczki 1-4 kodem, paczka 5 modelem (gdy podano bramę i stanowiska)."""
    if not od_nowa and (r := wczytaj(dane)) is not None:
        return r
    stanowiska = [" ".join(str(s).split()) for s in stanowiska if str(s).strip()]
    pytania = bpk.paczki_kodem(dane, stanowiska)[:LIMIT]
    if brama is not None:
        pytania += bpk.paczka_5(
            dane, stanowiska, LIMIT - len(pytania), brama, model, stan, wysilek
        )
    r = {
        "wersja": 1,
        "utworzona": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "stanowiska": stanowiska,
        "pytania": uloz(pytania),
    }
    zapisz_stan(dane, r)
    return r


def liczba_ekranow(r: dict) -> int:
    return -(-len(r["pytania"]) // NA_EKRAN)


def ekran(r: dict, n: int) -> list[dict]:
    """Pytania ekranu `n` (od 0)."""
    return r["pytania"][n * NA_EKRAN : (n + 1) * NA_EKRAN]


def biezacy_ekran(r: dict) -> int | None:
    """Pierwszy ekran z pytaniem bez odpowiedzi (wznowienie po przerwie); None = rozmowa skończona."""
    for i, p in enumerate(r["pytania"]):
        if p["stan"] == "nowe":
            return i // NA_EKRAN
    return None


def postep(r: dict) -> dict:
    """{pytania, zapisane, pominiete, ekran, ekrany} do licznika „ekran 2 z 5”."""
    stany = [p["stan"] for p in r["pytania"]]
    return {
        "pytania": len(stany),
        "zapisane": stany.count("zapisane"),
        "pominiete": stany.count("pominiete"),
        "ekran": biezacy_ekran(r),
        "ekrany": liczba_ekranow(r),
    }


def pytanie(r: dict, id_: str) -> dict:
    p = next((x for x in r["pytania"] if x["id"] == id_), None)
    if p is None:
        raise BladRozmowy(f"nie ma pytania {id_!r}")
    return p


def _wymagaj(dane) -> dict:
    r = wczytaj(dane)
    if r is None:
        raise BladRozmowy("rozmowa jeszcze się nie zaczęła")
    return r


def oznacz(dane, id_: str, stan_pytania: str) -> dict:
    """Ustawia stan pytania („nowe”, „zapisane”, „pominiete”) i zapisuje rozmowę."""
    if stan_pytania not in STANY:
        raise BladRozmowy(f"nieznany stan {stan_pytania!r}")
    r = _wymagaj(dane)
    pytanie(r, id_)["stan"] = stan_pytania
    zapisz_stan(dane, r)
    return r


def pomin(dane, id_: str) -> dict:
    """„Pomiń” albo „nie dotyczy”: pytanie nie wraca przy wznowieniu."""
    return oznacz(dane, id_, "pominiete")


def odpowiedz(
    dane, id_: str, odp, brama=None, model: str = "", stan=None, wysilek: str = ""
) -> list[dict]:
    """Propozycje faktów z odpowiedzi (BEZ zapisu): wybory przez szablony, tekst przez model. Pusta lista = nic do zapisania."""
    p = pytanie(_wymagaj(dane), id_)
    if p["typ"] != "tekst":
        return bg.propozycje(dane, p, odp)
    if brama is None:
        raise BladRozmowy("pytanie otwarte wymaga modelu")
    prop = bo.zaproponuj(dane, p, odp, brama, model, stan, wysilek)
    return [prop] if prop else []


def zatwierdz(
    dane, propozycje: list[dict], *, kto: str = "", uzasadnienie: str = ""
) -> list[str]:
    """Zapisuje propozycje zatwierdzone kliknięciem i oznacza ich pytania jako „zapisane”; zwraca skróty nowych linii."""
    skroty = []
    for p in propozycje:
        uzas = uzasadnienie or f"rozmowa uzupełniająca ({p.get('pytanie') or 'pytanie'})"
        skroty.append(bp.zapisz(dane, p, kto=kto, uzasadnienie=uzas))
        r = wczytaj(
            dane
        )  # stan po każdym zapisie: błąd dalszej propozycji nie zostawia zapisanej jako „nowa”
        if r is not None and any(x["id"] == p.get("pytanie") for x in r["pytania"]):
            pytanie(r, p["pytanie"])["stan"] = "zapisane"
            zapisz_stan(dane, r)
    return skroty


def zbierz_pytania_oceny(stan: st.Stan, wyniki: Path | str) -> list[dict]:
    """Zbiorcze pytania „uzupełnij bazę” z ocen wszystkich aktywnych ofert, bez dubli, z listą ofert."""
    return op.zbierz_zbiorczo(stan, wyniki)


def licz_czekajace_pytania_oceny(pytania: list[dict]) -> int:
    """Liczy grupę raz, jeśli choć jedna z jej ofert nie ma jeszcze gotowego CV."""
    return sum(any(o["stan"] != st.CV_GOTOWE for o in p["oferty"]) for p in pytania)



def odpowiedz_pytanie_oceny(
    stan: st.Stan,
    dane,
    wyniki: Path | str,
    klucz: str,
    dzialanie: str,
    szczegoly: str = "",
    *,
    kto: str = ZRODLO_STRONA,
    kiedy: str | None = None,
    teczki: dict | None = None,
) -> dict:
    """Odpowiada na zbiorcze pytanie z oceny (Tak/Nie/Pomiń), zapisuje do bazy i zamyka we wszystkich ofertach."""
    return op.odpowiedz_zbiorcza(stan, dane, wyniki, klucz, dzialanie, szczegoly, kto=kto, kiedy=kiedy, teczki=teczki)


def _brama(a, etap: str):
    stan_arg = None if a.stan == konfiguracja.STAN_DB_DOMYSLNY else a.stan
    return (
        bm.brama_z_pliku(a.modele, etap, stan_db=stan_arg)
        if (a.modele or os.environ.get("CV_MATCH_MODELE"))
        else (None, "", "")
    )


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description="Rozmowa uzupełniająca bazę faktów (bez ekranu)."
    )
    p.add_argument("dane")
    p.add_argument("akcja", choices=("zacznij", "pokaz", "odpowiedz"))
    p.add_argument("argumenty", nargs="*")
    p.add_argument("--stanowiska", nargs="*", default=[])
    p.add_argument("--modele")
    p.add_argument("--stan", default=konfiguracja.STAN_DB_DOMYSLNY)
    p.add_argument("--od-nowa", action="store_true")
    a = p.parse_args(argv)
    stan = st.Stan(a.stan)
    try:
        if a.akcja == "odpowiedz":
            if len(a.argumenty) != 2:
                p.error("odpowiedz: podaj ID i ODPOWIEDZ")
            brama, model, wysilek = _brama(a, bo.ETAP)
            wynik = odpowiedz(
                a.dane, a.argumenty[0], a.argumenty[1], brama, model, stan, wysilek
            )
        else:
            brama, model, wysilek = (
                _brama(a, bpk.ETAP) if a.akcja == "zacznij" else (None, "", "")
            )
            r = (
                zacznij(a.dane, a.stanowiska, brama, model, stan, wysilek, a.od_nowa)
                if a.akcja == "zacznij"
                else _wymagaj(a.dane)
            )
            wynik = {"postep": postep(r), "pytania": r["pytania"]}
    except (
        Exception
    ) as e:  # BladRozmowy, BladOdpowiedzi, BladModelu bramy (klasa zależy od dostawcy)
        if (
            not isinstance(e, (BladRozmowy, bm.BladOdpowiedzi))
            and type(e).__name__ != "BladModelu"
        ):
            raise
        print(f"błąd: {e}", file=sys.stderr)
        return 1
    finally:
        stan.zamknij()
    print(json.dumps(wynik, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
