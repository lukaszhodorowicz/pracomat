"""Propozycje agenta w trybie „tylko proponuje”: zapis, odczyt dla panelu oraz zastosowanie jednym kliknięciem."""

from __future__ import annotations

import datetime
import json
import sqlite3

from automat.agent_propozycje_zastosuj import (  # noqa: F401 — publiczne API modułu
    obsluz_klik,
    zamknij_dla_cyklu,
    zamknij_dla_oferty,
    zamknij_dla_rozstrzygniec,
    zamknij_dla_skrotu_bazy,
    zastosuj,
)

SCHEMAT = """
CREATE TABLE IF NOT EXISTS agent_propozycje (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    czas TEXT NOT NULL,
    agent TEXT NOT NULL,
    rodzaj TEXT NOT NULL,
    tab INTEGER,
    wiersz INTEGER,
    rozstrzygniecie_id TEXT NOT NULL DEFAULT '',
    dane TEXT NOT NULL DEFAULT '{}',
    uzasadnienie TEXT NOT NULL DEFAULT '',
    stan TEXT NOT NULL DEFAULT 'oczekuje',
    zmieniono TEXT NOT NULL DEFAULT ''
);
"""

RODZAJE_BAZY = ("baza_dodaj", "baza_zastap", "baza_usun")
RODZAJE_CYKLU = ("uruchom_cykl", "ponow_triaz")
RODZAJE_ROZSTRZYGNIEC = ("rozstrzygnij", "rozstrzygnij_pytania")


def rids_propozycji(prop: dict) -> list[str]:
    """Zwraca uporządkowaną listę identyfikatorów rozstrzygnięć objętych propozycją."""
    wynik: list[str] = []
    for cz in str(prop.get("rozstrzygniecie_id") or "").split(","):
        s = cz.strip()
        if s and s not in wynik:
            wynik.append(s)
    pola = (prop.get("dane") or {}).get("pola") or {}
    if isinstance(pola, dict):
        for k, v in pola.items():
            if isinstance(k, str) and k.startswith("odp_") and str(v or "").strip():
                rid = k[4:].strip()
                if rid and rid not in wynik:
                    wynik.append(rid)
    return wynik


def _usun_rids_z_wiersza(db, r, do_usuniecia: set[str], czas: str, nowy_stan: str) -> bool:
    """Zamyka albo zawęża oczekującą propozycję `rozstrzygnij_pytania` po nadpisaniu lub rozstrzygnięciu części pytań."""
    prop = _wiersz(r)
    stare = rids_propozycji(prop)
    if not stare or not do_usuniecia:
        db.execute("UPDATE agent_propozycje SET stan=?, zmieniono=? WHERE id=?", (nowy_stan, czas, prop["id"]))
        return True
    if not (set(stare) & do_usuniecia):
        return False
    pozostale = [x for x in stare if x not in do_usuniecia]
    if not pozostale:
        db.execute("UPDATE agent_propozycje SET stan=?, zmieniono=? WHERE id=?", (nowy_stan, czas, prop["id"]))
        return True
    dane = dict(prop["dane"])
    pola = dict(dane.get("pola") or {})
    for x in do_usuniecia:
        for pref in ("odp_", "wlasne_", "powod_"):
            pola.pop(f"{pref}{x}", None)
    dane["pola"] = pola
    if isinstance(dane.get("szczegoly_roz"), dict):
        szcz = {k: v for k, v in dane["szczegoly_roz"].items() if k not in do_usuniecia}
        if szcz:
            dane["szczegoly_roz"] = szcz
        else:
            dane.pop("szczegoly_roz", None)
    db.execute(
        "UPDATE agent_propozycje SET rozstrzygniecie_id=?, dane=?, zmieniono=? WHERE id=?",
        (",".join(pozostale), json.dumps(dane, ensure_ascii=False), czas, prop["id"]),
    )
    return True


