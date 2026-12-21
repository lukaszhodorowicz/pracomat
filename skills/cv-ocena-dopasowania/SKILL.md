---
name: cv-ocena-dopasowania
description: Pokazuje dopasowanie kandydata do oferty pracy — procent liczony z koszyków konta (nie przez model) i uzasadnienie braków. To bramka: przy niskim wyniku dalsze kroki nie mają sensu. Use when właściciel mówi "oceń dopasowanie", "jaki score do tej oferty", "czy pasuję do oferty", "cv-ocena", albo gdy orkiestrator dopasuj-cv wywołuje krok oceny.
---

# Ocena dopasowania (bramka)

Pierwszy krok procesu. Twarda ocena, zanim wydamy pracę na research i przepisywanie.

## Wejście
- Treść oferty (link → pobierz przez `crawl-web` / `web-crawl-batch.py`; albo wklejony tekst). Oferta z czujki (LinkedIn) → pełny opis jest w Baserow db 129 tab 625, wiersz po Job URL — szybciej niż crawl.
- Baza faktów (pliki tematów lub wklejona treść).

## Procedura
1. Uruchom `python3 -m automat.reguly_sesji` dla bieżącego konta: użyj pola `ocena` (polecenie oceny wymogów w koszykach — wymogi oferty z kolumny „Wymogi” albo wypisane z ogłoszenia, koszyki konta z katalogu zatwierdzonego w panelu) oraz ustawień z grupy „Punktacja dopasowania” (wagi wymogów, wartość ⚠️) i progu `potok.prog_oceny`. Przy braku eksportu wstrzymaj ocenę.
2. Dla każdego wymogu z osobna dobierz z samego katalogu jeden koszyk i postaw znak (`✅` mocne, `⚠️` częściowe, `❌` brak, `➖` nie dotyczy) według polecenia z pola `ocena`. Procent liczy kod z koszyków konta (`automat/dopasowanie_wymogow.py` albo `python3 bin/ocena-wymogow.py przelicz`), nie Opus ani żaden model; agent niczego nie zgaduje i nie liczy procentu na własną rękę. Oferta bez ocen wymogów nie ma procentu: napisz „brak oceny” z powodem i zapytaj, czy pisać mimo to.
3. Zwróć procent policzony przez kod z ocen wymogów oraz uzasadnienie (3–7 punktów) tylko dla wymogów ⚠️ i ❌, na podstawie oferty i CV. Bez zmyśleń.

## Bramka
- **Tryb pracy** sprawdza odsiew według Profilu. Korzystaj z jego zapisanego werdyktu przy wyborze i pomiń to kryterium w ocenie punktowej.
- `score` poniżej `potok.prog_oceny` z ustawień konta → werdykt „słabe dopasowanie (X%)", NIE uruchamiaj kolejnych kroków; zapytaj, czy mimo to kontynuować.
- `score` od `potok.prog_oceny` wzwyż → przekaż dalej.
Bramką dalszych kroków jest `potok.prog_oceny`. Przy zerze bramka jest wyłączona.

## Wyjście
Zapisz `ocena.md` w katalogu roboczym (score + uzasadnienie + werdykt bramki).

## Poza zakresem
- Nie researchuje firmy ani nie przepisuje CV — to osobne skille (`cv-research-firmy`, `cv-przepisz-cv`).
