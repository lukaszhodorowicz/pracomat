"""Testy przeniesienia filtrów czujki do ustawień: parytet 13 źródeł, izolacja per źródło, dziedziczenie wspólnych, panel."""

import datetime as dt
import re
import tempfile
import unittest
from pathlib import Path

from atrapy import TERAZ, AtrapaHttp, fx, fxj, kontekst
from czujka.filtry import filtruj_agregatory, powod_odrzucenia
from czujka.konfiguracja import DOMYSLNE, BladKonfiguracji, filtry_portalu
from pomoc_frazy import sprawdz
from czujka.oferta import Wynik, do_ms, oferta
from czujka.tytuly import firma_zablokowana, firmy_z_listy, powod_tytulu, wzorzec_slow
from czujka.zrodla import (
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
    rocketjobs,
    weworkremotely,
    workingnomads,
)

TERAZ_MS = int(TERAZ.timestamp() * 1000)
TERAZ_GRUDZIEN = dt.datetime(2026, 12, 1, 10, 9, 9, tzinfo=dt.timezone.utc)
META = {
    "seniority": [],
    "employment": "",
    "salmin": None,
    "salmax": None,
    "salperiod": "",
    "desc": "automation n8n workflow",
    "categories": [],
    "location": "Worldwide",
}
LI_GRUPY = {"kolejnosc": ["g"], "grupy": {"g": ["AI Consultant"]}, "zapytan_naraz": 1}


def baza_konfig(dodatkowe=None):
    surowe = {"portale": {"linkedin": dict(LI_GRUPY)}}
    if dodatkowe:
        for k, v in dodatkowe.items():
            if k == "portale":
                for p, pv in v.items():
                    surowe["portale"][p] = {**surowe["portale"].get(p, {}), **pv}
            else:
                surowe[k] = v
    return sprawdz(surowe)


class TestWzorzecSlow(unittest.TestCase):
    def test_cale_slowo_vs_gwiazdka_na_koncu_i_znaki_specjalne(self):
        w_cale = wzorzec_slow(["engineer", "java", "qa", ".net", "l&d", "c++"])
        self.assertTrue(w_cale.search("Software Engineer"))
        self.assertIsNone(w_cale.search("Engineering Manager"))
        self.assertTrue(w_cale.search("Senior Java Specialist"))
        self.assertIsNone(w_cale.search("JavaScript Manager"))
        self.assertTrue(w_cale.search("QA Lead"))
        self.assertIsNone(w_cale.search("Quality Manager"))
        self.assertTrue(w_cale.search("ASP.NET Lead"))
        self.assertIsNone(w_cale.search("My.network Admin"))
        self.assertTrue(w_cale.search("Head of L&D"))
        self.assertTrue(w_cale.search("Senior C++ Consultant"))

        w_prefiks = wzorzec_slow(["engineer*", "programist*", "siłow*"])
        self.assertTrue(w_prefiks.search("Engineering Manager"))
        self.assertTrue(w_prefiks.search("Programista AI"))
        self.assertTrue(w_prefiks.search("Trener siłowni"))

        w_fraza = wzorzec_slow(["developer relations", "business central"])
        self.assertTrue(w_fraza.search("Developer  Relations Manager"))
        self.assertTrue(w_fraza.search("Business Central Consultant"))

        w_frag = wzorzec_slow(["*gpt*", "*crm*", "*react*", "*engineer"])
        self.assertTrue(w_frag.search("ChatGPT and CRMs with reactive stack"))
        self.assertTrue(w_frag.search("Bioengineer"))
        self.assertIsNone(w_frag.search("Engineering Manager"))


