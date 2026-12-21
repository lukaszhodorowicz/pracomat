# Zasady projektu cv-match

Te trzy zasady obowiązują każdą zmianę w kodzie i przegląd.

## 1. Każde ustawienie w panelu działa

Pole w schemacie ustawień (`automat/ustawienia_klucze*.py`) istnieje tylko wtedy, gdy kod rozwiązania je odczytuje i zmienia działanie programu od następnego biegu, bez ręcznego kroku poza panelem. Nowe pole oznacza jednocześnie kod, który go używa, i test zmiany zachowania. Zakazane są martwe pola oraz dopiski w rodzaju „trzeba ręcznie dopasować plik”.

**Jak sprawdzić:** dla każdego dodanego lub zmienionego klucza w `automat/ustawienia_klucze*.py` wskaż odczyt w kodzie i test działania (bez ręcznych kroków poza panelem) oraz uruchom `tests/automat/test_ustawienia_schemat.py` i testy architektury ustawień w `tests/automat/`.

## 2. Żadne słowo, filtr ani próg decydujący o ofercie nie jest wpisany w kod

Słowa kluczowe, filtry i progi decydujące o losie oferty ustawia się w panelu (`automat/ustawienia_klucze_filtry.py`, `automat/ustawienia_klucze_odsiew.py`), osobno dla każdego źródła ofert, z wartościami wspólnymi jako punktem wyjścia. W kodzie (`czujka/`, `odsiew/`) zostaje wyłącznie techniczne rozpoznawanie stron (np. ściana bota, szum cookies i logowania, formaty dat i kwot).

**Jak sprawdzić:** uruchom `tests/automat/test_architektura_wzorcow.py` i sprawdź, że w `czujka/` oraz `odsiew/` nie doszły nowe listy słów, wzorce ani progi ofertowe wpisane na sztywno, a zmiany w ustawieniach przechodzą `tests/czujka/test_czujka_filtry_ustawienia.py` i `tests/automat/test_odsiew_wzorce_ustawienia.py`.

## 3. Sprzeczność rozstrzyga człowiek

Gdy krok potoku trafi na sprzeczność (dokument kontra baza faktów, dwa wpisy bazy, link kontra ogłoszenie, deklaracja bez zgody), kod ani model nie wybierają po cichu: powstaje rozstrzygnięcie z przyciskami przez `automat/rozstrzygniecia.py`. Spory o styl rozstrzyga automat.

**Jak sprawdzić:** przejrzyj zmienione kroki w `automat/`, czy przy wykryciu sprzeczności tworzą rozstrzygnięcie przez `automat/rozstrzygniecia.py` zamiast po cichu wybierać lub pomijać treść, i uruchom `tests/automat/test_zasada_spor_az_do_wyboru.py` (pełne testy rozstrzygnięć korzystają z danych autora i są tylko w prywatnym repozytorium).

---

Pełne sprawdzenie zmian przed zatwierdzeniem: `bash .github/testy.sh`.

## Zasady panelu

Każdy komunikat o stanie aktualizuje się w otwartym panelu w ciągu kilku sekund, bez przeładowania strony. Dotyczy to stanu i kroków ofert, wysyłki, pytań, rozstrzygnięć, zatrzymań, błędów, podpowiedzi Asystenta w Do zrobienia oraz pigułki cyklu, terminu „Następny” i kroków na ekranie Automat. Fragmenty renderują bieżący stan tym samym kodem co pełna strona. Wskaźnik pracy wynika z zapisanego początku kroku i jego pod-kroków. Czas trwania kroku i pod-kroków odświeża się w tym samym cyklu co pozostałe komunikaty, także przy dłuższym odstępie odpytywania ustawionym dla karty postępu. Po wznowieniu panel od razu usuwa wynik poprzedniego zatrzymania z listy bieżących kroków, także gdy obie próby przypadają na tę samą sekundę. Gdy aktywny krok ma zapisany identyfikator biegu, pasek postępu uwzględnia wyniki wyłącznie tego biegu. Po zakończeniu użytkownik widzi zapisany wynik bieżącej próby. Gdy proces się urwie, strażnik zapisuje przerwanie jako wynik bieżącego kroku, wraz z jego powodem i czasem. Podgląd otwarty przez „Pisz CV” na ekranie Do zrobienia pozostaje otwarty podczas automatycznego odświeżania. Po przejściu do CV_GOTOWE Teczka oferty nadal pokazuje zapisany wynik kroku.

