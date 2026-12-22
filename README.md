# Pracomat

**Polski** | [English](README.en.md)

Pracomat szuka ofert pracy na 13 portalach, sprawdza, które pasują do Twojego CV, i do wybranych ofert pisze dopasowane CV oraz list motywacyjny. Potem agenci AI porównują każdy dokument z bazą faktów, czyli z listą faktów o Tobie, którą zatwierdzasz. Sprawdzają, czy w dokumencie nie ma pracodawców, dat, liczb ani umiejętności spoza tej listy.

Działa na Twoim komputerze (macOS albo Linux), a obsługujesz go w przeglądarce. Oferty ocenia i dokumenty pisze model AI, z którego Pracomat korzysta przez Twój abonament Claude, Twój klucz API Anthropic albo Twój abonament ChatGPT.

> [!WARNING]
> **Wczesna wersja (0.1.0).** Pracomat nie jest skończony. Będą błędy i niedokończone moduły, a ustawienia mogą się zmieniać z wersji na wersję. Polecenia, ścieżki plików i usługi systemowe mają jeszcze starą nazwę projektu, `cv-match`.

![Ustawienia Pracomatu: poziom samodzielności, dzienny limit CV i jakość CV](docs/zrzuty/ustawienia.png)

## Co robi Pracomat

1. **Szuka ofert.** Przegląda 13 portali: LinkedIn, Pracuj.pl, Just Join IT, RocketJobs, No Fluff Jobs, Himalayas, Jobicy, RemoteOK, We Work Remotely, Working Nomads, EU Remote Jobs, Remote Rocketship i kategorię Jobs na forum społeczności n8n. Wpisujesz frazy, których Pracomat ma szukać, i włączasz albo wyłączasz każdy portal.
2. **Odsiewa.** Model AI porównuje każdą ofertę z Twoim CV i Twoimi wymaganiami: tryb pracy, miejsce, język. Przy każdej odrzuconej ofercie widzisz, dlaczego odpadła.
3. **Pisze dokumenty.** Do wybranej oferty zbiera informacje o firmie, przepisuje CV pod ofertę, pisze list motywacyjny i zapisuje oba jako PDF.
4. **Sprawdza dokumenty.** Każdy dokument sprawdza pięciu agentów AI, a każdy z nich patrzy na co innego:
   - czy fakty zgadzają się z bazą faktów (bez nowych pracodawców, dat, liczb i technologii);
   - czy dokument nie obiecuje za Ciebie niczego bez Twojej zgody (przeprowadzka, tryb pracy, dostępność, pensja);
   - czy tekst jest jasny;
   - czy dokument jest w języku oferty;
   - czy pasuje do wymagań oferty.

   Gdy agenci mają uwagi do stylu, języka albo dopasowania, Pracomat sam poprawia dokument, domyślnie najwyżej 2 razy (w ustawieniach od 0 do 3; 0 wyłącza poprawki). Gdy dokument podaje fakt spoza bazy faktów albo obiecuje coś w Twoim imieniu, Pracomat sam tego nie poprawia, tylko pyta Cię w panelu (punkt 5). Agenci to też modele AI i mogą się pomylić, więc przeczytaj dokumenty, zanim je wyślesz.
5. **Pyta, gdy dane są sprzeczne.** Jeśli dokument i baza faktów mówią co innego albo dokument obiecuje coś bez Twojej zgody, Pracomat wstrzymuje pracę nad tym dokumentem i zadaje Ci w panelu pytanie. Odpowiadasz, klikając jeden z przycisków pod nim. Sam nie rozstrzyga, która wersja jest prawdziwa.

Ustawiasz poziom samodzielności Pracomatu. Na poziomie 1 (domyślnym) Pracomat szuka, odsiewa i pokazuje oferty, a pisanie CV uruchamiasz jednym kliknięciem. Na poziomie 2 pisze też CV bez Twojego kliknięcia, aż do dziennego limitu. Wysyłanie zgłoszeń to osobna część programu, na razie eksperymentalna (tabela niżej).

## Co działa, a co jeszcze nie