# Wzorzec referencyjny sprzed cv-match-25 (1:1 ze starych `czujka/tytuly.py`, `czujka/filtry.py`, `czujka/zrodla/n8n_zlecenia.py`)
# używany wyłącznie do testu różnicowego parytetu: nowy kod na domyślnych ustawieniach musi dać te same decyzje co stary.
_STARE_BAN_WSPOLNE = (
    r"developer|{engineer}programist|architekt|architect|devops|\bqa\b|fullstack|full[- ]stack|"
    r"frontend|front[- ]end|backend|back[- ]end|golang|\bjava\b|python|\.net\b|data scientist|scientist|tester"
)
_STARE_BAN = re.compile(_STARE_BAN_WSPOLNE.format(engineer="engineer|"), re.I)
_STARE_BAN_AGG = re.compile(_STARE_BAN_WSPOLNE.format(engineer=r"engineer\b|"), re.I)
_STARE_BAN_N8N = re.compile(_STARE_BAN_WSPOLNE.format(engineer=""), re.I)
_STARY_WYJATEK = re.compile(r"developer\s+(marketing|relations|advocacy)|devrel", re.I)
_STARY_SZUM_LI = re.compile(r"personaln|fitness|siłow|silow|zdrofit|annotat|labell?ing|\brater\b|rlhf|data collection", re.I)
_STARY_SZUM_PR = re.compile(r"personaln|fitness|siłow|silow|zdrofit|sportow|annotat|labell?ing|\brater\b|rlhf|data collection", re.I)
_STARE_PROFILE = {
    "linkedin": (_STARE_BAN, _STARY_SZUM_LI),
    "pracuj": (_STARE_BAN, _STARY_SZUM_PR),
    "agregator": (_STARE_BAN_AGG, None),
    "n8n_zlecenia": (_STARE_BAN_N8N, None),
}
_STARE_GEO_OK = [
    "worldwide", "poland", "united states", "united kingdom", "germany", "canada", "ireland", "netherlands", "spain",
    "portugal", "france", "italy", "belgium", "austria", "switzerland", "sweden", "norway", "denmark", "finland",
    "czech", "slovakia", "romania", "bulgaria", "croatia", "estonia", "lithuania", "latvia", "hungary", "greece",
    "slovenia", "serbia", "ukraine", "europe", "emea", "united arab emirates",
]
_STARA_CZARNA = [
    "developer", "engineer", "programista", "architect", "qa", "devops", "fullstack", "full stack", "frontend",
    "front-end", "backend", "back-end", "golang", "java", ".net", "scientist", "tester", "sdet", "personal trainer",
    "trener personalny", "fitness",
]
_STARE_SEN_OK = ["mid-level", "senior", "manager", "director", "lead"]
_STARE_EMP_REJECT = ["intern", "internship", "temporary", "apprentice", "apprenticeship"]
_STARE_BLOKERY = [
    "security clearance", "top secret", "ts/sci", "us citizenship", "u.s. citizenship", "must be a us citizen",
    "must be a u.s. citizen", "active clearance", "polygraph",
]
_STARE_SYGNALY = [
    "n8n", "make.com", "zapier", "automation", "automate", "no-code", "no code", "low-code", "workflow",
    "marketing automation", "crm", "hubspot", "salesforce", "ai agent", "agents", "prompt", "gpt", "llm", "chatbot",
    "integration", "operations", "go high level", "gohighlevel", "ghl", "clay",
]
_STARE_ANTY = [
    "machine learning engineer", "deep learning", "pytorch", "tensorflow", "kubernetes", "data scientist", "phd",
    "react", "software engineer", "native german", "fluent german", "fluent french", "c++", "golang", "annotation",
    "annotator", "labelling", "labeling", "rlhf", "ai rater", "search quality rater", "data collection",
    "personal training", "gym",
]
_STARY_RDZEN = [
    "ai", "a.i.", "artificial intelligence", "automation", "automate", "automations", "marketing", "martech",
    "operations", "ops", "content", "implementation", "consultant", "consulting", "crm", "no-code", "no code",
    "workflow", "growth", "lifecycle", "revops", "adoption", "transformation", "prompt", "llm", "gpt",
]
_STARA_MAPA_POZIOMOW = {
    "mid": "mid-level", "middle": "mid-level", "regular": "mid-level", "specialist": "mid-level",
    "expert": "senior", "c_level": "director", "c-level": "director",
}
_STARY_TRENER_RX = re.compile(
    r"trener|trenerka|szkoleniow|szkolen|wykładowc|wykladowc|\btrainer\b|\btraining\b|instructional|facilitator|"
    r"learning (and|&) development|\bl&d\b",
    re.I,
)
_STARE_WYKL_TYTUL = re.compile(
    r"\bsap\b|\berp\b|epicor|infor\s*m3|\binfor\b|dynamics\s*365|\bd365\b|oracle|workday|servicenow|\bifs\b|"
    r"\benova\b|\bplc\b|payroll|\brtr\b|\btax\b|excise|controlling|podatk|akcyz|cyber|\bsecurity\b|\biam\b|\bgrc\b|"
    r"\bpki\b|endpoint|\bsiem\b|\bsoc\b|infosec|privileged|atlassian|murex|as400|iseries|vmware|sinequa|"
    r"business\s+central|\bsas\b|webcon|salesforce\s+marketing\s+cloud",
    re.I,
)
_STARE_N8N_SZUKA = re.compile(
    r"\[hiring\]|\bhiring\b|looking for|need someone|seeking|willing to pay|needed|wanted|help wanted|building|expert needed|develop",
    re.I,
)
_STARE_N8N_OFERUJE = re.compile(r"\[for hire\]|for hire|available for|i build|i can build|offering my", re.I)


def _stary_powod_tytulu(tytul: str, profil: str) -> str | None:
    if not str(tytul or "").strip():
        return "pusty tytuł"
    ban, szum = _STARE_PROFILE[profil]
    if ban.search(tytul) and not _STARY_WYJATEK.search(tytul):
        return "ban"
    if szum is not None and szum.search(tytul):
        return "szum"
    return None


