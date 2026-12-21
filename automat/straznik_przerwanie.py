"""Trwały wynik kroku, którego proces potoku już nie może zapisać."""

from datetime import datetime

from automat import agent_zdarzenia

POWOD = "Proces potoku został przerwany"


def przygotuj_baze(db) -> None:
    def ma_bieg():
        return any(r["name"] == "bieg" for r in db.execute("PRAGMA table_info(straznik_krokow)"))

    if not ma_bieg():
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not ma_bieg():
                db.execute("ALTER TABLE straznik_krokow ADD COLUMN bieg TEXT NOT NULL DEFAULT ''")


def zapisz(db, krok, teraz: datetime) -> None:
    tab, wiersz = krok["tab"], krok["wiersz"]
    poczatek, ident = krok["od_kiedy"], krok["ident"]
    bieg = krok["bieg"] if "bieg" in krok.keys() else ""
    if not bieg:
        # Znaczniki zapisane przed migracją nie zawierały identyfikatora biegu.
        poprzedni = db.execute(
            "SELECT bieg FROM kroki WHERE tab=? AND wiersz=? ORDER BY id DESC LIMIT 1", (tab, wiersz),
        ).fetchone()
        bieg = poprzedni["bieg"] if poprzedni else poczatek
    koniec = teraz.astimezone().isoformat(timespec="seconds")
    czas_s = round(max(0, (teraz - datetime.fromisoformat(poczatek)).total_seconds()), 1)
    db.execute(
        "INSERT INTO kroki (tab, wiersz, bieg, krok, poczatek, koniec, czas_s, wynik, powod) "
        "VALUES (?,?,?,?,?,?,?,'stop',?)",
        (tab, wiersz, bieg, krok["krok"], poczatek, koniec, czas_s, POWOD),
    )
    db.execute("DELETE FROM podkroki WHERE ident=?", (ident,))
    agent_zdarzenia.wstaw(db, koniec, "postep_oferty", tab, wiersz, {
        "krok": krok["krok"], "bieg_kroku": ident, "stan": "koniec",
        "wynik": "stop", "od_kiedy": poczatek, "powod": POWOD,
    })
