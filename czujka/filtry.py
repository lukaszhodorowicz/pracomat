"""Wspólny filtr agregatorów: czyta wszystkie listy słów i progi z ustawień źródła (`czujka/konfiguracja.py`).

Filtr działa na ofertach z `meta` (poziom, umowa, stawka, kategorie, lokalizacja, opis do sygnałów); oferta bez `meta`
(zlecenia ze społeczności n8n) przechodzi tylko filtr tytułu i firm blokowanych. Dedup po (tytuł + firma) jest wspólny
dla wszystkich agregatorów w kolejności portali, więc ten sam wariant roli z dwóch portali liczy się raz.
"""

from __future__ import annotations

import re

from automat import slad
from czujka.slad_etapu import karta
from czujka.konfiguracja import FILTRY_WSPOLNE, filtry_portalu
from czujka.oferta import do_ms
from czujka.tytuly import firma_zablokowana, firmy_z_listy, powod_tytulu, wzorce_osobno, wzorzec_slow


def asstr(x) -> str:
    return ", ".join(map(str, x)) if isinstance(x, list) else str(x or "")


def _filtry(filtry: dict | None) -> dict:
    return filtry if isinstance(filtry, dict) else filtry_portalu()


def czarna(tl: str, filtry: dict | None = None) -> bool:
    """Czy tytuł trafia na listę zakazanych słów (z wyjątkiem `tytul_wyjatki`) albo na listę szumu."""
    f = _filtry(filtry)
    ban = wzorzec_slow(f.get("tytul_zakazane"))
    wyj = wzorzec_slow(f.get("tytul_wyjatki"))
    if ban and ban.search(tl) and not (wyj and wyj.search(tl)):
        return True
    szum = wzorzec_slow(f.get("tytul_szum"))
    return bool(szum and szum.search(tl))


def wykluczony_tytul(tl: str, filtry: dict | None = None) -> bool:
    """Czy tytuł zawiera wykluczony system albo domenę (np. ERP) z ustawień źródła."""
    wykl = wzorzec_slow(_filtry(filtry).get("wykluczone_systemy"))
    return bool(wykl and wykl.search(tl))


def _slowa_tytulu(tl: str) -> set[str]:
    """Podział tytułu na tokeny jak w starym filtrze agregatorów (myślnik i kropka należą do słowa)."""
    return set(re.findall(r"(?:[^\W_]|[\-.])+", tl.lower()))


def rdzen_w_tytule(tl: str, slowa: set | None = None, filtry: dict | None = None) -> bool:
    """Czy tytuł zawiera słowo rdzenia albo słowo trenerskie z ustawień źródła (puste obie listy = brak wymagania).

    Pojedyncze słowa rdzenia bez gwiazdek dopasowują całe tokeny tytułu (myślnik i kropka łączą token jak przed
    zmianą); wpisy z gwiazdką `*` albo ze spacją działają przez `wzorzec_slow`.
    """
    f = _filtry(filtry)
    wpisy = [str(s).strip() for s in (f.get("tytul_rdzen") or ()) if str(s).strip()]
    trener = wzorzec_slow(f.get("tytul_trener"))
    if not wpisy and trener is None:
        return True
    tokeny = slowa if slowa is not None else _slowa_tytulu(tl)
    proste = [s.lower() for s in wpisy if "*" not in s and " " not in s]
    if any(s in tokeny for s in proste):
        return True
    wzorcowe = wzorzec_slow([s for s in wpisy if "*" in s or " " in s])
    return bool((wzorcowe and wzorcowe.search(tl)) or (trener and trener.search(tl)))


