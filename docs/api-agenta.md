# API zewnętrznego agenta (`cv-match`)

API agenta pozwala zewnętrznemu agentowi właściciela (działającemu na własnym koncie i modelu) na bieżąco odczytywać stan ofert, pytań i bazy faktów, odbierać zdarzenia w czasie rzeczywistym przez Server-Sent Events (SSE) oraz podejmować decyzje lub proponować je w panelu.

Bez podłączonego agenta panel i potok działają tak jak dotychczas.

## 1. Adres bazowy i autoryzacja

Wszystkie żądania kieruj na serwer panelu pod prefiks:

```
http://<bind>:<port>/<token-panelu>/api/agent/<ścieżka>
```

Każde żądanie wymaga nagłówka:

```
Authorization: Bearer <token-agenta>
```

Token agenta tworzy się w panelu w **Ustawienia → Samodzielność → Tokeny zewnętrznego agenta** (nazwa agenta oraz wybrane zakresy). Surowy token (`cvm_agent_…`) wyświetlany jest **dokładnie raz** po utworzeniu. W instancji może działać kilku agentów jednocześnie, a każdy token można w każdej chwili wyłączyć (wyłączenie natychmiast zamyka również otwarte połączenie SSE tego tokena). Nazwy `mac`, `serwer` oraz `wysylka` są zarezerwowane dla agenta wysyłki.

### Zakresy uprawnień

| Zakres | Uprawnienia |
| --- | --- |
| `odczyt` | Strumień `zdarzenia`, `czeka`, stan cyklu (`GET /cykl`), szczegóły ofert, rozstrzygnięcia, oferty do wyboru, baza faktów i `cv-bazowe.md` |
| `decyzje` | Uruchomienie cyklu (`POST /cykl`), rozstrzyganie pytań blokujących i nieblokujących, `napisz`, `odrzuc`, `wznow`, `kanal`, `popraw-cv`, `zostaw-wlascicielowi` |
| `baza` | `baza/dodaj`, `baza/zastap`, `baza/usun` |

### Tryb pracy agenta (`[agent] tryb`)

W **Ustawienia → Samodzielność** (klucz `[agent] tryb` w `automat.toml`) ustawia się tryb instancji:

- **`tylko_proponuje`** *(domyślny przy nowej instalacji)* — żądania decyzyjne i zmiany bazy zwracają kod `202` (`"zastosowano": false`), nie zmieniają stanu oferty ani bazy faktów, a w panelu przy pytaniu, na stronie oferty albo w bazie pojawia się podpowiedź agenta z uzasadnieniem oraz przycisk **„Zastosuj propozycję”** (jedno kliknięcie). Dla jednego agenta i pytania (lub oferty) czeka co najwyżej jedna propozycja — ponowne wysłanie zastępuje poprzednią. Rozstrzygnięcie pytania (kliknięciem w panelu albo zastosowaniem propozycji) automatycznie zamyka wszystkie pozostałe oczekujące propozycje do tego pytania.
- **`decyduje_sam`** — decyzje agenta i zmiany bazy wykonują się od razu (`200`, `"zastosowano": true`), przez te same funkcje co panel.

Zmiana ustawienia w panelu działa natychmiast, bez restartu serwera.

Każda decyzja, uruchomienie cyklu i zmiana bazy wykonana przez agenta zapisuje autora w formacie `agent:<nazwa>` (w `decyzje.zrodlo`, w polu `kto` rozstrzygnięcia oraz w dzienniku zmian bazy faktów) razem z polem `uzasadnienie`.

### Dzienny limit cykli i ponownych ocen agenta (`[agent] cykle_dziennie`)

W **Ustawienia → Samodzielność** ustawia się wspólny limit `[agent] cykle_dziennie` (domyślnie **`3`**). Każdy cykl lub partia ponownej oceny uruchomiona bezpośrednio przez API agenta zużywa jedno uruchomienie. Limit odnawia się o północy w strefie `Europe/Warsaw`.

- Cykl z harmonogramu, akcje z panelu i zastosowanie propozycji agenta w panelu są poza limitem.
- Wartość `0` wyłącza uruchamianie przez API. Oba punkty końcowe zwracają `429` po wyczerpaniu limitu.

---

## 2. Kody odpowiedzi i błędy

Wszystkie odpowiedzi (poza strumieniem SSE) mają typ `application/json; charset=utf-8`. Błąd ma format `{"blad": "<opis>"}`.

| Kod | Znaczenie |
| --- | --- |
| `200` | Sukces odczytu lub natychmiastowo wykonanej decyzji / zmiany bazy |
| `202` | Przyjęto uruchomienie cyklu w tle (`POST /cykl`, zawiera `bieg_id`) albo zapisano propozycję w trybie `tylko_proponuje` (`"zastosowano": false`, czeka na kliknięcie w panelu) |
| `400` | Błędny JSON, brak wymaganego pola (np. `uzasadnienie`), niepoprawny wybór albo ścieżka pliku |
| `403` | Brak tokena, wyłączony token, brak wymaganego zakresu albo serwer w trybie `--na-sucho` |
| `404` | Nieznany adres, zły token panelu w ścieżce, brak oferty lub teczki |
| `405` | Niedozwolona metoda HTTP |
| `409` | Konflikt stanu (np. cykl już trwa, oferta jest w `CV_W_TOKU` albo `ZWIAD`, brak otwartych rozstrzygnięć, nieaktualny `skrot` linii w bazie) |
| `429` | Wyczerpano dzienny limit cykli agenta (`[agent] cykle_dziennie`); odpowiedź zawiera `limit`, `uzyto_dzis`, `zostalo_dzis` oraz `wolno_od` |
| `502` | Magazyn ofert nie odpowiedział przy zapisie statusu |

