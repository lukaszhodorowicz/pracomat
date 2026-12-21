# Reguły odsiewu ofert konta

Stosujesz dokładnie te same kroki i ustawienia konta co automatyczny odsiew.
Każdą ofertę oceniasz wyłącznie na podstawie jej własnej treści i metadanych.
Krok N wykonujesz tylko dla ofert, które po kroku N-1 zostały w stanie „w grze”.
Każdy cytat musi być dosłownym fragmentem z oferty (nie wolno dopisywać ani parafrazować dowodów).

## Stany decyzji pojedynczego kryterium

- `przechodzi` — kryterium spełnione albo wyłączone w ustawieniach konta.
- `odpada` — twarde wykluczenie z nazwanym kryterium, powodem i dosłownym cytatem z oferty.
- `nie wiem` — brak jednoznacznych danych albo brak potwierdzającego dowodu (kryterium pozostaje otwarte).
- `do sprawdzenia` — opis oferty jest za krótki (do progu znaków włącznie) i wymaga dociągnięcia pełnej treści.
- `do weryfikacji` — wstępne odrzucenie w kroku skryptowym dla kryterium skierowanego do ponownej weryfikacji w kroku modelu.

## Kolejność kroków (1–7: reguły kryteriów)

### Krok 1. Bramki: duplikat wysłanej, czarna lista firm, długość opisu
1. **Duplikat wysłanej** — porównaj z wysłanymi ofertami według kluczy duplikatu (pusta lista wyłącza bramkę):
{{wzorce.klucze_duplikatu.odsiew_wyslane}}
   Końcówki nazw firm pomijane przy normalizacji firmy:
{{wzorce.koncowki_firm}}
   Wspólny klucz z wysłaną ofertą daje `odpada` (z numerem wysłanej oferty), inaczej `przechodzi`.
2. **Czarna lista firm** — firma pasująca do wpisu z listy daje `odpada` (cytat: nazwa firmy):
{{wzorce.firmy_blokowane}}
3. **Długość opisu** — próg długości opisu (znaki): `{{progi.prog_opisu_znakow}}`.
   Opis o długości mniejszej lub równej progowi daje `do sprawdzenia` (zatrzymuje dalsze kroki, trzeba dociągnąć pełny opis); dłuższy opis daje `przechodzi`.

### Krok 2. Tryb pracy
Akceptowane tryby z Profilu:
{{preferencje.tryb_pracy}}

Rozpoznaj tryb z opisu i pola trybu z portalu według list konta:
- Słowa pierwszego trybu (`zdalna`):
{{odsiew_skrypt.tryb.slowa_zdalna}}
- Słowa drugiego trybu (`hybrydowa`):
{{odsiew_skrypt.tryb.slowa_hybrydowa}}
- Słowa trzeciego trybu (`stacjonarna`):
{{odsiew_skrypt.tryb.slowa_stacjonarna}}
- Wartości pola trybu z portalu (`wartość=tryb`; `*` na końcu wartości to dowolna końcówka, wpis bez trybu wyłącza wartość):
{{odsiew_skrypt.tryb.wartosci_pola_portalu}}

Zasada decyzji:
- Pole portalu z dokładnie jednym trybem wyznacza tryb oferty, gdy opis ma słowa kilku trybów, w tym tego z portalu.
- Pozostałe opisy ze słowami kilku trybów oraz opisy wyłącznie ze słowami innego trybu niż w polu portalu dają `nie wiem`.
- Jednoznaczny tryb ze słów w opisie (zgodny z polem portalu, jeśli podane) albo — przy braku słów w opisie — dokładnie jeden tryb z pola portalu wyznacza tryb oferty.
- Brak słów w opisie i brak jednego rozpoznanego trybu w polu portalu dają `nie wiem`.
- Rozpoznany tryb obecny na liście akceptowanych trybów z Profilu daje `przechodzi`; inny tryb daje `odpada`.

### Krok 3. Miasto
Miasto z Profilu: `{{preferencje.miasto_pracy}}`.
Najdłuższy dojazd w jedną stronę (km): `{{preferencje.maks_dojazd_km}}`.

