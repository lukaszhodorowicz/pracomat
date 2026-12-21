"""Kontrakt wspólnego formatu oferty dla każdego źródła z `czujka/zrodla/` i matryca odsiewu trybu pracy (D-2026-12-16-09).

Testy sprawdzają:
1. Każde źródło w `czujka/zrodla/` ma przypadek testowy; nowe źródło bez testu nie przechodzi testów.
2. Każde pole podane przez źródło na liście ofert trafia do rekordu z `ujednolic` i `rekord_ujednolicony`
   (także gdy blok JobPosting strony go nie zawiera), wartość strony ma pierwszeństwo, a różne wartości zostają obie.
3. Wartości trafiają w formacie rozumianym przez kryteria (umowa, pensja z walutą i okresem, poziom),
   a nierozpoznana wartość zostaje w rekordzie jako tekst i nie odrzuca oferty.
4. Każde źródło podające tryb pracy ma oferty zdalną, hybrydową i stacjonarną sprawdzone pełnym odsiewem skryptem
   przy Profilu „tylko zdalna” i „zdalna i hybryda” — względem ustawień użytkownika, bez prototypu.
"""

from __future__ import annotations

import ast
import datetime as dt
import json
from pathlib import Path

import pytest

import pomoc  # noqa: F401
from czujka.konfiguracja import TRYBY_LISTINGU_LINKEDIN
from czujka.zrodla import (
    PORTALE,
    euremotejobs,
    himalayas,
    jobicy,
    justjoin,
    linkedin,
    n8n_zlecenia,
    nofluffjobs,
    pracuj,
    remoteok,
    remoterocketship,
    weworkremotely,
    workingnomads,
)
from odsiew import audyt_formatu
from odsiew import oferta_rekord as orek
from odsiew import skrypt_ocena as so
from odsiew import skrypt_pensja, skrypt_przebieg, skrypt_tryb, skrypt_umowa, skrypt_ustawienia as su
from odsiew import ustawienia as ust
from odsiew.oferta_format import ujednolic

KORZEN = Path(__file__).resolve().parents[2]
TERAZ = dt.datetime(2026, 12, 16, 12, 0, tzinfo=dt.timezone.utc)
OPIS_NEUTRALNY = (
    "We are building a marketing automation platform for mid-market teams in Europe. "
    "You will design customer journeys, integrate CRM webhooks, maintain analytics dashboards, "
    "and collaborate closely with product managers and analysts across the organization. "
) * 3

# Kolumny z listy ofert -> pole rekordu wspólnego formatu, które nie może być puste, gdy źródło podało wartość.
MAPA_POL_LISTY = (
    ("tytul", "tytul"),
    ("firma", "firma"),
    ("lokalizacja", "lokalizacja"),
    ("work_mode", "tryb_z_portalu"),
    ("employment_type", "rodzaj_umowy"),
    ("seniority", "poziom"),
    ("industry", "branza"),
    ("posted", "data_publikacji"),
)


@pytest.fixture
def konto(monkeypatch):
    """Ustawienia konta i Profilu w pamięci, przywracane po teście."""
    for nazwa in su.POLA:
        monkeypatch.setattr(ust, nazwa, getattr(ust, nazwa))

    def ustaw(dane=None, *, tryby=("zdalna",), miasto="", dojazd=0, forma_umowy=(), prog_stawki=0, kraj="Polska"):
        kand = {
            "kraj": kraj,
            "kraj_kod": "PL",
            "preferencje": {
                "tryb_pracy": list(tryby),
                "miasto_pracy": miasto,
                "maks_dojazd_km": dojazd,
                "forma_umowy": list(forma_umowy),
                "prog_stawki": prog_stawki,
                "waluta_stawki": "PLN",
                "rozliczenie_stawki": "netto",
            },
        }
        su.zastosuj(dane or {}, kand)
        monkeypatch.setattr(ust, "DANE_CZUJKI", {"filtry": {"tytul_rdzen": ["marketing", "automation", "analyst", "specjalista"]}})

    ustaw()
    return ustaw


