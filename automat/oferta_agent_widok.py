"""Widok decyzji i podpowiedzi zewnętrznego agenta na stronie oferty, w bazie faktów oraz w dzienniku decyzji."""

from __future__ import annotations

import json
from html import escape

from automat import serwer_klik, stan as st
from automat.ikony import ikona
from automat.magazyn_wspolne import czy_zrodlo_agenta_decyzji

_STANY_WYSYLKI_Z = frozenset({st.DO_WYSYLKI, st.W_WYSYLCE})
_STANY_WYSYLKI_DO = frozenset({st.W_WYSYLCE, st.PROBA, st.WYSLANA, st.WYSLANA_NIEPOTW})

_ETYKIETY_AKCJI = {
    "rozstrzygnij": "Rozstrzygnięcie pytań blokujących",
    "rozstrzygnij_pytania": "Odpowiedź na pytania o Ciebie",
    "napisz": "Napisz CV",
    "mimo": "Napisz CV mimo to",
    "aktualizuj": "Zaktualizuj CV",
    "odrzuc": "Odrzuć ofertę",
    "wznow": "Wznów pisanie",
    "pisz_mimo_to": "Pisz mimo zatrzymania",
    "pisz_z_linkiem": "Pisz z podanym linkiem",
    "zapisz_link_wysylki": "Zapisz link do wysyłki",
    "popraw_cv_fakty": "Popraw CV o nowe fakty",
    "baza_dodaj": "Dodaj fakt do bazy",
    "baza_zastap": "Zastąp wpis w bazie",
    "baza_usun": "Usuń wpis z bazy",
    "uruchom_cykl": "Uruchom cykl (pobieranie ofert i triaż)",
}


def _opis_propozycji(prop: dict) -> str:
    rodzaj = prop["rodzaj"]
    d = prop.get("dane") or {}
    if rodzaj in ("rozstrzygnij", "rozstrzygnij_pytania"):
        pola = d.get("pola") or {}
        czesci = []
        for k, v in pola.items():
            if k.startswith("odp_") and v:
                rid = k[4:]
                wlasne = str(pola.get(f"wlasne_{rid}") or pola.get(f"powod_{rid}") or "").strip()
                czesci.append(f"{rid}: {v}" + (f" ({wlasne})" if wlasne else ""))
        return "; ".join(czesci) or _ETYKIETY_AKCJI.get(rodzaj, rodzaj)
    if rodzaj == "odrzuc":
        pola = d.get("pola") or {}
        powod = pola.get("powod") or pola.get("powod_wlasny") or ""
        return f"Odrzuć ofertę ({powod})" if powod else "Odrzuć ofertę"
    if rodzaj in ("pisz_z_linkiem", "zapisz_link_wysylki"):
        url = (d.get("pola") or {}).get("kanal_url") or ""
        return f"{_ETYKIETY_AKCJI.get(rodzaj, rodzaj)}: {url}" if url else _ETYKIETY_AKCJI.get(rodzaj, rodzaj)
    if rodzaj == "baza_dodaj":
        return f"Dodaj do {d.get('plik', '')}: {d.get('tresc', '')}"
    if rodzaj == "baza_zastap":
        return f"Zastąp ({d.get('plik', '')}): {d.get('tresc', '')}"
    if rodzaj == "baza_usun":
        return f"Usuń ({d.get('plik', '')}): {d.get('stara_tresc', d.get('skrot', ''))}"
    return _ETYKIETY_AKCJI.get(rodzaj, rodzaj)


def _przyciski_propozycji(
    prop: dict, tab: int, wiersz: int, zn: str, aktywna: bool, powrot: str = "", *, etykieta_zastosuj: str = "Zastosuj propozycję"
) -> str:
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu"'
    pow_inp = f'<input type="hidden" name="powrot" value="{escape(powrot, quote=True)}">' if powrot else ""
    wsp = (
        f'<input type="hidden" name="znacznik" value="{escape(zn, quote=True)}">'
        f'<input type="hidden" name="tab" value="{int(tab)}">'
        f'<input type="hidden" name="wiersz" value="{int(wiersz)}">'
        f'<input type="hidden" name="propozycja_id" value="{prop["id"]}">'
        f"{pow_inp}"
    )
    return (
        '<div class="d-flex flex-wrap gap-2 mt-2">'
        f'<form method="post" action="klik" class="d-inline">{wsp}'
        f'<input type="hidden" name="akcja" value="{serwer_klik.AKCJA_ZASTOSUJ_PROPOZYCJE}">'
        f'<button type="submit" class="btn btn-sm btn-primary"{wyl}>{ikona("check", 16)}{escape(etykieta_zastosuj)}</button></form>'
        f'<form method="post" action="klik" class="d-inline">{wsp}'
        f'<input type="hidden" name="akcja" value="{serwer_klik.AKCJA_ODRZUC_PROPOZYCJE}">'
        f'<button type="submit" class="btn btn-sm btn-outline-secondary"{wyl}>{ikona("x", 16)}Odrzuć podpowiedź</button></form>'
        "</div>"
    )


