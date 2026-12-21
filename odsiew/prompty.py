"""Prompty odsiewu wpisane w kod: zwiad kanału aplikacji, treść oceny wstępnej.

Każdy tekst ogłoszenia jedzie w granicach danych (`automat.obca_tresc`), a agenci 3b i zwiadu
czytają strony wyłącznie skryptem `automat/narzedzia/czytaj_strone.py` (z opcjonalnym Crawl4AI z konfiguracji),
nigdy przez wolny `curl` ani odczyt plików z sekretami.
"""

from automat import obca_tresc as obca
from automat.polityka_kanalu import polityka
from automat.narzedzia import czytaj_strone
from odsiew import ustawienia as ust
from model_prompt import ZadanieAgenta, normalizuj_ogloszenie, opakuj_stale, prefiks

PROMPT_KANAL = """Jesteś zwiadowcą kanału aplikacji o pracę. Dla PODANEJ oferty ustal fakty — nie zgaduj.

{regula}

CEL (zwróć w JSON):
1. `zyje` — czy ogłoszenie jest wciąż aktywne (sprawdź źródłowy URL i/lub ATS pracodawcy).
{polityka_kanalu}

NARZĘDZIA (jedyne dozwolone polecenie powłoki):
- `{czytnik} <URL>` (można podać 2-3 adresy naraz) — pobiera stronę WWW jako JSON z polem `markdown` (z obsługą JS, gdy Crawl4AI jest ustawiony). Nie masz `curl` ani innych programów.
- Wzorce ATS: apply.workable.com/<firma> · job-boards[.eu].greenhouse.io/<firma> · jobs.lever.co/<firma> · jobs.ashbyhq.com/<firma> · <firma>.bamboohr.com/careers · <firma>.zohorecruit.com/jobs/Careers · strona firmy /careers /jobs.

ZASADY TWARDE:
- KAŻDY URL w odpowiedzi musi być sprawdzony (2xx/3xx + rola faktycznie widoczna). URL niesprawdzony = nie podawaj.
- `zyje:false` TYLKO przy twardym dowodzie (404/410, "no longer accepting", rola zniknęła z działającego ATS). Wątpliwość → "NIEPEWNE".
- `geo:"BLOKADA"` TYLKO z dosłownym cytatem ograniczenia w dowodach. Wątpliwość → "NIEPEWNE".
- Maksymalnie ~8 sprawdzeń.

OFERTA:
{oferta}

ODPOWIEDŹ: WYŁĄCZNIE jeden obiekt JSON:
{{"id": {id}, "zyje": true|false|"NIEPEWNE", "ats": "<nazwa|null>", "kanal_url": "<URL|null>", "geo": "OK_PL"|"BLOKADA"|"NIEPEWNE", "dowody": ["<url> — <co potwierdza, kod HTTP>"], "uwagi": "<1-2 zdania>"}}"""


def system_oceny(system, cv, kryteria_blok=""):
    """Blok systemu oceny wstępnej z CV kandydata na końcu: stały między ofertami, więc model trzyma go w pamięci podręcznej."""
    dodatek = f"\n\n{kryteria_blok}\n" if kryteria_blok else ""
    return f"""{obca.REGULA}

{system}{dodatek}

### My Resume:
{cv}
"""


def tresc_oceny(o, cv=None, *, z_opisem=True):
    """Treść użytkownika dla oceny wstępnej: opis, widełki i dane oferty w granicach danych; CV tylko gdy podane."""
    cv_sekcja = f"\n### My Resume:\n{cv}\n" if cv else ""
    opis = f"### Job Description:\n{normalizuj_ogloszenie(o['desc'])}\n\n" if z_opisem else ""
    dane_oferty = (
        f"{opis}"
        f"### Salary Range\n\n{o.get('salary') or 'brak danych'}\n\n"
        f"### Additional INFO\n\n"
        f"job_id: {o['id']}\n\n"
        f"job_title: {o['title']}\n"
        f"seniority_level: {o.get('seniority') or 'brak danych'}\n"
        f"company_name: {o['company']}\n"
        f"location: {o.get('location') or 'brak danych'}"
    )
    return (
        "Here is the job description. The candidate facts are in the System Prompt. "
        "Evaluate alignment and generate output as defined in the System Prompt.\n\n"
        + obca.opakuj(dane_oferty, "ogłoszenie o pracę do oceny wstępnej")
        + cv_sekcja
    )


TABLICA_STARTU = (
    "PUNKT STARTU: pole `company_job_board` to potwierdzona wcześniej tablica ofert tej firmy ({tablica}). "
    "Zacznij od niej; skrypt nie znalazł tam tej roli po tytule. Sama tablica to NIE jest `kanal_url` — "
    "podaj adres konkretnego ogłoszenia albo null.\n\n"
)


def prompt_kanal(oferta_json, id_oferty, tablica=""):
    """PROMPT_KANAL z ofertą (JSON) w granicach danych i poleceniem `czytaj_strone.py`; `tablica` to punkt startu."""
    czytnik = czytaj_strone.polecenie(ust.KORZEN)
    zadanie = PROMPT_KANAL.replace("OFERTA:\n{oferta}\n\n", "").replace("{regula}\n\n", "")
    if tablica:
        zadanie = zadanie.replace("ZASADY TWARDE:", TABLICA_STARTU.replace("{tablica}", tablica) + "ZASADY TWARDE:")
    zadanie = zadanie.replace("{polityka_kanalu}", polityka(ust.DANE, ust.KANDYDAT))
    return ZadanieAgenta((*prefiks(), opakuj_stale(oferta_json, "ogłoszenie do zwiadu kanału")),
                  zadanie.replace("{czytnik}", czytnik).replace("{id}", str(id_oferty)))
