"""Tryb pracy z listy ofert portalu w odsiewie (D-2026-12-16-09): rekord, mapa wartości, spór z opisem, dowód modelu, przeliczenie.

Dane zmyślone; kroki liczy kod produkcji na ustawieniach w pamięci, bez modelu i bez procesów.
"""

import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

import pomoc_odsiew as po
from automat import reguly_odsiewu, stan as st
from automat.magazyn_sqlite import MagazynSqlite
from czujka.konfiguracja import TRYBY_LISTINGU_LINKEDIN
from czujka.zrodla import justjoin, linkedin, nofluffjobs, pracuj
from odsiew import przelicz_tryb, skrypt_ocena as so, skrypt_tryb, skrypt_tryb_slowa as sl, skrypt_ustawienia as su
from odsiew import oferta_rekord as orek, ustawienia as ust, wiersze
from odsiew.model_dowod import ocena_modelu
from odsiew.oferta_format import ujednolic

Z, H, S = "zdalna", "hybrydowa", "stacjonarna"
BEZ_SLOW = "Budujesz automatyzacje dla zespołu marketingu. " * 12
DWA_TRYBY = BEZ_SLOW + "Pracujemy hybrydowo: 2 dni zdalnie, 3 w biurze."
ZDALNIE = BEZ_SLOW + "Pracujesz w pełni zdalnie z dowolnego miejsca."
JEDNO_HYBRID = BEZ_SLOW + "Our hybrid cloud platform is growing."
WLASNA_LISTA = {"odsiew_skrypt": {"tryb": {"wartosci_pola_portalu": ["praca zdalna=zdalna", "moja wartość=hybrydowa"]}}}


@pytest.fixture
def konto(monkeypatch):
    """Profil i ustawienia odsiewu w pamięci, przywracane po teście."""
    for nazwa in su.POLA:
        monkeypatch.setattr(ust, nazwa, getattr(ust, nazwa))

    def ustaw(dane=None, tryby=(Z,), **preferencje):
        su.zastosuj(dane or {}, {"preferencje": {"tryb_pracy": list(tryby), **preferencje}})

    ustaw()
    return ustaw


def wiersz(opis=BEZ_SLOW, work_mode="", pole="", zrodlo="justjoin", id_=1):
    """Wiersz odsiewu po pobraniu strony: kolumna `work_mode` z listy i `tryb_z_portalu` z bloku JobPosting."""
    return {"tab": 625, "id": id_, "zrodlo": f"czujka:{zrodlo}", "Job Title": "Specjalista", "Company": "Studio Gamma",
            "Job Description": opis, "Work Mode": work_mode,
            "Oferta pola": json.dumps({"tryb_z_portalu": pole, "metoda_pobrania": "Strona"})}


def rekord(*a, **k):
    return orek.rekord_ujednolicony(wiersz(*a, **k), 625)


def skrypt(*a, **k):
    o, tryb = skrypt_tryb.tryb_pracy(rekord(*a, **k))
    return o["decyzja"], tryb


def model(tryb, cytat, *a, **k):
    return ocena_modelu("tryb pracy", {"work_mode": tryb, "work_mode_quote": cytat}, rekord(*a, **k))


# --- rekord: kolumna z listy uzupełnia dane strony ---

@pytest.mark.parametrize(("pole", "kolumna", "oczekiwane"), [
    ("", "hybrid", "hybrid"),
    ("zdalna (TELECOMMUTE)", "", "zdalna (TELECOMMUTE)"),
    ("zdalna (TELECOMMUTE)", "hybrid", "zdalna (TELECOMMUTE), hybrid"),
    ("Praca zdalna, Praca hybrydowa", "Praca zdalna, Praca hybrydowa", "Praca zdalna, Praca hybrydowa"),
    ("Remote\nHybrid", "Remote\nHybrid", "Remote\nHybrid"),
    ("", "", ""),
])
def test_rekord_bierze_tryb_z_kolumny(pole, kolumna, oczekiwane):
    assert rekord(work_mode=kolumna, pole=pole)["tryb_z_portalu"] == oczekiwane


