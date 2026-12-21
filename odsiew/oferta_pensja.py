"""Pensja z listy ofert we wspólnym formacie oferty: zapisana osobno od pensji ze strony ogłoszenia, oba źródła zostają.

Rozpoznawanie techniczne formatów kwot. Napis `salary` z listy daje grupę z kwotami, walutą i okresem
(`skrypt_widelki.sparsuj_widelki`), a stawka miesięczna czujki (`stawka_od`, `stawka_do`) drugą grupę w PLN/MONTH.
Napis bez kwoty z walutą zostaje tekstem (grupa bez kwot) i nie odrzuca oferty. Brakujący koniec zakresu zostaje
pusty. Puste widełki strony bierze pierwsza grupa z listy (najpierw ta z kwotą, walutą i okresem); widełki podane
przez stronę zostają bez zmian, a kryterium pensji widzi obie wersje (`skrypt_widelki.widelki`). Funkcje czyste.
"""

from odsiew.skrypt_widelki import sparsuj_widelki

POLE = "pensja_z_listy"
WALUTA_STAWKI = "PLN"  # stawka miesięczna czujki (`stawka_od`, `stawka_do`) jest w PLN na miesiąc
OKRES_STAWKI = "MONTH"


def liczba(wartosc):
    """Dodatnia kwota z kolumny stawki (int, gdy całkowita) albo None."""
    if isinstance(wartosc, bool) or wartosc in (None, ""):
        return None
    try:
        n = float(str(wartosc).strip().replace(" ", "").replace(",", "."))
    except ValueError:
        return None
    if n <= 0:
        return None
    return int(n) if n.is_integer() else n


def grupy_z_listy(wiersz) -> list[dict]:
    """Pensja podana na liście ofert: [{od, do, waluta, okres, tekst}], napis portalu przed stawką czujki."""
    grupy = []
    salary = str(wiersz.get("salary") or "").strip()
    if salary:
        spars = sparsuj_widelki(salary)
        od, do, waluta, okres = spars if spars else ("", "", "", "")
        grupy.append({"od": od, "do": do, "waluta": waluta, "okres": okres, "tekst": salary})
    od, do = liczba(wiersz.get("stawka_od")), liczba(wiersz.get("stawka_do"))
    if od is not None or do is not None:
        od, do = ("" if od is None else od), ("" if do is None else do)
        zapis = "–".join(str(x) for x in (od, do) if x != "")
        grupy.append({"od": od, "do": do, "waluta": WALUTA_STAWKI, "okres": OKRES_STAWKI,
                      "tekst": f"stawka z listy: {zapis} {WALUTA_STAWKI}/{OKRES_STAWKI}"})
    return grupy


def _pusta(wartosc) -> bool:
    return wartosc in ("", None)


def _napis_strony_na_kwoty(rekord):
    """Napis widełek strony („15 000 PLN”, „100-120 EUR/h”) na kwoty z walutą i okresem; napis bez kwoty zostaje."""
    od = rekord.get("widelki_od")
    if not (isinstance(od, str) and od.strip()) or (rekord.get("waluta") and rekord.get("okres_stawki")):
        return
    if spars := sparsuj_widelki(od):
        rekord["widelki_od"] = spars[0]
        if _pusta(rekord.get("widelki_do")) and spars[1] != "":
            rekord["widelki_do"] = spars[1]
        if not rekord.get("waluta") and spars[2]:
            rekord["waluta"] = spars[2]
        if not rekord.get("okres_stawki") and spars[3]:
            rekord["okres_stawki"] = spars[3]


def dopelnij_pensje(rekord, wiersz):
    """Puste widełki strony bierze pensja z listy; widełki strony zostają, a pełną listę grup daje `grupy_z_listy`."""
    _napis_strony_na_kwoty(rekord)
    if not (_pusta(rekord.get("widelki_od")) and _pusta(rekord.get("widelki_do"))):
        return
    grupy = grupy_z_listy(wiersz)
    pelne = [g for g in grupy if not _pusta(g["od"]) and g["waluta"] and g["okres"]]
    z_kwota = [g for g in grupy if not (_pusta(g["od"]) and _pusta(g["do"]))]
    g = (pelne or z_kwota or grupy or [None])[0]
    if g is None:
        return
    if _pusta(g["od"]) and _pusta(g["do"]):
        rekord["widelki_od"] = g["tekst"]
        return
    rekord["widelki_od"], rekord["widelki_do"] = (g["od"] if not _pusta(g["od"]) else g["do"]), g["do"]
    if not rekord.get("waluta") and g["waluta"]:
        rekord["waluta"] = g["waluta"]
    if not rekord.get("okres_stawki") and g["okres"]:
        rekord["okres_stawki"] = g["okres"]
