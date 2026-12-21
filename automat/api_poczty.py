"""Endpointy API wysyłki dotyczące sprawdzania poczty i odpowiedzi firm (`/<token>/api/poczta/*`, `api/odpowiedz`)."""

from __future__ import annotations

from automat import stan as st
from automat import stan_odpowiedzi as so
from automat import stan_poczty as sp
from automat.stan_wysylki import Konflikt, Wysylki

DOZWOLONE_ODPOWIEDZI = ("rozmowa", "odmowa", "zamkniete")


def wyslane_do_sprawdzenia(s: st.Stan) -> list[dict]:
    """Wysłane zgłoszenia (WYSLANA / WYSLANA_NIEPOTW) z bieżącym stanem odpowiedzi i danymi firmy do skanu poczty."""
    wysylki = Wysylki(s)
    odpowiedzi = so.Odpowiedzi(s).wszystkie()
    wynik: list[dict] = []
    for stan_apki in (st.WYSLANA, st.WYSLANA_NIEPOTW):
        for a in s.aplikacje(stan_apki):
            z = wysylki.ostatnie(a["tab"], a["wiersz"]) or {}
            wpis = odpowiedzi.get((a["tab"], a["wiersz"])) or {}
            wyslano = str(z.get("kliknieto") or z.get("zakonczono") or a.get("zmieniono") or "")
            wynik.append(
                {
                    "tab": int(a["tab"]),
                    "wiersz": int(a["wiersz"]),
                    "firma": str(a.get("firma") or ""),
                    "tytul": str(a.get("tytul") or ""),
                    "system": str(z.get("system") or ""),
                    "wyslano": wyslano,
                    "stan_odpowiedzi": str(wpis.get("stan") or "czeka"),
                    "zrodlo_odpowiedzi": str(wpis.get("zrodlo") or ""),
                }
            )
    return wynik


def obsluz_get(s: st.Stan, sciezka: str, do_potwierdzenia_fn) -> tuple[int, dict] | None:
    """Obsługuje GET `poczta/do-sprawdzenia`; dla innych ścieżek zwraca None."""
    if sciezka != "poczta/do-sprawdzenia":
        return None
    return 200, {
        "do_potwierdzenia": do_potwierdzenia_fn(s, dni=30),
        "wyslane": wyslane_do_sprawdzenia(s),
    }


def obsluz_post(s: st.Stan, sciezka: str, d: dict) -> tuple[int, dict] | None:
    """Obsługuje POST `poczta/pobierz`, `poczta/wynik` i `odpowiedz`; dla innych ścieżek zwraca None."""
    if sciezka == "poczta/pobierz":
        kto = str(d.get("kto") or "mac")[:40]
        ustawione = bool(d.get("ustawione", False))
        komunikat = str(d.get("komunikat") or "")
        zlecenie = sp.SprawdzaniePoczty(s).zglos_gotowosc_i_pobierz(kto, ustawione, komunikat)
        return 200, {"zlecenie": zlecenie}

    if sciezka == "poczta/wynik":
        id_raw = d.get("id")
        id_ = int(id_raw) if id_raw is not None else None
        wynik = str(d["wynik"])
        wpis = sp.SprawdzaniePoczty(s).zakoncz(
            id_,
            wynik,
            sprawdzono_o=str(d.get("sprawdzono_o") or ""),
            komunikat=str(d.get("komunikat") or ""),
            potwierdzenia=int(d.get("potwierdzenia") or 0),
            odpowiedzi=int(d.get("odpowiedzi") or 0),
            kto=str(d.get("kto") or "mac")[:40],
        )
        return 200, {"ok": True, "wpis": wpis}

    if sciezka == "odpowiedz":
        tab, wiersz = int(d["tab"]), int(d["wiersz"])
        stan_odp = str(d["stan"]).strip()
        if stan_odp not in DOZWOLONE_ODPOWIEDZI:
            raise ValueError(f"niedozwolony stan odpowiedzi z poczty: {stan_odp}")
        a = s.aplikacja(tab, wiersz)
        if not a or a["stan"] not in (st.WYSLANA, st.WYSLANA_NIEPOTW):
            raise Konflikt(f"{tab}/{wiersz}: odpowiedź można zapisać tylko dla wysłanego zgłoszenia")
        data = str(d.get("data") or "").strip() or None
        zapisano = so.Odpowiedzi(s).ustaw(tab, wiersz, stan_odp, so.ZRODLO_POCZTA, data=data)
        return 200, {"ok": True, "zapisano": zapisano}

    return None
