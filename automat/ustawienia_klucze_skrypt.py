"""Schemat kluczy grup odsiewu skryptem w zakładce „Wzorce odsiewu” (plik odsiew.toml).

Sito trybu pracy, wymagania miejsca pobytu, wymagany język, forma umowy i pensja korzystają z wartości wspólnych
oraz z nadpisań dla poszczególnych źródeł. Słowa zdalności czyta też `odsiew/model_dowod.py`.
Listę kryteriów, których odrzucenie sprawdza model, czyta `odsiew/skrypt_przebieg.py`.
Ustawienia pozostałych grup odczytują odpowiednio `odsiew/skrypt_tryb_slowa.py`,
`odsiew/skrypt_kraj.py`, `odsiew/skrypt_jezyk.py`, `odsiew/skrypt_umowa.py` i `odsiew/skrypt_pensja.py`.
"""

from automat.preferencje_trybu import TRYBY
from automat.ustawienia_klucze_szukanie import PORTALE
from automat.ustawienia_typy import fabryka
from odsiew.skrypt_jezyk import DOMYSLNE as DOMYSLNE_JEZYKA, POLITYKA_DOMYSLNA as POLITYKA_JEZYKA
from odsiew.skrypt_kraj import DOMYSLNE as DOMYSLNE_KRAJU
from odsiew.skrypt_pensja import DOMYSLNE as DOMYSLNE_PENSJI
from odsiew.skrypt_przebieg import DOMYSLNE_WERYFIKACJI, KRYTERIA_WERYFIKACJI, POLE_WERYFIKACJI
from odsiew.skrypt_tryb_slowa import DOMYSLNE, POLE_PORTALU, POLE_ZDALNOSCI, pole_slow
from odsiew.skrypt_umowa import DOMYSLNE as DOMYSLNE_UMOWY

ods = fabryka("odsiew")

GRUPA = "Odsiew skryptem: tryb pracy"
POMOC_SLOW = (
    "Słowo w opisie oferty wskazuje ten tryb pracy (bez wielkości liter). Gwiazdka * na końcu dopuszcza dowolną końcówkę "
    "(np. remote* trafia remote i remotely). Słowa kilku trybów w jednym opisie dają „nie wiem” i ofertę sprawdza model, "
    "chyba że portal podaje dokładnie jeden z tych trybów: wtedy decyduje portal."
)
POMOC_POLA = (
    "Wpis „wartość pola=tryb” (tryb: zdalna, hybrydowa albo stacjonarna). Gwiazdka * na końcu wartości dopuszcza dowolną "
    "końcówkę. Pole z dokładnie jednym trybem rozstrzyga, gdy w opisie nie ma słów o trybie albo są słowa kilku trybów, "
    "w tym tego z portalu; same słowa innego trybu dają „nie wiem”. Wartości początkowe, których nie ma na Twojej liście, "
    "działają nadal: żeby zmienić tryb wartości, dodaj ją z innym trybem, a żeby ją wyłączyć, wpisz „wartość=” bez trybu. "
    "Pusta lista wspólna wyłącza pole portalu. Wpis bez znaku = albo z innym trybem jest pomijany."
)
POMOC_ZDALNOSCI = (
    "Sprawdzenie decyzji modelu o trybie pracy: cytat modelu z takim słowem nie odrzuca oferty przez tryb, a przy pracy "
    "zdalnej w Profilu potwierdza dopasowanie. Tryb zgodny z jedynym trybem z portalu jest ważny mimo takiego słowa. Bez potwierdzenia decyzja modelu zmienia się w „nie wiem” (do potwierdzenia). "
    "Gwiazdka * na początku albo końcu dopuszcza dowolny ciąg znaków."
)
ETYKIETY = {
    pole_slow(TRYBY[0]): "Słowa pracy zdalnej w opisie",
    pole_slow(TRYBY[1]): "Słowa pracy hybrydowej w opisie",
    pole_slow(TRYBY[2]): "Słowa pracy stacjonarnej w opisie",
    POLE_PORTALU: "Wartości pola trybu z portalu",
    POLE_ZDALNOSCI: "Słowa zdalności w cytacie modelu",
}
OPISY = {**{pole_slow(t): POMOC_SLOW for t in TRYBY}, POLE_PORTALU: POMOC_POLA, POLE_ZDALNOSCI: POMOC_ZDALNOSCI}

