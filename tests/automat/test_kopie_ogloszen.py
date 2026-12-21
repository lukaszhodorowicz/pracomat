"""Testy współdzielenia wyników kopii tego samego ogłoszenia (cv-match-229).

Wszystkie dane zmyślone, atrapy modeli i synchronizacja zdarzeniami w procesie testu (bez spania i bez sieci).
"""

from __future__ import annotations

import datetime
import json
import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from automat import (
    cykl as cykl_mod,
    cykl_rownolegly,
    dziennik as dziennik_mod,
    konfiguracja,
    oferta_historia,
    ponow_triaz,
    stan as st,
)
from automat.magazyn_sqlite import MagazynSqlite
from odsiew import (
    dopasowanie_magazyn as dop_zapis,
    kanal_uruchom,
    kopie,
    koszty,
    model_krok,
    ocena_uruchom,
    przebieg,
    raport,
    skrypt_zapis,
    uruchom as odsiew_uruchom,
    ustawienia as ust,
    wymogi_magazyn,
    wymogi_uruchom,
    zwiad,
)
from odsiew.model_pol import klient, szablon as szablon_mod
from odsiew.oferta_rekord import POLE_OFERTA_POLA, spakuj_pola


@pytest.fixture(autouse=True)
def _bez_sieci_raportow(monkeypatch):
    """Wyłącza sieć NBP i powiadomienia raportu w szybkich testach jednostkowych."""
    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))
    monkeypatch.setattr(raport, "powiadom", lambda *a, **kw: None)
    monkeypatch.setattr(raport, "wyslij_alarm_ai", lambda *a, **kw: None)

OPIS_BAZOWY = (
    "Szukamy osoby do rozwijania procesów i projektów cyfrowych w zespole produktowym. "
    "Współpraca B2B lub umowa o pracę z zespołem w Polsce. "
    "Wymagania kluczowe: doświadczenie w projektowaniu procesów oraz narzędziach analitycznych. "
    "Praca w trybie zdalnym albo elastycznym w zależności od potrzeb zespołu. "
    * 4
)


