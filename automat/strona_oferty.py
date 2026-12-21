"""Listy ofert panelu: czekają na decyzję, nowe do oceny, w przygotowaniu, w wysyłce, wysłane, nie pasowały.

Te same oferty i te same przyciski co na dawnej stronie przeglądu (`strona.py`, `strona_teczki.py`); zmienia się
układ i sposób opisania stanów. Ekran `/wyslane` pokazuje osobną listę zgłoszeń ze stanem odpowiedzi.
"""

from __future__ import annotations

from html import escape

from automat import stan as st
from automat import stan_oferty_opis as opis_stanu
from automat import strona_dubel as sd
from automat import strona_karty as k
from automat import strona_szablon as sz
from automat import strona_wysylki as sw
from automat.strona_slowa import link_ogloszenia
from automat.strona_teczki import akcje_oferty
from automat.strona_widok import (
    STANY_CZEKA,
    STANY_W_PRACY,
    STANY_W_WYSYLCE,
    STANY_WYSLANE,
    Widok,
)


def wynik_biegu(w: Widok) -> dict:
    bieg = w.s.ostatni_bieg()
    return (
        bieg["wynik"]
        if bieg
        else {
            "kolejka": [],
            "pominiete": [],
            "do_potwierdzenia": [],
            "data": "",
            "liczby": {},
        }
    )


def _wolna(o: dict, stany: dict) -> bool:
    return stany.get((o["tab"], o["id"]), st.NOWA) in (st.NOWA, st.POMINIETA)


def kolejka_wolna(w: Widok, klucz: str = "kolejka") -> list:
    """Oferty z ostatniego biegu (`kolejka`, `pominiete`, `do_potwierdzenia`, `nieocenione`) bez własnego stanu w potoku."""
    stany = w.s.stany()
    return [o for o in wynik_biegu(w).get(klucz, []) if _wolna(o, stany)]


def _o(a: dict) -> dict:
    """Aplikacja z tabeli `aplikacje` w kształcie oferty z kolejki (klucz `id` zamiast `wiersz`)."""
    return {
        "tab": a["tab"],
        "id": a["wiersz"],
        "tytul": a["tytul"],
        "firma": a["firma"],
        "url": a["url"],
        "zmieniono": a["zmieniono"],
    }


def karta_aplikacji(w: Widok, a: dict, z_ocena: bool = True) -> str:
    """Karta aplikacji z potoku CV: fakty, ocena z teczki (gdy jest) albo zdanie o stanie, przyciski wg stanu."""
    o = _o(a)
    kat = w.teczki_ofert.get((a["tab"], a["wiersz"]))
    o["fakty"] = k.fakty(o, w.dzis.isoformat())
    klasa, ik, tekst, podpis = k.zdanie_stanu(
        a, sw.Wysylki(w.s).ostatnie(a["tab"], a["wiersz"]), w.dzis.isoformat()
    )
    dlaczego, braki = k.ocena_z_teczki(kat) if z_ocena else ("", "")
    srodek = k.ocena(dlaczego, braki) if (dlaczego or braki) else ""
    srodek += (
        f'<div class="zone"><p class="state-line {klasa}">{sz.ikona(ik, "")}{escape(tekst)}</p>'
        f"{f'<p class=state-sub>{escape(podpis)}</p>' if podpis else ''}</div>"
    )
    akcje = akcje_oferty(w.s, o, w.poziom, w.milczenie, w.z_panelu, kat=kat)
    srodek += k.pasek(akcje, o, w.zn, w.aktywna, w.powody, z_linkiem=opis_stanu.ma_cv(kat))
    return k.karta(o, srodek, nowa=w.dzisiaj(a) and a["stan"] == st.CV_GOTOWE)


