"""Równoległy bieg czujki: LinkedIn w jednym wątku, pozostałe portale w drugim, każdy z własnym klientem `Http`.

Moduł wydzielony z `czujka/uruchom.py`, żeby zachować czytelność i limit 300 linii na plik.
Każdy wątek ma własny budżet czasu, pośrednika, liczniki HTTP i filtrację agregatorów (dedup tytuł + firma liczony na
bieżąco w kolejności `kolejnosc_zrodel`, także wobec ofert zapisanych wcześniej w tym samym biegu). Błąd kodu, filtra albo
zapisu do magazynu w jednym portalu trafia do jego `Wynik` (`bledy`, `blad_magazynu`), a kolejne portale idą dalej.
"""

from __future__ import annotations

import contextvars
import datetime as dt
import threading

from automat.magazyn import BladMagazynu
from czujka import zapis
from czujka.filtry import filtruj_agregatory
from czujka.http import Http
from czujka.kontekst import Kontekst
from czujka.oferta import Wynik
from czujka.slownik import probka_wyniku
from czujka.zrodla import AGREGATORY, PORTALE


def budzet_biegu(
    nazwa: str,
    uplynelo_s: float,
    *,
    limit_linkedin_s: float | None = None,
    limit_calosci_s: float | None = None,
) -> float | None:
    """Sekundy dla portalu z argumentów biegu (`None` = bez limitu); poza LinkedInem obowiązuje wyłącznie limit całości."""
    portalu = float(limit_linkedin_s) if nazwa == "linkedin" and limit_linkedin_s is not None else None
    reszta = float(limit_calosci_s) - uplynelo_s if limit_calosci_s is not None else None
    wybrane = [b for b in (portalu, reszta) if b is not None]
    return max(min(wybrane), 0.0) if wybrane else None


class _KlientWatku:
    """Osobne liczniki HTTP dla atrapy klienta bez `kopia`, gdy LinkedIn i szybkie portale idą w dwóch wątkach."""

    def __init__(self, baza):
        self._baza = baza
        self.licznik = {"zapytania": 0, "bledy_http": 0, "blokady": 0}

    def tekst(self, *args, **kwargs):
        self.licznik["zapytania"] += 1
        return self._baza.tekst(*args, **kwargs)

    def json(self, *args, **kwargs):
        self.licznik["zapytania"] += 1
        return self._baza.json(*args, **kwargs)

    def __getattr__(self, nazwa):
        return getattr(self._baza, nazwa)


def kolejnosc_szybkich(ust, kolejnosc_zrodel=None) -> list[str]:
    """Kolejność portali poza LinkedInem: agregatory wg `kolejnosc_zrodel`, pozostałe w kolejności z konfiguracji."""
    zrodla = ust.kolejnosc_zrodel if kolejnosc_zrodel is None else kolejnosc_zrodel
    ranking = {nazwa: i for i, nazwa in enumerate(zrodla)}
    szybkie = [n for n in ust.portale if n != "linkedin"]
    agregatory = iter(sorted((n for n in szybkie if n in AGREGATORY), key=lambda n: ranking.get(n, len(ranking))))
    return [next(agregatory) if n in AGREGATORY else n for n in szybkie]


def _klient_dla_watku(http, fabryka_http, rola: str, dwa_watki: bool) -> tuple[object, bool]:
    """Klient HTTP dla jednego wątku i flaga, czy doliczyć jego licznik do `http.licznik` po zakończeniu."""
    if fabryka_http is not None:
        return fabryka_http(rola), http is not None
    if not dwa_watki:
        return http, False
    if hasattr(http, "kopia"):
        return http.kopia(), True
    return _KlientWatku(http), False


