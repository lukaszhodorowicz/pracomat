"""Testy równoległego cyklu: przesyłanie ofert po każdej sztuce, priorytet modelu lokalnego, błędy, wznowienie i pasek."""

from __future__ import annotations

import datetime
import json
import os
import shutil
import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat import cykl, cykl_kolejka, cykl_postep, cykl_rownolegly, dziennik, konfiguracja, strona_cykl, strona_dziennik_karty
from automat.magazyn_sqlite import MagazynSqlite
from czujka.oferta import Wynik
from odsiew import dopasowanie_magazyn, kanal_uruchom, koszty, model_krok, skrypt_zapis, wymogi_magazyn
from odsiew.wymogi_wynik import STAN_OK, WERSJA_ZAPYTANIA, hash_wejscia_tekstu
from pomoc import KORZEN


@pytest.fixture(autouse=True)
def _bez_sieci_nbp(monkeypatch):
    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))

OPIS_OK = (
    "Poszukujemy Senior AI Product Manager do zdalnej współpracy B2B z Polski. "
    "Wymagamy doświadczenia w prowadzeniu produktów AI, pracy z zespołem inżynierskim, "
    "definiowaniu roadmapy, współpracy z klientami enterprise oraz znajomości języka angielskiego. "
    "Będziesz odpowiadać za strategię rozwoju platformy AI, priorytetyzację backlogu, badania użytkowników, "
    "współpracę z działem sprzedaży i marketingu oraz mierzenie efektów biznesowych wdrożeń. "
    "Szukamy osoby samodzielnej, która potrafi łączyć wymagania techniczne z celami biznesowymi, "
    "prowadzić warsztaty produktowe i raportować postępy bezpośrednio do zarządu. "
    "Oferujemy elastyczne godziny pracy, pełny tryb zdalny w Polsce oraz stawkę 25000-30000 PLN netto na fakturze B2B. "
    "Aplikuj przez nasz formularz kariery."
)

OPIS_ODPADA = (
    "Stanowisko stacjonarne w biurze w Berlinie (on-site only, no remote work, relocation required). "
    "Oferujemy umowę o pracę w Niemczech na miejscu przez pięć dni w tygodniu w siedzibie firmy. "
    "Wymagane codzienne spotkania na miejscu w biurze, pełna obecność stacjonarna oraz biegły język niemiecki. "
    "Rola obejmuje pracę w zespole lokalnym w Niemczech bez możliwości pracy zdalnej ani współpracy z zagranicy. "
    "Kandydat musi mieszkać w Berlinie lub przeprowadzić się przed rozpoczęciem pracy i codziennie pojawiać się w biurze. "
    "Wszystkie spotkania, warsztaty i przegląd projektów odbywają się wyłącznie osobiście w siedzibie spółki."
)


class SterowanyZegar:
    """Wątkowo bezpieczny zegar testowy: deterministyczne pomiary bez czekania na prawdziwy czas."""

    def __init__(self, start: float = 100.0):
        self._lock = threading.Lock()
        self._t = float(start)

    def __call__(self) -> float:
        with self._lock:
            return self._t

    def przesun(self, delta_s: float) -> float:
        with self._lock:
            self._t += float(delta_s)
            return self._t


def _oferta_czujki(portal: str, job_id: str, tytul: str, firma: str, opis: str = OPIS_OK) -> dict:
    return {
        "portal": portal,
        "job_id": job_id,
        "tytul": tytul,
        "firma": firma,
        "lokalizacja": "Remote, Poland",
        "poziom": "Senior",
        "wynagrodzenie": "25000-30000 PLN",
        "url": f"https://example.test/{portal}/{job_id}",
        "opis": opis,
        "posted": datetime.date.today().isoformat(),
        "tryb": "Remote",
        "stawka_od": "25000",
        "stawka_do": "30000",
    }


