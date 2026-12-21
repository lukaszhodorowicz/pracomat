"""Zamykanie nieaktualnych propozycji agenta oraz ich stosowanie jednym kliknięciem w panelu."""

from __future__ import annotations

import sqlite3

from automat import baza_czytaj as bc, baza_zapis as bz, dane as dane_mod, koszyki_panel


def zamknij_dla_rozstrzygniec(
    stan, tab: int, wiersz: int, rids=(), *, pomin_id: int | None = None, nowy_stan: str = "nieaktualna"
) -> int:
    """Zamyka oczekujące propozycje dotyczące rozstrzygnięć, które zostały już rozwiązane."""
    if not hasattr(stan, "w_zamku"):
        return 0
    from automat import agent_propozycje as ap  # noqa: PLC0415

    zamkniete_rids = {str(x).strip() for x in (rids or ()) if str(x).strip()}
    czas = ap._teraz()

    def _zmien(db):
        try:
            wiersze = db.execute(
                "SELECT * FROM agent_propozycje WHERE stan='oczekuje' AND tab=? AND wiersz=? AND rodzaj IN ('rozstrzygnij', 'rozstrzygnij_pytania')",
                (int(tab), int(wiersz)),
            ).fetchall()
        except sqlite3.OperationalError:
            return 0
        ile = 0
        for r in wiersze:
            if pomin_id is not None and int(r["id"]) == int(pomin_id):
                continue
            if r["rodzaj"] == "rozstrzygnij":
                r_rids = set(ap.rids_propozycji(ap._wiersz(r)))
                if not zamkniete_rids or not r_rids or (r_rids & zamkniete_rids):
                    db.execute("UPDATE agent_propozycje SET stan=?, zmieniono=? WHERE id=?", (nowy_stan, czas, int(r["id"])))
                    ile += 1
            elif ap._usun_rids_z_wiersza(db, r, zamkniete_rids, czas, nowy_stan):
                ile += 1
        if ile:
            db.commit()
        return ile

    return stan.w_zamku(_zmien)


def zamknij_dla_oferty(
    stan,
    tab: int,
    wiersz: int,
    *,
    z_pytaniami: bool = False,
    rodzaje: tuple[str, ...] | None = None,
    pomin_id: int | None = None,
    nowy_stan: str = "nieaktualna",
) -> int:
    """Zamyka nieaktualne propozycje dla oferty (np. po zmianie stanu oferty albo zapisaniu linku)."""
    if not hasattr(stan, "w_zamku"):
        return 0
    from automat import agent_propozycje as ap  # noqa: PLC0415

    czas = ap._teraz()

    def _zmien(db):
        try:
            warunki, param = ["stan='oczekuje'", "tab=?", "wiersz=?"], [int(tab), int(wiersz)]
            if pomin_id is not None:
                warunki.append("id<>?")
                param.append(int(pomin_id))
            if rodzaje is not None:
                znaki = ",".join("?" for _ in rodzaje)
                warunki.append(f"rodzaj IN ({znaki})")
                param.extend(rodzaje)
            elif not z_pytaniami:
                warunki.append("rodzaj<>'rozstrzygnij_pytania'")
            filtr = " AND ".join(warunki)
            if not db.execute(f"SELECT 1 FROM agent_propozycje WHERE {filtr} LIMIT 1", param).fetchone():
                return 0
            cur = db.execute(f"UPDATE agent_propozycje SET stan=?, zmieniono=? WHERE {filtr}", [nowy_stan, czas, *param])
            db.commit()
            return cur.rowcount
        except sqlite3.OperationalError:
            return 0

    return stan.w_zamku(_zmien)


def zamknij_dla_skrotu_bazy(stan, skrot: str, *, pomin_id: int | None = None, nowy_stan: str = "nieaktualna") -> int:
    """Zamyka pozostałe propozycje `baza_zastap`/`baza_usun` wskazujące na zmieniony już skrót linii."""
    if not (skrot and hasattr(stan, "w_zamku")):
        return 0
    from automat import agent_propozycje as ap  # noqa: PLC0415

    czas = ap._teraz()

    def _zmien(db):
        try:
            wiersze = db.execute(
                "SELECT * FROM agent_propozycje WHERE stan='oczekuje' AND rodzaj IN ('baza_zastap', 'baza_usun')"
            ).fetchall()
        except sqlite3.OperationalError:
            return 0
        ile = 0
        for r in wiersze:
            if pomin_id is not None and int(r["id"]) == int(pomin_id):
                continue
            if ap._wiersz(r)["dane"].get("skrot") == skrot:
                db.execute("UPDATE agent_propozycje SET stan=?, zmieniono=? WHERE id=?", (nowy_stan, czas, int(r["id"])))
                ile += 1
        if ile:
            db.commit()
        return ile

    return stan.w_zamku(_zmien)


def zamknij_dla_cyklu(stan, *, pomin_id: int | None = None, nowy_stan: str = "nieaktualna") -> int:
    """Zamyka oczekujące propozycje `uruchom_cykl` (np. po uruchomieniu cyklu)."""
    if not hasattr(stan, "w_zamku"):
        return 0
    from automat import agent_propozycje as ap  # noqa: PLC0415

    czas = ap._teraz()

    def _zmien(db):
        try:
            warunki, param = ["stan='oczekuje'", "rodzaj='uruchom_cykl'"], []
            if pomin_id is not None:
                warunki.append("id<>?")
                param.append(int(pomin_id))
            cur = db.execute(
                f"UPDATE agent_propozycje SET stan=?, zmieniono=? WHERE {' AND '.join(warunki)}",
                [nowy_stan, czas, *param],
            )
            if cur.rowcount:
                db.commit()
            return cur.rowcount
        except sqlite3.OperationalError:
            return 0

    return stan.w_zamku(_zmien)