@pytest.mark.parametrize(("typ", "oczekiwane"), [(None, "office"), ("TELECOMMUTE", "zdalna (TELECOMMUTE), office")])
def test_nowy_rekord_ze_strony_zapisuje_tryb_z_kolumny(typ, oczekiwane):
    kol = orek.kolumny_wiersza(wiersz(work_mode="office"))
    _, r = ujednolic(kol, "Strona", {"jobposting": {"@type": "JobPosting", "jobLocationType": typ}})
    assert r["tryb_z_portalu"] == oczekiwane


# --- mapa: każda wartość z każdego źródła ---

def _linkedin(tryb_strony, tryb_listy):
    karta = dict.fromkeys(("tytul", "firma", "miejsce", "widelki", "data", "job_url", "job_id"), "")
    szczegoly = dict.fromkeys(("opis", "seniority", "typ_zatrudnienia", "funkcja", "branza", "aplikujacy", "posted_wzgledny"), "")
    return linkedin.wiersz({**karta, "tryb_listingu": tryb_listy}, {**szczegoly, "work_mode": tryb_strony})


ZE_ZRODEL = [
    *((p, justjoin.wiersz(p, "https://example.test/{slug}", {"workplaceType": w}), {t})
      for p in ("justjoin", "rocketjobs") for w, t in (("remote", Z), ("hybrid", H), ("office", S), ("mobile", S))),
    *(("nofluffjobs", nofluffjobs.wiersz({"location": {"type": w}}), {t}) for w, t in (("remote", Z), ("hybrid", H), ("office", S))),
    *(("pracuj", pracuj.oferty_z_grupy({"workModes": w})[0], t) for w, t in (
        (["Praca zdalna"], {Z}), (["Praca hybrydowa"], {H}), (["Praca stacjonarna"], {S}), (["Praca mobilna"], {S}),
        (["Praca hybrydowa (do uzgodnienia)"], {H}), (["Praca hybrydowa (1 dzień w tyg. stacjonarnie)"], {H}),
        (["Praca hybrydowa (3 dni w tyg. stacjonarnie)"], {H}), (["Praca stacjonarna", "Praca hybrydowa (do uzgodnienia)"], {S, H}))),
    *(("linkedin", _linkedin("", TRYBY_LISTINGU_LINKEDIN[k]), {t}) for k, t in (("1", S), ("2", Z), ("3", H))),
    *(("linkedin", _linkedin(w, None), {t}) for w, t in (("Zdalna", Z), ("Hybrydowa", H), ("Stacjonarna", S))),
    ("linkedin", _linkedin("Hybrid", "Remote"), {Z, H}),
]


@pytest.mark.parametrize("dane", [{}, WLASNA_LISTA], ids=["początkowe", "własna lista"])
@pytest.mark.parametrize(("zrodlo", "oferta", "tryby"), ZE_ZRODEL, ids=lambda x: str(x)[:30] if isinstance(x, str) else "")
def test_wartosc_ze_zrodla_jest_rozpoznana(konto, dane, zrodlo, oferta, tryby):
    konto(dane)
    r = rekord(work_mode=oferta["work_mode"], zrodlo=zrodlo)
    wartosci, _ = sl.ustawienia(r)
    assert sl.tryby_portalu(r["tryb_z_portalu"], sl.mapa_pola(wartosci[sl.POLE_PORTALU])) == tryby


@pytest.mark.parametrize(("lista", "work_mode", "oczekiwane"), [
    (["praca zdalna=zdalna", "moja wartość=hybrydowa"], "moja wartość", H),
    (["praca zdalna=zdalna", "moja wartość=hybrydowa"], "hybrid", H),
    (["hybrid=zdalna"], "hybrid", Z),
    (["rem*=hybrydowa"], "remote", H),
    (["hybrid="], "hybrid", None),
    ([], "hybrid", None),
])
def test_wlasna_lista_uzupelnia_i_nadpisuje_wartosci_poczatkowe(konto, lista, work_mode, oczekiwane):
    for dane in ({"odsiew_skrypt": {"tryb": {"wartosci_pola_portalu": lista}}},
                 {"odsiew_skrypt_portali": {"justjoin": {"tryb": {"wartosci_pola_portalu": lista}}}}):
        if not lista and "odsiew_skrypt_portali" in dane:
            continue  # pusta lista źródła używa wartości wspólnej
        konto(dane)
        assert skrypt(work_mode=work_mode)[1] == oczekiwane