def _przygotuj_srodowisko(tmp_path: Path, oferty_startowe: list[dict] | None = None) -> tuple[Path, Path, Path, Path]:
    kat = tmp_path / "inst"
    kat.mkdir(parents=True, exist_ok=True)
    dane_kat = kat / "dane"
    shutil.copytree(KORZEN / "dane" / "przyklad", dane_kat)
    # Przygotuj gotowe, zatwierdzone koszyki w katalogu danych kandydata
    koszyki_kat = dane_kat / "koszyki"
    koszyki_kat.mkdir(parents=True, exist_ok=True)
    (koszyki_kat / "katalog.json").write_text(
        json.dumps({"zatwierdzony": "2026-12-16", "koszyki": [{"koszyk": "Produkt AI", "opis": "Produkty AI"}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    (koszyki_kat / "zdania.json").write_text(
        json.dumps([{"nr": 1, "klucz": "z1", "tekst": "Prowadziłem produkty AI i roadmapę B2B."}], ensure_ascii=False),
        encoding="utf-8",
    )
    (koszyki_kat / "koszyki.json").write_text(
        json.dumps(
            {
                "skrot_zdan": "wersja-test-1",
                "koszyki": [{"nr": 1, "nazwa": "Produkt AI", "opis": "Produkty AI", "zdania": [1]}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    shutil.copy(KORZEN / "config" / "przyklad" / "systemy.toml", kat / "systemy.toml")
    (kat / "modele.toml").write_text(
        '[model]\ndostawca = "claude-cli"\nmodel = "sonnet"\n\n[model_pol]\nadres = "http://127.0.0.1:1"\nlimit_czasu_s = 5\n',
        encoding="utf-8",
    )
    automat_toml = kat / "automat.toml"
    automat_toml.write_text(
        f"""poziom = 1
okno_dni = 7
limit_ponowien_triazu = 50
[sciezki]
dane = "{dane_kat}"
wyniki = "{kat}/wyniki"
stan_db = "{kat}/stan/stan.db"
[strona]
bind = "127.0.0.1"
port = 8898
token = "wylosowany-token-0123456789abcd"
[sqlite]
plik = "{kat}/oferty.db"
tabele = [625, 624]
""",
        encoding="utf-8",
    )
    czujka_toml = kat / "czujka.toml"
    czujka_toml.write_text(
        f"""[magazyn]
typ = "sqlite"
plik = "{kat}/oferty.db"
[sciezki]
stan = "{kat}/czujka-stan.json"
[portale.himalayas]
wlaczony = true
tabela = 625
[portale.jobicy]
wlaczony = true
tabela = 625
""",
        encoding="utf-8",
    )
    odsiew_toml = kat / "odsiew.toml"
    odsiew_toml.write_text(
        f"""magazyn = "sqlite"
narzedzia_bez_odrzutu = ["python", "sql"]
[sqlite]
plik = "{kat}/oferty.db"
tabele = [625, 624]
[sciezki]
katalog = "{kat}/odsiew"
baza_faktow = "{dane_kat}/baza"
[progi]
okno_nowych_h = 24
""",
        encoding="utf-8",
    )
    if oferty_startowe:
        kon = konfiguracja.wczytaj(str(automat_toml))
        mag = MagazynSqlite(kon)
        try:
            for tab, rekord in oferty_startowe:
                mag.wstaw(tab, [rekord])
        finally:
            mag.zamknij()
    return kat, automat_toml, czujka_toml, odsiew_toml


def _atrapy_modeli(
    zegar: SterowanyZegar,
    *,
    blokuj_wymogi_po: int | None = None,
    blokuj_kanal_event: threading.Event | None = None,
    kanal_wynik_map: dict[str, dict] | None = None,
    po_modelu_lokalnym=None,
    czas_modelu_lokalnego: float = 0.0,
):
    """Buduje zestaw deterministycznych atrap dla modelu lokalnego, zwiadu kanału i oceny wymogów."""
    stan = {
        "lokalny_aktywne": 0,
        "lokalny_maks": 0,
        "lokalny_kolejnosc": [],
        "odsiew_wywolania": [],
        "wymogi_wywolania": [],
        "kanal_wywolania": [],
        "ocena_wywolania": [],
        "sync_koszykow": 0,
        "ponowne_wywolania": 0,
        "lock": threading.Lock(),
    }

    def _wejscie_lokalny(rodzaj: str, ident: str):
        with stan["lock"]:
            stan["lokalny_aktywne"] += 1
            stan["lokalny_maks"] = max(stan["lokalny_maks"], stan["lokalny_aktywne"])
            stan["lokalny_kolejnosc"].append((rodzaj, ident))
            assert stan["lokalny_aktywne"] == 1, "model lokalny dostał dwa zapytania naraz"

    def _wyjscie_lokalny():
        with stan["lock"]:
            stan["lokalny_aktywne"] -= 1

    def model_odsiew(prompt: str, **_kw):
        _wejscie_lokalny("odsiew", prompt[:40])
        try:
            if czas_modelu_lokalnego:
                zegar.przesun(czas_modelu_lokalnego)
            if po_modelu_lokalnym:
                po_modelu_lokalnym("odsiew")
            content = json.dumps(
                {
                    "work_mode": "remote",
                    "candidate_allowed_countries": ["Poland"],
                    "contract_type": ["B2B"],
                    "salary": "25000-30000 PLN",
                    "obszar_roli": "product_ai",
                    "language": ["English", "Polish"],
                },
                ensure_ascii=False,
            )
            return {"content": content, "model": "nuextract-test", "completion_probabilities": [], "sekundy": 0.1}
        finally:
            _wyjscie_lokalny()

    def model_wymogi(prompt: str, _model_pol, *, rozgrzewka: bool = False):
        if rozgrzewka:
            return {"content": "{", "model": "nuextract-test", "sekundy": 0.01}
        _wejscie_lokalny("wymogi", prompt[:40])
        try:
            with stan["lock"]:
                nr = len(stan["wymogi_wywolania"]) + 1
                stan["wymogi_wywolania"].append(nr)
            if blokuj_wymogi_po is not None and nr > blokuj_wymogi_po:
                from odsiew.model_pol.klient import BladModelu
                raise BladModelu("serwer modelu lokalnego padł")
            if czas_modelu_lokalnego:
                zegar.przesun(czas_modelu_lokalnego)
            if po_modelu_lokalnym:
                po_modelu_lokalnym("wymogi")
            content = json.dumps(
                {
                    "required_qualifications": ["Wymagamy doświadczenia w prowadzeniu produktów AI"],
                    "nice_to_have_qualifications": ["współpracy z klientami enterprise"],
                    "work_mode": "zdalna",
                    "work_mode_quote": "pełny tryb zdalny w Polsce",
                    "office_cities": [],
                    "candidate_allowed_countries": ["Poland"],
                    "contract_type": ["B2B"],
                    "seniority": "senior",
                    "seniority_quote": "Senior AI Product Manager",
                    "min_years_experience": None,
                    "industry": "AI",
                    "salary": [],
                    "publication_date": None,
                    "offer_valid_until": None,
                    "employer_homepage_url": None,
                    "apply_form_url": None,
                    "application_email": None,
                },
                ensure_ascii=False,
            )
            return {"content": content, "model": "nuextract-test", "completion_probabilities": [], "sekundy": 0.1}
        finally:
            _wyjscie_lokalny()

    def zwiad_kanalu(o: dict):
        if blokuj_kanal_event is not None:
            blokuj_kanal_event.wait(timeout=5.0)
        with stan["lock"]:
            stan["kanal_wywolania"].append(o["id"])
        zegar.przesun(1.0)
        if kanal_wynik_map and o.get("_job_id") in kanal_wynik_map:
            return dict(kanal_wynik_map[o["_job_id"]])
        return {
            "id": o["id"],
            "zyje": True,
            "ats": "greenhouse",
            "kanal_url": f"https://boards.greenhouse.io/firma/jobs/{o['id']}",
            "geo": "OK",
            "dowody": ["https://boards.greenhouse.io"],
            "uwagi": "atrapa",
        }

    def ocen_wymogi(wymogi, koszyki, katalog, model, **_kw):
        with stan["lock"]:
            stan["ocena_wywolania"].append(len(wymogi))
        zegar.przesun(2.0)
        return {
            "procent": 85,
            "liczby": {"✅": 1, "⚠️": 1, "❌": 0, "⚪": 0},
            "oceny": [
                {"nr": i + 1, "koszyk": "Produkt AI", "ocena": "✅" if i == 0 else "⚠️", "zdania": [1]}
                for i, _ in enumerate(wymogi)
            ],
        }

    def wyrownaj_koszyki(kon, dane, **_kw):
        with stan["lock"]:
            stan["sync_koszykow"] += 1
        return {"dopisane_zdania": 0, "blad_koszykow": ""}

    def wykonaj_ponowne(mag, cele, kon, indeks_zdan, wersja, model, brama, punktacja, **_kw):
        with stan["lock"]:
            stan["ponowne_wywolania"] += 1
        return {"status": "ok", "ponowione_oferty": 0, "poprawione_oferty": 0, "poprawione_wymogi": 0}

    return stan, {
        "model_odsiew": model_odsiew,
        "model_wymogi": model_wymogi,
        "zwiad_kanalu": zwiad_kanalu,
        "ocen_wymogi": ocen_wymogi,
        "wyrownaj_koszyki": wyrownaj_koszyki,
        "wykonaj_ponowne": wykonaj_ponowne,
        "parametry_serwera": lambda _mp: ("nuextract-test", 16384),
        "licz_tokeny": lambda _t, _mp: 500,
    }


def _wiersze_db(kat: Path) -> dict[tuple[int, int], dict]:
    kon = konfiguracja.wczytaj(str(kat / "automat.toml"))
    mag = MagazynSqlite(kon, tylko_odczyt=True)
    try:
        db = sqlite3.connect(str(kat / "oferty.db"))
        db.row_factory = sqlite3.Row
        try:
            return {(int(r["tab"]), int(r["id"])): dict(r) for r in db.execute("SELECT * FROM oferty ORDER BY tab, id")}
        finally:
            db.close()
    finally:
        mag.zamknij()


class WarunekZLicznikiem(threading.Condition):
    """Warunek kolejki, który sygnalizuje zdarzeniem `ile`-te czekanie, czyli dodanie `ile`-tego biletu."""

    def __init__(self, ile: int):
        super().__init__()
        self._ile = ile
        self._czekania = 0
        self.dodano_bilety = threading.Event()

    def wait(self, timeout=None):
        self._czekania += 1
        if self._czekania >= self._ile:
            self.dodano_bilety.set()
        return super().wait(timeout)


def test_kolejka_modelu_lokalnego_jedno_zapytanie_naraz_i_priorytet_wymogow():
    zegar = SterowanyZegar(0.0)
    kolejka = cykl_kolejka.KolejkaModeluLokalnego(zegar=zegar)
    # Każdy wątek woła wait() warunku kolejki zaraz po dodaniu swojego biletu (pod zamkiem warunku).
    kolejka._cond = WarunekZLicznikiem(4)

    w_trakcie = threading.Event()
    zwolnij_pierwszego = threading.Event()
    kolejnosc: list[str] = []
    aktywne = 0
    maks = 0
    lock = threading.Lock()

    def pracuj(nazwa: str, priorytet: int, blokuj: bool = False):
        nonlocal aktywne, maks
        with kolejka.zajmij(priorytet):
            with lock:
                aktywne += 1
                maks = max(maks, aktywne)
                kolejnosc.append(nazwa)
            if blokuj:
                w_trakcie.set()
                zwolnij_pierwszego.wait(timeout=5.0)
            zegar.przesun(5.0)
            with lock:
                aktywne -= 1

    t0 = threading.Thread(target=pracuj, args=("pierwszy-odsiew", cykl_kolejka.PRIORYTET_ODSIEW, True))
    t0.start()
    assert w_trakcie.wait(timeout=2.0)

    # Gdy slot jest zajęty, ustawiają się: odsiew-2, wymogi-1, odsiew-3, wymogi-2.
    # Po zwolnieniu najpierw muszą wejść oba wymogi, dopiero potem odsiewy.
    t_o2 = threading.Thread(target=pracuj, args=("odsiew-2", cykl_kolejka.PRIORYTET_ODSIEW))
    t_w1 = threading.Thread(target=pracuj, args=("wymogi-1", cykl_kolejka.PRIORYTET_WYMOGI))
    t_o3 = threading.Thread(target=pracuj, args=("odsiew-3", cykl_kolejka.PRIORYTET_ODSIEW))
    t_w2 = threading.Thread(target=pracuj, args=("wymogi-2", cykl_kolejka.PRIORYTET_WYMOGI))
    for t in (t_o2, t_w1, t_o3, t_w2):
        t.start()
    assert kolejka._cond.dodano_bilety.wait(timeout=5.0), "nie wszystkie 4 wątki trafiły do kolejki arbitra"
    assert kolejka.ile_czeka() == 4

    zwolnij_pierwszego.set()
    for t in (t0, t_o2, t_w1, t_o3, t_w2):
        t.join(timeout=5.0)

    assert maks == 1
    assert kolejka.maks_rownoleglych == 1
    assert kolejnosc[0] == "pierwszy-odsiew"
    assert set(kolejnosc[1:3]) == {"wymogi-1", "wymogi-2"}
    assert set(kolejnosc[3:5]) == {"odsiew-2", "odsiew-3"}


def test_oferta_z_pierwszego_portalu_ma_procent_zanim_pobieranie_sie_skonczy(tmp_path):
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    zegar = SterowanyZegar(10.0)
    stan_atrap, atrapy = _atrapy_modeli(zegar)

    portal2_zwolnij = threading.Event()
    pierwsza_ma_procent = threading.Event()

    oryg_ocen = atrapy["ocen_wymogi"]

    def ocen_z_sygnalem(*args, **kwargs):
        wyn = oryg_ocen(*args, **kwargs)
        pierwsza_ma_procent.set()
        return wyn

    atrapy["ocen_wymogi"] = ocen_z_sygnalem

    def uruchom_czujke(sesja, _kon, _a, _zegar):
        w1 = Wynik("himalayas", tabela=625, pobrane=1, oferty=[_oferta_czujki("himalayas", "h-1", "Senior AI PM", "Firma Alfa")])
        sesja.zapisz_porcje(w1, w1.oferty)
        # Drugi portal czeka, aż pierwsza oferta z portalu 1 dostanie procent!
        assert pierwsza_ma_procent.wait(timeout=5.0), "oferta z pierwszego portalu nie dostała procentu w trakcie pobierania"
        w2 = Wynik("jobicy", tabela=625, pobrane=1, oferty=[_oferta_czujki("jobicy", "j-1", "AI Product Lead", "Firma Beta")])
        sesja.zapisz_porcje(w2, w2.oferty)
        portal2_zwolnij.set()
        return [w1, w2], 0

    kon = konfiguracja.wczytaj(str(automat_toml))
    args = SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml),
                           na_sucho=False, portal=[], wymus=True, po_kolei=False)
    c = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    c.tmp = tmp_path / "tmp"
    c.tmp.mkdir()
    try:
        cykl_rownolegly.uruchom(
            c,
            ustawienia=cykl_rownolegly.UstawieniaBiegu(
                zegar=zegar,
                czujka_fn=uruchom_czujke,
                **atrapy,
            ),
        )
    finally:
        c.baza.zamknij()

    assert portal2_zwolnij.is_set()
    wiersze = _wiersze_db(kat)
    assert len(wiersze) == 2
    for r in wiersze.values():
        assert r["triaz"] == "KANDYDAT"
        assert "85%" in r["ocena_wstepna"]
        assert r["kanal"] == "greenhouse"
    # Żadna oferta nie była liczona dwa razy
    assert len(stan_atrap["wymogi_wywolania"]) == 2
    assert len(stan_atrap["ocena_wywolania"]) == 2
    assert len(stan_atrap["kanal_wywolania"]) == 2
    assert stan_atrap["lokalny_maks"] <= 1
    # Dopisywanie koszyków i drugie sprawdzenie wykonały się raz w cyklu
    assert stan_atrap["sync_koszykow"] == 1
    assert stan_atrap["ponowne_wywolania"] <= 1


def test_werdykt_odsiewu_zapisuje_sie_od_razu_bez_czekania_na_szukanie_adresu_i_odrzucenia_kanalu_dzialaja(tmp_path):
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    zegar = SterowanyZegar(0.0)
    odblokuj_kanal = threading.Event()
    widzial_werdykt_przed_kanalem = threading.Event()

    kanal_map = {
        "h-wyg": {"id": 1, "zyje": False, "ats": "ashby", "kanal_url": "", "geo": "OK", "dowody": ["HTTP 410"]},
        "h-geo": {"id": 2, "zyje": True, "ats": "lever", "kanal_url": "", "geo": "BLOKADA", "dowody": ["US only"]},
        "h-ok": {"id": 3, "zyje": True, "ats": "greenhouse", "kanal_url": "https://boards.greenhouse.io/x/3", "geo": "OK", "dowody": ["ok"]},
    }
    stan_atrap, atrapy = _atrapy_modeli(zegar, blokuj_kanal_event=odblokuj_kanal, kanal_wynik_map=kanal_map)

    oryg_wymogi = atrapy["model_wymogi"]

    def wymogi_sprawdz_werdykt(prompt, model_pol, *, rozgrzewka=False):
        if not rozgrzewka:
            # W chwili gdy wymogi już działają, kanał jest wciąż zablokowany — ale werdykt odsiewu JUŻ siedzi w bazie!
            wiersze = _wiersze_db(kat)
            if any(r["triaz"] == "KANDYDAT" and not r["kanal"] for r in wiersze.values()):
                widzial_werdykt_przed_kanalem.set()
                odblokuj_kanal.set()
        return oryg_wymogi(prompt, model_pol, rozgrzewka=rozgrzewka)

    atrapy["model_wymogi"] = wymogi_sprawdz_werdykt

    def uruchom_czujke(sesja, _kon, _a, _zegar):
        w = Wynik("himalayas", tabela=625, pobrane=3, oferty=[
            _oferta_czujki("himalayas", "h-wyg", "AI PM Wygasla", "Firma A"),
            _oferta_czujki("himalayas", "h-geo", "AI PM Geo", "Firma B"),
            _oferta_czujki("himalayas", "h-ok", "AI PM OK", "Firma C"),
        ])
        sesja.zapisz_porcje(w, w.oferty)
        return [w], 0

    kon = konfiguracja.wczytaj(str(automat_toml))
    args = SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml),
                           na_sucho=False, portal=[], wymus=True, po_kolei=False)
    c = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    c.tmp = tmp_path / "tmp"
    c.tmp.mkdir()
    try:
        cykl_rownolegly.uruchom(
            c,
            ustawienia=cykl_rownolegly.UstawieniaBiegu(zegar=zegar, czujka_fn=uruchom_czujke, **atrapy),
        )
    finally:
        odblokuj_kanal.set()
        c.baza.zamknij()

    assert widzial_werdykt_przed_kanalem.is_set(), "werdykt odsiewu musi być zapisany przed zakończeniem zwiadu kanału"
    wiersze = {r["job_id"]: r for r in _wiersze_db(kat).values()}
    assert wiersze["h-wyg"]["kanal"] == "WYGASŁA"
    assert "rola wygasła" in wiersze["h-wyg"]["status_aplikacji"]
    assert wiersze["h-geo"]["kanal"].startswith("geo BLOKADA")
    assert "geo poza PL" in wiersze["h-geo"]["status_aplikacji"]
    assert wiersze["h-ok"]["kanal"] == "greenhouse"
    assert wiersze["h-ok"]["status_aplikacji"] == ""
    assert "85%" in wiersze["h-ok"]["ocena_wstepna"]


def test_kolejnosc_najpierw_oferty_z_tego_cyklu_potem_zalegle(tmp_path):
    stara_data = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    zalegle = [
        (625, {
            "job_id": f"zal-{i}", "tytul": f"Zalegla AI PM {i}", "firma": f"Firma Stara {i}", "lokalizacja": "Remote, Poland",
            "poziom": "Senior", "wynagrodzenie": "25000 PLN", "url": f"https://example.test/himalayas/zal-{i}",
            "opis": OPIS_OK, "posted": datetime.date.today().isoformat(), "pobrano": stara_data,
            "tryb": "Remote", "zrodlo": "czujka:himalayas",
        })
        for i in (1, 2)
    ]
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path, oferty_startowe=zalegle)
    zegar = SterowanyZegar(0.0)
    kolejnosc_wymogow: list[str] = []
    stan_atrap, atrapy = _atrapy_modeli(zegar)
    oryg_wymogi = atrapy["model_wymogi"]

    def sledz_wymogi(prompt, model_pol, *, rozgrzewka=False):
        if not rozgrzewka:
            for nazwa in ("Nowa AI PM 1", "Nowa AI PM 2", "Zalegla AI PM 1", "Zalegla AI PM 2"):
                if nazwa in prompt:
                    kolejnosc_wymogow.append(nazwa)
                    break
        return oryg_wymogi(prompt, model_pol, rozgrzewka=rozgrzewka)

    atrapy["model_wymogi"] = sledz_wymogi

    def uruchom_czujke(sesja, _kon, _a, _zegar):
        w = Wynik("himalayas", tabela=625, pobrane=2, oferty=[
            _oferta_czujki("himalayas", "nowa-1", "Nowa AI PM 1", "Firma Nowa 1"),
            _oferta_czujki("himalayas", "nowa-2", "Nowa AI PM 2", "Firma Nowa 2"),
        ])
        sesja.zapisz_porcje(w, w.oferty)
        return [w], 0

    kon = konfiguracja.wczytaj(str(automat_toml))
    args = SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml),
                           na_sucho=False, portal=[], wymus=True, po_kolei=False)
    c = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    c.tmp = tmp_path / "tmp"
    c.tmp.mkdir()
    try:
        cykl_rownolegly.uruchom(
            c,
            ustawienia=cykl_rownolegly.UstawieniaBiegu(zegar=zegar, czujka_fn=uruchom_czujke, rownolegle=False, **atrapy),
        )
    finally:
        c.baza.zamknij()

    assert kolejnosc_wymogow == ["Nowa AI PM 1", "Nowa AI PM 2", "Zalegla AI PM 1", "Zalegla AI PM 2"]


def test_pad_kroku_wymogow_nie_zawiesza_cyklu_ocena_konczy_gotowe_i_dziennik_ma_blad_i_zalezny(tmp_path):
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    zegar = SterowanyZegar(0.0)
    stan_atrap, atrapy = _atrapy_modeli(zegar, blokuj_wymogi_po=1)

    def uruchom_czujke(sesja, _kon, _a, _zegar):
        w = Wynik("himalayas", tabela=625, pobrane=2, oferty=[
            _oferta_czujki("himalayas", "h-1", "Senior AI PM 1", "Firma A"),
            _oferta_czujki("himalayas", "h-2", "Senior AI PM 2", "Firma B"),
        ])
        sesja.zapisz_porcje(w, w.oferty)
        return [w], 0

    kon = konfiguracja.wczytaj(str(automat_toml))
    args = SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml),
                           na_sucho=False, portal=[], wymus=True, po_kolei=False)
    c = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    c.tmp = tmp_path / "tmp"
    c.tmp.mkdir()
    try:
        cykl_rownolegly.uruchom(
            c,
            ustawienia=cykl_rownolegly.UstawieniaBiegu(zegar=zegar, czujka_fn=uruchom_czujke, **atrapy),
        )
    finally:
        c.baza.zamknij()

    assert c.statusy["wymogi"] == "blad"
    assert c.statusy["ocena"] == "zalezny"
    # Pierwsza oferta, która zdążyła dostać wymogi przed padem, ma policzony procent!
    wiersze = _wiersze_db(kat)
    z_procentem = [r for r in wiersze.values() if "85%" in (r["ocena_wstepna"] or "")]
    assert len(z_procentem) == 1
    # Dziennik ma osobno czas pracy i czas czekania
    wpisy = [json.loads(l) for l in (kat / "stan" / "biegi-cyklu.jsonl").read_text(encoding="utf-8").splitlines()]
    po_kroku = {w["krok"]: w for w in wpisy}
    assert po_kroku["wymogi"]["status"] == "blad"
    assert po_kroku["ocena"]["status"] == "zalezny"
    for krok in ("czujka", "odsiew", "kanal", "wymogi", "ocena"):
        assert "czas_pracy_s" in po_kroku[krok]
        assert "czas_czekania_s" in po_kroku[krok]
        assert "praca:" in po_kroku[krok]["uwagi"] and "czekanie:" in po_kroku[krok]["uwagi"]