def _zbuduj_srodowisko(tmp_path: Path, oferty_poczatkowe: list[dict] | None = None):
    """Tworzy pełne izolowane środowisko (automat.toml, odsiew.toml, modele.toml, koszyki, oferty.db)."""
    kat = tmp_path / "konto"
    kat.mkdir(parents=True, exist_ok=True)
    dane = kat / "dane"
    (dane / "baza-nowa" / "00-rdzen").mkdir(parents=True, exist_ok=True)
    (dane / "baza-nowa" / "00-rdzen" / "profil.md").write_text(
        "- Specjalista automatyzacji i produktów AI.\n", encoding="utf-8"
    )
    koszyki_kat = dane / "koszyki"
    koszyki_kat.mkdir(parents=True, exist_ok=True)
    (koszyki_kat / "katalog.json").write_text(
        json.dumps({"zatwierdzony": "2026-12-16", "koszyki": [{"koszyk": "Produkt AI", "opis": "Produkty AI"}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    (koszyki_kat / "zdania.json").write_text(
        json.dumps([{"nr": 1, "klucz": "z1", "tekst": "Wdrażam automatyzacje marketingu i rozwiązania AI."}], ensure_ascii=False),
        encoding="utf-8",
    )
    (koszyki_kat / "koszyki.json").write_text(
        json.dumps(
            {
                "skrot_zdan": "v1-kopie",
                "koszyki": [{"nr": 1, "nazwa": "Produkt AI", "opis": "Produkty AI", "zdania": [1]}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (kat / "systemy.toml").write_text('[greenhouse]\ndomeny = ["greenhouse.io"]\nwymaga_logowania = false\n', encoding="utf-8")
    (kat / "modele.toml").write_text(
        '[model]\ndostawca = "claude-cli"\nmodel = "claude-sonnet-5-5"\n'
        '[model_pol]\nadres = "http://127.0.0.1:18904"\nlimit_czasu_s = 60\n',
        encoding="utf-8",
    )
    (kat / "kandydat.toml").write_text(
        'kraj = "Polska"\nkraj_kod = "PL"\n'
        '[preferencje]\ntryb_pracy = ["zdalna"]\nforma_umowy = ["B2B", "UoP"]\nprog_stawki = 0\n',
        encoding="utf-8",
    )
    oferty_db = kat / "oferty.db"
    stan_db = kat / "stan.db"
    odsiew_toml = kat / "odsiew.toml"
    odsiew_toml.write_text(
        f'magazyn = "sqlite"\nnarzedzia_bez_odrzutu = ["n8n"]\n'
        f'[sqlite]\nplik = "{oferty_db}"\ntabele = [625]\n'
        f'[sciezki]\ndane = "{dane}"\nkatalog = "{kat / "odsiew"}"\n',
        encoding="utf-8",
    )
    automat_toml = kat / "automat.toml"
    automat_toml.write_text(
        f'poziom = 1\nmagazyn = "sqlite"\nokno_dni = 7\n'
        f'[sqlite]\nplik = "{oferty_db}"\ntabele = [625]\n'
        f'[sciezki]\nrepo = "{Path(__file__).resolve().parents[2]}"\n'
        f'stan_db = "{stan_db}"\ndane = "{dane}"\nwyniki = "{kat / "wyniki"}"\n'
        f'odsiew = "{odsiew_toml}"\nczujka = "{kat / "czujka.toml"}"\n'
        f'dziennik = "{kat / "biegi-cyklu.jsonl"}"\n'
        f'[strona]\nbind = "127.0.0.1"\nport = 8898\ntoken = "testowy-token-0123456789-abcdef"\n',
        encoding="utf-8",
    )
    (kat / "czujka.toml").write_text(
        f'magazyn = "sqlite"\n[sqlite]\nplik = "{oferty_db}"\ntabele = [625]\n'
        f'stan_plik = "{kat / "czujka-stan.json"}"\n',
        encoding="utf-8",
    )
    kon = konfiguracja.wczytaj(str(automat_toml))
    mag = MagazynSqlite(kon)
    if oferty_poczatkowe:
        mag.wstaw(625, oferty_poczatkowe, zachowaj_id=True)
    else:
        mag.wstaw(625, [], zachowaj_id=True)
    mag.zamknij()
    st.Stan(stan_db).zamknij()
    return kat, kon, automat_toml, odsiew_toml, oferty_db, stan_db


def _oferta_baza(
    nr: int,
    *,
    firma: str = "Syntetyczna Spółka",
    tytul: str = "Konsultant Wdrożeń Cyfrowych",
    lokalizacja: str = "Warszawa, Polska",
    opis: str = OPIS_BAZOWY,
    work_mode: str = "",
    salary: str = "",
    url: str | None = None,
    pobrano: str | None = None,
) -> dict:
    teraz = pobrano or datetime.datetime.now(datetime.timezone.utc).isoformat()
    return {
        "id": nr,
        "tytul": tytul,
        "firma": firma,
        "lokalizacja": lokalizacja,
        "opis": opis,
        "work_mode": work_mode,
        "salary": salary,
        "url": url or f"https://oferty.example.test/job/{nr}",
        "job_id": f"syn-{nr}",
        "posted": datetime.date.today().isoformat(),
        "pobrano": teraz,
        "zrodlo": "czujka:linkedin",
    }


def _oferta_pola_wiersza(o: dict) -> str:
    return spakuj_pola({
        "tytul": o["tytul"],
        "firma": o["firma"],
        "lokalizacja": o.get("lokalizacja", ""),
        "wymagana_lokalizacja_kandydata": o.get("wymagana_lokalizacja_kandydata", ""),
        "tryb_z_portalu": o.get("work_mode", ""),
        "metoda_pobrania": "test",
    })


def _ustaw_oferta_pola(oferty_db: Path, wiersze: list[dict]) -> None:
    db = sqlite3.connect(str(oferty_db))
    try:
        for o in wiersze:
            db.execute(
                "UPDATE oferty SET oferta_pola = ? WHERE tab = 625 AND id = ?",
                (_oferta_pola_wiersza(o), o["id"]),
            )
        db.commit()
    finally:
        db.close()


def _atrapy_cyklu(
    *,
    licznik: dict,
    odp_model: dict | None = None,
    odp_wymogi: dict | None = None,
    odp_kanal: dict | None = None,
    odp_ocena: dict | None = None,
    czujka_oferty: list[dict] | None = None,
    model_nazwa: str = "nuextract-test",
    kanal_awaria: bool = False,
    ocena_blad: bool = False,
):
    """Buduje UstawieniaBiegu z licznikami wywołań dla wszystkich 4 kroków."""
    model_json = json.dumps(
        odp_model
        if odp_model is not None
        else {
            "work_mode": "zdalna",
            "work_mode_quote": "Praca w trybie zdalnym",
            "candidate_allowed_countries": ["PL"],
            "contract_type": ["B2B"],
            "salary": [],
            "obszar_roli": "wdrażanie AI i agenci AI",
        },
        ensure_ascii=False,
    )
    wymogi_json = json.dumps(
        odp_wymogi
        if odp_wymogi is not None
        else {
            "required_qualifications": ["doświadczenie w projektowaniu procesów oraz narzędziach analitycznych"],
            "nice_to_have_qualifications": [],
        },
        ensure_ascii=False,
    )

    def czujka_fn(sesja, kon, a, zegar):
        return [], 0

    def model_odsiew(prompt, sciezka=None):
        licznik["model"] = licznik.get("model", 0) + 1
        return {"content": model_json, "completion_probabilities": [], "timings": {}, "model": model_nazwa}

    def rozgrzej_odsiew(przedrostek):
        licznik["rozgrzej_odsiew"] = licznik.get("rozgrzej_odsiew", 0) + 1
        return {"content": "{", "timings": {}, "model": model_nazwa}

    def model_wymogi(prompt, model_pol, *, rozgrzewka=False):
        if rozgrzewka:
            licznik["rozgrzej_wymogi"] = licznik.get("rozgrzej_wymogi", 0) + 1
            return {"content": "{", "timings": {}, "model": model_nazwa}
        licznik["wymogi"] = licznik.get("wymogi", 0) + 1
        return {"content": wymogi_json, "completion_probabilities": [], "timings": {}, "model": model_nazwa}

    def zwiad_kanalu(o):
        licznik["kanal"] = licznik.get("kanal", 0) + 1
        if kanal_awaria:
            return None
        if odp_kanal is not None:
            return dict(odp_kanal)
        return {
            "id": o["id"],
            "zyje": True,
            "ats": "Greenhouse",
            "kanal_url": f"https://boards.greenhouse.io/syn/jobs/{o['id']}",
            "geo": "OK_PL",
            "dowody": ["HTTP 200"],
            "uwagi": "",
        }

    def ocen_wymogi(wymogi, koszyki, katalog, model, **kw):
        licznik["ocena"] = licznik.get("ocena", 0) + 1
        if ocena_blad:
            raise ocena_uruchom.BladOceny("błąd oceny testowy")
        if odp_ocena is not None:
            return dict(odp_ocena)
        return {
            "procent": 100,
            "liczby": {"✅": len(wymogi), "⚠️": 0, "❌": 0, "➖": 0},
            "oceny": [{"nr": i, "koszyk": "01-produkt-ai.json", "ocena": "✅"} for i in range(1, len(wymogi) + 1)],
        }

    return cykl_rownolegly.UstawieniaBiegu(
        rownolegle=False,
        czujka_fn=czujka_fn,
        pytania_trybu_fn=lambda _kon, _mag: {"przed": 0, "zamkniete": 0, "zostaje": 0},
        strona_fn=lambda _url: None,
        model_odsiew=model_odsiew,
        rozgrzej_odsiew=rozgrzej_odsiew,
        model_wymogi=model_wymogi,
        parametry_serwera=lambda _mp: (model_nazwa, 16384),
        licz_tokeny=lambda _p, _mp: 200,
        zwiad_kanalu=zwiad_kanalu,
        ocen_wymogi=ocen_wymogi,
        wyrownaj_koszyki=lambda _kon, _dane, brama=None: {"dopisane": 0, "blad": ""},
        wykonaj_ponowne=lambda *a, **kw: {"status": "ok", "ponowione_oferty": 0, "poprawione_oferty": 0, "poprawione_wymogi": 0},
    )


def _uruchom_cykl_faza1(automat_toml: Path, ust_b: cykl_rownolegly.UstawieniaBiegu):
    kat = automat_toml.parent
    kon = konfiguracja.wczytaj(str(automat_toml))
    a = SimpleNamespace(
        config=str(automat_toml),
        czujka=str(kat / "czujka.toml"),
        odsiew=str(kat / "odsiew.toml"),
        na_sucho=False,
        portal=[],
        wymus=True,
        po_kolei=False,
    )
    cykl = cykl_mod.Cykl(a, kon, kat / "biegi-cyklu.jsonl")
    cykl.tmp = kat / "tmp"
    cykl.tmp.mkdir(exist_ok=True)
    try:
        wyniki = cykl_rownolegly.uruchom(cykl, ustawienia=ust_b)
    finally:
        if hasattr(cykl, "baza_dziennika") and cykl.baza_dziennika is not None:
            cykl.baza_dziennika.zamknij()
    return wyniki


def _wiersze_db(oferty_db: Path) -> dict[int, dict]:
    db = sqlite3.connect(str(oferty_db))
    db.row_factory = sqlite3.Row
    try:
        return {int(r["id"]): dict(r) for r in db.execute("SELECT * FROM oferty ORDER BY id")}
    finally:
        db.close()


def test_szesc_kopii_w_szesciu_miastach_jedno_wywolanie_i_szesc_pelnych_wynikow(tmp_path):
    """Sześć kopii w 6 miastach: 1 wywołanie na każdy z 4 kroków, 6 pełnych wyników, historia i Dziennik; 7. kopia w kolejnym cyklu = 0 wywołań."""
    miasta = [
        "Warszawa, Polska",
        "Kraków, Polska",
        "Wrocław, Polska",
        "Gdańsk, Polska",
        "Poznań, Polska",
        "Łódź, Polska",
    ]
    oferty = [
        _oferta_baza(
            i,
            lokalizacja=miasto,
            # różne odstępy i wielkość liter tej samej treści — nadal kopia
            opis=OPIS_BAZOWY if i == 1 else f"  {OPIS_BAZOWY.upper().replace(' ', '  ')}  ",
        )
        for i, miasto in enumerate(miasta, 1)
    ]
    kat, kon, automat_toml, _ods, oferty_db, stan_db = _zbuduj_srodowisko(tmp_path, oferty)
    _ustaw_oferta_pola(oferty_db, oferty)

    licznik: dict[str, int] = {}
    wyniki = _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik=licznik))

    assert licznik == {
        "rozgrzej_odsiew": 1,
        "model": 1,
        "kanal": 1,
        "rozgrzej_wymogi": 1,
        "wymogi": 1,
        "ocena": 1,
    }

    wiersze = _wiersze_db(oferty_db)
    assert len(wiersze) == 6
    for i in range(1, 7):
        w = wiersze[i]
        assert w["triaz"] == "KANDYDAT"
        assert w["kanal"] == "Greenhouse"
        assert w["kanal_url"] == "https://boards.greenhouse.io/syn/jobs/1"
        wym = json.loads(w["wymogi"])
        assert wym["stan"] == "ok"
        assert len(wym["kluczowe"]) == 1
        dop = json.loads(w["Dopasowanie wymogów"])
        assert dop["stan"] == "ok"
        assert dop["procent"] == 100
        assert "100%" in w["ocena_wstepna"]

    # Historia oferty (decyzje + karta HTML) zawiera dokładnie jedno zdanie o kopii dla ofert 2..6 i żadnego dla 1
    s = st.Stan(stan_db)
    try:
        assert not [d for d in s.decyzje_oferty(625, 1) if d["akcja"] == kopie.AKCJA_HISTORII]
        for i in range(2, 7):
            wpisy = [d for d in s.decyzje_oferty(625, i) if d["akcja"] == kopie.AKCJA_HISTORII]
            assert len(wpisy) == 1
            assert wpisy[0]["powod"] == "Wynik wzięty z tego samego ogłoszenia: 625/1"
            html_os = oferta_historia._os_czasu(s.decyzje_oferty(625, i), {"pobrano": ""})
            assert html_os.count("Wynik wzięty z tego samego ogłoszenia: 625/1") == 1
    finally:
        s.zamknij()

    # Dziennik (podsumowanie każdego z 4 kroków) podaje liczbę ofert z gotowego wyniku i zdanie ze źródłem
    for krok in ("odsiew", "kanal", "wymogi", "ocena"):
        uwagi = wyniki[krok][2]
        assert "5" in uwagi, (krok, uwagi)
        assert "Wynik wzięty z tego samego ogłoszenia: 625/1" in uwagi, (krok, uwagi)

    # Kolejny cykl z 7. kopią w 7. mieście: 0 wywołań modeli i zwiadu!
    siodma = _oferta_baza(7, lokalizacja="Szczecin, Polska")
    mag = MagazynSqlite(kon)
    mag.wstaw(625, [siodma], zachowaj_id=True)
    mag.zamknij()
    _ustaw_oferta_pola(oferty_db, [siodma])

    licznik2: dict[str, int] = {}
    wyniki2 = _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik=licznik2))
    assert licznik2 == {}
    w7 = _wiersze_db(oferty_db)[7]
    assert w7["triaz"] == "KANDYDAT"
    assert w7["kanal"] == "Greenhouse"
    assert json.loads(w7["wymogi"])["stan"] == "ok"
    assert json.loads(w7["Dopasowanie wymogów"])["procent"] == 100
    assert "Wynik wzięty z tego samego ogłoszenia: 625/1" in wyniki2["odsiew"][2]


def test_kopia_w_kraju_spoza_ustawien_odpada_i_odwrotnie(tmp_path):
    """Kryteria zależne od danych oferty liczą się osobno: kopia w złym kraju odpada mimo że pierwsza przeszła, i odwrotnie."""
    opis_bez_trybu = (
        "Szukamy osoby do rozwijania procesów i projektów cyfrowych w zespole produktowym. "
        "Współpraca B2B lub umowa o pracę z zespołem. "
        "Wymagania kluczowe: doświadczenie w projektowaniu procesów oraz narzędziach analitycznych. "
        * 4
    )
    o1 = _oferta_baza(1, lokalizacja="Warszawa, Polska")
    o2 = _oferta_baza(2, lokalizacja="Austin, USA")
    o2["wymagana_lokalizacja_kandydata"] = "USA"
    # Odwrotnie: 3 odpada przez tryb z portalu (stacjonarna), 4 przechodzi (zdalna) i liczy się modelem
    o3 = _oferta_baza(3, firma="Druga Spółka", tytul="Konsultant Procesów", lokalizacja="Warszawa, Polska", opis=opis_bez_trybu, work_mode="praca stacjonarna")
    o4 = _oferta_baza(4, firma="Druga Spółka", tytul="Konsultant Procesów", lokalizacja="Kraków, Polska", opis=opis_bez_trybu, work_mode="praca zdalna")
    oferty = [o1, o2, o3, o4]
    _kat, _kon, automat_toml, _ods, oferty_db, _stan_db = _zbuduj_srodowisko(tmp_path, oferty)
    _ustaw_oferta_pola(oferty_db, oferty)

    licznik: dict[str, int] = {}
    _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik=licznik))

    w = _wiersze_db(oferty_db)
    assert w[1]["triaz"] == "KANDYDAT"
    assert w[2]["triaz"] == "ODRZUC"
    assert w[2]["status_aplikacji"].startswith("ODRZUCONE")
    assert w[3]["triaz"] == "ODRZUC"
    assert w[3]["status_aplikacji"].startswith("ODRZUCONE")
    assert w[4]["triaz"] == "KANDYDAT"
    assert json.loads(w[4]["Dopasowanie wymogów"])["procent"] == 100
    # Model odsiewu wywołany 2 razy: raz dla grupy 1 (oferta 1) i raz dla grupy 2 (oferta 4, bo 3 odpadła w skrypcie)
    assert licznik["model"] == 2
    assert licznik["wymogi"] == 2
    assert licznik["kanal"] == 2
    assert licznik["ocena"] == 2


def test_tresc_rozna_o_jedno_zdanie_liczy_sie_osobno(tmp_path):
    """Podobna, ale nieidentyczna treść (różna o jedno zdanie) nie jest kopią i liczy się osobno."""
    oferty = [
        _oferta_baza(1, lokalizacja="Warszawa, Polska", opis=OPIS_BAZOWY),
        _oferta_baza(2, lokalizacja="Kraków, Polska", opis=OPIS_BAZOWY + " Dodatkowe wymaganie: znajomość SQL."),
    ]
    _kat, _kon, automat_toml, _ods, oferty_db, _stan_db = _zbuduj_srodowisko(tmp_path, oferty)
    _ustaw_oferta_pola(oferty_db, oferty)

    licznik: dict[str, int] = {}
    _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik=licznik))

    assert licznik["model"] == 2
    assert licznik["kanal"] == 2
    assert licznik["wymogi"] == 2
    assert licznik["ocena"] == 2


