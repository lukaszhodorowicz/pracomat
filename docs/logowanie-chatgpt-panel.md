# Logowanie kodem do konta ChatGPT

W **Ustawienia → Modele** wybierasz jeden z trzech sposobów rozliczania zapytań do modelu.

| Opcja | Wartość w `modele.toml` | Rozliczenie |
|---|---|---|
| Abonament Claude | `claude-cli` | Abonament Claude przez program `claude` |
| Klucz API Anthropic | `api` | Środki na koncie API Anthropic |
| Konto ChatGPT | `chatgpt` | Abonament ChatGPT przez program `codex` |

## Połączenie konta ChatGPT

1. Otwórz **Ustawienia → Modele** i w sekcji **Konto ChatGPT** kliknij **Zaloguj się kontem ChatGPT**.
2. Otwórz wskazaną w panelu stronę OpenAI, zaloguj się i wpisz kod z panelu. Jeśli OpenAI odmówi logowania, włącz logowanie kodem urządzenia w **ChatGPT → Ustawienia → Bezpieczeństwo** i ponów próbę.
3. Po potwierdzeniu logowania wybierz kafelek **Konto ChatGPT**, kliknij **Sprawdź połączenie** i zapisz ustawienia.

Jeśli sesja wygaśnie podczas przygotowania oferty, kliknij przy niej **Zaloguj ponownie**. Po zalogowaniu wróć do oferty i wznów pracę.

[Zrzut panelu z przykładowym kodem z atrapy Codexa](logowanie-chatgpt-kod.png).

## Połączenie w kreatorze (`/start`, krok 3)

Każda droga ma przycisk **Połącz**; krok przepuszcza dalej dopiero po udanej próbnej odpowiedzi modelu.

- **Konto Claude:** gdy brakuje programu `claude`, kreator instaluje go oficjalnym instalatorem (albo przez `npm`). Programu szuka w `PATH`, w `~/.local/bin` i w katalogach npm. Potem uruchamia w tle `claude setup-token`, pokazuje link do strony Claude i pole na kod z tej strony. Token zapisuje w `~/.config/cv-match/claude-token` (plik tylko dla właściciela, jak klucz API); programy cv-match czytają go stamtąd, gdy nie ma `ODSIEW_CLAUDE_TOKEN_PLIK`.
- **Konto ChatGPT:** gdy brakuje programu `codex`, kreator instaluje go przez `npm`, a potem pokazuje kod urządzenia i link OpenAI jak w Ustawieniach.
- **Klucz API:** wklejasz klucz, kreator zapisuje go w prywatnym pliku i sprawdza odpowiedź.

## Dla administratorów

Zainstaluj Codexa na serwerze panelu. Jeśli ustawiasz `CV_MATCH_CODEX_HOME`, podaj tę samą wartość procesowi panelu i procesom potoku. Domyślny katalog logowania to `~/.codex-cv-match`.

## Wybór modeli w panelu Agent AI

Panel pobiera modele ChatGPT z `codex app-server` metodą `model/list`, z tego samego katalogu
logowania co wywołania modelu. Modele klucza API Anthropic pochodzą z `GET /v1/models`.
Dla abonamentu Claude panel korzysta z listy nazw i aliasów Claude Code z 4 grudnia 2026,
ponieważ CLI nie udostępnia osobnego polecenia listującego modele.

Panel pamięta katalog połączenia przez 24 godziny. „Sprawdź połączenie” pobiera go ponownie.
Gdy pobranie się nie uda, panel pokazuje komunikat i ostatnią znaną listę, jeśli już ją ma.
Dla API Anthropic wybór „Domyślny model konta” oznacza pierwszy model z katalogu tego klucza,
uporządkowanego od najnowszego, ponieważ Messages API wymaga nazwy modelu.

Dziennik używa nazwy z metadanych wykonania Codexa, gdy program ją zwraca. Bez tej informacji
pokazuje nazwę przekazaną do Codexa przez `-m`. Przy uruchomieniu bez `-m` pokazuje wtedy
„domyślny model konta ChatGPT”.

- [Codex App Server, metoda `model/list`](https://developers.openai.com/codex/app-server#list-models-modellist)
- [Claude API, lista modeli](https://platform.claude.com/docs/en/api/cli/models/list)
- [Claude Code, polecenia CLI](https://code.claude.com/docs/en/cli-reference)
- [Claude Code, nazwy i aliasy modeli](https://code.claude.com/docs/en/model-config#model-aliases)
