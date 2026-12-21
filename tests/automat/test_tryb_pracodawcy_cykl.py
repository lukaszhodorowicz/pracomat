"""Tryb ze strony pracodawcy w cyklu równoległym (D-2026-12-16-09): nieznany tryb czeka na kanał, znany idzie obok.

Dane zmyślone, atrapy czujki, zwiadu i modeli; bez podprocesów i sieci. Bezpiecznik zasobów podmieniony.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pomoc  # noqa: F401
from automat import bezpiecznik, cykl, cykl_rownolegly, dziennik, konfiguracja
from czujka.oferta import Wynik
from test_cykl_rownolegly import OPIS_OK, SterowanyZegar, _oferta_czujki, _przygotuj_srodowisko
from test_tryb_pracodawcy import BEZ_TRYBU


def test_cykl_rownolegly_hybryda_odpada_bez_wymogow_i_procentu_a_znany_idzie_rownolegle(tmp_path, monkeypatch):
    # Bezpiecznik nie może wstrzymać biegu przy obciążonej maszynie (test byłby niestabilny).
    monkeypatch.setattr(bezpiecznik, "wolna_pamiec_mb", lambda *_a: 64000)
    monkeypatch.setattr(bezpiecznik, "obciazenie", lambda: 0.0)
    _kat, automat_toml, _czujka_toml, _odsiew_toml = _przygotuj_srodowisko(tmp_path)
    kon = konfiguracja.wczytaj(str(automat_toml))
    zegar = SterowanyZegar()

    # Oferta 1: nieznany tryb -> pracodawca ma hybrydę -> odpada bez wymogów i procentu
    o_hyb = {
        **_oferta_czujki("linkedin", "li-hyb", "Operations AI Product Manager", "Studio Gamma", opis=BEZ_TRYBU),
        "lokalizacja": "Warszawa, Polska",
        "tryb": "",
    }
    # Oferta 2: nieznany tryb -> pracodawca ma zdalną -> zamyka pytanie, idzie do wymogów i procentu
    o_rem = {
        **_oferta_czujki("linkedin", "li-rem", "Principal AI Product Manager", "Nova Labs", opis=BEZ_TRYBU),
        "lokalizacja": "Warszawa, Polska",
        "tryb": "",
    }
    # Oferta 3: znany tryb zdalny -> idzie do wymogów równolegle zanim skończy się kanał
    o_znana = _oferta_czujki("himalayas", "him-ok", "Lead AI Product Manager", "Boreal Tech", opis=OPIS_OK)

    wymogi_zaczete = threading.Event()
    kolejnosc: list[tuple[str, str]] = []
    wywolania_modelu_odsiew: list[str] = []
    wywolania_wymogi: list[str] = []
    wywolania_ocena: list[int] = []

    def fake_czujka(sesja, _kon, _a, _zeg):
        w = Wynik("test", tabela=625, pobrane=3, oferty=[o_znana, o_hyb, o_rem])
        sesja.zapisz_porcje(w, w.oferty)
        return [w], 0

    def fake_model_odsiew(prompt, sciezka=None):
        wywolania_modelu_odsiew.append("odsiew")
        return {
            "content": json.dumps({
                "work_mode": None, "work_mode_quote": None,
                "candidate_allowed_countries": ["Poland"], "contract_type": ["B2B"],
                "salary": "26000-30000 PLN", "obszar_roli": "product_ai", "language": ["English", "Polish"],
            }),
            "completion_probabilities": [],
            "sekundy": 0.05,
        }

    def fake_zwiad(o):
        tytul = o["title"]
        if "Lead AI" in tytul:
            # Czekamy chwilę aż wymogi dla znanej oferty ruszą równolegle, żeby dowieść równoległości.
            wymogi_zaczete.wait(timeout=2.0)
            kolejnosc.append(("kanal", tytul))
            return {
                "id": o["id"], "zyje": True, "ats": "Greenhouse",
                "kanal_url": "https://careers.example.test/boreal/lead-ai",
                "_html": "<html><body><main><h1>Lead AI Product Manager</h1><p>Fully remote role.</p></main></body></html>",
                "geo": "OK_PL", "dowody": [], "uwagi": "test",
            }
        if "Operations AI" in tytul:
            zegar.przesun(0.4)
            kolejnosc.append(("kanal", tytul))
            return {
                "id": o["id"], "zyje": True, "ats": "Workable",
                "kanal_url": "https://apply.workable.com/studio-gamma/j/HYB123/",
                "zwiad_api": {"system": "workable", "tryb": "hybrid"},
                "geo": "OK_PL", "dowody": [], "uwagi": "test",
            }
        zegar.przesun(0.3)
        kolejnosc.append(("kanal", tytul))
        return {
            "id": o["id"], "zyje": True, "ats": "Ashby",
            "kanal_url": "https://jobs.ashbyhq.com/novalabs/11111111-2222-3333-4444-555555555555",
            "_html": (
                '<html><head><script type="application/ld+json">'
                '{"@type":"JobPosting","title":"Principal AI Product Manager","jobLocationType":"TELECOMMUTE"}'
                "</script></head><body><main><h1>Principal AI Product Manager</h1></main></body></html>"
            ),
            "geo": "OK_PL", "dowody": [], "uwagi": "test",
        }

    def fake_model_wymogi(prompt, model_pol, rozgrzewka=False):
        if rozgrzewka:
            return {"model": "test-nuextract", "content": "{", "sekundy": 0.01}
        for nazwa in ("Lead AI Product Manager", "Operations AI Product Manager", "Principal AI Product Manager"):
            if nazwa in prompt:
                wywolania_wymogi.append(nazwa)
                kolejnosc.append(("wymogi", nazwa))
                if nazwa == "Lead AI Product Manager":
                    wymogi_zaczete.set()
        return {
            "model": "test-nuextract",
            "content": json.dumps({
                "required_qualifications": ["współpracy z klientami enterprise"],
                "nice_to_have_qualifications": [],
            }),
            "completion_probabilities": [],
            "sekundy": 0.05,
        }

    def fake_ocena(wymogi, koszyki, katalog, model, **kw):
        wywolania_ocena.append(len(wymogi))
        return {
            "pozycje": [{"nr": 1, "wymog": "współpracy z klientami enterprise", "typ": "kluczowy", "znak": "✓", "koszyk": "Produkt AI", "podpowiedzi": []}],
            "procent": 100.0,
            "liczby": {"mocne": 1, "czesciowe": 0, "braki": 0, "nie_dotyczy": 0},
        }

    a = SimpleNamespace(
        config=automat_toml, czujka=None, odsiew=None, na_sucho=False, portal=[], wymus=True, po_kolei=False,
    )
    c = cykl.Cykl(a, kon, Path(kon["sciezki.stan_db"]).parent / "biegi-cyklu.jsonl")
    ust_b = cykl_rownolegly.UstawieniaBiegu(
        zegar=zegar,
        rownolegle=True,
        czujka_fn=fake_czujka,
        pytania_trybu_fn=lambda _k, _m: {"przed": 0, "zamkniete": 0, "zostaje": 0},
        model_odsiew=fake_model_odsiew,
        rozgrzej_odsiew=lambda _p: None,
        model_wymogi=fake_model_wymogi,
        parametry_serwera=lambda _m: ("test-nuextract", 16384),
        licz_tokeny=lambda _p, _m: 200,
        zwiad_kanalu=fake_zwiad,
        ocen_wymogi=fake_ocena,
        wyrownaj_koszyki=lambda _k, _d, brama=None: {"dopisane": 0},
        wykonaj_ponowne=lambda *a, **kw: {"status": "ok", "ponowione_oferty": 0, "poprawione_oferty": 0, "poprawione_wymogi": 0},
    )
    wyniki = cykl_rownolegly.uruchom(c, ustawienia=ust_b)
    c.baza.zamknij()

    # Kolejność zdarzeń: znany tryb ma wymogi przed końcem swojego kanału; nieznany dopiero po kanale.
    assert kolejnosc.index(("wymogi", "Lead AI Product Manager")) < kolejnosc.index(("kanal", "Lead AI Product Manager"))
    assert kolejnosc.index(("kanal", "Principal AI Product Manager")) < kolejnosc.index(("wymogi", "Principal AI Product Manager"))
    # Oferta z hybrydą u pracodawcy NIE trafiła do wymogów ani do procentu
    assert "Operations AI Product Manager" not in wywolania_wymogi
    assert set(wywolania_wymogi) == {"Lead AI Product Manager", "Principal AI Product Manager"}
    assert len(wywolania_ocena) == 2
    # Liczba wywołań modelu odsiewu jak przed kartą: 2 oferty z nieznanym trybem, kanał nie woła modelu
    assert len(wywolania_modelu_odsiew) == 2

    # Sprawdź stan ofert w SQLite
    with closing(sqlite3.connect(kon.dane["sqlite"]["plik"])) as db:
        db.row_factory = sqlite3.Row
        po_tytule = {r["tytul"]: dict(r) for r in db.execute("SELECT * FROM oferty")}

    hyb = po_tytule["Operations AI Product Manager"]
    assert hyb["triaz"] == "ODRZUC"
    assert hyb["status_aplikacji"].startswith("ODRZUCONE ")
    assert "hybrydowa (strona pracodawcy:" in hyb["powod_odsiewu"]
    assert hyb["wymogi"] == ""
    assert hyb["Dopasowanie wymogów"] == ""
    assert json.loads(hyb["odsiew_skryptem"])["tryb_pracodawcy"]["tryb"] == "hybrydowa"

    rem = po_tytule["Principal AI Product Manager"]
    assert rem["triaz"] == "KANDYDAT"
    assert rem["status_aplikacji"] == ""
    assert json.loads(rem["odsiew_skryptem"])["tryb_pracodawcy"]["tryb"] == "zdalna"
    assert rem["wymogi"] != ""
    assert rem["Dopasowanie wymogów"] != ""

    # Sprawdź Dziennik (pkt 8): tryb u pracodawcy, odpadło przez tryb, czas czytania
    uwagi_kanalu = wyniki["kanal"][2]
    assert "tryb u pracodawcy: 3" in uwagi_kanalu
    assert "odpadło przez tryb: 1" in uwagi_kanalu
    assert "czytanie trybu:" in uwagi_kanalu
    with closing(dziennik.otworz(kon["sciezki.stan_db"])) as db_d:
        r_k = db_d.execute("SELECT uwagi FROM cykle WHERE krok = 'kanal'").fetchone()
        assert r_k is not None and "tryb u pracodawcy: 3" in r_k["uwagi"]


