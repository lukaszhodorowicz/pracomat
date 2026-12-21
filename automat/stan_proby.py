"""Granica próby potoku w historii kroków danej oferty."""

W_TOKU = ("WYBRANA", "ZWIAD", "CV_W_TOKU")
_STANY = ", ".join(f"'{stan}'" for stan in W_TOKU)

# Zmiana stanu i granica próby trafiają do bazy w tej samej operacji.
SCHEMAT = f"""
CREATE TABLE IF NOT EXISTS proby_potoku (
    tab INTEGER NOT NULL, wiersz INTEGER NOT NULL, ostatni_krok INTEGER NOT NULL,
    PRIMARY KEY (tab, wiersz)
);
CREATE TRIGGER IF NOT EXISTS proby_potoku_start AFTER UPDATE OF stan ON aplikacje
WHEN NEW.stan IN ({_STANY}) AND OLD.stan NOT IN ({_STANY})
BEGIN
    INSERT INTO proby_potoku (tab, wiersz, ostatni_krok)
    VALUES (NEW.tab, NEW.wiersz, (
        SELECT COALESCE(MAX(id), 0) FROM kroki WHERE tab=NEW.tab AND wiersz=NEW.wiersz
    ))
    ON CONFLICT(tab, wiersz) DO UPDATE SET ostatni_krok=excluded.ostatni_krok;
END;
"""


def granica(stan, tab: int, wiersz: int) -> int | None:
    def odczytaj(db):
        # Starsza baza otwarta w trybie tylko do odczytu może nie mieć tabeli.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='proby_potoku'").fetchone():
            return None
        r = db.execute("SELECT ostatni_krok FROM proby_potoku WHERE tab=? AND wiersz=?", (tab, wiersz)).fetchone()
        return r["ostatni_krok"] if r else None

    return stan.w_zamku(odczytaj)
