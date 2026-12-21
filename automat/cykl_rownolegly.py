"""Równoległy przebieg pierwszej części cyklu: czujka, odsiew, pytania o tryb, kanał, wymogi i ocena jednocześnie.

Każda oferta idzie dalej od razu po zakończeniu kroku; różne oferty pracują w tej samej chwili na różnych krokach.
Model lokalny dostaje jedno zapytanie naraz z pierwszeństwem wymogów przed odsiewem (`automat/cykl_kolejka.py`),
a czujka i dociąganie opisów dzielą jedną pulę zapytań do LinkedIna (`czujka/pula_linkedin.py`).
Obok ocen działa wybór i pisanie CV (`automat/cykl_wybor.py`); zaczęte CV może trwać jeszcze po końcu tej części.
"""

from __future__ import annotations

import contextvars
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from automat import konfiguracja, limit_konta, pula_cyklu
from automat.harmonogram import BUDZENIE_MIN
from automat.cykl_etap_czujka import watek_czujka, watek_pytania_trybu
from automat.cykl_etap_wymogi import watek_wymogi
from automat.cykl_etapy_ocena import watek_ocena
from automat.cykl_etapy_pobierz import watek_kanal, watek_odsiew
from automat.cykl_pula_modelu import PulaModelu
from automat.cykl_kolejka import KoordynatorCyklu, blad_kroku
from automat.cykl_wybor import WyborWCyklu
from automat.magazyn import Magazyn
from odsiew import koszty, log, strumien
from odsiew.ustawienia import brama_modelu

KROKI_ROWNOLEGLE = ("czujka", "odsiew", "pytania_trybu", "kanal", "wymogi", "ocena")
_ZALEZNE_OD = {
    "odsiew": "czujka",
    "pytania_trybu": "odsiew",
    "kanal": "odsiew",
    "wymogi": "pytania_trybu",
    "ocena": "wymogi",
}


def _zapisz_pad_przygotowania(
    cykl, koord: KoordynatorCyklu, wyniki_krokow: dict, krok_bledu: str, exc: BaseException, kroki_zalezne: tuple[str, ...]
) -> None:
    """Zapisuje błąd przygotowania wskazanego kroku oraz status `zalezny` dla jego następców."""
    kod, uwagi = blad_kroku(exc)
    koord.zapisz_wynik_kroku(cykl, wyniki_krokow, krok_bledu, "blad", kod, uwagi, 0.0, 0.0)
    for zal in kroki_zalezne:
        dep = _ZALEZNE_OD.get(zal, krok_bledu)
        koord.zapisz_wynik_kroku(cykl, wyniki_krokow, zal, "zalezny", "-", f"pominięty: krok {dep} padł", 0.0, 0.0)


@dataclass
class UstawieniaBiegu:
    """Opcjonalne wstrzyknięcia do testów i pomiarów (zegar, atrapy portali i modeli, tryb sekwencyjny)."""

    zegar: object = time.monotonic
    rownolegle: bool = True
    czujka_fn: object = None
    pytania_trybu_fn: object = None
    strona_fn: object = None
    model_odsiew: object = None
    rozgrzej_odsiew: object = None
    model_wymogi: object = None
    parametry_serwera: object = None
    licz_tokeny: object = None
    zwiad_kanalu: object = None
    ocen_wymogi: object = None
    wyrownaj_koszyki: object = None
    wykonaj_ponowne: object = None
    brama_oceny: object = None
    brama_koszyki: object = None
    pisz_cv: object = None
    zatrzymaj_wybor: object = None


