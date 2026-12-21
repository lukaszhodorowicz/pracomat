"""Przenoszenie odpowiedzi z poprzednich biegów tej samej teczki."""

from pathlib import Path

from automat import rozstrzygniecia as roz, rozstrzygniecia_baza as rb

DZIALANIA_NA_ZDANIU = {"zostaw", "potwierdz", "usun", "usun_deklaracje", "zmien", "wlasne"}


def _klucz(r: dict) -> tuple:
    rodzaj = r.get("rodzaj")
    if rodzaj in ("tryb", "zywotnosc"):
        return (rodzaj,)
    return (
        r.get("krok"), rodzaj, r.get("dokument"), r.get("plik"),
        roz.normalizuj_tekst(r.get("sporna_rzecz", "")),
        ((r.get("linki") or {}).get("strona") or {}).get("url"),
    )


def _ta_sama_pozycja(a: dict, b: dict) -> bool:
    if a.get("rodzaj") == b.get("rodzaj") == "sprzecznosc_bazy":
        return rb.ta_sama_para(a, b)
    if a.get("odpowiedz") in DZIALANIA_NA_ZDANIU and b.get("odpowiedz") in DZIALANIA_NA_ZDANIU:
        return roz.czy_rozstrzygniete_zdanie(
            [a], b["dokument"], b["sporna_rzecz"], plik=b.get("plik") or "",
        )
    return _klucz(a) == _klucz(b)


def nastepny_nr(lista: list[dict]) -> int:
    """Numer po wszystkich pozycjach, również przy nieciągłych identyfikatorach z archiwum."""
    numery = [str(r.get("id") or "").rsplit("-", 1)[-1].lstrip("bdo") for r in lista]
    return 1 + max([len(lista), *(int(n) for n in numery if n.isdecimal())])


def odtworz(kat: Path) -> None:
    """Uzupełnia teczkę odpowiedziami z archiwum, od najnowszego biegu."""
    lista = roz.wczytaj(kat)
    aktywne = roz.rozstrzygniete(lista)
    ids = {r["id"] for r in lista}
    odzyskane = []
    for archiwum in sorted((kat / "_archiwum").glob(f"*/{roz.PLIK}"), reverse=True):
        for r in reversed(roz.rozstrzygniete(archiwum.parent)):
            if any(_ta_sama_pozycja(r, a) for a in aktywne + odzyskane):
                continue
            rid = r["id"]
            nr = 1
            while r["id"] in ids:
                r["id"] = f"{rid}-historia-{nr}"
                nr += 1
            ids.add(r["id"])
            r["przeniesione"] = True
            r.pop("wynik_przeniesienia", None)
            if r.get("odpowiedz") == "sprawdz_ponownie":
                r["zastosowano"] = True
            odzyskane.append(r)
    if odzyskane:
        roz.zapisz(kat, list(reversed(odzyskane)) + lista)
