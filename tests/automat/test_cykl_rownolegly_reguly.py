"""Sparametryzowane testy reguł z pierwszego przeglądu równoległego cyklu (cv-match-226).

Każda z 5 reguł ma własny test sparametryzowany po wszystkich przypadkach danej reguły:
1. Awaria szukania kanału (`BladModelu`, `RuntimeError`) przy jednej ofercie nie zatrzymuje kroku ani pisania CV,
   a oferta wraca w następnym cyklu (`watek_kanal` i samodzielny `kanal_uruchom.bieg`).
2. Wynik każdego kroku trafia do Dziennika (`stan.db`, `biegi-cyklu.jsonl`) i panelu natychmiast po zakończeniu kroku,
   zanim skończy się ocena (wiersz aktywnego cyklu, kafelki i uwagi, błąd widoczny od razu, przerwanie cyklu).
3. Oferta z otwartym pytaniem o tryb pracy nie wchodzi do odsiewu ani kanału dopóki pytanie jest otwarte
   (pusty Triaż, NIEOCENIONA, zmieniony profil, dawniej ucięty opis) i wraca po zamknięciu pytania.
4. Wszystkie zapytania do LinkedIna razem (listy fraz, strony ogłoszeń, dociąganie opisów) idą jedną pulą: najwyżej
   `zapytan_naraz` naraz i bez przerwy po udanym zapytaniu (D-2026-12-17-02).
5. Pad przygotowania kroku (`Magazyn`, nieczytelny `odsiew.toml` / `SystemExit`, czarna lista, szablon modelu,
   `modele.toml`, `kanal_uruchom.main`) daje temu krokowi `blad`, następnym `zalezny`, a `strona` i `koniec` powstają jak dziś.
"""

from __future__ import annotations

import datetime
import io
import json
import os
import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat import (
    blokada,
    cykl,
    cykl_etap_czujka,
    cykl_kolejka,
    cykl_rownolegly,
    dziennik,
    konfiguracja,
    rozstrzygniecia,
    stan as st,
    strona_cykl,
    strona_dziennik_dane,
    strona_dziennik_historia,
)
from automat.magazyn_sqlite import MagazynSqlite
from czujka.http import Http
from czujka.kontekst import Kontekst
from czujka.oferta import Wynik
from czujka.zrodla import linkedin as li_zrodlo
from odsiew import (
    bramki,
    kanal_uruchom,
    koszty,
    opisy_linkedin,
    skrypt_zapis,
    tryb_pracy,
    ustawienia as ust,
)
from odsiew.model_pol import szablon as szablon_mod
from odsiew.nieocenione import NIEOCENIONA
from odsiew.ustawienia import brama_modelu
from test_cykl_rownolegly import (
    OPIS_OK,
    SterowanyZegar,
    _atrapy_modeli,
    _oferta_czujki,
    _przygotuj_srodowisko,
    _wiersze_db,
)


@pytest.fixture(autouse=True)
def _bez_sieci_nbp(monkeypatch):
    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))


def _utworz_otwarte_pytanie_trybu(kat: Path, kon, tab: int, row_id: int, firma: str = "Firma Pyt") -> Path:
    stan_db = Path(kon["sciezki.stan_db"]).expanduser()
    stan_db.parent.mkdir(parents=True, exist_ok=True)
    s = st.Stan(stan_db, kon.poziom)
    try:
        s.przejdz(tab, row_id, st.DECYZJA, "test", "otwarte pytanie o tryb", oferta={"firma": firma, "tytul": "Senior AI PM"})
    finally:
        s.zamknij()
    teczka = Path(kon["sciezki.wyniki"]).expanduser() / f"{tab}-{row_id}-pytanie"
    teczka.mkdir(parents=True, exist_ok=True)
    (teczka / "_automat.json").write_text(json.dumps({"tab": tab, "wiersz": row_id}), encoding="utf-8")
    rozstrzygniecia.zapisz(
        teczka,
        [
            {
                "id": "tryb-1",
                "krok": "tryb",
                "dokument": "ogłoszenie",
                "sporna_rzecz": "Tryb pracy niepewny",
                "z_czym_sie_kloci": "Czy oferta jest zdalna?",
                "odpowiedzi": [{"etykieta": "Tak", "skutek": "zdalna", "dzialanie": "tak"}],
            }
        ],
    )
    return teczka


# --- REGUŁA 1: awaria szukania adresu przy jednej ofercie nie zatrzymuje kroku ani pisania CV ---