def _linkedin_oferta(work_mode="Remote", tryb_listingu=None, salary="20 000–25 000 PLN/mies.", typ="Contract"):
    karta = {
        "tytul": "Marketing Automation Specialist",
        "firma": "Studio Alfa",
        "miejsce": "Warszawa, Polska",
        "widelki": salary,
        "data": "2026-12-15",
        "job_url": "https://www.linkedin.com/jobs/view/990001",
        "job_id": "990001",
        "tryb_listingu": tryb_listingu,
    }
    szczegoly = {
        "opis": OPIS_NEUTRALNY,
        "seniority": "Mid-Senior level",
        "typ_zatrudnienia": typ,
        "funkcja": "Marketing",
        "branza": "Software Development",
        "aplikujacy": "12",
        "posted_wzgledny": "1 day ago",
        "work_mode": work_mode,
    }
    return linkedin.wiersz(karta, szczegoly)


def _pracuj_oferta(work_mode="Praca zdalna", salary="130–170\xa0zł netto (+\xa0VAT)\xa0/ godz.", typ="Kontrakt B2B"):
    grupa = {
        "jobTitle": "Specjalista ds. automatyzacji marketingu",
        "companyName": "Studio Beta",
        "salaryDisplayText": salary,
        "positionLevels": ["Starszy specjalista / Starsza specjalistka (senior)"],
        "typesOfContract": [typ],
        "lastPublicated": "2026-12-15T10:00:00Z",
        "jobDescription": OPIS_NEUTRALNY,
        "workModes": [work_mode],
        "expirationDate": "2027-01-15T00:00:00Z",
        "offers": [{"partitionId": "p-1", "displayWorkplace": "Warszawa", "offerAbsoluteUri": "https://www.pracuj.pl/praca/specjalista,oferta,1"}],
    }
    return pracuj.oferty_z_grupy(grupa)[0]


def _justjoin_oferta(portal="justjoin", work_mode="remote", typ="b2b", working_time="full_time"):
    adres = f"https://{portal}.example/job-offer/{{slug}}"
    dane = {
        "title": "Marketing Automation Specialist",
        "companyName": "Studio Gamma",
        "city": "Warszawa",
        "country": "PL",
        "workplaceType": work_mode,
        "experienceLevel": "senior",
        "workingTime": working_time,
        "publishedAt": "2026-12-15T10:00:00.1234567Z",
        "slug": "marketing-automation-1",
        "guid": "jj-1",
        "category": {"key": "marketing"},
        "employmentTypes": [{"currencySource": "original", "type": typ, "fromPerUnit": 140, "toPerUnit": 180, "currency": "PLN", "unit": "hour"}],
    }
    return justjoin.wiersz(portal, adres, dane)


def _nofluff_oferta(work_mode="remote", typ="b2b"):
    dane = {
        "title": "Marketing Automation Specialist",
        "name": "Studio Delta",
        "location": {"type": work_mode, "places": [{"city": "Warszawa"}]},
        "salary": {"from": 22000, "to": 28000, "currency": "PLN", "type": typ},
        "seniority": ["Senior"],
        "category": "marketing",
        "technology": "CRM",
        "posted": 1765792800000,
        "url": "marketing-automation-nfj",
    }
    return nofluffjobs.wiersz(dane)


def _himalayas_oferta():
    dane = {
        "title": "Marketing Automation Specialist",
        "companyName": "Studio Epsilon",
        "locationRestrictions": ["Poland", "Europe"],
        "minSalary": 90000,
        "maxSalary": 120000,
        "currency": "USD",
        "salaryPeriod": "annual",
        "seniority": ["Senior"],
        "employmentType": "Contractor",
        "pubDate": "2026-12-15T10:00:00Z",
        "applicationLink": "https://himalayas.app/jobs/studio-epsilon/1",
        "guid": "him-1",
        "description": OPIS_NEUTRALNY,
        "categories": ["Marketing"],
        "parentCategories": ["Growth"],
    }
    return himalayas.wiersz(dane)


def _jobicy_oferta():
    dane = {
        "jobTitle": "Marketing Automation Specialist",
        "companyName": "Studio Zeta",
        "jobGeo": "Europe",
        "annualSalaryMin": 80000,
        "annualSalaryMax": 100000,
        "salaryCurrency": "EUR",
        "jobLevel": "Senior",
        "jobType": ["Contract"],
        "jobIndustry": ["Marketing & Sales"],
        "pubDate": "2026-12-15 10:00:00",
        "url": "https://jobicy.com/jobs/1-marketing",
        "id": 101,
        "jobDescription": OPIS_NEUTRALNY,
    }
    return jobicy.wiersz(dane)


