"""Zmiana propozycji tekstem w rozmowie „Czego szukasz”: portale, zgoda na zagranicę i wiadomość z różnicy stanu.

Prośba tekstem o włączenie albo zdjęcie portalu ustawia to samo co „Zmień portale”: włączone portale, zgodę na zagranicę
(a z nią kraje) i frazy. Prośba o wskazane portale zmienia tylko je; całą grupę portali zagranicznych włącza wyłącznie
prośba o grupę (`zagranica` bez wskazanych portali zagranicznych), a portale wyłączone wcześniej przez osobę zostają
wyłączone. Tę samą drogę przechodzi zmiana od razu i zmiana sprzeczna z CV po „Dodaj mimo to”.

Wiadomość asystenta składa kod wyłącznie z rzeczywistej różnicy stanu przed zmianą i po niej (zdania modelu nie ma):
włączone i wyłączone portale, dodane i usunięte frazy, stanowiska LinkedIna i słowa tytułu w tej samej postaci co
w podsumowaniu (bez odsianych stanowisk, wzorce zwykłymi słowami) oraz zmiana zgody na oferty zagraniczne. Gdy pola modelu `wlacz`, `wylacz` albo `zagranica` proszą o stan,
którego po zmianie nie ma, propozycja wraca do stanu sprzed prośby, a asystent odsyła do „Zmień portale”.
"""

from __future__ import annotations

import copy

from automat import start_rozmowa_odsiew as ro
from automat import start_rozmowa_zapis as rz
from automat import ustawienia_klucze_szukanie as uks

NIE_TEKSTEM = "Portali zagranicznych nie włączę tym zdaniem: włącz je przyciskiem „Zmień portale”."
NIE_WYLACZE_ZAGR = "Portali zagranicznych nie wyłączę tym zdaniem: wyłącz je przyciskiem „Zmień portale”."
NIE_WLACZE = "{} nie włączę tym zdaniem: włącz go przyciskiem „Zmień portale”."
NIE_WYLACZE = "{} nie wyłączę tym zdaniem: wyłącz go przyciskiem „Zmień portale”."
ZMIENIAM = "Zmieniam propozycję."  # zmiana, której podsumowanie nie pokazuje (np. kolejność albo nazwy grup)
BEZ_ZMIAN = "Propozycja bez zmian."
POMIJAM = ro.POMIJAM
ZAGR = "*zagraniczne"  # cała grupa portali zagranicznych


def _stan(n: str, wl: dict) -> bool:
    return any(wl.get(z) for z in rz.zagraniczne()) if n == ZAGR else bool(wl.get(n))


def _stanowiska(p: dict) -> list[str]:
    return list(dict.fromkeys(s for g in p.get("linkedin") or [] for s in g.get("stanowiska") or []))


def _cytaty(lista: list) -> str:
    return ", ".join(f"„{ro.tekstem(x)}”" for x in lista)  # wzorzec zwykłymi słowami, jak w podsumowaniu


def _zmiana_listy(gdzie: str, stara: list, nowa: list) -> str:
    """„Gdzie: dodaję „a”, usuwam „b”.” albo pusty napis, gdy lista ma te same pozycje."""
    dodane = [x for x in nowa if x not in stara]
    usuniete = [x for x in stara if x not in nowa]
    czesci = ([f"dodaję {_cytaty(dodane)}"] if dodane else []) + ([f"usuwam {_cytaty(usuniete)}"] if usuniete else [])
    return f"{gdzie}: {', '.join(czesci)}." if czesci else ""


def tresci(stara: dict, nowa: dict, po: dict) -> list[str]:
    """Zdania o dodanych i usuniętych frazach na portalach włączonych po zmianie (jak w podsumowaniu).

    Pusta nowa lista Pracuj.pl albo fraz zagranicznych nie jest usunięciem: zapis zostawia wtedy obecne frazy.
    """
    zagr = set(rz.zagraniczne())
    bez_wyszukiwarki = set(uks.NAZWY_PORTALI) - {"linkedin"} - set(rz.frazowe())
    listy = (
        ("LinkedIn", _stanowiska(stara), _stanowiska(nowa), po.get("linkedin")),
        ("Pracuj.pl", stara.get("pracuj") or [], nowa.get("pracuj") or [], po.get("pracuj") and nowa.get("pracuj")),
        ("Zagraniczne portale z pracą zdalną", stara.get("zagraniczne") or [], nowa.get("zagraniczne") or [],
         any(po.get(n) for n in zagr) and nowa.get("zagraniczne")),
        ("Słowa tytułu na portalach bez wyszukiwarki", stara.get("rdzen") or [], nowa.get("rdzen") or [],
         any(po.get(n) for n in bez_wyszukiwarki)),
    )
    return [z for gdzie, s, n, wlaczony in listy if wlaczony and (z := _zmiana_listy(gdzie, s, n))]


