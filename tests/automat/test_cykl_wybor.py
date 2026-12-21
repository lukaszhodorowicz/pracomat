"""cv-match-228: wybór i pisanie CV w trakcie cyklu, z wynikiem takim samym jak przy wyborze raz na końcu."""

from __future__ import annotations

import datetime
import threading
from collections import Counter
from types import SimpleNamespace

import pytest

import pomoc
from automat import cykl_wybor, potok_kolejnosc, stan as st, wybor
from automat.cykl_nieustalone import nieustalone
from automat.magazyn_sqlite import MagazynSqlite
from odsiew import dopasowanie_magazyn, koszty
from pomoc_cykl_wybor import CZEKAJ_S, Swiat, ogloszenie


@pytest.fixture(autouse=True)
def _bez_sieci_nbp(monkeypatch):
    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))


def test_pierwsze_cv_zaczyna_sie_przed_ostatnim_procentem(tmp_path):
    s = Swiat(tmp_path)
    zaczete = threading.Event()
    s.przy_pisaniu = lambda _job: zaczete.set()

    def przed_ocena(procent):
        if procent == 76:
            assert zaczete.wait(CZEKAJ_S), "pisanie czekało na ostatni procent"

    s.przed_ocena = przed_ocena
    c = s.cykl([ogloszenie("a", 92), ogloszenie("b", 76)])
    assert s.zdarzenia.index(("cv", "a")) < s.zdarzenia.index(("procent", 76))
    assert sorted(s.pisane) == ["a", "b"] and s.naraz == 1
    assert c.statusy["wybor"] == c.statusy["potok"] == "ok"


def test_cv_rusza_w_trakcie_pobierania(tmp_path):
    s = Swiat(tmp_path)
    zaczete = threading.Event()
    s.przy_pisaniu = lambda _job: zaczete.set()

    def po_porcji(nr):
        if nr == 0:
            assert zaczete.wait(CZEKAJ_S), "pisanie czekało na koniec pobierania"

    s.cykl([ogloszenie("a", 90)], [ogloszenie("b", 88)], miedzy_porcjami=po_porcji)
    assert s.pisane == ["a", "b"]


def test_czekajace_ida_od_najwyzszego_procentu(tmp_path):
    s = Swiat(tmp_path)
    zaczete, policzone, licznik = threading.Event(), threading.Event(), []

    def przed_ocena(procent):
        licznik.append(procent)
        if len(licznik) == 4:
            policzone.set()

    # Pierwsze CV trwa, aż policzą się pozostałe procenty i odłożą się w kolejce.
    s.przed_ocena = przed_ocena
    s.przy_pisaniu = lambda _job: zaczete.set() or policzone.wait(CZEKAJ_S)
    s.cykl([ogloszenie("a", 80)], [ogloszenie("b", 76), ogloszenie("c", 95), ogloszenie("d", 85)],
           miedzy_porcjami=lambda nr: nr or zaczete.wait(CZEKAJ_S))
    assert s.pisane == ["a", "c", "d", "b"]


@pytest.mark.parametrize("uzyj_kopii", [True, False], ids=["kopia-procentu", "osobne-procenty"])
def test_blizniaki_z_procentem_w_tej_samej_chwili_daja_jedno_cv(tmp_path, uzyj_kopii, monkeypatch):
    s = Swiat(tmp_path)
    if not uzyj_kopii:
        from automat import polityka_oceny
        stare = polityka_oceny.ustawienia
        monkeypatch.setattr(polityka_oceny, "ustawienia", lambda dane: {**stare(dane), "uzyj_oceny_dubla": False})
        razem = threading.Barrier(2)
        s.przed_ocena = lambda _p: razem.wait(CZEKAJ_S)
    s.cykl([ogloszenie("b1", 80, "Alfa", "AI Product Manager"), ogloszenie("b2", 90 if not uzyj_kopii else 80, "Alfa", "AI Product Manager", "jobicy")])
    assert len(s.pisane) == 1
    if not uzyj_kopii:
        assert s.pisane == ["b2"], "z bliźniaków idzie lepszy"
    wynik = s.wynik()
    assert [p for _, p, _ in wynik["pominiete"]] == ["powtórka oferty 625/1" if uzyj_kopii else wybor.DUPLIKAT_KOLEJKI]