KLUCZE = tuple(
    ods(f"odsiew_skrypt.tryb.{pole}", "O", "lista", GRUPA, etykieta, OPISY[pole],
        domyslna=list(DOMYSLNE[pole]), zwiniete=True)
    for pole, etykieta in ETYKIETY.items()
) + tuple(
    ods(f"odsiew_skrypt_portali.{portal}.tryb.{pole}", "O", "lista", GRUPA, etykieta,
        f"{nazwa}: pusta lista używa wartości wspólnej. {OPISY[pole]}", opcjonalny=True, zwiniete=True)
    for portal, nazwa in PORTALE
    for pole, etykieta in ETYKIETY.items()
)


GRUPA_KRAJU = "Odsiew skryptem: kraj"
POLA_KRAJU = {
    "regiony_dopuszczone": (
        "Dopuszczone kraje i regiony",
        "Dopuszczenia sprawdzane w polu portalu, opisie i lokalizacji. Kraj z Profilu także jest dopuszczony. "
        "Wpis „, PL” dopuszcza kod PL po przecinku.",
    ),
    "kraje_z_jawnym_dopuszczeniem": (
        "Kraje wymagające jawnego dopuszczenia",
        "Oferta odpada, gdy lokalizacja obejmuje wyłącznie te kraje, a pole portalu i opis nie dopuszczają kandydata.",
    ),
    "miejscowosci": (
        "Rdzenie nazw dopuszczonych miejscowości",
        "Wpis pasuje do fragmentu nazwy miejsca, niezależnie od wielkości liter.",
    ),
    "zwroty_pobytu": (
        "Zwroty wprowadzające wymóg pobytu",
        "Zwroty rozróżniają wielkość liter. Po zwrocie szukamy nazwy miejsca pisanej wielką literą. "
        "Gwiazdka na początku pozwala zacząć dopasowanie w środku słowa, a w środku frazy dopuszcza końcówkę słowa. "
        "Znak ␠ wymaga jednej zwykłej spacji. Zwykły odstęp we frazie pasuje do co najmniej jednego białego znaku.",
    ),
    "skroty_tylko": (
        "Skróty w ograniczeniach pobytu",
        "Skróty w zapisie X-only albo X only wskazują wymaganą lokalizację. Wielkość liter ma znaczenie.",
    ),
}
KLUCZE += tuple(
    ods(f"odsiew_skrypt.kraj.{pole}", "O", "lista", GRUPA_KRAJU, etykieta, opis,
        domyslna=list(DOMYSLNE_KRAJU[pole]), zwiniete=True)
    for pole, (etykieta, opis) in POLA_KRAJU.items()
) + tuple(
    ods(f"odsiew_skrypt_portali.{portal}.kraj.{pole}", "O", "lista", GRUPA_KRAJU, etykieta,
        f"{nazwa}: pusta lista używa wartości wspólnej. {opis}", opcjonalny=True, zwiniete=True)
    for portal, nazwa in PORTALE
    for pole, (etykieta, opis) in POLA_KRAJU.items()
)


