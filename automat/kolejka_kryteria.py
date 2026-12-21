"""Kryteria kolejności i świeżości wierszy w kolejce ofert."""

import datetime
import re

DOMYSLNE = {
    "priorytety_triazu": ["SZKOLENIE_AI", "KANDYDAT"],
    "werdykty_bez_progu": ["SZKOLENIE_AI"],
    "sortowanie": "publikacja",
    "bez_daty": "dopusc",
}
BRAMKI_KANALU = (
    ("brak_adresu", "Brak adresu formularza"),
    ("nieznany", "Nieznany system"),
    ("logowanie", "System wymaga logowania"),
    ("niezaliczony", "System jeszcze niezaliczony"),
)
DOMYSLNE_BRAMKI = {"poziom_1": [], "poziom_2": [], "poziom_3": [k for k, _ in BRAMKI_KANALU]}
DATA = re.compile(r"\d{4}-\d{2}-\d{2}")


def ocena(o: dict) -> float:
    """Liczba z oceny wstępnej lub -1, gdy jej brak."""
    wartosc = o.get("ocena")
    if isinstance(wartosc, (int, float)):
        return float(wartosc)
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%", str(wartosc or ""))
    return float(m.group(1).replace(",", ".")) if m else -1.0


def data_publikacji(o: dict) -> str:
    """Data publikacji z rezerwą do daty pobrania."""
    p = str(o.get("posted") or "").strip()[:10]
    return p if DATA.fullmatch(p) else str(o.get("pobrano") or "")[:10]


def w_oknie(o: dict, dni: int, dzis: datetime.date, bez_daty=DOMYSLNE["bez_daty"]) -> bool:
    """Decyzja o świeżości wiersza, również bez daty."""
    data = data_publikacji(o)
    if not DATA.fullmatch(data):
        return bez_daty == "dopusc"
    return datetime.date.fromisoformat(data) >= dzis - datetime.timedelta(days=dni - 1)


def klucz_sortu(o: dict, tryb=DOMYSLNE["sortowanie"]) -> tuple:
    """Porządek malejący według wybranej miary, z datą jako rozstrzygnięciem remisu."""
    daty = data_publikacji(o), str(o.get("pobrano") or "")[:19]
    if tryb == "ocena":
        return (ocena(o), *daty)
    if tryb == "pobranie":
        return daty[::-1]
    return daty


def grupa(o: dict, progi: list, bez_progu=DOMYSLNE["werdykty_bez_progu"]) -> int:
    """Wyjątek, próg górny, próg dolny albo poniżej progów."""
    if o["triaz"] in bez_progu:
        return 0
    s = ocena(o)
    if s >= progi[0]:
        return 1
    return 2 if s >= progi[1] else 3


def kolejnosc(oferty: list, progi: list, *,
              priorytety=DOMYSLNE["priorytety_triazu"], bez_progu=DOMYSLNE["werdykty_bez_progu"],
              sortowanie=DOMYSLNE["sortowanie"]) -> list:
    """Najpierw priorytety werdyktów, potem pasma progów i sortowanie wewnątrz pasma."""
    rangi = {werdykt: i for i, werdykt in enumerate(priorytety)}
    wg_daty = sorted(oferty, key=lambda o: klucz_sortu(o, sortowanie), reverse=True)
    return sorted(wg_daty, key=lambda o: (rangi.get(o["triaz"], len(rangi)), grupa(o, progi, bez_progu)))