def test_limit_2_i_piec_ofert_daje_dwa_najlepsze(tmp_path):
    s = Swiat(tmp_path, limit_cv_dziennie=2)
    s.cykl([ogloszenie("a", 86)], [ogloszenie(*o) for o in (("b", 88), ("c", 97), ("d", 79), ("e", 95))],
           miedzy_porcjami=lambda _nr: None)
    # Pasmo „≥ 85%” sortuje wynik wyboru po dacie, więc „najlepsze” wyznacza ustawienie sortowania jak dziś.
    po_kolei = Swiat(tmp_path / "po-kolei", limit_cv_dziennie=2)
    po_kolei.cykl([ogloszenie(*o) for o in (("a", 86), ("b", 88), ("c", 97), ("d", 79), ("e", 95))], po_kolei=True)
    assert s.w_trakcie == [] and len(s.pisane) == 2
    assert sorted(s.pisane) == sorted(po_kolei.pisane)


def test_limit_2_z_sortowaniem_po_ocenie_bierze_najwyzsze_procenty(tmp_path):
    s = Swiat(tmp_path, limit_cv_dziennie=2, kolejka={"sortowanie": '"ocena"'})
    s.cykl([ogloszenie(*o) for o in (("a", 86), ("b", 88), ("c", 97), ("d", 79), ("e", 95))])
    assert s.pisane == ["c", "e"]


def test_limit_wiekszy_niz_liczba_ofert_nie_wstrzymuje_po_pobraniu(tmp_path):
    s = Swiat(tmp_path, limit_cv_dziennie=3)
    zaczete = threading.Event()
    s.przy_pisaniu = lambda _job: zaczete.set()
    s.przed_ocena = lambda p: p == 76 and zaczete.wait(CZEKAJ_S)
    s.cykl([ogloszenie("a", 92), ogloszenie("b", 76)])
    assert s.zdarzenia.index(("cv", "a")) < s.zdarzenia.index(("procent", 76))


def test_oferta_odrzucona_po_szukaniu_adresu_nie_dostaje_cv(tmp_path):
    s = Swiat(tmp_path, kanaly={"wyg": {"id": 1, "zyje": False, "ats": "ashby", "kanal_url": "", "geo": "OK", "dowody": ["HTTP 410"]}})
    policzona = threading.Event()
    s.przed_ocena = lambda p: p == 95 and policzona.set()
    zwiad = s.atrapy["zwiad_kanalu"]

    def wolny_zwiad(o):
        if o["_job_id"] == "wyg":
            assert policzona.wait(CZEKAJ_S), "procent ma być policzony przed odpowiedzią o adresie"
        return zwiad(o)

    s.cykl([ogloszenie("wyg", 95), ogloszenie("ok", 80)], zwiad_kanalu=wolny_zwiad)
    assert s.pisane == ["ok"]


OFERTY = [
    ("a1", 91, "Alfa", "AI Product Manager"), ("a2", 84, "Alfa", "AI Product Manager"),
    ("b1", 77, "Beta", "AI Product Manager"), ("b2", 93, "Beta", "Senior AI Product Manager"), ("b3", 81, "Beta", "Lead AI Product Manager"),
    ("c1", 60, "Gamma", "AI Product Manager"), ("d1", 88, "Delta", "AI Product Manager"), ("e1", 75, "Epsilon", "AI Product Manager"),
]


@pytest.mark.parametrize("ustawienia", [
    {}, {"limit_cv_dziennie": 2}, {"prog_masowy": 2}, {"prog_masowy": 2, "kolejka": {"sortowanie": '"ocena"'}},
    {"limit_cv_dziennie": 50},
], ids=["bez-limitu", "limit-2", "firma-masowa", "firma-masowa-wg-oceny", "limit-50"])
def test_wynik_koncowy_identyczny_jak_po_kolei(tmp_path, ustawienia):
    wyniki, pisane = [], []
    for nazwa, po_kolei in (("rownolegle", False), ("po-kolei", True)):
        s = Swiat(tmp_path / nazwa, **{k: dict(v) if isinstance(v, dict) else v for k, v in ustawienia.items()})
        w_trakcie = not po_kolei and ustawienia.get("limit_cv_dziennie") != 2
        if w_trakcie:  # ostatni procent przychodzi, gdy pierwsze CV już powstaje
            zaczete = threading.Event()
            s.przy_pisaniu = lambda _job, z=zaczete: z.set()
            s.przed_ocena = lambda p, z=zaczete: p == 60 and z.wait(CZEKAJ_S)
        s.cykl([ogloszenie(*o) for o in OFERTY], po_kolei=po_kolei)
        wyniki.append(s.wynik())
        pisane.append(sorted(s.pisane))
        assert s.naraz == 1 and max(Counter(s.pisane).values()) == 1
        assert bool(s.w_trakcie) == w_trakcie
    assert wyniki[0] == wyniki[1]
    assert pisane[0] == pisane[1]


