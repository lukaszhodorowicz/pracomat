"""Agregacja kosztów na potrzeby ekranu Automat."""

from decimal import ROUND_HALF_UP, Decimal

from automat.konfiguracja import modele_plik  # udostępnia moduły modeli z vps/
from model_cennik import CENNIK, CENNIK_DLUGI

ETAPY = (
    ("Odsiew ofert", "Wstępny odsiew ogłoszeń.", ("odsiew", "odsiew_prosty", "odsiew_agent")),
    ("Wybór i ocena dopasowania", "Wybór ofert, ocena dopasowania i sprawdzanie firmy.",
     ("ocena", "ocena_wymogow", "wybor", "research", "oferta")),
    ("Pisanie CV", "Przygotowanie dokumentów i formularzy.", ()),
    ("Kontrola jakości CV", "Sprawdzenie jakości i zgodności dokumentów.", ("weryfikacja", "filtry")),
    ("Baza faktów", "Wyciąganie i aktualizacja faktów.", ("baza_wyciag", "baza_pytania", "baza_odpowiedz")),
    ("Asystent", "Odpowiedzi Asystenta.", ("agent_oferty",)),
    ("Koszyki umiejętności", "Układanie umiejętności w koszyki i ich porządkowanie.",
     ("baza_koszyki", "baza_koszyki_porzadek")),
)
GRUPA = {krok: nr for nr, (_, _, kroki) in enumerate(ETAPY) for krok in kroki}

WARUNEK_WYWOLANIA = "(model <> '' OR usd > 0 OR we > 0 OR we_cache_odczyt > 0 OR we_cache_zapis > 0 OR wy > 0)"


def pln(kwota_usd: float, kurs: Decimal) -> str:
    kwota = (Decimal(str(kwota_usd)) * kurs).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{kwota:,.2f}".replace(",", " ").replace(".", ",") + " zł"


def opis_kursu(notowanie: tuple[Decimal, str] | None) -> str:
    if notowanie is None:
        return "Brak kursu NBP."
    kurs, data = notowanie
    return f"Średni kurs USD z tabeli A NBP z {data}: {str(kurs).replace('.', ',')} zł/USD."


def koszty_okno(db, od: str) -> dict:
    odsiew = db.execute(
        "SELECT COALESCE(SUM(usd), 0) FROM cykle WHERE substr(czas,1,10) >= ? AND usd > 0",
        (od,),
    ).fetchone()[0]
    wiersze = [
        dict(etap=etykieta, opis=opis, modele=set(), wywolania=0, we=0, odczyt=0, usd=0.0)
        for etykieta, opis, _ in ETAPY
    ]
    wiersze[0]["usd"] = odsiew
    oszczednosc, znane_odczyty = 0.0, False
    for r in db.execute(
        "SELECT krok, model, we, we_cache_odczyt, we_cache_zapis, usd FROM kroki "
        f"WHERE substr(koniec,1,10) >= ? AND {WARUNEK_WYWOLANIA}",
        (od,),
    ):
        etap = wiersze[GRUPA.get(r["krok"], 2)]
        model = r["model"]
        odczyt = r["we_cache_odczyt"]
        wejscie = r["we"] + odczyt + r["we_cache_zapis"]
        if model:
            etap["modele"].add(model)
        etap["wywolania"] += 1
        etap["we"] += wejscie
        etap["odczyt"] += odczyt
        etap["usd"] += r["usd"]
        stawki = CENNIK.get(model)
        if stawki is not None and odczyt:
            prog, dlugi = CENNIK_DLUGI.get(model, (None, None))
            if prog is not None and wejscie > prog:
                stawki = dlugi
            znane_odczyty = True
            oszczednosc += odczyt * (stawki[0] - stawki[3]) / 1_000_000

    we = sum(w["we"] for w in wiersze)
    odczyt = sum(w["odczyt"] for w in wiersze)
    wywolania = sum(w["wywolania"] for w in wiersze)
    for w in wiersze:
        w["model"] = ", ".join(sorted(w["modele"]))
        w["cache_pct"] = round(w["odczyt"] / w["we"] * 100) if w["we"] else None
        w["wywolania"] = w["wywolania"] or None
    return {
        "wiersze": wiersze if wywolania or odsiew else [],
        "razem_usd": sum(w["usd"] for w in wiersze),
        "wywolania_razem": wywolania,
        "rozbicie_usd": (
            wiersze[0]["usd"] + wiersze[1]["usd"],
            wiersze[2]["usd"] + wiersze[3]["usd"],
            sum(w["usd"] for w in wiersze[4:]),
        ),
        "we_odczyt": odczyt,
        "we_razem": we,
        "cache_pct": round(odczyt / we * 100) if we else None,
        "oszczednosc_usd": oszczednosc if znane_odczyty or (we and not odczyt) else None,
    }
