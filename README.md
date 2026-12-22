# Pracomat

**Polski** | [English](README.en.md)

Pracomat szuka ofert pracy na 13 portalach, ocenia je względem Twojego CV i do wybranych ofert pisze dopasowane CV oraz list motywacyjny. Agenci sprawdzający porównują każdy dokument z bazą faktów zatwierdzoną przez Ciebie, żeby nie dopisał pracodawców, dat, liczb ani umiejętności spoza niej.

Działa na Twoim komputerze (macOS albo Linux), z panelem w przeglądarce. Do oceny ofert i pisania korzysta z modelu AI, którego dostawcę wybierasz: abonament Claude, klucz API Anthropic albo abonament ChatGPT.

> [!WARNING]
> **Wczesna wersja (0.1.0).** Pracomat nie jest skończony. Będą błędy, niedokończone moduły i ustawienia, które zmienią się między wersjami. Polecenia, ścieżki plików i usługi mają jeszcze starą nazwę projektu, `cv-match`.

![Ustawienia Pracomatu: poziom samodzielności, dzienny limit CV i jakość CV](docs/zrzuty/ustawienia.png)

## Co robi

1. **Szuka ofert.** Przegląda 13 portali: LinkedIn, Pracuj.pl, Just Join IT, RocketJobs, No Fluff Jobs, Himalayas, Jobicy, RemoteOK, We Work Remotely, Working Nomads, EU Remote Jobs, Remote Rocketship i kategorię Jobs na forum społeczności n8n. Ty ustawiasz frazy i włączasz albo wyłączasz każdy portal.
2. **Odsiewa.** Model AI porównuje każdą ofertę z Twoim CV i Twoimi zasadami: tryb pracy, miejsce, język. Każda odrzucona oferta ma powód, który możesz przeczytać.
3. **Pisze dokumenty.** Do oferty, którą wybierzesz, zbiera informacje o firmie, przepisuje CV pod ofertę, pisze list motywacyjny i zapisuje oba jako PDF.
4. **Sprawdza dokumenty.** Pięciu agentów sprawdza każdy dokument, każdy pod innym kątem: zgodność faktów z Twoją bazą faktów (bez nowych pracodawców, dat, liczb i technologii), deklaracje niepotwierdzone przez Ciebie (przeprowadzka, tryb pracy, dostępność, pensja), jasność tekstu, zgodność języka dokumentu z ofertą i dopasowanie do wymagań. Agenci to też modele AI, więc przeczytaj dokumenty przed wysłaniem.
5. **Pyta, gdy dane są sprzeczne.** Gdy dokument i baza faktów mówią co innego, ten krok czeka, a panel pokazuje Ci pytanie z przyciskami. Pracomat nie wybiera po cichu.

Ty ustawiasz, ile Pracomat robi sam. Poziom 1 (domyślny) szuka, odsiewa i pokazuje oferty, a pisanie CV uruchamiasz jednym kliknięciem. Poziom 2 pisze też CV sam, do dziennego limitu. Wysyłka aplikacji to osobna, próbna część (tabela niżej).

## Stan

| Część | Katalog | Stan |
|---|---|---|
| Czujka ofert na portalach | `czujka/` | Działa |
| Odsiew ofert | `odsiew/` | Działa |
| Pisanie CV i listu ze sprawdzaniem | `automat/` | Działa; prompty wciąż dostrajamy |
| Panel i kreator pierwszego uruchomienia | `automat/` | Działa; nowe od grudnia 2026 |
| Instalator na macOS i Linuksa | `automat/instaluj.py` | Nowy |
| Wypełnianie i wysyłka formularzy w Twojej przeglądarce | `automat/` | Próbne |
| Kanał pocztowy | `automat/` | Domyślnie wyłączony, próbny |
| Windows | | Nieobsługiwany |

## Czego potrzebujesz

- macOS (Apple silicon albo Intel) albo Linux (x64 albo arm64)
- Python 3.11 albo nowszy
- Ok. 5 GB wolnego miejsca na dysku i 4 GB pamięci RAM na model lokalny, który wyciąga z ogłoszeń dane, np. tryb pracy (NuExtract3 na llama.cpp, instaluje się automatycznie)
- Google Chrome albo Chromium, do zapisu dokumentów w PDF
- Dostęp do jednego modelu AI: abonament Claude (przez program `claude`, czyli Claude Code), klucz API Anthropic albo abonament ChatGPT (przez program `codex`)

## Szybki start

```bash
git clone https://github.com/lukaszhodorowicz/pracomat.git
cd pracomat
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 -m automat.instaluj
```

