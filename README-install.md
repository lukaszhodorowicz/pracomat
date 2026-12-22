# cv-match: installing on your own computer

One command in Terminal, the same on macOS (arm64 or x64) and Linux (x64 or arm64):

```bash
curl -fsSL https://github.com/lu'kaszho'dorowicz/pracomat/releases/latest/download/instaluj.sh | bash
```

You do not need Git, Homebrew, or Python. The command:

1. checks your OS and CPU architecture;
2. downloads the latest cv-match release and verifies its SHA-256 checksum (a mismatch aborts the installation before anything is created);
3. installs a dedicated Python 3.12 via [uv](https://github.com/astral-sh/uv) inside the cv-match directory;
4. sets up the virtual environment and packages without touching the macOS keychain and without prompts;
5. checks if Chrome is installed for converting CVs to PDF and tells you what to do if it is missing;
6. creates configuration files with random tokens and an empty job offer store (`automat.instaluj`);
7. registers the panel as a user service (launchd on macOS, user systemd on Linux) so the panel starts automatically after a reboot;
8. starts installing the [local model](#local-model-for-reading-job-posting-fields-required) in the background (approx. 5 GB of free disk space);
9. opens the wizard in your browser and prints its URL (`http://127.0.0.1:<port>/<token>/start`).

From there, the [wizard](#wizard) guides you through setup. You can pass options after `bash -s --`, for example `… | bash -s -- --bez-przegladarki`:
`--bez-przegladarki`, `--bez-modelu`, `--port N`.

## Where files are stored

| What | macOS | Linux |
|---|---|---|
| Program, Python, environment, model | `~/Library/Application Support/cv-match` | `~/.local/share/cv-match` |
| Settings | `config/` subdirectory | `config/` subdirectory |
| Your data and offer folders | `dane/` and `wyniki/` subdirectories | `dane/` and `wyniki/` subdirectories |
| Offer and state databases, panel logs | `~/.local/state/cv-automat` | `~/.local/state/cv-automat` |
| Panel service | `~/Library/LaunchAgents/pl.cv-match.panel.plist` | `~/.config/systemd/user/cv-match-panel.service` |
| `cv-match` command | `~/.local/bin/cv-match` | `~/.local/bin/cv-match` |

## Updating and uninstalling

```bash
cv-match zaktualizuj    # new release; settings and data are kept
cv-match odinstaluj     # removes program, model, and services; asks about settings and data
cv-match uruchom        # starts the panel when it is not running
cv-match adres          # prints the panel URL
cv-match wersja
```

If Terminal does not recognize the `cv-match` command, use the full path `~/.local/bin/cv-match`. `cv-match odinstaluj --zostaw-dane`
and `--usun-dane` answer the data prompt in advance.

## Wizard

The browser wizard walks you through seven steps; each step is saved immediately, so you can stop and return to the same URL:

1. **Kim jesteś** [Who you are]: first name, last name, email, phone, LinkedIn, country.
2. **Jakiej pracy szukasz** [What job you are looking for]: list of job titles (one per line), work mode, and job boards to search.
3. **Model AI** [AI Model]: choose a Claude subscription, an Anthropic API key, or a ChatGPT account. A pasted API key is saved to a private file in `~/.config/cv-match/`, and `modele.toml` stores a `plik:…` reference. You connect a ChatGPT account with a code under **Ustawienia → Modele** [Settings → Models] ([guide](docs/logowanie-chatgpt-panel.md)). This step also shows `"Model lokalny: pobieranie N%"` [Local model: downloading N%], then `"działa"` [running]; if it shows `"nie działa"` [not running], click **Zainstaluj** [Install] there.
4. **Narzędzia** [Tools]: list of tools whose absence in your profile should not cause an offer to be rejected (at least one; job browsing will not start without it).
5. **Twoje CV** [Your CV]: pasted CV text, a list of facts to confirm, and a few questions about what is missing from your CV.
6. **Samodzielność** [Autonomy]: level 1 (search and show) or 2 (also write CVs), daily CV limit, and cycle schedule. Level 3 is enabled only in writing, not via the wizard.
7. **Próba** [Test run]: the button runs a dry run (`cykl --na-sucho --portal himalayas`) without saving offers and without paid model calls; exit code 0 means the installation works.

Minimum needed to start level 1: steps 1–6 (step 7 is only a test run).

The AI model can be one of three options: the `claude` CLI (Claude subscription), an Anthropic API key, or a ChatGPT account via the `codex` CLI.
On Linux with an API key, you also need `bubblewrap` (`sudo apt-get install -y bubblewrap`): agents run through
the `claude` CLI, which uses it to isolate their commands from the API key. Without it, every agent step fails with `"bubblewrap is required"`.
Optionally, `pdfinfo` (from the poppler package) measures the CV page count; without it, the question about CV length goes into the question list.

Schedule (hourly cycle): launchd on macOS, systemd on Linux. Templates and commands: [docs/harmonogram.md](docs/harmonogram.md).

# Manual installation

Everything below is for users who prefer to run the steps themselves or are installing cv-match on a server. You run
`python3 -m automat…` commands from the program directory, inside its Python environment. After a one-line install, that directory is
`cd ~/.local/share/cv-match/program` (macOS: `cd ~/Library/Application\ Support/cv-match/program`), using `../venv/bin/python` instead of `python3`.

## Manual: same steps as the command above

You need Python 3.11 or newer, Chrome or Chromium (only for converting CVs from HTML to PDF), and approx. 5 GB of disk space for the local model.

1. Download the archive, verify the checksum, and extract it:

   ```
   curl -fsSLO https://github.com/lu'kaszho'dorowicz/pracomat/releases/latest/download/cv-match.tar.gz
   curl -fsSLO https://github.com/lu'kaszho'dorowicz/pracomat/releases/latest/download/cv-match.tar.gz.sha256
   shasum -a 256 -c cv-match.tar.gz.sha256
   mkdir cv-match && tar -xzf cv-match.tar.gz -C cv-match --strip-components 1 && cd cv-match
   ```

2. Python environment and dependencies (the flags disable the macOS keychain, which can hang installation for several minutes):

   ```
   python3 -m venv .venv && source .venv/bin/activate
   pip install --no-input --keyring-provider disabled -r requirements.txt
   ```

3. Installation:

   ```
   python3 -m automat.instaluj
   ```

   The command copies templates to `config/` with random tokens, configures paths (state and store in `~/.local/state/cv-automat/`, offer folders in `wyniki/` next to the program, candidate data in `dane/moje/`), creates an empty offer store, starts the web UI in the background, begins installing the local model (`--bez-modelu` disables this), and prints the wizard URL (`http://127.0.0.1:<port>/<token>/start`). The port is the first free port starting from 8898. On a machine with a browser, the URL opens automatically (`--bez-przegladarki` disables this). Running it again does not overwrite anything: it prints the URL and starts the web UI if needed. Custom config directory: `--katalog-config <dir>`.

4. Complete the [wizard](#wizard).

5. Real cycle: `python3 -m automat.cykl --config config/automat.toml` (screening and the CV pipeline call the AI model, so they incur costs; the daily CV limit is set in wizard step 6). The overview page is at the same URL without `/start`: `http://127.0.0.1:<port>/<token>/`.

## Manual: without the wizard

If you prefer editing files yourself instead of steps 3 and 4 above (steps 1 and 2 stay the same):

1. Configuration: copy the templates into `config/` (this directory is gitignored):

   ```
   cp config/przyklad/{automat,czujka,odsiew,modele,systemy,kandydat}.toml config/
   ```

   In `config/automat.toml`, set `[strona] token` to your own random string (at least 20 characters, `python3 -c "import secrets; print(secrets.token_urlsafe(24))"`) and `[sciezki] wyniki` to the directory where offer folders should be stored. Set `[sciezki] dane` to the directory containing your fact base (step 2 below). Standalone screening reads the data directory from `[sciezki] dane` in `config/odsiew.toml`. In `config/modele.toml`, choose the model provider. In `config/kandydat.toml`, enter your candidate details and point `[sciezki] kandydat` in `automat.toml` to it (this is used for outgoing file names and the cover letter footer). Replace the example `/sciezka/do/...` paths in `[sciezki]` (`wyniki`, `stan_db`) with your own, or remove the `stan_db` line (defaults to `~/.local/state/cv-automat/stan.db`).

2. Candidate fact base. Create the directory `dane/moja-baza/baza-nowa/` with subdirectories `00-rdzen`, `10-umiejetnosci`, and `20-bank`, and place `.md` files with your facts inside them (one line per fact); put your base CV `cv-bazowe.md` alongside them. The easiest way to generate this is wizard step 5.

   Then set `dane = "dane/moja-baza"` in `config/automat.toml` and `dane = "dane/moja-baza"` in `config/odsiew.toml`. Without a fact base in the data directory, the CV pipeline refuses to start and reports the missing directory name.

3. Empty offer store (`oferty.db` file in `~/.local/state/cv-automat/`):

   ```
   python3 bin/utworz-magazyn.py --config config/automat.toml
   ```

4. Dry run with no side effects and no paid model calls:

   ```
   python3 -m automat.cykl --config config/automat.toml --na-sucho --portal himalayas
   ```

   Exit code 0 and `czujka`, `odsiew`, `wybor`, `potok`, `strona` entries in `biegi-cyklu.jsonl` (next to `stan.db`) mean the installation works. Without `--portal`, the watcher queries all job boards from `czujka.toml`.

5. Install and start the [required local model](#local-model-for-reading-job-posting-fields-required): `python3 -m automat.model_lokalny zainstaluj`.

6. Real cycle: the same command without `--na-sucho`. Screening and the CV pipeline call the AI model, so they incur costs (the daily CV limit is set by `limit_cv_dziennie` in `automat.toml`; start with level 1 or 2). The overview page is at `http://127.0.0.1:8898/<token>/`.

## Local model for reading job posting fields (required)

The local model is part of cv-match. Both the install command at the top of this page and the installer (`python3 -m automat.instaluj`) start installing it automatically in the background.
A single command does the same thing on both macOS and Linux:

```bash
python3 -m automat.model_lokalny zainstaluj
```

The command:

1. detects your OS and CPU architecture (macOS arm64 and x64, Linux arm64 and x64) and downloads the appropriate
   llama.cpp **b13171** archive and the **NuExtract3-Q6_K.gguf** model (Apache-2.0, approx. 3.6 GB); SHA-256 checksums for both files
   are hardcoded, and any file with a bad checksum is deleted;
2. checks available disk space before downloading (the files plus 1 GB spare) and tells you how much is missing;
3. resumes downloading the remainder of the file if interrupted (network drop, closed terminal) when run again;
4. creates a user service that starts automatically: on macOS launchd
   (`~/Library/LaunchAgents/pl.cv-match.model.plist`, with Metal acceleration from the archive), on Linux user systemd
   (`~/.config/systemd/user/cv-match-model.service`); the model listens only on `127.0.0.1`,
   on the port configured in `[model_pol]` in `config/modele.toml`, and the thread count is derived from the CPU core count;
5. waits up to 300 seconds for `/health` to respond.

Files are stored in the user data directory: `~/Library/Application Support/cv-match/model` (macOS) or
`~/.local/share/cv-match/model` (Linux); logs `model.log` (macOS) and `instalacja.log` are there as well. On Linux, service logs
are shown by `journalctl --user -u cv-match-model.service`. The model requires approx. 4 GB of RAM; a GPU is not needed.

Status is visible in the panel: **Ustawienia → Agent AI** [Settings → AI Agent] and wizard step 3 show `"Model lokalny: działa"`, `"nie działa"`,
or `"pobieranie N%"` along with the **Zainstaluj** and **Uruchom ponownie** [Restart] buttons. In the terminal:

```bash
python3 -m automat.model_lokalny stan
python3 -m automat.model_lokalny uruchom-ponownie
```

You can set a different port in the panel (**Agent AI → ustawienia zaawansowane** [AI Agent → advanced settings], `adres modelu odczytu pól` [field extraction model address]) or in
`config/modele.toml`; then click **Zainstaluj**, and the service switches to the new port.

```toml
[model_pol]
adres = "http://127.0.0.1:8904"
limit_czasu_s = 2400
```

Without a running service, the model step fails with an error. Offers with open
criteria then wait for the next cycle. A model failure never rejects
them. This step is mandatory and there is no setting to disable it.

### Server with a system service (root)

On a server, the model can run as a system service instead of a user service (the files `vps/model-pol-pobierz.sh` and `vps/cv-model-pol.service` are in the source repository, not in the release archive): `vps/model-pol-pobierz.sh DIR`
downloads and verifies the model, `/etc/cv-match/model-pol.env` sets the variables `MODEL_POL_PROGRAM`, `MODEL_POL_PLIK`,
`MODEL_POL_PORT`, `MODEL_POL_WATKI`, `MODEL_POL_NICE`, and `vps/cv-model-pol.service` runs
`vps/model-pol-start.sh`. The panel then shows `"działa"` with a note that the model was started outside cv-match.

## How far back to fetch

Two settings control how many older offers the tool picks up, and therefore what your first run and post-downtime runs cost:

- **Screening (`odsiew`):** `okno_nowych_h` in the `[progi]` section of `odsiew.toml`. Each cycle screens unscreened offers fetched within this many recent hours; the template defaults to 24. Older offers are never caught up on: they remain in the database unscreened and incur no cost.
- **Fetching from LinkedIn (`czujka`):** `okno_zasiew_s` in `czujka.toml`, in seconds. This is how far back the first run (or a run after losing the state file) reaches; afterwards the watcher computes the window from the last successful run, bounded by `okno_podloga_s` and `okno_sufit_s` (the ceiling is also the maximum gap it catches up on after the computer has been off).

The larger these windows, the more offers are sent to the model for screening and the longer the first run takes.

## Optional

- **Crawl4AI** (JS page rendering): `[opisy] crawl4ai_url` in `odsiew.toml` and `automat.toml`. Without it, agents read pages with a plain HTTP fetch (`automat/narzedzia/czytaj_strone.py`).
- **Baserow instead of SQLite:** `magazyn = "baserow"` and the `[baserow]` section in `automat.toml`. Provide the token as `plik:<path>` (default), `env:<VAR>`, or `keychain:<name>` (macOS only).
- **Email:** the email sending channel is disabled until you set `[poczta] wlaczona = true` in `wysylka-mac.toml`. The cycle works without it.
- **Custom checking agents:** `[sciezki] agenci` in `automat.toml` points to a directory with custom files; defaults to `automat/agenci/`.

## Submitting applications via browser

Submission (`automat.wysylka_mac`) controls a browser where you are signed in to a job board. On macOS, Safari (`osascript`) works. On Linux, Windows, and macOS, Chrome also works (`[przegladarka] rodzaj = "chrome"` in `wysylka-mac.toml`). `keychain:` entries require macOS; everywhere else you can use `plik:` or `env:` instead.

### Signing in to job boards from the panel

Submission reuses the session that Chrome saves in the automation profile, so you sign in to each job board once, and again whenever the session expires. You do this from the panel without the terminal (Chrome only, `[przegladarka] rodzaj = "chrome"` in `wysylka-mac.toml`):

1. Open the panel: **Ustawienia → Przeglądarka i konta** [Settings → Browser and accounts], section **Konta portali** [Portal accounts]. Every job board with a login URL in `systemy.toml` has a row there with a status (`"Zalogowane, sprawdzone 20.11 07:10"` [Signed in, checked 20.11 07:10], `"Niezalogowane: …"` [Not signed in: …], `"Nie sprawdzono"` [Not checked]).
2. Click **Zaloguj się** [Sign in]. A Chrome window opens on your screen with the job board's login page (the panel does not block waiting for it: the row changes to `"Trwa logowanie"` [Signing in] after refreshing the page).
3. Sign in yourself in that window, including any SMS code, 2FA, and CAPTCHA.
4. Return to the panel and click **Gotowe** [Done]. The tool checks the session, closes the Chrome window (only then are cookies saved to the profile), and shows the result in the row. If you do not click `"Gotowe"` within 15 minutes, sign-in ends with `"Nie dokończono logowania"` [Sign-in not completed] (you can change the timeout in `wysylka-mac.toml`: `[przegladarka] limit_logowania_s = 900`).
5. **Sprawdź logowanie** [Check login] briefly opens Chrome and checks whether the session is still alive without signing in.

The panel looks for submission settings in the same place as the form on that tab: in the file given by `CV_MATCH_MAC_CONFIG`, or if that variable is unset, in `wysylka-mac.toml` next to `automat.toml` (after a wizard install, that is `config/`). Without this file, the section only shows a sentence explaining how to enable it. Session state is stored in `sesje.json` in the `[sciezki] stan` directory from `wysylka-mac.toml`, and sign-in process output goes to `logowanie-<system>.log` next to it. Sign-in and a submission run share the same Chrome profile, so they cannot run at the same time: while a run is active, the row stays unchanged—retry after it finishes.

On a headless server, the Chrome window appears on the virtual display: you will see it in the VNC viewer (described below). Everything else is the same: **Zaloguj się** in the panel, sign in inside the viewer window, **Gotowe** in the panel.

### Submitting on Linux

You need Chrome or Chromium, `bubblewrap` (see above), and Python with `pip install -r requirements.txt` (which includes `websocket-client`, used to drive Chrome).

1. **Settings.** Copy `config/przyklad/wysylka-mac.toml` to `config/wysylka-mac.toml` and in the `[przegladarka]` section uncomment: `rodzaj = "chrome"`, `program` (e.g., `/usr/bin/google-chrome`), and `profil` (a directory for signed-in sessions, dedicated solely to the automation). In `config/systemy.toml`, keep `adres_logowania` and `adres_sprawdzenia_sesji` from the template.
2. **Computer with a monitor.** Leave `ekran` empty: Chrome opens a window on your screen. Xvfb and VNC are unnecessary.
3. **Headless server.** Chrome needs a display, so give it a virtual display and viewer:
   - install `xvfb` and `x11vnc`, and set a viewer password: `x11vnc -storepasswd ~/.vnc/passwd`;
   - copy `cv-match-ekran.service` and `cv-match-podglad.service` from `config/przyklad/harmonogram/`, fix the paths inside them, and enable them (`systemctl enable --now`). The display number in both files must match `ekran` in `wysylka-mac.toml` (`:98` in the template);
   - the viewer listens only on `127.0.0.1`. Connect to it over an SSH tunnel: `ssh -L 5998:127.0.0.1:5998 <user>@<server>`, then on macOS use **Finder → Połącz z serwerem** [Finder → Connect to Server] → `vnc://127.0.0.1:5998`. Do not expose port 5998 publicly.
4. **Signing in to a job board.** Once per job board, and again when the session expires. The primary way is the panel (the "Signing in to job boards from the panel" section above; on a server the window is visible in the VNC viewer). Terminal fallback: `python3 -m automat.chrome_logowanie --config config/wysylka-mac.toml --system pracuj` (or `linkedin`). A Chrome window opens with the login page (on a server you see it in the VNC viewer). Sign in yourself, including any SMS code, 2FA, and CAPTCHA, and press Enter in the terminal. The command checks the session and prints `sesja pracuj: zalogowana`. If you run this command during a submission run, it responds with `inny bieg wysyłki trwa`; try again after it finishes.
5. **Schedule.** Copy `cv-match-wysylka.service` and `cv-match-wysylka.timer` (runs every 5 minutes, one task per run). Enable the timer only after your first successful manual run.

When a session expires, the run stops the task with `sesja pracuj wygasła: uruchom python3 -m automat.chrome_logowanie --system pracuj` and saves `"Niezalogowane"` in the panel; sign in again (easiest via the **Zaloguj się** button in the panel) and click `"wyślij"` [send] again.

**When a page shows `"portal odrzucił połączenie"` [portal rejected the connection].** This means the job board (HTTP 429, Cloudflare, `"nietypowa aktywność"` [unusual activity], verification prompt) blocked Chrome from this machine's IP address, and the program neither retries nor bypasses it. The task is stopped and that job board is paused for `odczekanie_po_odmowie_min` minutes (default 120) so it does not keep hitting the board. What happens next is up to you: (a) click `"wyślij z mojej ręki"` [send manually] and complete the verification in the window (VNC viewer or your own screen); this only works after the cooldown expires or after removing the job board's entry from `odmowy.json` in `sciezki.stan`, (b) run the tool on a computer at home with a residential IP, (c) set your own proxy in `[przegladarka] proxy` if you have one.

## Offer report

Skill `skills/raport-ofert` (only in the source repository) builds an HTML file that contains your Baserow token (if you set one). Do not share that file with anyone.

## Private data

The release archive contains only the code, settings templates, and this guide. Your settings, data, offer folders, and databases live outside the program directory (see the "Where files are stored" table), so updating does not touch them.

## Offer traces in Langfuse

In `automat.toml`, fill in `[langfuse]` with `adres` (e.g., `https://cloud.langfuse.com`),
`klucz_publiczny`, and `klucz_tajny`. Provide the secret key as `plik:/path`, `env:VAR`,
or `keychain:name`. An empty field disables export. Changes take effect from the next run.

Once enabled, the watcher, screening, and work-mode question evaluation send full trace data to the specified
instance, including job descriptions, tool arguments, prompts, and model responses.
Secrets are masked. Session `<table>/<row>` groups traces across consecutive stages of an offer.
An export failure logs a warning and lets the run continue.