def test_przerwanie_w_srodku_i_ponowny_start_daja_ten_sam_wynik_jak_bieg_bez_przerwy(tmp_path):
    oferty = [
        _oferta_czujki("himalayas", "h-1", "Senior AI PM 1", "Firma A"),
        _oferta_czujki("himalayas", "h-2", "Senior AI PM 2", "Firma B"),
        _oferta_czujki("jobicy", "j-1", "Berlin Onsite", "Firma C", opis=OPIS_ODPADA),
    ]

    # Bieg 1: bez przerwy
    kat_pelny, a1, cz1, od1 = _przygotuj_srodowisko(tmp_path / "pelny")
    zegar1 = SterowanyZegar(0.0)
    _, atrapy1 = _atrapy_modeli(zegar1)

    def czujka_cala(sesja, _kon, _a, _z):
        w = Wynik("himalayas", tabela=625, pobrane=len(oferty), oferty=list(oferty))
        sesja.zapisz_porcje(w, w.oferty)
        return [w], 0

    c1 = cykl.Cykl(
        SimpleNamespace(config=str(a1), czujka=str(cz1), odsiew=str(od1), na_sucho=False, portal=[], wymus=True, po_kolei=False),
        konfiguracja.wczytaj(str(a1)), kat_pelny / "stan" / "biegi-cyklu.jsonl",
    )
    c1.tmp = tmp_path / "tmp1"
    c1.tmp.mkdir()
    try:
        cykl_rownolegly.uruchom(c1, ustawienia=cykl_rownolegly.UstawieniaBiegu(zegar=zegar1, czujka_fn=czujka_cala, **atrapy1))
    finally:
        c1.baza.zamknij()

    # Bieg 2: przerwany w środku (wymogi padają po 1 ofercie), a potem ponowny start
    kat_wzn, a2, cz2, od2 = _przygotuj_srodowisko(tmp_path / "wznowiony")
    zegar2 = SterowanyZegar(0.0)
    _, atrapy2_pad = _atrapy_modeli(zegar2, blokuj_wymogi_po=1)
    c2a = cykl.Cykl(
        SimpleNamespace(config=str(a2), czujka=str(cz2), odsiew=str(od2), na_sucho=False, portal=[], wymus=True, po_kolei=False),
        konfiguracja.wczytaj(str(a2)), kat_wzn / "stan" / "biegi-cyklu.jsonl",
    )
    c2a.tmp = tmp_path / "tmp2a"
    c2a.tmp.mkdir()
    try:
        cykl_rownolegly.uruchom(c2a, ustawienia=cykl_rownolegly.UstawieniaBiegu(zegar=zegar2, czujka_fn=czujka_cala, **atrapy2_pad))
    finally:
        c2a.baza.zamknij()

    stan2b, atrapy2_ok = _atrapy_modeli(zegar2)
    c2b = cykl.Cykl(
        SimpleNamespace(config=str(a2), czujka=str(cz2), odsiew=str(od2), na_sucho=False, portal=[], wymus=True, po_kolei=False),
        konfiguracja.wczytaj(str(a2)), kat_wzn / "stan" / "biegi-cyklu.jsonl",
    )
    c2b.tmp = tmp_path / "tmp2b"
    c2b.tmp.mkdir()
    try:
        cykl_rownolegly.uruchom(c2b, ustawienia=cykl_rownolegly.UstawieniaBiegu(zegar=zegar2, czujka_fn=czujka_cala, **atrapy2_ok))
    finally:
        c2b.baza.zamknij()

    # Drugi bieg policzył TYLKO brakującą 1 ofertę (nie liczył ponownie pierwszej ani odrzuconej)
    assert len(stan2b["wymogi_wywolania"]) == 1
    assert len(stan2b["ocena_wywolania"]) == 1
    assert len(stan2b["kanal_wywolania"]) == 0

    # Wynik końcowy identyczny z biegiem bez przerwy
    def skrot(katalog: Path):
        return {
            r["job_id"]: (r["triaz"], r["ocena_wstepna"], r["kanal"], r["status_aplikacji"])
            for r in _wiersze_db(katalog).values()
        }

    assert skrot(kat_wzn) == skrot(kat_pelny)