| Część | Katalog | Stan |
|---|---|---|
| Szukanie ofert na portalach | `czujka/` | Działa |
| Odsiew ofert | `odsiew/` | Działa |
| Pisanie CV i listu ze sprawdzaniem | `automat/` | Działa; instrukcje dla modelu AI wciąż dostrajamy |
| Panel i kreator pierwszego uruchomienia | `automat/` | Działa; dodane w grudniu 2026 |
| Instalator na macOS i Linuksa | `automat/instaluj.py` | Działa, mało sprawdzony; znany błąd w zgłoszeniu [#1](https://github.com/lukaszhodorowicz/pracomat/issues/1) |
| Wypełnianie i wysyłka formularzy w Twojej przeglądarce | `automat/` | Eksperymentalne |
| Wysyłanie zgłoszeń mailem | `automat/` | Domyślnie wyłączone, eksperymentalne |
| Windows | | Nieobsługiwany |

## Czego potrzebujesz

- macOS (Apple silicon albo Intel) albo Linux (x64 albo arm64)
- Python 3.11 albo nowszy
- Ok. 5 GB wolnego miejsca na dysku i 4 GB pamięci RAM na model lokalny, który wyciąga z ogłoszeń dane, np. tryb pracy. Model instaluje się sam (NuExtract3 na llama.cpp).
- Google Chrome albo Chromium, do zapisu dokumentów w PDF
- Dostęp do modelu AI na jeden z trzech sposobów: abonament Claude (przez program `claude`, czyli Claude Code), klucz API Anthropic albo abonament ChatGPT (przez program `codex`)

## Szybki start

```bash
git clone https://github.com/lukaszhodorowicz/pracomat.git
cd pracomat
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 -m automat.instaluj
```

Ostatnie polecenie kopiuje przykładowe pliki ustawień do `config/` i zakłada pustą bazę ofert. Potem uruchamia panel w tle, zaczyna instalować model lokalny i wypisuje adres kreatora (`http://127.0.0.1:<port>/<token>/start`). Jeśli uruchomisz to polecenie drugi raz, nie nadpisze niczego, co już utworzyło.

Kreator ma siedem kroków:

1. Kim jesteś.
2. Który model AI.
3. Twoje CV, fakty z niego i kilka pytań o to, czego w nim brakuje.
4. Jakiej pracy szukasz i na których portalach.
5. Narzędzia, których jeszcze nie znasz, a które nie mają być powodem odrzucenia oferty.
6. Ile Pracomat może robić sam i dzienny limit CV.
7. Próba na sucho.

Po krokach 1-6 próbę na sucho uruchomisz też z terminala. Taka próba nie zapisuje ofert i nie wysyła płatnych zapytań do modelu:

```bash
python3 -m automat.cykl --config config/automat.toml --na-sucho --portal himalayas
```

Zaraz potem wpisz `echo $?`. Jeśli terminal wypisze 0, instalacja działa. Pełna instrukcja instalacji, także na serwerze: [README-instalacja.md](README-instalacja.md). Harmonogram cyklu: [docs/harmonogram.md](docs/harmonogram.md) ([English](docs/schedule.md)). Logowanie do konta ChatGPT: [docs/logowanie-chatgpt-panel.md](docs/logowanie-chatgpt-panel.md) ([English](docs/chatgpt-login.md)).

## Koszty

Odsiew i pisanie CV korzystają z modelu AI. Przy kluczu API płacisz za każdą ocenioną ofertę i każde CV, a przy abonamencie ocena i pisanie zużywają jego limity. Dzienny limit CV ustawisz w kreatorze (krok 6) albo w `config/automat.toml`.

## Regulaminy portali i Twoje dane

Pracomat czyta ogłoszenia opublikowane na portalach. Niektóre portale, w tym LinkedIn, zabraniają w regulaminie automatycznego pobierania danych ze swoich stron. To Ty decydujesz, które portale włączasz, i odpowiadasz za przestrzeganie ich regulaminów.

Pracomat przechowuje Twoje ustawienia, CV, bazę faktów i oferty na Twoim komputerze. Do oceny ofert i pisania wysyła treść ofert, CV i bazę faktów do wybranego modelu AI. Jeśli włączysz opcję Langfuse (domyślnie jest wyłączona), Pracomat wysyła też do tej zewnętrznej usługi opisy ofert, instrukcje dla modelu i jego odpowiedzi.

## Co jest w repozytorium

| Katalog | Co jest w środku |
|---|---|
| `czujka/` | Szukanie ofert, osobny moduł dla każdego portalu w `czujka/zrodla/` |
| `odsiew/` | Odsiew ofert |
| `automat/` | Cykl (jedno przejście: szukanie, odsiew, liczenie dopasowania, pisanie CV), potok pisania CV, panel, kreator, wysyłka |
| `automat/agenci/` | Instrukcje dla agentów sprawdzających |
| `vps/` | Moduł, przez który program łączy się z modelami AI (abonament Claude, klucz API Anthropic, abonament ChatGPT przez Codex) |
| `potok/` | Kolejka zadań i sprawdzenia przed wydaniem, z których korzysta opiekun projektu |
| `skills/`, `commands/`, `.claude-plugin/` | Wtyczka Claude Code z poleceniem `/dopasuj-cv`, które dopasowuje CV do jednej oferty |
| `config/przyklad/` | Przykładowe pliki ustawień |
| `dane/przyklad/` | Dane zmyślonej kandydatki (Anna Wzorcowa): przykładowa baza faktów i bazowe CV |
| `tests/` | Testy (`pytest`) |

## Współtworzenie

Zgłaszaj błędy, wysyłaj poprawki, dodawaj portale i tłumacz dokumentację na angielski. Zacznij od [CONTRIBUTING.md](CONTRIBUTING.md) i zgłoszeń z etykietą [good first issue](https://github.com/lukaszhodorowicz/pracomat/labels/good%20first%20issue). Kod, komentarze i opisy commitów są po polsku; zgłoszenia i propozycje zmian możesz pisać po polsku albo po angielsku.

Pracomat powstaje w prywatnym repozytorium, a tu trafia jego kod z każdym wydaniem. Twoje propozycje zmian przeglądamy tutaj, a przyjęte przenosimy do prywatnego repozytorium i w opisie commita dopisujemy Cię w wierszu `Co-authored-by`. Wracają tu z następnym wydaniem.

## Dla rozwijających projekt

Zasady, których musi się trzymać każda zmiana w kodzie, są w [CLAUDE.md](CLAUDE.md) i w [AGENTS.md](AGENTS.md). Oba pliki mają tę samą treść: pierwszy czyta Claude Code, drugi inne narzędzia AI piszące kod. Jak uruchomić testy i wysłać propozycję zmiany: [CONTRIBUTING.md](CONTRIBUTING.md).

## Licencja

[MIT](LICENSE). Repozytorium zawiera też cudze zasoby na ich własnych licencjach: ikony Tabler Icons (MIT, `automat/tabler.LICENSE.txt`) oraz kroje Inter i Plus Jakarta Sans (SIL Open Font License, `automat/czcionki/OFL.txt`). Instalator pobiera llama.cpp (MIT) i model NuExtract3 (Apache-2.0).

Nazwa Pracomat to praca i automat w jednym słowie.