@pytest.mark.parametrize(
    "sciezka,wyjatek",
    [
        ("watek_kanal", brama_modelu.BladModelu("timeout 600 s")),
        ("watek_kanal", brama_modelu.BladModelu("HTTP 429")),
        ("watek_kanal", RuntimeError("nieoczekiwany błąd parsera")),
        ("bieg_kanal", brama_modelu.BladModelu("timeout 600 s")),
        ("bieg_kanal", brama_modelu.BladModelu("pusty wynik agenta")),
        ("bieg_kanal", RuntimeError("nieoczekiwany błąd parsera")),
    ],
)
def test_regula_1_blad_zwiadu_jednej_oferty_nie_zatrzymuje_kroku_i_oferta_wraca(tmp_path, sciezka, wyjatek):
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    kon = konfiguracja.wczytaj(str(automat_toml))
    zegar = SterowanyZegar(0.0)
    jest_blad_modelu = isinstance(wyjatek, brama_modelu.BladModelu)

    if sciezka == "bieg_kanal":
        ust.wczytaj(str(odsiew_toml), sciezka_automatu=str(automat_toml))
        teraz_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        mag = MagazynSqlite(kon)
        try:
            for idx in (1, 2, 3):
                mag.wstaw(
                    625,
                    [
                        {
                            "tytul": f"Senior AI PM {idx}",
                            "firma": f"Firma {idx}",
                            "url": f"https://example.test/k/{idx}",
                            "job_id": f"k-{idx}",
                            "opis": OPIS_OK,
                            "pobrano": teraz_iso,
                            "posted": datetime.date.today().isoformat(),
                        }
                    ],
                )
            mag.zapisz_odsiew(
                625,
                [
                    {
                        "id": w["id"],
                        "Triaż": "KANDYDAT",
                        "Powód odsiewu": "ok",
                        skrypt_zapis.POLE: json.dumps({"status": skrypt_zapis.W_GRZE, "odsiew": []}),
                    }
                    for w in mag.wiersze_odsiewu(625)
                ],
            )
            wywolania = []

            def zwiad_z_bledem(o):
                wywolania.append(o["_job_id"])
                if o["_job_id"] == "k-1":
                    raise wyjatek
                return {
                    "zyje": True,
                    "ats": "greenhouse",
                    "kanal_url": f"https://boards.greenhouse.io/f/{o['id']}",
                    "geo": "OK",
                }

            wynik = kanal_uruchom.bieg(mag, [625], zwiad_fn=zwiad_z_bledem)
            assert len(wywolania) == 3
            assert wynik["status"] in ("ok", "ostrzezenie")
            assert wynik["zapisane"] == 2
        finally:
            mag.zamknij()
        wiersze = {r["job_id"]: r for r in _wiersze_db(kat).values()}
        assert wiersze["k-2"]["kanal"] == "greenhouse"
        assert wiersze["k-3"]["kanal"] == "greenhouse"
        assert wiersze["k-1"]["kanal"] == ""
        if jest_blad_modelu:
            assert wiersze["k-1"]["triaz"] == NIEOCENIONA
            assert wiersze["k-1"]["powod_odsiewu"] == "Zwiad kanału czeka na ponowienie"
        return

    # Pełny Cykl.uruchom() drogą domyślną (równoległą) z 3 ofertami: błąd na 1., CV idzie dla 2. i 3., 1. wraca w 2. cyklu
    stan_atrap, atrapy = _atrapy_modeli(zegar)
    oryg_zwiad = atrapy["zwiad_kanalu"]
    proby_k1 = {"ile": 0}

    def zwiad_cykl1(o):
        if o.get("_job_id") == "k-1":
            proby_k1["ile"] += 1
            raise wyjatek
        return oryg_zwiad(o)

    atrapy["zwiad_kanalu"] = zwiad_cykl1

    def czujka_3(sesja, _kon, _a, _z):
        w = Wynik(
            "himalayas",
            tabela=625,
            pobrane=3,
            oferty=[
                _oferta_czujki("himalayas", "k-1", "Senior AI PM 1", "Firma 1"),
                _oferta_czujki("himalayas", "k-2", "Senior AI PM 2", "Firma 2"),
                _oferta_czujki("himalayas", "k-3", "Senior AI PM 3", "Firma 3"),
            ],
        )
        sesja.zapisz_porcje(w, w.oferty)
        return [w], 0

    wywolane_automat = []

    def atrapa_automat(polecenie, nazwa, _na_sucho_ok):
        wywolane_automat.append(nazwa)
        return "ok", 0, ""

    args = SimpleNamespace(
        config=str(automat_toml),
        czujka=str(czujka_toml),
        odsiew=str(odsiew_toml),
        na_sucho=False,
        portal=[],
        wymus=True,
        po_kolei=False,
    )
    c1 = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    c1.automat = atrapa_automat
    c1._ustawienia_biegu = cykl_rownolegly.UstawieniaBiegu(zegar=zegar, czujka_fn=czujka_3, **atrapy)
    kod1 = c1.uruchom()

    assert kod1 == 0
    assert proby_k1["ile"] == 1
    assert len(stan_atrap["kanal_wywolania"]) == 2  # oryg_zwiad wywołany dla k-2 i k-3 (razem 3 zwiady z k-1)
    assert c1.statusy["kanal"] in ("ok", "ostrzezenie")
    assert c1.statusy["wybor"] == "ok"
    assert c1.statusy["potok"] == "ok"
    assert wywolane_automat == ["wybor", "potok", "strona"]

    wiersze1 = {r["job_id"]: r for r in _wiersze_db(kat).values()}
    assert wiersze1["k-2"]["kanal"] == "greenhouse"
    assert wiersze1["k-3"]["kanal"] == "greenhouse"
    assert wiersze1["k-1"]["kanal"] == ""
    if jest_blad_modelu:
        assert wiersze1["k-1"]["triaz"] == NIEOCENIONA
        assert wiersze1["k-1"]["powod_odsiewu"] == "Zwiad kanału czeka na ponowienie"

    # Drugi cykl (bez błędu): k-1 wraca i dostaje adres wysyłki
    stan2, atrapy2 = _atrapy_modeli(zegar)
    c2 = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    c2.automat = atrapa_automat
    c2._ustawienia_biegu = cykl_rownolegly.UstawieniaBiegu(
        zegar=zegar, czujka_fn=lambda _s, _k, _a, _z: ([], 0), **atrapy2
    )
    assert c2.uruchom() == 0
    wiersze2 = {r["job_id"]: r for r in _wiersze_db(kat).values()}
    assert wiersze2["k-1"]["kanal"] == "greenhouse"
    assert wiersze2["k-1"]["triaz"] == "KANDYDAT"
    assert len(stan2["kanal_wywolania"]) == 1