def _remoteok_oferta():
    dane = {
        "position": "Marketing Automation Specialist",
        "company": "Studio Eta",
        "location": "Europe",
        "salary_min": 90000,
        "salary_max": 110000,
        "date": "2026-12-15T10:00:00Z",
        "url": "https://remoteok.com/remote-jobs/101",
        "id": "rok-1",
        "description": OPIS_NEUTRALNY,
        "tags": ["marketing", "automation", "crm"],
    }
    return remoteok.wiersz(dane)


def _weworkremotely_oferta():
    blok = (
        "<item>"
        "<guid>https://weworkremotely.com/remote-jobs/studio-theta-marketing</guid>"
        "<link>https://weworkremotely.com/remote-jobs/studio-theta-marketing</link>"
        "<title>Studio Theta: Marketing Automation Specialist</title>"
        "<region>Europe</region>"
        "<type>Contract</type>"
        "<category>Marketing</category>"
        "<pubDate>Tue, 15 Dec 2026 10:00:00 +0000</pubDate>"
        f"<description>{OPIS_NEUTRALNY}</description>"
        "</item>"
    )
    return weworkremotely.wiersz(blok)


def _workingnomads_oferta():
    dane = {
        "id": 501,
        "title": "Marketing Automation Specialist",
        "company": "Studio Iota",
        "location_base": "Europe",
        "locations": ["Europe"],
        "category_name": "Marketing",
        "experience_level": "SENIOR_LEVEL",
        "position_type": "Contract",
        "pub_date": "2026-12-15T10:00:00Z",
        "apply_url": "https://example.test/apply/501",
        "salary_range": "$95 per hour",
        "annual_salary_usd": 120000,
        "description": OPIS_NEUTRALNY,
        "slug": "marketing-automation-501",
    }
    return workingnomads.wiersz(dane)


def _n8n_zlecenia_oferta():
    dane = {
        "id": 77,
        "slug": "szukam-specjalisty-n8n",
        "title": "Hiring n8n automation specialist",
        "created_at": "2026-12-15T10:00:00Z",
        "tags": [{"name": "automation"}, {"name": "marketing"}],
    }
    return n8n_zlecenia.wiersz(dane)


def _euremotejobs_oferta():
    blok = (
        '123" class="job_listing job_listing_region-remote-jobs-europe '
        'job_listing_type-freelance job_listing_category-marketing" '
        'data-href="https://euremotejobs.com/job/marketing-automation-123/">'
        '<h3 class="job_listing-title">Marketing Automation Specialist</h3>'
        '<div class="job_listing-company"><strong>Studio Kappa</strong></div>'
        '<span>Posted 5 hours ago</span></li>'
    )
    return euremotejobs.wiersz(blok, 5.0, TERAZ)


def _remoterocketship_oferta():
    jp = {
        "@type": "JobPosting",
        "title": "Marketing Automation Specialist",
        "hiringOrganization": {"name": "Studio Lambda"},
        "applicantLocationRequirements": {"name": "Poland"},
        "baseSalary": {"currency": "USD", "value": {"minValue": 90000, "maxValue": 120000, "unitText": "YEAR"}},
        "description": OPIS_NEUTRALNY,
        "employmentType": "CONTRACTOR",
        "datePosted": "2026-12-15T10:00:00Z",
    }
    return remoterocketship.wiersz("rr_lambda/1", {"url": "https://www.remoterocketship.com/company/lambda/jobs/1", "loc_dom": "Poland"}, jp, 0)


