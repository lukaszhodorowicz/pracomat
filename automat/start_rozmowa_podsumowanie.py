"""Podsumowanie rozmowy „Czego szukasz”: co i gdzie szukam, co pomijam i odrzucam oraz wszystko, co zapis usunie.

Usuwane ustawienia wynikają z porównania obecnych plików (`kandydat.toml` i `czujka.toml`) z faktycznymi zmianami zapisu
(`start_rozmowa_zapis.zmiany`), więc podsumowanie zapowiada dokładnie to, co zniknie: grupy i frazy LinkedIna, kolejność
grup, frazy Pracuj.pl i agregatorów, filtry (np. poziomy i kraje) i preferencje kandydata (np. stanowiska, miasto, próg
stawki). Ustawienia, które zapis zostawia (np. frazy Pracuj.pl przy pustej propozycji), nie trafiają do zapowiedzi.
Portal, który osoba sama włączyła w „Zmień portale”, nie figuruje jako pomijany. Stanowiska i frazy odrzucanych szczebli
podsumowanie pomija jednym zdaniem (`start_rozmowa_odsiew`), a wzorce pokazuje zwykłymi słowami („rozrachun…”).
"""

from __future__ import annotations

from automat import start_rozmowa_odsiew as ro
from automat import start_rozmowa_zapis as rz
from automat import start_zapis as sz
from automat import ustawienia_klucze as uk
from automat import ustawienia_schemat as us
from automat.ustawienia_typy import USUN

DOMYSLNA = "domyślna lista programu"  # lista, której osoba nie zmieniała (nie ma jej w pliku), znika w całości albo w części
POKAZ = 8  # tyle usuwanych pozycji wymieniam z nazwy, resztę liczbą
NAZWY_SCIEZEK = {("portale", "linkedin", "kolejnosc"): "kolejność grup LinkedIna"}


def _lista(nazwy: list) -> str:
    nazwy = [str(n) for n in nazwy]
    if len(nazwy) <= POKAZ:
        return ", ".join(nazwy)
    return ", ".join(nazwy[:POKAZ]) + f" i {len(nazwy) - POKAZ} innych"


def _i(elementy: list[str]) -> str:
    return " i ".join([", ".join(elementy[:-1]), elementy[-1]]) if len(elementy) > 1 else "".join(elementy)


def _klucze() -> dict:
    """{(plik, ścieżka): klucz schematu} dla głównych miejsc i kopii każdego klucza."""
    return {m: k for k in uk.po_nazwie().values() for m in k.miejsca()}


def _opis(klucz, sciezka: tuple) -> str:
    if sciezka[:3] == ("portale", "linkedin", "grupy") and len(sciezka) == 4:
        return f"LinkedIn, grupa „{sciezka[3]}”"
    if sciezka in NAZWY_SCIEZEK:
        return NAZWY_SCIEZEK[sciezka]
    if klucz is None:
        return ".".join(sciezka)
    portal = sciezka[1] if sciezka[0] == "portale" and len(sciezka) > 2 else ""
    return f"{rz.NAZWY.get(portal, portal)}: {klucz.etykieta}" if portal else klucz.etykieta


def _napis(klucz, wartosc) -> str:
    opcje = dict(klucz.opcje) if klucz is not None and klucz.opcje else {}
    return ro.tekstem(opcje.get(wartosc, wartosc))  # wzorzec z ustawień zwykłymi słowami („rozrachun…”)


def _zniknie(klucz, stara, nowa) -> list:
    """Wartości, które zapis usuwa: brakujące w nowej liście albo zastąpiona wartość ustawiona przez osobę."""
    if nowa is USUN:
        nowa = None
    if isinstance(stara, list):
        nowe = nowa if isinstance(nowa, list) else []
        return [_napis(klucz, x) for x in stara if x not in nowe and x not in ("", None)]
    if stara in (None, "", 0, False) or isinstance(stara, bool) or stara == nowa:
        return []
    return [_napis(klucz, stara)]


