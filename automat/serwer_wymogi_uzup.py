"""Obsługa żądań HTTP `/<token>/oferta-wymog` i danych wiersza dla panelu „+ Uzupełnij” na ekranie oferty."""

from __future__ import annotations

import hmac
import json
import logging
import re
from pathlib import Path
from urllib.parse import parse_qs

from automat import (
    dane as dane_mod,
    oferta_czesci as oc,
    oferta_naglowek as onag,
    oferta_naglowek_wymogi as onw,
    oferta_rozstrzygniecia as oroz,
    oferta_wybor_linku as owl,
    oferta_wymogi as ow,
    oferta_wymogi_uzup as owu,
    oferty_magazyn as om,
    oferty_sekcje as os_,
    postep_pisania,
    stan as st,
    stan_oferty_opis as opis_stanu,
    stan_wysylki as sv,
    strona,
)
from automat.dopasowanie_wymogow import BRAK, CZESCIOWE, znak

TRASA = "oferta-wymog"
MAKS_PODPOWIEDZI = 3
_RX_ADNOTACJA = re.compile(r"\s*_\(potw\.[^)]*\)_\.?")


def sformatuj_podpowiedz(p: dict, mapa_koszykow: dict[str, str] | None = None) -> dict:
    """Zamienia wpis `podpowiedzi` z `dopasowanie` na strukturę `{klucz, tytul, opis, koszyk}` dla panelu."""
    tekst = _RX_ADNOTACJA.sub("", str(p.get("tekst") or ""))
    tekst = " ".join(tekst.replace("**", "").split())
    koszyk = owu.nazwa_koszyka(str(p.get("koszyk") or ""), mapa_koszykow)
    tytul, opis = tekst, ""
    if tekst.startswith("[") and "]" in tekst:
        sekcja, reszta = tekst[1:].split("]", 1)
        reszta = reszta.strip()
        if " — " in reszta:
            tytul, opis = [c.strip() for c in reszta.split(" — ", 1)]
        elif reszta:
            tytul, opis = sekcja.strip(), reszta
    elif " — " in tekst:
        tytul, opis = [c.strip() for c in tekst.split(" — ", 1)]
    return {
        "klucz": str(p.get("klucz") or ""),
        "tytul": tytul,
        "opis": opis,
        "koszyk": koszyk,
    }


def dane_wiersza(
    nr: int, z: str | None, koszyk: str, podpowiedzi: list[dict], *, mapa_koszykow: dict[str, str] | None = None
) -> dict:
    """Dane jednego wiersza wymogu przekazywane do skryptu panelu (maks. 3 podpowiedzi)."""
    k_nazwa = owu.nazwa_koszyka(koszyk, mapa_koszykow)
    podp = [
        sformatuj_podpowiedz(p, mapa_koszykow)
        for p in (podpowiedzi or [])
        if isinstance(p, dict) and str(p.get("klucz") or "").strip() and str(p.get("tekst") or "").strip()
    ][:MAKS_PODPOWIEDZI]
    return {
        "nr": int(nr),
        "znak": znak(z) or "",
        "koszyk": k_nazwa,
        "podpowiedzi": podp,
    }


def czy_mozna_uzupelnic(z: str | None, ocenione: bool, wyslana: bool) -> bool:
    """Czy wiersz kwalifikuje się do przycisku „+ Uzupełnij” (bez uwzględniania wykluczeń bazy)."""
    return bool(ocenione) and not wyslana and znak(z) in (CZESCIOWE, BRAK)


