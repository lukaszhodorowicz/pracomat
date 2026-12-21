"""Krok 0 odsiewu (dane ogłoszeń nowych ofert i dociąganie pełnych opisów przez magazyn), pobieranie stron i pakiet oferty dla modelu.

Nowe oferty (pusty `Oferta pola`) i oferty z zapisem zastępczym po nieudanym pobraniu, których opis jest nadal pusty
albo krótki, dostają dane ogłoszenia jedną drogą na źródło (`odsiew/oferta_pobranie.py`, `odsiew/opisy_nowe.py`); oferty sprzed jednego formatu dociągają krótki albo ucięty opis jak dotąd.

Ekstraktory i `fetch_txt` pochodzą z bin/dociagnij_opisy.py. Progi pochodzą z ustawień konta.
Zmienia się wejście i wyjście (automat/magazyn zamiast
Baserow na stałe) i pobieranie stron: Crawl4AI i FlareSolverr tylko wtedy, gdy ich adres stoi w
`[opisy]` odsiew.toml; bez nich strona idzie zwykłym pobraniem HTTP.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from automat import sekret
from odsiew import filtry_zrodla, log, opisy_linkedin, opisy_nowe, opisy_stron, wiersze
from odsiew import ustawienia as ust
from odsiew.oferta_jobposting import jobposting
from odsiew.oferta_rekord import zapisano_pola
from odsiew.opisy_bin import D as _d
from odsiew.wiersze import dawniej_uciety_opis, ogranicz, pobierz_pule, zapisz
from odsiew.wzorce import czysc

czysc_html, ekstr_pracuj, fetch_txt = _d.czysc_html, _d.ekstr_pracuj, _d.fetch_txt
PRACUJ = _d.PRACUJ
TEMPO, TEMPO_FLARESOLVERR = 0.4, _d.TEMPO_FLARESOLVERR


def token_crawl4ai() -> str:
    """Token z ustawień odsiewu, gdy skonfigurowano Crawl4AI i wskazanie sekretu."""
    spec = ust.OPISY.get("crawl4ai_klucz", "")
    if not (ust.OPISY.get("crawl4ai_url") and spec):
        return ""
    return sekret.odczytaj(spec)


def _post_json(url: str, ladunek: dict, naglowki: dict, timeout: int):
    req = urllib.request.Request(
        url, data=json.dumps(ladunek).encode("utf-8"), headers=naglowki, method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as odp:
        return json.load(odp)


def _flaresolverr(url: str, timeout: int = 150):
    try:
        wynik = _post_json(
            ust.OPISY["flaresolverr_url"],
            {"cmd": "request.get", "url": url, "maxTimeout": 90000, **_d.dla_flaresolverra(_d.posrednik_dla_adresu(url))},
            {"Content-Type": "application/json"},
            timeout,
        )
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
    rozw = wynik.get("solution") or {}
    if wynik.get("status") != "ok" or rozw.get("status") != 200:
        return None
    return rozw.get("response") or ""


def _crawl4ai(url: str, timeout: int = 150):
    naglowki = {"Content-Type": "application/json"}
    try:
        tok = token_crawl4ai()
        if tok:
            naglowki["Authorization"] = "Bearer " + tok
        wynik = _post_json(
            ust.OPISY["crawl4ai_url"],
            {"urls": [url], "priority": 10},
            naglowki,
            timeout,
        )
    except Exception:  # noqa: BLE001 — sieć, zły JSON, brak klucza: jak w starym kroku 0, strona = None
        return None
    wyniki = wynik.get("results") or []
    if not wyniki or not wyniki[0].get("success"):
        return None
    return wyniki[0].get("html") or ""


def pobierz_strone(url: str):
    """HTML strony albo None: pracuj.pl przez FlareSolverr, inne przez Crawl4AI, gdy ustawione; inaczej zwykłe HTTP."""
    if "pracuj.pl" in (url or "") and ust.OPISY.get("flaresolverr_url"):
        return _flaresolverr(url)
    if ust.OPISY.get("crawl4ai_url") and not _d.posrednik_dla_adresu(url):  # portal z pośrednikiem: Crawl4AI poszedłby z adresu serwera
        return _crawl4ai(url)
    return fetch_txt(url)


def opis_dla(row, linkedin=None, *, zachowaj_html=None):
    """Opis oferty ze źródła wiersza: (tekst, 'opis') albo (None, powód). Reguły jak bin/dociagnij_opisy.py.

    `zachowaj_html` przyjmuje stronę użytą do ekstrakcji opisu, gdy jest dostępna.
    `linkedin` (opisy_linkedin.Dociagacz) obsługuje wiersze z LinkedIna; bez niego takie wiersze to błąd jak dotąd.
    """
    minimum = _min_opis(row)
    if linkedin is not None and opisy_linkedin.numer_oferty(row):
        opis, info = linkedin.opis(row)
        if opis is None:
            return None, info
        if len(opis) < minimum:
            return None, "ekstrakcja za krótka|" + str(len(opis))
        return opis, "opis"
    prefiks = _d.zrodlo_wiersza(row)
    if prefiks == PRACUJ:
        job_url = str(row.get("Job URL") or "").strip()
        if not job_url:
            return None, "brak Job URL"
        html_strony = pobierz_strone(job_url)
        if html_strony is None:
            return None, "BŁĄD pobrania strony"
        if zachowaj_html is not None:
            zachowaj_html(html_strony)
        opis = ekstr_pracuj(html_strony)
        if len(opis) < minimum:
            return None, "ekstrakcja za krótka|" + str(len(opis))
        return opis, "opis"
    if prefiks == "eurj_":
        # EU Remote Jobs: JSON-LD JobPosting na stronie oferty (D-2026-10-08); zza wyzwania Cloudflare
        # tylko przez FlareSolverr z `[opisy] flaresolverr_url`, bez niego wynik jak przy nieudanym zapasie
        job_url = str(row.get("Job URL") or "").strip()
        if not job_url:
            return None, "brak Job URL"
        tekst = fetch_txt(job_url)
        if (tekst is None or "JobPosting" not in tekst) and ust.OPISY.get(
            "flaresolverr_url"
        ):
            tekst = _flaresolverr(job_url)
        elif tekst is not None and "JobPosting" not in tekst:
            tekst = None
        if tekst is None:
            return None, "BŁĄD http"
        if zachowaj_html is not None:
            zachowaj_html(tekst)
        opis = _d.ekstr_jsonld(tekst)
        if len(opis) < minimum:
            return None, "ekstrakcja za krótka|" + str(len(opis))
        return opis, "opis"
    if not prefiks and row.get("Job URL") and not opisy_linkedin.numer_oferty(row) and dawniej_uciety_opis(row):
        html_strony = pobierz_strone(row["Job URL"])
        if html_strony is None:
            return None, "BŁĄD pobrania strony"
        if zachowaj_html is not None:
            zachowaj_html(html_strony)
        opis = opisy_stron.widoczny_opis(row["Job URL"], html_strony)
        if not opis:
            opis = _d.ekstr_jsonld(html_strony, sam_opis=True)
            if len(opis) < len(czysc_html(row["Job Description"])):
                return None, "BŁĄD niepełny opis w JSON-LD"
        if len(opis) < minimum:
            return None, "ekstrakcja za krótka|" + str(len(opis))
        return opis, "opis"
    # Pozostałe agregatory korzystają z API albo zwykłego HTTP źródła.
    return _d.opis_dla(row, min_opis=minimum, zachowaj_html=zachowaj_html)


def _cel_dociagania(row):
    if dawniej_uciety_opis(row):
        return True
    return len(czysc_html(row.get("Job Description") or "")) <= filtry_zrodla.prog(
        row, "dociagnij_opis_ponizej", ust.PROGI["dociagnij_opis_ponizej"], z_url=True
    )


def _uzupelnij_z_kolumn(row):
    """Opis i surowy blok z tego samego pobrania, gdy oferta wymaga uzupełnienia."""
    if not _cel_dociagania(row) or not (
        _d.zrodlo_wiersza(row) or (row.get("Job URL") and dawniej_uciety_opis(row))
    ):
        return {}
    strony = []
    try:
        opis, info = opis_dla(row, zachowaj_html=strony.append)
    finally:
        if not opisy_linkedin.przez_pule(row):
            _przerwa(row)
    if opis is None:
        raise ValueError(info)
    blok = jobposting(strony[-1]) if strony else None
    return {"opis_dociagniety": opis, **({"jobposting": blok} if blok else {})}


def _min_opis(row):
    return filtry_zrodla.prog(row, "min_pobrany_opis", ust.PROGI["min_pobrany_opis"], z_url=True)


def _przerwa(row):
    time.sleep(TEMPO_FLARESOLVERR if "pracuj.pl" in str(row.get("Job URL") or "") else TEMPO)


def dociagnij_opisy(dry_run=False, tab=625, log=log):
    """Dane ogłoszeń nowych ofert (jeden format pól) i pełne opisy dla ofert krótkich i dawniej przyciętych."""
    pula = pobierz_pule(tab, do_opisow=True)
    # Cykl obejmuje też ucięte oferty poza swoim oknem. Ręczne --scisle-id
    # zachowuje zakres wskazany przez użytkownika.
    w_zakresie = ogranicz(tab, pula)
    if not wiersze.SCISLE_ID:
        wybrane = {r["id"] for r in w_zakresie}
        w_zakresie += [r for r in pula if r["id"] not in wybrane and dawniej_uciety_opis(r)]
    cele = []
    z_linkedina = []
    li = opisy_linkedin.Dociagacz(limit=ust.PROGI["limit_opisow_linkedin"])
    nowe = []
    for row in w_zakresie:
        if opisy_nowe.nowa(row) or (opisy_nowe.do_ponowienia(row) and _cel_dociagania(row)):
            nowe.append(row)  # także ponowienie po nieudanym pobraniu, póki opis jest pusty albo krótki
            continue
        if zapisano_pola(row):
            continue
        if not _cel_dociagania(row):
            continue
        if _d.zrodlo_wiersza(row):
            cele.append(row)
        elif opisy_linkedin.numer_oferty(row):
            z_linkedina.append(row)
        elif dawniej_uciety_opis(row) and row.get("Job URL"):
            cele.append(row)
    nowe, wybrane, poza_limitem = opisy_nowe.podziel_linkedin(nowe, z_linkedina, li.limit)
    cele += wybrane
    wynik = {"cele": len(nowe) + len(cele), "ok": 0, "blad": 0, "krotkie": 0, "wyczyszczono_triaz": 0}
    patches = []
    opisy_nowe.pobierz_nowe(tab, nowe, dociagacz=li, poza_limitem=poza_limitem, min_opis=_min_opis,
                            wynik=wynik, patches=patches, log=log, przerwa=_przerwa,
                            uzupelnij_z_kolumn=_uzupelnij_z_kolumn)
    for numer, row in enumerate(cele):
        linkedin = not _d.zrodlo_wiersza(row) and opisy_linkedin.numer_oferty(row)
        prefiks = "linkedin" if linkedin else _d.zrodlo_wiersza(row) or "json-ld"
        tytul = str(row.get("Job Title") or "")[:40]
        try:
            opis, info = opis_dla(row, li) if prefiks == "linkedin" else opis_dla(row)
        except Exception as e:  # noqa: BLE001 — błąd jednej oferty nie przerywa tabeli
            opis, info = None, f"BŁĄD {type(e).__name__}: {str(e)[:120]}"
        if opis is None:
            klucz = "krotkie" if info.startswith("ekstrakcja za krótka") else "blad"
            wynik[klucz] += 1
            n, akcja = (
                (int(info.rsplit("|", 1)[1]) if klucz == "krotkie" else 0),
                info.split("|")[0],
            )
        else:
            patch = {"id": row["id"], "Job Description": opis}
            akcja = opisy_nowe.wyczysc_triaz(tab, row, patch, wynik)
            patches.append(patch)
            wynik["ok"] += 1
            n = len(opis)
        log(f"[dociąganie] {row['id']} {prefiks:<11} {tytul:<40} -> {n} zn. ({akcja})")
        if numer < len(cele) - 1 and not linkedin:  # LinkedIna rozkłada w czasie pula: przerwa tylko po odmowie
            _przerwa(row)
    if patches:  # na sucho `zapisz` tylko zapamiętuje wpisy (odsiew/wiersze.py)
        zapisz(tab, patches, etap="opisy")
    log(
        f"[dociąganie] podsumowanie: cele={wynik['cele']}, ok={wynik['ok']}, błąd={wynik['blad']}, "
        f"krótkie={wynik['krotkie']}, wyczyszczono triaż={wynik['wyczyszczono_triaz']}"
        + (" (PRÓBA — bez zapisu)" if dry_run else "")
    )
    return wynik


def pakiet(r):
    """Pakiet triażu z pełnym opisem i danymi do lokalnych kryteriów."""
    pelny = r.get("Job Description") or ""
    return {
        "id": r["id"],
        "title": r.get("Job Title") or "",
        "company": r.get("Company") or "",
        "location": r.get("Location") or "",
        "seniority": r.get("Seniority Level") or "",
        "salary": r.get("Salary") or "",
        "url": r.get("Job URL") or "",
        "work_mode": (r.get("Work Mode") or "").strip(),
        "desc": czysc(pelny),
        "_job_id": r.get("Job ID") or "",
        "_zrodlo": r.get("zrodlo") or "",
        "_pelny": pelny,
        "_stawka_od": r.get("Stawka od") or "",
        "_stawka_do": r.get("Stawka do") or "",
    }


_Z_PAKIETU = {
    "title": "Job Title", "company": "Company", "location": "Location", "seniority": "Seniority Level", "salary": "Salary",
    "url": "Job URL", "work_mode": "Work Mode", "_pelny": "Job Description", "_job_id": "Job ID", "_zrodlo": "zrodlo",
    "_stawka_od": "Stawka od", "_stawka_do": "Stawka do",
}


def wiersz_z_pakietu(o):
    """Wiersz w nazwach kolumn magazynu z pakietu triażu (pełny opis pod „Job Description”); inne klucze zostają."""
    w = {k: v for k, v in o.items() if k not in _Z_PAKIETU and k != "desc"}
    w.update({kol: o.get(klucz) or "" for klucz, kol in _Z_PAKIETU.items()})
    return w
