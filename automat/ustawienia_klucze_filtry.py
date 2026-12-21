"""Schemat kluczy zakładki „Filtry czujki”: listy słów, progi i firmy blokowane (wspólne oraz osobno dla 13 źródeł)."""

from __future__ import annotations

from automat.ustawienia_klucze_szukanie import PORTALE
from automat.ustawienia_typy import fabryka
from czujka import konfiguracja as ck

k = fabryka("filtry")

POMOC_SLOWA = (
    "Wpisz słowo lub frazę i naciśnij Enter (bez wielkości liter). Bez gwiazdki: całe słowo (np. engineer). "
    "Gwiazdka * na końcu: początek słowa (np. programist*), na początku: koniec słowa (np. *engineer), "
    "po obu stronach: fragment w dowolnym miejscu (np. *gpt*)."
)
POMOC_WLASNE = f"Puste pole = bierze wartość wspólną. {POMOC_SLOWA}"
POMOC_LICZBA = "0 = wyłączony próg."
POMOC_LICZBA_WLASNA = "Puste pole = bierze wartość wspólną. 0 = wyłączony próg."

WSPOLNE_GLOWNE = "Filtry wspólne: tytuły, firmy i progi"
WSPOLNE_TRESC = "Filtry wspólne: treść i wymagania"

# (klucz, typ, etykieta, opis_wspolny, opis_wlasny, extra)
_PROGI_SYGNALOW = (
    ("waga_sygnalu", "Punkty za sygnał pozytywny", "Punkty dodawane za każde trafienie."),
    ("kara_antysygnalu", "Punkty odejmowane za sygnał negatywny", "Punkty odejmowane za każde trafienie."),
    ("min_punkty_sygnalow", "Minimalny wynik sygnałów", "Oferty poniżej sumy punktów są pomijane."),
    ("godziny_miesiaca", "Godziny do przeliczenia stawki", "Mnożnik stawki godzinowej w filtrze agregatorów."),
)
_OPISY_POL = (
    ("brak_regionu", "wybor", "Zastąp brak regionu", "Postępowanie, gdy źródło pomija region.", "Puste pole używa ustawienia wspólnego.",
     {"opcje": ck.WYBORY_FILTROW["brak_regionu"]}),
    ("porownywana_stawka", "wybor", "Który koniec widełek porównywać", "Wybierz kwotę porównywaną z minimum agregatorów.",
     "Puste pole używa ustawienia wspólnego.", {"opcje": ck.WYBORY_FILTROW["porownywana_stawka"]}),
    *((nazwa, "liczba", etykieta, opis, "Puste pole = bierze wartość wspólną.", {"min": 0})
      for nazwa, etykieta, opis in _PROGI_SYGNALOW),
    ("tytul_zakazane", "lista", "Słowa zakazane w tytule", f"Odrzucają ofertę, chyba że pasuje wyjątek. {POMOC_SLOWA}", POMOC_WLASNE, {}),
    ("tytul_wyjatki", "lista", "Wyjątki od słów zakazanych", f"Ratują tytuł mimo słowa zakazanego (np. developer relations). {POMOC_SLOWA}", POMOC_WLASNE, {}),
    ("tytul_szum", "lista", "Szum w tytule", f"Niezwiązane branże i oferty masowe (np. trener personalny, anotacja). {POMOC_SLOWA}", POMOC_WLASNE, {}),
    ("wykluczone_systemy", "lista", "Wykluczone systemy i domeny w tytule", f"Technologie i dziedziny spoza profilu (np. ERP, podatki). {POMOC_SLOWA}", POMOC_WLASNE, {}),
    ("firmy_blokowane", "lista", "Firmy blokowane", f"Firmy pomijane we wszystkich źródłach. {POMOC_SLOWA}", f"Dodatkowe firmy pomijane w tym źródle. Lista wspólna działa zawsze. {POMOC_SLOWA}", {}),
    ("min_roczne", "liczba", "Minimalna stawka roczna (waluta ogłoszenia)", f"Próg dla stawek podanych rocznie w walucie ogłoszenia (np. USD, EUR lub PLN, bez przeliczania). {POMOC_LICZBA}", POMOC_LICZBA_WLASNA, {"min": 0, "max": 1_000_000}),
    ("min_mies", "liczba", "Minimalna stawka miesięczna (waluta ogłoszenia)", f"Próg dla stawek miesięcznych w walucie ogłoszenia (np. USD, EUR lub PLN; godzinowe przeliczane według ustawienia godzin). {POMOC_LICZBA}", POMOC_LICZBA_WLASNA, {"min": 0, "max": 200_000}),
    ("max_wiek_dni", "liczba", "Maksymalny wiek oferty (w dniach)", f"Starsze oferty z agregatorów odpadają. {POMOC_LICZBA}", POMOC_LICZBA_WLASNA, {"min": 0, "max": 365}),
    ("zlecenia_szuka", "lista", "Zlecenia: słowa „szuka wykonawcy”", f"Tytuł wątku musi zawierać jedno z tych słów lub fraz. {POMOC_SLOWA}", POMOC_WLASNE, {}),
    ("zlecenia_oferuje", "lista", "Zlecenia: słowa „oferuje usługi” i wątki pomijane", f"Odrzuca ogłoszenia wykonawców i wątki informacyjne. {POMOC_SLOWA}", POMOC_WLASNE, {}),
    ("tytul_trener", "lista", "Słowa trenerskie i szkoleniowe w tytule", f"Otwierają rdzeń profilu. {POMOC_SLOWA}", POMOC_WLASNE, {}),
    ("tytul_rdzen", "lista", "Słowa rdzenia w tytule", f"Tytuł w agregatorze musi zawierać słowo rdzenia albo trenerskie. {POMOC_SLOWA}", POMOC_WLASNE, {}),
    ("kraje_ok", "lista", "Dozwolone kraje i regiony", f"Lokalizacje akceptowane w agregatorach. {POMOC_SLOWA}", POMOC_WLASNE, {}),
    ("poziomy_ok", "lista", "Akceptowane poziomy stanowiska", "Wpisz nazwę poziomu i naciśnij Enter (bez wielkości liter). Puste = każdy poziom.", "Puste pole = bierze wartość wspólną. Wpisz nazwę poziomu i naciśnij Enter.", {}),
    ("umowy_zakazane", "lista", "Wykluczone typy umowy", f"Np. praktyki, staże, umowy tymczasowe. {POMOC_SLOWA}", POMOC_WLASNE, {}),
    ("blokery", "lista", "Blokery w tytule lub opisie", f"Wymagania formalne wykluczające ofertę (np. obywatelstwo, poświadczenie). {POMOC_SLOWA}", POMOC_WLASNE, {}),
    ("sygnaly", "lista", "Sygnały pozytywne w treści", f"Zwiększają wynik dopasowania treści o ustawioną wagę. {POMOC_SLOWA}", POMOC_WLASNE, {}),
    ("anty_sygnaly", "lista", "Sygnały negatywne w treści", f"Obniżają wynik dopasowania treści o ustawioną karę. {POMOC_SLOWA}", POMOC_WLASNE, {}),
)
_MAPA_OPISOW = {nazwa: wiersz for wiersz in _OPISY_POL for nazwa in (wiersz[0],)}