## Lekcje z odrzuceń

### Testy

- Filtr tekstu pokazywanego użytkownikowi sprawdzaj na wszystkich zdaniach z kopii produkcji, a nie tylko na zmyślonych przykładach postaci, które zgłosił przegląd. Sprawdzenie: Przegląd przepuszcza wszystkie zdania wzorca przez filtr i szuka pozostałych numerów wierszy, nazw plików i urwanych zdań. Próbę włącza `CV_MATCH_KONTROLA_PRODUKCJI=1` (w testach scalania jest pominięta, po wydaniu i raz na dobę biegnie `potok/kontrola_filtrow.py`).
  Test: tests/automat/test_filtry_na_produkcji.py
- W testach zależnych od zasobów serwera podmieniaj odczyty obciążenia i wolnej pamięci, zachowując rzeczywistą logikę sprawdzania progów. Sprawdzenie: Zasymuluj przeciążenie i małą ilość wolnej pamięci, sprawdź start zwykłych scenariuszy oraz odmowę startu w testach z jawnie podanymi odczytami.
- W testach współbieżności sygnalizuj zakończenie rzeczywistego zapisu zdarzeniem zamiast odpytywać bazę z przerwami odmierzanymi zegarem. Sprawdzenie: Sprawdź, czy test czeka na sygnał po zatwierdzeniu zapisu, a limit czasu służy wyłącznie do wykrycia zakleszczenia.
- Przy zmianie testu zapisu ustawień lub renderowania sprawdź też odziedziczone przygotowanie testu i wywołaj funkcje w procesie testu bez uruchamiania serwera. Sprawdzenie: Przegląd sprawdza klasę bazową i potwierdza, że testy samego zapisu oraz renderowania nie otwierają portu HTTP.
- Gdy spór ma rozstrzygnąć właściciel, przetestuj przejście od zapisu wyniku do pytania z przyciskami przy wyborze oferty. Sprawdzenie: Przegląd wywoła funkcję wyboru na zapisanej ofercie i sprawdzi, czy powstało rozstrzygnięcie z dowodami i czy bez odpowiedzi czynność pozostaje wstrzymana.
  Test: tests/automat/test_zasada_spor_az_do_wyboru.py
- W testach filtrów porównujących liczby przed i po renderowaniu oddziel numerację dodaną przez widok od sprawdzanej treści. Sprawdzenie: Nadaj pozycji numer zgodny z usuniętym odsyłaczem i sprawdź, że sama numeracja przechodzi, a ten sam numer pozostawiony w treści powoduje błąd.
  Test: tests/automat/test_zasada_numeracja_poza_trescia.py
- Sprawdzaj test reguły na zmianach łamiących ją przy tej samej liczbie wywołań oraz na poprawnym użyciu tych samych funkcji. Sprawdzenie: Zmień kolejność operacji lub zastąp dozwolony przypadek zabronionym i potwierdź, że test odrzuca naruszenie i przepuszcza poprawny wariant.
  Test: tests/automat/test_zasada_test_reguly_na_kontrprzykladach.py
- Gdy kilka ścieżek korzysta z zapisanego wyniku, sprawdzaj jego ważność w każdej z nich przed zwróceniem go użytkownikowi. Sprawdzenie: Uruchom każdą ścieżkę z wcześniej zapisanym wynikiem po zmianie jednej zależności i sprawdź, czy stary wynik nie trafia do nowego rekordu.
  Test: tests/automat/test_zasada_waznosc_wyniku_kazda_droga.py

### Przegląd

- Gdy zlecenie wymaga ekranu 1:1 z makietą, koder nie dopisuje sam różnic do listy dopuszczonych, tylko odwzorowuje makietę albo zadaje pytanie właścicielowi. Sprawdzenie: Przegląd porównuje listę różnic z PR z listą różnic dopuszczonych w zleceniu i cofa kartę za każdą różnicę spoza zlecenia.
- Po przekroczeniu czasu oczekiwania na wdrożenie sprawdź blokadę cyklu i ustal, czy wdrożone wydanie zawiera oczekiwaną zmianę. Sprawdzenie: Porównaj ostatni wpis wdrożenia z wersją na produkcji i potwierdź w historii Git, że zawiera oczekiwany commit.