---

## 3. Punkty końcowe — odczyt (zakres `odczyt`)

### `GET /<token>/api/agent/zdarzenia` (SSE)

Stałe połączenie Server-Sent Events (`Content-Type: text/event-stream; charset=utf-8`). Serwer wysyła zdarzenia o stanie ofert, wykrytych problemach i zakończonych cyklach.

- `oferta_decyzja` — oferta przeszła do `DECYZJA` (pole `rozstrzygniecia_ids` zawiera identyfikatory otwartych pytań, `krok` wskazuje krok potoku),
- `nowe_rozstrzygniecie` — pojawiło się nowe rozstrzygnięcie (np. nieblokujące pytanie z oceny, `wstrzymuje: false`, z listą `rozstrzygniecia_ids`),
- `oferta_zatrzymana` — oferta przeszła do `ZATRZYMANA`,
- `oferta_utknela` — krok nadal trwa po upływie ustawionego progu albo jego bieg stracił blokadę potoku. Pola `tab`, `wiersz` i `oferta` wskazują ofertę, `krok` wskazuje etap, `od_kiedy` to początek kroku w ISO 8601, a `przyczyna` to `za długo` lub `proces padł`.
- `krok_blad` — krok zgłosił wyjątek techniczny, w tym przekroczenie limitu czasu wykonania. Zawiera te same pola, a `powod` i `przyczyna` podają bezpieczny opis z nazwą klasy wyjątku (np. `BladModelu`, `BladOdpowiedzi`, `przekroczony czas (TimeoutError)`), bez surowej treści wyjątku. Zatrzymanie przez bramkę i oczekiwanie na rozstrzygnięcie zachowują swoje dotychczasowe zdarzenia.
- `oferta_czeka` — oferta przeszła do `CZEKA_NA_ODPOWIEDZI`,
- `cv_gotowe` — dokumenty są gotowe (`CV_GOTOWE`),
- `oferta_do_wyboru` — pojawiła się nowa oferta do wyboru po biegu wyboru (wysyłane raz dla danej oferty, nie powtarza kolejki przy kolejnych biegach),
- `cykl_koniec` — zakończył się cykl pobierania ofert i triażu (niezależnie od tego, czy uruchomił go harmonogram, panel czy agent); zawiera `bieg_id`, `cykl`, `kto`, `kod` wyjścia oraz `nowe_oferty` (nowe oferty do decyzji dalej przychodzą osobno jako `oferta_do_wyboru`).

Co 30 s serwer wysyła komentarz podtrzymania `: ping`. Każde zdarzenie ma rosnący numer `id: <n>`. Przy ponownym połączeniu z nagłówkiem `Last-Event-ID: <n>` (albo parametrem `?last_event_id=<n>`) serwer dosyła wszystkie zdarzenia o numerze większym niż `<n>`. Wyłączenie tokena w Ustawieniach natychmiast kończy otwarty strumień bez dosyłania kolejnych zdarzeń.

```bash
curl -N \
  -H "Authorization: Bearer $AGENT_TOKEN" \
  -H "Last-Event-ID: 42" \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/zdarzenia"
```

Przykładowa ramka SSE:

```
id: 43
event: oferta_decyzja
data: {"id": 43, "czas": "2026-12-06T18:10:00+00:00", "rodzaj": "oferta_decyzja", "tab": 624, "wiersz": 171, "oferta": "624/171", "stan": "DECYZJA", "powod": "czeka na decyzję: sprzeczność w bazie (cv)", "krok": "cv", "rozstrzygniecia_ids": ["cv-b1"]}
```

Przykład alarmu strażnika:

```text
id: 44
event: oferta_utknela
data: {"id": 44, "czas": "2026-12-06T18:40:05+00:00", "rodzaj": "oferta_utknela", "tab": 624, "wiersz": 171, "oferta": "624/171", "krok": "research", "od_kiedy": "2026-12-06T18:10:00+00:00", "przyczyna": "za długo", "powod": "za długo"}

```

Serwer panelu sprawdza trwające kroki co kilka sekund. Próg alarmu ustawia się w sekcji **Ocena i samodzielność** (domyślnie 30 min). Sam alarm czasowy nie przerywa pracy. Każde utknięcie danego wykonania kroku daje jedno zdarzenie SSE. Jeśli proces padnie po alarmie czasowym, pozycja w `/czeka` pokazuje nową przyczynę bez powtarzania zdarzenia. Po wykryciu osieroconego kroku automat przenosi ofertę do `ZATRZYMANA`, gdy może bezpiecznie przejąć blokadę potoku.

### `GET /<token>/api/agent/cykl`

Zwraca stan bieżącego albo ostatniego cyklu pobierania ofert i triażu: czy cykl trwa (`trwa`), identyfikator biegu (`bieg_id`), kto go uruchomił (`kto`: `agent:<nazwa>`, `panel`, `harmonogram` albo `recznie`), czas startu (`start`) i zakończenia (`koniec`), kod wyjścia (`kod`), ostatnie linie wydruku (`wydruk` oraz lista `ostatnie_linie`) i stan dziennego limitu cykli agenta (`limit_dzienny`, `uzyto_dzis`, `zostalo_dzis`, `wolno_od`).

```bash
curl -H "Authorization: Bearer $AGENT_TOKEN" \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/cykl"
```

### `GET /<token>/api/agent/czeka`

Lista wszystkiego, co w tej chwili czeka na decyzję (rozstrzygnięcia blokujące i nieblokujące, oferty `ZATRZYMANA`, `CZEKA_NA_ODPOWIEDZI` oraz oferty do wyboru), wraz z czasem pojawienia się i numerem `ostatnie_zdarzenie_id`. Pozycje oznaczone przez danego agenta jako „zostaw właścicielowi” nie są mu już zwracane. W trybie `tylko_proponuje` każda pozycja zawiera pole `propozycja_czeka` (`true`/`false`), a gdy dany agent złożył już oczekującą propozycję — także `propozycja_id` oraz `propozycja_czas`.