def test_blad_przy_pierwszej_kopii_nie_przechodzi_na_druga(tmp_path, monkeypatch):
    """Błąd modelu / nieczytelny JSON przy pierwszej kopii nie przenosi się na drugą: druga liczy się normalnie."""
    # 1) Odsiew modelem: pierwsza kopia dostaje nieczytelny JSON, druga dostaje poprawny JSON i wywołuje model
    _kat, kon, _aut, odsiew_toml, oferty_db, _stan = _zbuduj_srodowisko(tmp_path)
    ust.wczytaj(str(odsiew_toml), sciezka_automatu=str(_aut))
    odpowiedzi = iter([
        {"content": "to nie jest json", "completion_probabilities": [], "timings": {}},
        {
            "content": json.dumps({
                "work_mode": "remote",
                "work_mode_quote": "Praca w trybie zdalnym",
                "candidate_allowed_countries": ["PL"],
                "contract_type": ["B2B"],
                "salary": [],
                "obszar_roli": "wdrażanie AI i agenci AI",
            }, ensure_ascii=False),
            "completion_probabilities": [],
            "timings": {},
        },
    ])
    wywolania_model = []
    monkeypatch.setattr(klient, "rozgrzej", lambda p, sciezka=None: {"content": "{", "timings": {}})
    monkeypatch.setattr(klient, "zapytaj", lambda p, sciezka=None: (wywolania_model.append(1), next(odpowiedzi))[1])

    def _wiersz_po_skrypcie(nr, miasto):
        w = {
            "id": nr,
            "Company": "Syntetyczna Spółka",
            "Job Title": "Specjalista Automatyzacji AI",
            "Location": miasto,
            "Job Description": OPIS_BAZOWY,
            "odsiew_skryptem": json.dumps({
                "status": "w grze",
                "odsiew": [{"kryterium": "stanowisko", "decyzja": "nie wiem", "powod": "brak", "cytat": "", "krok": 7}],
            }),
        }
        return w

    w1, w2 = _wiersz_po_skrypcie(1, "Warszawa"), _wiersz_po_skrypcie(2, "Kraków")
    wyn = model_krok.krok_modelu([w1, w2], ust, tab=625, katalog_stanu="")
    assert len(wywolania_model) == 2
    assert skrypt_zapis.odczytaj(wyn.wpisy[1])["model"].get("blad")
    assert not skrypt_zapis.odczytaj(wyn.wpisy[2])["model"].get("blad")
    assert skrypt_zapis.odczytaj(wyn.wpisy[2])["model"]["wartosci"]["obszar_roli"] == "wdrażanie AI i agenci AI"

    # 2) Wymogi: pierwsza kopia ma stan blad_odpowiedzi, druga liczy się normalnie
    mag = MagazynSqlite(kon)
    o1 = _oferta_baza(10, lokalizacja="Warszawa, Polska")
    o2 = _oferta_baza(11, lokalizacja="Kraków, Polska")
    mag.wstaw(625, [o1, o2], zachowaj_id=True)
    _ustaw_oferta_pola(oferty_db, [o1, o2])
    ok_odsiew = json.dumps({"status": "w grze", "odsiew": [{"kryterium": "stanowisko", "decyzja": "przechodzi", "powod": "ok", "cytat": "", "krok": "model"}]})
    mag.zapisz_odsiew(625, [
        {"id": 10, "Triaż": "KANDYDAT", "odsiew_skryptem": ok_odsiew},
        {"id": 11, "Triaż": "KANDYDAT", "odsiew_skryptem": ok_odsiew},
    ])
    wym_odp = iter([
        {"content": "zepsuty json", "timings": {}, "model": "m1"},
        {"content": "zepsuty json", "timings": {}, "model": "m1"},
        {"content": json.dumps({"required_qualifications": ["doświadczenie w projektowaniu procesów oraz narzędziach analitycznych"], "nice_to_have_qualifications": []}), "timings": {}, "model": "m1"},
    ])
    wym_calls = []

    def fake_gen(prompt, mp, rozgrzewka=False):
        if rozgrzewka:
            return {"content": "{", "timings": {}, "model": "m1"}
        wym_calls.append(1)
        return next(wym_odp)

    monkeypatch.setattr(klient, "parametry_serwera", lambda mp: ("m1", 16384))
    monkeypatch.setattr(klient, "licz_tokeny", lambda p, mp: 100)
    monkeypatch.setattr(klient, "generuj", fake_gen)
    status, _kod, _uw = wymogi_uruchom.bieg(mag, [625], potok=kon["potok"])
    mag.zamknij()
    assert status == "ostrzezenie"
    assert len(wym_calls) == 3  # 2 próby dla 10 (błąd) + 1 próba dla 11 (sukces)
    wdb = _wiersze_db(oferty_db)
    assert json.loads(wdb[10]["wymogi"])["stan"] == "blad_odpowiedzi"
    assert json.loads(wdb[11]["wymogi"])["stan"] == "ok"