def _fragmenty_po_ocenie(w, kon, s: st.Stan, tab: int, wiersz: int) -> dict:
    """Świeże fragmenty nagłówka, paska kroków i rozstrzygnięć składane tym samym kodem co pełna strona."""
    a = postep_pisania.stan_do_panelu(s, s.aplikacja(tab, wiersz))
    m = om.oferta(kon, tab, wiersz) or {}
    o = {**m, **(os_.z_aplikacji(w, a) if a else {}), "tab": tab, "id": wiersz}
    if m.get("ocena"):
        o["ocena"] = m["ocena"]
    if m.get("dopasowanie"):
        o["dopasowanie"] = m["dopasowanie"]
    kat = w.teczki_ofert.get((tab, wiersz))
    z = sv.Wysylki(s).ostatnie(tab, wiersz) if a else None
    kroki = s.kroki_oferty(tab, wiersz) if a else []
    zlecone = onw.czy_zlecone(w, o, a)
    nag_wym = onw.stan_naglowka(o, a, zlecone=zlecone)
    kafelek = onw.karta_oceny_mini(nag_wym) if nag_wym else onag._karta_oceny_mini(o, kon, kat)
    w_toku = postep_pisania.w_toku(s, a)
    zakonczona = bool(a and a["stan"] in (st.WYSLANA, st.WYSLANA_NIEPOTW, st.ODRZUCONA)) or bool(om.zajeta(o))
    opis_st = (
        opis_stanu.opisz(
            a["stan"], str(a.get("powod") or ""), kroki, kat,
            o=o, z=z, dzis=w.dzis_warszawa, zmieniono=str(a.get("zmieniono") or ""),
        )
        if a and a["stan"] not in (st.NOWA, st.POMINIETA)
        else None
    )
    wybor_linku = None if (w_toku or zakonczona) else owl.stan_wyboru(kat, a, opis_st, kat)
    dane_kat = dane_mod.katalog(kon["sciezki"], kon["sciezki.repo"]) if kon.dane.get("sciezki") else None
    v = ow.stan_karty(o, a, zlecone, dane=dane_kat)
    roz_karta = oroz.karta_rozstrzygniec(
        kat, tab, wiersz, w.zn, w.aktywna,
        powod=str((a or {}).get("powod") or ""), powody=w.powody, stan_oferty=a["stan"] if a else "",
    )
    return {
        "karta_oceny_html": kafelek,
        "pasek_krokow_html": oc.wnetrze_paska_krokow(w, a, o, kat, z, zlecone=zlecone, wybor_linku=wybor_linku),
        "podsumowanie_wymogow": ow._podsumowanie(v) if v else "",
        "procent_tekst": ow._procent(v.procent) if v else "Brak",
        "roz_karta_html": roz_karta,
    }


def _int_pole(pola: dict, nazwa: str) -> int:
    try:
        return int((pola.get(nazwa) or [""])[0])
    except ValueError as e:
        raise owu.Odmowa(400, f"Nieprawidłowy parametr: {nazwa}.") from e


def _pierwsze(pola: dict, nazwa: str) -> str:
    return str((pola.get(nazwa) or [""])[0])


def obsluz_post(handler, kon, magazyn, token: str, cialo: bytes, tylko_odczyt: bool) -> None:
    """Obsługuje POST `/<token>/oferta-wymog` (podglad, ocen, niemam, cofnij); zwraca JSON."""
    pola = parse_qs(cialo.decode("utf-8", "replace"), keep_blank_values=True)
    znacznik = _pierwsze(pola, "znacznik")
    if tylko_odczyt or not hmac.compare_digest(znacznik.encode(), strona.znacznik(token).encode()):
        return handler._odpowiedz(
            403, json.dumps({"blad": "Uzupełnianie wymogów jest niedostępne."}, ensure_ascii=False), "application/json; charset=utf-8"
        )

    akcja = _pierwsze(pola, "akcja").strip()
    s = handler._stan()
    try:
        if akcja == "cofnij":
            wynik = owu.cofnij_nie_mam(kon, _pierwsze(pola, "zmiana_id"))
            kod = 200
        elif akcja in ("podglad", "ocen", "niemam"):
            tab = _int_pole(pola, "tab")
            wiersz = _int_pole(pola, "wiersz")
            nr = _int_pole(pola, "nr")
            if tab not in kon.tabele:
                raise owu.Odmowa(400, "Nieprawidłowy numer tabeli.")
            if akcja == "podglad":
                wynik = owu.podglad_zdania(kon, s, tab, wiersz, nr, _pierwsze(pola, "tekst"), magazyn=magazyn)
            elif akcja == "niemam":
                wynik = owu.zapisz_nie_mam(kon, s, tab, wiersz, nr, magazyn=magazyn)
            else:
                klucze = [k for k in pola.get("klucz", []) if str(k).strip()]
                wynik = owu.zapisz_i_ocen(
                    kon, s, tab, wiersz, nr,
                    klucze_zdan=klucze,
                    tresc=_pierwsze(pola, "tresc"),
                    proba_id=_pierwsze(pola, "proba_id").strip(),
                    magazyn=magazyn,
                )
                wynik.update(_fragmenty_po_ocenie(handler._widok(s), kon, s, tab, wiersz))
            kod = 200
        else:
            kod, wynik = 400, {"blad": "Nieznana akcja uzupełniania wymogu."}
    except owu.Odmowa as e:
        kod, wynik = e.kod, {"blad": e.tresc}
    except Exception:  # noqa: BLE001 — każde żądanie HTTP dostaje JSON z błędem
        logging.exception("Błąd uzupełniania wymogu (%s)", akcja)
        kod, wynik = 500, {"blad": "Nie udało się obsłużyć uzupełniania wymogu."}
    finally:
        s.zamknij()
    handler._odpowiedz(kod, json.dumps(wynik, ensure_ascii=False), "application/json; charset=utf-8")
