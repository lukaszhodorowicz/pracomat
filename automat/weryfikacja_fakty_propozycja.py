"""Walidacja i dopasowanie propozycji filtra faktów do spornego cytatu oraz zawężanie cytatów wielozdaniowych."""

from __future__ import annotations

import re

_RX_TOKEN = re.compile(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]+(?:-[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]+)*")
_RX_SLOWA_ZNACZ = re.compile(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]{4,}")
_RX_CYTAT = re.compile(r"(?:„([^”]+)”|\"([^\"]+)\"|“([^”]+)”)")
_RX_ZAMIANA_STRZALKA = re.compile(r"(?:„[^”]+”|\"[^\"]+\")\s*(?:→|->)\s*(?:„([^”]+)”|\"([^\"]+)\")")
_SKROTY = {
    "np.", "m.in.", "itp.", "itd.", "ok.", "dr.", "r.", "sp.", "o.o.", "ul.",
    "tys.", "mln.", "vs.", "etc.", "e.g.", "i.e.", "mr.", "ms.", "inc.", "ltd.",
}
_STOP_KOTWICE = {
    "oraz", "albo", "przez", "przed", "przy", "jako", "który", "która", "które",
    "with", "from", "that", "this", "have", "were", "been", "into", "over", "also", "then", "them",
}


def _tokeny(tekst: str) -> list[tuple[int, int, str]]:
    return [(m.start(), m.end(), m.group(0).casefold()) for m in _RX_TOKEN.finditer(tekst or "")]


def _slowa(tekst: str) -> set[str]:
    return {w.casefold() for w in _RX_SLOWA_ZNACZ.findall(tekst or "")}


def _rdzenie(tekst: str) -> set[str]:
    return {w[:5] for w in _slowa(tekst) if len(w) >= 5}


def _cytaty_bledu(czesc_bledna: str) -> list[str]:
    """Wyciąga cytaty z opisu błędu z pominięciem samych zamienników po strzałce (`„X” → „Y”` bierze tylko `X`)."""
    zamienniki = {
        (m.group(1) or m.group(2) or "").strip().casefold()
        for m in _RX_ZAMIANA_STRZALKA.finditer(czesc_bledna or "")
    }
    wynik = []
    for m in _RX_CYTAT.finditer(czesc_bledna or ""):
        c = (m.group(1) or m.group(2) or m.group(3) or "").strip()
        if c and c.casefold() not in zamienniki:
            wynik.append(c)
    return wynik


def podziel_zdania(tekst: str) -> list[str]:
    """Dzieli tekst na zdania po znakach `.!?` z pominięciem typowych skrótów."""
    t = " ".join(str(tekst or "").split()).strip()
    if not t:
        return []
    zdania: list[str] = []
    start = 0
    for m in re.finditer(r"[.!?]+(?=\s+[A-ZĄĆĘŁŃÓŚŹŻ„\"])", t):
        koniec = m.end()
        pref = t[start:koniec].rstrip()
        ostatnie = pref.rsplit(" ", 1)[-1].casefold()
        if ostatnie in _SKROTY:
            continue
        if frag := pref.strip():
            zdania.append(frag)
        start = koniec
    if ogon := t[start:].strip():
        zdania.append(ogon)
    return zdania


def zawez_do_blednego_zdania(
    sporna: str, czesc_bledna: str, propozycja: str = "", *, ma_potwierdzone: bool = False
) -> str:
    """Gdy cytat ma kilka zdań, a błąd lub 1-zdaniowa propozycja dotyczy wyłącznie jednego, zawęża cytat do tego zdania."""
    zdania = podziel_zdania(sporna)
    if len(zdania) < 2:
        return sporna
    cyt_bledu = [c.casefold() for c in _cytaty_bledu(czesc_bledna) if c and c.casefold() != propozycja.casefold()]

    if propozycja and len(podziel_zdania(propozycja)) == 1:
        sl_p, rd_p = _slowa(propozycja), _rdzenie(propozycja)
        wyniki = []
        for z in zdania:
            zl = z.casefold()
            traf_cyt = sum(1 for c in cyt_bledu if c in zl)
            traf_sl = len(_slowa(z) & sl_p)
            traf_rd = len(_rdzenie(z) & rd_p)
            wyniki.append((traf_cyt, traf_sl, traf_rd, z))
        def _wynik(x: tuple[int, int, int, str]) -> int:
            return x[0] * 10 + x[1] * 2 + x[2]

        naj = max(wyniki, key=_wynik)
        pozostale = [x for x in wyniki if x[3] != naj[3]]
        max_poz = max((_wynik(x) for x in pozostale), default=0)
        if (
            (naj[0] > 0 or naj[1] >= 2 or naj[2] >= 3)
            and all(x[0] == 0 and x[1] <= 1 for x in pozostale)
            and (max_poz == 0 or _wynik(naj) >= 3 * max_poz)
        ):
            return naj[3]
        return sporna

    if not propozycja and ma_potwierdzone and cyt_bledu:
        pasujace = [z for z in zdania if any(c in z.casefold() for c in cyt_bledu)]
        if len(pasujace) == 1:
            return pasujace[0]
    return sporna