GRUPA_JEZYKA = "Odsiew skryptem: język"
POMOC_FRAZ = "Gwiazdka * na końcu dopuszcza dowolną końcówkę słowa. Wielkość liter nie ma znaczenia."
POLA_JEZYKA = {
    "katalog": (
        "Języki i ich formy w ofertach",
        "Wpis „nazwa: forma, forma”, np. niemiecki: german, deutsch, niemieck*. Nazwa odpowiada wpisowi z listy "
        "„Języki akceptowane w odsiewie”; języki z tej listy nie odrzucają oferty. " + POMOC_FRAZ,
    ),
    "poziomy": (
        "Słowa poziomu języka w opisie",
        "Słowo poziomu blisko nazwy języka w jednym zdaniu oznacza wymóg języka. " + POMOC_FRAZ,
    ),
    "nieobowiazkowe": (
        "Zwroty o języku nieobowiązkowym",
        "Zwrot w otoczeniu zapisu o języku sprawia, że wymóg nie odrzuca oferty. " + POMOC_FRAZ,
    ),
    "naglowki_mile": (
        "Nagłówki sekcji „mile widziane”",
        "Wymóg języka pod takim nagłówkiem nie odrzuca oferty. " + POMOC_FRAZ,
    ),
    "naglowki_wymogi": (
        "Nagłówki sekcji wymagań",
        "Nagłówek wymagań zamyka sekcję „mile widziane”; wymóg pod nim odrzuca ofertę. " + POMOC_FRAZ,
    ),
    "zwroty_w_tytule": (
        "Zwroty z nazwą języka w tytule",
        "Zwrot przed nazwą języka, np. with albo z j. Po zwrocie dłuższym niż jeden znak może stać dodatkowe słowo. Wpis zaczynający się "
        "od - to przyrostek po nazwie języka, np. -speak* trafia German-speaking. " + POMOC_FRAZ,
    ),
}
KLUCZE += (
    ods("triaz.jezyk.dopuszczone", "O", "lista", GRUPA_JEZYKA, "Języki akceptowane w odsiewie",
        "Języki kandydata; wymaganie języka z tej listy nie odrzuca oferty.",
        domyslna=list(POLITYKA_JEZYKA["dopuszczone"])),
    ods("triaz.jezyk.blokuj_wymagany_poza_lista", "O", "tak_nie", GRUPA_JEZYKA,
        "Blokuj obowiązkowy biegły język spoza listy",
        domyslna=bool(POLITYKA_JEZYKA["blokuj_wymagany_poza_lista"])),
) + tuple(
    ods(f"odsiew_skrypt.jezyk.{pole}", "O", "lista", GRUPA_JEZYKA, etykieta, opis,
        domyslna=list(DOMYSLNE_JEZYKA[pole]), zwiniete=True)
    for pole, (etykieta, opis) in POLA_JEZYKA.items()
) + tuple(
    ods(f"odsiew_skrypt_portali.{portal}.jezyk.{pole}", "O", "lista", GRUPA_JEZYKA, etykieta,
        f"{nazwa}: pusta lista używa wartości wspólnej. {opis}", opcjonalny=True, zwiniete=True)
    for portal, nazwa in PORTALE
    for pole, (etykieta, opis) in POLA_JEZYKA.items()
)

# Wspólny zakres liczb całkowitych bezpieczny także dla kwantyfikatora regex.
MAKS_OKNO_JEZYKA = 2**31 - 1
PROGI_JEZYKA = {
    "znakow_poziom_przed": "Maksymalny odstęp poziomu przed nazwą języka (znaki)",
    "znakow_poziom_po": "Maksymalny odstęp poziomu po nazwie języka (znaki)",
    "znakow_otoczenia": "Zasięg szukania zwrotu o języku nieobowiązkowym w obie strony (znaki)",
    "znakow_naglowka": "Zasięg szukania nagłówka przed wymogiem (znaki)",
}
KLUCZE += tuple(
    ods(f"odsiew_skrypt.jezyk.{pole}", "O", "liczba", GRUPA_JEZYKA, etykieta,
        min=0, max=MAKS_OKNO_JEZYKA, domyslna=DOMYSLNE_JEZYKA[pole], zwiniete=True)
    for pole, etykieta in PROGI_JEZYKA.items()
) + tuple(
    ods(f"odsiew_skrypt_portali.{portal}.jezyk.{pole}", "O", "liczba", GRUPA_JEZYKA, etykieta,
        f"{nazwa}: puste pole używa wartości wspólnej.", min=0, max=MAKS_OKNO_JEZYKA, opcjonalny=True, zwiniete=True)
    for portal, nazwa in PORTALE
    for pole, etykieta in PROGI_JEZYKA.items()
)


