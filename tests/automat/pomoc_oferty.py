"""Magazyn ofert SQLite do testów nowego ekranu „Oferty”: kilka ofert z różnych portali i dni oraz 60 ofert do stronicowania.

`zasiej(kon, katalog, dzis)` przestawia konfigurację na magazyn SQLite w katalogu tymczasowym i wpisuje oferty.
Nic nie dotyka prawdziwych danych.
"""

import datetime

import pomoc  # noqa: F401 — ścieżka repozytorium przed importem automatu
from automat.magazyn_sqlite import MagazynSqlite  # noqa: E402

OPIS_GAMMA = (
    "Specjalista ds. Automatyzacji AI Pracodawca: Firma Gamma Twój zakres obowiązków: "
    "tworzenie aplikacji · pisanie <script>alert(1)</script> skryptów · wdrażanie AI"
    "\n\n[DOCIĄGNIĘTE 3b 2026-11-07, próba 1]: Nie, ta rola nie jest w pełni zdalna."
)


def _o(id_, tytul, firma, zrodlo, pobrano, **kw) -> dict:
    portal = zrodlo.split(":")[1]
    o = {
        "id": id_,
        "tytul": tytul,
        "firma": firma,
        "zrodlo": zrodlo,
        "pobrano": pobrano,
        "url": f"https://{portal}.example.test/{id_}",
        "lokalizacja": "Warszawa",
        "work_mode": "Praca zdalna",
        "salary": "",
        "triaz": "KANDYDAT",
        "opis": "",
    }
    o.update(kw)
    return o


def oferty(dzis: datetime.date) -> dict:
    """{tabela: [oferty]}: Firma Gamma 624/77 z 9.11 na pracuj.pl, trzy oferty LinkedIna z dziś i 60 starszych do stronicowania."""
    d = dzis.isoformat()
    t625 = [
        _o(
            900,
            "Retail Manager",
            "Sklep Beta",
            "czujka:linkedin",
            f"{d}T08:00:00Z",
            triaz="ODRZUC",
            status="ODRZUCONE 2026-11-10 (auto)",
        ),
        _o(
            901,
            "Data&AI Lead",
            "Gamma",
            "czujka:linkedin",
            f"{d}T08:01:00Z",
            triaz="DO_POTWIERDZENIA",
            salary="20 000 PLN",
        ),
        _o(902, "AI Specialist", "Delta Łódź", "czujka:linkedin", f"{d}T08:02:00Z"),
        _o(903, "Growth Marketer", "Wyslana Sp", "czujka:linkedin", "2026-11-08T08:00:00Z", status="WYSŁANE 2026-05-02"),
        _o(904, "Brand Marketer", "Odrzucona Sp", "czujka:linkedin", "2026-11-08T08:01:00Z",
           status="ODRZUCONE 2026-05-03 (decyzja właściciela: strona, inny powód)"),
    ]
    t625 += [
        _o(
            1000 + n,
            f"Kierownik projektu {n}",
            f"Firma {n}",
            "czujka:euremotejobs",
            f"2026-10-0{1 + n % 9}T10:{n:02d}:00Z",
        )
        for n in range(60)
    ]
    t624 = [
        _o(
            77,
            "Specjalista ds. Automatyzacji AI",
            "Firma Gamma Centrum Usług Wspólnych",
            "czujka:pracuj",
            "2026-11-09T15:06:20.168702Z",
            lokalizacja="Wrocław",
            opis=OPIS_GAMMA,
        ),
    ]
    return {625: t625, 624: t624}


def zasiej_swiat(kon, katalog, dzis: datetime.date) -> None:
    """Magazyn SQLite z ofertami świata panelu (`pomoc_panel.swiat`): aplikacje i oferty ostatniego biegu, znalezione dziś."""
    from automat import stan as st

    s = st.Stan(kon["sciezki.stan_db"])
    bieg = s.ostatni_bieg()["wynik"]
    oferty = {(a["tab"], a["wiersz"]): {"id": a["wiersz"], "tytul": a["tytul"], "firma": a["firma"], "url": a["url"]}
              for a in s.db.execute("SELECT * FROM aplikacje")}
    for klucz in ("kolejka", "pominiete", "do_potwierdzenia"):
        for o in bieg[klucz]:
            oferty[(o["tab"], o["id"])] = {k: o.get(k, "") for k in ("id", "tytul", "firma", "url", "lokalizacja")}
    s.zamknij()
    kon.dane["magazyn"] = "sqlite"
    kon.dane["sqlite"] = {"plik": str(katalog / "oferty.db"), "tabele": [625, 624]}
    m = MagazynSqlite(kon)
    m.wstaw(625, [{**o, "pobrano": f"{dzis.isoformat()}T09:00:00Z", "triaz": "KANDYDAT"} for o in oferty.values()],
            zachowaj_id=True)
    m.zamknij()


def zasiej(kon, katalog, dzis: datetime.date) -> None:
    kon.dane["magazyn"] = "sqlite"
    kon.dane["sqlite"] = {"plik": str(katalog / "oferty.db"), "tabele": [625, 624]}
    m = MagazynSqlite(kon)
    for tab, lista in oferty(dzis).items():
        m.wstaw(tab, lista, zachowaj_id=True)
    m.zamknij()
