"""Stan LinkedIna na poziomie frazy: kiedy fraza była ostatnio przejrzana w całości i w jakiej kolejności je brać.

Kształt: `stan["linkedin"]["grupy"][grupa]["frazy"][fraza] = <czas ISO>` (zapis zaraz po przejrzeniu frazy). Znacznik
`grupy[grupa]["ostatni_sukces"]` zostaje jako najstarsze przejrzenie z fraz grupy (ustawiany, gdy każda fraza ma wpis);
stary stan zna tylko ten znacznik, więc frazy bez własnego wpisu mogą na nim oprzeć okno (`linkedin.okno_frazy`).
"""

from __future__ import annotations

import datetime as dt


def _czas(iso) -> float | None:
    """Epoka z zapisu ISO; brak albo śmieć w stanie = None (fraza liczy się jak nieprzejrzana)."""
    try:
        return dt.datetime.fromisoformat(iso).timestamp() if iso else None
    except (TypeError, ValueError):
        return None


def wpisy_frazy(stan_grupy) -> dict:
    """Mapa fraza -> czas ISO z wpisu grupy; stary kształt (bez `frazy`) i śmieci dają pustą mapę."""
    frazy = stan_grupy.get("frazy") if isinstance(stan_grupy, dict) else None
    return frazy if isinstance(frazy, dict) else {}


def czas_frazy(stan_grupy, fraza: str) -> float | None:
    """Epoka ostatniego przejrzenia frazy albo None, gdy fraza nie ma własnego wpisu."""
    return _czas(wpisy_frazy(stan_grupy).get(fraza))


def czas_znacznika_grupy(stan_grupy) -> float | None:
    """Epoka starego znacznika `ostatni_sukces` grupy (None, gdy go nie ma)."""
    return (
        _czas(stan_grupy.get("ostatni_sukces"))
        if isinstance(stan_grupy, dict)
        else None
    )


def kolejnosc_fraz(ust: dict, stan: dict) -> list:
    """Pary (grupa, fraza) do biegu: najdawniej przejrzane pierwsze, fraza bez wpisu jest najstarsza.

    Remis rozstrzyga kolejność grup z `kolejnosc`, potem kolejność fraz w grupie. Dzięki temu kolejne biegi obchodzą
    wszystkie frazy wszystkich grup, nawet gdy budżet czasu starcza tylko na ułamek jednego obchodu.
    """
    grupy = stan.get("grupy") or {}
    pary = [(g, f, i) for g in ust["kolejnosc"] for i, f in enumerate(ust["grupy"][g])]
    pozycja = {g: n for n, g in enumerate(ust["kolejnosc"])}
    pary.sort(
        key=lambda p: (
            czas_frazy(grupy.get(p[0]), p[1]) or float("-inf"),
            pozycja[p[0]],
            p[2],
        )
    )
    return [(g, f) for g, f, _ in pary]


def zaznacz_fraze(
    stan: dict, ust: dict, grupa: str, fraza: str, teraz: dt.datetime
) -> None:
    """Zapisuje przejrzenie frazy i, gdy każda fraza grupy ma już wpis, ustawia `ostatni_sukces` grupy na najstarszy z nich."""
    grupy = stan.setdefault("grupy", {})
    if not isinstance(grupy.get(grupa), dict):
        grupy[grupa] = {}
    wpis = grupy[grupa]
    if not isinstance(wpis.get("frazy"), dict):
        wpis["frazy"] = {}
    wpis["frazy"][fraza] = teraz.isoformat(timespec="seconds")
    czasy = [czas_frazy(wpis, f) for f in ust["grupy"][grupa]]
    if all(c is not None for c in czasy):
        najstarsza = min(ust["grupy"][grupa], key=lambda f: czas_frazy(wpis, f))
        wpis["ostatni_sukces"] = wpis["frazy"][najstarsza]


def zatwierdz_grupe(k, w, grupa: str, stan: dict, bufor: dict) -> None:
    """Zapisuje oczekujące oferty grupy i (dopiero po udanym zapisie) znaczniki przejrzanych fraz."""
    paczki = bufor.pop(grupa, ())
    if not paczki:
        return
    oferty = [o for _, of, _ in paczki for o in of]
    znaczniki = [fr for fr, _, oznacz in paczki if oznacz]

    def _oznacz() -> bool:
        for fr in znaczniki:
            zaznacz_fraze(stan, k.ust, grupa, fr, k.teraz)
        if oferty:
            stan["cisza_biegi"] = 0
        return bool(znaczniki)

    if k.zapisz_porcje is not None:
        k.zapisz_porcje(w, oferty, _oznacz)
    else:
        _oznacz()
    w.oferty.extend(oferty)


def _odmiana_fraz(n: int) -> str:
    if n == 1:
        return "fraza"
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return "frazy"
    return "fraz"


def podsumowanie_rund(strony_w_rundach: list[int], przeczytane_do_konca: int) -> str:
    """Jednozdaniowe podsumowanie rund do dziennika, np. „LinkedIn: strona 1 z 40 fraz, strona 2 z 40; przeczytane do końca: 31 fraz”."""
    czesci = []
    for nr, ile in enumerate(strony_w_rundach, 1):
        if ile <= 0:
            continue
        if not czesci:
            dopelniacz = "frazy" if ile == 1 else "fraz"
            czesci.append(f"strona {nr} z {ile} {dopelniacz}")
        else:
            czesci.append(f"strona {nr} z {ile}")
    rundy_tekst = ", ".join(czesci) if czesci else "0 stron"
    return f"LinkedIn: {rundy_tekst}; przeczytane do końca: {przeczytane_do_konca} {_odmiana_fraz(przeczytane_do_konca)}"
