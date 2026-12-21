"""Wspólne narzędzia testów pakietu odsiew/: konfiguracja w katalogu tymczasowym, magazyn SQLite z wierszami, atrapa modelu."""

import contextlib
import copy
import json
import sys
import tempfile
import types
from pathlib import Path

import pomoc  # noqa: F401 — dokłada korzeń repozytorium do sys.path

from automat.magazyn_sqlite import MagazynSqlite
from odsiew import ustawienia as ust
from odsiew import wiersze as pula

OPIS_ZDALNY = (
    "We are a fully remote company hiring in Poland. This role is fully remote. "
    + "You will run marketing automation flows. " * 15
)
OPIS_BIURO = "Praca w pełni zdalna: nie. " + "Zespół marketingu w Krakowie. " * 20


# Atrapa skryptu bin/zwiad-kanal-bez-ai.py: sam niczego nie znajduje, a strona od atrapy modelu potwierdza stanowisko
# i firmę (jak prawdziwy `sprawdz_link` na właściwej stronie). Bez skryptu adres od modelu to „nie znaleziono”.
ATRAPA_WARSTW = types.SimpleNamespace(
    zwiad=lambda *a, **kw: {},
    sprawdz_link=lambda url, firma, tytul, domeny=(): {"kanal_url": url, "adres": url, "rola_zgodna": True,
                                                       "tytul": tytul, "firma": firma},
    pobierz=lambda url, timeout=None: (404, "", url),
)


@contextlib.contextmanager
def osobna_pula():
    """Wyzeruj i przywróć stan modułu `odsiew.wiersze` po teście uruchamiającym odsiew w tym samym procesie."""
    stary_mag = pula.MAG
    stare = (
        pula.NA_SUCHO,
        copy.deepcopy(pula.TYLKO_ID),
        pula.SCISLE_ID,
        (pula.ZAREZERWOWANE_DLA_PYTAN, set(pula.ZAREZERWOWANE_DLA_PYTAN)),
        (pula.PLANOWANE, copy.deepcopy(pula.PLANOWANE)),
        (pula.WYCZYSZCZONE, copy.deepcopy(pula.WYCZYSZCZONE)),
    )
    pula.MAG = None
    pula.NA_SUCHO = False
    pula.TYLKO_ID = None
    pula.SCISLE_ID = False
    pula.ZAREZERWOWANE_DLA_PYTAN = set()
    pula.PLANOWANE = []
    pula.WYCZYSZCZONE = {}
    try:
        yield
    finally:
        if pula.MAG is not None and pula.MAG is not stary_mag:
            zamknij = getattr(pula.MAG, "zamknij", None)
            if callable(zamknij):
                zamknij()
        pula.MAG = stary_mag
        pula.NA_SUCHO, pula.TYLKO_ID, pula.SCISLE_ID = stare[0], stare[1], stare[2]
        zbior_ref, zbior_wart = stare[3]
        zbior_ref.clear()
        zbior_ref.update(zbior_wart)
        pula.ZAREZERWOWANE_DLA_PYTAN = zbior_ref
        lista_ref, lista_wart = stare[4]
        lista_ref[:] = lista_wart
        pula.PLANOWANE = lista_ref
        slownik_ref, slownik_wart = stare[5]
        slownik_ref.clear()
        slownik_ref.update(slownik_wart)
        pula.WYCZYSZCZONE = slownik_ref


def _przywroc_ustawienia_odsiewu(test) -> None:
    stare_ust = {
        nazwa: copy.deepcopy(wartosc)
        for nazwa, wartosc in list(vars(ust).items())
        if nazwa.isupper() and not callable(wartosc) and not isinstance(wartosc, types.ModuleType)
    }
    mu = sys.modules.get("model_ustawienia")
    stare_mu = (dict(mu.USTAWIENIA), mu.PLIK_MODELI) if mu is not None else None

    def przywroc():
        for nazwa, wartosc in stare_ust.items():
            setattr(ust, nazwa, wartosc)
        if mu is not None and stare_mu is not None:
            mu.USTAWIENIA.clear()
            mu.USTAWIENIA.update(stare_mu[0])
            mu.PLIK_MODELI = stare_mu[1]

    test.addCleanup(przywroc)


