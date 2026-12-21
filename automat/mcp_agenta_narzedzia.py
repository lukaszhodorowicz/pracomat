"""Wykonanie 12 polskich narzędzi MCP dla zewnętrznego agenta cv-match.

Każde wywołanie narzędzia przekłada się na dokładnie jedno żądanie HTTP do API agenta (`KlientAPI`).
"""

from __future__ import annotations

import json
from typing import Any

from automat.mcp_agenta_klient import KlientAPI
from automat.mcp_agenta_schemat import definicje  # noqa: F401 — reeksport definicji

_ZOSTAW_ALIASY = {
    "zostaw_wlascicielowi",
    "zostaw-wlascicielowi",
    "zostaw wlascicielowi",
    "zostaw właścicielowi",
}
_AKCJE_KANALU = ("pisz_mimo_to", "pisz_z_linkiem", "zapisz_link_wysylki")
_OPERACJE_BAZY = ("dodaj", "zastap", "usun")


def _int_pole(arg: dict[str, Any], nazwa: str) -> int:
    wart = arg.get(nazwa)
    if wart is None or isinstance(wart, bool):
        raise ValueError(f"Podaj liczbę całkowitą w polu `{nazwa}`.")
    try:
        return int(wart)
    except (TypeError, ValueError) as e:
        raise ValueError(f"Pole `{nazwa}` musi być liczbą całkowitą.") from e


def _uzasadnienie(arg: dict[str, Any]) -> str:
    uzas = " ".join(str(arg.get("uzasadnienie") or "").split())
    if not uzas:
        raise ValueError("Podaj niepuste pole `uzasadnienie` (skąd to wiesz).")
    return uzas


def _czy_zostaw(wart: Any) -> bool:
    return " ".join(str(wart or "").strip().lower().split()) in _ZOSTAW_ALIASY


def _formatuj_wynik(ok: bool, wynik: Any) -> tuple[str, bool]:
    if not ok:
        return str(wynik), True
    return json.dumps(wynik, ensure_ascii=False, indent=2), False


def _wywolaj_odpowiedz(klient: KlientAPI, arg: dict[str, Any]) -> tuple[bool, Any]:
    tab, wiersz = _int_pole(arg, "tab"), _int_pole(arg, "wiersz")
    uzas = _uzasadnienie(arg)
    rid = str(arg.get("rozstrzygniecie_id") or arg.get("id") or "").strip()
    dzialanie = str(arg.get("dzialanie") or "").strip()
    odpowiedzi = arg.get("odpowiedzi")

    zostaw = bool(arg.get("zostaw_wlascicielowi")) or _czy_zostaw(dzialanie)
    if not zostaw and isinstance(odpowiedzi, dict) and len(odpowiedzi) == 1:
        jedyny_id, jedyna_wart = next(iter(odpowiedzi.items()))
        dz_w = jedyna_wart.get("dzialanie") if isinstance(jedyna_wart, dict) else jedyna_wart
        if _czy_zostaw(dz_w):
            zostaw = True
            rid = rid or str(jedyny_id).strip()

    if zostaw:
        cialo_z: dict[str, Any] = {"uzasadnienie": uzas}
        if rid:
            cialo_z["rozstrzygniecie_id"] = rid
        return klient.wywolaj("POST", f"oferta/{tab}/{wiersz}/zostaw-wlascicielowi", cialo=cialo_z)

    if isinstance(odpowiedzi, dict) and odpowiedzi:
        mapa = odpowiedzi
    elif rid and dzialanie:
        wpis: dict[str, Any] = {"dzialanie": dzialanie}
        for klucz in ("wlasne_brzmienie", "powod", "cel", "skrot", "znacznik"):
            if klucz in arg and arg[klucz] is not None:
                wpis[klucz] = arg[klucz]
        mapa = {rid: wpis}
    else:
        raise ValueError(
            "Podaj `odpowiedzi` (albo `rozstrzygniecie_id` i `dzialanie`), albo ustaw `zostaw_wlascicielowi=true`."
        )

    sciezka = f"oferta/{tab}/{wiersz}/{'rozstrzygnij-pytania' if arg.get('nieblokujace') else 'rozstrzygnij'}"
    return klient.wywolaj("POST", sciezka, cialo={"odpowiedzi": mapa, "uzasadnienie": uzas})


def _wywolaj_zmien_baze(klient: KlientAPI, arg: dict[str, Any]) -> tuple[bool, Any]:
    operacja = str(arg.get("operacja") or "").strip().lower()
    if operacja not in _OPERACJE_BAZY:
        raise ValueError("Pole `operacja` musi być jednym z: dodaj, zastap, usun.")
    uzas = _uzasadnienie(arg)
    cialo: dict[str, Any] = {"uzasadnienie": uzas}
    for klucz in ("plik", "skrot", "tresc", "znacznik", "sekcja", "tytul", "oferta", "zrodlo", "decyzja_id"):
        if klucz in arg and arg[klucz] is not None:
            cialo[klucz] = arg[klucz]
    return klient.wywolaj("POST", f"baza/{operacja}", cialo=cialo)


