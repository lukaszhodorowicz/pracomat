"""Forma oferty czujki i wynik jednego portalu: słownik z kluczami magazynu (tytul, firma, url, job_id…) plus liczniki biegu.

Oferta to zwykły słownik tekstów o kluczach z `automat.magazyn_wspolne.POLA_CZUJKI` (plus `work_mode`, `kanal_url`),
więc trafia do `magazyn.dodaj_oferty` bez przemapowania. Portal bez numeru oferty (pracuj.pl) zostawia `job_id` pusty:
kluczem jest wtedy adres, tak jak w tabeli 624.
"""

from __future__ import annotations

import datetime as dt
import html
import re
from dataclasses import dataclass, field

from automat.magazyn_wspolne import klucz_oferty

POLA = (
    "tytul firma lokalizacja salary seniority employment_type posted url job_id opis "
    "applicants job_function industry work_mode kanal_url stawka_od stawka_do"
).split()


def oferta(portal: str, **pola) -> dict:
    """Oferta ze wszystkimi polami jako przycięty tekst (brak = pusty); `portal` zostaje w kluczu `portal`."""
    wynik = {k: "" for k in POLA}
    for k, v in pola.items():
        if k not in wynik:
            raise KeyError(f"nieznane pole oferty: {k}")
        tekst = (
            ", ".join(map(str, v))
            if isinstance(v, (list, tuple))
            else ("" if v is None else str(v))
        )
        wynik[k] = tekst.strip()
    wynik["portal"] = portal
    return wynik


def js_str(v) -> str:
    """Liczba albo brak tak, jak wypisuje je szablon JS w polu `salary` (null, 50000): zapis zgodny z wierszami z n8n."""
    if v is None:
        return "null"
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


def widelki(od, do, waluta: str, okres: str) -> str:
    """Pole `salary` agregatora: „od-do WALUTA/okres”, puste gdy brak obu granic (jak w węzłach n8n)."""
    return f"{js_str(od)}-{js_str(do)} {waluta}/{okres}" if (od or do) else ""


def klucz(o: dict) -> str:
    """Klucz do wykrywania dubli: `job_id`, a gdy go brak adres (jak w magazynie)."""
    return klucz_oferty(o)


def czysty_tekst(s) -> str:
    """HTML na zwykły tekst: bez znaczników, z rozwiniętymi znakami `&…;` i pojedynczymi spacjami."""
    return html.unescape(
        re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(s or "")))
    ).strip()


def do_ms(p) -> int | None:
    """Data jako milisekundy epoki: ISO (sama data = północ UTC) albo epoka w sekundach lub ms; None, gdy nie da się."""
    if p in (None, ""):
        return None
    s = str(p).strip()
    if re.fullmatch(r"\d{10,13}", s):
        return int(s) * 1000 if len(s) <= 10 else int(s)
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        try:
            d = dt.datetime.strptime(
                s, "%a, %d %b %Y %H:%M:%S %z"
            )  # data z RSS (pubDate)
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return int(d.timestamp() * 1000)


def data_iso(p) -> str:
    """Data jako RRRR-MM-DD (UTC); pusta dla pustej, oryginalny tekst gdy nie da się jej odczytać."""
    t = do_ms(p)
    if t is None:
        return "" if p in (None, "") else str(p)
    return dt.datetime.fromtimestamp(t / 1000, dt.timezone.utc).strftime("%Y-%m-%d")


@dataclass
class Wynik:
    """Co zebrał jeden portal w jednym biegu: oferty po filtrach portalu i liczniki do raportu."""

    portal: str
    oferty: list = field(
        default_factory=list
    )  # po filtrach portalu, przed porównaniem z magazynem
    pobrane: int = 0  # surowe oferty przejrzane na listach
    odrzucone: dict = field(default_factory=dict)  # powód → liczba
    bledy: list = field(default_factory=list)
    przerwany: bool = False  # blokada przerwała bieg portalu
    wstrzymany: bool = False  # bezpiecznik parsera: zapis tego portalu wstrzymany
    blad_magazynu: bool = False  # zapis do magazynu się nie powiódł (kod wyjścia 1, raport i pliki JSON powstają)
    alarmy: list = field(default_factory=list)  # teksty do `powiadomienie`
    nowe: list = field(
        default_factory=list
    )  # uzupełnia `uruchom`: oferty, których magazyn nie zna
    tabela: int = 625
    zapytania: int = 0  # zapytania HTTP wykonane przez ten portal w biegu (różnica liczników przed i po portalu)
    bledy_http: int = 0  # z nich zakończone błędem HTTP albo sieci
    blokady: int = 0  # z nich uznane za blokadę (ściana logowania)
    podsumowanie: str = ""  # opcjonalne jedno zdanie do dziennika (np. postęp rund LinkedIna)

    zatrzymany: str = ""  # powód limitu odmów LinkedIna: do końca cyklu nikt go już nie pyta
    probka: list = field(default_factory=list)  # (klucz, tytuł, podziały) ofert sprzed wspólnego filtra: słownik portali
    widziane: list = field(default_factory=list)  # oferty i karty sprzed lokalnego odsiewu źródła (słownik portali)

    def odrzuc(self, powod: str) -> None:
        self.odrzucone[powod] = self.odrzucone.get(powod, 0) + 1
