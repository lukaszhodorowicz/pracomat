# Harmonogram cyklu cv-match

Jedno polecenie robi cały obieg: czujka zbiera oferty, odsiew ocenia tylko nowe z tego biegu, wybór układa kolejkę dnia, potok pisze CV, strona przeglądu się odświeża.

```
python3 -m automat.cykl --config config/automat.toml [--na-sucho] [--portal himalayas]
```

`czujka.toml` i `odsiew.toml` muszą leżeć obok `automat.toml` (albo w `[sciezki]` pola `czujka` i `odsiew`). Wszystkie trzy pliki wskazują ten sam plik magazynu SQLite.

**Próba bez skutków:** `--na-sucho` woła czujkę i wybór w trybie na sucho, a odsiew i potok (płatny model) tylko opisuje. Nic nie trafia do magazynu ani do `biegi-cyklu.jsonl`.

**Wynik:** każdy krok dopisuje wiersz (czas, status, kod, uwagi) do `biegi-cyklu.jsonl` obok `stan.db`. Kroki zależne od kroku, który padł, są pomijane: odsiew od czujki, wybór od odsiewu, potok od wyboru. Strona odświeża się zawsze.

**Kody wyjścia:** 0 bez błędu kroku, 1 któryś krok padł, 2 błąd konfiguracji, 4 inny cykl już trwa (blokada `cykl.lock` obok `stan.db`; drugi cykl kończy się od razu).

Harmonogram szukania ustawia sekcja `[harmonogram]` w `automat.toml` (dwa tryby: „co X minut/godzin”, od 15 minut do 24 godzin, albo „o wybranych godzinach” czasu polskiego, np. `12:00`). Systemowy harmonogram budzi `automat.cykl` stale co 15 minut (`StartInterval` = 900 s, `OnCalendar=*-*-* *:00/15:00`, `Interval` = `PT15M`), a cykl na starcie sprawdza ustawienie i czas ostatniego udanego startu w `stan.db`; poza porą wychodzi od razu z kodem 0 bez zakładania blokady `cykl.lock`. Dzięki temu zmiana w panelu działa od następnego budzenia bez ponownego wgrywania pliku systemu. Stary klucz `[harmonogram] co_minut` nadal działa jako tryb „co X minut” i przy zapisie w panelu przechodzi na nowy zapis. Czujka LinkedIna nie lubi gęstych zapytań z domowego łącza: nie skracaj poniżej 30 minut bez potrzeby.

Kreator pierwszego uruchomienia (`/start`, krok 6) ma przycisk „Włącz szukanie co godzinę”. Na Macu i Linuksie sam zapisuje rytm „co 1 godzinę” w ustawieniach, zakłada plik budzenia co 15 minut z Twoimi ścieżkami (`~/Library/LaunchAgents/pl.cv-match.cykl.plist` albo `~/.config/systemd/user/cv-match-cykl.service` i `.timer`) i rejestruje go w systemie (`launchctl bootstrap gui/<uid>` albo `systemctl --user enable --now cv-match-cykl.timer`). Ten sam przycisk potem wyłącza usługę. Gdy system odmówi, kreator pokazuje jego odpowiedź. Na Windowsie kreator nadal daje plik zadania do pobrania i polecenie.

Instrukcja ręczna poniżej zostaje dla instalacji bez panelu.

Wzory leżą w `config/przyklad/harmonogram/`. W każdym zamień `/sciezka/do/...` na własne ścieżki (Python z zainstalowanymi wymaganiami, katalog repozytorium, plik konfiguracji). Wgrywasz sam, świadomie.

**Program `claude`:** potok CV woła go jako podproces. Zadania z launchd i systemd mają krótki PATH (launchd: `/usr/bin:/bin:/usr/sbin:/sbin`), więc wzory ustawiają PATH z katalogiem `.local/bin` i `/opt/homebrew/bin`. Sprawdź `command -v claude` i wpisz właściwy katalog w pliku `.plist` albo `.service`; zamiast PATH możesz podać pełną ścieżkę zmienną `CLAUDE_BIN`. W Harmonogramie zadań Windows sprawdź, czy PATH konta, na którym działa zadanie, zawiera katalog z `claude`.

**Okno nowych ofert:** odsiew w cyklu bierze oferty bez triażu pobrane w ostatnich `[progi] okno_nowych_h` godzinach z `odsiew.toml` (domyślnie 24). Dzięki temu oferta z cyklu, w którym czujka albo odsiew padły w połowie, wraca w następnym. Starsze oferty bez triażu (na przykład z importu) cykl zostawia w spokoju.

## Mac (launchd)

```
cp config/przyklad/harmonogram/pl.cv-match.cykl.plist ~/Library/LaunchAgents/
# edytuj ścieżki w skopiowanym pliku
launchctl load ~/Library/LaunchAgents/pl.cv-match.cykl.plist
launchctl list | grep cv-match          # sprawdzenie
launchctl unload ~/Library/LaunchAgents/pl.cv-match.cykl.plist   # wyłączenie
```

Uśpiony Mac: launchd uruchamia zadanie po przebudzeniu.

## Linux (systemd)

```
sudo cp config/przyklad/harmonogram/cv-match-cykl.service config/przyklad/harmonogram/cv-match-cykl.timer /etc/systemd/system/
# edytuj ścieżki w .service
sudo systemctl daemon-reload
sudo systemctl enable --now cv-match-cykl.timer
systemctl list-timers cv-match-cykl.timer   # sprawdzenie
sudo systemctl disable --now cv-match-cykl.timer   # wyłączenie
```

Usługa użytkownika bez roota: skopiuj oba pliki do `~/.config/systemd/user/` i użyj `systemctl --user`.

## Windows (Harmonogram zadań)

```
schtasks /create /tn "cv-match cykl" /xml config\przyklad\harmonogram\cv-match-cykl.xml
schtasks /query /tn "cv-match cykl"        # sprawdzenie
schtasks /delete /tn "cv-match cykl" /f    # wyłączenie
```

Najpierw edytuj ścieżki w `<Command>`, `<Arguments>` i `<WorkingDirectory>`. Gdy `schtasks` odrzuci plik z powodu kodowania, otwórz go w Notatniku i zapisz jako UTF-16 LE.

## Co działa gdzie

Czujka, odsiew, wybór, potok CV i strona działają na Macu, Linuksie i Windows (blokada pliku: `fcntl` albo `msvcrt`). Wysyłka aplikacji przez przeglądarkę (`automat.wysylka_mac`) to osobne zadanie: na Macu z `config/przyklad/cv-automat-wysylka.plist` (Safari albo Chrome), na Linuksie z `cv-match-wysylka.service` i `cv-match-wysylka.timer` (Chrome; ekran wirtualny i podgląd opisane w `README-instalacja.md`, sekcja „Wysyłka na Linuksie”).