# --- REGUŁA 2: wynik każdego kroku trafia do Dziennika i panelu natychmiast po zakończeniu kroku ---


@pytest.mark.parametrize("scenariusz", ["ok_w_trakcie", "blad_kroku_w_trakcie", "przerwanie_cyklu"])
def test_regula_2_wynik_kroku_w_dzienniku_i_panelu_gdy_krok_sie_konczy(tmp_path, scenariusz):
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    kon = konfiguracja.wczytaj(str(automat_toml))
    zegar = SterowanyZegar(10.0)
    stan_atrap, atrapy = _atrapy_modeli(zegar)

    ocena_weszla = threading.Event()
    zwolnij_ocene = threading.Event()
    oryg_ocen = atrapy["ocen_wymogi"]

    def ocen_z_bramka(*args, **kwargs):
        ocena_weszla.set()
        zwolnij_ocene.wait(timeout=5.0)
        return oryg_ocen(*args, **kwargs)

    atrapy["ocen_wymogi"] = ocen_z_bramka

    if scenariusz == "blad_kroku_w_trakcie":
        atrapy["pytania_trybu_fn"] = lambda _kon, _mag: (_ for _ in ()).throw(RuntimeError("awaria pytań o tryb"))

    def czujka_1(sesja, _kon, _a, _z):
        w = Wynik("himalayas", tabela=625, pobrane=1, oferty=[_oferta_czujki("himalayas", "live-1", "Senior AI PM", "Firma Live")])
        sesja.zapisz_porcje(w, w.oferty)
        return [w], 0

    args = SimpleNamespace(
        config=str(automat_toml),
        czujka=str(czujka_toml),
        odsiew=str(odsiew_toml),
        na_sucho=False,
        portal=[],
        wymus=True,
        po_kolei=False,
    )
    kat_stan = kat / "stan"
    kat_stan.mkdir(parents=True, exist_ok=True)
    dziennik_jsonl = kat_stan / "biegi-cyklu.jsonl"
    c = cykl.Cykl(args, kon, dziennik_jsonl)
    c.tmp = tmp_path / f"tmp-{scenariusz}"
    c.tmp.mkdir()

    # Zdarzenie po piątym rzeczywistym zapisie wyniku kroku (stan.db i biegi-cyklu.jsonl), bez odpytywania pliku.
    pierwsze_piec = {"czujka", "odsiew", "pytania_trybu", "kanal", "wymogi"}
    zapisane_kroki: list[str] = []
    piec_zapisanych = threading.Event()
    oryg_zapisz = c.zapisz

    def zapisz_z_sygnalem(krok, *a, **k):
        wyn = oryg_zapisz(krok, *a, **k)
        zapisane_kroki.append(krok)
        if pierwsze_piec <= set(zapisane_kroki):
            piec_zapisanych.set()
        return wyn

    c.zapisz = zapisz_z_sygnalem

    # Udaj żywy lock bieżącego cyklu (jak cykl.main), żeby strona_cykl.aktywny widział trwający cykl
    zamek = blokada.zajmij(kat_stan / "cykl.lock")
    assert zamek is not None
    blokada.opisz(zamek, c.id)

    wynik_watku = {}

    def uruchom_w_tle():
        try:
            wynik_watku["wyn"] = cykl_rownolegly.uruchom(
                c,
                ustawienia=cykl_rownolegly.UstawieniaBiegu(zegar=zegar, czujka_fn=czujka_1, **atrapy),
            )
        finally:
            c.baza.zamknij()

    t = threading.Thread(target=uruchom_w_tle)
    t.start()
    try:
        assert ocena_weszla.wait(timeout=5.0), "ocena nie wystartowała w czasie"
        # Wcześniejsze 5 kroków kończy zapis, a ocena nadal czeka na zwolnienie.
        assert piec_zapisanych.wait(timeout=5.0), f"zapisane kroki: {zapisane_kroki}"

        assert dziennik_jsonl.is_file(), "biegi-cyklu.jsonl musi istnieć zanim ocena się skończy"
        linie = [json.loads(l) for l in dziennik_jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
        kroki_jsonl = {w["krok"]: w for w in linie}
        assert {"czujka", "odsiew", "pytania_trybu", "kanal", "wymogi"} <= set(kroki_jsonl)
        assert "ocena" not in kroki_jsonl

        db = dziennik.otworz(kon["sciezki.stan_db"])
        try:
            wiersze_db = {r["krok"]: dict(r) for r in db.execute("SELECT * FROM cykle WHERE cykl=?", (c.id,))}
            assert {"czujka", "odsiew", "pytania_trybu", "kanal", "wymogi"} <= set(wiersze_db)
            assert "ocena" not in wiersze_db
            assert "praca:" in wiersze_db["czujka"]["uwagi"]

            # (a) trwający cykl ma wiersz w cykle_szczegoly i aktywny()["kroki"] ma ukończone kroki
            akt = strona_cykl.aktywny(db, kat_stan)
            assert akt is not None
            assert {"czujka", "odsiew", "pytania_trybu", "kanal", "wymogi"} <= set(akt["kroki"])
            szczegoly = strona_dziennik_dane.cykle_szczegoly(db, 6)
            assert any(x["cykl"] == c.id for x in szczegoly)

            # (b) i (c) karta_historia pokazuje ukończone kroki oraz błąd kroku już w trakcie oceny
            s_widok = SimpleNamespace(
                s=SimpleNamespace(w_zamku=lambda fn: fn(db)),
                okno="dzis",
                dzis=datetime.date.today(),
            )
            html = strona_dziennik_historia.karta_historia(
                s_widok,
                szczegoly,
                akt,
                "cykle",
                "wszystkie",
                False,
                lambda _c: "Dziś",
                lambda iso, _d: iso[:16],
            )
            assert "step-chip ok" in html
            if scenariusz == "blad_kroku_w_trakcie":
                assert wiersze_db["pytania_trybu"]["status"] == "blad"
                assert "step-chip error" in html
                assert "Błędy: 1" in html
            if scenariusz == "przerwanie_cyklu":
                # (d) gdyby proces zginął tutaj, w stan.db i jsonl już leży 5 skończonych kroków
                assert len(wiersze_db) == 5
                assert len(kroki_jsonl) == 5
        finally:
            db.close()
    finally:
        zwolnij_ocene.set()
        t.join(timeout=5.0)
        blokada.opisz(zamek, "")
        zamek.close()

    # Po zakończeniu cyklu nie ma duplikatów wierszy kroków w stan.db ani biegi-cyklu.jsonl
    linie_po = [json.loads(l) for l in dziennik_jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    nazwy_po = [w["krok"] for w in linie_po]
    assert len(nazwy_po) == len(set(nazwy_po)) == 6


# --- REGUŁA 3: oferta z otwartym pytaniem o tryb pracy nie wchodzi do odsiewu ani kanału ---


@pytest.mark.parametrize(
    "przypadek,zamkniete_w_kroku",
    [
        ("pusty_triaz", False),
        ("nieoceniona", False),
        ("zmieniony_profil", False),
        ("uciety_opis", False),
        ("pusty_triaz", True),
    ],
)
def test_regula_3_otwarte_pytanie_o_tryb_blokuje_odsiew_i_kanal_dopoki_otwarte(tmp_path, przypadek, zamkniete_w_kroku):
    teraz_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    dzis_iso = datetime.date.today().isoformat()
    if przypadek == "pusty_triaz":
        wiersz = {
            "tytul": "Senior AI PM Pyt",
            "firma": "Firma Pyt",
            "url": "https://example.test/pyt/1",
            "job_id": "pyt-1",
            "opis": OPIS_OK,
            "pobrano": teraz_iso,
            "posted": dzis_iso,
            "triaz": "",
        }
    elif przypadek == "nieoceniona":
        wiersz = {
            "tytul": "Senior AI PM Pyt",
            "firma": "Firma Pyt",
            "url": "https://example.test/pyt/1",
            "job_id": "pyt-1",
            "opis": OPIS_OK,
            "pobrano": teraz_iso,
            "posted": dzis_iso,
            "triaz": NIEOCENIONA,
            "powod_odsiewu": "bezpiecznik: brak werdyktu triażu po 3 próbach",
        }
    elif przypadek == "zmieniony_profil":
        wiersz = {
            "tytul": "Senior AI PM Pyt",
            "firma": "Firma Pyt",
            "url": "https://example.test/pyt/1",
            "job_id": "pyt-1",
            "opis": OPIS_OK,
            "pobrano": teraz_iso,
            "posted": dzis_iso,
            "triaz": "KANDYDAT",
            "powod_odsiewu": "stary wynik",
            "tryb_pracy": tryb_pracy.zapisz(
                {"werdykt": tryb_pracy.NIEPEWNE, "profil": "inny-stary-profil", "cytat": "hybrid?"}
            ),
            "odsiew": json.dumps({"profil": "inny-stary-profil", "status": skrypt_zapis.W_GRZE, "odsiew": []}),
        }
    else:  # dawniej ucięty opis (8000 znaków)
        wiersz = {
            "tytul": "Senior AI PM Pyt",
            "firma": "Firma Pyt",
            "url": "https://example.test/pyt/1",
            "job_id": "pyt-1",
            "opis": ("A" * 8000),
            "pobrano": teraz_iso,
            "posted": dzis_iso,
            "triaz": "",
        }

    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path, oferty_startowe=[(625, wiersz)])
    kon = konfiguracja.wczytaj(str(automat_toml))
    _, row_id = next(iter(_wiersze_db(kat).keys()))
    if przypadek in ("nieoceniona", "zmieniony_profil"):
        mag = MagazynSqlite(kon)
        try:
            wpis_start = {"id": row_id, "Triaż": wiersz["triaz"], "Powód odsiewu": wiersz["powod_odsiewu"]}
            if przypadek == "zmieniony_profil":
                wpis_start[tryb_pracy.POLE] = wiersz["tryb_pracy"]
                wpis_start[skrypt_zapis.POLE] = wiersz["odsiew"]
            mag.zapisz_odsiew(625, [wpis_start])
        finally:
            mag.zamknij()
    teczka = _utworz_otwarte_pytanie_trybu(kat, kon, 625, row_id)

    zegar = SterowanyZegar(0.0)
    stan_atrap, atrapy = _atrapy_modeli(zegar)

    def krok_pytania(kon_arg, _mag):
        if zamkniete_w_kroku:
            lista = rozstrzygniecia.wczytaj(teczka)
            for r in lista:
                r["odpowiedz"] = "tak"
            rozstrzygniecia.zapisz(teczka, lista)
            s = st.Stan(kon_arg["sciezki.stan_db"], kon_arg.poziom)
            try:
                s.przejdz(625, row_id, st.NOWA, st.ZRODLO_PRZELICZENIA_TRYBU, "zamknięte w teście")
            finally:
                s.zamknij()
            return {"przed": 1, "zamkniete": 1, "zostaje": 0}
        return {"przed": 1, "zamkniete": 0, "zostaje": 1}

    atrapy["pytania_trybu_fn"] = krok_pytania
    if przypadek == "uciety_opis":
        atrapy["strona_fn"] = lambda _u: f"<html><body><main>{OPIS_OK}</main></body></html>"

    args = SimpleNamespace(
        config=str(automat_toml),
        czujka=str(czujka_toml),
        odsiew=str(odsiew_toml),
        na_sucho=False,
        portal=[],
        wymus=True,
        po_kolei=False,
    )
    c = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")
    c.tmp = tmp_path / f"tmp-pyt-{przypadek}-{zamkniete_w_kroku}"
    c.tmp.mkdir()
    try:
        cykl_rownolegly.uruchom(
            c,
            ustawienia=cykl_rownolegly.UstawieniaBiegu(
                zegar=zegar, czujka_fn=lambda _s, _k, _a, _z: ([], 0), **atrapy
            ),
        )
    finally:
        c.baza.zamknij()

    po = _wiersze_db(kat)[(625, row_id)]
    if zamkniete_w_kroku:
        assert po["triaz"] == "KANDYDAT"
        assert po["kanal"] == "greenhouse"
    else:
        assert po["kanal"] == "", "oferta z otwartym pytaniem o tryb nie może dostać kanału"
        if przypadek == "pusty_triaz":
            assert po["triaz"] == ""
        elif przypadek == "nieoceniona":
            assert po["triaz"] == NIEOCENIONA
        elif przypadek == "uciety_opis":
            assert po["triaz"] == "", "naprawa uciętego opisu nie może uruchomić triażu zarezerwowanej oferty"
        assert len(stan_atrap["odsiew_wywolania"]) == 0
        assert len(stan_atrap["kanal_wywolania"]) == 0


# --- REGUŁA 4: jedna pula zapytań do LinkedIna dla list, stron ogłoszeń i dociągania ---


@pytest.mark.parametrize("naraz", [1, 2])
def test_regula_4_jedna_pula_linkedin_dla_list_stron_ogloszen_i_dociagania(naraz):
    zegar = SterowanyZegar(0.0)
    zapisane_czasy: list[tuple[float, str]] = []
    aktywne = {"n": 0, "maks": 0}
    zamek_log = threading.Lock()
    przerwy: list[float] = []
    # Pierwsze `naraz` zapytań czeka na siebie nawzajem: dowód, że pula naprawdę wpuszcza tyle naraz (limit czasu tylko na zakleszczenie).
    start_razem = threading.Barrier(naraz, timeout=5.0)
    pierwsze = {"n": 0}

    def spij(sekundy: float) -> None:
        przerwy.append(sekundy)
        zegar.przesun(sekundy)

    regulator = cykl_kolejka.KoordynatorCyklu("c-test", na_sucho=True, zegar=zegar).zamek_linkedin
    regulator.ustaw(naraz, 3, 20)

    karta_html = """
    <li>
      <div class="base-card" data-entity-urn="urn:li:jobPosting:{jid}">
        <a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/ai-pm-{jid}">AI PM {jid}</a>
        <h3 class="base-search-card__title">Senior AI Product Manager {jid}</h3>
        <h4 class="base-search-card__subtitle">Firma {jid}</h4>
        <span class="job-search-card__location">Remote, Poland</span>
        <time datetime="2026-12-16">2026-12-16</time>
      </div>
    </li>
    """
    oferta_html = (
        '<div class="show-more-less-html__markup">' + OPIS_OK + "</div>"
    )

    class _Odp:
        def __init__(self, tresc: str, url: str):
            self._tresc = tresc.encode("utf-8")
            self._url = url

        def read(self):
            return self._tresc

        def geturl(self):
            return self._url

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def otworz_atrapa(req, timeout=30):
        url = req.full_url
        with zamek_log:
            aktywne["n"] += 1
            aktywne["maks"] = max(aktywne["maks"], aktywne["n"])
            rodzaj = "listing" if "seeMoreJobPostings" in url else "oferta"
            zapisane_czasy.append((zegar(), rodzaj))
            pierwsze["n"] += 1
            czekaj_na_innych = pierwsze["n"] <= naraz
        if czekaj_na_innych:
            start_razem.wait()
        # Symuluj krótki czas trwania żądania sieciowego (0.2 s)
        zegar.przesun(0.2)
        with zamek_log:
            aktywne["n"] -= 1
        if "seeMoreJobPostings" in url:
            if "start=0" in url:
                nr_start = 1001 if "fraza1" in url else 2001
                body = "<ul>" + "".join(karta_html.format(jid=nr_start + i) for i in range(3)) + "</ul>"
            else:
                body = ""
            return _Odp(body, url)
        return _Odp(oferta_html, url)

    http_cz = Http(odstep_s=0, otworz=otworz_atrapa, spij=spij, zegar=zegar)
    http_cz_chroniony = cykl_etap_czujka._HttpZPula(http_cz, regulator)

    http_doc = Http(odstep_s=0, otworz=otworz_atrapa, spij=spij, zegar=zegar)
    dociagacz = opisy_linkedin.Dociagacz(http=http_doc, spij=spij, limit=10, zamek=regulator)

    ust_li = {
        "tabela": 625,
        "zapytan_naraz": naraz,
        "przerwa_po_odmowie_s": 3,
        "odmow_pod_rzad": 20,
        "okno_margines_s": 3600,
        "okno_podloga_s": 3600,
        "okno_sufit_s": 86400,
        "okno_zasiew_s": 3600,
        "filtr_czasu": True,
        "max_stron_na_fraze": 2,
        "stron_bez_filtra": 1,
        "dni_bez_filtra": 7,
        "min_probka": 5,
        "prog_pustych": 0.5,
        "alarm_cisza_biegi": 5,
        "kolejnosc": ["g1"],
        "grupy": {"g1": ["fraza1", "fraza2"]},
        "wspolne": {"geoId": "105072130"},
        "filtry": {},
    }
    k = Kontekst(
        http=http_cz_chroniony,
        ust=ust_li,
        znane=set(),
        teraz=datetime.datetime(2026, 12, 16, 12, 0, tzinfo=datetime.timezone.utc),
        stan={},
        spij=spij,
    )

    bledy = []

    def bieg_czujki():
        try:
            li_zrodlo.zbierz(k)
        except Exception as e:  # noqa: BLE001
            bledy.append(e)

    def bieg_dociagacza():
        try:
            for jid in range(9001, 9007):
                dociagacz.opis({"id": jid, "Job ID": str(jid), "Job URL": f"https://www.linkedin.com/jobs/view/{jid}"})
        except Exception as e:  # noqa: BLE001
            bledy.append(e)

    t1 = threading.Thread(target=bieg_czujki)
    t2 = threading.Thread(target=bieg_dociagacza)
    t1.start()
    t2.start()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)

    assert not bledy
    assert not t1.is_alive() and not t2.is_alive()
    assert aktywne["maks"] == naraz, f"czujka i dociąganie razem: najwyżej {naraz} zapytań do LinkedIna naraz"
    assert regulator.maks_naraz == naraz
    rodzaje = {r for _, r in zapisane_czasy}
    assert rodzaje == {"listing", "oferta"}
    assert len(zapisane_czasy) >= 12
    assert przerwy == [], "po udanym zapytaniu nie ma przerwy"


