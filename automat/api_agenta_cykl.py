"""Obsługa punktów końcowych `GET/POST /<token>/api/agent/cykl` i dziennego limitu cykli agentów.

Uruchamia cykl przez wspólny mechanizm `start_cykl.uruchom_bieg` (bez kopii logiki panelu).
Dzienny limit (`[agent] cykle_dziennie`, domyślnie 3) obejmuje cykle i ponowienia triażu uruchomione przez API agenta
w bieżącym dniu według strefy instancji (`Europe/Warsaw`); cykle z harmonogramu i panelu nie zużywają limitu.
"""

from __future__ import annotations

import datetime
import json
import sqlite3
import threading

from automat import (
    agent_propozycje,
    agent_tokeny,
    api_agenta_zapis as zapis,
    dziennik,
    harmonogram,
    konfiguracja,
    start_cykl,
    start_proba,
    ustawienia_schemat as us,
)

SCHEMAT = """
CREATE TABLE IF NOT EXISTS agent_cykle (
    id INTEGER PRIMARY KEY AUTOINCREMENT, bieg_id TEXT NOT NULL, dzien TEXT NOT NULL,
    czas TEXT NOT NULL, agent TEXT NOT NULL, uzasadnienie TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS agent_cykle_dzien ON agent_cykle (dzien);
"""

ZAMEK_LIMITU = threading.Lock()


def limit_cykli_dziennie(kon) -> int:
    """`[agent] cykle_dziennie` z `automat.toml` (zmiana w Ustawieniach działa od razu); domyślnie 3."""
    try:
        dane, _ = us.wczytaj(us.sciezki_plikow(kon)["A"])
    except (us.BladPliku, AttributeError, TypeError, KeyError):
        dane = kon.dane
    wart = (dane.get("agent") or {}).get("cykle_dziennie")
    if wart is None:
        wart = (kon.dane.get("agent") or {}).get("cykle_dziennie")
    if isinstance(wart, bool) or not isinstance(wart, int) or wart < 0:
        return int(konfiguracja.AGENT_DOMYSLNE["cykle_dziennie"])
    return wart


def teraz_instancji(teraz: datetime.datetime | None = None) -> datetime.datetime:
    """Bieżąca chwila w strefie instancji (`Europe/Warsaw`)."""
    if teraz is None:
        return datetime.datetime.now(harmonogram.STREFA)
    if teraz.tzinfo is None:
        return teraz.replace(tzinfo=harmonogram.STREFA)
    return teraz.astimezone(harmonogram.STREFA)


def wolno_od_jutro(teraz: datetime.datetime | None = None) -> tuple[str, str]:
    """`(ISO ze strefą, czytelny napis)` dla północy następnego dnia w strefie instancji."""
    t = teraz_instancji(teraz)
    jutro = t.date() + datetime.timedelta(days=1)
    polnoc = datetime.datetime(jutro.year, jutro.month, jutro.day, 0, 0, 0, tzinfo=harmonogram.STREFA)
    return polnoc.isoformat(timespec="seconds"), f"{jutro.isoformat()} 00:00 (Europe/Warsaw)"


def uzyto_dzis(stan, dzien: str) -> int:
    """Ile cykli uruchomili agenci przez API agenta w dniu `dzien` (RRRR-MM-DD w strefie instancji)."""

    def _policz(db):
        try:
            r = db.execute("SELECT COUNT(*) AS n FROM agent_cykle WHERE dzien=?", (dzien,)).fetchone()
            return int(r["n"]) if r else 0
        except sqlite3.OperationalError:
            return 0

    return stan.w_zamku(_policz)


def _zapisz_start_agenta(stan, bieg_id: str, dzien: str, czas: str, agent_nazwa: str, uzasadnienie: str) -> None:
    def _wstaw(db):
        db.executescript(SCHEMAT)
        db.execute(
            "INSERT INTO agent_cykle (bieg_id, dzien, czas, agent, uzasadnienie) VALUES (?,?,?,?,?)",
            (bieg_id, dzien, czas, agent_nazwa, uzasadnienie),
        )
        db.commit()

    stan.w_zamku(_wstaw)


def _ostatni_cykl_db(stan) -> tuple[dict | None, int, dict | None]:
    """Zwraca `(ostatni_cykl, max_id_cykli, zdarzenie_cykl_koniec)` z `stan.db`."""

    def _czytaj(db):
        try:
            ost = dziennik.ostatni_cykl(db)
            if ost is None:
                return None, 0, None
            r_max = db.execute("SELECT COALESCE(MAX(id), 0) AS m FROM cykle").fetchone()
            max_id = int(r_max["m"]) if r_max else 0
        except sqlite3.OperationalError:
            return None, 0, None
        zd = None
        try:
            for r in db.execute("SELECT dane FROM agent_zdarzenia WHERE rodzaj='cykl_koniec' ORDER BY id DESC LIMIT 20"):
                try:
                    d = json.loads(r["dane"] or "{}")
                except (TypeError, ValueError):
                    continue
                if isinstance(d, dict) and str(d.get("cykl") or "") == str(ost.get("cykl") or ""):
                    zd = d
                    break
        except sqlite3.OperationalError:
            pass
        return ost, max_id, zd

    return stan.w_zamku(_czytaj)