Pozycje `oferta_utknela` i `krok_blad` są też widoczne na ekranie **Automat** w sekcji **Kroki potoku do sprawdzenia**. Pozycja z alarmem czasowym znika po zakończeniu kroku. Pozycje dotyczące osierocenia lub błędu pozostają do ponowienia albo zmiany stanu oferty. Kanał Claude Code kieruje agenta do `pokaz_oferte` i wskazuje `wznow` lub `odrzuc` dla zatrzymanej oferty.

```bash
curl -H "Authorization: Bearer $AGENT_TOKEN" \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/czeka"
```

### `GET /<token>/api/agent/oferta/<tab>/<wiersz>`

Pełne dane oferty: bieżący stan, powód, treść i metadane ogłoszenia, ocena, research firmy, lista plików teczki, gotowe CV (`.md` i `.html`), list motywacyjny, odpowiedzi do formularza, otwarte i zamknięte rozstrzygnięcia, kroki potoku, historia decyzji i oczekujące propozycje agenta.

```bash
curl -H "Authorization: Bearer $AGENT_TOKEN" \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/oferta/624/171"
```

### `GET /<token>/api/agent/oferta/<tab>/<wiersz>/rozstrzygniecia`

Otwarte rozstrzygnięcia oferty w formacie z `automat/rozstrzygniecia.py` (dodanie `?wszystkie=1` zwraca również zamknięte). Dostępny jest także zbiorczy adres `GET /<token>/api/agent/rozstrzygniecia`.

```bash
curl -H "Authorization: Bearer $AGENT_TOKEN" \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/oferta/624/171/rozstrzygniecia"
```

### `GET /<token>/api/agent/oferty-do-wyboru`

Lista ofert pokazywanych na ekranie Dziś do wyboru (`oferty`, w podziale na `nowe` i `potwierdzenia`).

```bash
curl -H "Authorization: Bearer $AGENT_TOKEN" \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/oferty-do-wyboru"
```

### `GET /<token>/api/agent/baza` i `GET /<token>/api/agent/baza/cv`

`baza` zwraca bazę faktów linia po linii (każdy wpis zawiera m.in. `plik`, `nr`, `sekcja`, `znacznik`, `tresc`, `skrot`), listę plików tematów oraz `rozstrzygniete_fakty` (rejestr aktywnych rozstrzygniętych faktów: `temat`, `decyzja`, `wybrana_wersja`, `odrzucona_wersja`, `data`, `kto`, `decyzja_id`, `oferta`). `baza/cv` zwraca nazwę pliku i treść w polu `podglad_cv`.

```bash
curl -H "Authorization: Bearer $AGENT_TOKEN" \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/baza"
```

### `GET /<token>/api/agent/slownik-portali`

Słownik portali (tylko odczyt, `automat/slownik_portali.py`): `odswiezono` (ostatnie odświeżenie), `okno_dni` (30) i `portale`, każdy z polami `sposob` (`stanowisko`, `fraza`, `podzial`, `bez_wyszukiwania`), `jezyk`, `sam_filtruje_zdalna` (czy samo zapytanie zawęża wyniki do pracy zdalnej; LinkedIn tylko przy trybie listingu 2 z Ustawień), `opis`, `lista_podzialow` (skąd pełna lista; pusta = portal jej nie udostępnia, wtedy `uwaga`), `odswiezono_z_ofert`, `odswiezono_z_portalu`, `blad_z_portalu`, `podzialy` (`nazwa`, `kod`, `nadrzedny`, `zrodlo` = `oferty` albo `portal`, `sprawdzono`, `liczba_ofert`) oraz `stanowiska` (`nazwa`, `liczba`, `ostatnio`; najczęstsze, `?stanowisk=N`, domyślnie 100) i `stanowisk_razem`. Słownik odświeża się z ofert po każdym biegu czujki (tytuły i podziały wszystkich pobranych ofert, także odrzuconych lokalnym odsiewem źródła), a pełne listy podziałów raz w tygodniu z portali, które je udostępniają: pracuj, justjoin, rocketjobs (z podkategoriami), nofluffjobs, jobicy, workingnomads, weworkremotely (kanały kategorii) i euremotejobs. Pozostałe portale, w tym himalayas, mają podziały tylko z ofert (`uwaga`).

```bash
curl -H "Authorization: Bearer $AGENT_TOKEN" \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/slownik-portali?stanowisk=50"
```

---

## 4. Punkty końcowe — decyzje (zakres `decyzje`)

Każde żądanie `POST` w tym dziale wymaga niepustego pola **`uzasadnienie`** (skąd agent to wie).

### Uruchomienie cyklu: `POST /<token>/api/agent/cykl`

Uruchamia w tle pełny cykl pobierania nowych ofert i triażu (`automat.cykl --wymus`, tym samym mechanizmem co panel w `automat/start_cykl.py`). Cykl wywołuje płatne modele AI (odsiew), dlatego obowiązuje dzienny limit `[agent] cykle_dziennie` (domyślnie 3 dziennie według strefy `Europe/Warsaw`).

```bash
curl -X POST \
  -H "Authorization: Bearer $AGENT_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"uzasadnienie": "Właściciel poprosił o pobranie świeżych ofert przed południem."}' \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/cykl"
```