def test_zmiana_szablonu_modelu_ustawien_i_koszykow_uniewaznia_gotowy_wynik(tmp_path, monkeypatch):
    """Zmiana szablonu pytania, modelu, ustawień odsiewu lub wersji koszyków powoduje ponowne liczenie."""
    o1 = _oferta_baza(1, lokalizacja="Warszawa, Polska")
    kat, kon, automat_toml, odsiew_toml, oferty_db, _stan_db = _zbuduj_srodowisko(tmp_path, [o1])
    _ustaw_oferta_pola(oferty_db, [o1])

    licznik1: dict[str, int] = {}
    _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik=licznik1))
    assert licznik1["model"] == 1 and licznik1["wymogi"] == 1 and licznik1["ocena"] == 1

    # Zmiana szablonu pytania modelu odsiewu i wymogów -> druga kopia MUSI wywołać model
    o2 = _oferta_baza(2, lokalizacja="Kraków, Polska")
    mag = MagazynSqlite(kon)
    mag.wstaw(625, [o2], zachowaj_id=True)
    mag.zamknij()
    _ustaw_oferta_pola(oferty_db, [o2])

    oryg_szablon_ods = szablon_mod.szablon_i_przyklady
    oryg_szablon_wym = szablon_mod.szablon_i_przyklady_wymogow

    def zmieniony_ods(u=ust):
        s, p = oryg_szablon_ods(u)
        return {**s, "extra_pole": "string"}, p

    def zmieniony_wym():
        s, p = oryg_szablon_wym()
        return {**s, "extra_wym": ["string"]}, p

    monkeypatch.setattr(szablon_mod, "szablon_i_przyklady", zmieniony_ods)
    monkeypatch.setattr(szablon_mod, "szablon_i_przyklady_wymogow", zmieniony_wym)

    # Zmiana wersji koszyków -> procent nie bierze się z kopii 1
    koszyki_plik = kat / "dane" / "koszyki" / "koszyki.json"
    kd = json.loads(koszyki_plik.read_text(encoding="utf-8"))
    kd["skrot_zdan"] = "v2-zmieniona"
    koszyki_plik.write_text(json.dumps(kd, ensure_ascii=False), encoding="utf-8")

    licznik2: dict[str, int] = {}
    _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik=licznik2))
    assert licznik2["model"] == 1
    assert licznik2["wymogi"] == 1
    assert licznik2["ocena"] == 1
    assert json.loads(_wiersze_db(oferty_db)[2]["Dopasowanie wymogów"])["wersja_koszykow"] == "v2-zmieniona"


def test_rownoczesne_kopie_druga_czeka_na_wynik_pierwszej(tmp_path):
    """Gdy dwie kopie trafiają do kroku równocześnie, druga czeka na pierwszą i bierze jej wynik (1 wywołanie)."""
    o1 = _oferta_baza(1, lokalizacja="Warszawa, Polska")
    o2 = _oferta_baza(2, lokalizacja="Kraków, Polska")
    _kat, kon, automat_toml, odsiew_toml, oferty_db, _stan_db = _zbuduj_srodowisko(tmp_path, [o1, o2])
    _ustaw_oferta_pola(oferty_db, [o1, o2])
    ust.wczytaj(str(odsiew_toml), sciezka_automatu=str(automat_toml))
    ok_odsiew = json.dumps({"status": "w grze", "odsiew": [{"kryterium": "stanowisko", "decyzja": "przechodzi", "powod": "ok", "cytat": "", "krok": "model"}]})
    mag = MagazynSqlite(kon)
    mag.zapisz_odsiew(625, [
        {"id": 1, "Triaż": "KANDYDAT", "odsiew_skryptem": ok_odsiew},
        {"id": 2, "Triaż": "KANDYDAT", "odsiew_skryptem": ok_odsiew},
    ])

    weszla_pierwsza = threading.Event()
    pusc_pierwsza = threading.Event()
    wywolania = []
    koord_kopii = kopie.KoordynatorKopii()

    def powolny_zwiad(o):
        wywolania.append(o["id"])
        weszla_pierwsza.set()
        assert pusc_pierwsza.wait(timeout=5.0)
        return {
            "id": o["id"],
            "zyje": True,
            "ats": "Ashby",
            "kanal_url": "https://jobs.ashbyhq.com/syn/1",
            "geo": "OK_PL",
            "dowody": ["HTTP 200"],
            "uwagi": "",
        }

    wiersze = {r["id"]: r for r in mag.wiersze_odsiewu(625)}
    wyniki_w = {}

    def pracuj(oid):
        wyniki_w[oid] = kanal_uruchom.szukaj_kanalu_oferty(
            mag, 625, wiersze[oid], zwiad_fn=powolny_zwiad, koordynator_kopii=koord_kopii, tabele=kon.tabele
        )

    t1 = threading.Thread(target=pracuj, args=(1,))
    t2 = threading.Thread(target=pracuj, args=(2,))
    t1.start()
    assert weszla_pierwsza.wait(timeout=5.0)
    t2.start()
    # Wątek 2 musi czekać na wątek 1, więc nie zwiększy licznika wywołań
    pusc_pierwsza.set()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)
    mag.zamknij()

    assert len(wywolania) == 1
    wdb = _wiersze_db(oferty_db)
    assert wdb[1]["kanal"] == "Ashby"
    assert wdb[2]["kanal"] == "Ashby"
    assert wdb[2]["kanal_url"] == "https://jobs.ashbyhq.com/syn/1"
    assert wyniki_w[2][0] == "z_kopii"