def test_reguly_dla_agentow_pokazuja_tez_wartosci_poczatkowe():
    tekst = reguly_odsiewu.renderuj(WLASNA_LISTA)
    assert "- moja wartość=hybrydowa" in tekst and "- hybrid=hybrydowa" in tekst


# --- krok skryptu ---

@pytest.mark.parametrize(("opis", "work_mode", "oczekiwane"), [
    (BEZ_SLOW, "hybrid", (so.ODPADA, H)),
    (BEZ_SLOW, "office", (so.ODPADA, S)),
    (BEZ_SLOW, "remote", (so.PRZECHODZI, Z)),
    (DWA_TRYBY, "hybrid", (so.ODPADA, H)),
    (DWA_TRYBY, "remote", (so.PRZECHODZI, Z)),
    (DWA_TRYBY, "office", (so.NIE_WIEM, None)),
    (DWA_TRYBY, "", (so.NIE_WIEM, None)),
    (DWA_TRYBY, "Praca zdalna, Praca hybrydowa", (so.NIE_WIEM, None)),
    (JEDNO_HYBRID, "remote", (so.NIE_WIEM, None)),
    (JEDNO_HYBRID, "", (so.ODPADA, H)),
    (ZDALNIE, "hybrid", (so.NIE_WIEM, None)),
    (ZDALNIE, "", (so.PRZECHODZI, Z)),
    (BEZ_SLOW, "", (so.NIE_WIEM, None)),
])
def test_portal_i_slowa_opisu(konto, opis, work_mode, oczekiwane):
    assert skrypt(opis, work_mode) == oczekiwane


def test_spor_podaje_oba_cytaty(konto):
    o, _ = skrypt_tryb.tryb_pracy(rekord(ZDALNIE, "hybrid"))
    assert o["powod"] == "portal podaje „hybrid”, a w opisie stoi „Pracujesz w pełni zdalnie z dowolnego miejsca.”"
    assert "hybrid" in o["cytat"] and "w pełni zdalnie" in o["cytat"]


# --- zasada dowodu modelu ---

CYTAT_DWA = "Pracujemy hybrydowo: 2 dni zdalnie, 3 w biurze"


@pytest.mark.parametrize(("tryb", "cytat", "opis", "work_mode", "decyzja"), [
    ("hybrydowa", CYTAT_DWA, DWA_TRYBY, "hybrid", so.ODPADA),
    ("hybrydowa", CYTAT_DWA, DWA_TRYBY, "", so.NIE_WIEM),  # portal milczy: zasada bez zmian
    ("hybrydowa", "Pracujesz w pełni zdalnie", ZDALNIE, "hybrid", so.ODPADA),
    ("zdalna", "Pracujesz w pełni zdalnie", ZDALNIE, "hybrid", so.NIE_WIEM),
    ("zdalna", "Pracujesz w pełni zdalnie", ZDALNIE, "", so.PRZECHODZI),
    ("hybrydowa", "Our hybrid cloud platform", JEDNO_HYBRID, "remote", so.NIE_WIEM),
    ("zdalna", "", JEDNO_HYBRID, "remote", so.PRZECHODZI),
    ("hybrydowa", "Our hybrid cloud platform", JEDNO_HYBRID, "office", so.ODPADA),  # oba tryby poza Profilem
    (None, None, ZDALNIE, "hybrid", so.NIE_WIEM),
    ("hybrydowa", CYTAT_DWA, DWA_TRYBY, "office", so.NIE_WIEM),
])
def test_model_wobec_portalu(konto, tryb, cytat, opis, work_mode, decyzja):
    o = model(tryb, cytat, opis, work_mode)
    assert o["decyzja"] == decyzja
    if decyzja == so.NIE_WIEM and work_mode:  # właściciel widzi oba cytaty w powodzie
        assert f"portal podaje „{work_mode}”, a w opisie stoi „" in o["powod"]


# --- przeliczenie ofert w grze ---