def _max_id_w_bazie(kon) -> dict[int, int]:
    """Najwyższe `id` w każdej tabeli przed startem czujki (rozróżnia oferty z tego cyklu od zaległych).

    Plik bez tabeli `oferty` to pierwszy bieg; każdy inny błąd bazy idzie wyżej i daje czujce `blad`.
    """
    if kon.dane.get("magazyn") != "sqlite":
        return {}
    sciezka = Path(kon.dane["sqlite"]["plik"]).expanduser()
    if not sciezka.is_file():
        return {}
    wynik: dict[int, int] = {}
    db = sqlite3.connect(f"file:{sciezka}?mode=ro", uri=True)
    try:
        for tab in kon.tabele:
            r = db.execute("SELECT COALESCE(MAX(id), 0) FROM oferty WHERE tab = ?", (tab,)).fetchone()
            wynik[int(tab)] = int(r[0] or 0) if r else 0
    except sqlite3.OperationalError as e:
        if "no such table" not in str(e):
            raise
        return {}
    finally:
        db.close()
    return wynik


def _sprawdz_konfiguracje_modelu(ust_b: UstawieniaBiegu) -> bool:
    return any(
        fn is not None
        for fn in (ust_b.strona_fn, ust_b.model_odsiew, ust_b.model_wymogi, ust_b.zwiad_kanalu, ust_b.ocen_wymogi)
    )


def _start_watku(nazwa: str, fn) -> threading.Thread:
    k_ctx = contextvars.copy_context()
    t = threading.Thread(target=k_ctx.run, args=(fn,), name=f"cykl-{nazwa}")
    t.start()
    return t