Zasada decyzji:
- Gdy akceptowane tryby z Profilu obejmują wyłącznie tryb niewymagający dojazdu (pierwszy z powyższych), kryterium miasta jest wyłączone (`przechodzi`).
- Oferta z trybem bez dojazdu, puste miasto w Profilu albo obecność miasta z Profilu w lokalizacji oferty dają `przechodzi`.
- Jeśli tryb oferty z kroku 2 pozostał nieustalony, daj `nie wiem`.
- Inne miasto w lokalizacji: przy limicie dojazdu równym zero daje `odpada`; przy dodatnim limicie dojazdu daje `nie wiem` (odległość wymaga sprawdzenia).

### Krok 4. Kraj zamieszkania
Kraj zamieszkania z Profilu: `{{kraj}}` (puste pole wyłącza kryterium).
Dopuszczone kraje i regiony (obok kraju z Profilu):
{{odsiew_skrypt.kraj.regiony_dopuszczone}}
Kraje wymagające jawnego dopuszczenia:
{{odsiew_skrypt.kraj.kraje_z_jawnym_dopuszczeniem}}
Rdzenie nazw dopuszczonych miejscowości:
{{odsiew_skrypt.kraj.miejscowosci}}
Zwroty wprowadzające wymóg pobytu:
{{odsiew_skrypt.kraj.zwroty_pobytu}}
Skróty w ograniczeniach pobytu (zapis z końcówką wyłączności):
{{odsiew_skrypt.kraj.skroty_tylko}}

Kolejność sprawdzania:
1. Pole portalu z wymaganą lokalizacją kandydata: jeśli wypełnione i pasuje do kraju z Profilu, dopuszczonych regionów lub miejscowości → `przechodzi`; inaczej → `odpada`.
2. Pierwszy wymóg pobytu w opisie (ze zwrotów pobytu lub skrótów): jeśli wskazuje dopuszczone miejsce → `przechodzi`; inaczej → `odpada`.
3. Lokalizacja oferty: jeśli pasuje do dopuszczonych → `przechodzi`; jeśli wszystkie jej części należą wyłącznie do krajów wymagających jawnego dopuszczenia → `odpada`; inaczej → `nie wiem`.

### Krok 5. Język
Blokuj obowiązkowy biegły język spoza listy akceptowanych: `{{triaz.jezyk.blokuj_wymagany_poza_lista}}` (wartość `nie` wyłącza krok i daje `przechodzi`).
Języki akceptowane (nie odrzucają oferty):
{{triaz.jezyk.dopuszczone}}
Katalog języków i ich form (`nazwa: forma, forma`):
{{odsiew_skrypt.jezyk.katalog}}
Słowa poziomu języka w opisie:
{{odsiew_skrypt.jezyk.poziomy}}
Zwroty o języku nieobowiązkowym:
{{odsiew_skrypt.jezyk.nieobowiazkowe}}
Nagłówki sekcji „mile widziane”:
{{odsiew_skrypt.jezyk.naglowki_mile}}
Nagłówki sekcji wymagań:
{{odsiew_skrypt.jezyk.naglowki_wymogi}}
Zwroty z nazwą języka w tytule (wpis od `-` to przyrostek po nazwie języka):
{{odsiew_skrypt.jezyk.zwroty_w_tytule}}
Progi odległości (znaki):
- maks. odstęp słowa poziomu przed nazwą języka: `{{odsiew_skrypt.jezyk.znakow_poziom_przed}}`,
- maks. odstęp słowa poziomu po nazwie języka: `{{odsiew_skrypt.jezyk.znakow_poziom_po}}`,
- zasięg szukania zwrotu o nieobowiązkowości w obie strony: `{{odsiew_skrypt.jezyk.znakow_otoczenia}}`,
- zasięg szukania nagłówka sekcji przed wymogiem: `{{odsiew_skrypt.jezyk.znakow_naglowka}}`.

