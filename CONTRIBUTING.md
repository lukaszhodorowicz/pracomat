# Contributing to Pracomat

Thank you for helping. Pracomat is an early version, so bug reports from real use are as valuable as code.

Polski skrót jest na końcu pliku.

## Ways to help

- **Report a bug.** Use the bug report form. Attach the panel message or the log line, and remove your personal data first (CV, phone, email, salary).
- **Suggest a job board.** Use the job board form. Say which country it covers and whether it has a public list of offers.
- **Fix an issue.** Issues labelled [good first issue](https://github.com/lukaszhodorowicz/pracomat/labels/good%20first%20issue) are small and well described.
- **Improve the documentation.** Most of it is in Polish; English versions of the user guides are welcome.

Write issues and pull requests in English or Polish. Code, identifiers, comments and commit messages in the project are in Polish; please keep new code consistent with that.

## Set up for development

```bash
git clone https://github.com/lukaszhodorowicz/pracomat.git
cd pracomat
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python3 -m pytest -q tests/automat tests/czujka tests/potok
```

Tests do not need an AI model or the local model: they use stubs. The same command runs on every pull request on GitHub (`.github/workflows/testy.yml`).

To run the program itself, follow [Quick start](README.en.md#quick-start).

## Project rules

The rules every change must follow are in [CLAUDE.md](CLAUDE.md) (the same text for other coding agents is in [AGENTS.md](AGENTS.md)). In short:

1. **Every setting in the panel works.** A setting exists only if the code reads it and it changes what the program does from the next run. A new setting comes with the code that uses it and a test of the changed behaviour.
2. **No word, filter or threshold that decides about an offer is hard-coded.** They are set in the panel, per job board. Code in `czujka/` and `odsiew/` only recognises pages technically (bot walls, cookie noise, date and amount formats).
3. **A human resolves contradictions.** When a step finds a conflict (document against the fact base, two facts, link against the offer), it creates a question with buttons through `automat/rozstrzygniecia.py` instead of choosing silently.

## Pull requests

1. Fork the repository and create a branch from `main`.
2. Keep one change per pull request. Add or update a test that fails without your change.
3. Run the tests (command above). All must pass.
4. In the description, say what changes for the user and why. Link the issue.
5. Never commit personal data: no real CV, real offers saved from your account, phone numbers, emails or tokens. Use the fictional candidate in `dane/przyklad/` and addresses in `example.com`.

### How your change gets into Pracomat

Pracomat is developed in a private repository; this repository receives the code with each release. A maintainer reviews your pull request here. After approval, the change is moved to the private repository with you as co-author (`Co-authored-by`) and arrives here with the next release, and your pull request is closed with a link to it. This takes longer than a normal merge; we will tell you in the pull request where it stands.

## Tests that are not in this repository

Some tests of the private repository read the author's personal data (the author's own CV, job board account and saved offers) and are not published:

- use the author's personal facts, CV or cover letters: `tests/automat/test_moje_cv_nowy_wyglad.py`, `tests/automat/test_baza_gotowosc.py`, `tests/automat/test_baza_pytania.py`, `tests/automat/test_cv_match_124_podobne.py`, `tests/automat/test_cv_match_124_regresje.py`, `tests/automat/test_cv_match_128.py`, `tests/automat/test_cv_match_236_nazwy.py`, `tests/automat/test_filtr_faktow_reguly.py`, `tests/automat/test_list_pdf_podpis.py`, `tests/automat/test_odpowiedzi_miedzy_biegami.py`, `tests/automat/test_oferta_ekran_poprawki.py`, `tests/automat/test_podglad_formularza_pola.py`, `tests/automat/test_podglad_listu.py`, `tests/automat/test_poprawa_cv_weryfikacja.py`, `tests/automat/test_rozstrzygniecia_kroki.py`, `tests/automat/test_rozstrzygniete_fakty.py`, `tests/automat/test_sprzecznosc_bazy_nie_zatrzymuje.py`, `tests/automat/test_tekst_odwolania_bazy.py`, `tests/automat/test_tozsamosc_faktu.py`, `tests/automat/test_rozstrzygniecia.py`, `tests/automat/test_dopasowanie_wymogow.py` (and 1 data files)
- refer to offers and companies from the author's own job search: `tests/automat/test_baza_dziennik.py`, `tests/automat/test_dubel_podobne.py`, `tests/automat/test_dzis_metadane.py`, `tests/automat/test_dzis_poprawki_1do1.py`, `tests/automat/test_dzis_v2.py`, `tests/automat/test_kanal_pracuj.py`, `tests/automat/test_klik_spoza_biegu.py`, `tests/automat/test_kontrola_formularza.py`, `tests/automat/test_liczniki_i_nazwy_stanow.py`, `tests/automat/test_ocena_pisz_mimo_to.py`, `tests/automat/test_ocena_rozstrzygniecia.py`, `tests/automat/test_odsiew_logika.py`, `tests/automat/test_oferty_filtry.py`, `tests/automat/test_panel_akcje_bez_przeladowania.py`, `tests/automat/test_potok_dubel.py`, `tests/automat/test_potok_poprawki.py`, `tests/automat/test_potok_zatrzymania.py`, `tests/automat/test_przeglad_galezi.py`, `tests/automat/test_serwer_pytania.py`, `tests/automat/test_strona_dubel_karty.py`, `tests/automat/test_wybor_bramki.py`, `tests/automat/test_zwiad_formularz.py`, `tests/automat/test_zwiad_kanal_regresje.py`, `tests/automat/test_zywotnosc_ogloszenia.py` (and 3 data files)
- read offers from the author's own database: `tests/automat/test_etap1_100_ofert.py`, `tests/automat/test_oferta_pobranie.py`, `tests/automat/test_oferta_jeden_format.py`
- check the author's release process with private rules: `tests/automat/test_wydanie_*.py`, `tests/automat/test_paczka_dane_produkcji.py`, `tests/potok/test_kontrola_wydania.py`

Rewriting any of them on fictional data is a good contribution.

## Security

Do not report security problems in public issues. See [SECURITY.md](SECURITY.md).

## Code of Conduct

This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md).

---

## Po polsku w skrócie

- Zgłoszenia i propozycje zmian piszesz po polsku albo po angielsku. Kod, komentarze i opisy commitów są po polsku.
- Start: `pip install -r requirements-dev.txt`, potem `python3 -m pytest -q tests/automat tests/czujka tests/potok`. Testy nie potrzebują modelu AI.
- Zasady zmian są w [CLAUDE.md](CLAUDE.md): każde ustawienie w panelu działa, żadnego progu ani słowa decydującego o ofercie w kodzie, sprzeczność rozstrzyga człowiek.
- Jedna zmiana na propozycję, test, który bez zmiany nie przechodzi, zero danych osobowych w plikach.
- Przyjętą zmianę przenosimy do prywatnego repozytorium z Tobą jako współautorem; wraca tu z następnym wydaniem.
