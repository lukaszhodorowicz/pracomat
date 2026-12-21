"""Ręczna ponowna ocena wskazanych ofert (opis, odsiew, wymogi, ocena) pod blokadą cyklu."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from pathlib import Path

from automat import blokada, oferty_magazyn as om, ponow_triaz_wynik as wynik_mod, stan as st, start_cykl, start_proba
from odsiew.nieocenione import nieoceniona

_ZAMEK = threading.Lock()
_BIEGI: dict[Path, deque] = {}
kwalifikuje = wynik_mod.kwalifikuje


def sprawdz(kon, stan, oferty):
    """Waliduje wskazanie i sprawdza aktualny magazyn pod kątem ponowienia."""
    if not isinstance(oferty, list) or not oferty:
        return 400, {"blad": "Wskaż co najmniej jedną ofertę."}
    klucze = set()
    for o in oferty:
        if not isinstance(o, dict):
            return 400, {"blad": "Podaj tab i wiersz dla każdej oferty."}
        tab, nr = o.get("tab"), o.get("wiersz")
        if type(tab) is not int or tab not in kon.tabele or type(nr) is not int or not 0 < nr < 2**63:
            return 400, {"blad": "Nieprawidłowy identyfikator oferty."}
        klucze.add((tab, nr))

    klucze = sorted(klucze)
    aktualne = om.werdykty(kon, klucze)
    aplikacje = {(a["tab"], a["wiersz"]): a["stan"] for a in stan.wszystkie_aplikacje()}
    for tab, nr in klucze:
        if not kwalifikuje(aktualne.get((tab, nr)), aplikacje.get((tab, nr), st.NOWA)):
            return 409, {"blad": f"Oferta {tab}/{nr} nie jest już dostępna do ponownej oceny."}
    return 200, klucze


def _sciezki(kon) -> tuple[Path, Path]:
    cfg = Path(kon.plik).expanduser().absolute()
    odsiew = Path(kon.dane["sciezki"].get("odsiew") or cfg.with_name("odsiew.toml")).expanduser().absolute()
    return cfg, odsiew


def polecenie_opisy(kon, plik):
    cfg, odsiew = _sciezki(kon)
    return [
        sys.executable, "-u", "-m", "odsiew.uruchom", "--config", str(odsiew),
        "--config-automatu", str(cfg), "--tylko-id", str(plik), "--scisle-id", "--tylko-opisy",
    ]


def polecenie(kon, plik):
    cfg, odsiew = _sciezki(kon)
    return [
        sys.executable, "-u", "-m", "odsiew.uruchom", "--config", str(odsiew),
        "--config-automatu", str(cfg), "--tylko-id", str(plik), "--scisle-id", "--bez-kopii",
    ]


def polecenie_wymogi(kon, plik, wynik_json):
    cfg, odsiew = _sciezki(kon)
    return [
        sys.executable, "-u", "-m", "odsiew.wymogi_uruchom", "--config", str(odsiew),
        "--config-automatu", str(cfg), "--tylko-id", str(plik), "--wynik-json", str(wynik_json),
        "--bez-kopii",
    ]


def polecenie_ocena(kon, plik, wynik_json):
    cfg, odsiew = _sciezki(kon)
    return [
        sys.executable, "-u", "-m", "odsiew.ocena_uruchom", "--config", str(odsiew),
        "--config-automatu", str(cfg), "--tylko-id", str(plik), "--wynik-json", str(wynik_json),
        "--bez-kopii",
    ]


def _katalog(kon) -> Path:
    return Path(kon["sciezki.stan_db"]).expanduser().resolve().parent


def _oceniono(kon, klucze) -> int:
    return sum(
        bool(o["triaz"]) and not nieoceniona(o["triaz"], o["powod_odsiewu"])
        for o in om.werdykty(kon, klucze).values()
    )


def _wykonaj_etap(kon, etap: str, klucze, katalog: Path):
    plik_id = katalog / f"{etap}-id.json"
    pula: dict[int, list[int]] = {}
    for tab, nr in klucze:
        pula.setdefault(tab, []).append(nr)
    plik_id.write_text(json.dumps(pula), encoding="utf-8")
    wynik_json = katalog / f"{etap}-wynik.json" if etap in ("wymogi", "ocena") else None
    cmd = {
        "opisy": lambda: polecenie_opisy(kon, plik_id),
        "odsiew": lambda: polecenie(kon, plik_id),
        "wymogi": lambda: polecenie_wymogi(kon, plik_id, wynik_json),
        "ocena": lambda: polecenie_ocena(kon, plik_id, wynik_json),
    }[etap]()
    start = time.monotonic()
    kod = subprocess.run(
        cmd, cwd=kon["sciezki.repo"], env=start_cykl.srodowisko(),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    ).returncode
    czas_s = time.monotonic() - start
    dane = None
    if wynik_json is not None and wynik_json.is_file():
        try:
            dane = json.loads(wynik_json.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            dane = None
    return kod, dane, czas_s


def _krok(kon, bieg: dict, etap: str, filtr, klucze, kat: Path, czasy: dict, domyslny_blad: str, pole_bledu: str = ""):
    wybrane = [k for k in klucze if filtr(om.werdykty(kon, klucze).get(k))]
    if not wybrane:
        return 0, ""
    with _ZAMEK:
        bieg["etap"] = etap
    kod_k, dane, czas_s = _wykonaj_etap(kon, etap, wybrane, kat)
    czasy[etap] = round(czas_s, 2)
    if kod_k == 1 or (dane and dane.get("status") == "blad") or (etap in ("opisy", "odsiew") and kod_k != 0):
        powod = (dane or {}).get(pole_bledu) if pole_bledu else ""
        return 1 if kod_k == 0 else kod_k, powod or domyslny_blad
    return 0, ""


def _pracuj(kon, bieg, blokada_cyklu):
    kod, blad_kroku, czasy, podsumowanie = 0, "", {}, None
    etapy = (
        ("opisy", wynik_mod.wymaga_opisu, "nie udało się pobrać treści ogłoszenia", ""),
        ("odsiew", wynik_mod.wymaga_odsiewu, "błąd sprawdzania kryteriów odsiewu", ""),
        ("wymogi", wynik_mod.wymaga_wymogow, "błąd odczytu wymogów", "uwagi"),
        ("ocena", wynik_mod.gotowa_do_oceny, "błąd liczenia dopasowania", "powod"),
    )
    try:
        klucze = bieg["klucze"]
        with tempfile.TemporaryDirectory(prefix="cv-match-triaz-") as katalog:
            kat = Path(katalog)
            for etap, filtr, domyslny, pole in etapy:
                kod_k, powod = _krok(kon, bieg, etap, filtr, klucze, kat, czasy, domyslny, pole)
                if kod_k != 0:
                    kod, blad_kroku = kod_k, blad_kroku or powod
                    if etap in ("wymogi", "ocena"):
                        break
        podsumowanie = wynik_mod.podsumuj(om.werdykty(kon, klucze), klucze, blad_kroku=blad_kroku)
    except (OSError, om.BladOdczytu) as e:
        logging.exception("Błąd ręcznej ponownej oceny")
        kod, blad_kroku = 1, str(e) or "błąd wykonania"
        podsumowanie = wynik_mod.podsumuj({}, bieg["klucze"], blad_kroku=blad_kroku)
    finally:
        with _ZAMEK:
            podsumowanie = podsumowanie or wynik_mod.podsumuj({}, bieg["klucze"], blad_kroku=blad_kroku or "przerwano")
            bieg.update(
                kod=kod, etap="", czasy=czasy, podsumowanie=podsumowanie,
                oceniono=podsumowanie["oceniono"], blad_kroku=blad_kroku,
            )
            blokada_cyklu.close()


def _aktywny_bieg(katalog: Path) -> dict | None:
    return next((b for b in _BIEGI.get(katalog, ()) if b["kod"] is None), None)


def uruchom(kon, stan, oferty, *, w_tle: bool = True):
    """Uruchamia 4-krokową ponowną ocenę pod jedną blokadą cyklu."""
    katalog = _katalog(kon)
    with _ZAMEK:
        aktywny = _aktywny_bieg(katalog)
        if aktywny is not None or start_cykl.trwa(kon) or start_proba.trwa(kon):
            return 409, {"blad": wynik_mod.powod_zajetej_blokady(kon, aktywny)}
        uchwyt = blokada.zajmij(katalog / "cykl.lock")
        if uchwyt is None:
            return 409, {"blad": wynik_mod.powod_zajetej_blokady(kon)}
        try:
            kod, klucze = sprawdz(kon, stan, oferty)
            if kod != 200:
                return kod, klucze
            bieg = {
                "bieg_id": uuid.uuid4().hex, "klucze": klucze, "kod": None, "etap": "",
                "czasy": {}, "podsumowanie": None, "oceniono": None, "blad_kroku": "",
            }
            _BIEGI.setdefault(katalog, deque(maxlen=8)).appendleft(bieg)
            praca = (kon, bieg, uchwyt)
            uchwyt = None
            if w_tle:
                threading.Thread(target=_pracuj, args=praca, daemon=True).start()
        finally:
            if uchwyt is not None:
                uchwyt.close()
    if not w_tle:
        _pracuj(*praca)
    return 202, {"ok": True, "bieg_id": bieg["bieg_id"], "razem": len(klucze)}


def aktywny_dla_oferty(kon, tab: int, wiersz: int) -> dict | None:
    """Zwraca opis trwającego biegu ponownej oceny obejmującego `(tab, wiersz)` albo None."""
    klucz = (int(tab), int(wiersz))
    with _ZAMEK:
        for b in _BIEGI.get(_katalog(kon), ()):
            if b["kod"] is None and klucz in b["klucze"]:
                etap = b.get("etap") or ""
                return {
                    "bieg_id": b["bieg_id"], "etap": etap,
                    "komunikat": wynik_mod.ETAPY_OPIS.get(etap, "Uruchamiam ponowną ocenę…"),
                }
    return None


def postep(kon, bieg_id=None):
    """Zwraca ostatni bieg instancji lub niedawny bieg o wskazanym identyfikatorze."""
    with _ZAMEK:
        biegi = _BIEGI.get(_katalog(kon), ())
        bieg = next((b for b in biegi if bieg_id is None or bieg_id == b["bieg_id"]), None)
        if bieg is None:
            return None
        kod, klucze, etap = bieg["kod"], bieg["klucze"], bieg.get("etap") or ""
        podsumowanie, oceniono = bieg.get("podsumowanie"), bieg.get("oceniono")
        czasy, bid = dict(bieg.get("czasy") or {}), bieg["bieg_id"]
    trwa = kod is None
    if trwa:
        komunikat = wynik_mod.ETAPY_OPIS.get(etap, "Uruchamiam ponowną ocenę…")
        oceniono_teraz = _oceniono(kon, klucze)
    else:
        podsumowanie = podsumowanie or wynik_mod.podsumuj({}, klucze)
        komunikat = podsumowanie["komunikat"]
        oceniono_teraz = podsumowanie["oceniono"] if oceniono is None else oceniono
    return {
        "bieg_id": bid, "trwa": trwa, "kod": kod, "razem": len(klucze), "oceniono": oceniono_teraz,
        "etap": etap, "etap_opis": wynik_mod.ETAPY_OPIS.get(etap, ""),
        "komunikat": komunikat, "podsumowanie": podsumowanie, "czasy": czasy,
    }
