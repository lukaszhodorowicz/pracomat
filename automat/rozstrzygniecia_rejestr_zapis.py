"""Powiązanie zapisu decyzji A/B z rejestrem i historią zmian."""

import hashlib
import json

from automat import baza_rejestr_faktow as brf


def grupa(oferta: str, r: dict) -> str:
    dane = [oferta, r["id"], r.get("kiedy"), r["odpowiedz"], r.get("wpis_a"), r.get("wpis_b"), r.get("wlasne_brzmienie")]
    return hashlib.sha256(json.dumps(dane, sort_keys=True).encode()).hexdigest()[:24]


def zapisz(dane, r, wa, wb, *, data, kto, oferta, grupa_id, reczna=False):
    dz = r["odpowiedz"]
    wybor = dz in ("prawdziwy_a", "prawdziwy_b")
    wybrany, odrzucony = (wa, wb) if dz == "prawdziwy_a" else (wb, wa)
    wyjasnienie = r.get("wlasne_brzmienie") or ""
    return brf.zapisz(
        dane, temat=r["sporna_rzecz"], decyzja=dz, data=data, kiedy=r.get("kiedy") or "",
        kto=kto, decyzja_id=r["id"], oferta=oferta, grupa_id=grupa_id,
        wpis_a=wa, wpis_b=wb, powiazane_pary=r.get("powiazane_pary", ()),
        wybrana_wersja=wybrany.get("tresc", "") if wybor else wyjasnienie,
        odrzucona_wersja=odrzucony.get("tresc", "") if wybor else "",
        wpis_wybrany=wybrany if wybor else None, wpis_odrzucony=odrzucony if wybor else None,
        wyjasnienie=wyjasnienie, uzasadnienie=r.get("uzasadnienie") or "",
        do_recznej_poprawki=reczna,
    )