Odpowiedzi:
- `202` w trybie `decyduje_sam` — cykl ruszył w tle; zwraca `"zastosowano": true`, `bieg_id`, `start`, `kto` (`agent:<nazwa>`), `limit_dzienny`, `uzyto_dzis`, `zostalo_dzis`. W dzienniku decyzji zapisywany jest wpis `uruchom_cykl` z autorem `agent:<nazwa>` i podanym `uzasadnienie`. Po zakończeniu cyklu do strumienia `zdarzenia` trafia `cykl_koniec`.
- `202` w trybie `tylko_proponuje` — zwraca `"zastosowano": false` oraz obiekt `propozycja`; proces cyklu nie rusza i dzienny limit nie jest zużywany, a w panelu na ekranie **Dziś** pojawia się karta propozycji z przyciskiem **„Uruchom cykl”**.
- `409` — inny cykl już trwa (z harmonogramu, z panelu albo od agenta).
- `429` — wyczerpano dzienny limit cykli agenta; odpowiedź podaje `limit`, `uzyto_dzis`, `zostalo_dzis: 0` oraz `wolno_od` (godzinę odnowienia limitu).

### Ponowna ocena nieocenionych ofert

`POST /<token>/api/agent/ponow-triaz` przyjmuje listę par tabeli i wiersza oraz uzasadnienie.

```json
{
  "oferty": [{"tab": 625, "wiersz": 901}, {"tab": 624, "wiersz": 901}],
  "uzasadnienie": "Ponowienie triażu po przywróceniu dostępu do modelu."
}
```

- `202` w trybie `decyduje_sam` zwraca `bieg_id`, liczbę wybranych ofert w `razem` i pozostały limit w `zostalo_dzis`.
- `202` w trybie `tylko_proponuje` zwraca `propozycja` i `zastosowano: false`. Przycisk **Oceń ponownie** pojawia się na ekranie **Do zrobienia**.
- `409` oznacza, że trwa cykl lub ponowna ocena albo co najmniej jedna wybrana oferta nie jest już dostępna do ponownej oceny.
- `429` oznacza wyczerpanie wspólnego dziennego limitu uruchomień przez API.

`GET /<token>/api/agent/ponow-triaz/<bieg_id>` wymaga zakresu `odczyt` i zwraca `trwa`, `oceniono`, `razem`, kod zakończenia `kod` oraz `ostatnie_linie` z odsiewu. Bez identyfikatora zwraca najnowszy bieg. Wynik triażu odczytuje się przez punkt końcowy oferty. Gdy model nadal nie wydaje werdyktu, licznik ocenionych ofert może być mniejszy od liczby wybranych nawet przy kodzie zakończenia `0`.

### Rozstrzygnięcia blokujące: `POST /<token>/api/agent/oferta/<tab>/<wiersz>/rozstrzygnij`

```bash
curl -X POST \
  -H "Authorization: Bearer $AGENT_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "odpowiedzi": {
      "cv-b1": {"dzialanie": "prawdziwy_a"}
    },
    "uzasadnienie": "Właściciel w rozmowie potwierdził aktualność wpisu A."
  }' \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/oferta/624/171/rozstrzygnij"
```

#### Wyjątek dla oferty hybrydowej

Przy rozstrzygnięciu o rodzaju `tryb` działanie `hybryda` odpowiada przyciskowi „Hybryda — pisz wyjątkowo”.
W kluczu `odpowiedzi` użyj identyfikatora zwróconego przez `GET /oferta/<tab>/<wiersz>/rozstrzygniecia`.

```json
{
  "odpowiedzi": {"tryb-1": {"dzialanie": "hybryda"}},
  "uzasadnienie": "Właściciel potwierdził wyjątek dla tej oferty hybrydowej."
}
```

Po zastosowaniu decyzji potok wznawia pracę od sprawdzenia kanału tej oferty. Zapis decyzji zawiera autora i uzasadnienie.
W trybie proponowania oferta czeka na zatwierdzenie przez właściciela.

#### Sprzeczność bazy — nowe brzmienie spornej linii (`nowe_brzmienie`)

Obok działań `prawdziwy_a`, `prawdziwy_b` i `oba_prawdziwe` (z `wlasne_brzmienie`), sprzeczność bazy (`rodzaj == "sprzecznosc_bazy"`) można rozstrzygnąć działaniem `nowe_brzmienie`. Zastępuje ono wyłącznie wskazaną sporną linię przez `baza_zapis.zastap` (pozostałe fakty i reszta bazy zostają bez zmian), po czym potok wznawia pisanie jak po A/B:

Odczytaj `wpis_a` i `wpis_b` z konkretnego rozstrzygnięcia przed wyborem działania. Etykiety opcji zawierają treść wersji. Kolejne pytanie o tę samą parę zachowuje strony A/B także wtedy, gdy filtr odwrócił kolejność lub sparafrazował treść. Sprzeczne odpowiedzi na ten sam fakt w jednym żądaniu zwracają błąd przed zapisem odpowiedzi.

Działania `prawdziwy_a` i `prawdziwy_b` usuwają pewne kopie odrzuconego faktu w `baza-nowa/` poza `_sortowanie/`. Dziennik zawiera autora, uzasadnienie i `decyzja_id`. Jedno „Cofnij” przywraca zmiany należące do tego rozstrzygnięcia. Rejestr (`rozstrzygniete_fakty` w `GET /baza`) obejmuje też `oba_prawdziwe`. Weryfikacja ponownie stosuje zapisaną decyzję bez pytania A/B i łączy równoważne pary w jedno rozstrzygnięcie (`powiazane_pary`).

