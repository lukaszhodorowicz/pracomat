"""Przygotowuje trwały wynik dopasowania i wybiera oferty z nieaktualną oceną."""

import hashlib
import json

from automat.dopasowanie_wymogow import BRAK, CZESCIOWE, MOCNE, ZNAKI
from automat.magazyn_wspolne import POLA_ODSIEWU, POLE_STATUSU
from odsiew import wymogi_magazyn
from odsiew.skrypt_zapis import w_grze
from odsiew.wymogi_wynik import jako_lista, czy_gotowe

KOLUMNA = POLA_ODSIEWU["dopasowanie"]
OGRANICZENIE_OPISU = 4
NAZWY_LICZB = dict(zip(ZNAKI, ("mocne", "czesciowe", "braki", "nie_dotyczy")))


def odczytaj(wiersz) -> dict | None:
    """Czyta JSON zarówno z wiersza odsiewu, jak i z pełnego wiersza panelu."""
    klucz = KOLUMNA if KOLUMNA in wiersz.keys() else "dopasowanie"
    try:
        wynik = json.loads(wiersz[klucz])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return wynik if isinstance(wynik, dict) else None


def skrot(wymogi) -> str:
    tresc = json.dumps(wymogi, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(tresc.encode("utf-8")).hexdigest()


def aktualny(wynik, wymogi) -> bool:
    return (
        bool(wynik)
        and wynik.get("stan") in ("ok", "brak_procentu")
        and wynik.get("hash_wymogow") == skrot(wymogi)
    )


def do_oceny(wiersze, *, bez_kopii: bool = False) -> list:
    """Wybiera oferty w grze z gotowymi wymogami i bez ważnego wyniku (z `bez_kopii=True` także skopiowane)."""
    cele = []
    for wiersz in wiersze:
        if str(wiersz.get(POLE_STATUSU) or wiersz.get("status") or "").strip() or not w_grze(wiersz):
            continue
        wymogi = wymogi_magazyn.odczytaj(wiersz)
        dop = odczytaj(wiersz)
        skopiowana = bool(
            (dop or {}).get("skopiowano_z")
            or "dubel wiersza" in str(wiersz.get(POLA_ODSIEWU["ocena"]) or wiersz.get("ocena") or "")
        )
        if czy_gotowe(wymogi) and (not aktualny(dop, jako_lista(wymogi)) or (bez_kopii and skopiowana)):
            cele.append(wiersz)
    return cele


def _pozycja(wymogi, p) -> dict:
    poz = {
        "nr": p["nr"],
        "typ": wymogi[p["nr"] - 1]["typ"],
        "wymog": wymogi[p["nr"] - 1]["tekst"],
        "koszyk": p["koszyk"],
        "znak": p["ocena"],
    }
    if p.get("zdania"):
        poz["zdania"] = list(p["zdania"])
    if "podpowiedzi" in p:
        poz["podpowiedzi"] = list(p["podpowiedzi"])
    return poz


def wynik_oceny(wymogi, ocena, wersja, model, *, blad=None, hash_ustawien_oceny: str = "") -> dict:
    procent = ocena.get("procent")
    stan = "blad_oceny" if blad is not None else "brak_procentu" if procent is None else "ok"
    wynik = {
        "stan": stan,
        "procent": procent,
        "liczby": {n: ocena.get("liczby", {}).get(z, 0) for z, n in NAZWY_LICZB.items()},
        "pozycje": [_pozycja(wymogi, p) for p in ocena.get("oceny", [])],
        "hash_wymogow": skrot(wymogi),
        "wersja_koszykow": wersja,
        "model": model,
    }
    if hash_ustawien_oceny:
        wynik["hash_ustawien_oceny"] = hash_ustawien_oceny
    if stan != "ok":
        wynik["powod"] = str(blad) if blad is not None else (
            "żaden wymóg nie dotyczy kandydata" if wymogi else "ogłoszenie bez wymogów"
        )
    return wynik


def zaktualizuj_wynik(stary: dict, pozycje: list[dict], wyliczenie: dict, *, wersja: str | None = None) -> dict:
    """Buduje nowy słownik wyniku dopasowania z zaktualizowanych pozycji i przeliczenia `policz()`."""
    procent = wyliczenie.get("procent")
    stan = "brak_procentu" if procent is None else "ok"
    wynik = {
        **stary,
        "stan": stan,
        "procent": procent,
        "liczby": {n: wyliczenie.get("liczby", {}).get(z, 0) for z, n in NAZWY_LICZB.items()},
        "pozycje": pozycje,
    }
    if wersja is not None:
        wynik["wersja_koszykow"] = wersja
    if stan == "ok":
        wynik.pop("powod", None)
    else:
        wynik["powod"] = "żaden wymóg nie dotyczy kandydata" if pozycje else "ogłoszenie bez wymogów"
    return wynik


def tekst_oceny(wynik, dubel="") -> str:
    if wynik["stan"] == "blad_oceny":
        return ""
    if wynik["stan"] == "brak_procentu":
        return f"brak oceny: {wynik['powod']}"
    n = wynik["liczby"]
    dopisek = f"; dubel wiersza {dubel}" if dubel else ""
    return (
        f"{wynik['procent']}% (z wymogów: {n['mocne']} pełnych, "
        f"{n['czesciowe']} częściowych, {n['braki']} braków{dopisek})"
    )


def wpis(wynik, ocena_txt, powod_odsiewu) -> dict:
    """Zastępuje ogon oceny i zachowuje uzasadnienie odsiewu."""
    powod = str(powod_odsiewu or "").split("\n\nOcena: ", 1)[0].rstrip()
    if powod.startswith("Ocena: "):
        powod = ""
    pozycje = [
        f"{p['wymog']} — {p['koszyk']}"
        for znak in (BRAK, CZESCIOWE, MOCNE)
        for p in wynik.get("pozycje", [])
        if p["znak"] == znak
    ]
    if pozycje:
        powod = "\n\n".join(filter(None, (powod, "Ocena: " + "; ".join(pozycje[:OGRANICZENIE_OPISU]))))
    return {
        KOLUMNA: json.dumps(wynik, ensure_ascii=False),
        POLA_ODSIEWU["ocena"]: ocena_txt,
        POLA_ODSIEWU["powod_odsiewu"]: powod,
    }
