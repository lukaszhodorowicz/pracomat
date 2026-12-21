"""Formularze rozstrzygnięć dotyczących wpisów bazy faktów."""

import re
from html import escape

from automat.oferta_rozstrzygniecia_tekst import tresc_bez_odwolan
from automat.strona_szablon import liczebnik
from automat.tekst_odsylacze import bez_odsylaczy_i_plikow
from automat.tekst_odwolania_bazy import bez_odwolan_bazy
from automat.weryfikacja_fakty_tekst import oczysc_markdown


def opis_na_ekran(tekst: str) -> str:
    """Opis automatu albo filtra (nie cytat z dokumentu) bez znaków Markdown, nazw plików i numerów linii."""
    return bez_odsylaczy_i_plikow(bez_odwolan_bazy(oczysc_markdown(tekst)))


def wpisy_ab_html(r: dict) -> str:
    wa, wb = r.get("wpis_a"), r.get("wpis_b")
    if not (isinstance(wa, dict) and isinstance(wb, dict)):
        return ""

    def blok(etykieta: str, w: dict) -> str:
        loc = f"{w.get('plik', '')}:{w['linia']}" if w.get("linia") else str(w.get("plik") or "")
        fragment = w.get("surowy_fragment_filtra")
        tresc = str(fragment or w.get("tresc") or "")
        znak = str(w.get("znacznik") or "") if not fragment else ""
        if znak and not tresc.lstrip().startswith(znak):
            tresc = f"{znak} {tresc}" if tresc else znak
        tresc_html = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escape(bez_odsylaczy_i_plikow(tresc)))
        return (
            '<div class="cv-roz-ab-col">'
            f'<div class="cv-kanal-lbl">{escape(etykieta)}'
            + (f' <code class="cv-roz-loc">{escape(loc)}</code>' if loc else "")
            + "</div>"
            f'<p class="cv-roz-baza">{tresc_html}</p></div>'
        )

    powiazane = r.get("powiazane_pary") or []
    dopisek = (
        f'<div class="text-secondary cv-roz-hint">Dotyczy także {len(powiazane)} '
        f"{liczebnik(len(powiazane), 'powiązanej pary wpisów', 'powiązanych par wpisów', 'powiązanych par wpisów')} w bazie — wybór zastosuje się do wszystkich.</div>"
        if powiazane
        else ""
    )
    return f'<div class="cv-roz-ab">{blok("Wpis A", wa)}{blok("Wpis B", wb)}</div>{dopisek}'


def podobne_pytanie_html(r: dict) -> str:
    """Pytanie zwykłym zdaniem: „Wybrałeś: … Czy te wpisy też są nieprawdziwe?”."""
    wybrane = [tresc_bez_odwolan(w).rstrip(".") for w in r.get("wybrane_wersje") or () if w]
    if wybrane:
        wstep = "Wybrałeś: " + " i ".join(f"„{w}”" for w in wybrane) + "."
    else:
        # Karty zapisane przed zmianą mają tylko odrzuconą wersję.
        cytat = tresc_bez_odwolan((r.get("z_czym_sie_kloci") or {}).get("cytat_bazy") or "")
        wstep = f"Odrzuciłeś: „{cytat.rstrip('.')}”." if cytat else ""
    return f'<p class="cv-roz-podobne-pytanie">{escape(wstep)} Czy te wpisy też są nieprawdziwe?</p>'


def podobne_html(rid, wpisy, wyl):
    """Każdy wpis w osobnym wierszu, obok wybory „Zostaw” i „Usuń”; nad listą „Zostaw wszystkie”."""
    wiersze = []
    for i, wpis in enumerate(wpisy, 1):
        nazwa = escape(f"podobny_{rid}_{i}", quote=True)
        miejsce = escape(f'Miejsce w bazie: {wpis["plik"]}, wiersz {wpis["nr"]}', quote=True)
        tekst = escape(tresc_bez_odwolan(wpis["tresc"]))
        opcje = "".join(
            f'<label class="cv-roz-opcja"><input type="radio" name="{nazwa}" value="{akcja}" required{wyl}>'
            f'<span class="cv-roz-opcja-tresc"><span class="cv-roz-opcja-et">{etykieta}</span></span></label>'
            for akcja, etykieta in (("zostaw", "Zostaw"), ("usun", "Usuń"))
        )
        wiersze.append(
            f'<div class="cv-roz-podobny" data-roz-podobny title="{miejsce}">'
            f'<p class="cv-roz-podobny-tresc">{tekst}</p>'
            f'<div class="cv-roz-podobny-wybor">{opcje}</div></div>'
        )
    wszystkie = (
        '<div class="cv-roz-podobne-gora"><button type="submit" class="btn btn-sm btn-outline-secondary" formnovalidate '
        f'name="{escape(f"zostaw_wszystkie_{rid}", quote=True)}" value="1" data-roz-zostaw-wszystkie{wyl}>'
        "Zostaw wszystkie</button></div>"
    )
    return f'<div class="cv-roz-podobne">{wszystkie}{"".join(wiersze)}</div>'
