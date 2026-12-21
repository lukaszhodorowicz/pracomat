# Pracomat

**English** | [Polski](README.pl.md)

Pracomat finds job offers on 13 job boards, screens them against your CV and writes a tailored CV and cover letter for the offers you choose. Checking agents compare each document with a fact base you confirmed, so that it does not add employers, dates, numbers or skills you never gave.

It runs on your own computer (macOS or Linux), with a local panel in your browser. For screening and writing it calls an AI provider you choose: a Claude subscription, an Anthropic API key or a ChatGPT subscription.

> [!WARNING]
> **Early version (0.1.0).** Pracomat is not finished. Expect bugs, unfinished parts and settings that change between versions. The panel, the code and most documentation are in Polish. Commands, file paths and services still use the project's earlier name, `cv-match`.

![Pracomat settings: autonomy level, daily CV limit and CV quality](docs/zrzuty/ustawienia.png)

## What it does

1. **Finds offers.** It checks 13 job boards: LinkedIn, Pracuj.pl, Just Join IT, RocketJobs, No Fluff Jobs, Himalayas, Jobicy, RemoteOK, We Work Remotely, Working Nomads, EU Remote Jobs, Remote Rocketship and the Jobs category of the n8n community forum. You set the search phrases and turn each board on or off.
2. **Screens them.** An AI model compares each offer with your CV and your rules: work mode, location, language. Every rejected offer gets a reason you can read.
3. **Writes the documents.** For an offer you choose, it researches the company, rewrites your CV for the offer, writes a cover letter and saves both as PDF.
4. **Checks the documents.** Five checking agents review each document, each for one thing: facts against your fact base (no new employers, dates, numbers or technologies), statements you never confirmed (relocation, work mode, availability, salary), clarity, whether the document is in the language of the offer, and fit to the requirements. They are AI models too, so read the documents before you send them.
5. **Asks you when something contradicts.** When a document and your fact base disagree, that step waits and the panel shows you a question with buttons. Pracomat does not choose silently.

You set how much Pracomat does on its own. Level 1 (the default) finds, screens and shows offers; you start writing a CV with one click. Level 2 also writes CVs on its own, up to a daily limit. Sending applications is a separate, experimental part (see the table below).

## Status

| Part | Folder | Status |
|---|---|---|
| Job board watcher | `czujka/` | Works |
| Screening of offers | `odsiew/` | Works |
| CV and cover letter writing with checks | `automat/` | Works; prompts are still being tuned |
| Panel and setup wizard | `automat/` | Works; new in December 2026 |
| Installer for macOS and Linux | `automat/instaluj.py` | New |
| Filling and sending application forms in your browser | `automat/` | Experimental |
| Email channel | `automat/` | Off by default, experimental |
| Windows | | Not supported |

## Requirements

- macOS (Apple silicon or Intel) or Linux (x64 or arm64)
- Python 3.11 or newer
- About 5 GB of free disk space and 4 GB of RAM for the local model, which extracts fields such as work mode from offers (NuExtract3 on llama.cpp, installed automatically)
- Google Chrome or Chromium, to save CVs as PDF
- One AI provider: a Claude subscription through the `claude` command-line tool (Claude Code), an Anthropic API key, or a ChatGPT subscription through the `codex` command-line tool

## Quick start

```bash
git clone https://github.com/lukaszhodorowicz/pracomat.git
cd pracomat
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 -m automat.instaluj
```

The last command copies the example settings to `config/` and creates an empty offer database. Then it starts the panel in the background, starts installing the local model and prints the address of the setup wizard (`http://127.0.0.1:<port>/<token>/start`). Running it again does not overwrite anything.

The wizard has seven steps:

1. Who you are.
2. Which AI provider to use.
3. Your CV, the facts taken from it and a few questions about what is missing.
4. What job you want and on which job boards.
5. Tools you don't know yet that should not make Pracomat reject an offer.
6. How much Pracomat may do on its own, and the daily CV limit.
7. A dry run.

After steps 1 to 6 you can also run the dry run from the terminal. It does not save offers and makes no paid model calls:

```bash
python3 -m automat.cykl --config config/automat.toml --na-sucho --portal himalayas
```

Exit code 0 means the installation works. The full installation guide, including headless servers, is in Polish: [README-instalacja.md](README-instalacja.md).

## Costs

Screening and CV writing call the AI model. With an API key every screened offer and every CV costs money; with a subscription they use your plan's limits. Set a daily CV limit in the wizard (step 6) or in `config/automat.toml`.

## Responsible use

Pracomat reads job listings that job boards publish. Some job boards, including LinkedIn, forbid automated access in their terms of use. You decide which boards to turn on and you are responsible for following their terms. Your settings, CV, fact base and offers are stored on your computer. To screen offers and write documents, Pracomat sends offer texts, your CV and your fact base to the AI provider you chose. Optional tracing to Langfuse is off by default; if you turn it on, offer descriptions, prompts and model answers are sent there too.

## Project layout

| Folder | What is inside |
|---|---|
| `czujka/` | Job board watcher, one module per board in `czujka/zrodla/` |
| `odsiew/` | Screening of offers |
| `automat/` | Cycle, CV pipeline, panel, wizard, sending |
| `automat/agenci/` | Instructions for the checking agents |
| `vps/` | Gateway to the AI models (Claude, API, Codex) used by the code |
| `potok/` | Task queue and release checks used by the maintainer |
| `skills/`, `commands/`, `.claude-plugin/` | Claude Code plugin with the `/dopasuj-cv` command for a single offer |
| `config/przyklad/` | Example settings |
| `dane/przyklad/` | A fictional candidate (Anna Wzorcowa) that shows the fact base format |
| `tests/` | Tests (`pytest`) |

## Contributing

Contributions are welcome: bug reports, fixes, new job boards, translations. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the issues labelled [good first issue](https://github.com/lukaszhodorowicz/pracomat/labels/good%20first%20issue). Code, comments and commit messages are in Polish; issues and pull requests in English or Polish are both fine.

Pracomat is developed in a private repository, and this repository receives the code with each release. Pull requests are reviewed here. Accepted changes are applied in the private repository and appear here with the next release, with you credited as co-author.

## License

[MIT](LICENSE). Bundled: Tabler Icons (MIT, `automat/tabler.LICENSE.txt`) and fonts Inter and Plus Jakarta Sans (SIL Open Font License, `automat/czcionki/OFL.txt`). Downloaded during installation: llama.cpp (MIT) and the NuExtract3 model (Apache-2.0).

The name Pracomat joins two Polish words: *praca* (work) and *automat*.