def _i(nazwy: list[str]) -> str:
    return " i ".join([", ".join(nazwy[:-1]), nazwy[-1]]) if len(nazwy) > 1 else "".join(nazwy)


def portale(przed: dict, po: dict) -> list[str]:
    """Zdania o portalach, które zmiana naprawdę włączyła i wyłączyła."""
    zdania = []
    for tak, czas in ((True, "Włączam"), (False, "Wyłączam")):
        nazwy = [uks.NAZWY_PORTALI[n] for n in uks.NAZWY_PORTALI if po.get(n) == tak and przed.get(n) != tak]
        if nazwy:
            zdania.append(f"{czas} {_i(nazwy)}.")
    return zdania


def zgoda(przed, po) -> list[str]:
    """Zdanie o zmianie zgody na oferty zagraniczne (brak odpowiedzi liczy się jak „nie”)."""
    if po not in ("tak", "nie") or po == (przed or "nie"):
        return []
    return ["Szukam też ofert zagranicznych z pracą zdalną z Polski." if po == "tak" else "Szukam tylko polskich ofert."]


def zmien_propozycje(r: dict, nowa: dict, wlacz=()) -> None:
    """Nowa propozycja z rozmowy; ręczny wybór portali zostaje, a portale dopisane albo zdjęte z pominiętych go zmieniają.

    `wlacz` to portale, które prośba włącza wprost („dodaj Pracuj.pl”), także wyłączone wcześniej w „Zmień portale”.
    """
    stara, wlacz = r.get("propozycja") or {}, [n for n in wlacz or () if n in uks.NAZWY_PORTALI]
    if wlacz:
        nowa = {**nowa, "pomijam": [x for x in nowa.get("pomijam") or [] if x["portal"] not in wlacz]}
    if isinstance(stara.get("portale"), dict):
        portale = dict(stara["portale"])
        przed, po = ({x["portal"] for x in p.get("pomijam") or []} for p in (stara, nowa))
        portale.update({n: False for n in po - przed} | {n: True for n in przed - po} | {n: True for n in wlacz})
        nowa = {**nowa, "portale": portale}
    elif wlacz:  # portal włączony wprost: wybór portali jak po „Zmień portale”, pozostałe zostają jak były
        r["propozycja"] = nowa
        nowa = {**nowa, "portale": {**rz.wlaczone(r), **{n: True for n in wlacz}}}
    r["propozycja"] = nowa


def uzgodnij_zagranice(r: dict, zagranica: str, stare_frazy=(), wlacz=()) -> bool:
    """Zgoda na zagranicę, kraje i włączone portale zagraniczne zgodne z prośbą; False, gdy prośby nie ustawię tekstem.

    `zagranica` „tak”/„nie” to rozpoznana przez model prośba o włączenie albo zdjęcie portali zagranicznych. Całą grupę
    włącza tylko prośba bez wskazanych portali zagranicznych (`wlacz`): przy wskazanych zgoda wynika z końcowego wyboru,
    a pozostałe wyłączone portale zostają wyłączone. Gdy zdjęcie nastąpiło przez `pomijam` (bez `zagranica`), zgoda też
    wraca na „nie”. Frazy zagraniczne bez włączonego portalu zagranicznego dają False.
    """
    zagr, p, odp = set(rz.zagraniczne()), r.get("propozycja") or {}, r["odpowiedzi"]
    wskazane = zagr & set(wlacz or ())
    if zagranica == "nie" or (zagranica == "tak" and not wskazane):
        odp["zagranica"] = zagranica
        if isinstance(p.get("portale"), dict):
            pomin = {x["portal"] for x in p.get("pomijam") or []}
            p["portale"].update({n: zagranica == "tak" and n not in pomin for n in zagr})
    wlaczone_zagr = any(tak for n, tak in rz.wlaczone(r).items() if n in zagr)
    if wlaczone_zagr:
        odp["zagranica"] = "tak"
    elif odp.get("zagranica") == "tak":
        odp["zagranica"] = "nie"
    nowe_frazy = bool(p.get("zagraniczne")) and list(p["zagraniczne"]) != list(stare_frazy)
    return wlaczone_zagr or not (zagranica == "tak" or nowe_frazy)


