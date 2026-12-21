"""Schemat kluczy zakładki „Profil kandydata”: dane kontaktowe, stałe odpowiedzi, preferencje i stopka listu (plik kandydata)."""

from automat.ustawienia_typy import fabryka

k = fabryka("profil")
TAK_NIE = (("tak", "Tak"), ("nie", "Nie"))
FORMY_UMOWY = (("B2B", "Kontrakt B2B"), ("UoP", "Umowa o pracę"), ("UZ", "Umowa zlecenie"))
WALUTY_STAWKI = (("PLN", "PLN"), ("EUR", "EUR"), ("USD", "USD"))
ROZLICZENIA_STAWKI = (("netto", "Netto"), ("brutto", "Brutto"))
ODP = "Odpowiedzi, które wpisuję za Ciebie w formularzach"
KONT = "Dane kontaktowe"
PRACA = "Jakiej pracy szukasz"
KOD_KRAJU = "PL"  # wartość początkowa pola `kraj_kod` (prototyp ofert: [kraj] kod_kraju)

# fmt: off
KLUCZE = (
    k("imie", "K", "tekst", KONT, "Imię", wymagane=True, max_dl=60),
    k("nazwisko", "K", "tekst", KONT, "Nazwisko", wymagane=True, max_dl=60),
    k("email", "K", "tekst", KONT, "Adres e-mail", "Na ten adres odpowiadają rekruterzy.", wymagane=True, wzor="email"),
    k("telefon", "K", "tekst", KONT, "Telefon", "Możesz zostawić puste.", max_dl=40),
    k("linkedin", "K", "tekst", KONT, "Profil na LinkedIn", "Cały adres, od https://. Możesz zostawić puste.", wzor="https"),
    k("kraj", "K", "tekst", KONT, "Kraj zamieszkania", wymagane=True, max_dl=60, opcje=(("Polska", ""),)),
    k("kraj_kod", "K", "tekst", KONT, "Kod kraju zamieszkania", "Dwie litery, np. PL. Odsiew porównuje go z krajami kandydatów, które model odczytał z ogłoszenia.",
      wzor="kod_kraju", domyslna=KOD_KRAJU),
    k("stale_odpowiedzi.prawo_do_pracy", "K", "wybor", ODP, "Czy masz prawo do pracy w kraju oferty?", opcje=TAK_NIE, opcjonalny=True, opis="Nie wybrano = zapytam Cię przy ofercie."),
    k("stale_odpowiedzi.sponsoring_wizy", "K", "wybor", ODP, "Czy potrzebujesz, żeby pracodawca załatwił Ci wizę?", opcje=TAK_NIE, opcjonalny=True, opis="Nie wybrano = zapytam Cię przy ofercie."),
    k("stale_odpowiedzi.zrodlo_ogloszenia", "K", "tekst", ODP, "Skąd wiesz o ofercie", "Tak odpowiem na pytanie „skąd o nas wiesz”. Puste = zapytam Cię przy ofercie.",
      max_dl=80, opcjonalny=True),
    k("stale_odpowiedzi.pensja", "K", "tekst", ODP, "Oczekiwania finansowe",
      "Wpisuję dosłownie w pola tekstowe pytające wyłącznie o oczekiwania finansowe (także o stawkę godzinową/dzienną — podaj kwotę z walutą i okresem; listy z przedziałami i pytania łączone zawsze pytają). "
      "Puste albo „nie podawaj” = nic nie wpisuję i pytam Cię przy wymaganym polu.",
      max_dl=80, opcjonalny=True, opcje=(("nie podawaj", ""),)),
    k("preferencje.stanowiska", "K", "lista", PRACA, "Stanowiska, na które szukasz pracy", "Wpisz stanowisko i naciśnij Enter. Na ich podstawie zadaję pytania uzupełniające o Twoje doświadczenie. Puste = bez tych pytań.", opcjonalny=True, domyslna=[]),
    k("preferencje.tryb_pracy", "K", "wybor", PRACA, "Tryb pracy", domyslna=["zdalna"],
      opcje=(("zdalna", "Zdalna"), ("hybrydowa", "Hybrydowa"), ("stacjonarna", "Stacjonarna"))),
    k("preferencje.miasto_pracy", "K", "tekst", PRACA, "Miasto, z którego dojeżdżasz",
      "Dla pracy hybrydowej i stacjonarnej. Puste oznacza brak ograniczenia dojazdu.", opcjonalny=True, max_dl=100, domyslna=""),
    k("preferencje.maks_dojazd_km", "K", "liczba", PRACA, "Najdłuższy dojazd w jedną stronę (km)",
      "Dla pracy hybrydowej i stacjonarnej. 0 oznacza tylko wybrane miasto.", min=0, max=10000, domyslna=0),
    k("preferencje.prog_stawki", "K", "liczba", PRACA, "Najniższa stawka miesięczna", "Minimalna kwota miesięczna w wybranej walucie i sposobie rozliczenia (netto/brutto). 0 oznacza brak progu.", min=0, max=10000000, domyslna=0),
    k("preferencje.forma_umowy", "K", "podzbior", PRACA, "Akceptowana forma umowy", "Możesz zaznaczyć więcej niż jedną opcję. Puste = pomijam formę umowy przy ocenie ofert.", opcje=FORMY_UMOWY, domyslna=[]),
    k("preferencje.waluta_stawki", "K", "wybor", PRACA, "Waluta minimalnego wynagrodzenia", "Waluta progu minimalnego wynagrodzenia miesięcznego (przeliczana według kursu czujki).", opcje=WALUTY_STAWKI, domyslna="PLN"),
    k("preferencje.rozliczenie_stawki", "K", "wybor", PRACA, "Rozliczenie minimalnego wynagrodzenia", "Czy minimalna kwota miesięczna jest podana jako netto czy brutto.", opcje=ROZLICZENIA_STAWKI, domyslna="netto"),
    k("stopka.pl", "K", "dluga", "Stopka listu", "Stopka listu po polsku", "Własny kod HTML. Puste = stopka złożona z Twoich danych kontaktowych.",
      max_dl=3000, zwiniete=True, opcjonalny=True),
    k("stopka.en", "K", "dluga", "Stopka listu", "Stopka listu po angielsku", "Własny kod HTML. Puste = stopka złożona z Twoich danych kontaktowych.",
      max_dl=3000, zwiniete=True, opcjonalny=True),
)
# fmt: on
