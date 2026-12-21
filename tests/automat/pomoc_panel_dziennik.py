"""Dziennik próbny panelu: dwa cykle z krokami i liczbami sześciu portali (dla `pomoc_panel.swiat`)."""

import datetime

from automat import dziennik


def zasiej(s, dzis: datetime.date) -> None:
    """Zakłada tabele dziennika w bazie `s` i wpisuje dwa dzisiejsze cykle z liczbami portali."""
    s.db.executescript(dziennik.SCHEMAT)
    czas = (
        datetime.datetime.combine(dzis, datetime.time(9, 52))
        .astimezone()
        .isoformat(timespec="seconds")
    )
    for i, kroki in enumerate(
        (("ok", "ok", "ok", "ok", "ok"), ("ostrzezenie", "ok", "ok", "pominiety", "ok"))
    ):
        cykl = f"{dzis.isoformat()}T0{8 + i}:52:03+01:00"
        for krok, status in zip(
            ("czujka", "odsiew", "wybor", "potok", "strona"), kroki
        ):
            dziennik.zapisz_krok(
                s.db,
                {
                    "cykl": cykl,
                    "czas": czas if i else cykl,
                    "krok": krok,
                    "status": status,
                    "kod": 0,
                    "czas_s": 3.0,
                    "uwagi": "nowych ofert: 42" if krok == "czujka" else "",
                },
            )
        dziennik.zapisz_portale(
            s.db,
            cykl,
            czas,
            [
                {
                    "portal": "linkedin",
                    "tabela": 625,
                    "pobrane": 90,
                    "po_filtrach": 30,
                    "nowe": 18 - 5 * i,
                    "zapytania": 12,
                    "bledy_http": 0,
                    "blokady": 0,
                },
                {
                    "portal": "pracuj",
                    "tabela": 624,
                    "pobrane": 30,
                    "po_filtrach": 12,
                    "nowe": 9,
                    "zapytania": 5,
                    "bledy_http": 0,
                    "blokady": 0,
                },
                {
                    "portal": "justjoin",
                    "tabela": 625,
                    "pobrane": 20,
                    "po_filtrach": 8,
                    "nowe": 6,
                    "zapytania": 3,
                    "bledy_http": 0,
                    "blokady": 0,
                },
                {
                    "portal": "nofluffjobs",
                    "tabela": 625,
                    "pobrane": 15,
                    "po_filtrach": 6,
                    "nowe": 4,
                    "zapytania": 3,
                    "bledy_http": 1,
                    "blokady": 0,
                    "bledy": ["503 NoFluffJobs"],
                },
                {
                    "portal": "himalayas",
                    "tabela": 625,
                    "pobrane": 0,
                    "po_filtrach": 0,
                    "nowe": 0,
                    "zapytania": 2,
                    "bledy_http": 2,
                    "blokady": 0,
                },
                {
                    "portal": "jobicy",
                    "tabela": 625,
                    "pobrane": 5,
                    "po_filtrach": 2,
                    "nowe": 5,
                    "zapytania": 1,
                    "bledy_http": 0,
                    "blokady": 0,
                },
            ],
        )