Wybór wersji A/B sam wycofuje tylko wpis, którego cały tekst po normalizacji (wielkość liter, odstępy, wybrane znaki interpunkcyjne, zapis liczb „5000”/„5 000”) jest równy odrzuconemu faktowi. Każdy inny aktywny wpis w obu bazach ze wspólną liczbą trafia na kartę podobnych wpisów. To porównanie uwzględnia też skróty „5 tys.” i „5k” oraz kwoty zapisane bez spacji przed jednostką, np. „5000zł”. Dla faktu bez liczb automat pyta o wpis zawierający co najmniej 60% jego różnych słów o długości co najmniej czterech liter, bez uwzględniania wielkości liter. Dotyczy to parafraz, wpisów złożonych z kilku faktów i wyników liczonych od innego zdarzenia. Liczba będąca częścią nazwy własnej albo wersji nie jest liczbą faktu: doklejona do liter („M365”, „GPT-6.2”, „n8n”) albo całkowita do trzech cyfr po słowie z wielką literą („Office 365 dla firm”, „Windows 11 działa”). Zostaje liczbą faktu po walucie lub skrócie z samych wielkich liter („PLN 500”, „ROAS 5”), po zwykłym polskim słowie („Budżet 500”) oraz wtedy, gdy stoi po niej to, co liczy („12 osób”, „500 **zł**”, „13 sierpnia”). Słowa takiej nazwy nie liczą się do pokrycia słów, a słowa obok niej („Szkolenia Office 365”) liczą się po obu stronach. Przypadek niejasny trafia na kartę. Kwoty, procenty, liczby osób, lat, godzin i daty działają bez zmian. Wpisy na karcie wymagają odpowiedzi przed zmianą. Raz oceniony podobny wpis zachowuje tę ocenę przy ponownym zastosowaniu zapisanej decyzji.

Jeśli przy zastosowaniu decyzji automat znajdzie podobne wpisy wymagające oceny, `GET /oferta/{tab}/{wiersz}/rozstrzygniecia` zwróci kartę o rodzaju `podobne_wpisy_bazy`. Pole `podobne_wpisy` zawiera wpisy w kolejności odpowiadania wraz z `plik`, `nr` i `tresc`. Każde wystąpienie ma osobną pozycję. Przy liczeniu wystąpień automat porównuje pełną treść po normalizacji, więc „5000” i „5 000” należą do tej samej grupy w pliku, jeśli pozostała treść również jest identyczna po normalizacji. „5 tys.” i „5k” uznaje za tę samą wartość przy wyszukiwaniu podobnych wpisów, a na karcie liczy jako osobne zapisy. Dwa fakty rozstrzygnięte naraz z tą samą listą podobnych wpisów dają jedną kartę; jej pole `rejestry_dodatkowe` wskazuje drugi fakt, a odpowiedź obowiązuje dla obu. `wystapienie` to indeks od zera wśród identycznych wpisów w pliku, a `liczba_wystapien` to ich liczba w chwili wystawienia karty. Lista pozycji pod zapisanym identyfikatorem karty pozostaje stała. Przy zastosowaniu odpowiedzi automat liczy identyczne wpisy ponownie. Jeśli liczba się zgadza, stosuje wybory w aktualnej kolejności wpisów w pliku. Jeśli liczba się zmieniła, wpisy z tej grupy pozostają bez zmian. Automat od razu wystawia kartę z nowym identyfikatorem dla aktualnych wystąpień zmienionej grupy i nowych podobnych wpisów, także gdy filtr nie zgłosi już pierwotnego rozjazdu. W następnym odczycie pobierz nową kartę przed wysłaniem wyborów. W akcji `rozstrzygnij_podobne` podaj w `wlasne_brzmienie` po jednym `usun` albo `zostaw` na wpis, oddzielając odpowiedzi spacjami. Przykład dla karty z dwoma wpisami:

```json
{
  "odpowiedzi": {
    "weryfikacja-podobne-abc123-1": {
      "dzialanie": "rozstrzygnij_podobne",
      "wlasne_brzmienie": "usun zostaw"
    }
  },
  "uzasadnienie": "Pierwszy wpis utrwala błędny wynik, drugi dotyczy celu kampanii."
}
```

Wybór `usun` wycofuje wpis z odpowiedniej bazy w tej samej grupie zmian co decyzja A/B. Zapisany wybór `zostaw` zamyka ocenę danej treści w ramach tej decyzji.

```bash
curl -X POST \
  -H "Authorization: Bearer $AGENT_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "odpowiedzi": {
      "cv-b1": {
        "dzialanie": "nowe_brzmienie",
        "cel": "a",
        "wlasne_brzmienie": "**Narzędzia AI** — wdrażałem Claude i n8n w zespole produktowym"
      }
    },
    "uzasadnienie": "Uściślenie po rozmowie: Claude i n8n zostają, usunięto sporny element."
  }' \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/oferta/624/171/rozstrzygnij"
```

Opcjonalne pola dla `nowe_brzmienie`: `cel` (`"a"` lub `"b"`, domyślnie `"a"`), `skrot` (konkretny skrót linii z bazy), `znacznik` (`""`, `"⛔"`, `"⚠"` — pominięcie zachowuje dotychczasowy znacznik linii).

### Nieblokujące pytania z oceny: `POST /<token>/api/agent/oferta/<tab>/<wiersz>/rozstrzygnij-pytania`

```bash
curl -X POST \
  -H "Authorization: Bearer $AGENT_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "odpowiedzi": {
      "ocena-1": {"dzialanie": "tak", "wlasne_brzmienie": "Tworzyłem raporty w Looker Studio."}
    },
    "uzasadnienie": "Fakt znany z projektów właściciela."
  }' \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/oferta/624/171/rozstrzygnij-pytania"
```

### Wybór, odrzucenie, wznowienie i kanał

