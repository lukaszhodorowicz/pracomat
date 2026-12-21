"""Schemat kluczy zakładki „Wyszukiwanie”: stanowiska i frazy, przełączniki 13 portali, limity portali, LinkedIn (plik czujki)."""

from automat.ustawienia_typy import fabryka
from czujka import konfiguracja as ck
from czujka.pula_linkedin import GRANICE as GRANICE_PULI
from czujka.zrodla import AGREGATORY

k = fabryka("szukanie")
PORTALE = (
    ("linkedin", "LinkedIn"),
    ("pracuj", "Pracuj.pl"),
    ("himalayas", "Himalayas"),
    ("jobicy", "Jobicy"),
    ("remoteok", "RemoteOK"),
    ("nofluffjobs", "No Fluff Jobs"),
    ("justjoin", "Just Join IT"),
    ("rocketjobs", "RocketJobs"),
    ("weworkremotely", "We Work Remotely"),
    ("workingnomads", "Working Nomads"),
    ("n8n_zlecenia", "Zlecenia z n8n"),
    ("euremotejobs", "EU Remote Jobs"),
    ("remoterocketship", "Remote Rocketship"),
)
NAZWY_PORTALI = dict(PORTALE)
STANOWISKA = "Czego szukam"
LI = "LinkedIn, ustawienia dodatkowe"

# fmt: off
KLUCZE = (
    k("portale.linkedin.grupy", "C", "grupy", STANOWISKA, "Stanowiska na LinkedIn",
      "Grupy stanowisk szukane po kolei. Każda grupa ma nazwę i listę stanowisk (wpisz i naciśnij Enter). Usunięcie wszystkich pozycji usuwa grupę."),
    k("portale.linkedin.kolejnosc", "C", "lista", LI, "Kolejność grup LinkedIna",
      "Ułóż nazwy istniejących grup w kolejności przeglądania. Nowe grupy trafiają na koniec.",
      zwiniete=True, opcjonalny=True),
    k("portale.pracuj.frazy", "C", "lista", STANOWISKA, "Frazy na Pracuj.pl", "Wpisz frazę i naciśnij Enter. Pusta lista wymaga wyłączenia Pracuj.pl.", domyslna=[]),
    k("agregatory.frazy", "C", "lista", STANOWISKA, "Frazy w serwisach z ofertami zdalnymi", "Wpisz frazę (po angielsku) i naciśnij Enter. Pusta lista wymaga wyłączenia serwisów zdalnych, które szukają frazami.", domyslna=[]),
    *(k(f"portale.{n}.wlaczony", "C", "tak_nie", "Gdzie szukam", etykieta, domyslna=True) for n, etykieta in PORTALE),
    k("portale.pracuj.dni", "C", "liczba", "Ile szukam", "Pracuj.pl: oferty z ostatnich dni", min=1, max=7, domyslna=1),
    k("portale.nofluffjobs.max_stron", "C", "liczba", "Ile szukam", "No Fluff Jobs: ile stron przejrzeć", min=1, max=50, domyslna=10),
    k("portale.justjoin.max_stron", "C", "liczba", "Ile szukam", "Just Join IT: ile stron przejrzeć", min=1, max=50, domyslna=20),
    k("portale.rocketjobs.max_stron", "C", "liczba", "Ile szukam", "RocketJobs: ile stron przejrzeć", min=1, max=50, domyslna=6),
    k("portale.remoterocketship.limit", "C", "liczba", "Ile szukam", "Remote Rocketship: ile ofert na jedno szukanie", min=1, max=200, domyslna=40),
    k("agregatory.kolejnosc_zrodel", "C", "lista", "Ile szukam", "Pierwszeństwo źródeł przy duplikatach",
      "Wpisz nazwy agregatorów. Niewymienione zachowują kolejność domyślną po wskazanych.",
      domyslna=list(AGREGATORY), zwiniete=True),
    k("agregatory.okno_h", "C", "liczba", "Ile szukam", "Jak świeże mają być oferty z serwisów zdalnych (w godzinach)", min=1, max=168, domyslna=48),
    k("portale.linkedin.wspolne.location", "C", "tekst", LI, "Miejsce, w którym LinkedIn ma szukać", wymagane=True, max_dl=60, domyslna="Poland", zwiniete=True),
    k("portale.linkedin.wspolne.f_E", "C", "wybor", LI, "Poziom stanowiska w LinkedIn", domyslna="4", zwiniete=True,
      opcje=(("1", "Praktyki"), ("2", "Początkujący"), ("3", "Młodszy"), ("4", "Średni i starszy"), ("5", "Dyrektor"), ("6", "Kadra zarządzająca"))),
    k("portale.linkedin.tryb_listingu", "C", "wybor", LI, "Tryb pracy w wyszukiwaniu LinkedIna",
      "Wybrany tryb zawęża zapytanie do LinkedIna i jest zapisywany jako dowód trybu pobranych ofert.",
      domyslna=ck.DOMYSLNE["linkedin"]["tryb_listingu"], zwiniete=True,
      opcje=(("0", "Każdy"), ("1", "Stacjonarny"), ("2", "Zdalny"), ("3", "Hybrydowy"))),
    k("portale.linkedin.okno_zasiew_s", "C", "godziny", LI, "Pierwsze szukanie grupy: oferty z ostatnich godzin", "Krótkie okno na start, żeby nie pobrać całej doby naraz.",
      min=1, max=168, domyslna=7200, zwiniete=True),
    k("portale.linkedin.zapytan_naraz", "C", "liczba", NAZWY_PORTALI["linkedin"], "Ile zapytań do LinkedIna naraz",
      "Listy fraz i opisy ofert idą jedną pulą: tyle zapytań w tej samej chwili. Po udanym zapytaniu następne rusza od razu.",
      min=GRANICE_PULI["zapytan_naraz"][0], max=GRANICE_PULI["zapytan_naraz"][1],
      domyslna=ck.DOMYSLNE["linkedin"]["zapytan_naraz"]),
    k("portale.linkedin.przerwa_po_odmowie_s", "C", "liczba", NAZWY_PORTALI["linkedin"], "Przerwa po odmowie LinkedIna (sekundy)",
      "Gdy LinkedIn odmówi (403, 429 albo strona logowania), to samo zapytanie wraca po tylu sekundach.",
      min=GRANICE_PULI["przerwa_po_odmowie_s"][0], max=GRANICE_PULI["przerwa_po_odmowie_s"][1],
      domyslna=ck.DOMYSLNE["linkedin"]["przerwa_po_odmowie_s"]),
    k("portale.linkedin.odmow_pod_rzad", "C", "liczba", NAZWY_PORTALI["linkedin"], "Ile odmów pod rząd przerywa szukanie",
      "Tyle odmów tego samego zapytania pod rząd kończy szukanie na LinkedInie do następnego biegu.",
      min=GRANICE_PULI["odmow_pod_rzad"][0], max=GRANICE_PULI["odmow_pod_rzad"][1],
      domyslna=ck.DOMYSLNE["linkedin"]["odmow_pod_rzad"]),
    k("portale.linkedin.okno_sufit_s", "C", "godziny", LI, "Najstarsze oferty, jakie biorę po przerwie (w godzinach)", "Nie mniej niż okno pierwszego szukania.",
      min=1, max=168, domyslna=86400, zwiniete=True),
)
# fmt: on