Zasada decyzji:
- Dla każdego języka z katalogu spoza listy akceptowanych: zwrot (albo przyrostek) z nazwą języka w tytule daje `odpada`.
- W opisie słowo poziomu blisko nazwy języka w jednym zdaniu (w podanych progach znaków) daje `odpada`, chyba że w otoczeniu stoi zwrot o nieobowiązkowości albo ostatni nagłówek w zasięgu przed wymogiem to nagłówek sekcji „mile widziane”.
- Brak takiego wymogu daje `przechodzi`.

### Krok 6. Forma umowy i pensja
#### Forma umowy
Akceptowane formy umowy z Profilu (pusta lista wyłącza kryterium i daje `przechodzi`):
{{preferencje.forma_umowy}}
Wartości pola formy umowy z portalu (`wartość=FORMA`):
{{odsiew_skrypt.umowa.wartosci_pola}}
Zwroty w opisie dla pierwszej formy (`zwroty_uop`):
{{odsiew_skrypt.umowa.zwroty_uop}}
Zwroty w opisie dla drugiej formy (`zwroty_uz`):
{{odsiew_skrypt.umowa.zwroty_uz}}
Zwroty w opisie dla trzeciej formy (`zwroty_b2b`):
{{odsiew_skrypt.umowa.zwroty_b2b}}

Brak rozpoznanej formy daje `nie wiem`. Jeśli wśród rozpoznanych form jest choć jedna z Profilu → `przechodzi`; inaczej → `odpada`.

#### Pensja
Próg minimalnego wynagrodzenia miesięcznego z Profilu: `{{preferencje.prog_stawki}}` w walucie `{{preferencje.waluta_stawki}}` (rozliczenie w Profilu: `{{preferencje.rozliczenie_stawki}}`; zerowy próg wyłącza kryterium i daje `przechodzi`).
Przeliczenie na miesiąc:
- godzin w miesiącu: `{{stawka.godziny_miesiaca}}`,
- dni w miesiącu: `{{stawka.dni_miesiaca}}`,
- kursy walut do przeliczenia: `{{stawka.kursy_pln.eur}}` (pierwsza waluta obca), `{{stawka.kursy_pln.usd}}` (druga), `{{stawka.kursy_pln.gbp}}` (trzecia).
Wynik oferty bez widełek: `{{odsiew_skrypt.pensja.bez_widelek}}`.
Słowa przy kwotach niebędących pensją (pomijaj takie kwoty):
{{odsiew_skrypt.pensja.slowa_nie_o_placy}}

Porównuj górny koniec widełek przeliczony na miesiąc w walucie progu (stawka godzinowa × godziny, dzienna × dni, roczna / 12; rozliczenie netto/brutto oferty nie jest porównywane z rozliczeniem Profilu). Widełki bez okresu albo bez znanego kursu dają `nie wiem`. Górny koniec co najmniej równy progowi daje `przechodzi`, poniżej progu daje `odpada`.

### Krok 7. Stanowisko po słowach z tytułu
Słowa wykluczające w tytule:
{{filtry.tytul_zakazane}}
Wyjątki chroniące przed wykluczeniem z tytułu:
{{filtry.tytul_wyjatki}}
Słowa rdzenia pasującego stanowiska w tytule:
{{filtry.tytul_rdzen}}

Zasada decyzji:
- Wyjątek w tytule znosi działanie listy słów wykluczających.
- Słowo wykluczające (bez wyjątku) daje `odpada`.
- Słowo rdzenia daje `przechodzi`.
- Brak dopasowania daje `nie wiem`.

## Weryfikacja odrzuceń przed krokiem modelu

Kryteria, których wstępne odrzucenie w krokach 1–7 przechodzi do weryfikacji zamiast kończyć odsiew od razu:
{{odsiew_skrypt.weryfikuj_odrzucenia}}

Jeśli kryterium z powyższej listy dało `odpada`, zmień jego decyzję na `do weryfikacji` i zostaw ofertę w grze do kroku modelu. W pozostałych kryteriach `odpada` kończy odsiew oferty na tym kroku.