def test_wynik_rownolegly_zgodny_z_po_kolei(tmp_path):
    oferty = [
        _oferta_czujki("himalayas", "p-1", "Senior AI PM", "Firma Jeden"),
        _oferta_czujki("himalayas", "p-2", "AI Product Owner", "Firma Dwa"),
        _oferta_czujki("jobicy", "p-3", "Berlin On-site Only", "Firma Trzy", opis=OPIS_ODPADA),
        _oferta_czujki("jobicy", "p-4", "AI PM Wygasla", "Firma Cztery"),
    ]
    kanal_map = {
        "p-4": {"id": 4, "zyje": False, "ats": "ashby", "kanal_url": "", "geo": "OK", "dowody": ["HTTP 410"]},
    }

    def uruchom_tryb(nazwa: str, rownolegle: bool):
        kat, a, cz, od = _przygotuj_srodowisko(tmp_path / nazwa)
        zegar = SterowanyZegar(0.0)
        _, atrapy = _atrapy_modeli(zegar, kanal_wynik_map=kanal_map)

        def czujka_f(sesja, _kon, _a, _z):
            w = Wynik("himalayas", tabela=625, pobrane=len(oferty), oferty=list(oferty))
            sesja.zapisz_porcje(w, w.oferty)
            return [w], 0

        c = cykl.Cykl(
            SimpleNamespace(config=str(a), czujka=str(cz), odsiew=str(od), na_sucho=False, portal=[], wymus=True, po_kolei=not rownolegle),
            konfiguracja.wczytaj(str(a)), kat / "stan" / "biegi-cyklu.jsonl",
        )
        c.tmp = tmp_path / f"tmp-{nazwa}"
        c.tmp.mkdir()
        try:
            cykl_rownolegly.uruchom(
                c,
                ustawienia=cykl_rownolegly.UstawieniaBiegu(
                    zegar=zegar, czujka_fn=czujka_f, rownolegle=rownolegle, **atrapy
                ),
            )
        finally:
            c.baza.zamknij()
        return {
            r["job_id"]: (
                r["triaz"],
                r["kanal"],
                r["status_aplikacji"],
                "" if r["status_aplikacji"] else r["ocena_wstepna"],
            )
            for r in _wiersze_db(kat).values()
        }

    assert uruchom_tryb("rownolegle", True) == uruchom_tryb("po_kolei", False)