def _zapis(decyzja=so.NIE_WIEM, powod="stary powód", model_=None, **dod):
    oceny = [so.ocena("długość opisu", so.PRZECHODZI, "ok"), so.ocena("tryb pracy", decyzja, powod, krok=2),
             so.ocena("miasto", so.PRZECHODZI, "wyłączone", krok=3), so.ocena("język", so.PRZECHODZI, "ok", krok=5)]
    return json.dumps({"odsiew": oceny, "status": "w grze", "tryb_oferty": None,
                       **({"model": {"wartosci": model_, "pewnosc": {}}} if model_ else {}), **dod})


def _oferta(id_, opis, work_mode, triaz="DO_POTWIERDZENIA_KRYTERIUM", zapis=None, powod="", tytul=None):
    return {"tab": 625, "id": id_, "tytul": tytul or f"Rola {id_}", "firma": f"Studio {id_}", "opis": opis,
            "work_mode": work_mode, "triaz": triaz, "zrodlo": "czujka:justjoin", "powod_odsiewu": powod,
            "odsiew_skryptem": zapis or _zapis(), "oferta_pola": json.dumps({"tryb_z_portalu": ""})}


@pytest.fixture
def magazyn(konto, monkeypatch, tmp_path):
    kon = SimpleNamespace(tabele=[625], dane={"magazyn": "sqlite", "auto_odrzut_powody": [],
                                            "sqlite": {"plik": str(tmp_path / "oferty.db"), "tabele": [625]}})
    mag = MagazynSqlite(kon)
    monkeypatch.setattr(ust, "TABELE", [625])
    monkeypatch.setattr(ust, "DZIS", "2026-12-16")
    with po.osobna_pula():
        wiersze.MAG = mag
        yield mag


def _dodaj(mag, *oferty):
    with mag._db(utworz=True) as db:  # pierwszy zapis tworzy tabelę
        for o in oferty:
            db.execute(f"INSERT INTO oferty ({', '.join(o)}) VALUES ({', '.join('?' * len(o))})", tuple(o.values()))


def _stan(mag):
    with closing(sqlite3.connect(mag.plik)) as db:
        db.row_factory = sqlite3.Row
        return {r["id"]: dict(r) for r in db.execute("SELECT * FROM oferty")}


PRZYPADKI = [
    _oferta(1, DWA_TRYBY, "hybrid"),
    _oferta(2, DWA_TRYBY, "remote"),
    _oferta(3, ZDALNIE, "hybrid", "KANDYDAT", _zapis(so.PRZECHODZI),
            powod="odsiew: kryteria z ustawień konta przeszły\n\nKanał: formularz firmy"),
    _oferta(4, ZDALNIE, "hybrid", zapis=_zapis(model_={"work_mode": "hybrydowa", "work_mode_quote": "w pełni zdalnie"})),
    _oferta(5, DWA_TRYBY, "hybrid"),
    _oferta(6, DWA_TRYBY, "remote", "NIEOCENIONA", powod="bezpiecznik: model lokalny niedostępny"),
    _oferta(7, BEZ_SLOW, "hybrid", "ODRZUC", _zapis(status="odpadła w kroku 5")),
]


def test_podglad_wypisuje_i_niczego_nie_zapisuje(magazyn):
    _dodaj(magazyn, *PRZYPADKI)
    przed, linie = _stan(magazyn), []
    wiersze.NA_SUCHO = True
    wyniki = przelicz_tryb.przelicz({(625, 5)}, pisz=linie.append)
    assert _stan(magazyn) == przed
    assert {w["id"]: (w["przed"], w["po"]) for w in wyniki} == {
        1: (so.NIE_WIEM, so.ODPADA), 2: (so.NIE_WIEM, so.PRZECHODZI), 3: (so.PRZECHODZI, so.NIE_WIEM),
        4: (so.NIE_WIEM, so.ODPADA), 6: (so.NIE_WIEM, so.PRZECHODZI)}
    wydruk = "\n".join(linie)
    assert "625/1 | portal: hybrid | nie wiem → odpada" in wydruk and "625/5 | pominięta" in wydruk
    assert "Studio" not in wydruk


