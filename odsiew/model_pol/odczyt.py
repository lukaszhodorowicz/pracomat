"""Odczyt odpowiedzi modelu pól: JSON z tekstu, zakresy znaków wartości pól i pewność pola z prawdopodobieństw tokenów.

Odpowiedź, która nie jest obiektem JSON, daje jawny znacznik `NieczytelnyJSON` z powodem i surowym tekstem, nigdy pusty
słownik: pusty wynik wyglądałby jak „model nic nie znalazł” (lekcja z 04.11.2026, LEARNED.md).
Zakresy i pewność liczą się tak jak w prototypie (krok_pewnosc.py): pewność pola to najniższe i średnie prawdopodobieństwo
tokenów jego wartości, bez tokenów samej składni JSON (cudzysłowy, przecinki, nawiasy).
"""

import json
import math
import re
from dataclasses import dataclass

# Tokeny samej składni JSON, które nie niosą wartości pola (technika formatu, nie decyzja o ofercie).
SKLADNIA = frozenset(('"', '",', ',', '[', ']', '{', '}', ''))
RX_KLUCZ = re.compile(r'"([a-z_]+)"\s*:\s*')
OGRODZENIE = "```"


@dataclass(frozen=True)
class NieczytelnyJSON:
    """Znacznik błędu: odpowiedź modelu nie jest obiektem JSON (`powod` po polsku, `tekst` to surowa odpowiedź)."""

    powod: str
    tekst: str

    def __bool__(self):
        return False


def json_z(tekst):
    """Słownik z odpowiedzi modelu (bez części myślenia i ogrodzenia ```json) albo `NieczytelnyJSON`."""
    t = tekst.split("</think>")[-1].strip()
    if t.startswith(OGRODZENIE):
        t = t[len(OGRODZENIE):].removeprefix("json")
    t = t.removesuffix(OGRODZENIE).strip()
    try:
        dane = json.loads(t)
    except json.JSONDecodeError as e:
        return NieczytelnyJSON(f"odpowiedź modelu to nie JSON ({e.msg}, znak {e.pos})", tekst)
    if not isinstance(dane, dict):
        return NieczytelnyJSON(f"odpowiedź modelu to JSON typu {type(dane).__name__}, a nie obiekt z polami", tekst)
    return dane


def tokeny(odp):
    """Lista (początek, koniec, token, p, alternatywy) w tekście odpowiedzi z `completion_probabilities` serwera."""
    wynik, poz = [], 0
    for t in odp.get("completion_probabilities") or []:
        tekst = t.get("token", "")
        alt = [(a.get("token", ""), math.exp(a["logprob"])) for a in t.get("top_logprobs") or []]
        wynik.append((poz, poz + len(tekst), tekst, math.exp(t["logprob"]), alt))
        poz += len(tekst)
    return wynik


def zakresy(tekst):
    """Zakresy znaków wartości: lista (pole, początek, koniec, wartość); elementy list napisów osobno jako pole[i]."""
    dec, wynik = json.JSONDecoder(), []
    for m in RX_KLUCZ.finditer(tekst):
        try:
            wart, koniec = dec.raw_decode(tekst, m.end())
        except json.JSONDecodeError:
            continue
        wynik.append((m.group(1), m.end(), koniec, wart))
        if isinstance(wart, list) and all(isinstance(x, str) for x in wart):
            szuk = m.end()
            for i, x in enumerate(wart):
                zapis = json.dumps(x, ensure_ascii=False)[1:-1]
                p = tekst.find(zapis, szuk)
                if p >= 0:
                    wynik.append((f"{m.group(1)}[{i}]", p, p + len(zapis), x))
                    szuk = p + 1
    return wynik


def pewnosc(tok, od, do):
    """Pewność wartości w zakresie [od, do): min, średnia, liczba tokenów, najsłabszy token i jego alternatywy; None bez tokenów."""
    w = [t for t in tok if t[0] < do and t[1] > od and t[2].strip() not in SKLADNIA]
    if not w:
        return None
    najs = min(w, key=lambda t: t[3])
    return {"min": round(najs[3], 3), "srednia": round(sum(t[3] for t in w) / len(w), 3), "tokenow": len(w),
            "najslabszy_token": najs[2], "alternatywy": [(a, round(p, 3)) for a, p in najs[4]]}


def pola(odp):
    """Pola odpowiedzi serwera z pewnością: lista słowników {pole, wartosc, min, srednia, …} (bez tokenów: same pola)."""
    tok = tokeny(odp)
    return [{"pole": p, "wartosc": w, **(pewnosc(tok, od, do) or {})} for p, od, do, w in zakresy(odp.get("content", ""))]