def test_poziom_1_pokazuje_oferte_w_trakcie_cyklu_i_nic_nie_pisze(tmp_path, monkeypatch):
    s = Swiat(tmp_path, poziom=1)
    widoczna, zapisana = [], threading.Event()
    zapisz = st.Stan.zapisz_bieg
    monkeypatch.setattr(st.Stan, "zapisz_bieg", lambda stan, *a, **k: (zapisz(stan, *a, **k), zapisana.set()))

    def przed_ocena(procent):
        if procent == 76:
            assert zapisana.wait(CZEKAJ_S), "oferta czekała w panelu na ostatni procent"
            widoczna.append([job for job, *_ in s.wynik()["kolejka"]])

    s.przed_ocena = przed_ocena
    s.cykl([ogloszenie("a", 92), ogloszenie("b", 76)])
    assert widoczna == [["a"]]
    assert s.pisane == []
    assert s.wynik()["biegi"] == 1, "wynik pośredni znika po pełnym wyborze"


def test_klikniecie_wlasciciela_idzie_przed_wyzszym_procentem():
    stan = st.Stan(":memory:", 2)
    oferty = [pomoc.oferta(id=i, ocena=f"{p}%") for i, p in ((1, 80), (2, 95), (3, 76), (4, 99))]
    stan.zapisz_bieg({"kolejka": oferty, "pominiete": []})
    for o, zrodlo in zip(oferty, ("automat", "automat", "wlasciciel:strona", "wlasciciel:strona")):
        stan.przejdz(o["tab"], o["id"], st.WYBRANA, zrodlo, "", o)
    assert [a["wiersz"] for a in potok_kolejnosc.wybrane_po_kolei(stan)] == [3, 4, 2, 1]
    stan.zamknij()


@pytest.mark.parametrize("stan_po", [st.ZATRZYMANA, st.CV_GOTOWE, st.ODRZUCONA])
def test_wybor_koncowy_nie_wraca_oferty_z_cyklu_do_pisania(tmp_path, stan_po):
    s = Swiat(tmp_path)
    zaczete, pisz = threading.Event(), s.pisz

    def pisz_i_skoncz(tab, wiersz):
        pisz(tab, wiersz)
        stan = s.stan()
        if stan_po != st.CV_GOTOWE:
            stan.w_zamku(lambda db: db.execute("UPDATE aplikacje SET stan=?", (stan_po,)) and db.commit())
        stan.zamknij()
        zaczete.set()

    s.przed_ocena = lambda p: p == 60 and zaczete.wait(CZEKAJ_S)
    s.cykl([ogloszenie("a", 90), ogloszenie("slaba", 60)], pisz_cv=pisz_i_skoncz)
    assert s.pisane == ["a"]
    assert [job for job, *_ in s.wynik()["kolejka"]] == ["a"]


def test_oddana_oferta_wraca_do_pisania_gdy_serwer_sie_zwolni(tmp_path, monkeypatch):
    """Potok kończy się bez pracy (zajęty serwer): oferta zostaje WYBRANA i dostaje CV przy następnej próbie."""
    s = Swiat(tmp_path)
    monkeypatch.setattr(cykl_wybor.WyborWCyklu, "_odczekaj", lambda _w: None)
    proby, napisane, pisz = [], threading.Event(), s.pisz

    def pisz_za_drugim(tab, wiersz):
        proby.append(wiersz)
        if len(proby) > 1:
            pisz(tab, wiersz)
            napisane.set()

    s.przed_ocena = lambda p: p == 60 and napisane.wait(CZEKAJ_S)
    s.cykl([ogloszenie("a", 90), ogloszenie("slaba", 60)], pisz_cv=pisz_za_drugim)
    assert len(proby) == 2 and s.pisane == ["a"] == s.w_trakcie