def test_pasek_cyklu_pokazuje_liczby_na_biezaco_zamiast_krok_x_z_y(tmp_path):
    start = "2026-12-16T11:00:00+00:00"
    db = dziennik.otworz(tmp_path / "stan.db")
    try:
        (tmp_path / "cykl.lock").write_text(f"{os.getpid()}\n{start}\n", encoding="utf-8")
        cykl_postep.zapisz(
            tmp_path,
            start,
            pobrane=84,
            sprawdzone=51,
            z_procentem=12,
            aktywne_kroki=["czujka", "odsiew", "kanal", "wymogi", "ocena"],
        )
        wsk = strona_cykl.wskaznik(db, tmp_path)
        assert wsk is not None and wsk.trwa
        assert "Pobrane 84, sprawdzone 51, z procentem 12" in wsk.tekst
        assert "krok " not in wsk.tekst.lower()

        akt = strona_cykl.aktywny(db, tmp_path)
        assert akt is not None
        assert akt["postep"]["pobrane"] == 84
        assert akt["postep"]["sprawdzone"] == 51
        assert akt["postep"]["z_procentem"] == 12
        assert "wymogi" in akt["aktywne_kroki"]

        klasa, tip, html, trwa = strona_dziennik_karty.stan_paska_cyklu(akt, None, "", lambda _: "")
        assert trwa
        assert klasa == "cycle-status-pill running"
        assert "Pobrane 84, sprawdzone 51, z procentem 12" in html
        assert "inline-progress-track" in html
        assert "Krok " not in html
        assert "Pobrane 84, sprawdzone 51, z procentem 12" in tip
    finally:
        db.close()