@pytest.mark.parametrize(
    "wariant",
    [
        "skopiowany_model_przerwanie_przed_ocena",
        "skopiowane_wymogi_przerwanie_przed_ocena",
        "skopiowany_model_i_wymogi_przerwanie_przed_ocena",
        "skopiowany_model_i_wymogi_po_bledzie_oceny",
        "skopiowany_model_i_wymogi_po_nieudanym_kanale_nieoceniona",
        "skopiowany_model_i_wymogi_po_zwiad_padl",
    ],
)
def test_ocen_ponownie_wywoluje_model_bez_brania_wyniku_kopii(tmp_path, monkeypatch, wariant):
    """„Oceń ponownie” drogą z panelu (filtry `ponow_triaz_wynik`, bez ręcznego czyszczenia) nie zostawia wyników kopii."""
    o1 = _oferta_baza(1, lokalizacja="Warszawa, Polska")
    o2 = _oferta_baza(2, lokalizacja="Kraków, Polska")
    kat, kon, automat_toml, odsiew_toml, oferty_db, stan_db = _zbuduj_srodowisko(tmp_path, [o1, o2])
    _ustaw_oferta_pola(oferty_db, [o1, o2])

    # Sprawdź, że polecenia panelowego „Oceń ponownie” zawsze mają flagę --bez-kopii
    plik_id = tmp_path / "id.json"
    wyn_json = tmp_path / "wyn.json"
    assert "--bez-kopii" in ponow_triaz.polecenie(kon, plik_id)
    assert "--bez-kopii" in ponow_triaz.polecenie_wymogi(kon, plik_id, wyn_json)
    assert "--bez-kopii" in ponow_triaz.polecenie_ocena(kon, plik_id, wyn_json)

    # Krok 1: normalny cykl liczy ofertę 1 i kopiuje wyniki na ofertę 2
    licznik1: dict[str, int] = {}
    _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik=licznik1))
    assert licznik1["model"] == 1 and licznik1["wymogi"] == 1 and licznik1["ocena"] == 1

    # Przygotuj stan oferty 2 jak po rzeczywistym przerwaniu / błędzie / awarii (bez czyszczenia skopiowanych pól, które mają się przeliczyć!)
    w2 = _wiersze_db(oferty_db)[2]
    ods_skrypt = json.loads(w2["odsiew_skryptem"])
    wym_json = json.loads(w2["wymogi"])
    assert ods_skrypt["model"]["skopiowano_z"] == "625/1"
    assert wym_json["skopiowano_z"] == "625/1"

    db = sqlite3.connect(str(oferty_db))
    try:
        if wariant == "skopiowany_model_przerwanie_przed_ocena":
            # Odczyt pól skopiowany, wymogi własne (bez skopiowano_z), brak procentu (przerwane przed oceną)
            wym_json.pop("skopiowano_z", None)
            ods_skrypt.pop("kanal", None)
            db.execute(
                'UPDATE oferty SET odsiew_skryptem = ?, wymogi = ?, "Dopasowanie wymogów" = "", ocena_wstepna = "" WHERE tab = 625 AND id = 2',
                (json.dumps(ods_skrypt, ensure_ascii=False), json.dumps(wym_json, ensure_ascii=False)),
            )
            oczekiwane_etapy = ["odsiew", "ocena"]
        elif wariant == "skopiowane_wymogi_przerwanie_przed_ocena":
            # Odczyt pól i kanał własne (bez skopiowano_z), wymogi skopiowane, brak procentu
            ods_skrypt["model"].pop("skopiowano_z", None)
            ods_skrypt.get("kanal", {}).pop("skopiowano_z", None)
            db.execute(
                'UPDATE oferty SET odsiew_skryptem = ?, "Dopasowanie wymogów" = "", ocena_wstepna = "" WHERE tab = 625 AND id = 2',
                (json.dumps(ods_skrypt, ensure_ascii=False),),
            )
            oczekiwane_etapy = ["wymogi", "ocena"]
        elif wariant == "skopiowany_model_i_wymogi_przerwanie_przed_ocena":
            # Oba naraz skopiowane, przerwanie przed oceną
            db.execute('UPDATE oferty SET "Dopasowanie wymogów" = "", ocena_wstepna = "" WHERE tab = 625 AND id = 2')
            oczekiwane_etapy = ["odsiew", "wymogi", "ocena"]
        elif wariant == "skopiowany_model_i_wymogi_po_bledzie_oceny":
            # Oba naraz skopiowane, ocena zakończyła się blad_oceny
            blad_dop = json.dumps({
                "stan": "blad_oceny", "procent": None, "liczby": {}, "pozycje": [],
                "hash_wymogow": "x", "wersja_koszykow": "v1-kopie", "model": "claude-sonnet-5-5", "powod": "błąd oceny",
            }, ensure_ascii=False)
            db.execute(
                'UPDATE oferty SET "Dopasowanie wymogów" = ?, ocena_wstepna = "" WHERE tab = 625 AND id = 2',
                (blad_dop,),
            )
            oczekiwane_etapy = ["odsiew", "wymogi", "ocena"]
        elif wariant == "skopiowany_model_i_wymogi_po_nieudanym_kanale_nieoceniona":
            # Oba naraz (i nawet ocena z równoległego wątku) skopiowane, zwiad kanału rzucił BladModelu -> NIEOCENIONA
            db.execute(
                'UPDATE oferty SET triaz = "NIEOCENIONA", powod_odsiewu = "Zwiad kanału czeka na ponowienie", kanal = "", kanal_url = "" WHERE tab = 625 AND id = 2'
            )
            oczekiwane_etapy = ["odsiew", "wymogi", "ocena"]
        elif wariant == "skopiowany_model_i_wymogi_po_zwiad_padl":
            # Oba naraz skopiowane, kanał = zwiad padł, brak oceny
            ods_skrypt.pop("kanal", None)
            db.execute(
                'UPDATE oferty SET odsiew_skryptem = ?, kanal = "zwiad padł — sprawdź w sesji", kanal_url = "", "Dopasowanie wymogów" = "", ocena_wstepna = "" WHERE tab = 625 AND id = 2',
                (json.dumps(ods_skrypt, ensure_ascii=False),),
            )
            oczekiwane_etapy = ["odsiew", "wymogi", "ocena"]
        else:
            raise AssertionError(wariant)
        db.commit()
    finally:
        db.close()

    # Krok 2: uruchom drogę panelową `ponow_triaz.uruchom` z wywołaniem prawdziwych etapów w procesie testu
    wywolania = {"odsiew_model": 0, "kanal": 0, "wymogi": 0, "ocena": 0}
    uruchomione_etapy: list[str] = []

    model_odp_json = json.dumps({
        "work_mode": "zdalna",
        "work_mode_quote": "Praca w trybie zdalnym",
        "candidate_allowed_countries": ["PL"],
        "contract_type": ["B2B"],
        "salary": [],
        "obszar_roli": "wdrażanie AI i agenci AI",
    }, ensure_ascii=False)
    wym_odp_json = json.dumps({
        "required_qualifications": ["doświadczenie w projektowaniu procesów oraz narzędziach analitycznych"],
        "nice_to_have_qualifications": [],
    }, ensure_ascii=False)

    monkeypatch.setattr(klient, "parametry_serwera", lambda mp: ("nuextract-test", 16384))
    monkeypatch.setattr(klient, "licz_tokeny", lambda p, mp: 100)
    monkeypatch.setattr(klient, "rozgrzej", lambda p, sciezka=None: {"content": "{", "timings": {}, "model": "nuextract-test"})

    def fake_zapytaj(prompt, sciezka=None):
        wywolania["odsiew_model"] += 1
        return {"content": model_odp_json, "completion_probabilities": [], "timings": {}, "model": "nuextract-test"}

    def fake_generuj(prompt, mp, rozgrzewka=False):
        if rozgrzewka:
            return {"content": "{", "timings": {}, "model": "nuextract-test"}
        wywolania["wymogi"] += 1
        return {"content": wym_odp_json, "completion_probabilities": [], "timings": {}, "model": "nuextract-test"}

    def fake_zwiad(o):
        wywolania["kanal"] += 1
        return {
            "id": o["id"], "zyje": True, "ats": "Lever",
            "kanal_url": f"https://jobs.lever.co/syn/{o['id']}", "geo": "OK_PL",
            "dowody": ["HTTP 200"], "uwagi": "",
        }

    class AtrapaBramy:
        def uruchom_agenta(self, zadanie, narzedzia, *, katalog, model, **kw):
            wywolania["ocena"] += 1
            (katalog / "ocena.json").write_text(
                json.dumps([{"nr": 1, "koszyk": "01-produkt-ai.json", "ocena": "✅"}]),
                encoding="utf-8",
            )

    monkeypatch.setattr(klient, "zapytaj", fake_zapytaj)
    monkeypatch.setattr(klient, "generuj", fake_generuj)
    monkeypatch.setattr(zwiad, "kanal_recon", fake_zwiad)
    monkeypatch.setattr(przebieg, "kanal_recon", fake_zwiad)
    monkeypatch.setattr("automat.logowanie_chatgpt.wylogowany", lambda _d: False)

    def wykonaj_w_procesie(kon_arg, etap, klucze, katalog):
        uruchomione_etapy.append(etap)
        plik = katalog / f"{etap}-id.json"
        pula_id: dict[int, list[int]] = {}
        for tab, nr in klucze:
            pula_id.setdefault(tab, []).append(nr)
        plik.write_text(json.dumps(pula_id), encoding="utf-8")
        wyn_p = katalog / f"{etap}-wynik.json" if etap in ("wymogi", "ocena") else None
        cmd = {
            "opisy": lambda: ponow_triaz.polecenie_opisy(kon_arg, plik),
            "odsiew": lambda: ponow_triaz.polecenie(kon_arg, plik),
            "wymogi": lambda: ponow_triaz.polecenie_wymogi(kon_arg, plik, wyn_p),
            "ocena": lambda: ponow_triaz.polecenie_ocena(kon_arg, plik, wyn_p),
        }[etap]()
        argv = cmd[4:]
        if etap == "odsiew":
            kod = odsiew_uruchom.main(argv)
            return kod, None, 0.01
        if etap == "wymogi":
            kod = wymogi_uruchom.main(argv)
            dane = json.loads(wyn_p.read_text(encoding="utf-8")) if wyn_p.is_file() else None
            return kod, dane, 0.01
        if etap == "ocena":
            dane = ocena_uruchom.uruchom([*argv, "--bez-drugiego"], brama=AtrapaBramy())
            kod = 1 if dane["status"] == "blad" else 0
            return kod, dane, 0.01
        return 0, None, 0.01

    monkeypatch.setattr(ponow_triaz, "_wykonaj_etap", wykonaj_w_procesie)

    s = st.Stan(stan_db)
    try:
        kod_http, odp = ponow_triaz.uruchom(kon, s, [{"tab": 625, "wiersz": 2}], w_tle=False)
        assert kod_http == 202, odp
        postep = ponow_triaz.postep(kon, odp["bieg_id"])
        assert postep["kod"] == 0, postep
    finally:
        s.zamknij()

    assert uruchomione_etapy == oczekiwane_etapy
    if "odsiew" in oczekiwane_etapy:
        assert wywolania["odsiew_model"] == 1
        assert wywolania["kanal"] == 1
    if "wymogi" in oczekiwane_etapy:
        assert wywolania["wymogi"] == 1
    assert wywolania["ocena"] == 1

    # Po „Oceń ponownie” w ofercie 2 NIE zostaje żaden wynik wzięty z kopii!
    po = _wiersze_db(oferty_db)[2]
    assert po["triaz"] == "KANDYDAT"
    ods_po = json.loads(po["odsiew_skryptem"])
    assert not (ods_po.get("model") or {}).get("skopiowano_z")
    assert not (ods_po.get("kanal") or {}).get("skopiowano_z")
    wym_po = json.loads(po["wymogi"])
    assert wym_po["stan"] == "ok"
    assert not wym_po.get("skopiowano_z")
    dop_po = json.loads(po["Dopasowanie wymogów"])
    assert dop_po["stan"] == "ok"
    assert dop_po["procent"] == 100
    assert not dop_po.get("skopiowano_z")
    assert "dubel wiersza" not in po["ocena_wstepna"]