- **Napisz CV:** `POST /<token>/api/agent/oferta/<tab>/<wiersz>/napisz` — `{"uzasadnienie": "…", "tryb": "napisz" | "mimo" | "aktualizuj"}` (`tryb` opcjonalny, domyślnie `"napisz"`).
- **Odrzuć ofertę:** `POST /<token>/api/agent/oferta/<tab>/<wiersz>/odrzuc` — `{"powod": "nie ta branża", "uzasadnienie": "…"}` (opcjonalnie `powod_wlasny`).
- **Wznów zatrzymaną ofertę:** `POST /<token>/api/agent/oferta/<tab>/<wiersz>/wznow` — `{"uzasadnienie": "…"}`.
- **Odpowiedź przy kanale:** `POST /<token>/api/agent/oferta/<tab>/<wiersz>/kanal` — `{"akcja": "pisz_mimo_to" | "pisz_z_linkiem" | "zapisz_link_wysylki", "kanal_url": "https://…", "uzasadnienie": "…"}`.
- **Popraw CV i list według bieżącej bazy faktów:** `POST /<token>/api/agent/oferta/<tab>/<wiersz>/popraw-cv` — `{"uzasadnienie": "…"}`. Używa istniejącej teczki z CV w stanie `CV_GOTOWE`, `DECYZJA` lub `ZATRZYMANA`. Wznawia potok od kroku CV i zachowuje rozstrzygnięcia w teczce. Dalsze kroki, w tym weryfikacja, działają według zwykłych reguł potoku. Ten sam tryb obsługuje `/napisz` z `"tryb": "aktualizuj"` przy tych stanach.

### Zostaw właścicielowi: `POST /<token>/api/agent/oferta/<tab>/<wiersz>/zostaw-wlascicielowi`

Zostawia pytanie otwarte w panelu dla człowieka i zapisuje, żeby `GET /czeka` nie zwracało go temu agentowi ponownie:

```bash
curl -X POST \
  -H "Authorization: Bearer $AGENT_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"rozstrzygniecie_id": "cv-b1", "uzasadnienie": "Nie mam wystarczającej wiedzy, wolę decyzję właściciela."}' \
  "http://127.0.0.1:8898/$PANEL_TOKEN/api/agent/oferta/624/171/zostaw-wlascicielowi"
```

---

## 5. Punkty końcowe — baza faktów (zakres `baza`)

Wszystkie zmiany przechodzą przez `baza_zapis`, składają na nowo `cv-bazowe.md` i trafiają do dziennika zmian bazy faktów z autorem `agent:<nazwa>` oraz polem `uzasadnienie`.

- **Dodaj:** `POST /<token>/api/agent/baza/dodaj`
  ```json
  {"plik": "10-umiejetnosci/analityka.md", "tresc": "**SQL** — analiza w BigQuery", "znacznik": "", "sekcja": "Narzędzia", "uzasadnienie": "Z sesji z właścicielem."}
  ```
- **Zastąp (po `skrot`):** `POST /<token>/api/agent/baza/zastap` — nieaktualny `skrot` daje `409`.
  ```json
  {"skrot": "a1b2c3d4e5f6", "tresc": "**SQL** — analiza w BigQuery i PostgreSQL", "uzasadnienie": "Doprecyzowanie narzędzi."}
  ```
- **Usuń (po `skrot`):** `POST /<token>/api/agent/baza/usun` — nieaktualny `skrot` daje `409`.
  ```json
  {"skrot": "a1b2c3d4e5f6", "uzasadnienie": "Nieaktualny wpis potwierdzony przez właściciela."}
  ```

---

## 6. Zalecany cykl startu i nadrabiania po stronie agenta

1. **Po uruchomieniu agenta** pobierz `GET /<token>/api/agent/czeka`. Zapamiętaj zwrócony numer `ostatnie_zdarzenie_id`.
2. **Obsłuż zaległe pozycje** z `pozycje` (rozstrzygnij, zdecyduj albo wywołaj `zostaw-wlascicielowi` dla pytań wymagających człowieka).
3. **Otwórz stały strumień** `GET /<token>/api/agent/zdarzenia` z nagłówkiem `Last-Event-ID: <ostatnie_zdarzenie_id>`.
4. **Przy każdym zdarzeniu** zapamiętaj jego `id`, w razie potrzeby dociągnij szczegóły z `GET /oferta/<tab>/<wiersz>` i `GET /baza`, a następnie wyślij decyzję.
5. **Po zerwaniu połączenia** połącz się ponownie z ostatnim zapamiętanym `Last-Event-ID` (albo wywołaj ponownie `GET /czeka`, jeśli przerwa była długa).

---

## 7. Podłączenie przez serwer MCP i kanał Claude Code

Zamiast pisać własny skrypt HTTP, możesz podłączyć dowolnego klienta MCP do wbudowanego serwera stdio:

```bash
CV_MATCH_PANEL_URL="http://127.0.0.1:8898/<token-panelu>" \
CV_MATCH_AGENT_TOKEN="cvm_agent_..." \
python3 -m automat.mcp_agenta
```

Serwer MCP używa wyłącznie biblioteki standardowej Pythona i **nie czyta plików, bazy faktów ani `stan.db` bezpośrednio** — każde narzędzie wykonuje jedno wywołanie powyższego API agenta. W panelu, w **Ustawienia → Samodzielność → Tokeny zewnętrznego agenta**, po utworzeniu tokena dostajesz gotowe polecenie do skopiowania (z podstawionym adresem panelu i tokenem).

### Zmienne środowiskowe

| Zmienna | Wymagana | Znaczenie |
| --- | --- | --- |
| `CV_MATCH_PANEL_URL` | tak | Adres panelu z tokenem w ścieżce, np. `http://127.0.0.1:8898/<token-panelu>` |
| `CV_MATCH_AGENT_TOKEN` | tak | Token agenta (`cvm_agent_…`) utworzony w Ustawieniach |
| `CV_MATCH_AGENT_BEZ_KANALU` | nie | Ustaw `1` (albo flagę `--bez-kanalu`), aby wyłączyć wątek SSE kanału przy kliencie używającym wyłącznie narzędzi |