def _teraz() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _wiersz(r) -> dict:
    try:
        dane = json.loads(r["dane"] or "{}")
    except (TypeError, ValueError):
        dane = {}
    return {
        "id": int(r["id"]),
        "czas": str(r["czas"]),
        "agent": str(r["agent"]),
        "autor": f"agent:{r['agent']}",
        "rodzaj": str(r["rodzaj"]),
        "tab": int(r["tab"]) if r["tab"] is not None else None,
        "wiersz": int(r["wiersz"]) if r["wiersz"] is not None else None,
        "rozstrzygniecie_id": str(r["rozstrzygniecie_id"] or ""),
        "dane": dane if isinstance(dane, dict) else {},
        "uzasadnienie": str(r["uzasadnienie"] or ""),
        "stan": str(r["stan"] or "oczekuje"),
        "zmieniono": str(r["zmieniono"] or ""),
    }


def _zastap_poprzednie(
    db, agent_nazwa: str, rodzaj: str, tab: int | None, wiersz: int | None, rid: str, dane: dict, czas: str
) -> None:
    """Zostawia co najwyżej jedną oczekującą propozycję na pytanie/ofertę i agenta (nowa zastępuje starą)."""
    if rodzaj == "rozstrzygnij" and tab is not None and wiersz is not None:
        db.execute(
            "UPDATE agent_propozycje SET stan='zastapiona', zmieniono=? "
            "WHERE stan='oczekuje' AND agent=? AND tab=? AND wiersz=? AND rodzaj='rozstrzygnij'",
            (czas, agent_nazwa, int(tab), int(wiersz)),
        )
        return
    if rodzaj == "rozstrzygnij_pytania" and tab is not None and wiersz is not None:
        nowe_rids = set(rids_propozycji({"rozstrzygniecie_id": rid, "dane": dane}))
        wiersze = db.execute(
            "SELECT * FROM agent_propozycje WHERE stan='oczekuje' AND agent=? AND tab=? AND wiersz=? AND rodzaj='rozstrzygnij_pytania'",
            (agent_nazwa, int(tab), int(wiersz)),
        ).fetchall()
        for r in wiersze:
            _usun_rids_z_wiersza(db, r, nowe_rids, czas, "zastapiona")
        return
    if rodzaj in RODZAJE_BAZY:
        if rodzaj in ("baza_zastap", "baza_usun") and dane.get("skrot"):
            wiersze = db.execute(
                "SELECT * FROM agent_propozycje WHERE stan='oczekuje' AND agent=? AND rodzaj IN ('baza_zastap', 'baza_usun')",
                (agent_nazwa,),
            ).fetchall()
            for r in wiersze:
                if _wiersz(r)["dane"].get("skrot") == dane["skrot"]:
                    db.execute("UPDATE agent_propozycje SET stan='zastapiona', zmieniono=? WHERE id=?", (czas, int(r["id"])))
        elif rodzaj == "baza_dodaj":
            wiersze = db.execute(
                "SELECT * FROM agent_propozycje WHERE stan='oczekuje' AND agent=? AND rodzaj='baza_dodaj'",
                (agent_nazwa,),
            ).fetchall()
            for r in wiersze:
                ds = _wiersz(r)["dane"]
                if ds.get("plik") == dane.get("plik") and ds.get("tresc") == dane.get("tresc"):
                    db.execute("UPDATE agent_propozycje SET stan='zastapiona', zmieniono=? WHERE id=?", (czas, int(r["id"])))
        return
    if rodzaj in RODZAJE_CYKLU:
        db.execute(
            "UPDATE agent_propozycje SET stan='zastapiona', zmieniono=? "
            "WHERE stan='oczekuje' AND agent=? AND rodzaj=?",
            (czas, agent_nazwa, rodzaj),
        )
        return
    if tab is not None and wiersz is not None:
        db.execute(
            "UPDATE agent_propozycje SET stan='zastapiona', zmieniono=? "
            "WHERE stan='oczekuje' AND agent=? AND tab=? AND wiersz=? "
            "AND rodzaj NOT IN ('rozstrzygnij', 'rozstrzygnij_pytania', 'baza_dodaj', 'baza_zastap', 'baza_usun')",
            (czas, agent_nazwa, int(tab), int(wiersz)),
        )