def _uruchom_portal(
    nazwa: str,
    ust,
    znane,
    stan: dict,
    teraz: dt.datetime,
    http,
    start: float,
    *,
    portale: dict,
    klucze_duplikatu,
    limit_linkedin_s: float | None,
    limit_calosci_s: float | None,
    sesja: zapis.SesjaZapisu | None,
    widziane_id: set,
    widziane_dk: set,
    filtry_portali: dict,
) -> Wynik:
    ust_portalu = ust.portale[nazwa]
    if hasattr(http, "ustaw_budzet"):
        http.ustaw_budzet(
            budzet_biegu(
                nazwa,
                http.czas_s() - start,
                limit_linkedin_s=limit_linkedin_s,
                limit_calosci_s=limit_calosci_s,
            )
        )
    if hasattr(http, "ustaw_posrednika"):
        http.ustaw_posrednika(ust_portalu.get("posrednik", ""))
    przed = dict(http.licznik)
    k = Kontekst(
        http=http,
        ust=ust_portalu,
        znane=znane,
        teraz=teraz,
        stan=stan,
        zapisz_porcje=sesja.zapisz_porcje if (sesja is not None and nazwa == "linkedin") else None,
    )
    try:
        w = portale[nazwa].zbierz(k)
    except BladMagazynu as e:  # portal bez zapisu na bieżąco nie pisze do magazynu; mimo to bieg nie może zniknąć bez raportu
        w = Wynik(nazwa, bledy=[f"zapis do magazynu: {e}"], przerwany=True, blad_magazynu=True)
    except Exception as e:  # noqa: BLE001 — portal z błędem kodu nie może zatrzymać pozostałych
        w = Wynik(nazwa, bledy=[f"{type(e).__name__}: {e}"], przerwany=True)
    w.tabela = int(ust_portalu["tabela"])
    # Przed lokalnym odsiewem źródła (`w.widziane`) i przed wspólnym filtrem: słownik portali widzi wszystkie pobrane tytuły.
    w.probka = probka_wyniku(portale[nazwa], w)
    w.zapytania, w.bledy_http, w.blokady = (http.licznik[n] - przed[n] for n in ("zapytania", "bledy_http", "blokady"))
    if nazwa in AGREGATORY and w.pobrane == 0 and w.zapytania > w.bledy_http + w.blokady and not w.bledy and not w.przerwany:
        w.bledy.append("odpowiedź 200, ale 0 ofert po parsowaniu")
    # Klucze dedupu agregatora (id/URL, tytuł + firma) liczone na kopii; trafiają do wspólnych zbiorów dopiero po udanym
    # filtrze i zapisie porcji, żeby niezapisane oferty nie blokowały tej samej oferty z kolejnego portalu.
    nowe_id, nowe_dk = set(widziane_id), set(widziane_dk)
    udany = True
    if nazwa in AGREGATORY:
        try:
            filtruj_agregatory(
                [w],
                int(teraz.timestamp() * 1000),
                filtry_portali,
                klucze=klucze_duplikatu,
                widziane_id=nowe_id,
                widziane_dk=nowe_dk,
            )
        except Exception as e:  # noqa: BLE001 — błąd filtra jednego agregatora nie może zatrzymać kolejnych portali
            w.bledy.append(f"filtr: {type(e).__name__}: {e}")
            w.oferty, w.przerwany = [], True  # bez filtra oferty nie idą do zapisu; wrócą w następnym biegu
            udany = False
    if sesja is not None and nazwa != "linkedin" and not w.wstrzymany and not w.blad_magazynu:
        try:
            sesja.zapisz_porcje(w, w.oferty)
        except BladMagazynu as e:  # kolejne portale idą dalej, a `uruchom` kończy kodem 1 z raportem i plikami JSON
            w.bledy.append(f"zapis do magazynu: {e}")
            w.blad_magazynu = True
            udany = False
    if udany:
        widziane_id |= nowe_id
        widziane_dk |= nowe_dk
    return w