@slad.wezel("Czujka: filtr ogłoszenia")
def powod_odrzucenia(tytul: str, posted, meta: dict, teraz_ms: int, filtry: dict | None = None) -> str | None:
    """Kontrola oferty agregatora według ustawień źródła (bez dedupu, ten jest w `filtruj_agregatory`)."""
    f = _filtry(filtry)
    tl = (tytul or "").lower()
    max_dni = int(f.get("max_wiek_dni") or 0)
    t = do_ms(posted)
    if max_dni > 0 and t is not None and teraz_ms - t > max_dni * 86400000:
        return "za stare"
    ban = wzorzec_slow(f.get("tytul_zakazane"))
    wyj = wzorzec_slow(f.get("tytul_wyjatki"))
    if ban and ban.search(tl) and not (wyj and wyj.search(tl)):
        return "czarna lista"
    szum = wzorzec_slow(f.get("tytul_szum"))
    if szum and szum.search(tl):
        return "szum"
    if wykluczony_tytul(tl, f):
        return "WYKL_TYTUL"
    if not rdzen_w_tytule(tl, filtry=f):
        return "brak rdzenia"
    loc = (meta.get("location") or "").lower()
    kraje = wzorzec_slow(f.get("kraje_ok"))
    if loc and kraje and not kraje.search(loc):
        return "geo"
    sen = meta.get("seniority")
    poziomy_ok = {str(p).strip().lower() for p in (f.get("poziomy_ok") or ()) if str(p).strip()}
    poziomy = [str(s).lower() for s in (sen if isinstance(sen, list) else [sen] if sen else [])]
    if poziomy and poziomy_ok and not any(p in poziomy_ok for p in poziomy):
        return "poziom"
    umowy = wzorzec_slow(f.get("umowy_zakazane"))
    if umowy and umowy.search(asstr(meta.get("employment"))):
        return "typ umowy"
    if _za_niska_stawka(meta, f):
        return "stawka"
    opis = meta.get("desc") or ""
    blokery = wzorzec_slow(f.get("blokery"))
    if blokery and blokery.search(tytul + " " + opis):
        return "blokery"
    st = tytul + " " + opis + " " + " ".join(meta.get("categories") or [])
    syg = wzorce_osobno(f.get("sygnaly"))
    anty = wzorce_osobno(f.get("anty_sygnaly"))
    pozytywne = sum(bool(w.search(st)) for w in syg)
    negatywne = sum(bool(w.search(st)) for w in anty)
    punkty = pozytywne * f.get("waga_sygnalu", FILTRY_WSPOLNE["waga_sygnalu"])
    punkty -= negatywne * f.get("kara_antysygnalu", FILTRY_WSPOLNE["kara_antysygnalu"])
    prog = f.get("min_punkty_sygnalow", FILTRY_WSPOLNE["min_punkty_sygnalow"])
    wynik = "sygnały/anty" if punkty < prog else None
    slad.dane({"wynik": wynik, "powód": wynik or "oferta przeszła filtry i osiągnęła próg sygnałów",
               "reguła": "min_punkty_sygnalow", "punkty": punkty, "próg": prog})
    return wynik


def _za_niska_stawka(meta: dict, filtry: dict) -> bool:
    koniec = filtry.get("porownywana_stawka", FILTRY_WSPOLNE["porownywana_stawka"])
    pierwsze, drugie = ("salmin", "salmax") if koniec == "dolna" else ("salmax", "salmin")
    top = meta.get(pierwsze) or meta.get(drugie)
    try:
        top = float(str(top).replace(" ", "").replace(",", ".")) if top else 0.0  # portal podaje kwotę liczbą albo tekstem
    except ValueError:
        return False
    if not top:
        return False
    min_mies = int(filtry.get("min_mies") or 0)
    min_roczne = int(filtry.get("min_roczne") or 0)
    okres = (meta.get("salperiod") or "").lower()
    if "month" in okres:
        return min_mies > 0 and not top >= min_mies
    if "hour" in okres:
        godziny = filtry.get("godziny_miesiaca", FILTRY_WSPOLNE["godziny_miesiaca"])
        return min_mies > 0 and top * godziny < min_mies
    return min_roczne > 0 and not top >= min_roczne


def filtruj_agregatory(
    wyniki: list,
    teraz_ms: int,
    filtry_portali: dict | None = None,
    *,
    klucze=None,
    widziane_id: set | None = None,
    widziane_dk: set | None = None,
) -> None:
    """Wspólny filtr i dedup (tytuł + firma) dla agregatorów po kolei; każde źródło używa własnych ustawień filtrów.

    Oferta bez `meta` (zlecenia n8n) omija filtr treści, ale przechodzi kontrolę tytułu i firm blokowanych.
    Opcjonalne zbiory `widziane_id` i `widziane_dk` pozwalają filtrować portale na bieżąco w trakcie biegu.
    """
    from automat.polityka_duplikatow import DOMYSLNE

    klucze = DOMYSLNE["agregatory"] if klucze is None else klucze
    widziane_id = set() if widziane_id is None else widziane_id
    widziane_dk = set() if widziane_dk is None else widziane_dk
    for w in wyniki:
        f = (filtry_portali or {}).get(w.portal) or filtry_portalu(w.portal)
        firmy = firmy_z_listy(f.get("firmy_blokowane"))
        zostaje = []
        for o in w.oferty:
            with karta(w.tabela, o):
                k = o["job_id"] or o["url"]
                if not k or ("id_lub_url" in klucze and k in widziane_id):
                    continue
                widziane_id.add(k)
                if (nazwa := firma_zablokowana(o.get("firma", ""), firmy)):
                    w.odrzuc(f"firma zablokowana: {nazwa}")
                    continue
                meta = o.get("meta")
                if meta is None:
                    powod = powod_tytulu(o["tytul"], f)
                    if powod:
                        w.odrzuc(powod)
                    else:
                        zostaje.append(o)
                    continue
                dk = o["tytul"].lower().strip() + "|" + o["firma"].strip().lower()
                if "ft" in klucze and dk in widziane_dk:
                    w.odrzuc("duplikat tytuł+firma")
                    continue
                powod = powod_odrzucenia(o["tytul"], o["posted"], meta, teraz_ms, f)
                if powod:
                    w.odrzuc(powod)
                    continue
                widziane_dk.add(dk)
                zostaje.append(o)
        w.oferty = zostaje