def test_na_sucho_niczego_nie_zapisuje(tmp_path):
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    zegar = SterowanyZegar(0.0)
    _, atrapy = _atrapy_modeli(zegar)

    def uruchom_czujke(sesja, _kon, _a, _z):
        w = Wynik("himalayas", tabela=625, pobrane=1, oferty=[_oferta_czujki("himalayas", "dry-1", "AI PM", "Firma Dry")])
        w.nowe = list(w.oferty)
        assert sesja is None
        return [w], 0

    kon = konfiguracja.wczytaj(str(automat_toml))
    args = SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml),
                           na_sucho=True, portal=[], wymus=True, po_kolei=False)
    c = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    c.tmp = tmp_path / "tmp-dry"
    c.tmp.mkdir()
    try:
        cykl_rownolegly.uruchom(
            c,
            ustawienia=cykl_rownolegly.UstawieniaBiegu(zegar=zegar, czujka_fn=uruchom_czujke, **atrapy),
        )
    finally:
        c.baza.zamknij()

    assert not (kat / "oferty.db").exists()
    assert not (kat / "stan" / "stan.db").exists()
    assert not (kat / "stan" / "biegi-cyklu.jsonl").exists()
    assert not (kat / "stan" / "cykl-postep.json").exists()


def test_blad_jednej_oferty_nie_zatrzymuje_kroku(tmp_path):
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    zegar = SterowanyZegar(0.0)
    stan_atrap, atrapy = _atrapy_modeli(zegar)
    oryg_zwiad = atrapy["zwiad_kanalu"]

    def zwiad_z_bledem(o):
        if o.get("_job_id") == "err-1":
            raise RuntimeError("nieoczekiwany błąd parsera strony")
        return oryg_zwiad(o)

    atrapy["zwiad_kanalu"] = zwiad_z_bledem

    def uruchom_czujke(sesja, _kon, _a, _z):
        w = Wynik("himalayas", tabela=625, pobrane=2, oferty=[
            _oferta_czujki("himalayas", "err-1", "Senior AI PM Err", "Firma Err"),
            _oferta_czujki("himalayas", "ok-2", "Senior AI PM OK", "Firma OK"),
        ])
        sesja.zapisz_porcje(w, w.oferty)
        return [w], 0

    kon = konfiguracja.wczytaj(str(automat_toml))
    args = SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml),
                           na_sucho=False, portal=[], wymus=True, po_kolei=False)
    c = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    c.tmp = tmp_path / "tmp-err"
    c.tmp.mkdir()
    try:
        cykl_rownolegly.uruchom(
            c,
            ustawienia=cykl_rownolegly.UstawieniaBiegu(zegar=zegar, czujka_fn=uruchom_czujke, **atrapy),
        )
    finally:
        c.baza.zamknij()

    wiersze = {r["job_id"]: r for r in _wiersze_db(kat).values()}
    assert wiersze["ok-2"]["kanal"] == "greenhouse"
    assert "85%" in wiersze["ok-2"]["ocena_wstepna"]
    assert "85%" in wiersze["err-1"]["ocena_wstepna"]
    assert c.statusy["kanal"] in ("ok", "ostrzezenie")
    assert c.statusy["ocena"] == "ok"


