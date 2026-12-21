# Wypełniacz aplikacji — instalacja (raz)

1. Otwórz `chrome://extensions`, włącz **Tryb dewelopera** (przełącznik w prawym górnym rogu).
2. Kliknij **Załaduj rozpakowane** i wskaż katalog:
   `rozszerzenie`
3. Na kafelku rozszerzenia skopiuj **ID** (32 litery).
4. W terminalu, w katalogu projektu:
   `python3 bin/zainstaluj-rozszerzenie.py <TU-WKLEJ-ID>`
5. Wróć na `chrome://extensions` i kliknij strzałkę przeładowania na kafelku.

Gotowe. Instalacja jest jednorazowa.

## Jak używać

Wejdź na ogłoszenie, dla którego jest gotowa paczka. Rozszerzenie samo rozpozna adres, wypełni pola, wgra CV i list, i pokaże panel z listą tego, co zrobiło.

Ty klikasz **wyślij**.

Gdyby panel się nie pojawił (strona doczytuje formularz z opóźnieniem) — kliknij ikonę rozszerzenia na pasku, wypełni ponownie.

## Co robi sam, a co zostaje Tobie

Wypełnia: imię, nazwisko, e-mail, telefon, LinkedIn, odpowiedzi na pytania otwarte, listy wyboru (kraj, prawo do pracy, sponsoring, zakaz konkurencji, źródło ogłoszenia, zaimki, zgoda na nagrywanie), oraz wgrywa CV i list.

Zostaje Tobie: przycisk wysyłki oraz sekcja demograficzna, która odsłania się dopiero po jego kliknięciu — tam pytania zostaw puste, przy zgodzie wybierz „I don't wish to answer" i zaznacz checkbox.

## Skąd bierze dane

Z katalogu `wyniki/<oferta>/`. Dopasowuje po adresie z pliku `do-wysylki.json`. Nowa paczka działa od razu, bez instalowania czegokolwiek.

Sprawdzenie bez przeglądarki:
`python3 bin/host-paczek.py --test "<adres ogłoszenia>"`

## Co pominięte świadomie

Rozszerzenie **nie sprawdza**, czy plik faktycznie wszedł w pole — decyzja właściciela z 30.08.2026. Znane ryzyko: pole plikowe potrafi wyglądać na wypełnione, gdy jest puste. Jeśli aplikacja przejdzie bez CV, to jest pierwsze miejsce do sprawdzenia.

## Nic nie chodzi w tle

Program czytający paczki startuje tylko wtedy, gdy rozszerzenie o coś pyta, i od razu gaśnie.