def test_zapis_idzie_droga_odsiewu_i_jest_powtarzalny(magazyn):
    _dodaj(magazyn, *PRZYPADKI)
    przed = _stan(magazyn)
    przelicz_tryb.przelicz({(625, 5)}, pisz=lambda _: None)
    po_ = _stan(magazyn)
    assert po_[1]["status_aplikacji"].startswith("ODRZUCONE 2026-12-16 (odsiew skryptem: tryb pracy: tryb hybrydowa")
    assert po_[4]["status_aplikacji"].startswith("ODRZUCONE 2026-12-16 (odsiew modelem: tryb pracy:")
    assert {po_[i]["triaz"] for i in (1, 4)} == {"ODRZUC"}
    assert json.loads(po_[1]["odsiew_skryptem"])["status"] == "odpadła w kroku 2"
    assert json.loads(po_[4]["odsiew_skryptem"])["status"] == "odpadła w kroku 8"
    assert (po_[2]["triaz"], po_[2]["status_aplikacji"]) == ("KANDYDAT", "")
    zapis = json.loads(po_[2]["odsiew_skryptem"])
    assert [o["kryterium"] for o in zapis["odsiew"]] == ["długość opisu", "tryb pracy", "miasto", "język"]
    assert (zapis["status"], zapis["tryb_oferty"]) == ("w grze", Z)
    assert po_[3]["triaz"] == "DO_POTWIERDZENIA_KRYTERIUM"
    assert "portal podaje „hybrid”" in po_[3]["powod_odsiewu"] and po_[3]["powod_odsiewu"].endswith("\n\nKanał: formularz firmy")
    assert po_[6]["triaz"] == "NIEOCENIONA" and po_[6]["powod_odsiewu"] == przed[6]["powod_odsiewu"]
    assert all(po_[i] == przed[i] for i in (5, 7))
    przelicz_tryb.przelicz({(625, 5)}, pisz=lambda _: None)
    assert _stan(magazyn) == po_


def test_zmiana_trybu_przelicza_miasto(konto, magazyn):
    konto(tryby=(Z, H), miasto_pracy="Kraków", maks_dojazd_km=0)
    _dodaj(magazyn, {**_oferta(1, DWA_TRYBY, "hybrid"), "oferta_pola": json.dumps({"lokalizacja": "Gdańsk"})})
    [w] = przelicz_tryb.przelicz(pisz=lambda _: None)
    assert w["po"] == so.PRZECHODZI and w["odpada"]
    assert "odsiew skryptem: miasto" in _stan(magazyn)[1]["status_aplikacji"]


def test_zajete_to_oferty_wybrane_przez_wlasciciela_albo_potok(tmp_path):
    kon = {"sciezki.stan_db": str(tmp_path / "stan.db")}
    assert przelicz_tryb.zajete(kon) == set()
    stan = st.Stan(kon["sciezki.stan_db"])
    for nr, s in enumerate((st.NOWA, st.POMINIETA, st.WYBRANA, st.CV_GOTOWE, st.DECYZJA), start=1):
        stan.db.execute("INSERT INTO aplikacje (tab, wiersz, stan, utworzono, zmieniono) VALUES (625, ?, ?, '', '')", (nr, s))
    stan.db.commit()
    stan.zamknij()
    assert przelicz_tryb.zajete(kon) == {(625, 3), (625, 4), (625, 5)}


@pytest.mark.parametrize(("argv", "cykl_trwa", "kod"), [([], True, 0), (["--zapisz"], True, 1), (["--zapisz"], False, 0)])
def test_zapis_tylko_bez_trwajacego_cyklu(monkeypatch, tmp_path, argv, cykl_trwa, kod):
    sucho = []

    class Kon(dict):
        dane, katalog = {}, tmp_path

    monkeypatch.setattr(przelicz_tryb.konfiguracja, "wczytaj", lambda _: Kon({"sciezki.stan_db": str(tmp_path / "stan.db")}))
    monkeypatch.setattr(ust, "wczytaj", lambda *a, **k: None)
    monkeypatch.setattr(wiersze, "otworz", lambda na_sucho: sucho.append(na_sucho))
    monkeypatch.setattr(przelicz_tryb, "przelicz", lambda pomijane: [])
    if cykl_trwa:
        monkeypatch.setattr(przelicz_tryb.blokada, "zajmij", lambda _: None)
    with po.osobna_pula():
        assert przelicz_tryb.main(argv) == kod
    assert sucho == ([] if kod else [not argv])