_POLA_GLOWNE = {
    "tytul_zakazane", "tytul_wyjatki", "tytul_szum", "wykluczone_systemy", "firmy_blokowane",
    "min_roczne", "min_mies", "max_wiek_dni", "zlecenia_szuka", "zlecenia_oferuje",
}
_POLA_LI_PRACUJ = ("tytul_zakazane", "tytul_szum", "tytul_wyjatki", "wykluczone_systemy", "firmy_blokowane")
_POLA_N8N = ("tytul_zakazane", "zlecenia_szuka", "zlecenia_oferuje", "wykluczone_systemy", "tytul_wyjatki", "tytul_szum", "firmy_blokowane")
_POLA_AGREGATOR = (
    "tytul_zakazane", "tytul_wyjatki", "tytul_szum", "wykluczone_systemy", "firmy_blokowane",
    "min_roczne", "min_mies", "max_wiek_dni", "tytul_trener", "tytul_rdzen",
    "kraje_ok", "poziomy_ok", "umowy_zakazane", "blokery", "sygnaly", "anty_sygnaly",
    "porownywana_stawka",
    *(nazwa for nazwa, *_ in _PROGI_SYGNALOW),
)


def _pola_dla_portalu(portal: str) -> tuple[str, ...]:
    if portal in ("linkedin", "pracuj"):
        return _POLA_LI_PRACUJ
    if portal == "n8n_zlecenia":
        return _POLA_N8N
    if portal in ("himalayas", "jobicy", "workingnomads", "euremotejobs", "weworkremotely"):
        return (*_POLA_AGREGATOR, "brak_regionu")
    return _POLA_AGREGATOR


def _klucze_wspolne() -> list:
    wynik = []
    for nazwa, typ, etykieta, opis_wsp, _, extra in _OPISY_POL:
        sekcja = WSPOLNE_GLOWNE if nazwa in _POLA_GLOWNE else WSPOLNE_TRESC
        wynik.append(k(f"filtry.{nazwa}", "C", typ, sekcja, etykieta, opis_wsp, domyslna=ck.FILTRY_WSPOLNE[nazwa], **extra))
    return wynik


def _klucze_portalu(portal: str, etykieta_portalu: str) -> list:
    sekcja = f"Filtry: {etykieta_portalu}"
    wynik = []
    for nazwa in _pola_dla_portalu(portal):
        _, typ, etykieta, _, opis_wlasny, extra = _MAPA_OPISOW[nazwa]
        widoczne = (
            ("tytul_zakazane", "tytul_szum", "firmy_blokowane")
            if portal == "linkedin"
            else ("tytul_zakazane", "tytul_szum")
            if portal == "pracuj"
            else ("tytul_zakazane",)
        )
        zwiniete = nazwa not in widoczne
        wynik.append(
            k(
                f"portale.{portal}.filtry.{nazwa}",
                "C",
                typ,
                sekcja,
                etykieta,
                opis_wlasny,
                domyslna=None,
                opcjonalny=True,
                zwiniete=zwiniete,
                **extra,
            )
        )
    return wynik


KLUCZE = tuple(_klucze_wspolne() + [kl for portal, etykieta in PORTALE for kl in _klucze_portalu(portal, etykieta)])