# --- REGUŁA 5: pad przygotowania kroku daje temu krokowi blad, następnym zalezny, strona i koniec powstają ---


@pytest.mark.parametrize(
    "awaria,oczekiwany_blad,oczekiwane_zalezne",
    [
        ("nieczytelny_odsiew_toml", "odsiew", ("pytania_trybu", "kanal", "wymogi", "ocena", "wybor", "potok")),
        ("blad_magazynu", "czujka", ("odsiew", "pytania_trybu", "kanal", "wymogi", "ocena", "wybor", "potok")),
        ("blad_czarnej_listy", "odsiew", ("pytania_trybu", "kanal", "wymogi", "ocena", "wybor", "potok")),
        ("blad_szablonu", "odsiew", ("pytania_trybu", "kanal", "wymogi", "ocena", "wybor", "potok")),
        ("blad_modele_plik", "odsiew", ("pytania_trybu", "kanal", "wymogi", "ocena", "wybor", "potok")),
        ("blad_szablonu_wymogow", "wymogi", ("ocena", "wybor", "potok")),
    ],
)
def test_regula_5_pad_przygotowania_kroku_daje_blad_zalezny_strone_i_koniec(
    tmp_path, monkeypatch, awaria, oczekiwany_blad, oczekiwane_zalezne
):
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    kon = konfiguracja.wczytaj(str(automat_toml))
    zegar = SterowanyZegar(0.0)
    _, atrapy = _atrapy_modeli(zegar)

    if awaria == "nieczytelny_odsiew_toml":
        odsiew_toml.write_text("to nie jest poprawny = [toml\n", encoding="utf-8")
    elif awaria == "blad_magazynu":
        monkeypatch.setattr(cykl_rownolegly, "Magazyn", lambda *_a, **_k: (_ for _ in ()).throw(OSError("baza uszkodzona")))
    elif awaria == "blad_czarnej_listy":
        from odsiew import strumien_pula

        monkeypatch.setattr(strumien_pula, "firmy_blokowane", lambda: (_ for _ in ()).throw(ValueError("zepsuty json firm")))
    elif awaria == "blad_szablonu":
        monkeypatch.setattr(
            szablon_mod, "szablon_i_przyklady", lambda *_a, **_k: (_ for _ in ()).throw(OSError("brak szablonu"))
        )
    elif awaria == "blad_modele_plik":
        monkeypatch.setattr(
            konfiguracja.modele_plik, "znajdz", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("zepsuty modele.toml"))
        )
    elif awaria == "blad_szablonu_wymogow":
        monkeypatch.setattr(
            szablon_mod, "szablon_i_przyklady_wymogow", lambda *_a, **_k: (_ for _ in ()).throw(OSError("brak szablonu wymogów"))
        )

    wywolane_automat = []

    def atrapa_automat(polecenie, nazwa, _na_sucho_ok):
        wywolane_automat.append(nazwa)
        return "ok", 0, ""

    args = SimpleNamespace(
        config=str(automat_toml),
        czujka=str(czujka_toml),
        odsiew=str(odsiew_toml),
        na_sucho=False,
        portal=[],
        wymus=True,
        po_kolei=False,
    )
    dziennik_jsonl = kat / "stan" / "biegi-cyklu.jsonl"
    c = cykl.Cykl(args, kon, dziennik_jsonl)
    c.automat = atrapa_automat
    c._ustawienia_biegu = cykl_rownolegly.UstawieniaBiegu(
        zegar=zegar, czujka_fn=lambda _s, _k, _a, _z: ([], 0), **atrapy
    )

    kod = c.uruchom()

    assert kod == 1
    assert c.statusy[oczekiwany_blad] == "blad"
    for zal in oczekiwane_zalezne:
        assert c.statusy[zal] == "zalezny", f"krok {zal} powinien być zalezny przy awarii {awaria}, ma {c.statusy.get(zal)}"
    assert c.statusy["strona"] == "ok"
    assert wywolane_automat == ["strona"]

    assert dziennik_jsonl.is_file()
    linie = [json.loads(l) for l in dziennik_jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    kroki_zapisane = {w["krok"]: w for w in linie}
    assert kroki_zapisane[oczekiwany_blad]["status"] == "blad"
    assert kroki_zapisane["strona"]["status"] == "ok"
    assert kroki_zapisane["koniec"]["status"] == "blad"
    if awaria == "nieczytelny_odsiew_toml":
        assert kroki_zapisane["czujka"]["status"] == "ok"

    db = dziennik.otworz(kon["sciezki.stan_db"])
    try:
        ostatni = dziennik.ostatni_cykl(db)
        assert ostatni is not None
        assert ostatni["kroki"][oczekiwany_blad] == "blad"
        assert ostatni["kroki"]["koniec"] == "blad"
        assert ostatni["kroki"]["strona"] == "ok"
    finally:
        db.close()


def test_regula_5_kanal_uruchom_main_lapie_system_exit_z_nieczytelnego_odsiew_toml(tmp_path):
    kat, automat_toml, _, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    odsiew_toml.write_text("to nie jest poprawny = [toml\n", encoding="utf-8")
    wynik_json = tmp_path / "kanal.json"
    kod = kanal_uruchom.main(
        ["--config", str(odsiew_toml), "--config-automatu", str(automat_toml), "--wynik-json", str(wynik_json)]
    )
    assert kod == 1
    assert wynik_json.is_file()
    dane = json.loads(wynik_json.read_text(encoding="utf-8"))
    assert dane["status"] == "blad"


def _uszkodz_plik_ofert(kat: Path, kon, rodzaj: str) -> None:
    """Psuje prawdziwy plik `oferty.db`: zwykły tekst zamiast bazy albo zepsute strony danych."""
    plik = kat / "oferty.db"
    if rodzaj == "nie_jest_baza":
        plik.write_bytes(b"to nie jest baza danych SQLite\n" * 400)
        return
    mag = MagazynSqlite(kon)
    try:
        for idx in range(60):
            mag.wstaw(625, [{"tytul": f"PM {idx}", "firma": f"Firma {idx}", "url": f"https://example.test/u/{idx}",
                             "job_id": f"u-{idx}", "opis": OPIS_OK}])
    finally:
        mag.zamknij()
    with sqlite3.connect(plik) as db:
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        rozmiar = db.execute("PRAGMA page_size").fetchone()[0]
    db.close()
    for dopisek in ("-wal", "-shm"):
        Path(f"{plik}{dopisek}").unlink(missing_ok=True)
    surowe = bytearray(plik.read_bytes())
    surowe[rozmiar:] = b"\xff" * (len(surowe) - rozmiar)  # nagłówek i schemat zostają, strony z danymi są zepsute
    plik.write_bytes(bytes(surowe))


@pytest.mark.parametrize("na_sucho", [False, True])
@pytest.mark.parametrize("rodzaj", ["nie_jest_baza", "zepsute_strony", "odmowa_otwarcia"])
def test_regula_5_uszkodzony_plik_ofert_daje_blad_czujki_zalezne_strone_i_koniec(tmp_path, monkeypatch, rodzaj, na_sucho):
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    kon = konfiguracja.wczytaj(str(automat_toml))
    if rodzaj == "odmowa_otwarcia":
        (kat / "oferty.db").write_bytes(b"")

        def odmowa(*_a, **_k):
            raise sqlite3.OperationalError("unable to open database file")

        monkeypatch.setattr(cykl_rownolegly, "sqlite3", SimpleNamespace(connect=odmowa, OperationalError=sqlite3.OperationalError))
    else:
        _uszkodz_plik_ofert(kat, kon, rodzaj)
    _, atrapy = _atrapy_modeli(SterowanyZegar(0.0))
    args = SimpleNamespace(
        config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml),
        na_sucho=na_sucho, portal=[], wymus=True, po_kolei=False,
    )
    dziennik_jsonl = kat / "stan" / "biegi-cyklu.jsonl"
    c = cykl.Cykl(args, kon, dziennik_jsonl)
    wywolane = []
    c.automat = lambda _polecenie, nazwa, _na_sucho_ok: (wywolane.append(nazwa), ("ok", 0, ""))[1]
    pobrania = []
    c._ustawienia_biegu = cykl_rownolegly.UstawieniaBiegu(
        czujka_fn=lambda *_a: (pobrania.append(1), ([], 0))[1], **atrapy
    )

    assert c.uruchom() == 1

    assert c.statusy["czujka"] == "blad"
    for zal in ("odsiew", "pytania_trybu", "kanal", "wymogi", "ocena", "wybor", "potok"):
        assert c.statusy[zal] == "zalezny", zal
    assert c.statusy["strona"] == "ok"
    assert wywolane == ["strona"]
    assert not pobrania, "pobieranie nie rusza, gdy nie ma gdzie zapisać ofert"
    if na_sucho:
        assert not dziennik_jsonl.exists()
        return
    wiersze = {w["krok"]: w for w in map(json.loads, dziennik_jsonl.read_text(encoding="utf-8").splitlines())}
    assert wiersze["czujka"]["status"] == "blad"
    assert wiersze["koniec"]["status"] == "blad"
    assert "Error" in wiersze["czujka"]["uwagi"]