def dodaj(
    stan,
    agent_nazwa: str,
    rodzaj: str,
    dane: dict,
    uzasadnienie: str,
    *,
    tab: int | None = None,
    wiersz: int | None = None,
    rozstrzygniecie_id: str = "",
) -> dict:
    """Zapisuje oczekującą propozycję agenta (zastępując poprzednią oczekującą tego agenta dla tej samej pozycji)."""
    czas = _teraz()
    dane_sl = dict(dane or {})
    payload = json.dumps(dane_sl, ensure_ascii=False)
    rid = str(rozstrzygniecie_id or "").strip()
    uzas = " ".join(str(uzasadnienie or "").split())

    def _wstaw(db):
        _zastap_poprzednie(db, str(agent_nazwa), str(rodzaj), tab, wiersz, rid, dane_sl, czas)
        cur = db.execute(
            "INSERT INTO agent_propozycje "
            "(czas, agent, rodzaj, tab, wiersz, rozstrzygniecie_id, dane, uzasadnienie, stan, zmieniono) "
            "VALUES (?,?,?,?,?,?,?,?,'oczekuje',?)",
            (czas, str(agent_nazwa), str(rodzaj), tab, wiersz, rid, payload, uzas, czas),
        )
        db.commit()
        r = db.execute("SELECT * FROM agent_propozycje WHERE id=?", (cur.lastrowid,)).fetchone()
        return _wiersz(r)

    return stan.w_zamku(_wstaw)


def oczekujace(
    stan,
    *,
    tab: int | None = None,
    wiersz: int | None = None,
    tylko_baza: bool = False,
    tylko_cykl: bool = False,
    agent: str | None = None,
) -> list[dict]:
    """Oczekujące propozycje agenta (opcjonalnie dla jednej oferty, jednego agenta, zmian bazy albo cyklu)."""

    def _czytaj(db):
        try:
            warunki, param = ["stan='oczekuje'"], []
            if tylko_baza:
                warunki.append("rodzaj IN (?,?,?)")
                param.extend(RODZAJE_BAZY)
            elif tylko_cykl:
                warunki.append("rodzaj IN (?,?)")
                param.extend(RODZAJE_CYKLU)
            elif tab is not None and wiersz is not None:
                warunki.append("tab=? AND wiersz=?")
                param.extend((int(tab), int(wiersz)))
            if agent is not None:
                warunki.append("agent=?")
                param.append(str(agent))
            sql = f"SELECT * FROM agent_propozycje WHERE {' AND '.join(warunki)} ORDER BY id DESC"
            wiersze = db.execute(sql, param).fetchall()
        except sqlite3.OperationalError:
            return []
        return [_wiersz(r) for r in wiersze]

    return stan.w_zamku(_czytaj)


def pobierz(stan, prop_id: int) -> dict | None:
    """Zwraca propozycję o podanym `id` albo None."""

    def _czytaj(db):
        try:
            r = db.execute("SELECT * FROM agent_propozycje WHERE id=?", (int(prop_id),)).fetchone()
        except sqlite3.OperationalError:
            return None
        return _wiersz(r) if r else None

    return stan.w_zamku(_czytaj)


def oznacz(stan, prop_id: int, nowy_stan: str) -> bool:
    """Oznacza oczekującą propozycję jako `zastosowana` albo `odrzucona`."""
    czas = _teraz()

    def _zmien(db):
        cur = db.execute(
            "UPDATE agent_propozycje SET stan=?, zmieniono=? WHERE id=? AND stan='oczekuje'",
            (str(nowy_stan), czas, int(prop_id)),
        )
        db.commit()
        return cur.rowcount > 0

    return stan.w_zamku(_zmien)
