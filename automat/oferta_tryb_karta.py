"""Komórka „Tryb i miejsce” na karcie oferty: tryb z ogłoszenia i osobno tryb ze strony pracodawcy z cytatem i adresem.

Ta sama funkcja składa komórkę na pełnej stronie, we fragmencie `fragment/tryb/<tab>/<wiersz>` (odświeżanym, póki
trwa cykl, a krok kanału może jeszcze dopisać tryb pracodawcy) i w znaczkach stanu potoku (`oferta_stan_zywy`), więc
wynik odczytu pojawia się w otwartym panelu bez przeładowania; poza cyklem i potokiem strona niczego nie odpytuje. Przy sporze ogłoszenia ze stroną pracodawcy obie wartości
mają własne etykiety.
"""

from __future__ import annotations

from html import escape

from automat import odswiez, oferty_magazyn as om, oferty_tryb as otryb, rama
from automat.ikony import ikona
from odsiew import skrypt_zapis
from odsiew.skrypt_tryb_pracodawcy import spor_oceny

RODZAJ = "oferta-tryb"
LIMIT_CYTATU = 70


def tryb_i_miejsce(o: dict) -> tuple[str, bool]:
    """(tekst pola: tryb z ogłoszenia albo od pracodawcy i lokalizacja, czy zdalnie)."""
    tryb = str(o.get("work_mode") or "").strip() or otryb.etykieta_pracodawcy(o)
    lok = str(o.get("lokalizacja") or "").strip()
    gdzie = " · ".join(c for c in (tryb, lok) if c) or "Nie podano"
    return gdzie, "zdaln" in gdzie.lower()


def zrodlo_trybu_html(o: dict) -> str:
    """Linia „strona pracodawcy: <tryb> „cytat”” z linkiem do adresu; przy sporze z dopiskiem „inny niż w ogłoszeniu”."""
    tp = otryb.tryb_pracodawcy(o)
    if not tp:
        return ""
    zrodlo = str(tp.get("zrodlo") or "strona pracodawcy").strip()
    etykieta = otryb.etykieta_pracodawcy(o)
    cytat = " ".join(str(tp.get("cytat") or "").split())
    adres = str(tp.get("adres") or "").strip()
    skrot = cytat if len(cytat) <= LIMIT_CYTATU else cytat[: LIMIT_CYTATU - 1].rstrip() + "…"
    spor = spor_oceny(skrypt_zapis.ocena_trybu(o))
    zrodlo_html = (
        f'<a class="meta-src-link" href="{escape(adres, quote=True)}" target="_blank" rel="noopener noreferrer">{escape(zrodlo)}</a>'
        if adres.startswith(("http://", "https://")) else escape(zrodlo)
    )
    tip = rama.atrybuty_podpowiedzi(f"{zrodlo}: {etykieta} „{cytat}”" + (" — inny tryb niż w ogłoszeniu" if spor else ""), "top")
    sporny = ' <span class="meta-spor">inny niż w ogłoszeniu</span>' if spor else ""
    cyt_html = f" „{escape(skrot)}”" if skrot else ""
    return (f'<span class="meta-sub" tabindex="0"{tip}>{zrodlo_html}: <strong class="meta-tryb">{escape(etykieta)}</strong>'
            f"{sporny}{cyt_html}</span>")


def wnetrze(o: dict) -> str:
    """Ikona i tekst komórki (to samo na stronie i we fragmentach odświeżania)."""
    gdzie, zdalnie = tryb_i_miejsce(o)
    return (
        f'<span class="meta-icon" aria-hidden="true">{ikona("device-laptop" if zdalnie else "map-pin", 14)}</span>'
        f'<div class="meta-text"><span class="meta-label">Tryb i miejsce</span><span class="meta-val">{escape(gdzie)}</span>'
        f"{zrodlo_trybu_html(o)}</div>"
    )


def czeka_na_odczyt(o: dict) -> bool:
    """Czy tryb pracodawcy może się jeszcze pojawić z kroku kanału (oferta bez statusu i bez odczytu)."""
    return not otryb.tryb_pracodawcy(o) and not str(o.get("status") or o.get("status_aplikacji") or "").strip()


def cykl_trwa(w) -> bool:
    """Czy trwa cykl automatu (dane ramy liczone raz na żądanie; bez nich: nie)."""
    dane = getattr(w, "dane_ramy", None)
    return bool(callable(dane) and (dane() or {}).get("trwa"))


def komorka(o: dict, *, cykl_trwa: bool = False) -> str:
    """Komórka paska metadanych; odświeża się sama w czasie cyklu i ze znaczkami stanu potoku."""
    if o.get("tab") is None or o.get("id") is None:
        return f'<div class="meta-cell">{wnetrze(o)}</div>'
    tab, wiersz = int(o["tab"]), int(o["id"])
    odsw = odswiez.atrybuty(f"fragment/tryb/{tab}/{wiersz}", odswiez.CO_POSTEP) if cykl_trwa and czeka_na_odczyt(o) else ""
    return f'<div class="meta-cell"{odsw}{odswiez.atrybuty_stanu(tab, wiersz, RODZAJ)}>{wnetrze(o)}</div>'


def fragment(w, tab: int, wiersz: int) -> dict | None:
    """Odpowiedź `fragment/tryb/<tab>/<wiersz>`: bieżąca komórka i czy odświeżać dalej; None, gdy oferty nie ma."""
    o = om.oferta(w.kon, tab, wiersz)
    if o is None:
        return None
    o = {**o, "tab": tab, "id": wiersz}
    return {"html": wnetrze(o), "dalej": czeka_na_odczyt(o) and cykl_trwa(w)}