def _znajdz_kotwice(tok_s: list[tuple[int, int, str]], szukane: list[str], od_idx: int = 0) -> list[int]:
    n = len(szukane)
    if not n:
        return []
    return [
        i for i in range(od_idx, len(tok_s) - n + 1)
        if all(tok_s[i + k][2] == szukane[k] for k in range(n))
    ]


def _dobra_pojedyncza_kotwica(slowo: str) -> bool:
    return (len(slowo) >= 4 or "-" in slowo or any(ch.isdigit() for ch in slowo)) and slowo not in _STOP_KOTWICE


def wstaw_fragment(sporna: str, fragment: str) -> str:
    """Pewnie wstawia fragment zdania w `sporna` na podstawie jednoznacznych kotwic po obu stronach; zwraca `""`, gdy niepewne."""
    tok_s = _tokeny(sporna)
    tok_p = _tokeny(fragment)
    if len(tok_p) < 2 or len(tok_s) < 2:
        return ""

    lewy_idx: int | None = None
    if len(tok_p) >= 2:
        traf2 = _znajdz_kotwice(tok_s, [tok_p[0][2], tok_p[1][2]])
        if len(traf2) == 1:
            lewy_idx = traf2[0]
    if lewy_idx is None and _dobra_pojedyncza_kotwica(tok_p[0][2]):
        traf1 = _znajdz_kotwice(tok_s, [tok_p[0][2]])
        if len(traf1) == 1:
            lewy_idx = traf1[0]
    if lewy_idx is None:
        return ""

    prawy_koniec_idx: int | None = None
    if len(tok_p) >= 2:
        traf2_r = _znajdz_kotwice(tok_s, [tok_p[-2][2], tok_p[-1][2]], od_idx=lewy_idx + 1)
        if len(traf2_r) == 1:
            prawy_koniec_idx = traf2_r[0] + 1
    if prawy_koniec_idx is None and _dobra_pojedyncza_kotwica(tok_p[-1][2]):
        traf1_r = _znajdz_kotwice(tok_s, [tok_p[-1][2]], od_idx=lewy_idx + 1)
        if len(traf1_r) == 1:
            prawy_koniec_idx = traf1_r[0]
    if prawy_koniec_idx is None:
        return ""

    n_wyc = prawy_koniec_idx - lewy_idx + 1
    if n_wyc < max(2, int(0.5 * len(tok_p))) or n_wyc > max(len(tok_p) + 3, int(2.0 * len(tok_p))):
        return ""
    l_start, r_end = tok_s[lewy_idx][0], tok_s[prawy_koniec_idx][1]
    if sporna[l_start:r_end].strip().casefold() == fragment.strip().casefold():
        return ""
    if l_start > 0 and fragment[:1].isupper() and sporna[l_start].islower():
        return ""
    wynik = sporna[:l_start] + fragment.strip() + sporna[r_end:]
    if l_start == 0 and sporna[:1].isupper() and wynik[:1].islower():
        wynik = wynik[0].upper() + wynik[1:]
    return wynik


def _wielokropek_pasuje(sporna: str, propozycja: str) -> bool:
    ogon = propozycja.lstrip("…. ").strip()
    slowa = ogon.split()
    sp_low = sporna.casefold()
    return any(" ".join(slowa[:n]).casefold() in sp_low for n in range(min(5, len(slowa)), 0, -1))


def dopasuj_propozycje(sporna: str, propozycja: str, *, inne_cytaty: tuple[str, ...] | list[str] = ()) -> str:
    """Zwraca bezpieczną propozycję do przycisku „Zmień na” albo `""`, gdy fragmentu nie da się pewnie wstawić w zdanie."""
    sp = (sporna or "").strip()
    pr = (propozycja or "").strip()
    if not sp or not pr or sp.casefold() == pr.casefold():
        return ""

    sl_sp, sl_pr = _slowa(sp) - _STOP_KOTWICE, _slowa(pr) - _STOP_KOTWICE
    for inny in inne_cytaty or ():
        if not inny or inny.casefold() == sp.casefold() or inny.casefold() in sp.casefold():
            continue
        sl_inny = _slowa(inny) - _STOP_KOTWICE - sl_sp
        wspolne = sl_inny & sl_pr
        if len(wspolne) >= 3 and len(wspolne) * 2 >= len(sl_inny):
            return ""

    if pr.startswith(("…", "...")):
        return pr if _wielokropek_pasuje(sp, pr) else ""

    if sp[0].islower():
        return pr

    tok_s, tok_p = _tokeny(sp), _tokeny(pr)
    if not tok_s or not tok_p:
        return ""

    if pr[0].islower():
        if tok_p[0][2] == tok_s[0][2] and 0.6 * len(tok_s) <= len(tok_p) <= 1.6 * len(tok_s):
            return pr[0].upper() + pr[1:]
        return wstaw_fragment(sp, pr)

    if not pr.endswith((".", "!", "?")) and tok_p[0][2] != tok_s[0][2] and len(tok_p) <= 0.65 * len(tok_s):
        wstawione = wstaw_fragment(sp, pr)
        if wstawione:
            return wstawione

    if not pr.endswith((".", "!", "?")) and len(tok_s) >= 7 and len(tok_p) <= 3:
        return ""

    return pr