def test_pytanie_o_tryb_powstaje_w_trakcie_i_oferta_zostaje_w_kolejce(tmp_path):
    s = Swiat(tmp_path)
    zadane = threading.Event()

    def zatrzymaj(_kon, _mag, stan, _wyniki, o, kto, **_kw):
        if "pyta" not in o["tytul"]:
            return ""
        stan.przejdz(o["tab"], o["id"], st.DECYZJA, kto, cykl_wybor.wybor_trybu.PYTANIE, o)
        zadane.set()
        return cykl_wybor.wybor_trybu.PYTANIE

    s.przed_ocena = lambda p: p == 60 and zadane.wait(CZEKAJ_S)
    s.cykl([ogloszenie("pyta", 90), ogloszenie("slaba", 60)], zatrzymaj_wybor=zatrzymaj)
    assert zadane.is_set() and s.pisane == []
    assert [job for job, *_ in s.wynik()["kolejka"]] == ["pyta"]


class Koord:
    """Koordynator po pobraniu ofert; `padl` udaje błąd kroku."""

    wersja_koszykow, padl = "", False

    def zakonczony(self, _krok):
        return True

    def ktorys_padl(self, _kroki):
        return self.padl


def _wybor(tmp_path, oferty):
    k = pomoc.kon(2, limit_cv_dziennie=999)
    k.dane["sciezki"].update(stan_db=str(tmp_path / "stan.db"), wyniki=str(tmp_path / "wyniki"))
    magazyn = SimpleNamespace(kandydaci=lambda: [dict(o) for o in oferty], wyslane=lambda: [])
    w = cykl_wybor.WyborWCyklu(SimpleNamespace(kon=k), magazyn, Koord(), zatrzymaj_fn=lambda *_a, **_k: "")
    dzis = datetime.date.today().isoformat()
    for o in oferty:
        o["posted"] = dzis
    return w


def test_dwa_watki_naraz_nie_biora_blizniakow(tmp_path):
    w = _wybor(tmp_path, [_o(1, 90, "Alfa", "Lead"), _o(2, 90, "Alfa", "Lead")])
    start, wziete = threading.Barrier(2), []

    def wez():
        start.wait(CZEKAJ_S)
        wziete.append(w.nastepna())

    watki = [threading.Thread(target=wez) for _ in range(2)]
    for t in watki:
        t.start()
    for t in watki:
        t.join(CZEKAJ_S)
    assert len(w.wziete) == 1
    assert {x for x in wziete if x} == set(w.wziete)  # drugi wątek najwyżej ponawia tę samą, niezaczętą ofertę


def test_po_padzie_kroku_wybor_w_trakcie_nie_bierze_nowych(tmp_path):
    w = _wybor(tmp_path, [_o(1)])
    w.koord.padl = True
    assert w.nastepna() is None and w.wziete == {}
    w.koord.padl = False
    assert w.nastepna() == (625, 1)


def test_oferta_do_drugiego_sprawdzenia_czeka_na_koniec_ocen(tmp_path):
    """Procent z ⚠️ policzony na starszej wersji bazy faktów może się jeszcze zmienić, więc oferta nie idzie do pisania."""
    s = Swiat(tmp_path, poziom=1)
    ocen = s._ocen

    def z_brakiem(wymogi, *a, **k):
        w = ocen(wymogi, *a, **k)
        w["oceny"][0]["ocena"] = "⚠️"
        return w

    s.cykl([ogloszenie("a", 90)], ocen_wymogi=z_brakiem)
    magazyn = MagazynSqlite(s.kon, tylko_odczyt=True)
    dzien = datetime.date.today()
    try:
        wersja = dopasowanie_magazyn.odczytaj(magazyn.wiersze_odsiewu(625)[0])["wersja_koszykow"]
        koord = SimpleNamespace(wersja_koszykow=wersja, zakonczony=lambda krok: krok != "ocena")
        assert nieustalone(magazyn, s.kon, koord, {}, dzien) == []
        koord.wersja_koszykow = "nowsza"
        assert [o["job_id"] for o in nieustalone(magazyn, s.kon, koord, {}, dzien)] == ["a"]
        koord.zakonczony = lambda _krok: True
        assert nieustalone(magazyn, s.kon, koord, {}, dzien) == []
    finally:
        magazyn.zamknij()


