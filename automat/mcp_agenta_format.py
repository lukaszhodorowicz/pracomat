"""Formatowanie powiadomień `notifications/claude/channel` i parser ramek SSE.

Zamienia pozycje z `GET /czeka` oraz zdarzenia ze strumienia `GET /zdarzenia` na krótkie,
czytelne komunikaty po polsku (oferta, rodzaj, co czeka, jakim narzędziem to obsłużyć)
wraz z metadanymi ASCII dla kanału Claude Code.
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Iterator


def _skroc(tekst: str, limit: int = 160) -> str:
    czysty = " ".join(str(tekst or "").split())
    return czysty if len(czysty) <= limit else czysty[: limit - 1].rstrip() + "…"


def _etykieta_oferty(d: dict[str, Any]) -> str:
    oferta = str(d.get("oferta") or "").strip()
    if not oferta and d.get("tab") is not None and d.get("wiersz") is not None:
        oferta = f"{d['tab']}/{d['wiersz']}"
    firma = str(d.get("firma") or "").strip()
    tytul = str(d.get("tytul") or "").strip()
    opis = " — ".join(x for x in (firma, tytul) if x)
    if oferta and opis:
        return f"Oferta {oferta} ({_skroc(opis, 80)})"
    if oferta:
        return f"Oferta {oferta}"
    return "Oferta"


def _meta_podstawowe(zrodlo: str, rodzaj: str, d: dict[str, Any], narzedzie: str) -> dict[str, str]:
    meta: dict[str, str] = {"zrodlo": zrodlo, "rodzaj": rodzaj, "narzedzie": narzedzie}
    oferta = str(d.get("oferta") or "").strip()
    if not oferta and d.get("tab") is not None and d.get("wiersz") is not None:
        oferta = f"{d['tab']}/{d['wiersz']}"
    if oferta:
        meta["oferta"] = oferta
    if d.get("tab") is not None:
        meta["tab"] = str(d["tab"])
    if d.get("wiersz") is not None:
        meta["wiersz"] = str(d["wiersz"])
    if d.get("rozstrzygniecie_id"):
        meta["rozstrzygniecie_id"] = str(d["rozstrzygniecie_id"])
    return meta


def _incydent(rodzaj: str, dane: dict[str, Any]) -> tuple[str, str]:
    etykieta = "oferta utknęła" if rodzaj == "oferta_utknela" else "błąd kroku"
    krok = _skroc(dane.get("krok") or "", 40)
    powod = _skroc(dane.get("przyczyna") or dane.get("powod") or "", 100)
    narz = "pokaz_oferte, przy zatrzymanej ofercie wznow albo odrzuc"
    return f"{etykieta} ({krok}, {powod})", narz


def formatuj_pozycje_czeka(poz: dict[str, Any]) -> dict[str, Any]:
    """Buduje parametry `notifications/claude/channel` dla jednej pozycji z `GET /czeka`."""
    rodzaj = str(poz.get("rodzaj") or "nieznany")
    et = _etykieta_oferty(poz)

    if rodzaj == "rozstrzygniecie":
        wstrz = bool(poz.get("wstrzymuje", True))
        roz = poz.get("rozstrzygniecie") if isinstance(poz.get("rozstrzygniecie"), dict) else {}
        rid = str(poz.get("rozstrzygniecie_id") or roz.get("id") or "")
        pyt = _skroc(str(roz.get("pytanie") or roz.get("tytul") or roz.get("opis") or roz.get("rodzaj") or ""), 120)
        co = f"rozstrzygnięcie {'blokujące' if wstrz else 'nieblokujące'} {rid}".strip()
        if pyt:
            co = f"{co}: {pyt}"
        narz = "pokaz_rozstrzygniecia, odpowiedz" if wstrz else "pokaz_rozstrzygniecia, odpowiedz (nieblokujace=true)"
    elif rodzaj in ("oferta_utknela", "krok_blad"):
        co, narz = _incydent(rodzaj, poz)
    elif rodzaj == "oferta_zatrzymana":
        powod = _skroc(str(poz.get("powod") or "zatrzymana"), 120)
        co = f"oferta zatrzymana ({powod})"
        narz = "pokaz_oferte, potem wznow albo odrzuc"
    elif rodzaj == "oferta_czeka":
        powod = _skroc(str(poz.get("powod") or "czeka na odpowiedzi"), 120)
        co = f"oferta czeka na odpowiedzi ({powod})"
        narz = "pokaz_oferte, pokaz_rozstrzygniecia, potem odpowiedz"
    elif rodzaj == "oferta_do_wyboru":
        ocena = str(poz.get("ocena") or "").strip()
        co = f"nowa oferta do wyboru (ocena: {ocena})" if ocena else "nowa oferta do wyboru"
        narz = "pokaz_oferte, potem napisz_cv albo odrzuc"
    else:
        co = _skroc(str(poz.get("powod") or "czeka na decyzję"), 120)
        narz = "co_czeka, pokaz_oferte"

    if poz.get("propozycja_czeka"):
        co = f"{co} [propozycja już czeka w panelu]"

    tresc = f"{et} | rodzaj: {rodzaj} | czeka: {co} | narzędzie: {narz}"
    meta = _meta_podstawowe("czeka", rodzaj, poz, narz)
    if poz.get("id"):
        meta["pozycja_id"] = str(poz["id"])
    return {"content": tresc, "meta": meta}


def formatuj_zdarzenie_sse(zdarzenie: dict[str, Any]) -> dict[str, Any]:
    """Buduje parametry `notifications/claude/channel` dla zdarzenia ze strumienia `GET /zdarzenia`."""
    rodzaj = str(zdarzenie.get("rodzaj") or "zdarzenie")
    if rodzaj == "cykl_koniec":
        bieg = str(zdarzenie.get("bieg_id") or zdarzenie.get("cykl") or "").strip()
        kod = zdarzenie.get("kod")
        nowe = zdarzenie.get("nowe_oferty")
        kto = str(zdarzenie.get("kto") or "").strip()
        et = f"Cykl {bieg}" if bieg else "Cykl"
        detale = [f"kod: {kod}" if kod is not None else "kod: ?"]
        if nowe is not None:
            detale.append(f"nowych ofert: {nowe}")
        if kto:
            detale.append(f"uruchomił: {kto}")
        co = f"cykl zakończył się ({', '.join(detale)})"
        narz = "stan_cyklu, co_czeka"
        tresc = f"{et} | rodzaj: cykl_koniec | wynik: {co} | narzędzie: {narz}"
        meta = _meta_podstawowe("zdarzenia", rodzaj, zdarzenie, narz)
        if bieg:
            meta["bieg_id"] = bieg
        if kod is not None:
            meta["kod"] = str(kod)
        if nowe is not None:
            meta["nowe_oferty"] = str(nowe)
        if kto:
            meta["kto"] = kto
        if zdarzenie.get("id") is not None:
            meta["zdarzenie_id"] = str(zdarzenie["id"])
        return {"content": tresc, "meta": meta}

    et = _etykieta_oferty(zdarzenie)
    ids = zdarzenie.get("rozstrzygniecia_ids") or []
    ids_txt = ", ".join(str(x) for x in ids if x)
    powod = _skroc(str(zdarzenie.get("powod") or ""), 120)

    if rodzaj == "oferta_decyzja":
        det = f"pytania: {ids_txt}" if ids_txt else (powod or "pisanie wymaga decyzji")
        co = f"pisanie stanęło na decyzji ({det})"
        narz = "pokaz_rozstrzygniecia, potem odpowiedz"
    elif rodzaj == "nowe_rozstrzygniecie":
        det = f"pytania: {ids_txt}" if ids_txt else "nowe pytanie z oceny"
        co = f"nowe nieblokujące pytanie ({det})"
        narz = "pokaz_rozstrzygniecia, potem odpowiedz (nieblokujace=true)"
    elif rodzaj in ("oferta_utknela", "krok_blad"):
        co, narz = _incydent(rodzaj, zdarzenie)
    elif rodzaj == "postep_oferty":
        etap = zdarzenie.get("podkrok") or zdarzenie.get("krok") or "krok"
        stan = zdarzenie.get("stan") or ""
        co = f"{etap} · {stan}"
        narz = "pokaz_oferte"
    elif rodzaj == "oferta_zatrzymana":
        co = f"oferta zatrzymana ({powod or 'wymaga decyzji'})"
        narz = "pokaz_oferte, potem wznow albo odrzuc"
    elif rodzaj == "oferta_czeka":
        co = f"oferta czeka na odpowiedzi ({powod or 'otwarte pytania'})"
        narz = "pokaz_oferte, pokaz_rozstrzygniecia, potem odpowiedz"
    elif rodzaj == "cv_gotowe":
        co = "CV i dokumenty są gotowe do przeglądu"
        narz = "pokaz_oferte"
    elif rodzaj == "oferta_do_wyboru":
        co = "nowa oferta do wyboru"
        narz = "pokaz_oferte, potem napisz_cv albo odrzuc"
    else:
        co = powod or "nowe zdarzenie z panelu"
        narz = "co_czeka, pokaz_oferte"

    tresc = f"{et} | rodzaj: {rodzaj} | czeka: {co} | narzędzie: {narz}"
    meta = _meta_podstawowe("zdarzenia", rodzaj, zdarzenie, narz)
    if zdarzenie.get("id") is not None:
        meta["zdarzenie_id"] = str(zdarzenie["id"])
    return {"content": tresc, "meta": meta}


def parsuj_strumien_sse(linie: Iterable[bytes | str]) -> Iterator[tuple[int | None, str, dict[str, Any]]]:
    """Parsuje ramki SSE i zwraca `(event_id, event_type, dane_dict)`, pomijając komentarze (`: ping`)."""
    ev_id: int | None = None
    ev_typ = "message"
    ev_dane: list[str] = []

    def _emituj() -> tuple[int | None, str, dict[str, Any]] | None:
        nonlocal ev_id, ev_typ, ev_dane
        if not ev_dane:
            ev_id, ev_typ = None, "message"
            return None
        surowe = "\n".join(ev_dane)
        biez_id, biez_typ = ev_id, ev_typ
        ev_id, ev_typ, ev_dane = None, "message", []
        try:
            dane = json.loads(surowe)
        except ValueError:
            return None
        if not isinstance(dane, dict):
            return None
        if biez_id is None and isinstance(dane.get("id"), int):
            biez_id = int(dane["id"])
        return biez_id, biez_typ, dane

    for surowa in linie:
        tekst = surowa.decode("utf-8", "replace") if isinstance(surowa, (bytes, bytearray)) else str(surowa)
        linia = tekst.rstrip("\r\n")
        if not linia:
            ramka = _emituj()
            if ramka is not None:
                yield ramka
            continue
        if linia.startswith(":"):
            continue
        pole, sep, wart = linia.partition(":")
        if not sep:
            continue
        if wart.startswith(" "):
            wart = wart[1:]
        if pole == "id":
            try:
                ev_id = int(wart.strip())
            except ValueError:
                ev_id = None
        elif pole == "event":
            ev_typ = wart.strip() or "message"
        elif pole == "data":
            ev_dane.append(wart)

    ramka = _emituj()
    if ramka is not None:
        yield ramka
