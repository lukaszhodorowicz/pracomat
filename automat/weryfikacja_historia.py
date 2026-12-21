"""Ponowne nałożenie odpowiedzi na tekst wygenerowany w nowym biegu."""

from automat import rozstrzygniecia as roz, teczka, weryfikacja_zastosuj as wz
from automat.rozstrzygniecia_historia import DZIALANIA_NA_ZDANIU
from automat.weryfikacja_dokumenty import sciezka_dokumentu
from automat.weryfikacja_fakty_cytaty import ma_wielokropek, rozwin_cytat_w_dokumentach


def dotyczy_dokumentu(r: dict) -> bool:
    return bool(r.get("przeniesione") and (
        r.get("odpowiedz") in DZIALANIA_NA_ZDANIU or r.get("rodzaj") == "pytanie_oferty"
    ))


def przygotuj_do_ponownego_pisania(kat, krok: str) -> None:
    """Przy cofnięciu do pisania ponawia decyzje dla dokumentów powstających od wskazanego kroku."""
    kroki = ("cv", "list", "odpowiedzi", "jak-aplikowac")
    if krok not in kroki:
        return
    ponawiane = set(kroki[kroki.index(krok):])
    lista = roz.wczytaj(kat)
    zmiana = False
    for r in roz.rozstrzygniete(lista):
        dz = r["odpowiedz"]
        if dz not in DZIALANIA_NA_ZDANIU and r.get("rodzaj") != "pytanie_oferty":
            continue
        plik = r.get("plik")
        adresat = "jak-aplikowac" if r.get("rodzaj") == "pytanie_oferty" or plik == "jak-aplikowac.md" else r["dokument"].lower()
        if adresat in ponawiane:
            r["przeniesione"] = True
            r.pop("wynik_przeniesienia", None)
            zmiana = True
    if zmiana:
        roz.zapisz(kat, lista)


def _nanies(k, r: dict) -> list[str]:
    dz, zdanie = r["odpowiedz"], r["sporna_rzecz"]
    if r.get("rodzaj") == "pytanie_oferty":
        zmiany, bledy = wz.zastosuj_rozstrzygniecia(k, [dict(r, zastosowano=False)])
        return zmiany + bledy
    plik = sciezka_dokumentu(k, r)
    if not (plik and plik.is_file() and wz.czy_w_tekscie(
        plik.read_text(encoding="utf-8"), zdanie, html_tryb=(plik.suffix == ".html"),
    )):
        if plik and plik.is_file() and ma_wielokropek(zdanie):
            dop = rozwin_cytat_w_dokumentach([plik], zdanie)
            if dop.status == "jedno":
                zdanie = dop.zdania[0]
            else:
                return [f"{r['dokument']}: pominięto odpowiedź, skrócony cytat „{zdanie[:120]}” nie ma jednego zdania w nowym dokumencie"]
        else:
            return [f"{r['dokument']}: pominięto odpowiedź, brak zdania „{zdanie[:120]}” w nowym dokumencie"]
    if not r.get("zastosowano"):
        zmiany, bledy = wz.zastosuj_rozstrzygniecia(k, [r])
        return zmiany + bledy
    if dz in ("zostaw", "potwierdz") or wz.nanies_zmiane(
        plik, zdanie, wz.nowe_brzmienie(r), pelne_zdanie=(dz == "wlasne"),
    ):
        return [f"{r['dokument']}: zastosowano wcześniejszą odpowiedź „{dz}” do zdania „{zdanie[:120]}”"]
    return [f"{r['dokument']}: pominięto wcześniejszą odpowiedź do zdania „{zdanie[:120]}”"]


def zastosuj(k, *, po_poprawkach: bool = False) -> list[dict]:
    """Odtwarza odpowiedzi przed filtrowaniem, zapisując wynik dla kolejnych rund."""
    for r in roz.rozstrzygniete(k.kat):
        if not dotyczy_dokumentu(r):
            continue
        if "wynik_przeniesienia" in r and not po_poprawkach:
            continue
        komunikaty = _nanies(k, r)
        lista = roz.wczytaj(k.kat)
        for zapisane in lista:
            if zapisane["id"] == r["id"]:
                zapisane["wynik_przeniesienia"] = komunikaty
        roz.zapisz(k.kat, lista)
    return roz.wczytaj(k.kat)


def protokol(kat) -> list[str]:
    wpisy = [w for r in roz.rozstrzygniete(kat) for w in r.get("wynik_przeniesienia", [])]
    return ["", "## Odpowiedzi z poprzednich biegów", "", *(f"- {w}" for w in wpisy)] if wpisy else []


def dopisz_do_protokolu(kat) -> None:
    plik = kat / "weryfikacja.md"
    if plik.is_file() and (sekcja := protokol(kat)):
        tekst = plik.read_text(encoding="utf-8")
        if sekcja[1] not in tekst:
            teczka.zapisz(kat, plik.name, tekst.rstrip() + "\n" + "\n".join(sekcja))