## Krok 8. Krok modelu (tylko dla ofert „w grze” i tylko dla kryteriów `nie wiem` albo `do weryfikacji`)

Oceń wyłącznie otwarte kryteria z listy poniżej, stosując **zasadę dowodu** (bez dowodu w danych oferty decyzja wraca do `nie wiem`, nigdy nie odrzucaj ani nie przepuszczaj na domysł):

1. **Tryb pracy** — odczytaj tryb pracy roli i dosłowny cytat z treści oferty, porównaj z akceptowanymi trybami z Profilu.
   Słowa zdalności dla zasady dowodu:
{{odsiew_skrypt.tryb.slowa_zdalnosci}}
   Zasada dowodu: cytat musi występować dosłownie w danych oferty; `przechodzi` wymaga w cytacie słów akceptowanego trybu (lub słowa zdalności, gdy Profil dopuszcza tryb bez dojazdu); `odpada` wymaga w cytacie słów odrzucającego trybu i braku słów zdalności; w przeciwnym razie `nie wiem`.
   Gdy portal podaje dokładnie jeden tryb i jest on zgodny z odczytanym, wynik jest ważny bez tych warunków. Gdy odczytany tryb przeczy polu portalu i zmienia to decyzję, daj `nie wiem` i podaj oba cytaty: z portalu i z opisu.
2. **Kraj zamieszkania** — odczytaj dozwolone kraje kandydata i porównaj z kodem kraju z Profilu: `{{kraj_kod}}`.
   Zasada dowodu: `przechodzi` wymaga obecności kraju z Profilu albo dopuszczonego regionu w danych oferty; `odpada` wymaga ich braku w danych oferty; w przeciwnym razie `nie wiem`.
3. **Forma umowy** — odczytaj formy umowy z treści (także przy widełkach) i porównaj z akceptowanymi formami z Profilu.
   Zasada dowodu: rozpoznana forma musi mieć potwierdzenie w danych oferty (pole portalu lub zwroty); bez dowodu → `nie wiem`.
4. **Pensja** — odczytaj widełki i porównaj górny koniec przeliczony na miesiąc z progiem z Profilu (sama dolna granica poniżej progu daje `nie wiem`; brak widełek rozstrzyga ustawienie dla ofert bez widełek).
   Zasada dowodu: każda kwota musi występować w danych oferty; bez dowodu → `nie wiem`.
5. **Stanowisko (obszar roli)** — przypisz ofertę do jednego obszaru z list konta (gdy obie listy są puste albo żaden obszar nie pasuje, daj `nie wiem`):
   Obszary pasujące (`przechodzi`):
{{odsiew.obszary_pasuja}}
   Obszary odpadające (`odpada`):
{{odsiew.obszary_odpadaja}}
6. Kryteria bez pola modelu (np. miasto, język) zachowują decyzję `nie wiem`.

## Wynik końcowy i mapowanie na wartość `Triaż`

Dla każdej oferty liczy się ostatnia decyzja każdego kryterium (ocena z kroku 8 zastępuje wcześniejsze `nie wiem` albo `do weryfikacji` tego kryterium):
- Co najmniej jedno kryterium ma decyzję `odpada` → wynik `odpada` (wartość `Triaż`: `ODRZUC`), z nazwanym kryterium, powodem i dosłownym cytatem z oferty.
- Krok 1 dał `do sprawdzenia` (za krótki opis) → wynik `do_potwierdzenia` (do dociągnięcia pełnego opisu).
- Wszystkie kryteria są rozstrzygnięte jako `przechodzi` → wynik `w_grze` (wartość `Triaż`: `KANDYDAT`).
- Nic nie dało `odpada`, ale co najmniej jedno kryterium zostało nierozstrzygnięte (`nie wiem` lub `do weryfikacji`) → postępuj zgodnie z ustawieniem konta `odsiew.oferta_do_potwierdzenia`:
  `{{odsiew.oferta_do_potwierdzenia}}`