def karta_kolejki(w: Widok, o: dict) -> str:
    """Karta nowej oferty z kolejki dnia: fakty, krótka ocena odsiewu i przyciski „napisz CV” oraz „nie interesuje mnie”."""
    o = {**o, "fakty": k.fakty(o, w.dzis.isoformat())}
    napis, wolno = sd.blok(w, o)  # oferta, która wróciła: napis zamiast „napisz CV” (strona_dubel.py)
    srodek = k.ocena(str(o.get("powod_odsiewu") or ""), "") + napis
    akcje = [("napisz", "napisz CV"), ("odrzuc", "odrzuć")] if wolno else [("odrzuc", "odrzuć")]
    srodek += k.pasek(akcje, o, w.zn, w.aktywna, w.powody)
    return k.karta(o, srodek, nowa=str(o.get("pobrano", ""))[:10] == w.dzis.isoformat())


def _karty(lista: list, brak: str) -> str:
    return "".join(lista) or sz.pusto(brak)


def sekcja_czekaja(w: Widok) -> tuple:
    """(HTML, liczba) ofert, przy których decyzję podejmuje właściciel: CV gotowe, próba, zatrzymane, pytania."""
    apki = w.aplikacje(STANY_CZEKA)
    html = sz.sekcja(
        "clock",
        "Czekają na Twoją decyzję",
        len(apki),
        "Zajrzyj do CV i listu, a potem zdecyduj. Bez Twojego kliknięcia nic nie wyjdzie.",
        _karty(
            [karta_aplikacji(w, a) for a in apki],
            "Na razie nic nie czeka na Twoją decyzję.",
        ),
        hot=bool(apki),
        id_="czekaja",
    )
    return html, len(apki)


def sekcja_nowe(w: Widok) -> str:
    """Nowe oferty wybrane na dziś z ostatniego biegu (bez tych, które mają już własny stan)."""
    lista = kolejka_wolna(w)
    if not lista:
        return ""
    return sz.sekcja(
        "sparkle",
        "Nowe oferty do oceny",
        len(lista),
        "Wybrałem je z dzisiejszych ogłoszeń. Napisz CV albo odrzuć.",
        "".join(karta_kolejki(w, o) for o in lista),
    )


def sekcja_stanu(w: Widok, ik: str, tytul: str, opis: str, stany: tuple) -> str:
    """Sekcja ofert w podanych stanach; pusta (pusty tekst), gdy żadnej nie ma."""
    apki = w.aplikacje(stany)
    if not apki:
        return ""
    return sz.sekcja(
        ik, tytul, len(apki), opis, "".join(karta_aplikacji(w, a) for a in apki)
    )


def grupa_wyslane(w: Widok, otwarta: bool = False) -> str:
    apki = w.aplikacje(STANY_WYSLANE)
    return sz.grupa(
        "send",
        "Wysłane",
        len(apki),
        "Co się dzieje z Twoimi zgłoszeniami",
        _karty(
            [karta_aplikacji(w, a, False) for a in apki], "Jeszcze nic nie wysłałem."
        ),
        otwarta,
    )


def _mimo(w: Widok, o: dict) -> str:
    """Przycisk „napisz mimo to” dla pominiętej oferty; przy „już w toku” nie ma go, tak jak na dawnej stronie.

    Gdy ta sama oferta już wróciła (bliźniak z CV, w pracy, wysłany), zamiast przycisku jest napis i ewentualnie „Zaktualizuj CV”.
    """
    if str(o["powod"]).startswith("już w toku"):
        return ""
    napis, wolno = sd.blok(w, o)
    return napis + (k.przycisk("mimo", o, w.zn, w.aktywna) if wolno else "")


def _wiersz_pominietej(w: Widok, o: dict, przed_powodem: str = "") -> str:
    co = escape(o.get("firma", "")) + (f" · {escape(o['lokalizacja'])}" if o.get("lokalizacja") else "")
    return (
        f'<div class="skip"><div class="skip-main"><p class="skip-title">{escape(o.get("tytul") or "(bez tytułu)")}</p>'
        f'<p class="skip-co">{co}</p>{link_ogloszenia(o)}</div><span class="reason">{sz.ikona("info", "i-xs")}'
        f'{escape(przed_powodem + k.powod_po_ludzku(o["powod"]))}</span>{_mimo(w, o)}</div>'
    )


