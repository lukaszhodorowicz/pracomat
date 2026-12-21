"""Atrapy dla testów potoku fazy 2: brama modelu (błąd = wyjątek BladModelu), narzędzia, magazyn, fabryka potoku."""

import json
import subprocess
import tempfile
from pathlib import Path

import pomoc
from automat import stan as st
from automat.potok import Potok, blokada

def dopasowanie(procent=72, pozycje=None, stan="ok", **pola) -> str:
    """JSON kolumny „Dopasowanie wymogów”; `pozycje` to (typ, wymóg, koszyk, znak) w kolejności oferty."""
    pozycje = pozycje or [
        ("kluczowy", "automatyzacje", "Automatyzacje", "✅"),
        ("kluczowy", "niemiecki C1", "Języki", "❌"),
        ("mile_widziany", "SQL", "Analityka", "⚠️"),
    ]
    znaki = [z for *_, z in pozycje]
    return json.dumps({
        "stan": stan, "procent": procent,
        "liczby": {n: znaki.count(z) for n, z in zip(("mocne", "czesciowe", "braki", "nie_dotyczy"), "✅ ⚠️ ❌ ➖".split())},
        "pozycje": [{"nr": i, "typ": t, "wymog": w, "koszyk": k, "znak": z} for i, (t, w, k, z) in enumerate(pozycje, 1)],
        **pola,
    }, ensure_ascii=False)


UZYCIE = {"we": 100, "we_cache_odczyt": 0, "we_cache_zapis": 0, "wy": 50, "usd": 0.25}
WIERSZ = {
    "tab": 625,
    "id": 7,
    "status": "",
    "firma": "Alfa Studio",
    "tytul": "Marketing Automation Specialist",
    "url": "https://oferty.example.test/7",
    "job_id": "j7",
    "kanal": "Ashby",
    "kanal_url": "https://jobs.ashbyhq.com/alfa/11111111-2222-3333-4444-555555555555",
    "lokalizacja": "Remote",
    "salary": "",
    "posted": "2026-11-03",
    "pobrano": "",
    "triaz": "KANDYDAT",
    "ocena": "90%",
    "dopasowanie": dopasowanie(),
    "powod_odsiewu": "",
    "research_szkic": "",
    "work_mode": "",
    "opis": "We are a fully remote company. "
    + "You will build marketing automation flows. " * 20,
}
POLA = [
    {"id": "1", "etykieta": "Name", "typ": "tekst", "wymagane": True, "opcje": []},
    {"id": "2", "etykieta": "Email", "typ": "tekst", "wymagane": True, "opcje": []},
    {"id": "3", "etykieta": "Resume", "typ": "plik", "wymagane": True, "opcje": []},
    {
        "id": "4",
        "etykieta": "Why do you want to join?",
        "typ": "tekst",
        "wymagane": True,
        "opcje": [],
    },
]
KANDYDAT = {"imie": "Anna", "nazwisko": "Przykładowa", "email": "anna@example.test"}


class BladModelu(RuntimeError):
    """Jak `vps/model.BladModelu`."""


class AtrapaBramy:
    """Odpowiedzi po nazwie kroku: tekst albo funkcja (krok, wywolanie) → tekst; wyjątek w liście = błąd."""

    BladModelu = BladModelu

    def __init__(self, odpowiedzi=None):
        self.odp = {**domyslne(), **(odpowiedzi or {})}
        self.wywolania = []

    def _odpowiedz(self, krok, **kw):
        self.wywolania.append(krok)
        pasujace = [k for k in self.odp if krok == k or krok.startswith(k + "-")]
        klucz = max(pasujace, key=len) if pasujace else None
        if klucz is None:
            raise AssertionError(f"atrapa nie zna kroku {krok}")
        o = self.odp[klucz]
        o = o(krok, kw) if callable(o) else o
        if isinstance(o, Exception):
            o.uzycie = dict(UZYCIE)
            raise o
        return o, dict(UZYCIE)

    def zapytaj(self, krok, system, tresc, model, timeout, prob=2, system_staly=""):
        return self._odpowiedz(
            krok, system=system, tresc=tresc, timeout=timeout, system_staly=system_staly
        )

    def agent(self, krok, zadanie, narzedzia, model, katalog, timeout, dozwolone=None, env=None):
        return self._odpowiedz(
            krok,
            zadanie=zadanie,
            narzedzia=narzedzia,
            dozwolone=dozwolone,
            env=dict(env or {}),
            katalog=Path(katalog),
            timeout=timeout,
        )