# Ustawienia wysyłane do konkretnych źródeł przy pobieraniu ofert.
_PARAMETRY_ZRODEL = {
    "linkedin": (
        ("okno_margines_s", "liczba", "Margines okna (sekundy)", 0, None),
        ("okno_podloga_s", "liczba", "Minimalne okno (sekundy)", 1, None),
        ("max_stron_na_fraze", "liczba", "Maksymalna liczba stron na frazę", 1, None),
        ("stron_bez_filtra", "liczba", "Liczba stron w trybie bez filtra czasu", 1, None),
        ("dni_bez_filtra", "liczba", "Maksymalny wiek oferty bez filtra czasu (dni)", 1, None),
        ("filtr_czasu", "tak_nie", "Użyj filtra czasu LinkedIna", None, None),
    ),
    "himalayas": (("wyniki_na_fraze", "liczba", "Wyniki na frazę", 1, 20),),
    "jobicy": (("wyniki_na_fraze", "liczba", "Wyniki na frazę", 1, 50),),
    "nofluffjobs": (("regiony_pobierania", "lista", "Regiony pobierania", None, None),),
    "remoterocketship": (
        ("regiony_pobierania", "lista", "Regiony pobierania", None, None),
        ("tolerancja_daty_h", "liczba", "Tolerancja daty publikacji (godziny)", 0, None),
    ),
    "weworkremotely": (("kanaly", "lista", "Adresy kanałów RSS", None, None),),
    "workingnomads": (
        ("regiony_pobierania", "lista", "Regiony pobierania", None, None),
        ("limit", "liczba", "Limit wyników", 1, None),
        ("okno_h", "liczba", "Okno pobierania (godziny)", 1, None),
        ("pomijaj_wygasle", "tak_nie", "Pomijaj wygasłe oferty", None, None),
    ),
    "euremotejobs": (
        ("strony_na_fraze", "liczba", "Strony na frazę", 1, None),
        ("wyniki_na_strone", "liczba", "Wyniki na stronę", 1, None),
        ("prog_starych", "liczba", "Liczba starych ofert kończąca przeglądanie", 1, None),
        ("pomin_promowane_w_liczniku_starych", "tak_nie", "Pomijaj promowane w liczniku starych ofert", None, None),
    ),
}
KLUCZE += tuple(
    k(f"portale.{portal}.{pole}", "C", typ, NAZWY_PORTALI[portal], etykieta,
      min=minimum, max=maksimum, domyslna=ck.DOMYSLNE[portal][pole], zwiniete=True)
    for portal, pola in _PARAMETRY_ZRODEL.items()
    for pole, typ, etykieta, minimum, maksimum in pola
)


KLUCZE += tuple(
    k(f"portale.{portal}.frazy", "C", "lista", NAZWY_PORTALI[portal], "Frazy źródła",
      "Puste pole używa fraz domyślnych dla tego portalu.", opcjonalny=True, zwiniete=True)
    for portal in ("himalayas", "jobicy", "euremotejobs")
) + tuple(
    k(f"portale.{portal}.okno_h", "C", "liczba", NAZWY_PORTALI[portal], "Okno źródła (godziny)",
      "Puste pole używa wspólnego okna serwisów zdalnych.", opcjonalny=True, min=1, zwiniete=True)
    for portal in ("nofluffjobs", "justjoin", "rocketjobs", "weworkremotely", "n8n_zlecenia", "euremotejobs", "remoterocketship")
)