def _czy_nowszy_z_bazy(s: dict | None, ost_db: dict | None, ost_max_id: int, ost_zd: dict | None) -> bool:
    """Czy wpis w `cykle` opisuje osobny, nowszy cykl niż `kreator-cykl.json` (np. z harmonogramu)."""
    if ost_db is None:
        return False
    if s is None:
        return True
    s_bieg = str(s.get("bieg_id") or "")
    if s_bieg and ost_zd is not None and str(ost_zd.get("bieg_id") or "") == s_bieg:
        return not bool(s.get("koniec"))
    t_db = _parsuj_czas(str(ost_db.get("cykl") or ost_db.get("czas") or ""))
    t_koniec = _parsuj_czas(str(s.get("koniec") or ""))
    cykle_id_po = s.get("cykle_id_po")
    if isinstance(cykle_id_po, int) and not isinstance(cykle_id_po, bool):
        return ost_max_id > cykle_id_po and (t_db is None or t_koniec is None or t_db >= t_koniec)
    t_granica = t_koniec or _parsuj_czas(str(s.get("start") or ""))
    return t_db is not None and (t_granica is None or t_db > t_granica)


def _parsuj_czas(iso: str) -> datetime.datetime | None:
    if not iso:
        return None
    try:
        dt = datetime.datetime.fromisoformat(str(iso))
    except ValueError:
        return None
    return dt.replace(tzinfo=harmonogram.STREFA) if dt.tzinfo is None else dt.astimezone(harmonogram.STREFA)


def _trwajacy_opis(kon, stan) -> tuple[bool, str, str, str]:
    """`(czy_trwa, kto, bieg_id, start)` dla dowolnego trwającego cyklu (agent, panel, próba, harmonogram)."""
    if start_cykl.trwa(kon):
        s = start_cykl.stan(kon) or {}
        return True, str(s.get("kto") or "panel"), str(s.get("bieg_id") or s.get("start") or ""), str(s.get("start") or "")
    if start_proba.trwa(kon):
        p = start_proba.stan(kon) or {}
        return True, "panel", "", str(p.get("start") or "")
    z_lock, numer = start_cykl.blokada_cyklu_aktywna(kon, stan_db=stan)
    if z_lock:
        return True, "harmonogram", numer, numer
    return False, "", "", ""


def stan_cyklu(kon, stan, *, teraz: datetime.datetime | None = None) -> dict:
    """Pełny stan cyklu dla `GET /<token>/api/agent/cykl` (zakres `odczyt`)."""
    t = teraz_instancji(teraz)
    dzien = t.date().isoformat()
    limit = limit_cykli_dziennie(kon)
    uzyto = uzyto_dzis(stan, dzien)
    zostalo = max(0, limit - uzyto)
    wolno_iso = wolno_od_jutro(t)[0] if (zostalo == 0 and limit > 0) else ""

    trwa, kto, bieg_id, start = _trwajacy_opis(kon, stan)
    koniec, kod, wydruk = "", None, ""
    if trwa:
        if start_cykl.trwa(kon):
            wydruk = start_cykl.koniec_logu(kon)
        elif start_proba.trwa(kon):
            wydruk = start_proba.koniec_logu(kon)
    else:
        s = start_cykl.stan(kon)
        ost_db, ost_max_id, ost_zd = _ostatni_cykl_db(stan)
        if _czy_nowszy_z_bazy(s, ost_db, ost_max_id, ost_zd) and ost_db is not None:
            bieg_id = str((ost_zd or {}).get("bieg_id") or ost_db.get("cykl") or "")
            kto = str((ost_zd or {}).get("kto") or "harmonogram")
            start = str(ost_db.get("cykl") or ost_db.get("czas") or "")
            koniec = str(ost_db.get("czas_koniec") or "")
            kod_zd = (ost_zd or {}).get("kod")
            if isinstance(kod_zd, int) and not isinstance(kod_zd, bool):
                kod = kod_zd
            else:
                st_kon = (ost_db.get("kroki") or {}).get("koniec")
                kod = 0 if st_kon == "ok" else (1 if st_kon == "blad" else None)
            if s and s.get("bieg_id") and bieg_id == str(s.get("bieg_id")):
                wydruk = start_cykl.koniec_logu(kon)
        elif s:
            bieg_id, kto = str(s.get("bieg_id") or s.get("start") or ""), str(s.get("kto") or "panel")
            start, koniec, kod = str(s.get("start") or ""), str(s.get("koniec") or ""), s.get("kod")
            wydruk = start_cykl.koniec_logu(kon)

    return {
        "trwa": trwa, "bieg_id": bieg_id, "kto": kto, "start": start, "koniec": koniec, "kod": kod,
        "wydruk": wydruk, "ostatnie_linie": wydruk.splitlines() if wydruk else [],
        "limit_dzienny": limit, "uzyto_dzis": uzyto, "zostalo_dzis": zostalo, "wolno_od": wolno_iso,
    }


