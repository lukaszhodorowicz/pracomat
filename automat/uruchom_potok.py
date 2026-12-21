"""Polecenia `potok` i `napisz` programu `automat/uruchom.py` (faza 2, poziomy 1-2).

`potok`: blokada pliku (drugi bieg naraz odmawia), sprzątanie ofert z przerwanego biegu, potem
oferty WYBRANA po kolei przez `automat.potok.Potok` (poziom 1: tylko z decyzji właściciela lub jego agenta z `agent_tokeny`; poziom 2: wszystkie). `napisz tab/wiersz`: oferta na WYBRANA
(z NOWA, POMINIETA, ZATRZYMANA albo CZEKA po odpowiedziach na pytania z oferty), np. ponowienie po zatrzymaniu albo start próby.
"""

from __future__ import annotations

import sys
import time

from automat import agent_tokeny, dubel_klik, limit_konta, logowanie_chatgpt, straznik_krokow
from automat import stan as st

ODSTEP_CZEKANIA_S = 5


def _para(tekst: str) -> tuple:
    try:
        tab, wiersz = (int(x) for x in str(tekst or "").split("/"))
    except ValueError:
        raise SystemExit(
            f"zła oferta {tekst!r}: podaj TAB/WIERSZ, np. 625/52301"
        ) from None
    return tab, wiersz


def napisz(a, kon, magazyn, stan: st.Stan) -> int:
    """Oferta na WYBRANA z danymi z Baserow (firma, tytuł, adres) dla strony i potoku."""
    tab, wiersz = _para(a.oferta_cel)
    if a.na_sucho:
        print("napisz: --na-sucho nie zapisuje stanu", file=sys.stderr)
        return 2
    if not stan.mozna(tab, wiersz, st.WYBRANA):
        print(
            f"napisz: przejście ze stanu {stan.stan_wiersza(tab, wiersz)} do WYBRANA jest zabronione",
            file=sys.stderr,
        )
        return 1
    w = magazyn.wiersz(tab, wiersz)
    if w["status"]:
        print(
            f"napisz: wiersz ma status w Baserow: {w['status'][:80]}", file=sys.stderr
        )
        return 1
    odmowa, powod = dubel_klik.odmowa_polecenia(kon, stan, tab, wiersz, w, a.zrodlo)  # faza 5: reguła dubli
    if odmowa:
        print(f"napisz: {odmowa}", file=sys.stderr)
        return 1
    stan.przejdz(
        tab,
        wiersz,
        st.WYBRANA,
        a.zrodlo,
        powod or "napisz CV",
        {k: w[k] for k in ("firma", "tytul", "url")},
    )
    print(f"{tab}/{wiersz}: WYBRANA ({w['firma']} — {w['tytul']})")
    return 0


def potok(a, kon, magazyn, stan: st.Stan) -> int:
    """Bieg potoku pod blokadą; wynik każdej oferty na ekran."""
    from automat import dane
    from automat.brama import Brama
    from automat.konfiguracja import BladKonfiguracji
    from automat.kroki_bramki import Narzedzia
    from automat.potok import Potok, blokada

    if a.na_sucho:
        print(
            "potok: --na-sucho nie jest obsługiwane (potok zapisuje teczkę i stan)",
            file=sys.stderr,
        )
        return 2
    if logowanie_chatgpt.wylogowany(kon["modele"]["dostawca"]):
        print(logowanie_chatgpt.BLOKADA)
        return 0
    if termin := limit_konta.termin(kon["modele"]["dostawca"]):
        print(limit_konta.zdanie(termin, kon["modele"]["dostawca"]))  # oferty czekają, nikt nie pyta modelu
        return 0
    try:
        dane.sprawdz(kon["sciezki"], kon["sciezki.repo"])
    except BladKonfiguracji as e:
        print(f"BŁĄD KONFIGURACJI: {e}", file=sys.stderr)
        return 2
    czekaj = max(int(getattr(a, "czekaj", 0) or 0), 0)
    zamek = blokada(kon["sciezki.stan_db"])
    koniec = time.monotonic() + czekaj
    while zamek is None and czekaj > 0 and time.monotonic() < koniec:
        time.sleep(min(ODSTEP_CZEKANIA_S, czekaj, max(koniec - time.monotonic(), 0)))
        zamek = blokada(kon["sciezki.stan_db"])
    if zamek is None and czekaj > 0:
        print(f"potok: inny bieg trwa dłużej niż {czekaj} s, ofertę weźmie następny cykl")
        return 0
    if zamek is None:
        print("potok: inny bieg trwa (potok.lock), kończę")
        return 0
    try:
        p = Potok(
            kon,
            magazyn,
            stan,
            Brama(kon, log=print),
            Narzedzia(
                kon["sciezki.repo"],
                kon["sciezki"].get("dane"),
                kon.dane.get("opisy"),
                kon=kon,
            ),
        )
        straznik_krokow.sprawdz(kon, stan, po_przejeciu_blokady=True)
        for tab, wiersz in p.sprzatnij():
            print(f"{tab}/{wiersz}: ZATRZYMANA (bieg przerwany)")
        tylko = _para(a.oferta) if a.oferta else None
        wyniki = (
            p.uruchom(tylko, tylko_zrodla=agent_tokeny.czy_decyzja_wlasciciela)
            if kon.poziom < 2
            else p.uruchom(tylko)
        )
        for tab, wiersz, s in wyniki:
            app = stan.aplikacja(tab, wiersz) or {}
            k = stan.koszt_oferty(tab, wiersz)
            print(
                f"{tab}/{wiersz}: {s} — {app.get('powod', '')[:160]} ({k['czas_s'] / 60:.1f} min, {k['usd']:.2f} USD)"
            )
        if not wyniki:
            print(
                "potok: brak ofert WYBRANA z kliknięcia (poziom 1)"
                if kon.poziom < 2
                else "potok: brak ofert WYBRANA"
            )
        return 0
    finally:
        zamek.close()


def polecenie(a, kon, magazyn, stan: st.Stan) -> int:
    return (
        napisz(a, kon, magazyn, stan)
        if a.polecenie == "napisz"
        else potok(a, kon, magazyn, stan)
    )
