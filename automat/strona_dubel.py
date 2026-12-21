"""Napis w panelu o ofercie, która wróciła: co już jest (CV z datą, praca, wysyłka, podobne CV), odnośnik i „Zaktualizuj CV”.

Panel pyta regułę dubli (`automat/dubel.py`) na żywo, a `Rejestr` (stan.db i katalog teczek) buduje RAZ na `Widok`,
czyli raz na żądanie strony. Teksty z `dubel_teksty.py`. Dane z trafienia idą do HTML tylko przez `escape`.
"""

from __future__ import annotations

from html import escape

from automat import dubel, dubel_teksty
from automat import strona_karty as k
from automat.strona_szablon import ikona


def trafienie(w, o: dict):
    """Trafienie reguły dla oferty `o` (kształt oferty z kolejki: `tab`, `id`, firma, tytuł, adres) albo None."""
    if getattr(w, "_rejestr_dubli", None) is None:
        w._rejestr_dubli = dubel.rejestr_z_konfiguracji(w.s, w.kon, w.dzis, spis=w.spis_teczek)
    pola = {n: o.get(n, "") for n in ("firma", "tytul", "url", "job_id")}
    return w._rejestr_dubli.szukaj({"tab": o["tab"], "id": o["id"], **pola})


def napis(t, prog: int = dubel.DNI_DOMYSLNIE) -> str:
    """Strefa karty z jednym zdaniem o tym, co już jest, i odnośnikiem do oferty bliźniaka (gdy ma wiersz)."""
    odnosnik = ""
    if t.tab is not None and t.wiersz is not None:
        tekst = "Zobacz CV i list" if t.rodzaj == "cv_napisane" else "Zobacz"
        odnosnik = f' <a href="oferta/{int(t.tab)}/{int(t.wiersz)}">{tekst}</a>'
    klasa, ik = ("wait", "warn") if t.rodzaj == "podobne" else ("wait", "info")
    return f'<div class="zone"><p class="state-line {klasa}">{ikona(ik, "")}{escape(dubel_teksty.opis(t, prog))}{odnosnik}</p></div>'


def blok(w, o: dict) -> tuple:
    """(HTML napisu z ewentualnym przyciskiem „Zaktualizuj CV”, czy wolno pokazać przyciski pisania) dla oferty `o`."""
    t = trafienie(w, o)
    if t is None:
        return "", True
    prog = w.kon.dane.get("dni_aktualizacji_cv", dubel.DNI_DOMYSLNIE)
    html = napis(t, prog)
    if t.rodzaj == "cv_napisane":
        html += k.pasek([("aktualizuj", "")], o, w.zn, w.aktywna, w.powody)
    return html, t.rodzaj == "podobne"