def _nieustawione(wlacz: set, wylacz: set, po: dict) -> list[str]:
    """Zdania o prośbach, których stan portali po zmianie nie spełnia (włącz i wyłącz tego samego portalu się znoszą)."""
    wynik = []
    for n in [*uks.NAZWY_PORTALI, ZAGR]:
        if n in wlacz and n not in wylacz and not _stan(n, po):
            wynik.append(NIE_TEKSTEM if n == ZAGR else NIE_WLACZE.format(uks.NAZWY_PORTALI[n]))
        elif n in wylacz and n not in wlacz and _stan(n, po):
            wynik.append(NIE_WYLACZE_ZAGR if n == ZAGR else NIE_WYLACZE.format(uks.NAZWY_PORTALI[n]))
    return list(dict.fromkeys(wynik))


def _zachowaj_frazy(r: dict, stare: dict) -> None:
    """Pusta lista fraz włączonego Pracuj.pl albo portali zagranicznych od modelu zostawia frazy z propozycji (jak zapis)."""
    p, wl = r.get("propozycja") or {}, rz.wlaczone(r)
    for klucz, wlaczony in (("pracuj", wl.get("pracuj")), ("zagraniczne", any(wl.get(n) for n in rz.zagraniczne()))):
        if wlaczony and not p.get(klucz) and stare.get(klucz):
            p[klucz] = list(stare[klucz])


def opis_zmiany(przed: tuple, r: dict) -> str:
    """Wiadomość o zmianie z różnicy stanu `przed` (propozycja, włączone portale, zgoda) i stanu po zmianie w `r`."""
    stara, wl_przed, zgoda_przed = przed
    nowa, po, zgoda_po = r.get("propozycja") or {}, rz.wlaczone(r), r["odpowiedzi"].get("zagranica")
    powody = rz.powody_odrzucenia(r)  # stanowiska odrzuconych szczebli pomija zapis: wiadomość mówi o tym jednym zdaniem
    (st, st_pom), (nw, nw_pom) = (ro.odsiej(p, powody) for p in (stara or {}, nowa))
    pominiete = [(x, o) for x, o in nw_pom if x not in {y for y, _ in st_pom}]
    zdanie = " ".join([*portale(wl_przed, po), *tresci(st, nw, po), *([ro.zdanie(pominiete)] if pominiete else []),
                       *zgoda(zgoda_przed, zgoda_po)])
    if zdanie:
        return zdanie
    return BEZ_ZMIAN if (stara, wl_przed, zgoda_przed or "nie") == (nowa, po, zgoda_po or "nie") else ZMIENIAM


def zastosuj(r: dict, w: dict) -> tuple[str, bool]:
    """(wiadomość asystenta z różnicy stanu, czy prośbę ustawiono w całości) po zmianie propozycji tekstem.

    Gdy choć jednej prośby o portal z pól modelu (`wlacz`, `wylacz`, `zagranica`) nie da się ustawić, propozycja
    i odpowiedzi wracają do stanu sprzed prośby, a wiadomość to stałe zdanie z odesłaniem do „Zmień portale”.
    """
    kopia = copy.deepcopy((r.get("propozycja"), r["odpowiedzi"]))
    stare = r.get("propozycja") or {}
    przed = (copy.deepcopy(stare), rz.wlaczone(r), r["odpowiedzi"].get("zagranica"))
    pomijane = {x["portal"] for x in stare.get("pomijam") or []}
    wlacz, wylacz = set(w.get("wlacz") or ()), set(w.get("wylacz") or ()) - pomijane
    if w.get("zagranica") in ("tak", "nie"):
        (wlacz if w["zagranica"] == "tak" else wylacz).add(ZAGR)
    zmien_propozycje(r, w["propozycja"], w.get("wlacz") or ())
    zgodne = uzgodnij_zagranice(r, w.get("zagranica") or "", stare.get("zagraniczne") or [], w.get("wlacz") or ())
    _zachowaj_frazy(r, stare)
    bledy = _nieustawione(wlacz, wylacz, rz.wlaczone(r))
    if not zgodne and NIE_TEKSTEM not in bledy:
        bledy.insert(0, NIE_TEKSTEM)
    if bledy:
        r["propozycja"], r["odpowiedzi"] = kopia
        return " ".join(bledy), False
    return opis_zmiany(przed, r), True