def _stary_powod_agregatora(tytul: str, posted, meta: dict, teraz_ms: int) -> str | None:
    tl = (tytul or "").lower()
    t = do_ms(posted)
    if t is not None and teraz_ms - t > 7 * 86400000:
        return "za stare"
    if any((re.search(r"\bengineer\b", tl, re.I) if b == "engineer" else b in tl) for b in _STARA_CZARNA) and not _STARY_WYJATEK.search(tl):
        return "czarna lista"
    if _STARE_WYKL_TYTUL.search(tl):
        return "WYKL_TYTUL"
    slowa = set(re.findall(r"[a-z0-9\-.]+", tl))
    if not (any((rc in tl) if re.search(r"[ \-.]", rc) else (rc in slowa) for rc in _STARY_RDZEN) or bool(_STARY_TRENER_RX.search(tl))):
        return "brak rdzenia"
    loc = (meta.get("location") or "").lower()
    if loc and "worldwide" not in loc and not any(g in loc for g in _STARE_GEO_OK):
        return "geo"
    sen = meta.get("seniority")
    poziomy = [_STARA_MAPA_POZIOMOW.get(str(s).lower(), str(s).lower()) for s in (sen if isinstance(sen, list) else [sen] if sen else [])]
    if poziomy and not any(p in _STARE_SEN_OK for p in poziomy):
        return "poziom"
    emp = ", ".join(map(str, meta.get("employment"))) if isinstance(meta.get("employment"), list) else str(meta.get("employment") or "")
    if any(x in emp.lower() for x in _STARE_EMP_REJECT):
        return "typ umowy"
    top = meta.get("salmax") or meta.get("salmin")
    if top:
        okres = (meta.get("salperiod") or "").lower()
        if ("month" in okres and not top >= 2500) or ("hour" in okres and not top * 160 >= 2500) or ("month" not in okres and "hour" not in okres and not top >= 30000):
            return "stawka"
    opis = meta.get("desc") or ""
    if any(b in (tytul + " " + opis).lower() for b in _STARE_BLOKERY):
        return "blokery"
    st = (tytul + " " + opis + " " + " ".join(meta.get("categories") or [])).lower()
    if sum(s in st for s in _STARE_SYGNALY) - 2 * sum(a in st for a in _STARE_ANTY) < 0:
        return "sygnały/anty"
    if _STARE_BAN_AGG.search(tytul) and not _STARY_WYJATEK.search(tytul):
        return "BAN (Filtruj nowe agg)"
    return None


def _stare_n8n_przechodzi(tytul: str) -> bool:
    if "about the jobs category" in tytul.lower() or _STARE_N8N_OFERUJE.search(tytul) or not _STARE_N8N_SZUKA.search(tytul):
        return False
    if _STARE_WYKL_TYTUL.search(tytul.lower()):
        return False
    return _stary_powod_tytulu("[ZLECENIE n8n] " + tytul, "n8n_zlecenia") is None