def _oznacz_zastosowana(stan, prop_id: int) -> None:
    from automat import agent_propozycje as ap  # noqa: PLC0415

    czas = ap._teraz()

    def _zmien(db):
        db.execute(
            "UPDATE agent_propozycje SET stan='zastosowana', zmieniono=? WHERE id=? AND stan IN ('oczekuje', 'nieaktualna')",
            (czas, int(prop_id)),
        )
        db.commit()

    stan.w_zamku(_zmien)


def zastosuj(kon, magazyn, stan, prop_id: int, *, dzis=None) -> tuple[int, str]:
    """Stosuje oczekującą propozycję agenta przez te same funkcje co panel i zamyka pozostałe propozycje do tej pozycji."""
    from automat import agent_propozycje as ap  # noqa: PLC0415

    prop = ap.pobierz(stan, prop_id)
    if prop is None or prop["stan"] != "oczekuje":
        return 409, "ta propozycja agenta nie czeka już na zastosowanie"
    rodzaj, kto, uzas, d = prop["rodzaj"], prop["autor"], prop["uzasadnienie"], prop["dane"]

    if rodzaj == "ponow_triaz":
        from automat import ponow_triaz  # noqa: PLC0415

        kod, odp = ponow_triaz.uruchom(kon, stan, d["oferty"])
        if kod == 202:
            ap.oznacz(stan, prop["id"], "zastosowana")
            stan.dziennik(rodzaj, powod=odp["bieg_id"], zrodlo=kto, uzasadnienie=uzas)
            return 303, "ok"
        return kod, odp["blad"]

    if rodzaj == "uruchom_cykl":
        from automat import api_agenta_cykl  # noqa: PLC0415

        kod, kom = api_agenta_cykl.uruchom_z_propozycji(kon, stan, kto, uzas)
        if kod == 303:
            ap.oznacz(stan, prop["id"], "zastosowana")
            zamknij_dla_cyklu(stan, pomin_id=prop["id"])
        return kod, kom

    if rodzaj in ap.RODZAJE_BAZY:
        katalog = dane_mod.katalog(kon["sciezki"], kon["sciezki.repo"])
        try:
            if rodzaj == "baza_dodaj":
                bz.dodaj(
                    katalog, d["plik"], d["tresc"], znacznik=d.get("znacznik", ""), zrodlo=d.get("zrodlo") or kto,
                    sekcja=d.get("sekcja"), tytul=d.get("tytul"), kto=kto, uzasadnienie=uzas,
                    decyzja_id=d.get("decyzja_id", ""), oferta=d.get("oferta", ""),
                )
            elif rodzaj == "baza_zastap":
                bz.zastap(
                    katalog, d["skrot"], d["tresc"], znacznik=d.get("znacznik"), zrodlo=d.get("zrodlo") or kto,
                    kto=kto, uzasadnienie=uzas, decyzja_id=d.get("decyzja_id", ""), oferta=d.get("oferta", ""),
                )
            elif rodzaj == "baza_usun":
                bz.usun(
                    katalog, d["skrot"], kto=kto, uzasadnienie=uzas,
                    decyzja_id=d.get("decyzja_id", ""), oferta=d.get("oferta", ""),
                )
        except bz.KonfliktZapisu as e:
            return 409, str(e)
        except (bz.BladZapisu, bc.BladBazy, KeyError) as e:
            return 400, str(e)
        ap.oznacz(stan, prop["id"], "zastosowana")
        if rodzaj in ("baza_zastap", "baza_usun") and d.get("skrot"):
            zamknij_dla_skrotu_bazy(stan, str(d["skrot"]), pomin_id=prop["id"])
        koszyki_panel.po_zmianie_bazy(kon)
        return 303, "ok"

    from automat import serwer_strony  # noqa: PLC0415 — wspólna logika kliknięć

    pola = {**(d.get("pola") or {}), "akcja": rodzaj, "tab": str(prop["tab"]), "wiersz": str(prop["wiersz"])}
    kod, kom = serwer_strony.obsluz_klik(
        kon, magazyn, stan, pola, dzis=dzis, kto=kto, uzasadnienie=uzas,
        sprawdz_znacznik=False, szczegoly_roz=d.get("szczegoly_roz"),
    )
    if kod == 303:
        _oznacz_zastosowana(stan, prop["id"])
        if rodzaj == "rozstrzygnij_pytania":
            zamknij_dla_rozstrzygniec(stan, prop["tab"], prop["wiersz"], ap.rids_propozycji(prop), pomin_id=prop["id"])
        elif rodzaj == "zapisz_link_wysylki":
            zamknij_dla_oferty(stan, prop["tab"], prop["wiersz"], rodzaje=("zapisz_link_wysylki",), pomin_id=prop["id"])
        else:
            zamknij_dla_oferty(stan, prop["tab"], prop["wiersz"], z_pytaniami=(rodzaj == "odrzuc"), pomin_id=prop["id"])
    return kod, kom


def obsluz_klik(kon, magazyn, stan, akcja: str, pola: dict, *, dzis=None) -> tuple[int, str]:
    """Obsługuje kliknięcia `zastosuj_propozycje_agenta` i `odrzuc_propozycje_agenta`."""
    from automat import agent_propozycje as ap  # noqa: PLC0415

    try:
        prop_id = int(pola.get("propozycja_id", ""))
    except ValueError:
        return 400, "zły numer propozycji agenta"
    if akcja == "zastosuj_propozycje_agenta":
        return zastosuj(kon, magazyn, stan, prop_id, dzis=dzis)
    return (303, "ok") if ap.oznacz(stan, prop_id, "odrzucona") else (409, "ta propozycja agenta nie czeka już na decyzję")