def blad_limitu(limit, uzyto, t):
    if uzyto < limit:
        return None
    wolno_iso, wolno_opis = wolno_od_jutro(t) if limit else ("", "")
    opis = (
        f"wyczerpano dzienny limit cykli agenta ({uzyto}/{limit}); kolejny cykl wolno uruchomić od {wolno_opis}"
        if limit else "uruchamianie cykli przez agenta jest wyłączone (limit 0 dziennie)"
    )
    return 429, {"blad": opis, "limit": limit, "uzyto_dzis": uzyto, "zostalo_dzis": 0, "wolno_od": wolno_iso}


def uruchom_z_api(
    kon, stan, token_info: dict, d: dict, tryb: str, *, teraz: datetime.datetime | None = None
) -> tuple[int, dict]:
    """Obsługuje `POST /<token>/api/agent/cykl` (zakres `decyzje`, wymagane `uzasadnienie`)."""
    uzas, blad_u = zapis.wymagane_uzasadnienie(d)
    if blad_u:
        return blad_u

    t = teraz_instancji(teraz)
    dzien = t.date().isoformat()
    limit = limit_cykli_dziennie(kon)

    with ZAMEK_LIMITU:
        trwa, kto_trwa, bieg_trwa, _ = _trwajacy_opis(kon, stan)
        if trwa:
            opis_kto = f" (uruchomił: {kto_trwa})" if kto_trwa else ""
            return 409, {
                "blad": f"cykl już trwa{opis_kto}; poczekaj na jego zakończenie",
                "trwa": True, "kto": kto_trwa, "bieg_id": bieg_trwa,
            }

        uzyto = uzyto_dzis(stan, dzien)
        zostalo = max(0, limit - uzyto)
        if blad := blad_limitu(limit, uzyto, t):
            return blad

        if tryb == "tylko_proponuje":
            prop = agent_propozycje.dodaj(stan, token_info["nazwa"], "uruchom_cykl", {}, uzas)
            return 202, {
                "ok": True, "tryb": "tylko_proponuje", "zastosowano": False, "propozycja": prop,
                "limit_dzienny": limit, "uzyto_dzis": uzyto, "zostalo_dzis": zostalo,
            }

        kto = agent_tokeny.autor(token_info)
        bieg = start_cykl.uruchom_bieg(kon, kto=kto, uzasadnienie=uzas, sprawdz_lock=True, stan_db=stan)
        if bieg is None:
            return 409, {"blad": "cykl już trwa; poczekaj na jego zakończenie", "trwa": True, "kto": "", "bieg_id": ""}

        _zapisz_start_agenta(stan, bieg["bieg_id"], dzien, bieg["start"], token_info["nazwa"], uzas)
        stan.dziennik("uruchom_cykl", powod=bieg["bieg_id"], zrodlo=kto, uzasadnienie=uzas)
        agent_propozycje.zamknij_dla_cyklu(stan)
        nowe_uzyto = uzyto + 1
        return 202, {
            "ok": True, "tryb": "decyduje_sam", "zastosowano": True,
            "bieg_id": bieg["bieg_id"], "start": bieg["start"], "kto": kto, "uzasadnienie": uzas,
            "limit_dzienny": limit, "uzyto_dzis": nowe_uzyto, "zostalo_dzis": max(0, limit - nowe_uzyto),
        }


def uruchom_z_propozycji(kon, stan, kto: str, uzasadnienie: str) -> tuple[int, str]:
    """Uruchamia cykl po kliknięciu propozycji agenta w panelu (nie zużywa dziennego limitu API agenta)."""
    with ZAMEK_LIMITU:
        trwa, _, _, _ = _trwajacy_opis(kon, stan)
        if trwa:
            return 409, "cykl już trwa: poczekaj na jego zakończenie"
        bieg = start_cykl.uruchom_bieg(kon, kto=kto, uzasadnienie=uzasadnienie, sprawdz_lock=True, stan_db=stan)
        if bieg is None:
            return 409, "cykl już trwa: poczekaj na jego zakończenie"
        stan.dziennik("uruchom_cykl", powod=bieg["bieg_id"], zrodlo=kto, uzasadnienie=uzasadnienie)
        return 303, "ok"