@pytest.mark.parametrize("sciezka", ["start_cyklu", "po_rozgrzewce", "ocen_tabele"])
def test_zmiana_samej_nazwy_modelu_lokalnego_przy_tym_samym_adresie_uniewaznia_odsiew(tmp_path, monkeypatch, sciezka):
    """Zmiana samej nazwy modelu lokalnego (ten sam adres serwera) unieważnia wynik odczytu pól we wszystkich ścieżkach."""
    o1 = _oferta_baza(1, lokalizacja="Warszawa, Polska")
    kat, kon, automat_toml, odsiew_toml, oferty_db, _stan_db = _zbuduj_srodowisko(tmp_path, [o1])
    _ustaw_oferta_pola(oferty_db, [o1])

    licznik1: dict[str, int] = {}
    _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik=licznik1, model_nazwa="nuextract-test"))
    assert licznik1["model"] == 1 and licznik1["wymogi"] == 1

    # Ten sam adres serwera w modele.toml, ale serwer zwraca nową nazwę modelu („nowy-model”)
    o2 = _oferta_baza(2, lokalizacja="Kraków, Polska")
    oferty_do_dodania = [o2]
    if sciezka == "po_rozgrzewce":
        # Inna oferta przed kopią 2 wymusza wcześniejszą rozgrzewkę w tym samym biegu
        o0 = _oferta_baza(
            3, firma="Inna Spółka", tytul="Analityk Systemowy",
            lokalizacja="Gdańsk, Polska", opis=OPIS_BAZOWY + " Inna rola rozgrzewająca.",
        )
        oferty_do_dodania = [o0, o2]
    mag = MagazynSqlite(kon)
    mag.wstaw(625, oferty_do_dodania, zachowaj_id=True)
    mag.zamknij()
    _ustaw_oferta_pola(oferty_db, oferty_do_dodania)

    if sciezka in ("start_cyklu", "po_rozgrzewce"):
        licznik2: dict[str, int] = {}
        _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik=licznik2, model_nazwa="nowy-model"))
        oczekiwane = 2 if sciezka == "po_rozgrzewce" else 1
        assert licznik2["model"] == oczekiwane
        assert licznik2["wymogi"] == oczekiwane
        w2 = _wiersze_db(oferty_db)[2]
        assert json.loads(w2["odsiew_skryptem"])["model"]["model"] == "nowy-model"
        assert not json.loads(w2["odsiew_skryptem"])["model"].get("skopiowano_z")
    else:
        # Samodzielny odsiew przez `odsiew.uruchom` / `model_krok.ocen_tabele`
        wywolania_m = []
        model_odp_json = json.dumps({
            "work_mode": "zdalna", "work_mode_quote": "Praca w trybie zdalnym",
            "candidate_allowed_countries": ["PL"], "contract_type": ["B2B"],
            "salary": [], "obszar_roli": "wdrażanie AI i agenci AI",
        }, ensure_ascii=False)
        monkeypatch.setattr(klient, "parametry_serwera", lambda _mp: ("nowy-model", 16384))
        monkeypatch.setattr(klient, "rozgrzej", lambda p, sciezka=None: {"content": "{", "timings": {}, "model": "nowy-model"})
        monkeypatch.setattr(
            klient, "zapytaj",
            lambda p, sciezka=None: (wywolania_m.append(1), {"content": model_odp_json, "completion_probabilities": [], "timings": {}, "model": "nowy-model"})[1],
        )
        monkeypatch.setattr(
            przebieg, "kanal_recon",
            lambda o: {"id": o["id"], "zyje": True, "ats": "Greenhouse", "kanal_url": "https://boards.greenhouse.io/syn/2", "geo": "OK_PL", "dowody": ["HTTP 200"], "uwagi": ""},
        )
        monkeypatch.setattr("automat.logowanie_chatgpt.wylogowany", lambda _d: False)
        assert odsiew_uruchom.main(["--config", str(odsiew_toml), "--config-automatu", str(automat_toml)]) == 0
        assert len(wywolania_m) == 1
        w2 = _wiersze_db(oferty_db)[2]
        assert json.loads(w2["odsiew_skryptem"])["model"]["model"] == "nowy-model"
        assert not json.loads(w2["odsiew_skryptem"])["model"].get("skopiowano_z")


