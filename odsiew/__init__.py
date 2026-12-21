"""Nocny odsiew ofert cv-match jako pakiet: dociąganie opisów, worek DO_POTWIERDZENIA, triaż, ocena, zwiad kanału, koszty, raport.

Uruchomienie: `python3 -m odsiew.uruchom --config <odsiew.toml> [--na-sucho] [--limit N]`.
Wejście i wyjście przez automat/magazyn (SQLite domyślnie, Baserow przełącznikiem), model przez
jedną bramę vps/model.py. Logika werdyktów przeniesiona bez zmian z vps/odsiew-nocny.py
(faza 3 planu .agent/plany/2026-11-06-automat-bez-n8n.md).
"""


def log(msg):
    """Jedna linia dziennika biegu na standardowe wyjście (od razu, bez buforowania)."""
    print(msg, flush=True)