class TestParytetZrodelNaDomyslnych(unittest.TestCase):
    """Parytet dla wszystkich 13 źródeł na próbkach z tests/czujka/fixtures/ oraz po jednej ofercie na każdą regułę."""

    def test_parytet_wszystkich_13_zrodel_na_probkach_fixtures(self):
        ust = baza_konfig().portale
        filtry_map = {n: u["filtry"] for n, u in ust.items()}

        # 1. LinkedIn
        li_http = AtrapaHttp([
            (linkedin.BAZA_LISTING, lambda u, p, d: fx("li-listing.html") if p.get("start") == 0 else ""),
            (linkedin.BAZA_OFERTA, fx("li-oferta.html")),
        ])
        w_li = linkedin.zbierz(kontekst(ust["linkedin"], li_http, stan={}))
        self.assertEqual((w_li.pobrane, len(w_li.oferty), w_li.odrzucone), (10, 8, {"ban": 2}))

        # 2. Pracuj.pl
        pr_http = AtrapaHttp([(pracuj.API, lambda u, p, d: fxj("pracuj.json") if p["pn"] == 1 else {"groupedOffers": []})])
        w_pr = pracuj.zbierz(kontekst({**ust["pracuj"], "frazy": ["n8n"]}, pr_http))
        self.assertEqual((w_pr.pobrane, len(w_pr.oferty), w_pr.odrzucone), (3, 1, {"ban": 2}))

        # 3-12. Agregatory (10 źródeł)
        oczekiwane = {
            "himalayas": (6, 0, {"za stare": 5, "geo": 1}),
            "jobicy": (6, 0, {"brak rdzenia": 3, "geo": 1, "czarna lista": 2}),
            "remoteok": (13, 1, {"czarna lista": 4, "sygnały/anty": 1, "brak rdzenia": 6, "WYKL_TYTUL": 1}),
            "nofluffjobs": (8, 0, {"czarna lista": 7, "brak rdzenia": 1}),
            "justjoin": (6, 0, {"brak rdzenia": 2, "czarna lista": 3, "WYKL_TYTUL": 1}),
            "rocketjobs": (5, 2, {"poziom": 1, "czarna lista": 1, "WYKL_TYTUL": 1}),
            "weworkremotely": (6, 1, {"brak rdzenia": 4, "geo": 1}),
            "workingnomads": (8, 0, {"czarna lista": 3, "brak rdzenia": 4, "sygnały/anty": 1}),
            "n8n_zlecenia": (11, 8, {"ban": 3}),
            "euremotejobs": (2, 0, {"czarna lista": 2}),
        }
        zbiory = {
            "himalayas": himalayas.zbierz(kontekst({**ust["himalayas"], "frazy": ["automation"]}, AtrapaHttp([(himalayas.URL, fxj("himalayas.json"))]))),
            "jobicy": jobicy.zbierz(kontekst({**ust["jobicy"], "frazy": ["automation"]}, AtrapaHttp([(jobicy.URL, fxj("jobicy.json"))]))),
            "remoteok": remoteok.zbierz(kontekst(ust["remoteok"], AtrapaHttp([(remoteok.URL, fxj("remoteok.json"))]))),
            "nofluffjobs": nofluffjobs.zbierz(kontekst({**ust["nofluffjobs"], "max_stron": 1}, AtrapaHttp([("https://nofluffjobs.com", fxj("nofluffjobs.json"))]))),
            "justjoin": justjoin.zbierz(kontekst({**ust["justjoin"], "max_stron": 1, "okno_h": 24 * 365}, AtrapaHttp([("https://justjoin.it", fxj("justjoin-strona1.json"))]))),
            "rocketjobs": rocketjobs.zbierz(kontekst({**ust["rocketjobs"], "max_stron": 1, "okno_h": 24 * 365}, AtrapaHttp([("https://rocketjobs.pl", fxj("rocketjobs-strona1.json"))]))),
            "weworkremotely": weworkremotely.zbierz(kontekst({**ust["weworkremotely"], "okno_h": 24 * 30}, AtrapaHttp([("https://weworkremotely.com", fx("weworkremotely.xml"))]))),
            "workingnomads": workingnomads.zbierz(kontekst(ust["workingnomads"], AtrapaHttp([(workingnomads.URL, fxj("workingnomads.json"))]))),
            "n8n_zlecenia": n8n_zlecenia.zbierz(kontekst({**ust["n8n_zlecenia"], "okno_h": 24 * 30}, AtrapaHttp([(n8n_zlecenia.URL, fxj("n8n-zlecenia.json"))]))),
            "euremotejobs": euremotejobs.zbierz(kontekst({**ust["euremotejobs"], "frazy": ["automation"]}, AtrapaHttp([(euremotejobs.URL, fxj("euremotejobs.json"))]))),
        }
        for nazwa, w in zbiory.items():
            filtruj_agregatory([w], TERAZ_MS, filtry_map)
            with self.subTest(portal=nazwa):
                self.assertEqual((w.pobrane, len(w.oferty), w.odrzucone), oczekiwane[nazwa])

        # 13. Remote Rocketship (mapa + strona oferty)
        rr_http = AtrapaHttp([
            ("https://www.remoterocketship.com/sitemap", fx("rr-mapa.xml")),
            ("https://www.remoterocketship.com/company", fx("rr-oferta.html")),
        ])
        w_rr = remoterocketship.zbierz(kontekst({**ust["remoterocketship"], "okno_h": 24 * 365, "limit": 2, "odstep_s": 0}, rr_http))
        self.assertEqual(w_rr.pobrane, 2)
        self.assertEqual(len(w_rr.oferty), 1)  # druga jest duplikatem tytuł+firma, bo atrapa zwraca tę samą ofertę
        self.assertEqual(w_rr.odrzucone, {"duplikat tytuł+firma": 1})

    def test_parytet_po_jednej_ofercie_na_kazda_regule(self):
        def sprawdz_agg(tytul, posted="2026-11-06", **m):
            return powod_odrzucenia(tytul, posted, {**META, **m}, TERAZ_MS, filtry_portalu("himalayas"))

        # Zakazane w tytule i wyjątki (wszystkie źródła w trybie „Jak wspólne” używają wspólnych list)
        self.assertIsNone(powod_tytulu("Engineering Manager", filtry_portalu("linkedin")))
        self.assertIsNone(powod_tytulu("Engineering Manager", filtry_portalu("pracuj")))
        self.assertIsNone(powod_tytulu("Engineering Manager", filtry_portalu("himalayas")))
        self.assertEqual(powod_tytulu("Automation Engineer", filtry_portalu("himalayas")), "ban")
        self.assertEqual(powod_tytulu("[ZLECENIE n8n] Automation Engineer", filtry_portalu("n8n_zlecenia")), "ban")
        self.assertIsNone(powod_tytulu("Developer Relations Manager", filtry_portalu("linkedin")))
        self.assertIsNone(powod_tytulu("DevRel Lead", filtry_portalu("pracuj")))
        self.assertEqual(powod_tytulu("Programista AI", filtry_portalu("linkedin")), "ban")
        self.assertEqual(powod_tytulu("JavaScript Automation Manager", filtry_portalu("linkedin")), "ban")

        # Szum (na wspólnych domyślnych pusty, działa po ustawieniu w filtrach)
        self.assertEqual(powod_tytulu("Trener personalny", filtry_portalu("linkedin")), "ban")
        self.assertIsNone(powod_tytulu("Instruktor sportowy", filtry_portalu("pracuj")))
        self.assertEqual(powod_tytulu("Instruktor sportowy", filtry_portalu("pracuj", wlasne={"tytul_szum": ["*sportow*"]})), "szum")

        # Reguły wspólnego filtra agregatorów
        self.assertIsNone(sprawdz_agg("Marketing Automation Manager"))
        self.assertIsNone(sprawdz_agg("AI Manager (Hybrid)"))
        self.assertIsNone(sprawdz_agg("Trener AI (Hybrid)"))  # trener omija hybrydę i otwiera rdzeń
        self.assertEqual(sprawdz_agg("AI Manager", posted="2026-10-20"), "za stare")
        self.assertEqual(sprawdz_agg("Backend Developer"), "czarna lista")
        self.assertEqual(sprawdz_agg("Python Marketing Manager"), "czarna lista")
        self.assertEqual(sprawdz_agg("Personal Trainer"), "czarna lista")
        self.assertEqual(sprawdz_agg("SAP AI Consultant"), "WYKL_TYTUL")
        self.assertEqual(sprawdz_agg("Office Assistant"), "brak rdzenia")
        self.assertEqual(sprawdz_agg("AI Manager", location="Japan"), "geo")
        self.assertEqual(sprawdz_agg("AI Manager", seniority="entry"), "poziom")
        self.assertIsNone(sprawdz_agg("AI Manager", seniority=["mid", "c-level"]))
        self.assertEqual(sprawdz_agg("AI Manager", employment="Internship"), "typ umowy")
        self.assertEqual(sprawdz_agg("AI Manager", salmax=20000, salperiod="annual"), "stawka")
        self.assertEqual(sprawdz_agg("AI Manager", salmax=2000, salperiod="month"), "stawka")
        self.assertEqual(sprawdz_agg("AI Manager", salmax=10, salperiod="hour"), "stawka")
        self.assertEqual(sprawdz_agg("AI Manager", desc="active security clearance required"), "blokery")
        self.assertEqual(sprawdz_agg("AI Manager", desc="pytorch tensorflow deep learning"), "sygnały/anty")

        # Firmy blokowane: na domyślnych puste we wszystkich 13 źródłach; ustawione wspólne działają wszędzie
        for portal in DOMYSLNE:
            self.assertEqual(filtry_portalu(portal)["firmy_blokowane"], [], portal)
        firmy_wsp = firmy_z_listy(filtry_portalu("linkedin", wspolne={"firmy_blokowane": ["mglarnik", "zefiryn"]})["firmy_blokowane"])
        self.assertIsNotNone(firma_zablokowana("Mglarnik / Zefiryn", firmy_wsp))
        self.assertIsNone(firma_zablokowana("Supermglarnik Studio", firmy_wsp))

        # Zlecenia n8n: szuka / oferuje / about / wykluczone_systemy (wspólne odrzucają engineer, własne mogą go przepuszczać)
        dane_n8n = {
            "topic_list": {
                "topics": [
                    {"id": 1, "slug": "a", "created_at": "2026-12-01T08:00:00Z", "title": "About the Jobs category"},
                    {"id": 2, "slug": "b", "created_at": "2026-12-01T08:00:00Z", "title": "[For Hire] Looking for n8n work"},
                    {"id": 3, "slug": "c", "created_at": "2026-12-01T08:00:00Z", "title": "General question about n8n"},
                    {"id": 4, "slug": "d", "created_at": "2026-12-01T08:00:00Z", "title": "[HIRING] SAP ERP n8n specialist"},
                    {"id": 5, "slug": "e", "created_at": "2026-12-01T08:00:00Z", "title": "[HIRING] Automation Specialist for n8n"},
                ]
            }
        }
        ust_n8n = baza_konfig().portale["n8n_zlecenia"]
        w = n8n_zlecenia.zbierz(kontekst({**ust_n8n, "okno_h": 24}, AtrapaHttp([(n8n_zlecenia.URL, dane_n8n)]), teraz=TERAZ_GRUDZIEN))
        filtruj_agregatory([w], int(TERAZ_GRUDZIEN.timestamp() * 1000), {"n8n_zlecenia": ust_n8n["filtry"]})
        self.assertEqual([o["job_id"] for o in w.oferty], ["n8njobs_5"])

    def test_roznicowy_stary_vs_nowy_agregatory_przypadki_brzegowe(self):
        """Porównuje wynik starego kodu i nowych ustawień domyślnych na przypadkach podciągów, podziału rdzenia i sygnałów."""
        przypadki = [
            # Przypadki z przeglądu eafb135: fragmenty słów w CZARNA, podział tytułu w RDZEN, SYGNALY/ANTY
            ("JavaScript Marketing Specialist", "2026-11-06", {}),
            ("Social.network Marketing", "2026-11-06", {}),
            ("Marketing-Automation Manager", "2026-11-06", {}),
            ("Head of Automation.", "2026-11-06", {}),
            ("AI Manager", "2026-11-06", {"desc": "reactive reaction"}),
            ("AI Manager", "2026-11-06", {"desc": "ChatGPT and CRMs with React"}),
            # Dodatkowe granice słów i podciągów w każdej regule agregatorów
            ("AI Bioengineer", "2026-11-06", {}),
            ("AI Engineering Manager", "2026-11-06", {}),
            ("SQA Automation Manager", "2026-11-06", {}),
            ("WebDeveloper AI", "2026-11-06", {}),
            ("Python AI Manager", "2026-11-06", {}),
            ("AI Manager (SuperHybrid)", "2026-11-06", {}),
            ("SuperTrener AI (Hybrid)", "2026-11-06", {}),
            ("SuperCyber AI Manager", "2026-11-06", {}),
            ("Super-No-Code Manager", "2026-11-06", {}),
            ("My A.I. Manager", "2026-11-06", {}),
            ("MyDeveloper Relations Manager", "2026-11-06", {}),
            ("MyDevRel Lead", "2026-11-06", {}),
            ("AI Manager", "2026-11-06", {"location": "PanEuropean"}),
            ("AI Manager", "2026-11-06", {"location": "RemoteGermany"}),
            ("AI Manager", "2026-11-06", {"employment": "Interns"}),
            ("AI Manager", "2026-11-06", {"desc": "automation n8n polygraphs required"}),
            ("AI Manager", "2026-11-06", {"desc": "AI agents and subagents with PhDs"}),
            ("AI Manager", "2026-11-06", {"desc": "LLMs and chatbots for software engineers"}),
            ("AI/Ops Lead", "2026-11-06", {}),
            ("AI, Growth Manager", "2026-11-06", {}),
        ]
        for portal in ("himalayas", "remoteok", "jobicy", "nofluffjobs", "justjoin", "rocketjobs", "weworkremotely", "workingnomads", "euremotejobs", "remoterocketship"):
            f = filtry_portalu(portal)
            for tytul, posted, m_extra in przypadki:
                m = {**META, **m_extra}
                stary = _stary_powod_agregatora(tytul, posted, m, TERAZ_MS)
                nowy = powod_odrzucenia(tytul, posted, m, TERAZ_MS, f)
                with self.subTest(portal=portal, tytul=tytul, m=m_extra):
                    self.assertEqual(nowy is None, stary is None, f"stary={stary!r} nowy={nowy!r}")
                    if stary != "BAN (Filtruj nowe agg)":
                        self.assertEqual(nowy, stary)

    def test_roznicowy_stary_vs_nowy_linkedin_pracuj_i_n8n(self):
        """W trybie „Jak wspólne” LinkedIn, Pracuj.pl i n8n_zlecenia stosują dokładnie wspólne filtry jak agregatory."""
        wsp = filtry_portalu()
        for portal in ("linkedin", "pracuj", "n8n_zlecenia"):
            self.assertEqual(filtry_portalu(portal), wsp, portal)
        # Własne ustawienie źródła nadpisuje wspólne wyłącznie dla tego źródła
        wlasne_li = filtry_portalu("linkedin", wlasne={"tytul_zakazane": ["*engineer*"], "tytul_szum": ["*personaln*"]})
        self.assertEqual(powod_tytulu("Engineering Manager", wlasne_li), "ban")
        self.assertEqual(powod_tytulu("Trener interpersonalny", wlasne_li), "szum")
        self.assertIsNone(powod_tytulu("Engineering Manager", wsp))
        self.assertIsNone(powod_tytulu("Trener interpersonalny", wsp))

    def test_roznicowy_wszystkie_fixtures_agregatorow_stary_vs_nowy(self):
        """Na każdej ofercie z fixtures agregatorów stary i nowy kod zwracają dokładnie tę samą decyzję przechodzi/odpada."""
        ust = baza_konfig().portale
        zbiory = {
            "himalayas": himalayas.zbierz(kontekst({**ust["himalayas"], "frazy": ["automation"]}, AtrapaHttp([(himalayas.URL, fxj("himalayas.json"))]))),
            "jobicy": jobicy.zbierz(kontekst({**ust["jobicy"], "frazy": ["automation"]}, AtrapaHttp([(jobicy.URL, fxj("jobicy.json"))]))),
            "remoteok": remoteok.zbierz(kontekst(ust["remoteok"], AtrapaHttp([(remoteok.URL, fxj("remoteok.json"))]))),
            "nofluffjobs": nofluffjobs.zbierz(kontekst({**ust["nofluffjobs"], "max_stron": 1}, AtrapaHttp([("https://nofluffjobs.com", fxj("nofluffjobs.json"))]))),
            "justjoin": justjoin.zbierz(kontekst({**ust["justjoin"], "max_stron": 1, "okno_h": 24 * 365}, AtrapaHttp([("https://justjoin.it", fxj("justjoin-strona1.json"))]))),
            "rocketjobs": rocketjobs.zbierz(kontekst({**ust["rocketjobs"], "max_stron": 1, "okno_h": 24 * 365}, AtrapaHttp([("https://rocketjobs.pl", fxj("rocketjobs-strona1.json"))]))),
            "weworkremotely": weworkremotely.zbierz(kontekst({**ust["weworkremotely"], "okno_h": 24 * 30}, AtrapaHttp([("https://weworkremotely.com", fx("weworkremotely.xml"))]))),
            "workingnomads": workingnomads.zbierz(kontekst(ust["workingnomads"], AtrapaHttp([(workingnomads.URL, fxj("workingnomads.json"))]))),
            "euremotejobs": euremotejobs.zbierz(kontekst({**ust["euremotejobs"], "frazy": ["automation"]}, AtrapaHttp([(euremotejobs.URL, fxj("euremotejobs.json"))]))),
        }
        for portal, w in zbiory.items():
            f = ust[portal]["filtry"]
            for o in w.oferty:
                stary = _stary_powod_agregatora(o["tytul"], o["posted"], o["meta"], TERAZ_MS)
                nowy = powod_odrzucenia(o["tytul"], o["posted"], o["meta"], TERAZ_MS, f)
                with self.subTest(portal=portal, tytul=o["tytul"]):
                    self.assertEqual(nowy is None, stary is None, f"stary={stary!r} nowy={nowy!r}")
                    if stary != "BAN (Filtruj nowe agg)":
                        self.assertEqual(nowy, stary)


