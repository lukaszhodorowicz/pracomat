"""Pomocnicze elementy HTML wspólnej ramy (nagłówek, sekcje zwijane, stronicowanie i wskaźnik ładowania)."""

from __future__ import annotations

from html import escape


def naglowek(h1: str, opis: str = "", prawa: str = "") -> str:
    """Nagłówek strony z opisem; `prawa` to gotowy HTML po prawej stronie."""
    p = f"<p>{escape(opis)}</p>" if opis else ""
    return f'<div class="r-head"><div><h1>{escape(h1)}</h1>{p}</div>{prawa}</div>'


def pusto(tekst: str) -> str:
    return f'<p class="r-empty">{escape(tekst)}</p>'


def sekcja(
    tytul: str,
    ile: int | None,
    tresc: str,
    prawa: str = "",
    kropka: bool = False,
    id_: str = "",
    podpis: str = "",
) -> str:
    """Sekcja z nagłówkiem „Tytuł (N)”, opcjonalnym podpisem pod nim i kartami pod spodem."""
    licznik = f" ({ile})" if ile is not None else ""
    dot = '<span class="r-dot" aria-hidden="true"></span>' if kropka else ""
    ident = f' id="{escape(id_, quote=True)}"' if id_ else ""
    pod = f'<p class="r-sec-sub">{escape(podpis)}</p>' if podpis else ""
    return (
        f'<section class="r-sec"{ident}><div class="r-sec-head"><h2>{dot}{escape(tytul)}{licznik}</h2>{prawa}</div>'
        f"{pod}{tresc}</section>"
    )


def grupa(tytul: str, ile: int, opis: str, tresc: str, otwarta: bool = False) -> str:
    """Sekcja zwijana `<details>` (bez skryptów); domyślnie zwinięta."""
    chev = '<svg class="i i-sm"><use href="#i-chev" /></svg>'
    return (
        f'<details class="r-group"{" open" if otwarta else ""}><summary>'
        f'<span class="r-chev">{chev}</span><h2>{escape(tytul)}</h2><span class="r-n">{ile}</span>'
        f'<span class="r-desc">· {escape(opis)}</span><span class="r-tog"><span class="r-t-closed">Kliknij, aby rozwinąć</span>'
        f'<span class="r-t-open">Zwiń</span></span></summary><div class="r-group-body">{tresc}</div></details>'
    )


def numer_strony(zapytanie: dict) -> int:
    nr = str((zapytanie.get("strona") or [""])[0]).strip()
    return max(1, int(nr)) if nr.isascii() and nr.isdigit() and len(nr) <= 6 else 1


def strony(adres, nr: int, stron: int) -> str:
    if stron <= 1:
        return ""
    numery = sorted({1, stron, *range(max(1, nr - 2), min(stron, nr + 2) + 1)})
    czesci, poprzedni = [], 0
    if nr > 1:
        czesci.append(f'<a class="btn" href="{escape(adres(nr - 1), quote=True)}">Poprzednia</a>')
    else:
        czesci.append('<span class="btn disabled" aria-disabled="true">Poprzednia</span>')
    for n in numery:
        if n - poprzedni > 1:
            czesci.append('<span class="btn disabled" aria-hidden="true">…</span>')
        if n == nr:
            czesci.append(f'<span class="btn btn-primary" aria-current="page">{n}</span>')
        else:
            czesci.append(f'<a class="btn" href="{escape(adres(n), quote=True)}">{n}</a>')
        poprzedni = n
    if nr < stron:
        czesci.append(f'<a class="btn" href="{escape(adres(nr + 1), quote=True)}">Następna</a>')
    else:
        czesci.append('<span class="btn disabled" aria-disabled="true">Następna</span>')
    return f'<div class="btn-group" role="group" aria-label="Strony">{"".join(czesci)}</div>'


def wskaznik_listy() -> str:
    return (
        '<div class="cv-laduje-napis" role="status" aria-live="polite">'
        '<span class="spinner-border spinner-border-sm" aria-hidden="true"></span>Odświeżam listę…</div>'
    )
