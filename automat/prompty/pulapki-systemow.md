# Pułapki systemów rekrutacyjnych dla agenta wysyłki

Wyciąg z pamięci projektu cv-match (wysyłki z 2026 roku). Nagłówek `## <system>` musi się zgadzać
z nazwą sekcji w systemy.toml; agent dostaje tylko sekcję swojego systemu.

## pracuj

- Wejście: przycisk „Aplikuj” na stronie ogłoszenia prowadzi do formularza `/aplikowanie/formularz/<id>`.
  Bez zalogowanej sesji pokazuje logowanie, a wtedy status `stop`.
- Druga ścieżka: „Aplikuj” może prowadzić do `/aplikowanie/formularz-pracodawcy/<id>`. Ekran nie ma pól,
  pokazuje tekst „Pracodawca prosi o wypełnienie swojego formularza, z którego korzysta do zbierania CV
  kandydatów” i przyciski „Kontynuuj aplikowanie” oraz „Zapisz ofertę”. To ekran pośredni formularza
  pracodawcy: „Kontynuuj aplikowanie” otwiera w nowej karcie formularz pracodawcy (adres
  `externalAtsAddress`, np. SmartRecruiters), zapisuje w Pracuj.pl samo przejście i pokazuje stronę
  `dziekujemy.pracuj.pl` z `ex=1`. CV nie idzie wtedy przez Pracuj.pl, a strona z `ex=1` nie potwierdza
  wysłania (ustalone 16.12 z kodu strony). Kod rozpoznaje ten formularz przed tobą i otwiera go od razu
  albo zatrzymuje wysyłkę. Gdy jednak trafisz na ten ekran, niczego na nim nie klikaj (narzędzie odmówi)
  i zakończ statusem `stop` z opisem ekranu.
- Formularz otwiera się z CV podpiętym z konta. Zapisz w raporcie jego nazwę. CV jest podpięte z konta
  (kod podmienia je przed formularzem), nie wgrywasz go; sprawdź w `tekst`, że nazwa podpiętego CV to
  nazwa z teczki. W próbie kod konta nie rusza, więc podpięte jest stare CV: to nie jest powód do `stop`.
- Plik wgrywasz tylko jeden: list w „Dodatkowe załączniki” (po wgraniu wyskakuje okno „Wybierz typ
  dokumentu”, wybierz „list motywacyjny”). W próbie żadnego pliku nie wgrywasz.
- „Wiadomość do pracodawcy” ma limit 500 znaków i ucina tekst bez ostrzeżenia. Wpisz ją z sekcji
  odpowiedzi (`--sekcja "Wiadomość do pracodawcy"`) i sprawdź w `pola`, czy końcówka (podpis) weszła.
- Adres e-mail jest tylko do odczytu (bierze adres konta): zostaw go.
- Komunikat „Osiągnąłeś limit posiadanych plików CV” albo „Nazwa pliku jest za długa”: status `stop`.
- Po wysyłce pokazuje się kwestionariusz pracodawcy (`kwestionariusz.pracuj.pl`). Odpowiedzi o
  pieniądze i tryb rozmowy należą do właściciela.

## linkedin

- Łatwe aplikowanie: formularz w oknie dialogowym, kilka ekranów z przyciskiem „Dalej”, na końcu
  „Przejrzyj” i „Wyślij aplikację”. Ostatniego przycisku nie klikasz nigdy (wysyła kandydat).
- Pola pliku nie ma w kodzie strony. Użyj `plik-linkedin` z selektorem przycisku „Prześlij CV”.
  Formularz domyślnie zaznacza stare CV, a po wgraniu nowe musi być zaznaczone (nazwa i dzisiejsza data).
- Opcje radio pytań często nie mają etykiet: „Yes” znajdziesz po tekście rodzica w `pola`. Stan
  czytaj po `czekaj 2`.
- Pole wyboru „Obserwuj firmę” odznacz.

## ashby

- Pola tekstowe przyjmują wartość od `wpisz`. Pola liczbowe i listy wyboru sprawdź w `pola` po
  wpisaniu, bo React potrafi ich nie zapisać.
- Formularz bywa długi: przewiń do końca i zrób spis jeszcze raz.

## lever

- Pole pliku CV jest ukryte za przyciskiem. Użyj `plik` na polu typu `file` ze spisu, nie klikaj
  przycisku (otwiera okno systemu).

## greenhouse

- API Greenhouse nie pokazuje wszystkich pól (bywa kraj, miasto, LinkedIn): zrób spis po przewinięciu.
- Formularz osadzony w ramce z innej domeny jest poza zasięgiem: status `stop`.
- reCAPTCHA blokuje automatyczną wysyłkę: opisz ją w raporcie.

## workable

- Długi tekst wpisuj przez `--sekcja` jednym poleceniem (wpisywanie po znaku zawieszało stronę).
- Po każdym pliku zrób spis i sprawdź nazwę pliku przy polu.