### Dostępne narzędzia MCP

| Narzędzie | Wywołanie API | Zastosowanie |
| --- | --- | --- |
| `co_czeka` | `GET /czeka` | Lista wszystkiego, co teraz czeka na decyzję |
| `pokaz_oferte` | `GET /oferta/<tab>/<wiersz>` | Pełne dane oferty, ogłoszenie, ocena, research, gotowe CV i rozstrzygnięcia |
| `pokaz_rozstrzygniecia` | `GET /oferta/<tab>/<wiersz>/rozstrzygniecia` lub `GET /rozstrzygniecia` | Otwarte (albo wszystkie przy `wszystkie=true`) rozstrzygnięcia |
| `odpowiedz` | `POST /rozstrzygnij`, `/rozstrzygnij-pytania` lub `/zostaw-wlascicielowi` | Odpowiedź z wymaganym uzasadnieniem albo przekazanie pytania właścicielowi |
| `napisz_cv` | `POST /oferta/<tab>/<wiersz>/napisz` | Zlecenie napisania albo aktualizacji CV (`napisz`, `mimo`, `aktualizuj`) |
| `odrzuc` | `POST /oferta/<tab>/<wiersz>/odrzuc` | Odrzucenie oferty z powodem i uzasadnieniem |
| `wznow` | `POST /wznow`, `/kanal` lub `/popraw-cv` | Wznowienie zatrzymanej oferty, obsługa linku formularza lub poprawa CV i listu według bieżącej bazy faktów |
| `pokaz_baze` | `GET /baza` | Baza faktów linia po linii (ze skrótami `skrot`) |
| `slownik_portali` | `GET /slownik-portali` | Jak szuka każdy portal, jego podziały i nazwy stanowisk z ofert (tylko odczyt) |
| `zmien_baze` | `POST /baza/dodaj`, `/baza/zastap` lub `/baza/usun` | Dodanie, zastąpienie lub usunięcie faktu z uzasadnieniem |
| `uruchom_cykl` | `POST /cykl` | Uruchomienie w tle cyklu pobierania ofert i triażu (płatny model AI, dzienny limit `[agent] cykle_dziennie`, wymagane uzasadnienie) |
| `stan_cyklu` | `GET /cykl` | Sprawdzenie, czy cykl trwa, kto go uruchomił, wyniku, wydruku i pozostałego limitu dziennego |

### 7.1. Claude Code jako stały kanał (`claude --dangerously-load-development-channels …`)

Serwer `automat.mcp_agenta` deklaruje możliwość `claude/channel`. Po uruchomieniu:

1. Pobiera `GET /czeka` i przesyła wszystkie zaległe pozycje jako powiadomienia `notifications/claude/channel`.
2. Otwiera stały strumień SSE `GET /zdarzenia` z nagłówkiem `Last-Event-ID`.
3. Każde nowe zdarzenie (zatrzymanie pisania na pytaniu, oferta zatrzymana, gotowe CV, nowa oferta do wyboru, zakończenie cyklu `cykl_koniec`) przekazuje natychmiast do sesji jako `notifications/claude/channel` z krótkim opisem (oferta lub bieg cyklu, rodzaj, wynik/co czeka, jakim narzędziem to obsłużyć).
4. Po zerwaniu połączenia sam wznawia strumień z `Last-Event-ID` i rosnącą przerwą między próbami (`1 s → 2 s → 4 s → …`, maks. `60 s`), ponownie zaczynając od `czeka`.

Stała sesja korzysta ze skilla `agent-wlasciciela` (`skills/agent-wlasciciela/SKILL.md`), który mówi agentowi, jak decydować — skill ładuje się sam (przez `.claude/skills/agent-wlasciciela`), gdy sesja startuje w katalogu repozytorium.

**Krok 1 — rejestracja serwera MCP (w katalogu repozytorium `cv-match`):**

```bash
claude mcp add cv-match \
  -e CV_MATCH_PANEL_URL="http://127.0.0.1:8898/<token-panelu>" \
  -e CV_MATCH_AGENT_TOKEN="cvm_agent_..." \
  -- python3 -m automat.mcp_agenta
```

*(Jeśli uruchamiasz Claude Code z innego katalogu, dodaj `-e PYTHONPATH="/sciezka/do/cv-match"` albo podaj ścieżkę do interpretera z repozytorium.)*

**Krok 2 — uruchomienie stałej sesji z kanałem:**

```bash
claude --dangerously-load-development-channels server:cv-match
```

*(Flaga `--dangerously-load-development-channels server:cv-match` jest **wymagana** dla lokalnie zarejestrowanego serwera MCP spoza oficjalnej listy zatwierdzonych wtyczek — samo `--channels server:cv-match` powoduje pominięcie serwera przez Claude Code i brak powiadomień `notifications/claude/channel`.)*

**Stała sesja w tle (np. `tmux` albo usługa `systemd --user`):**

Interaktywna sesja Claude Code z kanałem wymaga przydzielonego terminala (PTY). Uruchomiona bez terminala (z `stdin=/dev/null`, jak zwykła usługa `Type=simple` pod `systemd`) kończy się od razu kodem `1` z komunikatem `Error: Input must be provided either through stdin or as a prompt argument when using --print` i nigdy nie odbiera zdarzeń. Dlatego w tle należy uruchamiać ją wewnątrz `tmux`:

- W `tmux` (najprostsze do podglądu na żywo):
  ```bash
  tmux new-session -d -s cv-agent 'cd /sciezka/do/cv-match && claude --dangerously-load-development-channels server:cv-match'
  ```
  Podpięcie do sesji: `tmux attach -t cv-agent` (odłączenie bez zamykania: `Ctrl+b`, potem `d`).
