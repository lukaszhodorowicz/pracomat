"""Wynik wyboru widoczny w panelu jeszcze w trakcie cyklu: ostatni bieg z dopisanymi ofertami, które już przeszły wybór.

Dopisywanie nie zabiera nic z ostatniego biegu: oferta czekająca na decyzję właściciela nie znika na czas cyklu.
Pełną kolejkę z powodami pominięć zapisuje krok `wybor`, a wynik pośredni jest wtedy usuwany.
"""

from __future__ import annotations

PUSTY = {"kolejka": [], "pominiete": [], "do_potwierdzenia": [], "nieocenione": [], "masowi": [], "liczby": {"powody": {}}}
LISTY = ("pominiete", "do_potwierdzenia", "nieocenione")


def _klucz(o: dict) -> tuple:
    return o["tab"], o["id"]


class BiegWTrakcie:
    """Jeden wiersz tabeli `biegi` na cykl, podmieniany przy każdej nowej ofercie."""

    def __init__(self):
        self.ident: int | None = None

    def dopisz(self, stan, wynik: dict, gotowe: list[dict]) -> None:
        ostatni = (stan.ostatni_bieg() or {}).get("wynik") or {}
        bylo = {**PUSTY, **ostatni}
        znane = {_klucz(o) for o in bylo["kolejka"]}
        nowe = [o for o in gotowe if _klucz(o) not in znane]
        if not nowe:
            return
        klucze = {_klucz(o) for o in nowe}
        zlozony = {**bylo, "data": wynik["data"], "poziom": wynik["poziom"], "kolejka": [*bylo["kolejka"], *nowe]}
        zlozony.update({n: [o for o in bylo[n] if _klucz(o) not in klucze] for n in LISTY})
        zlozony["liczby"] = {**bylo["liczby"], "kolejka": len(zlozony["kolejka"]), "pominiete": len(zlozony["pominiete"])}
        poprzedni = self.ident
        stan.zapisz_bieg(zlozony)
        self.ident = stan.w_zamku(lambda db: db.execute("SELECT MAX(id) FROM biegi").fetchone()[0])
        if poprzedni is not None:
            self._usun(stan, poprzedni)

    def usun_zastapiony(self, stan) -> None:
        if stan.w_zamku(lambda db: db.execute("SELECT 1 FROM biegi WHERE id>?", (self.ident,)).fetchone()):
            self._usun(stan, self.ident)
            self.ident = None

    @staticmethod
    def _usun(stan, ident: int) -> None:
        def usun(db):
            db.execute("DELETE FROM biegi WHERE id=?", (ident,))
            db.commit()

        stan.w_zamku(usun)