def _research(krok, kw):
    (kw["katalog"] / "research-firmy.md").write_text(
        "# Research\n\n- fakt\n"
    )
    return 'Gotowe.\n{"blokada": null}'


def domyslne() -> dict:
    cv = {
        "cv_html": "<h1>Anna</h1><p>CV</p>",
        "cv_md": "# Anna\n\nCV",
        "uzasadnienie_zmian": "zmiany",
    }
    return {
        "oferta": json.dumps(
            {
                "oferta_md": "**Job Title:** Marketing Automation Specialist\n\n## Kanał aplikacji\n"
            }
        ),
        "ocena": json.dumps(
            {
                "dowody": {"2": "Ogłoszenie wymaga niemieckiego, a w bazie go nie masz", "3": "Masz tylko podstawy SQL"},
                "luki": [],
            }
        ),
        "research": _research,
        "cv": json.dumps(cv),
        "list": json.dumps(
            {"list_md": "List\n\n## Wersja krótka (do wklejenia)\n\nKrótko."}
        ),
        "odpowiedzi": json.dumps({"odpowiedzi_md": "## Why\n\nBo tak.", "braki": []}),
        "filtr": "Wszystko w porządku.\nWERDYKT: OK BEZ ZMIAN",
        "poprawka": json.dumps({"poprawiono": ["zmiana"], "odrzucono": []}),
        "skrocenie": json.dumps({**cv, "poprawiono": ["krócej"], "odrzucono": []}),
        "kanal-strona": json.dumps({"firma": "Alfa Studio", "tytul": "Marketing Automation Specialist", "cytat": "x"}),
        "jak-aplikowac": json.dumps(
            {"jak_aplikowac_md": "# Jak aplikować\n\nREKOMENDACJA KANAŁU: Ashby"}
        ),
    }


class AtrapaNarzedzi:
    """Narzędzia potoku bez sieci i bez skryptów; `repo` wskazuje prawdziwe repozytorium (pliki skilli)."""

    def __init__(self, **kw):
        self.repo = pomoc.KORZEN
        self.ustaw = {
            "tryb": ("ZDALNA", "fully remote"),
            "zywotnosc": {"werdykt": "ZYWA"},
            "zwiad_api": {
                "system": "ashby",
                "zrodlo": "api",
                "adres": WIERSZ["kanal_url"],
                "na_liscie": True,
                "tytul": WIERSZ["tytul"],
                "firma": "",
                "lokalizacje": ["Remote"],
                "tryb": "Remote",
                "pola": [dict(p) for p in POLA], "tablica": "alfa-studio",
                "pelny": True,
                "pole_pliku_cv": True,
                "pole_listu": False,
                "werdykt_kanalu": "CV+LIST",
            },
            "zwiad_kanalu": {},
            "sprawdz_link_kanalu": None,
            "dociagnij": (None, "brak"),
            "czytaj_strone": {
                "status": "ok",
                "title": WIERSZ["firma"],
                "markdown": f"{WIERSZ['firma']} — {WIERSZ['tytul']}",
                "error": None,
            },
            "zrzut_strony": None,
        }
        self.ustaw.update(kw)

    def tryb(self, rekord):
        return self.ustaw["tryb"]

    def zywotnosc(self, url):
        return dict(self.ustaw["zywotnosc"])

    def zwiad_kanalu(self, firma, tytul, url):
        return self.ustaw["zwiad_kanalu"]

    def sprawdz_link_kanalu(self, url, firma, tytul):
        from automat.dopasowanie_kanalu import konkretna_sciezka, ta_sama_firma, tytul_pasuje

        wynik = self.ustaw["sprawdz_link_kanalu"]
        if wynik is not None:
            return wynik(url, firma, tytul) if callable(wynik) else wynik
        if not konkretna_sciezka(url):
            return {}
        api = self.zwiad_api(url)
        if api and api.get("na_liscie") is False:
            return {"adres": url, "powod": "brak ogłoszenia w API", "zwiad_api": api}
        # Domyślnie strona i odpowiedź API atrapy opisują tę samą ofertę.
        strona = self.ustaw.get("ogloszenie_html", api if api is not None else WIERSZ)
        rola = strona.get("tytul", "")
        pracodawca = strona.get("firma") or strona.get("tablica", "")
        w = {"adres": url, "tytul": rola, "firma": pracodawca, "zwiad_api": api}
        if not rola:
            return {**w, "powod": "brak tytułu na stronie"}
        if not tytul_pasuje(tytul, rola, firma):
            return {**w, "powod": f"na stronie: {rola}, w wierszu: {tytul}"}
        if not pracodawca:
            return {**w, "rodzaj_niezgodnosci": "kanał: firma niepotwierdzona na stronie docelowej",
                    "powod": url}
        if not ta_sama_firma(firma, pracodawca):
            return {**w, "rodzaj_niezgodnosci": "kanał prowadzi do innej firmy",
                    "powod": f"na stronie: {pracodawca}, w wierszu: {firma}"}
        return {**w, "kanal_url": url}

    def dociagnij(self, wiersz):
        return self.ustaw["dociagnij"]

    def zwiad_api(self, url):
        z = self.ustaw["zwiad_api"]
        return json.loads(json.dumps(z)) if z else None

    def czytaj_strone(self, url):
        s = self.ustaw["czytaj_strone"]
        return s(url) if callable(s) else dict(s)

    def zrzut_strony(self, url):
        z = self.ustaw["zrzut_strony"]
        return z(url) if callable(z) else z

    def baza(self):
        return "BAZA FAKTÓW (atrapa)"


