"""Liczy procent dopasowania oferty z ocen wymogów znakami ✅ ⚠️ ❌ ➖ (bez modelu i bez zapisu)."""

from automat.polityka_oceny import WAGI_WYMOGOW, WARTOSC_CZESCIOWO

MOCNE, CZESCIOWE, BRAK, NIE_DOTYCZY = "✅", "⚠️", "❌", "➖"
ZNAKI = (MOCNE, CZESCIOWE, BRAK, NIE_DOTYCZY)
_SELEKTOR = "️"
_PO_NORMALIZACJI = {z.replace(_SELEKTOR, ""): z for z in ZNAKI}


class BladOceny(ValueError):
    """Oceny nie pasują do wymogów; `powody` wymienia każdy błąd."""

    def __init__(self, powody):
        self.powody = list(powody)
        super().__init__("; ".join(self.powody))


def znak(tekst):
    """Zwraca znak oceny z ZNAKI (z selektorem wariantu albo bez) albo None."""
    if not isinstance(tekst, str):
        return None
    return _PO_NORMALIZACJI.get(tekst.strip().replace(_SELEKTOR, ""))


def _sprawdz(wymogi, oceny, wagi):
    """Zbiera powody błędów i zwraca słownik {nr: znak}."""
    powody, znaki = [], {}
    for i, w in enumerate(wymogi, 1):
        if w.get("typ") not in wagi:
            powody.append(f"wymóg {i}: nieznany typ {w.get('typ')!r}")
    for o in oceny:
        nr = o.get("nr")
        if not isinstance(nr, int) or isinstance(nr, bool) or not 1 <= nr <= len(wymogi):
            powody.append(f"numer spoza 1..{len(wymogi)}: {nr!r}")
            continue
        if nr in znaki:
            powody.append(f"wymóg {nr}: numer podwojony")
            continue
        z = znak(o.get("ocena"))
        if z is None:
            powody.append(f"wymóg {nr}: nieznany znak {o.get('ocena')!r}")
        znaki[nr] = z
    brak = [nr for nr in range(1, len(wymogi) + 1) if nr not in znaki]
    if brak:
        powody.append("brak oceny wymogów: " + ", ".join(map(str, brak)))
    if powody:
        raise BladOceny(powody)
    return znaki


def policz(wymogi, oceny, wagi=None, wartosc_czesciowo=WARTOSC_CZESCIOWO):
    """Procent = suma(waga × wartość) / suma wag × 100; ➖ pomijane, brak liczonych daje None."""
    wagi = WAGI_WYMOGOW if wagi is None else wagi
    wartosci = {MOCNE: 1.0, CZESCIOWE: wartosc_czesciowo, BRAK: 0.0}
    znaki = _sprawdz(wymogi, oceny, wagi)
    suma = suma_wag = 0.0
    liczby = dict.fromkeys(ZNAKI, 0)
    nie_licza = []
    for nr, w in enumerate(wymogi, 1):
        z = znaki[nr]
        liczby[z] += 1
        if z == NIE_DOTYCZY:
            nie_licza.append(nr)
            continue
        suma += wagi[w["typ"]] * wartosci[z]
        suma_wag += wagi[w["typ"]]
    procent = round(100 * suma / suma_wag) if suma_wag else None
    return {"procent": procent, "liczby": liczby, "nie_licza": nie_licza}
