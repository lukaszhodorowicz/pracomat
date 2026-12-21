"""Statusy ofert czekających na potwierdzenie i odczyt JSON z odpowiedzi modelu."""

import json
import re

# --- worki DO_POTWIERDZENIA (D-2026-07-30-25) ---
# `Triaż` w Baserow to zwykły tekst (sprawdzone 31.07 na tab 625 i 624), więc nowe wartości
# nie wymagają zmiany schematu. WSZYSTKIE testy przynależności do worka idą przez
# `startswith(DP)` — stare wiersze z gołym „DO_POTWIERDZENIA" zostają w obiegu.
DP = 'DO_POTWIERDZENIA'
DP_TRYB = 'DO_POTWIERDZENIA_TRYB'      # brak informacji o ofercie → jedno pytanie/dociągnięcie
DP_WYMOG = 'DO_POTWIERDZENIA_WYMOG'    # brak narzędzia u kandydata → decyzja właściciela

DP_KRYTERIUM = 'DO_POTWIERDZENIA_KRYTERIUM'


def _normalizuj(p):
    if isinstance(p, dict) and 'wyniki' in p:
        return p['wyniki']
    return p if isinstance(p, list) else [p]


def wyciag_json(text):
    """JSON z odpowiedzi modelu — także z surowego toku rozumowania.

    Zwykły `re.search` wystarczał, dopóki treść była czystym JSON-em. Gdy `content` jest pusty
    i czytamy `reasoning_content` (31.07), tekst zawiera KILKA fragmentów JSON wymieszanych ze
    zdaniami po angielsku — zachłanne dopasowanie od pierwszego `{` do ostatniego `}` daje
    śmieci. Dlatego: najpierw stara droga, a gdy zawiedzie — skanowanie wszystkich pozycji
    startowych dekoderem i wybór OSTATNIEGO poprawnego wyniku (model dopisuje odpowiedź
    na końcu rozumowania).
    """
    text = re.sub(r'```(?:json)?', '', text)
    m = re.search(r'[\[{].*[\]}]', text, re.S)
    if m:
        try:
            return _normalizuj(json.loads(m.group(0)))
        except ValueError:
            pass
    dekoder, najlepszy = json.JSONDecoder(), None
    for i, znak in enumerate(text):
        if znak not in '[{':
            continue
        try:
            p, _ = dekoder.raw_decode(text[i:])
        except ValueError:
            continue
        wyniki = _normalizuj(p)
        # interesują nas tylko werdykty (obiekty z `id`), nie przypadkowe słowniki z rozumowania
        if isinstance(wyniki, list) and any(isinstance(w, dict) and 'id' in w for w in wyniki):
            if najlepszy is None or len(wyniki) >= len(najlepszy):
                najlepszy = wyniki
    if najlepszy is None:
        raise ValueError('brak JSON: ' + text[:150])
    return najlepszy

def etykieta_worka(triaz_val):
    return triaz_val.rsplit('_', 1)[1].lower() if triaz_val != DP else 'ogólna'