class AtrapaMagazynu:
    def __init__(self, wiersz=None):
        self.w = {**WIERSZ, **(wiersz or {})}
        self.zapisy = []

    def wiersz(self, tab, wiersz):
        return dict(self.w)

    def ustaw_status(self, tab, wiersz, status, zrodlo):
        self.zapisy.append((tab, wiersz, status, zrodlo))


def pdf_atrapa(repo, skrypt, *argumenty, limit_s=300):
    """Zamiast zrob-pdf.py / list-md2html.py / zrob-raport.py: tworzy plik wyjściowy."""
    a = [str(x) for x in argumenty]
    cel = Path(a[a.index("-o") + 1]) if "-o" in a else Path(a[0]) / "raport.html"
    cel.write_text("plik")
    return subprocess.CompletedProcess([], 0, "", "")


def blokada_biegu(kon):
    """Trzyma blokadę startową potoku podczas testów z aktywnym strażnikiem."""
    uchwyt = blokada(kon["sciezki.stan_db"])
    assert uchwyt is not None, "test nie przejął blokady potoku"
    return uchwyt


def zbuduj(
    poziom=2,
    potok=None,
    narzedzia=None,
    brama=None,
    magazyn=None,
    kandydat=True,
    zegar=None,
    test=None,
    katalog=None,
):
    """(Potok, stan, katalog wyników) z ofertą 625/7 w stanie WYBRANA."""
    if katalog is not None:
        wyniki = Path(katalog)
    elif test is not None:
        t = tempfile.TemporaryDirectory()
        test.addCleanup(t.cleanup)
        wyniki = Path(t.name)
    else:
        raise ValueError("podaj test (unittest.TestCase) albo katalog, żeby posprzątać po teście")
    kon = pomoc.kon(poziom)
    kon.dane["sciezki"]["wyniki"] = str(wyniki)
    kon.dane["potok"].update(
        {"min_wolna_pamiec_mb": 1, "max_obciazenie": 10_000, **(potok or {})}
    )
    if kandydat:
        plik = wyniki / "kandydat.toml"
        plik.write_text("\n".join(f'{k} = "{v}"' for k, v in KANDYDAT.items()))
        kon.dane["sciezki"]["kandydat"] = str(plik)
    stan = st.Stan(":memory:", poziom)
    stan.przejdz(
        625,
        7,
        st.WYBRANA,
        "test",
        "napisz CV",
        {"firma": WIERSZ["firma"], "tytul": WIERSZ["tytul"]},
    )
    p = Potok(
        kon,
        magazyn or AtrapaMagazynu(),
        stan,
        brama or AtrapaBramy(),
        narzedzia or AtrapaNarzedzi(),
        dzis=pomoc.DZIS,
        log=lambda m: None,
        **({"zegar": zegar} if zegar else {}),
    )
    return p, stan, wyniki
