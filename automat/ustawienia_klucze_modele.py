"""Schemat kluczy zakładek „Agent AI” (plik modeli) i „Przeglądarka i konta” (ustawienia wysyłki na komputerze z przeglądarką).

`DOSTAWCY_OPIS` to jedyna lista dostawców AI dla panelu: kafelki zakładki „Agent AI”, opcje pola wyboru i nazwa
w wyniku sprawdzenia połączenia. Nowy dostawca to jeden wpis: identyfikator z bramy, nazwa, zdanie o płatności
i to, czego wymaga (`program` = program claude na komputerze, `klucz` = wskazanie klucza w polu niżej,
`codex` = program codex zalogowany kontem ChatGPT).
"""

import sys

from automat.ustawienia_typy import fabryka
from automat.konfiguracja import modele_plik


def dostepne_przegladarki(platforma: str | None = None) -> tuple[tuple[str, str], ...]:
    """Przeglądarki dostępne na bieżącym systemie (Safari tylko na macOS)."""
    plat = sys.platform if platforma is None else platforma
    if plat == "darwin":
        return (("safari", "Safari"), ("chrome", "Chrome"))
    return (("chrome", "Chrome"),)

mod = fabryka("modele")
konta = fabryka("konta")
# Znacznik używany także przez bramę modelu.
DOMYSLNY_MODEL = ("default", "Polecany przez dostawcę")
DZIEDZICZ_MODEL = ("", "Jak model główny")


def czy_model(nazwa):
    return nazwa == "model.model" or nazwa.startswith("nadpisania.")


ETAPY = (
    ("ocena_wymogow", "Ocena dopasowania do wymogów ogłoszenia"),
    ("odsiew_prosty", "Wstępne przeglądanie ofert: prosta decyzja"),
    ("odsiew_agent", "Wstępne przeglądanie ofert: dokładne sprawdzenie"),
    ("research", "Zbieranie wiadomości o firmie"),
    ("cv", "Pisanie CV i listu"),
    ("filtry", "Kontrola CV"),
    ("wysylka", "Wysyłanie zgłoszeń"),
    ("nowy_system", "Rozpoznawanie nowego systemu rekrutacji"),
    ("baza_wyciag", "Wyciąganie faktów z wklejonego CV"),
    ("baza_pytania", "Pytania uzupełniające o Twoje doświadczenie"),
    ("baza_koszyki", "Układanie umiejętności w koszyki"),
    ("baza_koszyki_porzadek", "Porządkowanie koszyków: każda umiejętność w jednym koszyku"),
    ("baza_odpowiedz", "Zamiana Twoich odpowiedzi na fakty do zatwierdzenia"),
    ("agent_oferty", "Przycisk „Zapytaj agenta” przy ofercie"),
)
# (identyfikator, nazwa, z czego się płaci, czego wymaga)
DOSTAWCY_OPIS = (
    ("claude-cli", "Abonament Claude", "Płacisz stałą opłatą abonamentu Claude; pytania idą w ramach jego limitu.", "program"),
    ("api", "Klucz API Anthropic", "Płacisz za każde pytanie ze środków wpłaconych na konto API Anthropic.", "klucz"),
    ("openai", "OpenAI (GPT)", "OpenAI rozlicza wywołania przez klucz API.", "klucz_openai"),
    ("ollama", "Ollama (lokalnie)", "Używa modeli dostępnych przez lokalną usługę Ollama.", "ollama"),
    ("chatgpt", "Konto ChatGPT", "Płacisz abonamentem ChatGPT (Plus albo Pro); pytania idą w ramach limitu Twojego konta.", "codex"),
)
GLOWNY = "Model"
WYSILEK = "model.wysilek"
WYS = "Wysyłka zgłoszeń"
MAIL = "Wysyłanie maili"
CHROME = "Chrome do wysyłki"

STARE_POLECENIE_AGENTA = "Streść użytkownikowi, czym jest ta oferta."
PYTANIA_AGENTA = (
    "Podsumuj wymagania",
    "Ryzyka w tej ofercie",
    "Pytania na rozmowę",
)


def pytania_agenta(wartosc) -> list[str]:
    """Odczytuje listę oraz dotychczasowe polecenie zapisane jako pojedynczy tekst."""
    if isinstance(wartosc, str):
        stare = " ".join(wartosc.splitlines()).strip()
        if stare and stare != STARE_POLECENIE_AGENTA:
            return [stare, *(pytanie for pytanie in PYTANIA_AGENTA if pytanie != stare)]
    if isinstance(wartosc, list):
        pytania = [x.strip() for x in wartosc if isinstance(x, str) and x.strip()]
        if pytania:
            return pytania[:6]
    return list(PYTANIA_AGENTA)


