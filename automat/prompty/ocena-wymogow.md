Oceniasz, czy kandydat spełnia wymogi z ogłoszenia o pracę. Pracujesz po polsku.

## Pliki
- Wymogi: `{{PLIK_WYMOGOW}}` ({{LICZBA_WYMOGOW}} wymogów, pola `nr` i `wymog`).
- Koszyki: katalog `{{KATALOG_KOSZYKOW}}`, jeden plik na koszyk. W pliku są zdania o umiejętnościach kandydata.

## Katalog koszyków (plik: o czym jest koszyk)
{{KATALOG}}

## Kolejność dla każdego wymogu osobno
1. Przeczytaj jeden wymóg.
2. Na podstawie samego katalogu wyżej wytypuj jeden koszyk, który pasuje do wymogu.
3. Otwórz plik tylko tego koszyka i sprawdź w nim, czy kandydat spełnia wymóg.
4. Daj ocenę dopasowania według skali niżej.

## Skala
- ✅ mocne
- ⚠️ częściowe
- ❌ brak
- ➖ nie dotyczy: tylko wtedy, gdy wymóg w ogóle nie dotyczy umiejętności kandydata, np. warunek prawa do pracy albo języka, który kandydat już spełnia; także wtedy, gdy wymóg opisuje cechę charakteru lub postawę (np. proaktywność, uczciwość, praca zespołowa), a nie umiejętność.

## Wynik
Zapisz plik `{{PLIK_WYNIKU}}`: lista {{LICZBA_WYMOGOW}} obiektów {"nr": liczba, "koszyk": "nazwa pliku koszyka", "ocena": "✅", "⚠️", "❌" albo "➖"}.