def usuwane(kon, r: dict) -> tuple[list[str], list[str]]:
    """(zdania „gdzie: co zniknie”, nazwy wyłączanych portali bez opisu w podsumowaniu) z porównania plików ze zmianami."""
    try:
        dane, _, _ = sz.wczytaj(kon, "K", "C")
        zm, _, _, _ = rz.zmiany(kon, r)
    except us.BladPliku:
        return [], []
    klucze, zdania = _klucze(), {}
    for plik, zmiany in zm.items():
        for sciezka, nowa in zmiany.items():
            if sciezka[0] == "portale" and sciezka[-1] == "wlaczony":
                continue  # wyłączane portale opisuje osobny wiersz
            klucz = klucze.get((plik, sciezka))
            stara = us.pobierz(dane.get(plik) or {}, sciezka)
            if stara is None and klucz is not None and sciezka == klucz.sciezka:
                domyslna = us.obecna(klucz, dane.get(plik) or {})
                if isinstance(domyslna, list) and _zniknie(klucz, domyslna, nowa):
                    zdania.setdefault(_opis(klucz, sciezka), []).append(DOMYSLNA)
                continue  # pojedyncza wartość domyślna programu nie jest ustawieniem tej osoby
            if sciezka in NAZWY_SCIEZEK:  # usunięte grupy już wymienia ich własny wiersz
                stara = [g for g in stara or [] if ("portale", "linkedin", "grupy", g) not in zmiany]
            lista = zdania.setdefault(_opis(klucz, sciezka), [])
            lista += [x for x in _zniknie(klucz, stara, nowa) if x not in lista]
    opisane = {x["portal"] for x in pominiete(r)}
    if r["odpowiedzi"].get("zagranica") == "nie":
        opisane |= set(rz.zagraniczne())
    wyl = [rz.NAZWY[n] for n, wl in rz.wlaczone(r).items() if not wl and n not in opisane]
    return [f"{gdzie}: {_lista(lista)}" for gdzie, lista in zdania.items() if lista], wyl


def pominiete(r: dict) -> list[dict]:
    """Portale pominięte przez asystenta, które nadal są wyłączone (włączony ręcznie portal nie jest pomijany)."""
    wl = rz.wlaczone(r)
    return [x for x in (r.get("propozycja") or {}).get("pomijam") or [] if not wl.get(x["portal"])]


def podsumowanie(kon, r: dict) -> str:
    """Jedna wiadomość: frazy dla LinkedIna, Pracuj.pl i portali zagranicznych, pominięte portale z powodem, co odrzucam."""
    odp = r["odpowiedzi"]
    p, odsiane = ro.odsiej(r.get("propozycja") or {}, rz.powody_odrzucenia(r))
    linie = ["Tak ustawię szukanie:", ""]
    wl = rz.wlaczone(r)
    li = [s for g in p.get("linkedin") or [] for s in g.get("stanowiska") or []]
    if li and wl["linkedin"]:
        linie.append(f"- LinkedIn: {', '.join(map(ro.tekstem, li))}.")
    if p.get("pracuj") and wl["pracuj"]:
        linie.append(f"- Pracuj.pl: {', '.join(map(ro.tekstem, p['pracuj']))}.")
    zagr_wl = any(wl.get(n) for n in rz.zagraniczne())
    if p.get("zagraniczne") and zagr_wl:
        linie.append(f"- Zagraniczne portale z pracą zdalną: {', '.join(map(ro.tekstem, p['zagraniczne']))}.")
    pomin = [f"Pomijam{' też' if i else ''} {rz.NAZWY.get(x['portal'], x['portal'])}: {x['powod']}." for i, x in enumerate(pominiete(r))]
    if odp.get("zagranica") == "nie" and not zagr_wl:
        pomin.append("Pomijam portale zagraniczne: szukasz tylko polskich ofert.")
    if pomin:
        linie.append("- " + " ".join(pomin))
    if odsiane:
        linie.append("- " + ro.zdanie(odsiane))
    _, _, opisy = rz._odrzucenia(r)
    if poziomy := [rz.OPIS_POZIOMU[x] for x in rz.poziomy_odrzucone(odp)]:
        opisy.append("stanowiska " + _i(poziomy))
    if opisy:
        linie.append("- Odrzucam " + _i(opisy) + ".")
    zdania, wyl = usuwane(kon, r)
    if zdania:
        linie.append("- Zastępuję dotychczasowe ustawienia, znikną: " + "; ".join(zdania) + ".")
    if wyl:
        linie.append(f"- Nie szukam w: {', '.join(wyl)}.")
    if brak := rz.brak_fraz(kon, r):
        linie.append(f"- Brak fraz dla: {', '.join(rz.NAZWY.get(n, n) for n in brak)}. Napisz je albo wyłącz te portale.")
    return "\n".join(linie) + "\n\nZmienić coś, czy zapisuję?"