# Każde źródło z czujka/zrodla/: (fabryka oferty z listy, surowe dane ze strony bez pól opcjonalnych)
PRZYPADKI_ZRODEL = {
    "linkedin": (_linkedin_oferta, lambda o: {"linkedin": {"opis": o["opis"]}}),
    "pracuj": (_pracuj_oferta, lambda o: {"jobposting": {"@type": "JobPosting", "description": o["opis"]}}),
    "justjoin": (_justjoin_oferta, lambda o: {"jobposting": {"@type": "JobPosting", "description": OPIS_NEUTRALNY}}),
    "rocketjobs": (lambda: _justjoin_oferta("rocketjobs"), lambda o: {"jobposting": {"@type": "JobPosting", "description": OPIS_NEUTRALNY}}),
    "nofluffjobs": (_nofluff_oferta, lambda o: {"jobposting": {"@type": "JobPosting", "description": OPIS_NEUTRALNY}}),
    "himalayas": (_himalayas_oferta, lambda o: {"baza": {"opis": o["opis"], "tytul": o["tytul"], "firma": o["firma"], "lokalizacja": o["lokalizacja"], "work_mode": "", "salary": o["salary"], "posted": o["posted"]}}),
    "jobicy": (_jobicy_oferta, lambda o: {"jobposting": {"@type": "JobPosting", "description": o["opis"]}}),
    "remoteok": (_remoteok_oferta, lambda o: {"jobposting": {"@type": "JobPosting", "description": o["opis"]}}),
    "weworkremotely": (_weworkremotely_oferta, lambda o: {"baza": {"opis": o["opis"], "tytul": o["tytul"], "firma": o["firma"], "lokalizacja": o["lokalizacja"], "work_mode": "", "salary": "", "posted": o["posted"]}}),
    "workingnomads": (_workingnomads_oferta, lambda o: {"workingnomads": {"description": o["opis"]}}),
    "n8n_zlecenia": (_n8n_zlecenia_oferta, lambda o: {"baza": {"opis": OPIS_NEUTRALNY, "tytul": o["tytul"], "firma": o["firma"], "lokalizacja": o["lokalizacja"], "work_mode": "", "salary": "", "posted": o["posted"]}}),
    "euremotejobs": (_euremotejobs_oferta, lambda o: {"baza": {"opis": OPIS_NEUTRALNY, "tytul": o["tytul"], "firma": o["firma"], "lokalizacja": o["lokalizacja"], "work_mode": "", "salary": "", "posted": o["posted"]}}),
    "remoterocketship": (_remoterocketship_oferta, lambda o: {"baza": {"opis": o["opis"], "tytul": o["tytul"], "firma": o["firma"], "lokalizacja": o["lokalizacja"], "work_mode": "", "salary": o["salary"], "posted": o["posted"]}}),
}


def _moduly_zrodel_ze_zbierz() -> set[str]:
    """Każdy plik `czujka/zrodla/*.py` z funkcją `zbierz` na poziomie modułu."""
    znalezione = set()
    for plik in sorted((KORZEN / "czujka" / "zrodla").glob("*.py")):
        if plik.name == "__init__.py":
            continue
        drzewo = ast.parse(plik.read_text(encoding="utf-8"), str(plik))
        if any(isinstance(n, ast.FunctionDef) and n.name == "zbierz" for n in drzewo.body):
            znalezione.add(plik.stem)
    return znalezione


def _wiersz_magazynu(zrodlo: str, oferta_czujki: dict) -> dict:
    return {
        "tab": 624 if zrodlo == "pracuj" else 625,
        "id": 101,
        "zrodlo": f"czujka:{zrodlo}",
        **{k: v for k, v in oferta_czujki.items() if k not in ("meta", "portal", "_id", "_wygasa")},
    }


# --- 3. Kontrakt źródeł: nowe źródło bez testu nie przechodzi ---

def test_kazde_zrodlo_z_czujki_ma_test_kontraktu():
    moduly = _moduly_zrodel_ze_zbierz()
    assert set(PORTALE) == moduly, f"Rozjazd PORTALE i modułów czujka/zrodla/: {set(PORTALE) ^ moduly}"
    brakujace = sorted(moduly - set(PRZYPADKI_ZRODEL))
    nadmiarowe = sorted(set(PRZYPADKI_ZRODEL) - moduly)
    assert brakujace == [], f"Nowe źródło w czujka/zrodla/ bez testu kontraktu: {brakujace}"
    assert nadmiarowe == [], f"Nieistniejące źródło w PRZYPADKI_ZRODEL: {nadmiarowe}"


