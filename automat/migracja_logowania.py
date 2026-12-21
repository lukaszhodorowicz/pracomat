"""Jednorazowe wznowienie ofert zatrzymanych z powodu wylogowania z ChatGPT."""

MIGRACJA = "cv-match-69"
POWOD = "Oferta czeka na wznowienie po wylogowaniu z ChatGPT."


def przywroc(db, *, zatrzymana, cv_w_toku, czas, poziom):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM migracje WHERE nazwa=?", (MIGRACJA,)).fetchone():
            return
        oferty = db.execute(
            "UPDATE aplikacje SET stan=?, powod=?, zmieniono=? "
            "WHERE stan=? AND powod LIKE '%not logged in%' RETURNING tab, wiersz, zrodlo",
            (cv_w_toku, POWOD, czas, zatrzymana),
        ).fetchall()
        db.executemany(
            "INSERT INTO decyzje (czas, tab, wiersz, akcja, z_stanu, do_stanu, powod, zrodlo, poziom) "
            "VALUES (?, ?, ?, 'przejscie', ?, ?, ?, ?, ?)",
            [(czas, o["tab"], o["wiersz"], zatrzymana, cv_w_toku, POWOD, o["zrodlo"], poziom) for o in oferty],
        )
        db.execute("INSERT INTO migracje (nazwa) VALUES (?)", (MIGRACJA,))