@pytest.mark.parametrize(
    ("przypadek", "oczekiwane_kanal", "oczekiwane_ocena"),
    [
        ("kanal_nie_znaleziono", 1, 1),
        ("kanal_awaria_zwiad_padl", 6, 1),
        ("ocena_brak_procentu", 1, 1),
        ("ocena_blad_oceny", 1, 6),
    ],
)
def test_poprawny_wynik_nie_ma_przechodzi_na_kopie_a_awaria_nie(tmp_path, przypadek, oczekiwane_kanal, oczekiwane_ocena):
    """Każdy poprawny wynik („nie znaleziono”, `brak_procentu`) przechodzi na 6 kopii (1 wywołanie), awarie nie (6 wywołań)."""
    miasta = ["Warszawa, Polska", "Kraków, Polska", "Wrocław, Polska", "Gdańsk, Polska", "Poznań, Polska", "Łódź, Polska"]
    oferty = [_oferta_baza(i, lokalizacja=m) for i, m in enumerate(miasta, 1)]
    _kat, kon, automat_toml, _ods, oferty_db, _stan_db = _zbuduj_srodowisko(tmp_path, oferty)
    _ustaw_oferta_pola(oferty_db, oferty)

    odp_kan = None
    odp_oc = None
    kan_awaria = False
    oc_blad = False
    if przypadek == "kanal_nie_znaleziono":
        odp_kan = {"zyje": True, "ats": "", "kanal_url": "", "geo": "OK_PL", "dowody": [], "uwagi": ""}
    elif przypadek == "kanal_awaria_zwiad_padl":
        kan_awaria = True
    elif przypadek == "ocena_brak_procentu":
        odp_oc = {
            "procent": None,
            "liczby": {"✅": 0, "⚠️": 0, "❌": 0, "➖": 1},
            "oceny": [{"nr": 1, "koszyk": "01-produkt-ai.json", "ocena": "➖"}],
        }
    elif przypadek == "ocena_blad_oceny":
        oc_blad = True

    licznik: dict[str, int] = {}
    _uruchom_cykl_faza1(
        automat_toml,
        _atrapy_cyklu(
            licznik=licznik, odp_kanal=odp_kan, odp_ocena=odp_oc,
            kanal_awaria=kan_awaria, ocena_blad=oc_blad,
        ),
    )
    assert licznik["model"] == 1
    assert licznik["wymogi"] == 1
    assert licznik["kanal"] == oczekiwane_kanal
    assert licznik["ocena"] == oczekiwane_ocena

    w = _wiersze_db(oferty_db)
    if przypadek == "kanal_nie_znaleziono":
        for i in range(1, 7):
            assert w[i]["kanal"] == "nie znaleziono"
        assert json.loads(w[2]["odsiew_skryptem"])["kanal"]["skopiowano_z"] == "625/1"
    elif przypadek == "ocena_brak_procentu":
        for i in range(1, 7):
            dop = json.loads(w[i]["Dopasowanie wymogów"])
            assert dop["stan"] == "brak_procentu"
        assert json.loads(w[2]["Dopasowanie wymogów"])["skopiowano_z"] == "625/1"


@pytest.mark.parametrize(
    ("status_pierwszej", "kanal_pierwszej", "oczekiwane_kanal", "oczekiwane_ocena"),
    [
        ("ODRZUCONE 2026-12-16 (decyzja właściciela)", None, 0, 0),
        ("POMINIĘTE 2026-12-16 (worek DO_POTWIERDZENIA wygasł po 7 dniach)", None, 0, 0),
        ("POMINIĘTE 2026-12-16 (ręcznie)", None, 0, 0),
        ("ODRZUCONE 2026-12-16 (auto-kanał: rola wygasła)", "WYGASŁA", 1, 1),
        ("ODRZUCONE 2026-12-16 (auto-kanał: geo poza PL)", "geo BLOKADA (Greenhouse)", 1, 1),
    ],
)
def test_wynik_kopii_ze_statusem_dostepny_w_kolejnym_cyklu_oprocz_wygasla_i_geo(
    tmp_path, status_pierwszej, kanal_pierwszej, oczekiwane_kanal, oczekiwane_ocena
):
    """Gotowy wynik kopii działa w kolejnych cyklach nawet po nadaniu statusu (ODRZUCONE/POMINIĘTE/WYSŁANE), ale NIE dla WYGASŁA/geo BLOKADA."""
    o1 = _oferta_baza(1, lokalizacja="Warszawa, Polska")
    _kat, kon, automat_toml, _ods, oferty_db, _stan_db = _zbuduj_srodowisko(tmp_path, [o1])
    _ustaw_oferta_pola(oferty_db, [o1])

    licznik1: dict[str, int] = {}
    _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik=licznik1))
    assert licznik1["model"] == 1 and licznik1["kanal"] == 1 and licznik1["wymogi"] == 1 and licznik1["ocena"] == 1

    # Nadaj pierwszej ofercie status (decyzja właściciela / pominięte / wysłane / WYGASŁA / geo BLOKADA)
    db = sqlite3.connect(str(oferty_db))
    try:
        if kanal_pierwszej is not None:
            db.execute(
                "UPDATE oferty SET status_aplikacji = ?, kanal = ? WHERE tab = 625 AND id = 1",
                (status_pierwszej, kanal_pierwszej),
            )
        else:
            db.execute("UPDATE oferty SET status_aplikacji = ? WHERE tab = 625 AND id = 1", (status_pierwszej,))
        db.commit()
    finally:
        db.close()

    # Nowa kopia w kolejnym cyklu
    o2 = _oferta_baza(2, lokalizacja="Kraków, Polska")
    mag = MagazynSqlite(kon)
    mag.wstaw(625, [o2], zachowaj_id=True)
    mag.zamknij()
    _ustaw_oferta_pola(oferty_db, [o2])

    licznik2: dict[str, int] = {}
    _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik=licznik2))
    assert licznik2.get("model", 0) == 0
    assert licznik2.get("wymogi", 0) == 0
    assert licznik2.get("kanal", 0) == oczekiwane_kanal
    assert licznik2.get("ocena", 0) == oczekiwane_ocena
    w2 = _wiersze_db(oferty_db)[2]
    assert w2["kanal"] == "Greenhouse"
    assert json.loads(w2["Dopasowanie wymogów"])["procent"] == 100


