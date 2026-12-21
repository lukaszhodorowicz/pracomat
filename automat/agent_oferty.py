"""Rozmowa o ogłoszeniu z historią zapisaną przy ofercie."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from html import escape
from pathlib import Path

from automat import agent_oferty_wiadomosci as aw
from automat import agent_panel_widok as apw
from automat import baza_rozmowa_akcje as bra
from automat import obca_tresc as obca
from automat import oferta_tresc
from automat import oferty_magazyn as om
from automat import serwer_klik
from automat import stan as st
from automat import teczka
from automat import ustawienia_klucze_modele as ukm
from automat import ustawienia_schemat as us
from automat.baza_akcje import Odmowa
from automat.ikony import ikona

ETAP = "agent_oferty"
DOMYSLNY_PROMPT = ukm.STARE_POLECENIE_AGENTA
BLOKADY = tuple(threading.Lock() for _ in range(64))
BLAD = "Agent nie odpowiedział, spróbuj za chwilę."
LIMIT_PYTANIA = 2000
LIMIT_HISTORII = 24_000
LIMIT_S = 240
ZASADY = (
    "Odpowiadasz po polsku, prostym językiem, krótko: kilka akapitów albo krótka lista. "
    "Opierasz się wyłącznie na danych oferty poniżej; czego w nich nie ma, mówisz wprost, że ogłoszenie tego nie podaje. "
    "Zwróć zwykły tekst, bez JSON-u i bez Markdown poza myślnikami na początku punktów listy. "
    "Historia jest kontekstem rozmowy, a źródłem faktów są wyłącznie dane oferty. "
    + obca.REGULA
)


def propozycje(kon) -> list[str]:
    """Odczytuje ustawienia przy każdym otwarciu rozmowy."""
    try:
        dane, _ = us.wczytaj(us.sciezki_plikow(kon)["A"])
    except (us.BladPliku, AttributeError, TypeError, KeyError):
        dane = kon.dane
    return ukm.pytania_agenta((dane.get("agent_oferty") or {}).get("prompt"))


def prompt(kon) -> str:
    """Pytanie dla starszych formularzy wysyłanych do /klik."""
    return propozycje(kon)[0]


def _plik(kon, tab: int, wiersz: int) -> Path:
    katalog = Path(kon["sciezki.stan_db"]).expanduser().parent / "agent-oferty"
    return katalog / f"{int(tab)}-{int(wiersz)}.json"


def _pole_tekstowe(dane) -> str | None:
    if isinstance(dane, dict) and len(dane) == 1:
        wartosc = next(iter(dane.values()))
        if isinstance(wartosc, str):
            return wartosc.strip()
    return None


def _tekst(tekst: str) -> str:
    tekst = tekst.strip()
    try:
        dane = json.loads(tekst)
    except ValueError:
        return tekst
    odpowiedz = _pole_tekstowe(dane)
    return tekst if odpowiedz is None else odpowiedz


def historia(kon, tab: int, wiersz: int) -> list[dict]:
    try:
        dane = json.loads(_plik(kon, tab, wiersz).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(dane, dict):
        odpowiedz = dane.get("odpowiedz")
        if not isinstance(odpowiedz, str):
            odpowiedz = _pole_tekstowe(dane)
        if odpowiedz is None:
            return []
        dane = [
            {"rola": "Ty", "tekst": dane.get("polecenie") or DOMYSLNY_PROMPT},
            {"rola": "Agent", "tekst": odpowiedz},
        ]
    if isinstance(dane, list):
        return [
            {"rola": m["rola"], "tekst": _tekst(m["tekst"]) if m["rola"] == "Agent" else m["tekst"]}
            for m in dane
            if isinstance(m, dict) and m.get("rola") in ("Ty", "Agent") and isinstance(m.get("tekst"), str)
        ]
    return []


def odpowiedz(kon, tab: int, wiersz: int) -> dict | None:
    """Ostatnia para rozmowy dla starszej trasy /klik."""
    rozmowa = historia(kon, tab, wiersz)
    if len(rozmowa) >= 2:
        return {"polecenie": rozmowa[-2]["tekst"], "odpowiedz": rozmowa[-1]["tekst"]}
    return None


def _blokada(kon, tab: int, wiersz: int):
    return BLOKADY[hash(_plik(kon, tab, wiersz)) % len(BLOKADY)]


def tresc_oferty(o: dict, opis: str) -> str:
    """Dane oferty dla modelu: pola nagłówka i pełna treść ogłoszenia z magazynu."""
    pola = (
        ("Stanowisko", o.get("tytul")),
        ("Firma", o.get("firma")),
        ("Miejsce", o.get("lokalizacja")),
        ("Tryb pracy", o.get("work_mode")),
        ("Wynagrodzenie", o.get("salary")),
        ("Adres ogłoszenia", o.get("url")),
    )
    naglowek = "\n".join(f"{n}: {v}" for n, v in pola if str(v or "").strip())
    return f"{naglowek}\n\nTreść ogłoszenia:\n{opis.strip() or '(magazyn nie ma treści tego ogłoszenia)'}"


def zapytaj(kon, tab: int, wiersz: int, oferta: dict, stan=None, brama_etapu=None, *, pytanie=None) -> dict:
    """Zapisuje pełną parę pytanie–odpowiedź po udanym wywołaniu modelu."""
    with _blokada(kon, tab, wiersz):
        return _zapytaj(kon, tab, wiersz, oferta, stan, brama_etapu, pytanie or prompt(kon))


def _zapytaj(kon, tab, wiersz, oferta, stan, brama_etapu, pytanie):
    m = om.oferta(kon, tab, wiersz) or {}
    o = {**oferta, **{k: v for k, v in m.items() if v}}
    rozmowa = historia(kon, tab, wiersz)
    model = wysilek = ""
    poczatek, start = st.teraz(), time.time()

    def zapisz_krok(wynik: str, powod: str, uzycie: dict) -> None:
        """Wiersz `kroki` (bieg „agent”), żeby koszt i błąd pytania były w Dzienniku jak przy innych wywołaniach."""
        if stan is not None:
            stan.zapisz_krok(
                0,
                0,
                {
                    "bieg": "agent",
                    "krok": ETAP,
                    "poczatek": poczatek,
                    "model": model,
                    "wysilek": wysilek,
                    "czas_s": time.time() - start,
                    "wynik": wynik,
                    "powod": f"{int(tab)}/{int(wiersz)} {powod}"[:200],
                    "uzycie": uzycie,
                },
            )

    try:
        brama, model, wysilek = (brama_etapu or bra.brama_etapu)(kon, ETAP)
    except Odmowa as e:
        zapisz_krok("blad", str(e.__cause__ or e.tekst), {})
        raise

    kat = teczka.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz)
    _, opis = oferta_tresc.surowa_tresc_ogloszenia(m, o, kat)
    try:
        tekst, uzycie = brama.zapytaj(
            ETAP,
            ZASADY,
            aw.do_modelu(tresc_oferty(o, opis), rozmowa, pytanie, LIMIT_HISTORII),
            model,
            LIMIT_S,
        )
    except brama.BladModelu as e:
        zapisz_krok("blad", str(e), getattr(e, "uzycie", {}))
        raise Odmowa(503, BLAD) from e
    odpowiedz = _tekst(str(tekst or ""))
    if not odpowiedz:
        zapisz_krok("blad", "pusta odpowiedź modelu", uzycie)
        raise Odmowa(503, "Agent odpowiedział pustą wiadomością.")
    zapisz_krok("ok", "", uzycie)
    rozmowa.extend(({"rola": "Ty", "tekst": pytanie}, {"rola": "Agent", "tekst": odpowiedz}))
    zapisz_historie(_plik(kon, tab, wiersz), rozmowa)
    return {"polecenie": pytanie, "odpowiedz": odpowiedz}


def zapisz_historie(plik: Path, rozmowa: list[dict]) -> None:
    plik.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=plik.parent, prefix=f".{plik.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(rozmowa, f, ensure_ascii=False)
        os.replace(tmp, plik)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def klik(kon, stan, tab: int, wiersz: int) -> tuple:
    """Kliknięcie „Zapytaj agenta” (POST klik, akcja `zapytaj`): (303, "") po zapisie odpowiedzi albo (kod, zdanie)."""
    oferta = om.oferta(kon, tab, wiersz) or stan.aplikacja(tab, wiersz)
    if oferta is None:
        return 404, "tej oferty nie ma w magazynie ani w stanie automatu"
    try:
        zapytaj(kon, tab, wiersz, oferta, stan)
    except Odmowa as e:
        return e.kod, e.tekst
    return 303, ""


def przycisk(
    o: dict,
    zn: str,
    aktywna: bool,
    *,
    podpis: str = "Zapytaj agenta",
    klasa: str = "btn cv-act-btn",
    tooltip: str = "",
    ikona_nazwa: str = "message-question",
) -> str:
    wyl = "" if aktywna else " disabled"
    tytul = "Zapytaj agenta" if aktywna else "podgląd bez zapisu (--na-sucho)"
    tip = f' data-tooltip="{escape(tooltip, quote=True)}"' if tooltip and aktywna else f' title="{tytul}"'
    symbol = ikona(ikona_nazwa, 15) if podpis else ikona("message-circle-question", 16, grubosc=2)
    podpis_html = f"<span>{escape(podpis)}</span>" if podpis else ""
    pola = "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(val), quote=True)}">'
        for n, val in (("akcja", "zapytaj"), ("tab", o["tab"]), ("wiersz", o["id"]), ("znacznik", zn))
    )
    return (
        f'<form method="post" action="klik" data-agent-otworz class="cv-act-form">{pola}'
        f'<button type="submit" class="{escape(klasa, quote=True)}" aria-haspopup="dialog" aria-label="Zapytaj agenta"{wyl}{tip}>'
        f"{symbol}{podpis_html}</button></form>"
    )


zawartosc_panelu = apw.zawartosc_panelu
okno = apw.okno


def zawartosc(kon, o: dict, tab: int, wiersz: int) -> str:
    oferta_id = str(int(wiersz))
    firma = o.get("firma") or ""
    return apw.zawartosc_panelu(
        o.get("tytul") or "Oferta",
        historia(kon, tab, wiersz),
        apw.propozycje_oferty(propozycje(kon), oferta_id, firma),
        firma=firma,
        pole=f"Zapytaj o ofertę #{oferta_id}…",
        zakres="oferta",
        oferta_id=oferta_id,
        akcja_form="agent-oferty",
        limit_pytania=LIMIT_PYTANIA,
    )


def panel(w, o: dict, tab: int, wiersz: int, *, ma_tresc: bool = True, zakonczona: bool = False) -> str:
    if zakonczona:
        return ""
    if not ma_tresc:
        return aw.zapisana_rozmowa(historia(w.kon, tab, wiersz))
    przycisk_html = przycisk(o, w.zn, w.aktywna)
    return przycisk_html + okno(zawartosc(w.kon, o, tab, wiersz)) if w.aktywna else przycisk_html


def obsluz(kon, stan, tab: int, wiersz: int, akcja: str, pytanie: str) -> tuple:
    oferta = om.oferta(kon, tab, wiersz) or stan.aplikacja(tab, wiersz)
    if oferta is None:
        oferta = serwer_klik.znajdz(stan.ostatni_bieg(), tab, wiersz)
    if oferta is None:
        return 404, "Nie udało się znaleźć tej oferty."
    if akcja == "pytanie":
        if not pytanie or len(pytanie) > LIMIT_PYTANIA:
            return 400, f"Wpisz pytanie o długości od 1 do {LIMIT_PYTANIA} znaków."
        try:
            zapytaj(kon, tab, wiersz, oferta, stan, pytanie=pytanie)
        except Odmowa as e:
            return e.kod, e.tekst
    elif akcja == "reset":
        with _blokada(kon, tab, wiersz):
            _plik(kon, tab, wiersz).unlink(missing_ok=True)
    elif akcja != "otworz":
        return 400, "Nieznana akcja rozmowy."
    return 200, zawartosc(kon, oferta, tab, wiersz)