def test_regula_5_plik_ofert_bez_tabeli_to_pierwszy_bieg_a_nie_awaria(tmp_path):
    kat, automat_toml, _, _ = _przygotuj_srodowisko(tmp_path)
    (kat / "oferty.db").write_bytes(b"")
    assert cykl_rownolegly._max_id_w_bazie(konfiguracja.wczytaj(str(automat_toml))) == {}


def test_regula_5_blad_sqlite_w_kroku_po_kolei_daje_blad_i_zalezny(tmp_path):
    kat, automat_toml, czujka_toml, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    kon = konfiguracja.wczytaj(str(automat_toml))
    args = SimpleNamespace(config=str(automat_toml), czujka=str(czujka_toml), odsiew=str(odsiew_toml), na_sucho=True)
    c = cykl.Cykl(args, kon, kat / "stan" / "biegi-cyklu.jsonl")

    def praca():
        raise sqlite3.DatabaseError("database disk image is malformed")

    c.krok("odsiew", praca)
    c.krok("kanal", lambda: ("ok", 0, ""))
    assert c.statusy == {"odsiew": "blad", "kanal": "zalezny"}


def test_regula_3_kanal_po_kolei_pomija_oferte_z_otwartym_pytaniem(tmp_path, monkeypatch):
    _, automat_toml, _, odsiew_toml = _przygotuj_srodowisko(tmp_path)
    kon = konfiguracja.wczytaj(str(automat_toml))
    mag = MagazynSqlite(kon)
    try:
        for idx in (1, 2):
            mag.wstaw(625, [{"tytul": f"Senior AI PM {idx}", "firma": f"Firma {idx}", "url": f"https://example.test/p/{idx}",
                             "job_id": f"p-{idx}", "opis": OPIS_OK, "posted": datetime.date.today().isoformat(),
                             "pobrano": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}])
        id_ofert = {w["job_id"]: w["id"] for w in _wiersze_db(tmp_path / "inst").values()}
        mag.zapisz_odsiew(625, [
            {"id": i, "Triaż": "KANDYDAT", "Powód odsiewu": "ok",
             skrypt_zapis.POLE: json.dumps({"status": skrypt_zapis.W_GRZE, "odsiew": []})}
            for i in id_ofert.values()
        ])
    finally:
        mag.zamknij()
    _utworz_otwarte_pytanie_trybu(tmp_path / "inst", kon, 625, id_ofert["p-1"])
    zbadane = []
    monkeypatch.setattr(kanal_uruchom.logowanie_chatgpt, "wylogowany", lambda *_a: False)
    monkeypatch.setattr(
        kanal_uruchom.zwiad, "kanal_recon",
        lambda o: (zbadane.append(o["id"]), {"zyje": True, "ats": "greenhouse", "kanal_url": "https://example.test/k", "geo": "OK"})[1],
    )
    assert kanal_uruchom.main(["--config", str(odsiew_toml), "--config-automatu", str(automat_toml)]) == 0
    assert zbadane == [id_ofert["p-2"]]