GRUPA_UMOWY = "Odsiew skryptem: forma umowy"
POMOC_UMOWY = (
    "Zwroty w opisie, bez rozróżniania wielkości liter. Spacja wymaga odstępu, znak ␠ wymaga "
    "dokładnie jednej zwykłej spacji, ~ dopuszcza opcjonalny odstęp, "
    "a * dopuszcza końcówkę słowa. Zapis \\b oznacza granicę słowa, a …20 pozwala na maksymalnie "
    "20 znaków bez kropki i końca wiersza."
)
POLA_UMOWY = {
    "wartosci_pola": (
        "Wartości pola formy umowy z portalu",
        "Wpis „wartość pola=FORMA”. Dozwolone formy to UoP, UZ i B2B. Wartości podane przez portal "
        "po przecinku sprawdzamy osobno, bez rozróżniania wielkości liter.",
    ),
    "zwroty_uop": ("Zwroty o umowie o pracę", POMOC_UMOWY),
    "zwroty_uz": ("Zwroty o umowie zleceniu", POMOC_UMOWY),
    "zwroty_b2b": ("Zwroty o kontrakcie B2B", POMOC_UMOWY),
}
KLUCZE += tuple(
    ods(f"odsiew_skrypt.umowa.{pole}", "O", "lista", GRUPA_UMOWY, etykieta, opis,
        domyslna=list(DOMYSLNE_UMOWY[pole]), zwiniete=True)
    for pole, (etykieta, opis) in POLA_UMOWY.items()
) + tuple(
    ods(f"odsiew_skrypt_portali.{portal}.umowa.{pole}", "O", "lista", GRUPA_UMOWY, etykieta,
        f"{nazwa}: pusta lista używa wartości wspólnej. {opis}", opcjonalny=True, zwiniete=True)
    for portal, nazwa in PORTALE
    for pole, (etykieta, opis) in POLA_UMOWY.items()
)


GRUPA_PENSJI = "Odsiew skryptem: pensja"
BEZ_WIDELEK = (("przechodzi", "Przechodzi"), ("nie wiem", "Nie wiem (sprawdzi model)"))
POMOC_BEZ_WIDELEK = (
    "Wynik oferty, w której ani pola portalu, ani opis nie podają widełek z walutą. Próg i jego walutę "
    "ustawiasz w Profilu, a godziny, dni i kursy walut w polach normalizacji stawki."
)
POMOC_NIE_O_PLACY = (
    "Słowo w otoczeniu kwoty (do 60 znaków) oznacza, że kwota nie jest pensją, np. przychód firmy albo premia "
    "za polecenie. " + POMOC_UMOWY
)
KLUCZE += (
    ods("odsiew_skrypt.pensja.bez_widelek", "O", "wybor", GRUPA_PENSJI, "Oferta bez widełek",
        POMOC_BEZ_WIDELEK, opcje=BEZ_WIDELEK, domyslna=DOMYSLNE_PENSJI["bez_widelek"]),
    ods("odsiew_skrypt.pensja.slowa_nie_o_placy", "O", "lista", GRUPA_PENSJI, "Słowa przy kwotach, które nie są pensją",
        POMOC_NIE_O_PLACY, domyslna=list(DOMYSLNE_PENSJI["slowa_nie_o_placy"]), zwiniete=True),
) + tuple(
    klucz
    for portal, nazwa in PORTALE
    for klucz in (
        ods(f"odsiew_skrypt_portali.{portal}.pensja.bez_widelek", "O", "wybor", GRUPA_PENSJI, "Oferta bez widełek",
            f"{nazwa}: nie wybrano = wartość wspólna. {POMOC_BEZ_WIDELEK}", opcje=BEZ_WIDELEK, opcjonalny=True,
            zwiniete=True),
        ods(f"odsiew_skrypt_portali.{portal}.pensja.slowa_nie_o_placy", "O", "lista", GRUPA_PENSJI,
            "Słowa przy kwotach, które nie są pensją",
            f"{nazwa}: pusta lista używa wartości wspólnej. {POMOC_NIE_O_PLACY}", opcjonalny=True, zwiniete=True),
    )
)


GRUPA_PRZEBIEGU = "Odsiew skryptem"
POMOC_WERYFIKACJI = (
    "Odrzucenie skryptu w zaznaczonym kryterium nie wyklucza oferty: oferta zostaje w grze z oceną „do weryfikacji” "
    "i sprawdza ją model na końcu odsiewu. W kryterium niezaznaczonym oferta odpada od razu."
)
KLUCZE += (
    ods(f"odsiew_skrypt.{POLE_WERYFIKACJI}", "O", "podzbior", GRUPA_PRZEBIEGU,
        "Odrzucenia skryptu do weryfikacji modelem", POMOC_WERYFIKACJI,
        opcje=tuple((k, k.capitalize()) for k in KRYTERIA_WERYFIKACJI), domyslna=list(DOMYSLNE_WERYFIKACJI)),
)
