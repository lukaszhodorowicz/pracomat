"""Znaczki stanu oferty wysyłane razem z fragmentem postępu pisania CV."""

from __future__ import annotations

from html import escape

from automat import dane as dane_mod, dzis_szczegoly, postep_karta, postep_pisania
from automat import oferta_czesci as oc
from automat import oferta_naglowek_wymogi as onw
from automat import oferta_tryb_karta as otk
from automat import oferta_wybor_linku as owl
from automat import oferta_wymogi as ow
from automat import oferty_magazyn as om
from automat import oferty_sekcje as os_
from automat import stan as st
from automat import stan_oferty_opis as opis_stanu
from automat import stan_wysylki as sv


def blok_stanu(linia_stanu: str, napis_dubla: str = "") -> str:
    return f'<div class="cv-state-extra">{linia_stanu}{napis_dubla}</div>' if (linia_stanu or napis_dubla) else ""


def znaczki_stanu(w, tab: int, wiersz: int, a: dict | None = None) -> dict[str, str]:
    """Znaczki stanu oferty spoza `#postep` (nagłówek oferty, pasek kroków, plakietka na Dziś) wg `stan_oferty_opis`.

    Trafiają do odpowiedzi `fragment/postep/...`, żeby strona otwarta w czasie biegu po zatrzymaniu albo końcu
    pokazała bieżący stan, a nie ten z chwili wczytania. Pusty słownik, gdy oferta nie ma stanu z potoku.
    """
    a = postep_pisania.stan_do_panelu(w.s, a or w.s.aplikacja(tab, wiersz))
    if not a or a["stan"] in (st.NOWA, st.POMINIETA):
        return {}
    o = {**(om.oferta(w.kon, tab, wiersz) or {}), **os_.z_aplikacji(w, a)}
    o.setdefault("tab", tab)
    o.setdefault("id", wiersz)
    kat = w.teczki_ofert.get((tab, wiersz))
    z = sv.Wysylki(w.s).ostatnie(tab, wiersz)
    kroki = w.s.kroki_oferty(tab, wiersz)
    zlecone = onw.czy_zlecone(w, o, a)
    w_toku = postep_pisania.w_toku(w.s, a)
    zakonczona = a["stan"] in (st.WYSLANA, st.WYSLANA_NIEPOTW, st.ODRZUCONA) or bool(om.zajeta(o))
    opis_st = opis_stanu.opisz(
        a["stan"], str(a.get("powod") or ""), kroki, kat,
        o=o, z=z, dzis=w.dzis_warszawa, zmieniono=str(a.get("zmieniono") or ""),
    )
    wybor_linku = None if (w_toku or zakonczona) else owl.stan_wyboru(kat, a, opis_st, kat)
    plakietka, linia = oc.plakietka_stanu(
        o, a, z, None, w.dzis_warszawa, kat=kat, kroki=kroki, kon=w.kon, zlecone=zlecone, wybor_linku=wybor_linku,
    )
    et, kl = dzis_szczegoly.plakietka_oferty({**o, "aplikacja": a, "stan": a["stan"], "teczka": kat})
    dane_kat = dane_mod.katalog(w.kon["sciezki"], w.kon["sciezki.repo"]) if w.kon.dane.get("sciezki") else None
    return {
        "oferta-plakietka": plakietka,
        "oferta-linia": blok_stanu(linia),
        "oferta-kroki": oc.wnetrze_paska_krokow(w, a, o, kat, z, zlecone=zlecone, wybor_linku=wybor_linku),
        ow.RODZAJ_ZYWY: ow.karta_wymogow(o, a, zlecone=zlecone, zn=w.zn, aktywna=w.aktywna, dane=dane_kat),
        "dzis-plakietka": f'<span class="{kl}">{escape(et)}</span>' if et else "",
        otk.RODZAJ: otk.wnetrze(o),
    }


def fragment_postepu(w, tab: int, wiersz: int) -> dict | None:
    """Odpowiedź `fragment/postep/<tab>/<wiersz>`: karta postępu (`html`, `dalej`) oraz znaczki stanu (`oferta`, `stan`)."""
    d = postep_karta.fragment_postepu(w, tab, wiersz)
    if d is None:
        return None
    stan = znaczki_stanu(w, tab, wiersz)
    if stan:
        d.update(oferta=f"{int(tab)}/{int(wiersz)}", stan=stan)
    return d