Ostatnie polecenie kopiuje wzory ustawień do `config/` i zakłada pustą bazę ofert. Potem uruchamia panel w tle, zaczyna instalować model lokalny i wypisuje adres kreatora (`http://127.0.0.1:<port>/<token>/start`). Powtórne uruchomienie niczego nie nadpisuje.

Kreator ma siedem kroków:

1. Kim jesteś.
2. Który model AI.
3. Twoje CV, fakty z niego i kilka pytań o to, czego w nim brakuje.
4. Jakiej pracy szukasz i na których portalach.
5. Narzędzia, których jeszcze nie znasz, a które nie mają być powodem odrzucenia oferty.
6. Ile Pracomat może robić sam i dzienny limit CV.
7. Próba na sucho.

Po krokach 1-6 próbę na sucho uruchomisz też z terminala. Nie zapisuje ofert i nie wysyła płatnych zapytań do modelu:

```bash
python3 -m automat.cykl --config config/automat.toml --na-sucho --portal himalayas
```

Jeśli polecenie kończy się kodem 0 (bez błędu), instalacja działa. Pełna instrukcja, także dla serwera bez monitora: [README-instalacja.md](README-instalacja.md).

## Koszty

Odsiew i pisanie CV korzystają z modelu AI. Z kluczem API każda oceniona oferta i każde CV kosztują; z abonamentem zużywają jego limity. Dzienny limit CV ustawisz w kreatorze (krok 6) albo w `config/automat.toml`.

## Odpowiedzialne użycie

Pracomat czyta ogłoszenia, które portale publikują. Niektóre portale, w tym LinkedIn, zabraniają w regulaminie automatycznego dostępu. To Ty decydujesz, które portale włączasz, i odpowiadasz za przestrzeganie ich regulaminów. Twoje ustawienia, CV, baza faktów i oferty są przechowywane na Twoim komputerze. Do oceny ofert i pisania Pracomat wysyła treść ofert, CV i bazę faktów do wybranego modelu AI. Zapis przebiegu pracy modelu w zewnętrznej usłudze Langfuse jest domyślnie wyłączony; jeśli go włączysz, trafiają tam też opisy ofert, polecenia i odpowiedzi modelu.

## Układ repozytorium

| Katalog | Co jest w środku |
|---|---|
| `czujka/` | Czujka ofert, jeden moduł na portal w `czujka/zrodla/` |
| `odsiew/` | Odsiew ofert |
| `automat/` | Cykl, potok CV, panel, kreator, wysyłka |
| `automat/agenci/` | Instrukcje agentów sprawdzających |
| `vps/` | Brama do modeli AI (Claude, API, Codex), z której korzysta kod |
| `potok/` | Kolejka zadań i kontrole wydania, z których korzysta opiekun projektu |
| `skills/`, `commands/`, `.claude-plugin/` | Wtyczka Claude Code z poleceniem `/dopasuj-cv` dla jednej oferty |
| `config/przyklad/` | Wzory ustawień |
| `dane/przyklad/` | Zmyślona kandydatka (Anna Wzorcowa), wzór bazy faktów |
| `tests/` | Testy (`pytest`) |

## Współtworzenie

Zapraszamy do zgłaszania błędów, wysyłania poprawek, dodawania portali i tłumaczenia. Zacznij od [CONTRIBUTING.md](CONTRIBUTING.md) i zgłoszeń z etykietą [good first issue](https://github.com/lukaszhodorowicz/pracomat/labels/good%20first%20issue). Kod, komentarze i opisy commitów są po polsku; zgłoszenia i propozycje zmian możesz pisać po polsku albo po angielsku.

Pracomat powstaje w prywatnym repozytorium, a tu trafia jego kod z każdym wydaniem. Twoje propozycje zmian przeglądamy tutaj i przenosimy do prywatnego repozytorium. Wracają tu z następnym wydaniem, z Twoim podpisem jako współautora.

## Dla rozwijających projekt

Zasady każdej zmiany w kodzie są w [CLAUDE.md](CLAUDE.md); tę samą treść dla innych agentów kodujących ma [AGENTS.md](AGENTS.md). Jak uruchomić testy i wysłać propozycję zmiany: [CONTRIBUTING.md](CONTRIBUTING.md).

## Licencja

[MIT](LICENSE). W repozytorium: Tabler Icons (MIT, `automat/tabler.LICENSE.txt`) oraz kroje Inter i Plus Jakarta Sans (SIL Open Font License, `automat/czcionki/OFL.txt`). Instalator pobiera llama.cpp (MIT) i model NuExtract3 (Apache-2.0).

Nazwa Pracomat to praca i automat w jednym słowie.