class TestIzolacjaZrodelIDziedziczenie(unittest.TestCase):
    """Zmiana filtra w jednym źródle wpływa wyłącznie na to źródło; źródło bez własnych dziedziczy wspólne."""

    def test_zmiana_zakazanych_w_jednym_agregatorze_nie_zmienia_innego(self):
        kon = baza_konfig({
            "portale": {
                "jobicy": {"filtry": {"tytul_zakazane": ["java"]}},
            }
        })
        fm = {n: u["filtry"] for n, u in kon.portale.items()}

        def zrob(portal):
            o = oferta(portal, tytul="AI Automation Engineer", firma=f"Acme-{portal}", job_id=f"{portal}_1", posted="2026-11-06", lokalizacja="Worldwide")
            o["meta"] = dict(META)
            return Wynik(portal, oferty=[o])

        w_jobicy, w_himalayas = zrob("jobicy"), zrob("himalayas")
        filtruj_agregatory([w_jobicy, w_himalayas], TERAZ_MS, fm)
        self.assertEqual(len(w_jobicy.oferty), 1)
        self.assertEqual(w_himalayas.oferty, [])
        self.assertEqual(w_himalayas.odrzucone, {"czarna lista": 1})

    def test_zmiana_progu_stawki_w_jednym_zrodle_nie_zmienia_innych(self):
        kon = baza_konfig({
            "portale": {
                "himalayas": {"filtry": {"min_roczne": 100000}},
            }
        })
        meta_50k = {**META, "salmax": 50000, "salperiod": "annual"}
        self.assertEqual(powod_odrzucenia("AI Manager", "2026-11-06", meta_50k, TERAZ_MS, kon.portale["himalayas"]["filtry"]), "stawka")
        self.assertIsNone(powod_odrzucenia("AI Manager", "2026-11-06", meta_50k, TERAZ_MS, kon.portale["jobicy"]["filtry"]))

    def test_zmiana_szumu_na_pracuj_nie_zmienia_linkedina(self):
        kon = baza_konfig({
            "filtry": {"tytul_zakazane": [], "tytul_szum": ["*personaln*"]},
            "portale": {
                "pracuj": {"filtry": {"tytul_szum": []}},
            },
        })
        self.assertIsNone(powod_tytulu("Trener personalny", kon.portale["pracuj"]["filtry"]))
        self.assertEqual(powod_tytulu("Trener personalny", kon.portale["linkedin"]["filtry"]), "szum")

    def test_zmiana_firm_blokowanych_na_jednym_zrodle_nie_zmienia_innych(self):
        kon = baza_konfig({
            "portale": {
                "pracuj": {"filtry": {"firmy_blokowane": ["acme"]}},
            }
        })
        d = fxj("pracuj.json")
        # Trzecia oferta w pracuj.json to „Senior Rekruter IT” — podmieniamy jej firmę na Acme
        for g in d["groupedOffers"]:
            if g.get("jobTitle") == "Senior Rekruter IT":
                g["companyName"] = "Acme Sp. z o.o."
        http_pr = AtrapaHttp([(pracuj.API, lambda u, p, dd: d if p["pn"] == 1 else {"groupedOffers": []})])
        w_pr = pracuj.zbierz(kontekst({**kon.portale["pracuj"], "frazy": ["n8n"]}, http_pr))
        self.assertEqual(w_pr.oferty, [])
        self.assertIn("firma zablokowana: acme", w_pr.odrzucone)

        # Na Himalayas firma Acme dalej przechodzi
        o_h = oferta("himalayas", tytul="AI Automation Manager", firma="Acme Sp. z o.o.", job_id="h_1", posted="2026-11-06", lokalizacja="Worldwide")
        o_h["meta"] = dict(META)
        w_h = Wynik("himalayas", oferty=[o_h])
        filtruj_agregatory([w_h], TERAZ_MS, {n: u["filtry"] for n, u in kon.portale.items()})
        self.assertEqual(len(w_h.oferty), 1)

    def test_zmiana_szuka_w_n8n_zlecenia_dziala_z_ustawien(self):
        kon = baza_konfig({
            "portale": {
                "n8n_zlecenia": {"filtry": {"zlecenia_szuka": ["potrzebuje"]}},
            }
        })
        dane = {
            "topic_list": {
                "topics": [
                    {"id": 1, "slug": "a", "created_at": "2026-12-01T08:00:00Z", "title": "[HIRING] n8n workflow"},
                    {"id": 2, "slug": "b", "created_at": "2026-12-01T08:00:00Z", "title": "Potrzebuje speca od n8n"},
                ]
            }
        }
        w = n8n_zlecenia.zbierz(kontekst({**kon.portale["n8n_zlecenia"], "okno_h": 24}, AtrapaHttp([(n8n_zlecenia.URL, dane)]), teraz=TERAZ_GRUDZIEN))
        self.assertEqual([o["job_id"] for o in w.oferty], ["n8njobs_2"])

    def test_zmiana_wspolnych_dziedziczy_sie_do_zrodel_bez_wlasnych(self):
        kon = baza_konfig({
            "filtry": {"max_wiek_dni": 30, "firmy_blokowane": ["zla_firma"]},
            "portale": {"jobicy": {"filtry": {"max_wiek_dni": 2}}},
        })
        self.assertEqual(kon.portale["himalayas"]["filtry"]["max_wiek_dni"], 30)
        self.assertEqual(kon.portale["remoteok"]["filtry"]["max_wiek_dni"], 30)
        self.assertEqual(kon.portale["jobicy"]["filtry"]["max_wiek_dni"], 2)
        for nazwa in DOMYSLNE:
            self.assertEqual(kon.portale[nazwa]["filtry"]["firmy_blokowane"], ["zla_firma"], nazwa)

    def test_bledne_filtry_w_konfiguracji_daja_blad(self):
        with self.assertRaises(BladKonfiguracji):
            baza_konfig({"filtry": {"nieznany_klucz": []}})
        with self.assertRaises(BladKonfiguracji):
            baza_konfig({"filtry": {"min_roczne": -1}})
        with self.assertRaises(BladKonfiguracji):
            baza_konfig({"portale": {"jobicy": {"filtry": {"tytul_zakazane": "nie lista"}}}})

    def test_jak_wspolne_przy_pustych_listach_wspolnych_linkedin_nie_pomija_dawnej_listy(self):
        """P10: przy pustych listach wspólnych i trybie „Jak wspólne” LinkedIn nie stosuje dawnych ukrytych list."""
        kon = baza_konfig({
            "filtry": {
                "tytul_zakazane": [],
                "tytul_wyjatki": [],
                "tytul_szum": [],
                "wykluczone_systemy": [],
                "firmy_blokowane": [],
            }
        })
        f_li = kon.portale["linkedin"]["filtry"]
        self.assertEqual(f_li["tytul_szum"], [])
        self.assertEqual(f_li["firmy_blokowane"], [])
        self.assertIsNone(powod_tytulu("Trener personalny Zdrofit", f_li))
        self.assertIsNone(powod_tytulu("AI Data Rater RLHF", f_li))
        self.assertIsNone(powod_tytulu("Engineering Manager", f_li))
        self.assertIsNone(firma_zablokowana("Mglarnik / Zefiryn", firmy_z_listy(f_li["firmy_blokowane"])))

    def test_firma_z_listy_wspolnej_pomijana_w_kazdym_z_13_zrodel(self):
        """D-2026-12-02-02: firma z listy wspólnej jest pomijana we wszystkich 13 źródłach."""
        kon = baza_konfig({
            "filtry": {"firmy_blokowane": ["ZlaFirma"]},
            "portale": {nazwa: {"filtry": {"firmy_blokowane": ["InnaFirma"]}} for nazwa in DOMYSLNE},
        })
        self.assertEqual(len(DOMYSLNE), 13)
        for nazwa in DOMYSLNE:
            self.assertEqual(kon.portale[nazwa]["filtry"]["firmy_blokowane"], ["ZlaFirma", "InnaFirma"], nazwa)

        # 1. LinkedIn
        li_html = (
            '<li><div class="base-card" data-entity-urn="urn:li:jobPosting:9991">'
            '<a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/9991"></a>'
            '<h3 class="base-search-card__title">AI Automation Manager</h3>'
            '<h4 class="base-search-card__subtitle">ZlaFirma Sp. z o.o.</h4>'
            '<span class="job-search-card__location">Poland</span>'
            '<time datetime="2026-11-06"></time></div></li>'
        )
        w_li = linkedin.zbierz(kontekst(kon.portale["linkedin"], AtrapaHttp([(linkedin.BAZA_LISTING, lambda u, p, d: li_html if p.get("start") == 0 else "")]), stan={}))
        self.assertEqual(w_li.oferty, [])
        self.assertIn("firma zablokowana: ZlaFirma", w_li.odrzucone)

        # 2. Pracuj.pl
        pr_dane = {
            "groupedOffers": [{
                "jobTitle": "AI Automation Manager",
                "companyName": "ZlaFirma Sp. z o.o.",
                "lastPublicated": "2026-11-06T10:00:00Z",
                "jobDescription": "Opis",
                "salaryDisplayText": "",
                "workModes": ["praca zdalna"],
                "offers": [{"partitionId": "1", "offerAbsoluteUri": "https://www.pracuj.pl/praca/1", "displayWorkplace": "Zdalna"}],
            }]
        }
        w_pr = pracuj.zbierz(kontekst({**kon.portale["pracuj"], "frazy": ["AI"]}, AtrapaHttp([(pracuj.API, lambda u, p, d: pr_dane if p["pn"] == 1 else {"groupedOffers": []})])))
        self.assertEqual(w_pr.oferty, [])
        self.assertIn("firma zablokowana: ZlaFirma", w_pr.odrzucone)

        # 3. Remote Rocketship
        rr_html = fx("rr-oferta.html").replace("Acme", "ZlaFirma").replace("Storm Ideas", "ZlaFirma")
        rr_mapa = fx("rr-mapa.xml")
        # Upewniamy się, że strona ma firmę ZlaFirma w JSON-LD
        rr_html_zla = re.sub(r'"hiringOrganization"\s*:\s*\{[^}]*"name"\s*:\s*"[^"]*"', '"hiringOrganization":{"@type":"Organization","name":"ZlaFirma"', rr_html)
        rr_http = AtrapaHttp([
            ("https://www.remoterocketship.com/sitemap", rr_mapa),
            ("https://www.remoterocketship.com/company", rr_html_zla),
        ])
        w_rr = remoterocketship.zbierz(kontekst({**kon.portale["remoterocketship"], "okno_h": 24 * 365, "limit": 1, "odstep_s": 0}, rr_http))
        self.assertEqual(w_rr.oferty, [])
        self.assertIn("firma zablokowana: ZlaFirma", w_rr.odrzucone)

        # 4-13. Wszystkie 10 agregatorów (w tym n8n_zlecenia bez meta)
        fm = {n: u["filtry"] for n, u in kon.portale.items()}
        agregatory = [n for n in DOMYSLNE if n not in ("linkedin", "pracuj", "remoterocketship")]
        self.assertEqual(len(agregatory), 10)
        for portal in agregatory:
            o = oferta(portal, tytul="AI Automation Manager", firma="ZlaFirma Corp", job_id=f"{portal}_zla", posted="2026-11-06", lokalizacja="Worldwide")
            if portal != "n8n_zlecenia":
                o["meta"] = dict(META)
            w = Wynik(portal, oferty=[o])
            filtruj_agregatory([w], TERAZ_MS, fm)
            with self.subTest(portal=portal):
                self.assertEqual(w.oferty, [])
                self.assertIn("firma zablokowana: ZlaFirma", w.odrzucone)


if __name__ == "__main__":
    unittest.main()
