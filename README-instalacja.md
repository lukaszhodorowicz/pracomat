# cv-match: instalacja na własnym komputerze

Jedno polecenie w Terminalu, takie samo na Macu (procesor arm64 lub x64) i na Linuksie (x64 i arm64):

```bash
curl -fsSL https://github.com/lu'kaszho'dorowicz/cv-match-wydania/releases/latest/download/instaluj.sh | bash
```

Nie potrzebujesz Gita, Homebrew ani Pythona. Polecenie:

1. sprawdza system i procesor;
2. pobiera najnowsze wydanie cv-match i sprawdza jego sumę SHA-256 (zła suma przerywa instalację, zanim cokolwiek powstanie);
3. instaluje własnego Pythona 3.12 programem [uv](https://github.com/astral-sh/uv), w katalogu cv-match;
4. zakłada środowisko i biblioteki bez pęku kluczy macOS i bez pytań;
5. sprawdza, czy jest Chrome do zamiany CV na PDF, i mówi, co zrobić, gdy go brak;
6. zakłada ustawienia z losowymi tokenami i pusty magazyn ofert (`automat.instaluj`);
7. rejestruje panel jako usługę użytkownika (launchd na Macu, systemd użytkownika na Linuksie), więc panel wstaje sam po restarcie komputera;
8. zaczyna w tle instalację [modelu lokalnego](#model-lokalny-do-odczytu-pól-ofert-wymagany) (ok. 5 GB wolnego miejsca);
9. otwiera kreator w przeglądarce i wypisuje jego adres (`http://127.0.0.1:<port>/<token>/start`).

Dalej prowadzi [kreator](#kreator). Opcje podajesz po `bash -s --`, na przykład `… | bash -s -- --bez-przegladarki`:
`--bez-przegladarki`, `--bez-modelu`, `--port N`.

## Gdzie co leży

| Co | Mac | Linux |
|---|---|---|
| Program, Python, środowisko, model | `~/Library/Application Support/cv-match` | `~/.local/share/cv-match` |
| Ustawienia | podkatalog `config/` | podkatalog `config/` |
| Twoje dane i teczki ofert | podkatalogi `dane/` i `wyniki/` | podkatalogi `dane/` i `wyniki/` |
| Bazy ofert i stanu, logi panelu | `~/.local/state/cv-automat` | `~/.local/state/cv-automat` |
| Usługa panelu | `~/Library/LaunchAgents/pl.cv-match.panel.plist` | `~/.config/systemd/user/cv-match-panel.service` |
| Polecenie `cv-match` | `~/.local/bin/cv-match` | `~/.local/bin/cv-match` |

## Aktualizacja i odinstalowanie

```bash
cv-match zaktualizuj    # nowe wydanie; ustawienia i dane zostają
cv-match odinstaluj     # usuwa program, model i usługi; o ustawienia i dane pyta
cv-match uruchom        # uruchamia panel, gdy nie działa
cv-match adres          # pokazuje adres panelu
cv-match wersja
```

Gdy Terminal nie zna polecenia `cv-match`, użyj pełnej ścieżki `~/.local/bin/cv-match`. `cv-match odinstaluj --zostaw-dane`
i `--usun-dane` odpowiadają na pytanie o dane z góry.

## Kreator

Kreator w przeglądarce prowadzi przez siedem kroków; każdy zapisuje się od razu, więc możesz przerwać i wrócić pod ten sam adres:

1. **Kim jesteś**: imię, nazwisko, e-mail, telefon, LinkedIn, kraj.
2. **Jakiej pracy szukasz**: lista stanowisk (jedno w linii), tryb pracy i portale, na których szukać.
3. **Model AI**: wybierz abonament Claude, klucz API Anthropic albo Konto ChatGPT. Wklejony klucz API trafia do prywatnego pliku w `~/.config/cv-match/`, a w `modele.toml` zostaje wskazanie `plik:…`. Konto ChatGPT połączysz kodem w zakładce **Ustawienia → Modele** ([opis](docs/logowanie-chatgpt-panel.md)). Ten krok pokazuje też „Model lokalny: pobieranie N%”, potem „działa”; gdy pokazuje „nie działa”, kliknij tam **Zainstaluj**.
4. **Narzędzia**: lista narzędzi, których brak u Ciebie nie ma być powodem odrzucenia oferty (co najmniej jedno; bez niej przeglądanie ofert nie ruszy).
5. **Twoje CV**: wklejony tekst CV, lista faktów do zatwierdzenia i kilka pytań o to, czego w CV nie ma.
6. **Samodzielność**: poziom 1 (szukam i pokazuję) albo 2 (do tego piszę CV), limit CV dziennie i rytm cyklu. Poziom 3 włącza się wyłącznie na piśmie, nie kreatorem.
7. **Próba**: przycisk uruchamia cykl na sucho (`cykl --na-sucho --portal himalayas`) bez zapisu ofert i bez płatnych wywołań modelu; kod 0 znaczy, że instalacja działa.

Minimum, żeby ruszył poziom 1: kroki 1-6 (krok 7 to tylko próba).

Model AI to jedna z trzech opcji: program `claude` (abonament Claude), klucz API Anthropic albo konto ChatGPT przez program `codex`.
Na Linuksie z kluczem API potrzebny jest jeszcze program `bubblewrap` (`sudo apt-get install -y bubblewrap`): agenci chodzą przez
program `claude`, który izoluje nim ich polecenia od klucza API. Bez niego każdy krok z agentem kończy się błędem „bubblewrap is required”.
Opcjonalnie `pdfinfo` (pakiet poppler) mierzy liczbę stron CV; bez niego pytanie o długość CV wpada do listy pytań.

Harmonogram (cykl co godzinę): launchd na Macu, systemd na Linuksie. Wzory i polecenia: [docs/harmonogram.md](docs/harmonogram.md).

# Instalacja ręczna

Wszystko poniżej to droga dla osób, które wolą wykonać kroki same albo instalują cv-match na serwerze. Polecenia
`python3 -m automat…` wydajesz z katalogu programu, w jego środowisku Pythona. Po instalacji jednym poleceniem jest to
`cd ~/.local/share/cv-match/program` (Mac: `cd ~/Library/Application\ Support/cv-match/program`) i `../venv/bin/python` zamiast `python3`.

## Ręcznie: te same kroki co polecenie z góry

Potrzebny jest Python 3.11 albo nowszy, Chrome albo Chromium (tylko do zamiany CV z HTML na PDF) i ok. 5 GB miejsca na model lokalny.

1. Pobierz paczkę, sprawdź sumę i rozpakuj:

   ```
   curl -fsSLO https://github.com/lu'kaszho'dorowicz/cv-match-wydania/releases/latest/download/cv-match.tar.gz
   curl -fsSLO https://github.com/lu'kaszho'dorowicz/cv-match-wydania/releases/latest/download/cv-match.tar.gz.sha256
   shasum -a 256 -c cv-match.tar.gz.sha256
   mkdir cv-match && tar -xzf cv-match.tar.gz -C cv-match --strip-components 1 && cd cv-match
   ```

2. Środowisko Pythona i zależności (opcje wyłączają pęk kluczy macOS, na którym instalacja potrafi wisieć kilka minut):

   ```
   python3 -m venv .venv && source .venv/bin/activate
   pip install --no-input --keyring-provider disabled -r requirements.txt
   ```

3. Instalacja:

   ```
   python3 -m automat.instaluj
   ```

   Polecenie kopiuje wzory do `config/` z losowymi tokenami, ustawia ścieżki (stan i magazyn w `~/.local/state/cv-automat/`, teczki ofert w katalogu `wyniki/` obok programu, dane kandydata w `dane/moje/`), zakłada pusty magazyn ofert, uruchamia stronę w tle, zaczyna instalację modelu lokalnego (`--bez-modelu` to wyłącza) i wypisuje adres kreatora (`http://127.0.0.1:<port>/<token>/start`). Port to pierwszy wolny od 8898. Na komputerze z przeglądarką adres otwiera się sam (`--bez-przegladarki` to wyłącza). Powtórne uruchomienie niczego nie nadpisuje: pokazuje adres i w razie potrzeby uruchamia stronę. Inny katalog konfiguracji: `--katalog-config <katalog>`.

4. Przejdź [kreator](#kreator).

5. Prawdziwy cykl: `python3 -m automat.cykl --config config/automat.toml` (odsiew i potok CV wołają model, więc kosztują; limit CV dziennie ustawia krok 6 kreatora). Stronę przeglądu pokaże ten sam adres bez `/start`: `http://127.0.0.1:<port>/<token>/`.

## Ręcznie: bez kreatora

Gdy wolisz edytować pliki sam, zamiast kroku 3 i 4 powyżej (kroki 1 i 2 zostają te same):

1. Konfiguracja: skopiuj wzory do `config/` (ten katalog jest poza gitem):

   ```
   cp config/przyklad/{automat,czujka,odsiew,modele,systemy,kandydat}.toml config/
   ```

   W `config/automat.toml` ustaw `[strona] token` na własny losowy ciąg (co najmniej 20 znaków, `python3 -c "import secrets; print(secrets.token_urlsafe(24))"`) i `[sciezki] wyniki` na katalog, w którym mają leżeć teczki ofert. Pole `[sciezki] dane` ustaw na katalog z bazą faktów (krok 2 poniżej). Samodzielny odsiew pobiera katalog danych z `[sciezki] dane` w `config/odsiew.toml`. W `config/modele.toml` wybierz dostawcę modelu. W `config/kandydat.toml` wpisz własne dane kandydata i wskaż go w `[sciezki] kandydat` w `automat.toml` (stąd idą nazwy plików do wysyłki i stopka listu motywacyjnego). Przykładowe ścieżki `/sciezka/do/...` w `[sciezki]` (`wyniki`, `stan_db`) zamień na własne albo usuń linię `stan_db` (domyślnie `~/.local/state/cv-automat/stan.db`).

2. Baza faktów o kandydacie. Załóż katalog `dane/moja-baza/baza-nowa/` z podkatalogami `00-rdzen`, `10-umiejetnosci` i `20-bank`, a w nich pliki `.md` z własnymi faktami (jedna linia to jeden fakt); obok połóż bazowe CV `cv-bazowe.md`. Najprościej zrobi to za Ciebie krok 5 kreatora.

   Potem w `config/automat.toml` ustaw `dane = "dane/moja-baza"`, a w `config/odsiew.toml` `dane = "dane/moja-baza"`. Bez bazy faktów w katalogu danych potok CV odmawia startu z nazwą brakującego katalogu.

3. Pusty magazyn ofert (plik `oferty.db` w `~/.local/state/cv-automat/`):

   ```
   python3 bin/utworz-magazyn.py --config config/automat.toml
   ```

4. Próba bez skutków i bez płatnych wywołań modelu:

   ```
   python3 -m automat.cykl --config config/automat.toml --na-sucho --portal himalayas
   ```

   Kod wyjścia 0 i wiersze `czujka`, `odsiew`, `wybor`, `potok`, `strona` w `biegi-cyklu.jsonl` (obok `stan.db`) znaczą, że instalacja działa. Bez `--portal` czujka odpytuje wszystkie portale z `czujka.toml`.

5. Zainstaluj i uruchom [wymagany model lokalny](#model-lokalny-do-odczytu-pól-ofert-wymagany): `python3 -m automat.model_lokalny zainstaluj`.

6. Prawdziwy cykl: to samo polecenie bez `--na-sucho`. Odsiew i potok CV wołają model, więc kosztują (limit CV dziennie ustawia `limit_cv_dziennie` w `automat.toml`, na start zostaw poziom 1 albo 2). Stronę przeglądu pokaże adres `http://127.0.0.1:8898/<token>/`.

## Model lokalny do odczytu pól ofert (wymagany)

Model lokalny jest częścią cv-match. Polecenie instalacji z góry tej strony i instalator (`python3 -m automat.instaluj`) zaczynają jego instalację same, w tle.
To samo robi jedno polecenie, takie samo na Macu i na Linuksie:

```bash
python3 -m automat.model_lokalny zainstaluj
```

Polecenie:

1. rozpoznaje system i procesor (macOS arm64 i x64, Linux arm64 i x64) i pobiera właściwe archiwum
   llama.cpp **b13171** oraz model **NuExtract3-Q6_K.gguf** (Apache-2.0, ok. 3,6 GB); sumy SHA-256 obu plików
   są zapisane w kodzie, plik ze złą sumą jest usuwany;
2. przed pobraniem sprawdza miejsce na dysku (pliki i 1 GB zapasu) i mówi, ile brakuje;
3. po przerwaniu (brak sieci, zamknięty terminal) uruchomione jeszcze raz dociąga resztę pliku;
4. zakłada usługę użytkownika, która wstaje sama: na Macu launchd
   (`~/Library/LaunchAgents/pl.cv-match.model.plist`, z akceleracją Metal z archiwum), na Linuksie systemd
   użytkownika (`~/.config/systemd/user/cv-match-model.service`); model nasłuchuje wyłącznie na `127.0.0.1`,
   na porcie z `[model_pol]` w `config/modele.toml`, a liczba wątków wynika z liczby rdzeni;
5. czeka do 300 sekund, aż `/health` odpowie.

Pliki leżą w katalogu danych użytkownika: `~/Library/Application Support/cv-match/model` (Mac) albo
`~/.local/share/cv-match/model` (Linux); tam też są logi `model.log` (Mac) i `instalacja.log`. Na Linuksie log usługi
pokazuje `journalctl --user -u cv-match-model.service`. Model wymaga ok. 4 GB RAM; karta graficzna jest zbędna.

Stan widać w panelu: **Ustawienia → Agent AI** i krok 3 kreatora pokazują „Model lokalny: działa”, „nie działa”
albo „pobieranie N%” oraz przyciski **Zainstaluj** i **Uruchom ponownie**. W terminalu:

```bash
python3 -m automat.model_lokalny stan
python3 -m automat.model_lokalny uruchom-ponownie
```

Inny port ustawisz w panelu (Agent AI → ustawienia zaawansowane, adres modelu odczytu pól) albo w
`config/modele.toml`; potem kliknij **Zainstaluj**, a usługa przejdzie na nowy port.

```toml
[model_pol]
adres = "http://127.0.0.1:8904"
limit_czasu_s = 2400
```

Bez działającej usługi krok modelu kończy się błędem. Oferty z otwartymi
kryteriami czekają wtedy na następny cykl. Awaria modelu nigdy ich nie
odrzuca. Krok jest obowiązkowy i nie ma ustawienia, które go wyłącza.

### Serwer z usługą systemową (root)

Na serwerze model może działać jako usługa systemowa zamiast usługi użytkownika (pliki `vps/model-pol-pobierz.sh` i `vps/cv-model-pol.service` są w repozytorium źródłowym, nie w paczce wydania): `vps/model-pol-pobierz.sh KATALOG`
pobiera i sprawdza model, `/etc/cv-match/model-pol.env` podaje zmienne `MODEL_POL_PROGRAM`, `MODEL_POL_PLIK`,
`MODEL_POL_PORT`, `MODEL_POL_WATKI`, `MODEL_POL_NICE`, a `vps/cv-model-pol.service` uruchamia
`vps/model-pol-start.sh`. Panel pokazuje wtedy „działa” z dopiskiem, że model uruchomiono poza cv-match.

## Jak daleko wstecz

Dwa ustawienia decydują, ile starszych ofert automat bierze, a więc ile płacisz za pierwszy bieg i po przerwie:

- **Ocena (odsiew):** `okno_nowych_h` w sekcji `[progi]` pliku `odsiew.toml`. Cykl ocenia oferty bez oceny pobrane w tylu ostatnich godzinach; wzór ma 24. Starszych nie nadrabia nigdy: zostają w bazie bez oceny i nie kosztują.
- **Pobieranie z LinkedIna (czujka):** `okno_zasiew_s` w `czujka.toml`, w sekundach. Tyle wstecz sięga pierwszy bieg (albo bieg po utracie pliku stanu); dalej czujka sama liczy okno od ostatniego udanego biegu, w granicach `okno_podloga_s` i `okno_sufit_s` (sufit to też największa przerwa, jaką nadrobi po wyłączonym komputerze).

Im większe okna, tym więcej ofert do oceny modelem i dłuższy pierwszy bieg.

## Opcjonalnie

- **Crawl4AI** (render stron z JS): `[opisy] crawl4ai_url` w `odsiew.toml` i `automat.toml`. Bez niego agenci czytają strony zwykłym pobraniem HTTP (`automat/narzedzia/czytaj_strone.py`).
- **Baserow zamiast SQLite:** `magazyn = "baserow"` i sekcja `[baserow]` w `automat.toml`. Token podajesz jako `plik:<ścieżka>` (domyślnie), `env:<ZMIENNA>` albo `keychain:<nazwa>` (tylko Mac).
- **Poczta:** kanał wysyłki mailem jest wyłączony, dopóki nie ustawisz `[poczta] wlaczona = true` w `wysylka-mac.toml`. Cykl działa bez niej.
- **Własne agenty-filtry:** `[sciezki] agenci` w `automat.toml` wskazuje katalog z własnymi plikami; domyślnie `automat/agenci/`.

## Wysyłka aplikacji przez przeglądarkę

Wysyłka (`automat.wysylka_mac`) steruje przeglądarką, w której jesteś zalogowany do portalu pracy. Na macOS działa Safari (`osascript`). Na Linuksie, w Windows i na Macu działa też Chrome (`[przegladarka] rodzaj = "chrome"` w `wysylka-mac.toml`). Wpisy `keychain:` wymagają Maca; wszędzie możesz zamiast nich użyć `plik:` albo `env:`.

### Logowanie do portali z panelu

Wysyłka działa na sesji, którą zapisuje Chrome w profilu automatu, więc do każdego portalu logujesz się raz, a potem gdy sesja wygaśnie. Robisz to z panelu, bez terminala (tylko Chrome, `[przegladarka] rodzaj = "chrome"` w `wysylka-mac.toml`):

1. Otwórz panel: **Ustawienia → Przeglądarka i konta**, sekcja **Konta portali**. Każdy system z adresem logowania w `systemy.toml` ma tam wiersz ze stanem („Zalogowane, sprawdzone 20.11 07:10”, „Niezalogowane: …”, „Nie sprawdzono”).
2. Kliknij **Zaloguj się**. Na Twoim ekranie otworzy się okno Chrome ze stroną logowania portalu (panel nie czeka na nie: wiersz zmienia stan na „Trwa logowanie” po odświeżeniu strony).
3. Zaloguj się w tym oknie sam, łącznie z kodem SMS, 2FA i captchą.
4. Wróć do panelu i kliknij **Gotowe**. Automat sprawdzi sesję, zamknie okno Chrome (dopiero wtedy ciasteczka zapisują się w profilu) i pokaże wynik w wierszu. Gdy nie klikniesz „Gotowe” w ciągu 15 minut, logowanie kończy się stanem „Nie dokończono logowania” (limit zmienisz w `wysylka-mac.toml`: `[przegladarka] limit_logowania_s = 900`).
5. **Sprawdź logowanie** otwiera Chrome na chwilę i sprawdza, czy sesja jeszcze żyje, bez logowania.

Panel szuka ustawień wysyłki tam samo co formularz w tej zakładce: w pliku z `CV_MATCH_MAC_CONFIG`, a gdy zmiennej nie ma, w `wysylka-mac.toml` obok `automat.toml` (po instalacji kreatorem to katalog `config/`). Bez tego pliku sekcja pokazuje tylko zdanie, jak ją włączyć. Stan sesji leży w `sesje.json` w katalogu `[sciezki] stan` z `wysylka-mac.toml`, a wyjście procesu logowania w `logowanie-<system>.log` obok niego. Logowanie i bieg wysyłki używają tego samego profilu Chrome, więc nie ruszą naraz: gdy trwa bieg, wiersz zostaje bez zmian, a próbę ponów po jego końcu.

Na serwerze bez monitora okno Chrome pojawia się na ekranie wirtualnym: zobaczysz je w podglądzie VNC (opis niżej). Reszta jest ta sama: **Zaloguj się** w panelu, logowanie w oknie z podglądu, **Gotowe** w panelu.

### Wysyłka na Linuksie

Potrzebujesz Chrome albo Chromium, `bubblewrap` (patrz wyżej) i Pythona z `pip install -r requirements.txt` (jest tam `websocket-client`, którym program steruje Chrome).

1. **Ustawienia.** Skopiuj `config/przyklad/wysylka-mac.toml` do `config/wysylka-mac.toml` i w sekcji `[przegladarka]` odkomentuj: `rodzaj = "chrome"`, `program` (np. `/usr/bin/google-chrome`) i `profil` (katalog na zalogowane sesje, tylko do użytku automatu). W `config/systemy.toml` zostaw `adres_logowania` i `adres_sprawdzenia_sesji` z wzoru.
2. **Komputer z monitorem.** Zostaw `ekran` pusty: Chrome otworzy okno na Twoim ekranie. Xvfb i podgląd VNC są niepotrzebne.
3. **Serwer bez monitora.** Chrome potrzebuje okna, więc daj mu ekran wirtualny i podgląd:
   - zainstaluj `xvfb` i `x11vnc`, ustaw hasło podglądu: `x11vnc -storepasswd ~/.vnc/passwd`;
   - skopiuj z `config/przyklad/harmonogram/` pliki `cv-match-ekran.service` i `cv-match-podglad.service`, popraw w nich ścieżki, włącz je (`systemctl enable --now`). Numer ekranu w obu plikach musi być równy `ekran` w `wysylka-mac.toml` (we wzorze `:98`);
   - podgląd słucha tylko na `127.0.0.1`. Wchodzisz do niego tunelem: `ssh -L 5998:127.0.0.1:5998 <użytkownik>@<serwer>`, potem na Macu Finder → Połącz z serwerem → `vnc://127.0.0.1:5998`. Nie otwieraj portu 5998 na zewnątrz.
4. **Logowanie do portalu.** Raz na system, a potem gdy sesja wygaśnie. Pierwsza droga to panel (sekcja „Logowanie do portali z panelu” wyżej; na serwerze okno widać w podglądzie). Zapas z terminala: `python3 -m automat.chrome_logowanie --config config/wysylka-mac.toml --system pracuj` (albo `linkedin`). Otworzy się okno Chrome ze stroną logowania (na serwerze zobaczysz je w podglądzie). Zaloguj się sam, łącznie z kodem SMS, 2FA i captchą, i wciśnij Enter w terminalu. Polecenie sprawdzi sesję i napisze `sesja pracuj: zalogowana`. Gdy w trakcie biegu wysyłki napiszesz to polecenie, odpowie `inny bieg wysyłki trwa`; spróbuj po jego końcu.
5. **Harmonogram.** Skopiuj `cv-match-wysylka.service` i `cv-match-wysylka.timer` (bieg co 5 minut, jedno zadanie na bieg). Włącz timer dopiero po pierwszej udanej próbie ręcznej.

Gdy sesja wygaśnie, bieg zatrzyma zadanie z powodem `sesja pracuj wygasła: uruchom python3 -m automat.chrome_logowanie --system pracuj` i zapisze w panelu stan „Niezalogowane”; zaloguj się ponownie (najprościej przyciskiem **Zaloguj się** w panelu) i kliknij „wyślij” jeszcze raz.

**Gdy strona pokaże „portal odrzucił połączenie”.** To znaczy, że portal (429, Cloudflare, „nietypowa aktywność”, prośba o weryfikację) nie wpuścił Chrome z adresu tego komputera, a program niczego nie ponawia ani nie omija. Zadanie zostaje zatrzymane, a system stoi przez `odczekanie_po_odmowie_min` minut (domyślnie 120), żeby nie dobijać się do portalu. Co dalej, decydujesz Ty: (a) kliknij „wyślij z mojej ręki” i przejdź weryfikację w oknie (podgląd VNC albo własny ekran); zadziała to dopiero po odczekaniu albo po usunięciu wpisu systemu z `odmowy.json` w katalogu `sciezki.stan`, (b) uruchom automat na komputerze w domu, z domowym adresem, (c) wpisz w `[przegladarka] proxy` własne proxy, jeśli je masz.

## Raport ofert

Skill `skills/raport-ofert` (tylko w repozytorium źródłowym) składa plik HTML, który zawiera token Baserow (jeśli go ustawisz). Nie udostępniaj tego pliku nikomu.

## Dane prywatne

Paczka wydania zawiera wyłącznie kod, wzory ustawień i tę instrukcję. Twoje ustawienia, dane, teczki ofert i bazy leżą poza katalogiem programu (tabela „Gdzie co leży”), więc aktualizacja ich nie rusza.

## Ślady ofert w Langfuse

W `automat.toml` uzupełnij `[langfuse]` polami `adres` (np. `https://cloud.langfuse.com`),
`klucz_publiczny` i `klucz_tajny`. Klucz tajny podaj jako `plik:/ścieżka`, `env:ZMIENNA`
albo `keychain:nazwa`. Puste pole wyłącza eksport. Zmiana obowiązuje od następnego biegu.

Po włączeniu czujka, odsiew i przeliczenie pytań o tryb pracy wysyłają do wskazanej
instancji pełne dane śladu, w tym opisy ofert, argumenty narzędzi, prompty i odpowiedzi modeli.
Sekrety są maskowane. Sesja `<tabela>/<wiersz>` grupuje ślady kolejnych etapów oferty.
Awaria eksportu daje ostrzeżenie w logu i pozwala kontynuować bieg.