def uruchom(cykl, *, ustawienia: UstawieniaBiegu | None = None) -> dict:
    """Uruchamia pierwszą fazę cyklu równolegle (albo po kolei, gdy `ustawienia.rownolegle=False`) i zapisuje Dziennik."""
    ust_b = ustawienia or UstawieniaBiegu()
    katalog_stanu = Path(cykl.kon["sciezki.stan_db"]).expanduser().parent
    cykl.w_trakcie = None
    koord = KoordynatorCyklu(
        cykl.id,
        katalog_postepu=katalog_stanu,
        na_sucho=cykl.a.na_sucho,
        zegar=ust_b.zegar,
    )
    koord.zamek_linkedin.ustaw_z_pliku(cykl.czujka_toml)  # dociąganie opisów może ruszyć przed czujką
    magazyn = None
    watki: list[threading.Thread] = []
    wyniki_krokow: dict[str, tuple] = {}
    token_limitu = None
    try:
        try:
            koord.max_id_przed = _max_id_w_bazie(cykl.kon)
            if not (cykl.a.na_sucho and cykl.kon.dane.get("magazyn") == "sqlite" and not Path(cykl.kon.dane["sqlite"]["plik"]).expanduser().is_file()):
                magazyn = Magazyn(cykl.kon, tylko_odczyt=cykl.a.na_sucho)
            przywrocone_zbior: set = set(pula_cyklu._przywrocone_przez_tryb(cykl.kon))
        except (Exception, SystemExit) as e:  # noqa: BLE001 — błąd magazynu nie może przerwać cyklu bez Dziennika
            _zapisz_pad_przygotowania(
                cykl, koord, wyniki_krokow, "czujka", e, ("odsiew", "pytania_trybu", "kanal", "wymogi", "ocena")
            )
            return wyniki_krokow

        rownolegle = bool(ust_b.rownolegle and not cykl.a.na_sucho)
        czujka_fn = lambda: watek_czujka(cykl, magazyn, koord, ust_b, wyniki_krokow)
        if rownolegle:
            watki.append(_start_watku("czujka", czujka_fn))
        else:
            czujka_fn()

        ctx = None
        if not cykl.a.na_sucho:
            try:
                limit_pon = int(cykl.kon.dane.get("limit_ponowien_triazu", konfiguracja.DOMYSLNE["limit_ponowien_triazu"]))
                modele = konfiguracja.modele_plik.znajdz(katalog_obok=cykl.kon.katalog)
                atrapa = _sprawdz_konfiguracje_modelu(ust_b)
                ctx = strumien.inicjalizuj_odsiew(
                    magazyn,
                    cykl.kon,
                    cykl.odsiew_toml,
                    Path(cykl.a.config).expanduser(),
                    na_sucho=cykl.a.na_sucho,
                    zamek_linkedin=koord.zamek_linkedin,
                    czujka_toml=cykl.czujka_toml,
                    limit_ponowien=limit_pon,
                    sciezka_modeli=modele,
                    strona_fn=ust_b.strona_fn if ust_b.strona_fn is not None else ((lambda _url: None) if atrapa else None),
                    model_odsiew_fn=ust_b.model_odsiew,
                    rozgrzej_fn=ust_b.rozgrzej_odsiew,
                    parametry_serwera_fn=ust_b.parametry_serwera,
                    przerwa_fn=(lambda _r: None) if atrapa else None,
                )
            except (Exception, SystemExit) as e:  # noqa: BLE001 — błąd przygotowania odsiewu daje mu `blad` i `zalezny` kolejnym
                _zapisz_pad_przygotowania(
                    cykl, koord, wyniki_krokow, "odsiew", e, ("pytania_trybu", "kanal", "wymogi", "ocena")
                )
                for t in watki:
                    t.join()
                return wyniki_krokow

        def zapisz_limit(komunikat):
            log(komunikat)
            with koord.zamek_dziennika:
                cykl.zapisz("limit_modelu", "ostrzezenie", 0, 0.0, komunikat)

        # Limit konta dłuższy niż do następnego budzenia cyklu: kroki kończą się stanem „czeka na limit”, cykl nie wisi.
        horyzont = BUDZENIE_MIN * 60
        token_limitu = limit_konta.ustaw_czekanie(horyzont, koord.przerwany)
        koord.pula_modelu = PulaModelu.dla_biegu(
            brama_modelu.USTAWIENIA, rownolegle=rownolegle, log=zapisz_limit, przerwany=koord.przerwany,
            horyzont=horyzont,
        )
        reszta = [
            ("pytania_trybu", lambda: watek_pytania_trybu(cykl, magazyn, koord, ust_b, wyniki_krokow, przywrocone_zbior)),
            ("odsiew", lambda: watek_odsiew(cykl, magazyn, ctx, koord, ust_b, wyniki_krokow, przywrocone_zbior)),
            ("kanal", lambda: watek_kanal(cykl, magazyn, koord, ust_b, wyniki_krokow, przywrocone_zbior)),
            ("wymogi", lambda: watek_wymogi(cykl, magazyn, koord, ust_b, wyniki_krokow, przywrocone_zbior)),
            ("ocena", lambda: watek_ocena(cykl, magazyn, koord, ust_b, wyniki_krokow, przywrocone_zbior)),
        ]
        if rownolegle:
            for nazwa, fn in reszta:
                watki.append(_start_watku(nazwa, fn))
            cykl.w_trakcie = WyborWCyklu(cykl, magazyn, koord, pisz_fn=ust_b.pisz_cv, zatrzymaj_fn=ust_b.zatrzymaj_wybor)
            cykl.w_trakcie.start(_start_watku)
            for t in watki:
                t.join()
        else:
            for _nazwa, fn in reszta:
                fn()
        if not cykl.a.na_sucho:
            try:
                usd, *_ = koszty.zapisz_koszt(False)
                cykl.baza.koszt_modeli(usd)
            except OSError as e:
                log(f"[cykl] Zapis kosztów modelu pominięty: {e}")
        return wyniki_krokow
    except BaseException:  # przerwanie (Ctrl+C) albo awaria startu: kroki czekające na serwer kończą się od razu
        koord.przerwij()
        for t in watki:
            t.join()
        raise
    finally:
        if token_limitu is not None:
            limit_konta.reset_czekania(token_limitu)
        if cykl.w_trakcie is not None:
            cykl.w_trakcie.zamknij()
        koord.wyczysc_postep()
        if magazyn is not None:
            getattr(magazyn, "zamknij", lambda: None)()