def _pobierz_ciag(
    nazwy: list[str],
    ust,
    znane,
    stan: dict,
    teraz: dt.datetime,
    http,
    wyniki_po_nazwie: dict,
    *,
    portale: dict,
    klucze_duplikatu,
    limit_linkedin_s: float | None,
    limit_calosci_s: float | None,
    sesja: zapis.SesjaZapisu | None,
    filtry_portali: dict,
) -> None:
    """Uruchamia przypisaną listę portali po kolei na własnym kliencie HTTP, z czyszczeniem limitu i pośrednika."""
    start = http.czas_s() if hasattr(http, "ustaw_budzet") else 0.0
    widziane_id: set = set()
    widziane_dk: set = set()
    try:
        for nazwa in nazwy:
            wyniki_po_nazwie[nazwa] = _uruchom_portal(
                nazwa, ust, znane, stan, teraz, http, start,
                portale=portale,
                klucze_duplikatu=klucze_duplikatu,
                limit_linkedin_s=limit_linkedin_s,
                limit_calosci_s=limit_calosci_s,
                sesja=sesja,
                widziane_id=widziane_id,
                widziane_dk=widziane_dk,
                filtry_portali=filtry_portali,
            )
    finally:
        if hasattr(http, "ustaw_budzet"):
            http.ustaw_budzet(None)
        if hasattr(http, "ustaw_posrednika"):
            http.ustaw_posrednika("")


def zbierz_portale(
    ust,
    znane,
    stan: dict,
    teraz: dt.datetime,
    http: Http,
    *,
    portale: dict | None = None,
    kolejnosc_zrodel=None,
    klucze_duplikatu=None,
    limit_linkedin_s: float | None = None,
    limit_calosci_s: float | None = None,
    sesja: zapis.SesjaZapisu | None = None,
    fabryka_http=None,
) -> list:
    """Uruchamia LinkedIn w jednym wątku i pozostałe portale w drugim; błąd jednego portalu nie zatrzymuje reszty."""
    portale = PORTALE if portale is None else portale
    klucze_dup = ust.klucze_duplikatu if klucze_duplikatu is None else klucze_duplikatu
    znane_chronione = znane if isinstance(znane, zapis.ZnaneKlucze) else zapis.ZnaneKlucze(znane)
    filtry_portali = {n: u.get("filtry") for n, u in ust.portale.items()}
    tor_li = ["linkedin"] if "linkedin" in ust.portale else []
    tor_szybkie = kolejnosc_szybkich(ust, kolejnosc_zrodel)
    tory = [(rola, lista) for rola, lista in (("linkedin", tor_li), ("portale", tor_szybkie)) if lista]
    dwa_watki = len(tory) > 1
    wyniki_po_nazwie: dict[str, Wynik] = {}
    klienci: list[tuple[object, bool]] = []
    wyjatki: list[BaseException] = []

    def _praca(nazwy, klient):
        try:
            _pobierz_ciag(
                nazwy, ust, znane_chronione, stan, teraz, klient, wyniki_po_nazwie,
                portale=portale,
                klucze_duplikatu=klucze_dup,
                limit_linkedin_s=limit_linkedin_s,
                limit_calosci_s=limit_calosci_s,
                sesja=sesja,
                filtry_portali=filtry_portali,
            )
        except BaseException as e:  # noqa: BLE001 — przekazujemy dalej do wątku głównego po `join`
            wyjatki.append(e)

    if not dwa_watki:
        for rola, nazwy in tory:
            klient, dolicz = _klient_dla_watku(http, fabryka_http, rola, False)
            klienci.append((klient, dolicz))
            _praca(nazwy, klient)
    else:
        watki = []
        for rola, nazwy in tory:
            klient, dolicz = _klient_dla_watku(http, fabryka_http, rola, True)
            klienci.append((klient, dolicz))
            ctx = contextvars.copy_context()
            watek = threading.Thread(target=ctx.run, args=(_praca, nazwy, klient), name=f"czujka-{rola}")
            watek.start()
            watki.append(watek)
        for watek in watki:
            watek.join()

    for klient, dolicz in klienci:
        if dolicz:
            for k_l in ("zapytania", "bledy_http", "blokady"):
                http.licznik[k_l] += klient.licznik[k_l]
    if wyjatki:
        raise wyjatki[0]
    return [wyniki_po_nazwie[n] for n in ust.portale]
