"""Trasy odświeżania fragmentów panelu `/<token>/fragment/...`: pasek stanu cyklu i postęp pisania CV jako JSON `{"html", "dalej"}`.

`html` to nowa zawartość elementu z `data-odswiez` (składana tymi samymi funkcjami co strona, więc wygląd się nie rozjeżdża),
`dalej` mówi skryptowi `panel.js`, czy odświeżać dalej (cykl albo pisanie CV jeszcze trwa). Trasa nic nie zapisuje.
"""

from __future__ import annotations

import json

from automat import odswiez, oferta_stan_zywy, ponow_triaz_panel, rama, ustawienia_polaczenie
from automat import strona_chatgpt_codex as scc
from automat import strona_konta_portali as skp
from automat.strona_widok import Widok


SEGMENTY = (odswiez.ADRES_SKRYPTU, "fragment")  # pierwsze segmenty adresów obsługiwanych tutaj


def obsluz(w: Widok, seg: list) -> tuple:
    """(kod, treść, typ) dla `panel.js` albo `fragment/...`; błąd składania fragmentu to 500, nie zerwane połączenie."""
    if seg == [odswiez.ADRES_SKRYPTU]:
        return 200, odswiez.SKRYPT, "text/javascript; charset=utf-8"
    try:
        dane = fragment(w, seg[1:]) if seg[0] == "fragment" else None
    except Exception as e:  # noqa: BLE001  # skrypt przy błędzie próbuje za okres
        return 500, f"błąd serwera: {type(e).__name__}", "text/plain; charset=utf-8"
    if dane is None:
        return 404, "nie ma takiej strony", "text/plain; charset=utf-8"
    return 200, json.dumps(dane, ensure_ascii=False), "application/json; charset=utf-8"


def fragment(w: Widok, seg: list) -> dict | None:
    """Fragment dla segmentów po `fragment/` (`pasek`, `pasek/nowa`, `pasek/stara`, `pasek/oferty`, `pasek/dziennik`, `postep/<tab>/<wiersz>`, `tryb/<tab>/<wiersz>`, `start/<n>`) albo None (404)."""
    if seg in (["pasek"], ["pasek", "nowa"], ["pasek", "stara"]):
        d = w.dane_ramy()
        html = rama.pasek_wnetrze(d["ostatnie"], d["nastepne"], d["wskaznik"], d["trwa"])
        return {"html": html, "dalej": bool(d.get("trwa"))}
    if seg == ["pasek", "oferty"]:
        from automat import oferty_ekran  # noqa: PLC0415

        d = w.dane_ramy()
        return {"html": oferty_ekran.pigulka_skanowania_wnetrze(d), "dalej": bool(d.get("trwa"))}
    if seg == ["pasek", "dziennik"]:
        from automat import strona_dziennik  # noqa: PLC0415

        return strona_dziennik.fragment_paska(w)
    if seg == ["pasek", "wyslane"]:
        from automat import wyslane_poczta  # noqa: PLC0415

        return wyslane_poczta.fragment_paska(w)
    if len(seg) == 2 and seg[0] == "ponow-triaz":
        return ponow_triaz_panel.postep(w.kon, seg[1])
    if seg == ["limit-konta"]:
        from automat import limit_konta_panel  # noqa: PLC0415

        return limit_konta_panel.fragment(w)
    if seg == ["w-pracy"]:
        from automat import dzis_w_pracy  # noqa: PLC0415

        return dzis_w_pracy.fragment(w)
    if seg == ["koszyki"]:
        from automat import strona_baza_koszyki as sbk  # noqa: PLC0415

        wnetrze, trwa = sbk.wnetrze(w)
        return {"html": wnetrze, "dalej": trwa}
    if seg == ["konta-portali"]:
        return skp.fragment_odswiezania(w)
    if seg == ["slownik-portali"]:
        from automat import slownik_portali_widok  # noqa: PLC0415

        return slownik_portali_widok.fragment_odswiezania(w)
    if seg == ["model-lokalny"]:
        from automat import model_lokalny_panel  # noqa: PLC0415

        return model_lokalny_panel.fragment_odswiezania(w)
    if seg[:1] == ["start"]:
        from automat import strona_start  # noqa: PLC0415

        return strona_start.fragment(w, seg[1:])
    if seg == ["chatgpt-codex"]:
        return scc.fragment_odswiezania(w)
    if len(seg) == 2 and seg[0] == "polaczenie":
        return ustawienia_polaczenie.fragment_odswiezania(w, seg[1])
    if len(seg) == 3 and seg[0] == "tryb" and seg[1].isdigit() and seg[2].isdigit():
        from automat import oferta_tryb_karta  # noqa: PLC0415

        return oferta_tryb_karta.fragment(w, int(seg[1]), int(seg[2]))
    if len(seg) == 3 and seg[0] == "postep" and seg[1].isdigit() and seg[2].isdigit():
        return oferta_stan_zywy.fragment_postepu(w, int(seg[1]), int(seg[2]))
    return None