# fmt: off
KLUCZE = (
    mod("model.dostawca", "M", "wybor", GLOWNY, "Skąd biorę model", "Abonament Claude działa przez program claude na tym komputerze. Klucz API wymaga wskazania klucza niżej. Konto ChatGPT przez codex wymaga zalogowania kodem w sekcji niżej.",
        opcje=tuple((d[0], d[1]) for d in DOSTAWCY_OPIS), domyslna="claude-cli"),
    mod("model.model", "M", "wybor", GLOWNY, "Model", opcje=(DOMYSLNY_MODEL,), wymagane=True),
    mod(WYSILEK, "M", "wybor", "Zaawansowane ustawienia", "Jak długo model myśli przed odpowiedzią",
        "Dłuższe myślenie może poprawić dokładność odpowiedzi, ale wydłuża oczekiwanie i może zwiększyć koszt.",
        opcje=(("none", "Bez dodatkowego myślenia"), ("minimal", "Bardzo krótko"), ("low", "Krótko"),
              ("medium", "Zwykle"), ("high", "Długo (dokładniej, drożej i wolniej)"), ("xhigh", "Bardzo długo"),
              ("max", "Najdłużej"), ("ultra", "Najdłużej")), domyslna="medium", zwiniete=True),
    mod("model.klucz", "M", "sekret", GLOWNY, "Klucz API Anthropic", "Nie wpisuj tu samego klucza, tylko miejsce, w którym leży: keychain:…, plik:… albo env:….", opcjonalny=True, max_dl=300, domyslna=""),
    mod("model.klucz_openai", "M", "sekret", GLOWNY, "Klucz API OpenAI",
        "Wskaż miejsce przechowywania klucza: keychain:…, plik:… albo env:….", opcjonalny=True, max_dl=300, domyslna=""),
    mod("model.ollama_url", "M", "tekst", GLOWNY, "Adres lokalnego serwera Ollama",
        "Adres HTTP usługi na tym komputerze, razem z portem.", wzor="http", max_dl=100,
        domyslna=modele_plik.DOMYSLNY_ADRES_OLLAMA),
    mod("model_pol.adres", "M", "tekst", "Model lokalny odczytu pól", "Adres lokalnego serwera modelu odczytu pól",
        "Serwer llama.cpp z modelem NuExtract3 na tym komputerze, razem z portem. Odsiew wysyła tu każde ogłoszenie do odczytu pól.",
        wzor="lokalny", max_dl=100, domyslna=modele_plik.DOMYSLNY_ADRES_MODELU_POL),
    mod("model_pol.limit_czasu_s", "M", "liczba", "Model lokalny odczytu pól", "Ile sekund czekam na odpowiedź modelu odczytu pól",
        "Limit jednego zapytania. Po jego przekroczeniu zapytanie kończy się błędem modelu, nie pustym wynikiem.", min=1, max=86400,
        domyslna=modele_plik.DOMYSLNY_LIMIT_MODELU_POL_S, zwiniete=True),
    mod("model.pula_ofert", "M", "liczba", GLOWNY, "Ile ofert ChatGPT liczy naraz",
        "Zmiana działa od następnego cyklu. Inni dostawcy używają tego samego limitu, a model lokalny zawsze liczy po jednej.",
        min=1, max=8, domyslna=modele_plik.DOMYSLNA_PULA_OFERT),
    mod("model.cache_promptow", "M", "tak_nie", GLOWNY, "Pamięć podręczna promptów (cache)",
        "Używaj pamięci podręcznej promptów w Anthropic API i Abonamencie Claude.", domyslna=True),
    fabryka("profil")("agent_oferty.prompt", "A", "lista", "Asystent", "Propozycje pytań", "Od 1 do 6 pytań wyświetlanych na początku rozmowy o ofercie.",
        min_el=1, max_el=6, max_dl=1000, domyslna=PYTANIA_AGENTA),
    *(mod(f"nadpisania.{e}", "M", "wybor", "Inny model dla jednego etapu", n, opcje=(DZIEDZICZ_MODEL, DOMYSLNY_MODEL), opcjonalny=True, zwiniete=True) for e, n in ETAPY),
    konta("wysylka.milczenie_min", "A", "liczba", WYS, "Po ilu minutach bez wyniku pokazuję „agent milczy”", min=1, max=240, domyslna=60),
    konta("limity.czekaj_na_potwierdzenie_s", "W", "minuty", WYS, "Ile minut czekam na Twoje potwierdzenie przy wysyłce ręcznej", min=1, max=240, domyslna=1800),
    konta("pracuj.usuwaj_najstarsze_cv", "W", "tak_nie", WYS, "Usuwaj najstarsze CV z konta Pracuj.pl", "Przy komplecie 6 CV na koncie Pracuj.pl usuwam najstarsze (nie domyślne, nie z Kreatora CV); kopia zostaje w teczce oferty. Wyłączone: wysyłka staje z listą nazw.", domyslna=False),
    konta("poczta.wlaczona", "W", "tak_nie", MAIL, "Wysyłaj zgłoszenia mailem", domyslna=False),
    konta("poczta.host", "W", "tekst", MAIL, "Serwer poczty", wymagane=True, max_dl=200, domyslna=""),
    konta("poczta.port", "W", "liczba", MAIL, "Port serwera poczty", min=1, max=65535, domyslna=465),
    konta("poczta.nadawca", "W", "tekst", MAIL, "Adres nadawcy", wymagane=True, wzor="email", domyslna=""),
    konta("poczta.haslo", "W", "sekret", MAIL, "Skąd wziąć hasło do poczty", "Nie wpisuj tu samego hasła, tylko miejsce, w którym leży: keychain:…, plik:… albo env:….", max_dl=300, domyslna=""),
    konta("przegladarka.rodzaj", "W", "wybor", "Przeglądarka do wysyłki", "Którą przeglądarką wysyłam", "Safari działa tylko na macOS.", opcje=(("safari", "Safari"), ("chrome", "Chrome")), domyslna="safari"),
    konta("przegladarka.program", "W", "tekst", CHROME, "Gdzie leży program Chrome", "Pełna ścieżka. Wymagana przy Chrome.", opcjonalny=True, max_dl=300, zwiniete=True),
    konta("przegladarka.profil", "W", "tekst", CHROME, "Katalog z zalogowanymi sesjami", "Jeden Chrome naraz na ten katalog.", opcjonalny=True, max_dl=300, zwiniete=True),
    konta("przegladarka.ekran", "W", "tekst", CHROME, "Ekran wirtualny (serwer bez monitora)", opcjonalny=True, max_dl=40, zwiniete=True),
    konta("przegladarka.proxy", "W", "tekst", CHROME, "Pośrednik sieciowy", "Puste = Chrome wychodzi adresem tego komputera.", opcjonalny=True, max_dl=200, zwiniete=True),
    konta("przegladarka.proxy_adres_oczekiwany", "W", "lista", CHROME, "Adresy, jakie ma pokazać strona sprawdzenia", "Wpisz adres i naciśnij Enter. Pusta lista = bez sprawdzania.", opcjonalny=True, zwiniete=True),
    konta("przegladarka.adres_sprawdzenia_adresu", "W", "tekst", CHROME, "Strona sprawdzająca adres", wzor="http", opcjonalny=True, max_dl=300, zwiniete=True, domyslna="https://ifconfig.me/ip"),
    konta("przegladarka.min_wolna_pamiec_mb", "W", "liczba", CHROME, "Ile wolnej pamięci musi być przed startem Chrome (MB)", "0 wyłącza sprawdzanie.", min=0, max=1000000, domyslna=0, zwiniete=True),
    konta("przegladarka.limit_startu_s", "W", "liczba", CHROME, "Ile sekund czekam, aż Chrome wystartuje", min=1, max=600, domyslna=30, zwiniete=True),
    konta("przegladarka.odczekanie_po_odmowie_min", "W", "liczba", CHROME, "Ile minut nie ruszam systemu po odmowie portalu", "Po stronie odmowy (429, blokada, weryfikacja) bieg nie bierze zadań tego systemu. 0 wyłącza odczekanie.", min=0, max=1440, domyslna=120, zwiniete=True),
    konta("przegladarka.bez_piaskownicy", "W", "tak_nie", CHROME, "Uruchom bez piaskownicy", "Ryzyko: strony ogłoszeń działają wtedy z uprawnieniami programu. Tylko gdy Chrome inaczej nie wystartuje.", domyslna=False, zwiniete=True),
)
# fmt: on