def test_koszyki_i_drugie_sprawdzenie_wykonuja_sie_raz_w_cyklu(tmp_path):
    stara_data = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    wymogi_stare = json.dumps({"stan": STAN_OK, "kluczowe": ["Produkt AI"], "mile_widziane": []}, ensure_ascii=False)
    hash_w = dopasowanie_magazyn.skrot([{"typ": "kluczowy", "tekst": "Produkt AI"}])
    dop_stare = json.dumps(
        {
            "stan": "ok",
            "procent": 50,
            "liczby": {"mocne": 0, "czesciowe": 1, "braki": 0, "nie_dotyczy": 0},
            "pozycje": [{"nr": 1, "typ": "kluczowy", "wymog": "Produkt AI", "koszyk": "Produkt AI", "znak": "⚠️"}],
            "hash_wymogow": hash_w,
            "wersja_koszykow": "stara-wersja-0",
            "model": "sonnet",
        },
        ensure_ascii=False,
    )
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(
        tmp_path,
        oferty_startowe=[(625, {
            "job_id": "stara-1", "tytul": "Stary AI PM", "firma": "Firma Stara", "lokalizacja": "Remote, Poland",
            "poziom": "Senior", "wynagrodzenie": "25000 PLN", "url": "https://example.test/himalayas/stara-1",
            "opis": OPIS_OK, "posted": datetime.date.today().isoformat(), "pobrano": stara_data,
            "tryb": "Remote", "zrodlo": "czujka:himalayas", "triaz": "KANDYDAT",
            "kanal": "greenhouse", "ocena_wstepna": "50%",
        })],
    )
    # Zapisz stan odsiewu, wymogów i starego dopasowania dla starej oferty
    kon = konfiguracja.wczytaj(str(automat_toml))
    mag = MagazynSqlite(kon)
    try:
        mag.zapisz_odsiew(625, [{
            "id": 1,
            skrypt_zapis.POLE: json.dumps({"status": "w grze", "odsiew": []}),
            "Wymogi": wymogi_stare,
            "Dopasowanie wymogów": dop_stare,
        }])
    finally:
        mag.zamknij()

    zegar = SterowanyZegar(0.0)
    stan_atrap, atrapy = _atrapy_modeli(zegar)

    def uruchom_czujke(sesja, _kon, _a, _z):
        w1 = Wynik("himalayas", tabela=625, pobrane=1, oferty=[_oferta_czujki("himalayas", "n-1", "Nowy AI PM 1", "Firma 1")])
        sesja.zapisz_porcje(w1, w1.oferty)
        w2 = Wynik("jobicy", tabela=625, pobrane=1, oferty=[_oferta_czujki("jobicy", "n-2", "Nowy AI PM 2", "Firma 2")])
        sesja.zapisz_porcje(w2, w2.oferty)
        return [w1, w2], 0

    c = cykl.Cykl(
        SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml),
                        na_sucho=False, portal=[], wymus=True, po_kolei=False),
        kon, kat / "stan" / "biegi-cyklu.jsonl",
    )
    c.tmp = tmp_path / "tmp-raz"
    c.tmp.mkdir()
    try:
        cykl_rownolegly.uruchom(c, ustawienia=cykl_rownolegly.UstawieniaBiegu(zegar=zegar, czujka_fn=uruchom_czujke, **atrapy))
    finally:
        c.baza.zamknij()

    assert stan_atrap["sync_koszykow"] == 1
    assert stan_atrap["ponowne_wywolania"] == 1
    assert len(stan_atrap["ocena_wywolania"]) == 2


