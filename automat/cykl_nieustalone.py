"""Oferty, których los w tym cyklu nie jest jeszcze znany: czekają na odsiew, adres wysyłki, wymogi, procent albo drugie sprawdzenie.

Wybór w trakcie cyklu pomija je i wstrzymuje przez nie tylko te oferty, których wynik mogą zmienić (bliźniak,
firma z wieloma ofertami, dzienny limit). Po zakończeniu kroku nic już na niego nie czeka, więc lista zawsze się opróżnia.
"""

from __future__ import annotations

import datetime

from automat import przelicz_pytania_trybu, stan as st, wybor
from odsiew import dopasowanie_magazyn, kanal_uruchom, model_krok, tryb_zapis, ustawienia as ust, wymogi_magazyn, wymogi_uruchom
from odsiew.nieocenione import nieoceniona
from odsiew.ocena_uruchom_ponowne import stara_wersja
from odsiew.skrypt_zapis import w_grze
from odsiew.strumien_pula import potrzebuje_opisu
from odsiew.wiersze import dawniej_uciety_opis
from odsiew.wymogi_wynik import WERSJA_ZAPYTANIA, hash_wejscia_tekstu

STANY_PRZED_PISANIEM = (st.NOWA, st.POMINIETA)


def _czeka_na_odsiew(w: dict) -> bool:
    triaz = str(w.get("Triaż") or "").strip()
    return (
        not triaz
        or nieoceniona(triaz, w.get("Powód odsiewu"))
        or bool(model_krok.otwarte(w))
        or dawniej_uciety_opis(w)
        or tryb_zapis.wymaga_ponowienia(w, ust.KANDYDAT, ponow_nieocenione=True)
        or (triaz.startswith(wybor.PREFIKS_WORKA) and potrzebuje_opisu(w))
    )


def _czeka_na_procent(tab: int, w: dict, wersja_koszykow: str) -> bool:
    if not w_grze(w) or nieoceniona(w.get("Triaż"), w.get("Powód odsiewu")) or model_krok.otwarte(w):
        return False
    return bool(
        wymogi_magazyn.do_zrobienia([w], WERSJA_ZAPYTANIA, lambda r: hash_wejscia_tekstu(wymogi_uruchom._wejscie(tab, r)[0]))
        or dopasowanie_magazyn.do_oceny([w])
        or stara_wersja(w, wersja_koszykow)
    )


def nieustalone(magazyn, kon, koord, stany: dict, dzien: datetime.date) -> list[dict]:
    """Oferty z okna bez końcowego wyniku, w kształcie `klucze_wiersza`: tab, id, job_id, url, firma, tytul.

    Stan kroków czytany jest przed wierszami: oferta policzona w międzyczasie najwyżej poczeka do następnego przeglądu.
    """
    trwa = {k: not koord.zakonczony(k) for k in ("pytania_trybu", "odsiew", "kanal", "ocena")}
    wersja, okno_dni = koord.wersja_koszykow, int(kon.dane["okno_dni"])
    if not any(trwa.values()):
        return []
    pytania = przelicz_pytania_trybu.odczytaj_zarezerwowane(kon) if trwa["pytania_trybu"] else set()
    wynik = []
    for tab in kon.tabele:
        for w in magazyn.wiersze_odsiewu(tab):
            klucz = (tab, w["id"])
            if stany.get(klucz, st.NOWA) not in STANY_PRZED_PISANIEM and klucz not in pytania:
                continue
            if not wybor.w_oknie({"posted": w.get("Posted"), "pobrano": w.get("Pobrano")}, okno_dni, dzien):
                continue
            if (
                klucz in pytania
                or (trwa["odsiew"] and _czeka_na_odsiew(w))
                or (trwa["kanal"] and kanal_uruchom.wymaga_kanalu(w))
                or (trwa["ocena"] and _czeka_na_procent(tab, w, wersja))
            ):
                wynik.append({
                    "tab": tab, "id": w["id"], "job_id": w.get("Job ID"), "url": w.get("Job URL"),
                    "firma": w.get("Company") or "", "tytul": w.get("Job Title") or "",
                })
    return wynik