@pytest.mark.parametrize(
    ("sciezka", "przypadek"),
    [
        ("po_odsiewie", "kanal_nie_znaleziono"),
        ("po_odsiewie", "kanal_zwiad_padl"),
        ("ocena_uruchom", "brak_procentu"),
        ("ocena_uruchom", "kopia_ze_statusem"),
    ],
)
def test_samodzielne_uruchomienie_krokow_przenosi_wynik_nie_ma_i_ze_statusem(tmp_path, monkeypatch, sciezka, przypadek):
    """Reguły 2 i 3 działają jednakowo w samodzielnym `odsiew.uruchom` (`po_odsiewie`) oraz `ocena_uruchom`."""
    o1 = _oferta_baza(1, lokalizacja="Warszawa, Polska")
    o2 = _oferta_baza(2, lokalizacja="Kraków, Polska")
    _kat, kon, automat_toml, odsiew_toml, oferty_db, _stan_db = _zbuduj_srodowisko(tmp_path, [o1, o2])
    _ustaw_oferta_pola(oferty_db, [o1, o2])

    if sciezka == "po_odsiewie":
        model_odp = json.dumps({
            "work_mode": "zdalna", "work_mode_quote": "Praca w trybie zdalnym",
            "candidate_allowed_countries": ["PL"], "contract_type": ["B2B"],
            "salary": [], "obszar_roli": "wdrażanie AI i agenci AI",
        }, ensure_ascii=False)
        zwiad_calls = []

        def fake_zwiad(o):
            zwiad_calls.append(o["id"])
            if przypadek == "kanal_zwiad_padl":
                return None
            return {"id": o["id"], "zyje": True, "ats": "", "kanal_url": "", "geo": "OK_PL", "dowody": [], "uwagi": ""}

        monkeypatch.setattr(klient, "parametry_serwera", lambda _mp: ("nuextract-test", 16384))
        monkeypatch.setattr(klient, "rozgrzej", lambda p, sciezka=None: {"content": "{", "timings": {}, "model": "nuextract-test"})
        monkeypatch.setattr(klient, "zapytaj", lambda p, sciezka=None: {"content": model_odp, "completion_probabilities": [], "timings": {}, "model": "nuextract-test"})
        monkeypatch.setattr(przebieg, "kanal_recon", fake_zwiad)
        monkeypatch.setattr("automat.logowanie_chatgpt.wylogowany", lambda _d: False)
        assert odsiew_uruchom.main(["--config", str(odsiew_toml), "--config-automatu", str(automat_toml)]) == 0
        if przypadek == "kanal_nie_znaleziono":
            assert len(zwiad_calls) == 1
            w = _wiersze_db(oferty_db)
            assert w[1]["kanal"] == "nie znaleziono" and w[2]["kanal"] == "nie znaleziono"
            assert json.loads(w[2]["odsiew_skryptem"])["kanal"]["skopiowano_z"] == "625/1"
        else:
            assert len(zwiad_calls) == 2
    else:
        ok_ods = json.dumps({"status": "w grze", "odsiew": [{"kryterium": "stanowisko", "decyzja": "przechodzi", "powod": "ok", "cytat": "", "krok": "model"}]})
        ok_wym = json.dumps({"stan": "ok", "kluczowe": ["Wymóg testowy"], "mile_widziane": []})
        mag = MagazynSqlite(kon)
        mag.zapisz_odsiew(625, [
            {"id": 1, "Triaż": "KANDYDAT", "odsiew_skryptem": ok_ods, "Wymogi": ok_wym},
            {"id": 2, "Triaż": "KANDYDAT", "odsiew_skryptem": ok_ods, "Wymogi": ok_wym},
        ])
        mag.zamknij()
        ocena_calls = []

        class AtrapaBramy:
            def uruchom_agenta(self, zadanie, narzedzia, *, katalog, model, **kw):
                ocena_calls.append(model)
                znak = "➖" if przypadek == "brak_procentu" else "✅"
                (katalog / "ocena.json").write_text(json.dumps([{"nr": 1, "koszyk": "01-produkt-ai.json", "ocena": znak}]), encoding="utf-8")

        if przypadek == "brak_procentu":
            wyn = ocena_uruchom.uruchom(
                ["--config", str(odsiew_toml), "--config-automatu", str(automat_toml), "--bez-drugiego"],
                brama=AtrapaBramy(),
            )
            assert wyn["status"] == "ok"
            assert len(ocena_calls) == 1
            assert wyn["duble"] == 1
            assert json.loads(_wiersze_db(oferty_db)[2]["Dopasowanie wymogów"])["stan"] == "brak_procentu"
        else:
            plik1 = tmp_path / "id1.json"
            plik1.write_text('{"625": [1]}', encoding="utf-8")
            assert ocena_uruchom.uruchom(
                ["--config", str(odsiew_toml), "--config-automatu", str(automat_toml), "--tylko-id", str(plik1), "--bez-drugiego"],
                brama=AtrapaBramy(),
            )["status"] == "ok"
            db = sqlite3.connect(str(oferty_db))
            db.execute("UPDATE oferty SET status_aplikacji = 'ODRZUCONE 2026-12-16 (decyzja właściciela)' WHERE tab = 625 AND id = 1")
            db.commit()
            db.close()
            ocena_calls.clear()
            wyn2 = ocena_uruchom.uruchom(
                ["--config", str(odsiew_toml), "--config-automatu", str(automat_toml), "--bez-drugiego"],
                brama=AtrapaBramy(),
            )
            assert wyn2["status"] == "ok"
            assert len(ocena_calls) == 0
            assert wyn2["duble"] == 1
            assert json.loads(_wiersze_db(oferty_db)[2]["Dopasowanie wymogów"])["procent"] == 100


def test_zmiana_modelu_i_ustawien_odsiewu_uniewaznia_gotowy_wynik(tmp_path):
    """Zmiana adresu/nazwy modelu albo ustawień odsiewu powoduje ponowne liczenie kopii."""
    o1 = _oferta_baza(1, lokalizacja="Warszawa, Polska")
    kat, kon, automat_toml, odsiew_toml, oferty_db, _stan_db = _zbuduj_srodowisko(tmp_path, [o1])
    _ustaw_oferta_pola(oferty_db, [o1])

    licznik1: dict[str, int] = {}
    _uruchom_cykl_faza1(automat_toml, _atrapy_cyklu(licznik=licznik1))
    assert licznik1["model"] == 1 and licznik1["wymogi"] == 1 and licznik1["kanal"] == 1 and licznik1["ocena"] == 1

    # 1) Zmiana modelu w modele.toml (inny adres lokalnego modelu + inny model chmurowy) -> wszystkie 4 kroki liczą od nowa
    o2 = _oferta_baza(2, lokalizacja="Kraków, Polska")
    mag = MagazynSqlite(kon)
    mag.wstaw(625, [o2], zachowaj_id=True)
    mag.zamknij()
    _ustaw_oferta_pola(oferty_db, [o2])

    (kat / "modele.toml").write_text(
        '[model]\ndostawca = "claude-cli"\nmodel = "claude-opus-5-5"\n'
        '[model_pol]\nadres = "http://127.0.0.1:18905"\nlimit_czasu_s = 60\n',
        encoding="utf-8",
    )
    licznik2: dict[str, int] = {}
    ust2 = _atrapy_cyklu(licznik=licznik2)
    ust2.parametry_serwera = lambda _mp: ("nuextract-v2", 16384)
    _uruchom_cykl_faza1(automat_toml, ust2)
    assert licznik2["model"] == 1
    assert licznik2["wymogi"] == 1
    assert licznik2["kanal"] == 1
    assert licznik2["ocena"] == 1

    # 2) Zmiana ustawień odsiewu (kandydat.toml) -> model odsiewu liczy kopię 3 od nowa
    o3 = _oferta_baza(3, lokalizacja="Wrocław, Polska")
    mag = MagazynSqlite(kon)
    mag.wstaw(625, [o3], zachowaj_id=True)
    mag.zamknij()
    _ustaw_oferta_pola(oferty_db, [o3])

    (kat / "kandydat.toml").write_text(
        'kraj = "Polska"\nkraj_kod = "PL"\n'
        '[preferencje]\ntryb_pracy = ["zdalna", "hybrydowa"]\nforma_umowy = ["B2B", "UoP"]\nprog_stawki = 0\n',
        encoding="utf-8",
    )
    licznik3: dict[str, int] = {}
    ust3 = _atrapy_cyklu(licznik=licznik3)
    ust3.parametry_serwera = lambda _mp: ("nuextract-v2", 16384)
    _uruchom_cykl_faza1(automat_toml, ust3)
    assert licznik3["model"] == 1

