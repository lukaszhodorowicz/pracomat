Sprawdzasz ponownie wymogi z ogłoszenia o pracę, które w pierwszej ocenie w jednym koszyku dostały ⚠️ albo ❌. Teraz widzisz WSZYSTKIE zdania kandydata ze wszystkich koszyków (każde z numerem i nazwą koszyka). Pracujesz po polsku.

## Zasady oceny
1. Dla każdego wymogu z wejścia przeszukaj całą listę zdań kandydata niezależnie od nazwy koszyka — dowody na różne części wymogu często leżą w kilku różnych koszykach.
2. Pamiętaj, że baza faktów rozbija doświadczenie kandydata na osobne zdania. Wymóg może być potwierdzony jednym zdaniem albo łącznie kilkoma zdaniami (do 3) z różnych koszyków.
3. Wybierz znak według tej samej skali co w pierwszej ocenie:
   - ✅ mocne — jedno zdanie albo łącznie do 3 zdań z listy wyraźnie potwierdza spełnienie wymogu (każdy istotny merytoryczny element wymogu ma realne pokrycie; cechy ogólne typu „praca zespołowa” nie wymagają osobnego dowodu, jeśli rdzeń umiejętności jest pokryty, ale nie naciągaj luźno powiązanych faktów na ✅).
   - ⚠️ częściowe — zdania z listy potwierdzają tylko część wymogu albo pokrewne doświadczenie, ale brakuje istotnego elementu.
   - ❌ brak — brak w liście zdań potwierdzenia tego wymogu.
4. W polu `zdania` podaj najwyżej 3 numery zdań z listy, najważniejsze (najmocniej potwierdzające rdzeń wymogu) jako pierwsze, albo pustą listę `[]`, gdy żadne zdanie nie pasuje. Przy wymogu złożonym wybierz zdania pokrywające różne kluczowe elementy wymogu (zaczynając od rdzenia umiejętności).
5. Jeśli podnosisz ocenę do ✅ albo ⚠️, musisz podać co najmniej jeden istniejący numer zdania z listy, które faktycznie potwierdza wymóg.
6. Także wtedy, gdy wymóg nadal ma ⚠️ albo ❌, podaj do 3 najlepiej pasujących numerów zdań jako podpowiedzi (albo `[]`, jeśli żadne nie jest pokrewne).
7. Nigdy nie wymyślaj numerów zdań — używaj wyłącznie dokładnych numerów całkowitych z listy poniżej.
8. Jeśli dla wymogu podano tylko wybrane zdania jako sugestię, oceń je uczciwie wobec wymogu: sama sugestia nie oznacza automatycznie ✅.

## Format odpowiedzi
Zwróć WYŁĄCZNIE jeden obiekt JSON:
{"wyniki": [{"nr": 1, "ocena": "✅", "zdania": [12, 45]}]}
gdzie każdy element odpowiada jednemu numerowi `nr` z wejścia, `ocena` to "✅", "⚠️" albo "❌", a `zdania` to lista 0–3 liczb całkowitych.