def blok_podpowiedzi_rozstrzygniec(
    propozycje: list[dict], tab: int, wiersz: int, zn: str, aktywna: bool
) -> str:
    """Podpowiedzi agenta (tryb „tylko proponuje”) widoczne przy pytaniach na karcie „Do rozstrzygnięcia”."""
    pasujace = [p for p in propozycje if p["rodzaj"] in ("rozstrzygnij", "rozstrzygnij_pytania")]
    if not pasujace:
        return ""
    elementy = []
    for p in pasujace:
        elementy.append(
            '<div class="alert alert-info cv-agent-propozycja mb-3" role="note">'
            '<div class="d-flex flex-wrap align-items-center gap-2 mb-1">'
            f'<span class="badge bg-azure-lt">{escape(p["autor"])}</span>'
            f'<strong>Podpowiedź agenta:</strong> <span>{escape(_opis_propozycji(p))}</span>'
            "</div>"
            f'<div class="small text-secondary"><strong>Uzasadnienie:</strong> {escape(p["uzasadnienie"])}</div>'
            f'{_przyciski_propozycji(p, tab, wiersz, zn, aktywna)}'
            "</div>"
        )
    return "".join(elementy)


def karta_propozycji_oferty(
    propozycje: list[dict], tab: int, wiersz: int, zn: str, aktywna: bool, *, bez_rozstrzygniec: bool = False
) -> str:
    """Karta z podpowiedziami agenta dotyczącymi całej oferty (napisz, odrzuć, wznów, kanał)."""
    lista = [
        p for p in propozycje
        if not (bez_rozstrzygniec and p["rodzaj"] in ("rozstrzygnij", "rozstrzygnij_pytania"))
    ]
    if not lista:
        return ""
    wiersze = []
    for p in lista:
        wiersze.append(
            '<div class="border rounded p-3 mb-2 cv-agent-propozycja">'
            '<div class="d-flex flex-wrap align-items-center gap-2 mb-1">'
            f'<span class="badge bg-azure-lt">{escape(p["autor"])}</span>'
            f'<strong>{escape(_opis_propozycji(p))}</strong>'
            "</div>"
            f'<div class="small text-secondary"><strong>Uzasadnienie:</strong> {escape(p["uzasadnienie"])}</div>'
            f'{_przyciski_propozycji(p, tab, wiersz, zn, aktywna)}'
            "</div>"
        )
    return (
        '<section class="card cv-agent-prop-card mb-3" id="cv-agent-propozycje">'
        '<div class="card-header cv-card-head">'
        f'<h2 class="card-title cv-card-title">{ikona("sparkles", 20)}Podpowiedzi agenta</h2>'
        f'<span class="badge bg-azure-lt">Oczekuje: {len(lista)}</span></div>'
        f'<div class="card-body">{"".join(wiersze)}</div></section>'
    )


def karta_propozycji_bazy(propozycje: list[dict], zn: str, aktywna: bool) -> str:
    """Karta z propozycjami zmian bazy faktów od agenta (tryb „tylko proponuje”) na ekranie `/baza`."""
    if not propozycje:
        return ""
    wiersze = []
    for p in propozycje:
        wiersze.append(
            '<div class="border rounded p-3 mb-2 cv-agent-propozycja">'
            '<div class="d-flex flex-wrap align-items-center gap-2 mb-1">'
            f'<span class="badge bg-azure-lt">{escape(p["autor"])}</span>'
            f'<strong>{escape(_opis_propozycji(p))}</strong>'
            "</div>"
            f'<div class="small text-secondary"><strong>Uzasadnienie:</strong> {escape(p["uzasadnienie"])}</div>'
            f'{_przyciski_propozycji(p, 0, 0, zn, aktywna, powrot="baza")}'
            "</div>"
        )
    return (
        '<section class="card" id="cv-baza-propozycje-agenta">'
        '<div class="card-header justify-content-between gap-2">'
        f'<h2 class="card-title d-flex align-items-center gap-2">{ikona("sparkles", 20)}Propozycje zmian bazy od agenta</h2>'
        f'<span class="badge bg-azure-lt">{len(propozycje)} czeka</span></div>'
        f'<div class="card-body">{"".join(wiersze)}</div></section>'
    )