def konfiguracja(wiersze=(), *, test=None, katalog=None, firmy=None, **progi) -> Path:
    """Katalog z odsiew.toml, CV, promptami i magazynem SQLite z `wiersze` (tab 625); wczytuje konfigurację."""
    if katalog is not None:
        kat = Path(katalog)
    elif test is not None:
        t = tempfile.TemporaryDirectory()
        test.addCleanup(t.cleanup)
        kat = Path(t.name)
    else:
        raise ValueError("podaj test (unittest.TestCase) albo katalog, żeby posprzątać po teście")
    if test is not None:
        _przywroc_ustawienia_odsiewu(test)
    progi_toml = "\n".join(f"{k} = {v}" for k, v in progi.items())
    wzorce_toml = "" if firmy is None else f"[wzorce]\nfirmy_blokowane = {json.dumps(firmy, ensure_ascii=False)}\n"
    rdzen = kat / "baza-nowa" / "00-rdzen"
    rdzen.mkdir(parents=True, exist_ok=True)
    (rdzen / "profil.md").write_text("- CV kandydata: marketing, automatyzacje, n8n.\n", encoding="utf-8")
    (kat / "odsiew.toml").write_text(
        f"""magazyn = "sqlite"
narzedzia_bez_odrzutu = ["Creatio", "Salesforce Marketing Cloud"]
[sqlite]
plik = "{kat / "oferty.db"}"
tabele = [625, 624]
[sciezki]
dane = "{kat}"
katalog = "{kat / "stan"}"
{wzorce_toml}[progi]
{progi_toml}
""",
        encoding="utf-8",
    )
    ust.wczytaj(str(kat / "odsiew.toml"))
    mag = MagazynSqlite(ust.KON)
    mag.wstaw(625, [dict(w) for w in wiersze], zachowaj_id=True)
    mag.wstaw(624, [], zachowaj_id=True)
    mag.zamknij()
    return kat


def wiersz(
    id_, tytul="Marketing Automation Specialist", firma="Alfa", opis=OPIS_ZDALNY, **inne
) -> dict:
    """Wiersz magazynu (klucze automatu) z pustym statusem i pustym triażem."""
    return {
        "id": id_,
        "tytul": tytul,
        "firma": firma,
        "opis": opis,
        "url": f"https://oferty.example.test/{id_}",
        "job_id": f"j{id_}",
        "pobrano": "2026-11-05T10:00:00Z",
        **inne,
    }


class AtrapaModelu:
    """Podmienia zapytaj_model i uruchom_agenta bramy: triaż oddaje werdykty z `werdykty`, ocena 80, agent JSON kanału."""

    def __init__(self, werdykty):
        self.werdykty = werdykty  # id -> słownik werdyktu
        self.wywolania = []

    def zapytaj(
        self,
        system,
        tresc,
        model=None,
        wysilek=None,
        prob=4,
        rodzaj="inne",
        log=None,
        timeout=None,
        system_staly="",
    ):
        self.wywolania.append(rodzaj)
        if rodzaj == "triaz":
            a, b = tresc.find("["), tresc.rfind("]")
            oferty = json.loads(tresc[a : b + 1])
            return json.dumps(
                {"wyniki": [{"id": o["id"], **self.werdykty[o["id"]]} for o in oferty]}
            )
        return json.dumps({"score": "80%", "justification": ["pasuje"]})

    def agent(self, zadanie, narzedzia="Bash", **kw):
        self.wywolania.append(kw.get("rodzaj", "agent"))
        return '{"zyje": true, "ats": "Ashby", "kanal_url": "https://jobs.example.test/a", "geo": "OK_PL", "dowody": [], "uwagi": ""}'

    def podmien(self, test):
        """Podmiana na czas testu (przywracana w addCleanup)."""
        from odsiew.model_pol import klient

        b = ust.brama_modelu
        stare = (b.zapytaj_model, b.uruchom_agenta, klient.rozgrzej, klient.zapytaj)
        b.zapytaj_model, b.uruchom_agenta = self.zapytaj, self.agent
        klient.rozgrzej = lambda przedrostek, sciezka=None: {"content": "{", "timings": {}}
        klient.zapytaj = lambda tekst, sciezka=None: {"content": "{}", "completion_probabilities": [], "timings": {}}
        test.addCleanup(
            lambda: (
                setattr(b, "zapytaj_model", stare[0]),
                setattr(b, "uruchom_agenta", stare[1]),
                setattr(klient, "rozgrzej", stare[2]),
                setattr(klient, "zapytaj", stare[3]),
            )
        )


def atrapa_modelu_pol(monkeypatch, wartosci=None):
    """Podmienia lokalnego klienta modelu pól na odpowiedź z `wartosci` (domyślnie `{}` = nie wiem, w grze)."""
    from odsiew.model_pol import klient

    tresc = json.dumps(wartosci or {}, ensure_ascii=False)
    monkeypatch.setattr(klient, "rozgrzej", lambda przedrostek, sciezka=None: {"content": "{", "timings": {}})
    monkeypatch.setattr(
        klient, "zapytaj", lambda tekst, sciezka=None: {"content": tresc, "completion_probabilities": [], "timings": {}}
    )