@pytest.mark.parametrize("zrodlo", sorted(PRZYPADKI_ZRODEL))
def test_kontrakt_zrodla_zachowuje_kazde_pole_z_listy(zrodlo):
    fabryka, surowe_fn = PRZYPADKI_ZRODEL[zrodlo]
    oferta_czujki = fabryka()
    wiersz = _wiersz_magazynu(zrodlo, oferta_czujki)
    surowe = surowe_fn(oferta_czujki)

    _, rekord = ujednolic(wiersz, "Strona", surowe)
    zapisany = {**wiersz, "oferta_pola": json.dumps({"metoda_pobrania": "Strona"})}
    rekord_z_bazy = orek.rekord_ujednolicony(zapisany, wiersz["tab"])

    for r in (rekord, rekord_z_bazy):
        for kol, pole in MAPA_POL_LISTY:
            if str(wiersz.get(kol) or "").strip():
                assert str(r.get(pole) or "").strip(), f"{zrodlo}: zgubione pole {kol} -> {pole}"
        if any(str(wiersz.get(k) or "").strip() for k in ("salary", "stawka_od", "stawka_do")):
            assert str(r.get("widelki_od") or "").strip(), f"{zrodlo}: zgubiona pensja"
            assert r["waluta"], f"{zrodlo}: brak waluty dla pensji {wiersz.get('salary')!r}"
            assert r["okres_stawki"], f"{zrodlo}: brak okresu dla pensji {wiersz.get('salary')!r}"
    for kol in ("salary", "stawka_od", "stawka_do"):
        if str(wiersz.get(kol) or "").strip():
            assert audyt_formatu.pensja_zachowana(kol, wiersz, rekord_z_bazy), f"{zrodlo}: zakres pensji z {kol} zgubiony"


# --- 1 & 2. Pierwszeństwo strony, zachowanie obu wartości, formaty kryteriów i nierozpoznane wartości ---

def test_strona_ma_pierwszenstwo_a_rozne_wartosci_zostaja_obie():
    wiersz = _wiersz_magazynu("justjoin", _justjoin_oferta("justjoin", work_mode="hybrid", typ="permanent"))
    wiersz["seniority"] = "senior"
    wiersz["industry"] = "FinTech"
    wiersz["lokalizacja"] = "Kraków"
    jp = {
        "@type": "JobPosting",
        "title": "Marketing Lead (strona)",
        "hiringOrganization": {"name": "Firma Strona"},
        "description": OPIS_NEUTRALNY,
        "jobLocation": {"address": {"addressLocality": "Warszawa", "addressCountry": "PL"}},
        "jobLocationType": "TELECOMMUTE",
        "employmentType": "CONTRACTOR",
        "industry": "SaaS",
        "baseSalary": {"currency": "PLN", "value": {"minValue": 20000, "maxValue": 25000, "unitText": "MONTH"}},
    }
    _, r = ujednolic(wiersz, "Strona", {"jobposting": jp})
    assert r["tytul"] == "Marketing Lead (strona)"
    assert r["firma"] == "Firma Strona"
    assert r["tryb_z_portalu"] == "zdalna (TELECOMMUTE), hybrid"
    assert r["rodzaj_umowy"] == "CONTRACTOR, permanent / full_time"
    assert r["poziom"] == "senior"
    assert r["branza"] == "SaaS, FinTech"
    assert r["lokalizacja"] == "Warszawa, PL, Kraków"
    assert (r["widelki_od"], r["widelki_do"], r["waluta"], r["okres_stawki"]) == (20000, 25000, "PLN", "MONTH")


def test_pracuj_czesciowa_pensja_ze_strony_zostaje_a_zakres_listy_stoi_obok():
    wiersz = _wiersz_magazynu("pracuj", _pracuj_oferta(salary="18\xa0000–25\xa0000\xa0zł brutto\xa0/ mies."))
    jp = {
        "@type": "JobPosting",
        "description": OPIS_NEUTRALNY,
        "baseSalary": {"currency": "PLN", "value": {"value": 25000}},
    }
    _, r = ujednolic(wiersz, "Strona", {"jobposting": jp})
    assert (r["widelki_od"], r["widelki_do"], r["waluta"], r["okres_stawki"]) == (25000, "", "PLN", "")
    z_bazy = orek.rekord_ujednolicony({**wiersz, "oferta_pola": orek.spakuj_pola(r)}, wiersz["tab"])
    assert z_bazy["pensja_z_listy"] == [{"od": 18000, "do": 25000, "waluta": "PLN", "okres": "MONTH",
                                         "tekst": "18\xa0000–25\xa0000\xa0zł brutto\xa0/ mies."}]


