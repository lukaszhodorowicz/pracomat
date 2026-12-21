"""Strona przeglądu, część wysyłki (faza 3): podsumowanie dowodu ostatniego zadania i przyciski wg stanu.

Dowód pochodzi z `wysylki.dowod` w stan.db (agent odsyła go POST-em), więc strona nie czeka na Syncthing.
Przyciski: próba (od poziomu 1), wyślij i wyślij z mojej ręki (od poziomu 2 albo przy `wysylka.z_panelu`), cofnij, zalicz system,
poszło / nie poszło przy zadaniu, przy którym agent milczy dłużej niż `wysylka.milczenie_min`.
"""

from __future__ import annotations

from html import escape

from automat import stan as st
from automat.konfiguracja import wysylka_dozwolona
from automat.strona import _formularz
from automat.stan_wysylki import Wysylki

TRYBY = {"proba": "próba", "reczna": "klikasz Ty", "wyslij": "wysyła agent"}


def podsumowanie(z: dict | None) -> str:
    """Krótki opis zadania i dowodu: tryb, pola, braki, pliki, zatrzymanie, potwierdzenie."""
    if not z:
        return ""
    d = z.get("dowod") or {}
    czesci = [
        f"zadanie {z['id']}: {TRYBY.get(z['tryb'], z['tryb'])}, system {escape(z['system'] or '?')}"
    ]
    if z.get("przyjeto") and not z.get("zakonczono"):
        czesci.append(f"agent pracuje od {escape(z['przyjeto'][11:16])}")
    if d.get("pola"):
        pelne = sum(1 for p in d["pola"] if p.get("wartosc"))
        czesci.append(f"pola: {pelne}/{len(d['pola'])} z wartością")
    if d.get("puste_wymagane"):
        czesci.append("puste wymagane: " + escape(", ".join(d["puste_wymagane"])[:200]))
    for p in d.get("pliki", []):
        opis = p.get("w_probie") or (
            "potwierdzony" if p.get("potwierdzony") else p.get("opis", "?")
        )
        czesci.append(f"plik {escape(p.get('nazwa', ''))}: {escape(str(opis)[:120])}")
    if (d.get("zatrzymanie") or {}).get("powod"):
        etykieta = "wynik" if d.get("ogloszenie_zdjete") else "zatrzymanie"  # zdjęte ogłoszenie to nie błąd wysyłki
        czesci.append(f"{etykieta}: " + escape(d["zatrzymanie"]["powod"][:200]))
    if (d.get("potwierdzenie") or {}).get("cytat"):
        czesci.append("potwierdzenie: " + escape(d["potwierdzenie"]["cytat"][:200]))
    if z.get("potwierdzenie"):
        czesci.append("mail: " + escape(z["potwierdzenie"][:160]))
    if d.get("pola"):
        lista = "".join(
            f"<li>{escape(p.get('etykieta', '')[:80])}{' *' if p.get('wymagane') else ''}: "
            f"{escape(str(p.get('wartosc', ''))[:120]) or '<i>puste</i>'}</li>"
            for p in d["pola"][:40]
        )
        czesci.append(
            f"<details><summary>pola formularza</summary><ul>{lista}</ul></details>"
        )
    return '<br><span class="meta">' + "<br>".join(czesci) + "</span>"


def akcje(s: st.Stan, o: dict, stan: str, poziom: int, milczenie: int, z_panelu: bool = False) -> list:
    """Akcje wysyłki dla oferty w danym stanie jako [(akcja, napis)] (pusta lista, gdy żadna nie pasuje)."""
    w = Wysylki(s)
    z = w.ostatnie(o["tab"], o["id"])
    if stan == st.DO_WYSYLKI:
        return [("cofnij", "cofnij")]
    if stan == st.W_WYSYLCE:
        if z and any(m["id"] == z["id"] for m in w.milczace(milczenie)):
            return [("poszlo", "poszło"), ("nie_poszlo", "nie poszło")]
        return []
    if stan in (st.WYSLANA, st.WYSLANA_NIEPOTW):
        zalicz = z and z["wynik"] == st.WYSLANA and z["tryb"] != "proba" and z["system"]
        if zalicz and not w.zaliczony(z["system"], False):
            return [("zalicz", f"zalicz system {z['system']}")]
        return []
    if stan in (st.CV_GOTOWE, st.PROBA) or (stan == st.ZATRZYMANA and z):
        wynik = [("proba", "próba wypełnienia")]
        if wysylka_dozwolona(poziom, z_panelu):
            wynik.append(("reczna", "wyślij z mojej ręki"))
        return wynik
    return []


def przyciski(
    s: st.Stan, o: dict, stan: str, zn: str, aktywna: bool, poziom: int, milczenie: int, z_panelu: bool = False
) -> str:
    """Przyciski wysyłki dla oferty w danym stanie (pusty tekst, gdy żaden nie pasuje)."""
    return "".join(_formularz(a, o, zn, n, aktywna) for a, n in akcje(s, o, stan, poziom, milczenie, z_panelu))
