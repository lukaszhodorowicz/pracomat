# Logging into a ChatGPT Account with a Device Code

In **Ustawienia → Modele** [Settings → Models] you choose one of three ways to bill model requests.

| Option | Value in `modele.toml` | Billing |
|---|---|---|
| Abonament Claude [Claude subscription] | `claude-cli` | Claude subscription via the `claude` CLI |
| Klucz API Anthropic [Anthropic API key] | `api` | Anthropic API account credits |
| Konto ChatGPT [ChatGPT account] | `chatgpt` | ChatGPT subscription via the `codex` CLI |

## Connecting a ChatGPT account

1. Open **Ustawienia → Modele** and in the **Konto ChatGPT** section click **Zaloguj się kontem ChatGPT** [Sign in with ChatGPT account].
2. Open the OpenAI page shown in the panel, sign in, and enter the code displayed in the panel. If OpenAI rejects the login, enable device-code login under **ChatGPT → Ustawienia → Bezpieczeństwo** [Settings → Security] and try again.
3. After login is confirmed, select the **Konto ChatGPT** tile, click **Sprawdź połączenie** [Check connection], and save settings.

If the session expires while preparing an offer, click **Zaloguj ponownie** [Sign in again] next to it. After signing in, return to the offer and resume work.

[Panel screenshot showing an example code from a mock Codex run](logowanie-chatgpt-kod.png).

## Connecting in the wizard (`/start`, step 3)

Each option has a **Połącz** [Connect] button; the step only advances after a successful test response from the model.

- **Konto Claude:** if the `claude` program is missing, the wizard installs it using the official installer (or via `npm`). It searches for the binary in `PATH`, `~/.local/bin`, and npm directories. It then runs `claude setup-token` in the background, displays a link to the Claude page, and shows a field for the code from that page. It saves the token in `~/.config/cv-match/claude-token` (owner-readable only, like the API key); cv-match programs read it from there when `ODSIEW_CLAUDE_TOKEN_PLIK` is not set.
- **Konto ChatGPT:** if the `codex` program is missing, the wizard installs it via `npm`, then shows the device code and OpenAI link just like in Settings.
- **Klucz API:** you paste the key, the wizard saves it to a private file, and verifies a response.

## For administrators

Install Codex on the panel server. If you set `CV_MATCH_CODEX_HOME`, pass the same value to both the panel process and pipeline processes. The default login directory is `~/.codex-cv-match`.

## Choosing models in the Agent AI panel

The panel fetches ChatGPT models from `codex app-server` using the `model/list` method, from the same login directory used for model invocations. Anthropic API key models come from `GET /v1/models`. For the Claude subscription, the panel uses the list of Claude Code model names and aliases from December 4, 2026, because the CLI does not expose a separate model-listing command.

The panel caches the connection catalog for 24 hours. **Sprawdź połączenie** fetches it again. When fetching fails, the panel shows a message and the last known list if it already has one. For the Anthropic API, choosing „Domyślny model konta” [Account default model] selects the first model in that key's catalog (ordered newest-first), because the Messages API requires an explicit model name.

The log uses the model name from Codex execution metadata when the program returns it. Without that information, it displays the name passed to Codex via `-m`. When run without `-m`, it displays „domyślny model konta ChatGPT” [default ChatGPT account model].

- [Codex App Server, `model/list` method](https://developers.openai.com/codex/app-server#list-models-modellist)
- [Claude API, model list](https://platform.claude.com/docs/en/api/cli/models/list)
- [Claude Code, CLI commands](https://code.claude.com/docs/en/cli-reference)
- [Claude Code, model names and aliases](https://code.claude.com/docs/en/model-config#model-aliases)