def test_samodzielny_krok_kanalu_zapisuje_wynik_i_odrzuca_wygasle(tmp_path):
    kat, automat_toml, _, odsiew_toml = _przygotuj_srodowisko(
        tmp_path,
        oferty_startowe=[
            (625, {
                "job_id": "k-1", "tytul": "AI PM 1", "firma": "Firma 1", "lokalizacja": "Remote, Poland",
                "url": "https://example.test/himalayas/k-1", "opis": OPIS_OK,
                "posted": datetime.date.today().isoformat(), "pobrano": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "zrodlo": "czujka:himalayas", "triaz": "KANDYDAT", "powod_odsiewu": "ok",
            }),
            (625, {
                "job_id": "k-2", "tytul": "AI PM 2", "firma": "Firma 2", "lokalizacja": "Remote, Poland",
                "url": "https://example.test/himalayas/k-2", "opis": OPIS_OK,
                "posted": datetime.date.today().isoformat(), "pobrano": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "zrodlo": "czujka:himalayas", "triaz": "KANDYDAT", "powod_odsiewu": "ok",
            }),
        ],
    )
    kon = konfiguracja.wczytaj(str(automat_toml))
    mag = MagazynSqlite(kon)
    try:
        mag.zapisz_odsiew(625, [
            {"id": 1, skrypt_zapis.POLE: json.dumps({"status": "w grze", "odsiew": []})},
            {"id": 2, skrypt_zapis.POLE: json.dumps({"status": "w grze", "odsiew": []})},
        ])
        from odsiew import ustawienia as ust
        ust.wczytaj(str(odsiew_toml), sciezka_automatu=str(automat_toml))
        wynik = kanal_uruchom.bieg(
            mag, kon.tabele,
            zwiad_fn=lambda o: (
                {"zyje": False, "ats": "ashby", "dowody": ["HTTP 410"]}
                if o["id"] == 2
                else {"zyje": True, "ats": "lever", "kanal_url": "https://jobs.lever.co/f/1", "geo": "OK"}
            ),
        )
    finally:
        mag.zamknij()
    assert wynik["status"] == "ok"
    assert wynik["zapisane"] == 2
    assert wynik["odrzucone"] == 1
    wiersze = {r["id"]: r for r in _wiersze_db(kat).values()}
    assert wiersze[1]["kanal"] == "lever"
    assert wiersze[2]["kanal"] == "WYGASŁA"
    assert "rola wygasła" in wiersze[2]["status_aplikacji"]


