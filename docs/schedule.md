# cv-match Cycle Schedule

One command runs the entire loop: the watcher collects job listings, screening evaluates only new entries from that run, selection builds the daily queue, the pipeline writes CVs, and the review page refreshes.

```text
python3 -m automat.cykl --config config/automat.toml [--na-sucho] [--portal himalayas]
```

`czujka.toml` and `odsiew.toml` must sit next to `automat.toml` (or be configured via the `czujka` and `odsiew` fields under `[sciezki]`). All three files must point to the same SQLite database file.

**Dry run:** `--na-sucho` runs the watcher and selection in dry-run mode, and only describes screening and the CV pipeline (paid model calls). Nothing is written to the database or to `biegi-cyklu.jsonl`.

**Output:** each step appends a row (time, status, exit code, notes) to `biegi-cyklu.jsonl` next to `stan.db`. Steps that depend on a failed step are skipped: screening depends on the watcher, selection on screening, and the pipeline on selection. The review page always refreshes.

**Exit codes:** `0` no step failed, `1` at least one step failed, `2` configuration error, `4` another cycle is already running (`cykl.lock` lock next to `stan.db`; the second cycle exits immediately).

The search schedule is configured by the `[harmonogram]` section in `automat.toml` (two modes: "every X minutes/hours" from 15 minutes to 24 hours, or "at selected hours" in Polish local time, e.g. `12:00`). The OS scheduler wakes `automat.cykl` every 15 minutes (`StartInterval` = 900 s, `OnCalendar=*-*-* *:00/15:00`, `Interval` = `PT15M`), and on startup the cycle checks the setting and the timestamp of the last successful run in `stan.db`; outside the scheduled window it exits immediately with code `0` without acquiring `cykl.lock`. That way changes made in the panel take effect on the next wake-up without reinstalling the OS schedule file. The legacy `[harmonogram] co_minut` key still works as the "every X minutes" mode and migrates to the new format when saved from the panel. LinkedIn's watcher dislikes frequent requests from a home connection: do not shorten below 30 minutes unless needed.

The first-run wizard (`/start`, step 6) has a **„Włącz szukanie co godzinę”** [Enable hourly search] button. On macOS and Linux it saves the "every 1 hour" cadence in settings, creates the 15-minute wake-up file with your paths (`~/Library/LaunchAgents/pl.cv-match.cykl.plist` or `~/.config/systemd/user/cv-match-cykl.service` and `.timer`), and registers it with the OS (`launchctl bootstrap gui/<uid>` or `systemctl --user enable --now cv-match-cykl.timer`). The same button later disables the service. If the OS refuses, the wizard displays the error response. On Windows the wizard provides a task file to download and the command to run.

The manual instructions below remain for installations without the panel.

Templates live in `config/przyklad/harmonogram/`. In each file replace `/sciezka/do/...` with your own paths (Python with installed requirements, repository directory, configuration file). You install them manually and deliberately.

**The `claude` program:** the CV pipeline calls it as a subprocess. Jobs launched by launchd and systemd have a short `PATH` (launchd: `/usr/bin:/bin:/usr/sbin:/sbin`), so the templates add `.local/bin` and `/opt/homebrew/bin` to `PATH`. Check `command -v claude` and put the matching directory in the `.plist` or `.service` file; alternatively set the full path via `CLAUDE_BIN`. In Windows Task Scheduler, verify that the account running the task has the directory containing `claude` in its `PATH`.

**New-listings window:** screening in the cycle picks untriaged offers fetched within the last `[progi] okno_nowych_h` hours from `odsiew.toml` (default `24`). That way an offer from a run where the watcher or screening failed partway through is retried in the next run. Older untriaged offers (for example from an import) are left alone.

## Mac (launchd)

```bash
cp config/przyklad/harmonogram/pl.cv-match.cykl.plist ~/Library/LaunchAgents/
# edit paths inside the copied file
launchctl load ~/Library/LaunchAgents/pl.cv-match.cykl.plist
launchctl list | grep cv-match          # check
launchctl unload ~/Library/LaunchAgents/pl.cv-match.cykl.plist   # disable
```

Sleeping Mac: launchd runs the job after wake-up.

## Linux (systemd)

```bash
sudo cp config/przyklad/harmonogram/cv-match-cykl.service config/przyklad/harmonogram/cv-match-cykl.timer /etc/systemd/system/
# edit paths inside .service
sudo systemctl daemon-reload
sudo systemctl enable --now cv-match-cykl.timer
systemctl list-timers cv-match-cykl.timer   # check
sudo systemctl disable --now cv-match-cykl.timer   # disable
```

User service without root: copy both files to `~/.config/systemd/user/` and use `systemctl --user`.

## Windows (Task Scheduler)

```cmd
schtasks /create /tn "cv-match cykl" /xml config\przyklad\harmonogram\cv-match-cykl.xml
schtasks /query /tn "cv-match cykl"        # check
schtasks /delete /tn "cv-match cykl" /f    # disable
```

First edit the paths inside `<Command>`, `<Arguments>`, and `<WorkingDirectory>`. If `schtasks` rejects the file due to encoding, open it in Notepad and save it as UTF-16 LE.

## What runs where

The watcher, screening, selection, CV pipeline, and review page run on macOS, Linux, and Windows (file locking: `fcntl` or `msvcrt`). Browser-based application submission (`automat.wysylka_mac`) is a separate task: on macOS via `config/przyklad/cv-automat-wysylka.plist` (Safari or Chrome), on Linux via `cv-match-wysylka.service` and `cv-match-wysylka.timer` (Chrome; virtual display and preview are described in `README-instalacja.md`, section „Wysyłka na Linuksie”).
