"""Odpowiedzi HTTP API wysyłki i rozmowy o ofercie."""

from __future__ import annotations

import hmac
import json
import logging
from urllib.parse import parse_qs

from automat import agent_katalogu, agent_oferty, agent_tokeny, agent_zdarzenia, api_agenta, api_wysylki as aw, strona


def wysylka(handler, kon, magazyn, metoda: str, seg: list, cialo: bytes) -> None:
    """API wysyłki dla agenta na Macu (JSON); token API w nagłówku Authorization."""
    s = handler._stan()
    try:
        kod, dane = aw.obsluz_api(kon, magazyn, s, metoda, "/".join(seg[1:]), handler.headers, cialo)
    except Exception as e:  # noqa: BLE001  # każde żądanie dostaje odpowiedź
        kod, dane = 500, {"blad": f"błąd serwera: {type(e).__name__}"}
    finally:
        s.zamknij()
    handler._odpowiedz(kod, json.dumps(dane, ensure_ascii=False), "application/json; charset=utf-8")


def agent_api(
    handler, kon, magazyn, metoda: str, seg: list, cialo: bytes, zapytanie: dict, tylko_odczyt: bool = False
) -> None:
    """API zewnętrznego agenta pod `/<token>/api/agent/…` (JSON oraz SSE na `GET zdarzenia`)."""
    sciezka = "/".join(seg[2:])
    if metoda == "GET" and sciezka == "zdarzenia":
        s = handler._stan()
        try:
            tok = agent_tokeny.sprawdz_token(s, handler.headers)
        finally:
            s.zamknij()
        if tok is None:
            return handler._odpowiedz(
                403, json.dumps({"blad": "brak lub nieaktywny token agenta"}, ensure_ascii=False), "application/json; charset=utf-8"
            )
        if not agent_tokeny.ma_zakres(tok, "odczyt"):
            return handler._odpowiedz(
                403, json.dumps({"blad": "brak zakresu: odczyt"}, ensure_ascii=False), "application/json; charset=utf-8"
            )
        raw_last = (handler.headers.get("Last-Event-ID") or (zapytanie.get("last_event_id") or [""])[0] or "").strip()
        try:
            last_id = int(raw_last) if raw_last else None
        except ValueError:
            last_id = None
        stop_ev = getattr(handler.server, "_stop_sse", None)
        agent_zdarzenia.strumien_sse(
            handler,
            handler._stan,
            stop_ev,
            last_event_id=last_id,
            token_id=tok["id"],
            sciezka_db=kon["sciezki.stan_db"],
        )
        return

    s = handler._stan()
    try:
        kod, dane = api_agenta.obsluz_api(
            kon,
            magazyn,
            s,
            metoda,
            sciezka,
            handler.headers,
            cialo,
            zapytanie=zapytanie,
            tylko_odczyt=tylko_odczyt,
        )
    except Exception as e:  # noqa: BLE001  # każde żądanie dostaje odpowiedź
        logging.exception("Błąd API agenta %s %s", metoda, sciezka)
        kod, dane = 500, {"blad": f"błąd serwera: {type(e).__name__}"}
    finally:
        s.zamknij()
    handler._odpowiedz(kod, json.dumps(dane, ensure_ascii=False), "application/json; charset=utf-8")


def rozmowa_o_ofercie(handler, kon, token: str, cialo: bytes, tylko_odczyt: bool, *, katalog=False) -> None:
    """POST rozmowy o ofercie ze znacznikiem formularza."""
    pola = {k: v[0] for k, v in parse_qs(cialo.decode("utf-8", "replace")).items()}
    if tylko_odczyt or not hmac.compare_digest(
        pola.get("znacznik", "").encode(), strona.znacznik(token).encode()
    ):
        return handler._odpowiedz(403, "Rozmowa jest niedostępna.")
    if katalog:
        return _rozmowa_katalogu(handler, kon, pola)
    try:
        tab, wiersz = int(pola.get("tab", "")), int(pola.get("wiersz", ""))
    except ValueError:
        return handler._odpowiedz(400, "Nieprawidłowy numer oferty.")
    if tab not in kon.tabele:
        return handler._odpowiedz(400, "Nieprawidłowy numer tabeli.")
    s = handler._stan()
    try:
        kod, tresc = agent_oferty.obsluz(
            kon, s, tab, wiersz, pola.get("akcja", ""), pola.get("pytanie", "").strip()
        )
    except Exception:
        logging.exception("Błąd panelu rozmowy o ofercie %s/%s", tab, wiersz)
        kod, tresc = 500, "Nie udało się obsłużyć rozmowy."
    finally:
        s.zamknij()
    if kod == 200:
        return handler._odp_fragment(kod, tresc)
    return handler._odpowiedz(kod, tresc)


def _rozmowa_katalogu(handler, kon, pola):
    oferta_kontekst = None
    if pola.get("tab") and pola.get("wiersz"):
        try:
            tab, wiersz_nr = int(pola["tab"]), int(pola["wiersz"])
            if tab in kon.tabele:
                oferta_kontekst = (tab, wiersz_nr)
        except ValueError:
            pass
    s = handler._stan()
    try:
        kod, tresc = agent_katalogu.obsluz(
            handler._widok(s),
            pola.get("akcja", ""),
            pola.get("pytanie", "").strip(),
            oferta_kontekst=oferta_kontekst,
        )
    except Exception:
        logging.exception("Błąd panelu rozmowy o katalogu")
        kod, tresc = 500, "Nie udało się obsłużyć rozmowy."
    finally:
        s.zamknij()
    if kod == 200:
        return handler._odp_fragment(kod, tresc)
    return handler._odpowiedz(kod, tresc)
