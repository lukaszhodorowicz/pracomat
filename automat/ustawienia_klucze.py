"""Schemat kluczy ustawień w jednym miejscu: lista zakładek, wszystkie klucze z ekranem i lista kluczy poza ekranem.

Z tego powstają formularze (`strona_ustawienia.py`) i test pokrycia (`ustawienia_schemat.braki_pokrycia`): każdy klucz
z plików konfiguracji ma tu kontrolkę albo wpis w `POZA` z powodem. Klucze leżą w osobnych plikach `ustawienia_klucze_*.py`.
"""

from automat.ustawienia_klucze_filtry import KLUCZE as K_FILTRY
from automat.ustawienia_klucze_modele import KLUCZE as K_MODELE
from automat.ustawienia_klucze_oceny import KLUCZE as K_OCENA
from automat.ustawienia_klucze_odsiew import KLUCZE as K_ODSIEW
from automat.ustawienia_klucze_praca import KLUCZE as K_PRACA
from automat.ustawienia_klucze_profil import KLUCZE as K_PROFIL
from automat.ustawienia_klucze_skrypt import KLUCZE as K_SKRYPT
from automat.ustawienia_klucze_szukanie import KLUCZE as K_SZUKANIE

# (adres, tytuł, krótki opis); „zaawansowane” to osobna strona tylko do odczytu
ZAKLADKI = (
    ("modele", "Agent AI", "Czym zasilany jest automat i który model pracuje przy poszczególnych etapach."),
    (
        "profil",
        "Profil kandydata",
        "Kim jesteś i jakiej pracy szukasz. Te dane trafiają do formularzy i listów.",
    ),
    ("szukanie", "Wyszukiwanie", "Gdzie i czego szukam."),
    ("filtry", "Filtry", "Słowa, progi i firmy blokowane — wspólne i osobno dla każdego źródła."),
    (
        "ocena",
        "Ocena i kolejka",
        "Które oferty trafiają do Ciebie i jak je przeglądam.",
    ),
    (
        "odsiew",
        "Wzorce odsiewu",
        "Słowa trybu pracy, bramki mechaniczne, alarm ofert AI i progi przeglądania.",
    ),
    ("samodzielnosc", "Samodzielność", "Co robię sam, a co czeka na Twoje kliknięcie."),
    (
        "konta",
        "Przeglądarka i konta",
        "Jak wysyłam zgłoszenia: przeglądarka, poczta i systemy rekrutacyjne.",
    ),
    (
        "harmonogram",
        "Harmonogram i powiadomienia",
        "Jak często szukam i gdzie zostawiam raporty.",
    ),
)
KLUCZE = (*K_PROFIL, *K_SZUKANIE, *K_FILTRY, *K_PRACA, *K_OCENA, *K_ODSIEW, *K_SKRYPT, *K_MODELE)
PLIKI_NAZWY = {
    "A": "automat.toml",
    "C": "czujka.toml",
    "K": "kandydat.toml",
    "M": "modele.toml",
    "O": "odsiew.toml",
    "S": "systemy.toml",
    "W": "wysylka-mac.toml",
}
MAGAZYN = (
    "Magazyn ofert: zmiana ścieżki albo typu zgubiłaby stan, ustala ją instalacja."
)
SCIEZKI = "Ścieżki ustala instalacja: zmiana w biegu gubi stan i teczki."
OCHRONA = "Ochrona konta przed blokadą portalu: nie skracaj."
PUSTE = "Klucze, których program nie czyta: opis polityki dla człowieka."
USLUGI = "Usługi pomocnicze: zmienia je ten, kto je zakłada."
POTOK = "Wartości sprzętowe i bezpieczniki potoku: źle ustawione zawieszają pracę."

# (plik, wzorzec ścieżki, powód); w ścieżce „*” to jedna dowolna nazwa, a „**” na końcu to cała reszta
POZA = (
    (
        "A",
        ("zgoda_poziom_3",),
        "Poziom 3 (wysyłka bez Ciebie) włącza się decyzją na piśmie, nie kliknięciem.",
    ),
    ("A", ("magazyn",), MAGAZYN),
    *(("A", ("langfuse", pole), "Eksport śladów do zewnętrznej usługi ustala właściciel w automat.toml.")
      for pole in ("adres", "klucz_publiczny", "klucz_tajny")),
    ("A", ("sqlite", "**"), MAGAZYN),
    ("A", ("baserow", "**"), MAGAZYN),
    ("C", ("magazyn", "**"), MAGAZYN),
    ("O", ("magazyn",), MAGAZYN),
    ("O", ("sqlite", "**"), MAGAZYN),
    ("O", ("baserow", "**"), MAGAZYN),
    ("A", ("sciezki", "**"), SCIEZKI),
    ("O", ("sciezki", "**"), SCIEZKI),
    ("W", ("sciezki", "**"), SCIEZKI),
    *(
        ("A", ("strona", p), "Adres, port i token strony: zmiana wymaga restartu i może odciąć dostęp.")
        for p in ("bind", "port", "token")
    ),
    (
        "A",
        ("wysylka", "api_token"),
        "Token łączący komputery: sekret, generuje go instalacja.",
    ),
    ("W", ("serwer",), "Adres strony na drugim komputerze: ustala instalacja."),
    ("W", ("api_token",), "Token łączący komputery: sekret."),
    ("W", ("kto",), "Nazwa komputera w dzienniku zadań."),
    ("W", ("limity", "agent_s"), "Techniczny limit czasu jednego biegu agenta."),
    ("W", ("sprawdzanie_poczty", "**"), "Lokalne polecenie i ścieżka migawki poczty na Macu: ustawia się w wysylka-mac.toml."),
    *(
        ("A", ("potok", p), POTOK)
        for p in (
            "min_wolna_pamiec_mb",
            "max_obciazenie",
            "filtry_rownolegle",
        )
    ),
    ("A", ("opisy", "**"), USLUGI),
    ("O", ("opisy", "**"), USLUGI),
    ("C", ("stan", "**"), "Plik stanu szukania: wewnętrzny."),
    ("C", ("firmy_blokowane", "plik"), "Starszy plik JSON firm blokowanych: główna lista jest w zakładce Filtry czujki."),
    ("C", ("http", "**"), OCHRONA),
    *(
        ("C", ("portale", "linkedin", p), "Wycofane: program tylko ostrzega, tempo LinkedIna ustawia pula zapytań.")
        for p in ("tempo_s", "backoff_s")
    ),
    *(
        ("C", ("portale", "linkedin", p), OCHRONA)
        for p in (
            "prog_pustych",
            "min_probka",
            "alarm_cisza_biegi",
        )
    ),
    ("C", ("portale", "*", "odstep_s"), OCHRONA),
    ("C", ("portale", "*", "tabela"), "Numer tabeli ofert: wiąże portal z magazynem."),
    ("O", ("kandydat", "**"), PUSTE),
    ("O", ("geo", "**"), PUSTE),
    (
        "M",
        ("filtry", "**"),
        "Wyłączanie albo zmiana pojedynczego filtra CV: wyjątek, ustawiany ręcznie.",
    ),
    (
        "S",
        ("**",),
        "Rejestr systemów rekrutacyjnych: nowy system to zmiana programu, nie ustawienie.",
    ),
)


def po_nazwie() -> dict:
    """Klucze schematu po nazwie kontrolki; nazwa jest unikalna w całym schemacie."""
    return {k.nazwa: k for k in KLUCZE}


def dla_zakladki(adres: str) -> tuple:
    """Klucze jednej zakładki w kolejności schematu."""
    return tuple(k for k in KLUCZE if k.zakladka == adres)