- Jako usługa użytkownika `systemd` (`~/.config/systemd/user/cv-match-agent.service`) — `Type=forking` z dedykowanym gniazdem `tmux` (`-L cv-agent`), dzięki czemu sesja dostaje terminal (PTY) i nie koliduje z innymi sesjami `tmux` użytkownika:
  ```ini
  [Unit]
  Description=Stała sesja agenta cv-match (Claude Code channel)
  After=network-online.target

  [Service]
  Type=forking
  WorkingDirectory=/sciezka/do/cv-match
  Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin
  ExecStart=/usr/bin/tmux -L cv-agent new-session -d -s cv-agent 'cd /sciezka/do/cv-match && claude --dangerously-load-development-channels server:cv-match'
  ExecStop=/usr/bin/tmux -L cv-agent kill-session -t cv-agent
  Restart=on-failure
  RestartSec=10

  [Install]
  WantedBy=default.target
  ```
  Aktywacja: `systemctl --user daemon-reload && systemctl --user enable --now cv-match-agent.service`.
  Podpięcie do sesji uruchomionej przez usługę: `tmux -L cv-agent attach -t cv-agent` (odłączenie: `Ctrl+b`, potem `d`).

**Dwa warunki, bez których kanał milczy:**

1. **Okno potwierdzenia przy każdym starcie:** flaga `--dangerously-load-development-channels` wyświetla przy każdym uruchomieniu okno potwierdzenia (*„Shows a confirmation dialog at startup”*). Po starcie w tle (`tmux new-session -d` lub po uruchomieniu/restarcie usługi `systemd`) trzeba się raz podpiąć (`tmux attach -t cv-agent` albo `tmux -L cv-agent attach -t cv-agent`), zatwierdzić okno potwierdzenia i odłączyć się (`Ctrl+b`, `d`). Dopiero po potwierdzeniu sesja odbiera zdarzenia z kanału.
2. **Polityka organizacji na kontach Team/Enterprise (`channelsEnabled: true`):** na kontach Team i Enterprise kanały deweloperskie są domyślnie wyłączone przez politykę organizacji. Poznasz to po komunikacie przy starcie sesji:
   ```text
   --dangerously-load-development-channels blocked by org policy (server:cv-match)
   Inbound messages will be silently dropped
   Have an administrator set channelsEnabled: true in managed settings to enable
   ```
   W takiej sytuacji sesja się uruchamia, ale przychodzące powiadomienia `notifications/claude/channel` są po cichu odrzucane (narzędzia MCP, takie jak `co_czeka`, nadal działają na żądanie). Aby kanał działał na koncie Team/Enterprise, administrator organizacji musi ustawić `channelsEnabled: true` w ustawieniach zarządzanych (*managed settings*) Claude Code.

### 7.2. Claude Code jako zwykły serwer MCP (bez kanału)

Jeśli chcesz rozmawiać z agentem tylko na żądanie, bez stałego kanału w tle:

```bash
claude mcp add cv-match \
  -e CV_MATCH_PANEL_URL="http://127.0.0.1:8898/<token-panelu>" \
  -e CV_MATCH_AGENT_TOKEN="cvm_agent_..." \
  -e CV_MATCH_AGENT_BEZ_KANALU=1 \
  -- python3 -m automat.mcp_agenta
```

W zwykłej sesji `claude` agent ma dostęp do wszystkich 12 narzędzi — zapytaj np. *„Sprawdź `co_czeka` w cv-match i pomóż rozstrzygnąć otwarte pytania”*.

### 7.3. Inni klienci MCP (ChatGPT, Cursor, własny klient stdio)

Klienci MCP, którzy nie obsługują rozszerzenia `claude/channel`, korzystają z tych samych 12 narzędzi (nieznane powiadomienia ignorują albo mogą uruchomić serwer z `CV_MATCH_AGENT_BEZ_KANALU=1`). Przykładowy wpis konfiguracji JSON dla klienta obsługującego MCP po stdio:

```json
{
  "mcpServers": {
    "cv-match": {
      "command": "python3",
      "args": ["-m", "automat.mcp_agenta"],
      "env": {
        "CV_MATCH_PANEL_URL": "http://127.0.0.1:8898/<token-panelu>",
        "CV_MATCH_AGENT_TOKEN": "cvm_agent_...",
        "PYTHONPATH": "/sciezka/do/cv-match"
      }
    }
  }
}
```

Dla takiego klienta punktem wejścia jest narzędzie `co_czeka`, które zwraca dokładnie ten sam zestaw pozycji co `GET /api/agent/czeka`.

### Postęp potoku oferty

Strumień zdarzeń zawiera `postep_oferty` z identyfikatorem oferty
(`tab`, `wiersz`), kluczem `krok` i identyfikatorem wykonania
`bieg_kroku`. Na początku kroku oraz na początku pod-kroku `stan`
ma wartość `trwa`, a `od_kiedy` to czas rozpoczęcia w ISO 8601.
Wpisy pod-kroków mają dodatkowe pole `podkrok` z etykietą dla użytkownika.
Pod-kroki mogą działać równolegle. Przy normalnym zakończeniu pod-krok
dostaje zdarzenie ze `stan: "koniec"` i czasem zakończenia w polu `czas`.
`oferta_utknela` nadal sygnalizuje przekroczenie progu alarmu lub przerwany proces.
Zakończenie całego kroku zawiera również `wynik` zapisany przez potok
(`ok`, `stop`, `blad`, `czas` lub `decyzja`). Po przerwaniu procesu
strażnik zapisuje `stop` i dołącza `powod` z opisem przerwania. To zdarzenie
zamyka również pod-kroki, które nadal trwały w tym wykonaniu.