def wywolaj_narzedzie(klient: KlientAPI, nazwa: str, argumenty: dict[str, Any] | None) -> tuple[str, bool]:
    """Wykonuje jedno wywołanie narzędzia MCP; zwraca `(tekst, czy_blad)` bez śladu stosu."""
    arg = argumenty if isinstance(argumenty, dict) else {}
    try:
        if nazwa == "co_czeka":
            return _formatuj_wynik(*klient.wywolaj("GET", "czeka"))

        if nazwa == "pokaz_oferte":
            tab, wiersz = _int_pole(arg, "tab"), _int_pole(arg, "wiersz")
            return _formatuj_wynik(*klient.wywolaj("GET", f"oferta/{tab}/{wiersz}"))

        if nazwa == "pokaz_rozstrzygniecia":
            ma_tab = arg.get("tab") is not None
            ma_wiersz = arg.get("wiersz") is not None
            if ma_tab != ma_wiersz:
                raise ValueError("Podaj jednocześnie `tab` i `wiersz`, albo pomiń oba pola.")
            if ma_tab:
                tab, wiersz = _int_pole(arg, "tab"), _int_pole(arg, "wiersz")
                zap = {"wszystkie": "1"} if arg.get("wszystkie") else None
                return _formatuj_wynik(*klient.wywolaj("GET", f"oferta/{tab}/{wiersz}/rozstrzygniecia", zapytanie=zap))
            return _formatuj_wynik(*klient.wywolaj("GET", "rozstrzygniecia"))

        if nazwa == "odpowiedz":
            return _formatuj_wynik(*_wywolaj_odpowiedz(klient, arg))

        if nazwa == "napisz_cv":
            tab, wiersz = _int_pole(arg, "tab"), _int_pole(arg, "wiersz")
            uzas = _uzasadnienie(arg)
            cialo: dict[str, Any] = {"uzasadnienie": uzas}
            if arg.get("tryb"):
                cialo["tryb"] = str(arg["tryb"]).strip()
            return _formatuj_wynik(*klient.wywolaj("POST", f"oferta/{tab}/{wiersz}/napisz", cialo=cialo))

        if nazwa == "odrzuc":
            tab, wiersz = _int_pole(arg, "tab"), _int_pole(arg, "wiersz")
            uzas = _uzasadnienie(arg)
            cialo = {"uzasadnienie": uzas}
            if arg.get("powod"):
                cialo["powod"] = str(arg["powod"]).strip()
            if arg.get("powod_wlasny"):
                cialo["powod_wlasny"] = str(arg["powod_wlasny"]).strip()
            return _formatuj_wynik(*klient.wywolaj("POST", f"oferta/{tab}/{wiersz}/odrzuc", cialo=cialo))

        if nazwa == "wznow":
            tab, wiersz = _int_pole(arg, "tab"), _int_pole(arg, "wiersz")
            uzas = _uzasadnienie(arg)
            tryb = str(arg.get("tryb") or "wznow").strip()
            if tryb == "wznow":
                return _formatuj_wynik(*klient.wywolaj("POST", f"oferta/{tab}/{wiersz}/wznow", cialo={"uzasadnienie": uzas}))
            if tryb == "popraw_cv":
                return _formatuj_wynik(*klient.wywolaj("POST", f"oferta/{tab}/{wiersz}/popraw-cv", cialo={"uzasadnienie": uzas}))
            if tryb in _AKCJE_KANALU:
                cialo = {"akcja": tryb, "uzasadnienie": uzas}
                if arg.get("kanal_url"):
                    cialo["kanal_url"] = str(arg["kanal_url"]).strip()
                return _formatuj_wynik(*klient.wywolaj("POST", f"oferta/{tab}/{wiersz}/kanal", cialo=cialo))
            raise ValueError(
                "Pole `tryb` musi być jednym z: wznow, pisz_mimo_to, pisz_z_linkiem, zapisz_link_wysylki, popraw_cv."
            )

        if nazwa == "pokaz_baze":
            return _formatuj_wynik(*klient.wywolaj("GET", "baza"))

        if nazwa == "slownik_portali":
            zap = {"stanowisk": str(_int_pole(arg, "stanowisk"))} if arg.get("stanowisk") is not None else None
            return _formatuj_wynik(*klient.wywolaj("GET", "slownik-portali", zapytanie=zap))

        if nazwa == "zmien_baze":
            return _formatuj_wynik(*_wywolaj_zmien_baze(klient, arg))

        if nazwa == "uruchom_cykl":
            uzas = _uzasadnienie(arg)
            return _formatuj_wynik(*klient.wywolaj("POST", "cykl", cialo={"uzasadnienie": uzas}))

        if nazwa == "stan_cyklu":
            return _formatuj_wynik(*klient.wywolaj("GET", "cykl"))

        return f"Nieznane narzędzie MCP: {nazwa}", True
    except ValueError as e:
        return f"Błąd argumentów narzędzia `{nazwa}`: {e}", True