@pytest.mark.parametrize(("poziom", "dostawca", "pisze"), [(1, "chatgpt", False), (2, "chatgpt", True), (2, "ollama", False)])
def test_kiedy_cykl_pisze_w_trakcie_ocen(tmp_path, poziom, dostawca, pisze):
    w = _wybor(tmp_path, [_o(1)])
    w.kon.dane["poziom"], w.kon.dane["modele"] = poziom, {"dostawca": dostawca}
    assert w.pisze() is pisze


# --- Reguła wstrzymania: oferta czeka tylko na te nieustalone, które mogą zmienić jej wynik ---

def _gotowe(oferty, czekaja=(), wziete=frozenset(), zuzyte=0, pobieranie=False, **ust):
    k = pomoc.kon(2, **{"limit_cv_dziennie": 999, **ust})
    wynik = wybor.wybierz(list(oferty), [], [], k, dzis=pomoc.DZIS, zuzyte_dzis=zuzyte, wziete=wziete)
    return [o["id"] for o in cykl_wybor.gotowe_do_pisania(wynik, list(czekaja), wziete, k, zuzyte, pobieranie)]


def _o(nr, procent=90, firma=None, tytul=None):
    return pomoc.oferta(id=nr, ocena=f"{procent}%", **({"firma": firma} if firma else {}), **({"tytul": tytul} if tytul else {}))


@pytest.mark.parametrize(("oferty", "czekaja", "opcje", "oczekiwane"), [
    ([_o(1, 80), _o(2, 95)], [], {}, [2, 1]),
    ([_o(1, 80, "Alfa", "Lead")], [_o(2, 0, "Alfa", "Lead")], {}, []),
    ([_o(1, 80, "Alfa", "Lead")], [_o(2, 0, "Alfa", "Inna rola")], {}, [1]),
    ([_o(1, 80, "Alfa")], [_o(2, 0, "Alfa")], {"prog_masowy": 1}, []),
    ([_o(1, 80, "Alfa")], [_o(2, 0, "Beta")], {"prog_masowy": 1}, [1]),
    ([_o(1, 80, "Alfa"), _o(2, 90, "Alfa")], [], {"pobieranie": True}, [2]),
    ([_o(1, 80, "Alfa"), _o(2, 90, "Alfa")], [], {"pobieranie": True, "prog_masowy": 1}, []),
    ([_o(1, 80, "Alfa"), _o(2, 90, "Alfa")], [], {"prog_masowy": 1}, [2]),
    ([_o(1), _o(2)], [_o(3)], {"limit_cv_dziennie": 2}, []),
    ([_o(1)], [_o(3)], {"limit_cv_dziennie": 2}, [1]),
    ([_o(1)], [_o(3)], {"limit_cv_dziennie": 3, "zuzyte": 2}, []),
    ([_o(1)], [], {"limit_cv_dziennie": 5, "pobieranie": True}, []),
], ids=["wg-procentu", "blizniak-czeka", "inna-rola", "firma-przekroczy-prog", "inna-firma", "jedna-na-firme-w-pobieraniu",
        "masowa-w-pobieraniu", "masowa-po-pobraniu", "limit-za-maly", "limit-wystarcza", "limit-zuzyty", "limit-w-pobieraniu"])
def test_regula_wstrzymania(oferty, czekaja, opcje, oczekiwane):
    for o in oferty:
        o["posted"] = "2026-11-04" if o["id"] == 1 else "2026-11-03"
    assert _gotowe(oferty, czekaja, **opcje) == oczekiwane


def test_wzieta_oferta_zostaje_w_kolejce_i_zajmuje_miejsce_blizniaka_oraz_firmy():
    k = pomoc.kon(2, prog_masowy=1)
    wzieta, blizniak, z_firmy = _o(1, 80, "Alfa", "Lead"), _o(2, 95, "Alfa", "Lead"), _o(3, 99, "Alfa", "Inna")
    wynik = wybor.wybierz([wzieta, blizniak, z_firmy], [], [], k, dzis=pomoc.DZIS, wziete={(625, 1)})
    assert [o["id"] for o in wynik["kolejka"]] == [1]
    powody = {o["id"]: o["powod"] for o in wynik["pominiete"]}
    assert powody[2] == wybor.DUPLIKAT_KOLEJKI and powody[3].startswith("masowy nadawca")
