"""Protokół Markdown zwykłej weryfikacji i dodatkowych rund stylu."""

import re
from pathlib import Path

from automat import filtry_ustawienia as fu, teczka

PLIK = "weryfikacja.md"
WYLACZONY = "wyłączony w konfiguracji"
NAGLOWEK_UWAG = "Nierozwiązane uwagi stylu"


def _uwagi(uwagi):
    from automat import weryfikacja_styl as styl

    linie = [f"## {NAGLOWEK_UWAG}", "", "Dokumenty mogą przejść dalej; te uwagi można poprawić w teczce oferty."]
    for n, tekst in uwagi.items():
        linie += ["", f"**`{n}`**", ""] + [f"> {x}" for x in styl.linie_uwagi(tekst)]
    return linie


def _sekcja(tekst, tytul, linie):
    wzorzec = rf"^## {re.escape(tytul)}\n.*?(?=^## |\Z)"
    nowa = "\n".join(linie).rstrip() + "\n\n" if linie else ""
    if re.search(wzorzec, tekst, re.M | re.S):
        return re.sub(wzorzec, lambda _: nowa, tekst, flags=re.M | re.S)
    return tekst.rstrip() + "\n\n" + nowa if nowa else tekst


def uzupelnij_uwagi(kat, uwagi):
    plik = kat / PLIK
    if plik.is_file():
        teczka.zapisz(kat, PLIK, _sekcja(plik.read_text(encoding="utf-8"), NAGLOWEK_UWAG, _uwagi(uwagi) if uwagi else []))


def _werdykt(spor):
    werdykt = f"DO POPRAWY (spór: {', '.join(spor)})" if spor else "OK"
    return f"- **Całość: {werdykt}**"


def zapisz(k, protokol, poprawki, odrzucone, spor, wylaczone, niewskazane_bazy, *, zmiany=()):
    from automat import weryfikacja_historia as wh, weryfikacja_styl as styl

    rundy = max(len(v) for v in protokol.values())
    protokol = {n: ([WYLACZONY] + ["—"] * (rundy - 1) if n in wylaczone else v) for n, v in protokol.items()}
    glowa = "| Filtr | " + " | ".join(f"R{i}" for i in range(1, rundy + 1)) + " |"
    linie = [f"# Weryfikacja — {k.oferta.get('firma')}, {k.oferta.get('tytul')}", "", "Pięć niezależnych filtrów (osobne uruchomienia agentów), automat poziomu 2.", ""]
    if k.dane.get("list_pominiety"):
        linie += [f"**List pominięty:** {k.dane['list_pominiety']} (zwiad formularza).", ""]
    linie += ["## Protokół", "", glowa, "|" + " --- |" * (rundy + 1)]
    for n, ww in protokol.items():
        linie.append(f"| `{n}` | " + " | ".join(ww + ["—"] * (rundy - len(ww))) + " |")
    if fu.FAKTY in wylaczone:
        linie += ["", f"**Ostrzeżenie: {fu.OSTRZEZENIE_FAKTOW}** (filtr faktów wyłączony w konfiguracji)."]
    linie += ["", "## Koszt filtrów", ""] + fu.tabela_kosztu(k.dane.get("koszt_filtrow", []))
    linie += ["", "## Poprawione", ""] + [f"- po rundzie {nr}: {x}" for nr, lista in poprawki for x in lista]
    linie += ["", "## Odrzucone uwagi", ""] + [f"- {o.get('uwaga', '')} — {o.get('powod', '')}" for o in odrzucone]
    if niewskazane_bazy:
        linie += ["", "## Niewskazane wpisy bazy", ""] + [f"- {x}" for x in niewskazane_bazy]
    linie += wh.protokol(k.kat)
    if uwagi := k.dane[styl.UWAGI]:
        linie += [""] + _uwagi(uwagi)
    linie += ["", "## Werdykt", "", _werdykt(spor), "- Surowe odpowiedzi filtrów: `_filtry/`."]
    if zmiany:
        linie += ["", "## Rozstrzygnięcia użytkownika", ""] + [f"- {z}" for z in zmiany]
    teczka.zapisz(k.kat, PLIK, "\n".join(linie))


def dopisz_runde_stylu(k, nr, wyniki, poprawki, spor, niewskazane):
    from automat import weryfikacja_historia as wh, weryfikacja_styl as styl

    tekst = (k.kat / PLIK).read_text(encoding="utf-8")
    tytul = f"Dodatkowa runda stylu (R{nr})"
    linie = [f"## {tytul}", "", "Z panelu, bez ponownej kontroli faktów ani deklaracji.", ""]
    linie += [f"- `{n}`: {wyniki.get(n, (WYLACZONY,))[0]}" for n in styl.FILTRY_STYLU]
    linie += [f"- Poprawiono: {x}" for _, lista in poprawki for x in lista]
    linie += [f"- Niewskazany wpis bazy: {x}" for x in niewskazane]
    linie += [""] + fu.tabela_kosztu(k.dane.get("koszt_filtrow", []))
    tekst = _sekcja(tekst, tytul, linie)
    if historia := wh.protokol(k.kat):
        tekst = _sekcja(tekst, historia[1].removeprefix("## "), historia)
    uwagi = k.dane[styl.UWAGI]
    tekst = _sekcja(tekst, NAGLOWEK_UWAG, _uwagi(uwagi) if uwagi else [])
    tekst = re.sub(r"^- \*\*Całość:[^\n]*\*\*", lambda _: _werdykt(spor), tekst, count=1, flags=re.M)
    teczka.zapisz(k.kat, PLIK, tekst)


def zaktualizuj_protokol(
    kat: Path,
    zmiany: list[str],
    niezastosowane: list[str] = (),
    filtry_decyzji: tuple[str, ...] = ("cv-filtr-faktow", "cv-filtr-deklaracji"),
    spor_stylu: list[str] | tuple[str, ...] = (),
    niewskazane: list[str] | tuple[str, ...] = (),
) -> None:
    """Dopisuje rozstrzygnięcia do `weryfikacja.md`; zmienia werdykt na OK wyłącznie gdy nic nie zostało do poprawy."""
    plik = kat / "weryfikacja.md"
    if not plik.is_file():
        return
    tekst = plik.read_text(encoding="utf-8")
    if niezastosowane or niewskazane:
        linie = (
            [f"- {z}" for z in zmiany]
            + [f"- NIE ZASTOSOWANO: {n}" for n in niezastosowane]
            + [f"- NIEWSKAZANE WPISY BAZY: {n}" for n in niewskazane]
        )
        sekcja = "\n\n## Rozstrzygnięcia użytkownika (zatrzymano)\n\n" + "\n".join(linie) + "\n"
        teczka.zapisz(kat, "weryfikacja.md", tekst.rstrip() + sekcja)
        return
    for filtr in filtry_decyzji:
        tekst = re.sub(rf"(\|\s*`{filtr}`\s*\|[^\n]*?)\bPOPRAW\b", r"\1OK", tekst)
    werdykt = _werdykt(spor_stylu) if spor_stylu else "- **Całość: OK (po rozstrzygnięciach użytkownika)**"
    tekst = re.sub(r"^- \*\*Całość:[^\n]*\*\*", lambda _: werdykt, tekst, count=1, flags=re.M)
    sekcja = "\n\n## Rozstrzygnięcia użytkownika\n\n" + "\n".join(f"- {z}" for z in zmiany) + "\n"
    teczka.zapisz(kat, "weryfikacja.md", tekst.rstrip() + sekcja)