@pytest.mark.parametrize(("salary", "stawka_od", "stawka_do", "oczekiwane"), [
    ("360 000 zł rocznie", "30000", "30000", (360000, "", "PLN", "YEAR")),
    ("od 5 500 do 7 000 zł brutto", "5500", "7000", (5500, 7000, "PLN", "MONTH")),
    ("90–115 PLN", "19320", "19320", (19320, 19320, "PLN", "MONTH")),
    ("130–170\xa0zł netto (+\xa0VAT)\xa0/ godz.", "", "", (130, 170, "PLN", "HOUR")),
    ("100000-120000 USD/annual", "", "", (100000, 120000, "USD", "YEAR")),
    ("2500-3250 EUR/monthly", "", "", (2500, 3250, "EUR", "MONTH")),
    ("$96 per hour", "", "", (96, "", "USD", "HOUR")),
    ("od 1000 do 1190 PLN netto/dzień", "21000", "24990", (1000, 1190, "PLN", "DAY")),
])
def test_pensja_z_listy_trafia_w_formacie_rozumianym_przez_kryterium(konto, salary, stawka_od, stawka_do, oczekiwane):
    konto(prog_stawki=20000)
    wiersz = _wiersz_magazynu("linkedin", _linkedin_oferta(salary=salary))
    wiersz["stawka_od"], wiersz["stawka_do"] = stawka_od, stawka_do
    _, r = ujednolic(wiersz, "LinkedIn", {"linkedin": {"opis": OPIS_NEUTRALNY}})
    assert (r["widelki_od"], r["widelki_do"], r["waluta"], r["okres_stawki"]) == oczekiwane
    wynik = skrypt_pensja.pensja(r)
    assert wynik["decyzja"] in (so.PRZECHODZI, so.ODPADA)


@pytest.mark.parametrize(("pole_listy", "oczekiwane_formy"), [
    ("b2b / full_time", {"B2B"}),
    ("permanent / full_time", {"UoP"}),
    ("mandate_contract / full_time", {"UZ"}),
    ("b2b", {"B2B"}),
    ("permanent", {"UoP"}),
    ("zlecenie", {"UZ"}),
    ("freelance / kontrakt", {"B2B"}),
    ("Contractor", {"B2B"}),
    ("contract of employment", {"UoP"}),
    ("Umowa o pracę, Kontrakt B2B", {"UoP", "B2B"}),
])
def test_forma_umowy_z_listy_jest_rozumiana_przez_kryterium(konto, pole_listy, oczekiwane_formy):
    konto(forma_umowy=["UoP", "B2B"])
    wiersz = _wiersz_magazynu("justjoin", _justjoin_oferta())
    wiersz["employment_type"] = pole_listy
    _, r = ujednolic(wiersz, "Strona", {"jobposting": {"@type": "JobPosting", "description": OPIS_NEUTRALNY}})
    znalezione, _ = skrypt_umowa.formy(r)
    assert znalezione == oczekiwane_formy


def test_nierozpoznane_wartosci_zostaja_jako_tekst_i_nie_odrzucaja_oferty(konto):
    konto(tryby=("zdalna",), forma_umowy=["UoP"], prog_stawki=20000)
    wiersz = {
        "tab": 625,
        "id": 77,
        "zrodlo": "czujka:euremotejobs",
        "tytul": "Marketing Automation Specialist",
        "firma": "Studio Omega",
        "lokalizacja": "Poland",
        "work_mode": "elastyczny-model-x",
        "employment_type": "wspolpraca-niestandardowa",
        "salary": "konkurencyjne wynagrodzenie",
        "seniority": "czarodziej-poziomu-7",
        "industry": "automatyzacja",
        "posted": "2026-12-15",
        "url": "https://example.test/77",
        "opis": OPIS_NEUTRALNY,
    }
    _, r = ujednolic(wiersz, "Baza", {"baza": {"opis": OPIS_NEUTRALNY}})
    assert r["tryb_z_portalu"] == "elastyczny-model-x"
    assert r["rodzaj_umowy"] == "wspolpraca-niestandardowa"
    assert r["widelki_od"] == "konkurencyjne wynagrodzenie"
    assert r["poziom"] == "czarodziej-poziomu-7"

    wynik = skrypt_przebieg.przebieg_skryptu([r])
    poz = wynik["oferty"][0]
    assert poz["status"] == skrypt_przebieg.W_GRZE
    assert all(o["decyzja"] != so.ODPADA for o in poz["odsiew"])