def grupa_pominiete(w: Widok, lista: list | None = None) -> str:
    """Pominięte oferty (domyślnie wszystkie z ostatniego biegu), zwinięte po powodzie (najliczniejszy pierwszy), każda z „napisz mimo to”."""
    lista = kolejka_wolna(w, "pominiete") if lista is None else lista
    powody: dict = {}
    for o in lista:
        powody.setdefault(k.powod_po_ludzku(o["powod"]), []).append(o)
    tresc = "".join(
        f'<details class="powod-grupa"><summary>{escape(p[:1].upper() + p[1:])} <b>{len(oo)}</b></summary>'
        f'<div class="skip-list">{"".join(_wiersz_pominietej(w, o) for o in oo)}</div></details>'
        for p, oo in sorted(powody.items(), key=lambda x: -len(x[1]))
    ) or sz.pusto("Nic nie pominąłem.")
    return sz.grupa("ban", "Nie pasowały", len(lista), "Dzisiejsze oferty, które pominąłem, z powodem przy każdej", tresc)


def karta_pominietej(w: Widok, o: dict) -> str:
    """Karta pominiętej oferty (strona oferty): powód po ludzku i tylko „napisz mimo to” (bez „już w toku”)."""
    o = {**o, "fakty": k.fakty(o, w.dzis.isoformat())}
    srodek = (f'<div class="zone"><p class="state-line wait">{sz.ikona("info", "")}Pominąłem tę ofertę: '
              f'{escape(k.powod_po_ludzku(o["powod"]))}.</p></div>')
    napis, wolno = sd.blok(w, o)
    akcje = [("mimo", "napisz mimo to")] if wolno else [("odrzuc", "odrzuć")]
    if str(o["powod"]).startswith("już w toku"):
        akcje = []
    return k.karta(o, srodek + napis + k.pasek(akcje, o, w.zn, w.aktywna, w.powody))


def grupa_do_potwierdzenia(w: Widok, lista: list | None = None) -> str:
    lista = kolejka_wolna(w, "do_potwierdzenia") if lista is None else lista
    if not lista:
        return ""
    return sz.grupa(
        "info",
        "Do potwierdzenia",
        len(lista),
        "Oferty, przy których nie jestem pewien, czy pasują",
        "".join(karta_kolejki(w, o) for o in lista),
    )


def strona_oferty(w: Widok, przelacznik: str = "") -> str:
    """Strona `/oferty`; `przelacznik` („Wszystkie / Dziś”) składa `strona_oferty_dzis` i wstawia pod nagłówkiem."""
    czekaja, _ = sekcja_czekaja(w)
    tresc = (
        sz.naglowek(
            "Oferty",
            "Oferty, do których mam gotowe CV i list, oraz te, które pominąłem.",
        )
        + przelacznik
        + czekaja
        + sekcja_nowe(w)
        + sekcja_stanu(
            w,
            "doc",
            "W przygotowaniu",
            "Piszę CV i listy do tych ofert.",
            STANY_W_PRACY,
        )
        + sekcja_stanu(
            w,
            "send",
            "W wysyłce",
            "Te zgłoszenia są w drodze do firm.",
            STANY_W_WYSYLCE,
        )
        + grupa_do_potwierdzenia(w)
        + grupa_pominiete(w)
    )
    return w.zloz("Oferty", "oferty", tresc)


def strona_wyslane(w: Widok, zapytanie: dict | None = None) -> str:
    """Składa ekran Wysłane w ramie Tablera."""
    from automat import wyslane_ekran

    return wyslane_ekran.strona(w, zapytanie)