def karta_propozycji_cyklu(propozycje: list[dict], zn: str, aktywna: bool) -> str:
    """Karta z propozycjami uruchomienia cyklu od agenta (tryb „tylko proponuje”) na ekranie Dziś."""
    if not propozycje:
        return ""
    wiersze = []
    for p in propozycje:
        ponowienie = p["rodzaj"] == "ponow_triaz"
        etykieta = "Oceń ponownie" if ponowienie else "Uruchom cykl"
        oferty = ", ".join(f'{o["tab"]}/{o["wiersz"]}' for o in p["dane"].get("oferty", []))
        opis = f"Oceń ponownie oferty {oferty}" if ponowienie else _opis_propozycji(p)
        wiersze.append(
            '<div class="border rounded p-3 mb-2 cv-agent-propozycja">'
            '<div class="d-flex flex-wrap align-items-center gap-2 mb-1">'
            f'<span class="badge bg-azure-lt">{escape(p["autor"])}</span>'
            f'<strong>{escape(opis)}</strong>'
            "</div>"
            f'<div class="small text-secondary"><strong>Uzasadnienie:</strong> {escape(p["uzasadnienie"])}</div>'
            f'{_przyciski_propozycji(p, 0, 0, zn, aktywna, powrot="dzis", etykieta_zastosuj=etykieta)}'
            "</div>"
        )
    return (
        '<section class="card mb-3" id="cv-dzis-propozycje-cyklu">'
        '<div class="card-header justify-content-between gap-2">'
        f'<h2 class="card-title d-flex align-items-center gap-2">{ikona("sparkles", 20)}{"Propozycje uruchomienia oceny od agenta" if any(p["rodzaj"] == "ponow_triaz" for p in propozycje) else "Propozycja uruchomienia cyklu od agenta"}</h2>'
        f'<span class="badge bg-azure-lt">{len(propozycje)} czeka</span></div>'
        f'<div class="card-body">{"".join(wiersze)}</div></section>'
    )


def _opis_wpisu_decyzji(w: dict) -> tuple[str, str]:
    """(krótki opis czynności, uzasadnienie) z wiersza tabeli `decyzje`."""
    akcja = str(w.get("akcja") or "")
    powod = str(w.get("powod") or "")
    uzas = str(w.get("uzasadnienie") or "").strip()
    if akcja == "rozstrzygniecie":
        try:
            d = json.loads(powod)
        except (TypeError, ValueError):
            d = {}
        if isinstance(d, dict):
            if not uzas and d.get("uzasadnienie"):
                uzas = str(d["uzasadnienie"])
            opis = f"Rozstrzygnięcie {d.get('id', '')}: {d.get('dzialanie', '')}"
            if d.get("sporna_rzecz"):
                opis += f" — {d['sporna_rzecz']}"
            return opis, uzas
    if akcja == "przejscie":
        opis = f"{w.get('z_stanu', '')} → {w.get('do_stanu', '')}"
        if powod:
            opis += f" ({powod})"
        return opis, uzas
    if akcja == "uruchom_cykl":
        return (f"Uruchomiono cykl ({powod})" if powod else "Uruchomiono cykl"), uzas
    return f"{akcja}: {powod}".strip(": "), uzas


def _czy_wpis_agenta_decyzji(w: dict) -> bool:
    if not czy_zrodlo_agenta_decyzji(w.get("zrodlo", "")):
        return False
    if w.get("akcja") == "przejscie" and (
        w.get("z_stanu") in _STANY_WYSYLKI_Z or w.get("do_stanu") in _STANY_WYSYLKI_DO
    ):
        return False
    return True


def karta_decyzji_oferty(decyzje: list[dict]) -> str:
    """Karta „Decyzje agenta” na stronie oferty: pokazuje `agent:<nazwa>` i uzasadnienie każdej decyzji agenta."""
    agentowe = [w for w in decyzje if _czy_wpis_agenta_decyzji(w)]
    if not agentowe:
        return ""
    wiersze = []
    for w in agentowe[:30]:
        opis, uzas = _opis_wpisu_decyzji(w)
        kiedy = str(w.get("czas") or "")[:16].replace("T", " ")
        uzas_html = (
            f'<div class="small text-secondary mt-1"><strong>Uzasadnienie:</strong> {escape(uzas)}</div>'
            if uzas
            else ""
        )
        wiersze.append(
            '<li class="list-group-item">'
            '<div class="d-flex flex-wrap align-items-center justify-content-between gap-2">'
            f'<span class="badge bg-azure-lt">{escape(str(w["zrodlo"]))}</span>'
            f'<span class="text-secondary small">{escape(kiedy)}</span>'
            "</div>"
            f'<div class="mt-1">{escape(opis)}</div>'
            f"{uzas_html}</li>"
        )
    return (
        '<section class="card" id="cv-decyzje-agenta">'
        '<div class="card-header cv-card-head">'
        f'<h2 class="card-title cv-card-title">{ikona("list-check", 20)}Decyzje agenta</h2>'
        f'<span class="badge bg-azure-lt">{len(agentowe)}</span></div>'
        f'<ul class="list-group list-group-flush">{"".join(wiersze)}</ul></section>'
    )