# --- 4. Matryca odsiewu trybu pracy dla każdego źródła podającego tryb ---

ZRODLA_Z_TRYBEM = {
    "justjoin": {
        "zdalna": lambda: _justjoin_oferta("justjoin", "remote"),
        "hybrydowa": lambda: _justjoin_oferta("justjoin", "hybrid"),
        "stacjonarna": lambda: _justjoin_oferta("justjoin", "office"),
    },
    "rocketjobs": {
        "zdalna": lambda: _justjoin_oferta("rocketjobs", "remote"),
        "hybrydowa": lambda: _justjoin_oferta("rocketjobs", "hybrid"),
        "stacjonarna": lambda: _justjoin_oferta("rocketjobs", "office"),
    },
    "nofluffjobs": {
        "zdalna": lambda: _nofluff_oferta("remote"),
        "hybrydowa": lambda: _nofluff_oferta("hybrid"),
        "stacjonarna": lambda: _nofluff_oferta("office"),
    },
    "pracuj": {
        "zdalna": lambda: _pracuj_oferta("Praca zdalna"),
        "hybrydowa": lambda: _pracuj_oferta("Praca hybrydowa (2 dni w biurze)"),
        "stacjonarna": lambda: _pracuj_oferta("Praca stacjonarna"),
    },
    "linkedin": {
        "zdalna": lambda: _linkedin_oferta(work_mode="", tryb_listingu=TRYBY_LISTINGU_LINKEDIN["2"]),
        "hybrydowa": lambda: _linkedin_oferta(work_mode="", tryb_listingu=TRYBY_LISTINGU_LINKEDIN["3"]),
        "stacjonarna": lambda: _linkedin_oferta(work_mode="", tryb_listingu=TRYBY_LISTINGU_LINKEDIN["1"]),
    },
}


def test_matryca_trybu_obejmuje_kazde_zrodlo_ktore_podaje_tryb():
    podajace = {z for z, (fab, _) in PRZYPADKI_ZRODEL.items() if fab()["work_mode"]}
    assert set(ZRODLA_Z_TRYBEM) == podajace


@pytest.mark.parametrize("zrodlo", sorted(ZRODLA_Z_TRYBEM))
@pytest.mark.parametrize("tryb_oferty", ["zdalna", "hybrydowa", "stacjonarna"])
@pytest.mark.parametrize(("profil_nazwa", "tryby_profilu", "oczekiwane_dla"), [
    ("tylko_zdalna", ("zdalna",), {"zdalna": so.PRZECHODZI, "hybrydowa": so.ODPADA, "stacjonarna": so.ODPADA}),
    ("zdalna_i_hybryda", ("zdalna", "hybrydowa"), {"zdalna": so.PRZECHODZI, "hybrydowa": so.PRZECHODZI, "stacjonarna": so.ODPADA}),
])
def test_odsiew_trybu_wg_profilu_uzytkownika_dla_kazdego_zrodla(
    konto, zrodlo, tryb_oferty, profil_nazwa, tryby_profilu, oczekiwane_dla
):
    konto(tryby=tryby_profilu, miasto="Warszawa", dojazd=0)
    oferta_czujki = ZRODLA_Z_TRYBEM[zrodlo][tryb_oferty]()
    wiersz = _wiersz_magazynu(zrodlo, oferta_czujki)
    surowe = PRZYPADKI_ZRODEL[zrodlo][1](oferta_czujki)
    _, rekord = ujednolic(wiersz, "Strona", surowe)

    wynik = skrypt_przebieg.przebieg_skryptu([rekord])
    poz = wynik["oferty"][0]
    ocena_trybu = next(o for o in poz["odsiew"] if o["kryterium"] == skrypt_tryb.TRYB)
    oczekiwana = oczekiwane_dla[tryb_oferty]
    assert ocena_trybu["decyzja"] == oczekiwana, (zrodlo, tryb_oferty, profil_nazwa, ocena_trybu)
    if oczekiwana == so.ODPADA:
        assert poz["status"] == f"odpadła w kroku {skrypt_tryb.KROK_TRYBU}"
    else:
        assert poz["status"] == skrypt_przebieg.W_GRZE
        assert poz["tryb_oferty"] == tryb_oferty
