"""Decyzje kryteriów z wartości modelu pól (odsiew/model_decyzje.py) i zasada dowodu (odsiew/model_dowod.py).

Kod liczy decyzje na ustawieniach konta w pamięci (`odsiew/skrypt_ustawienia.py`), bez plików konta, bazy i modelu.
Dane to krótkie, zmyślone fragmenty ogłoszeń; wartości modelu podaje test.
"""

import pomoc  # noqa: F401 — dokłada korzeń repozytorium do sys.path
import pytest

from automat import ustawienia_klucze as uk
from automat import ustawienia_schemat as us
from odsiew import model_dowod as md
from odsiew import model_porownanie as mp
from odsiew import skrypt_ocena as so
from odsiew import skrypt_ustawienia as su
from odsiew import tryb_agent, tryb_pracy, tryb_zapis
from odsiew import ustawienia as ust
from odsiew.model_decyzje import ocena_z_wartosci

OPIS_ZDALNY = "Szukamy osoby do automatyzacji marketingu. Praca w 100% zdalna, z domu. Umowa B2B, 20 000 - 30 000 PLN."
OPIS_BIURO = "Szukamy osoby do automatyzacji marketingu. Praca stacjonarna w biurze w Gdańsku. Umowa o pracę."
PROFIL = {"tryb_pracy": ["zdalna"], "forma_umowy": ["UoP"], "prog_stawki": 25000, "waluta_stawki": "PLN",
          "rozliczenie_stawki": "netto"}


@pytest.fixture
def konto(monkeypatch):
    """Ustawia konto i Profil w pamięci; przywraca stan modułu ustawień po teście."""
    for nazwa in su.POLA:
        monkeypatch.setattr(ust, nazwa, getattr(ust, nazwa))

    def ustaw(dane=None, kraj_kod=None, **preferencje):
        kandydat = {"kraj": "Polska", "preferencje": {**PROFIL, **preferencje}}
        if kraj_kod is not None:
            kandydat["kraj_kod"] = kraj_kod
        su.zastosuj(dane or {}, kandydat)

    ustaw()
    return ustaw


def rekord(opis=OPIS_ZDALNY, **pola):
    return {"oferta": "625/1", "zrodlo": "linkedin", "tytul": "Specjalista ds. automatyzacji", "firma": "Studio Gamma",
            "opis": opis, **pola}


def decyzja(kryterium, wartosci, r=None):
    return md.ocena_modelu(kryterium, wartosci, r or rekord())


# --- decyzje z wartości modelu ---

@pytest.mark.parametrize(("tryby", "work_mode", "oczekiwana"), [
    (["zdalna"], "zdalna", so.PRZECHODZI),
    (["zdalna"], "lokalna", so.ODPADA),
    (["stacjonarna"], "lokalna", so.PRZECHODZI),
    (["zdalna", "hybrydowa"], "hybrydowa", so.PRZECHODZI),
    (["zdalna"], None, so.NIE_WIEM),
    (["zdalna"], "biuro", so.NIE_WIEM),
])
def test_tryb_z_profilu_zmienia_decyzje(konto, tryby, work_mode, oczekiwana):
    konto(tryb_pracy=tryby)
    o = ocena_z_wartosci("tryb pracy", {"work_mode": work_mode}, rekord())
    assert (o["decyzja"], o["krok"]) == (oczekiwana, "model")
    assert set(o) == {"kryterium", "decyzja", "powod", "cytat", "krok"}


@pytest.mark.parametrize(("kraj_kod", "kraje", "oczekiwana"), [
    (None, ["pl", "DE"], so.PRZECHODZI),
    ("PL", ["DE"], so.ODPADA),
    ("DE", ["pl", "DE"], so.PRZECHODZI),
    ("de", ["PL"], so.ODPADA),
    ("PL", [], so.NIE_WIEM),
    ("PL", None, so.NIE_WIEM),
    ("PL", {"nieczytelne": 1}, so.NIE_WIEM),
])
def test_kod_kraju_z_profilu_zmienia_decyzje(konto, kraj_kod, kraje, oczekiwana):
    konto(kraj_kod=kraj_kod)
    o = ocena_z_wartosci("kraj zamieszkania", {"candidate_allowed_countries": kraje}, rekord())
    assert o["decyzja"] == oczekiwana
    if oczekiwana == so.NIE_WIEM:
        assert o["powod"] == "model nie podał krajów kandydata"


@pytest.mark.parametrize(("formy", "wartosci", "oczekiwana"), [
    (["UoP"], {"contract_type": ["umowa o pracę"]}, so.PRZECHODZI),
    (["UoP"], {"contract_type": ["B2B"]}, so.ODPADA),
    (["UoP"], {"contract_type": [], "salary": [{"min": 1, "contract_type": "umowa o pracę"}]}, so.PRZECHODZI),
    (["UoP"], {"contract_type": []}, so.NIE_WIEM),
    (["UoP"], {"contract_type": [None, ""]}, so.NIE_WIEM),
    ([], {"contract_type": ["B2B"]}, so.PRZECHODZI),
])
def test_forma_umowy(konto, formy, wartosci, oczekiwana):
    konto(forma_umowy=formy)
    assert ocena_z_wartosci("forma umowy", wartosci, rekord())["decyzja"] == oczekiwana


def _pensja(*widelki):
    return {"salary": [dict(zip(("min", "max", "currency", "period"), w)) for w in widelki]}


@pytest.mark.parametrize(("wartosci", "oczekiwana", "w_powodzie"), [
    (_pensja((20000, 30000, "PLN", "miesiąc")), so.PRZECHODZI, "górny koniec ≈ 30 000"),
    (_pensja((15000, 20000, "PLN", "miesiąc")), so.ODPADA, "górny koniec ≈ 20 000"),
    (_pensja((None, 150, "PLN", "godzina")), so.PRZECHODZI, "≈ 25 200"),
    (_pensja((None, 6000, "EUR", "miesiąc")), so.PRZECHODZI, "≈ 25 560"),
    (_pensja((10000, None, "PLN", "miesiąc")), so.NIE_WIEM, "tylko dolna granica"),
    (_pensja((30000, None, "PLN", "miesiąc")), so.PRZECHODZI, "tylko dolna granica"),
    (_pensja((None, 9000, "CHF", "miesiąc")), so.NIE_WIEM, "bez okresu albo kursu"),
    (_pensja((None, 9000, "PLN", None)), so.NIE_WIEM, "bez okresu albo kursu"),
    (_pensja((None, 30000, "PLN", "miesiąc"), (None, 10000, "PLN", "miesiąc")), so.PRZECHODZI, "netto/brutto nie porównane"),
])
def test_pensja_z_widelek_modelu(konto, wartosci, oczekiwana, w_powodzie):
    o = ocena_z_wartosci("pensja", wartosci, rekord())
    assert o["decyzja"] == oczekiwana and w_powodzie in o["powod"]


def test_sama_dolna_granica_ponizej_progu_to_nie_wiem(konto):
    o = decyzja("pensja", _pensja((10000, None, "PLN", "miesiąc")), rekord("Pensja od 10000 PLN."))
    assert o["decyzja"] == so.NIE_WIEM and "decyzja_modelu" not in o


@pytest.mark.parametrize("bez_widelek", [so.PRZECHODZI, so.NIE_WIEM])
@pytest.mark.parametrize("salary", [[], None, "brak", [{"min": "dużo", "max": None}]])
def test_pensja_bez_widelek_z_ustawien(konto, bez_widelek, salary):
    konto(dane={"odsiew_skrypt": {"pensja": {"bez_widelek": bez_widelek}}})
    o = ocena_z_wartosci("pensja", {"salary": salary}, rekord())
    assert (o["decyzja"], o["powod"]) == (bez_widelek, "model nie podał widełek")


def test_prog_zero_wylacza_pensje(konto):
    konto(prog_stawki=0)
    o = decyzja("pensja", _pensja((1000, 2000, "PLN", "miesiąc")))
    assert o["decyzja"] == so.PRZECHODZI and "decyzja_modelu" not in o


def test_przeliczenie_z_pol_stawki(konto):
    konto(dane={"stawka": {"godziny_miesiaca": 100}})
    assert ocena_z_wartosci("pensja", _pensja((None, 150, "PLN", "godzina")), rekord())["decyzja"] == so.ODPADA


@pytest.mark.parametrize(("obszar", "oczekiwana", "powod"), [
    ("automatyzacja", so.PRZECHODZI, "na liście pasujących"),
    ("programowanie", so.ODPADA, "na liście odpadających"),
    ("ogrodnictwo", so.NIE_WIEM, "model nie podał obszaru z listy"),
    (None, so.NIE_WIEM, "model nie podał obszaru z listy"),
])
def test_obszar_roli(konto, obszar, oczekiwana, powod):
    konto(dane={"odsiew": {"obszary_pasuja": ["automatyzacja"], "obszary_odpadaja": ["programowanie"]}})
    o = decyzja("stanowisko", {"obszar_roli": obszar})
    assert o["decyzja"] == oczekiwana and powod in o["powod"]


def test_obie_listy_obszarow_puste(konto):
    konto(dane={"odsiew": {"obszary_pasuja": [], "obszary_odpadaja": []}})
    o = decyzja("stanowisko", {"obszar_roli": "programowanie"})
    assert (o["decyzja"], o["powod"]) == (so.NIE_WIEM, "brak list obszarów w ustawieniach")


@pytest.mark.parametrize("kryterium", ["miasto", "język"])
@pytest.mark.parametrize("wartosci", [{}, None, {"work_mode": "zdalna"}])
def test_kryterium_bez_pola_modelu(konto, kryterium, wartosci):
    o = decyzja(kryterium, wartosci)
    assert (o["kryterium"], o["decyzja"], o["powod"], o["krok"]) == (kryterium, so.NIE_WIEM, "kryterium bez pola modelu", "model")


# --- zasada dowodu ---

def test_cytat_trybu_spoza_tekstu_to_nie_wiem(konto):
    o = decyzja("tryb pracy", {"work_mode": "lokalna", "work_mode_quote": "Praca stacjonarna w Krakowie"}, rekord(OPIS_BIURO))
    assert (o["decyzja"], o["decyzja_modelu"]) == (so.NIE_WIEM, so.ODPADA)
    assert o["powod"].startswith("model: odpada (tryb według modelu: stacjonarna")
    assert o["powod"].endswith("ale cytatu modelu nie ma w danych oferty → do potwierdzenia")


def test_cytat_trybu_z_naglowka_portalu_jest_dowodem(konto):
    r = rekord("Zespół marketingu.", tryb_z_portalu="Praca stacjonarna")
    o = decyzja("tryb pracy", {"work_mode": "lokalna", "work_mode_quote": "praca  stacjonarna"}, r)
    assert o["decyzja"] == so.ODPADA


def test_przechodzi_bez_slow_trybu_to_nie_wiem(konto):
    o = decyzja("tryb pracy", {"work_mode": "zdalna", "work_mode_quote": "Szukamy osoby do automatyzacji marketingu"})
    assert (o["decyzja"], o["decyzja_modelu"]) == (so.NIE_WIEM, so.PRZECHODZI)
    assert "cytat nie zawiera słów trybu z ustawień" in o["powod"]


def test_odpada_z_cytatem_ze_slowem_zdalnosci_to_nie_wiem(konto):
    r = rekord("Praca stacjonarna, raz w tygodniu z domu.")
    o = decyzja("tryb pracy", {"work_mode": "lokalna", "work_mode_quote": "Praca stacjonarna, raz w tygodniu z domu"}, r)
    assert (o["decyzja"], o["decyzja_modelu"]) == (so.NIE_WIEM, so.ODPADA)
    assert "cytat zawiera słowo zdalności „z domu”" in o["powod"]


def test_odpada_bez_slow_trybu_modelu_to_nie_wiem(konto):
    o = decyzja("tryb pracy", {"work_mode": "hybrydowa", "work_mode_quote": "Praca stacjonarna w biurze"}, rekord(OPIS_BIURO))
    assert o["decyzja"] == so.NIE_WIEM and "cytat nie zawiera słów trybu „hybrydowa”" in o["powod"]


def test_lista_slow_zdalnosci_z_ustawien_zmienia_dowod(konto):
    r = rekord("Praca stacjonarna, czasem telepraca.")
    w = {"work_mode": "lokalna", "work_mode_quote": "Praca stacjonarna, czasem telepraca"}
    assert decyzja("tryb pracy", w, r)["decyzja"] == so.ODPADA
    konto(dane={"odsiew_skrypt": {"tryb": {"slowa_zdalnosci": ["telepraca"]}}})
    assert decyzja("tryb pracy", w, r)["decyzja"] == so.NIE_WIEM
    # przy pracy zdalnej w Profilu słowo zdalności potwierdza „przechodzi” także bez słów sita
    w2 = {"work_mode": "zdalna", "work_mode_quote": "czasem telepraca"}
    assert decyzja("tryb pracy", w2, r)["decyzja"] == so.PRZECHODZI
    konto(dane={"odsiew_skrypt": {"tryb": {"slowa_zdalnosci": []}}})
    assert decyzja("tryb pracy", w2, r)["decyzja"] == so.NIE_WIEM


def test_slowa_sita_z_ustawien_w_dowodzie(konto):
    w = {"work_mode": "zdalna", "work_mode_quote": "Praca w 100% zdalna"}
    assert decyzja("tryb pracy", w)["decyzja"] == so.PRZECHODZI
    konto(dane={"odsiew_skrypt": {"tryb": {"slowa_zdalna": ["telepraca*"], "slowa_zdalnosci": ["wfh"]}}})
    assert decyzja("tryb pracy", w)["decyzja"] == so.NIE_WIEM


def test_umowa_modelu_bez_wzorca_w_danych_to_nie_wiem(konto):
    o = decyzja("forma umowy", {"contract_type": ["umowa o pracę"]}, rekord("Dołącz do zespołu marketingu."))
    assert (o["decyzja"], o["decyzja_modelu"]) == (so.NIE_WIEM, so.PRZECHODZI)
    assert "dane nie potwierdzają formy z ustawień (w danych: brak)" in o["powod"]


def test_umowa_potwierdzona_w_danych(konto):
    o = decyzja("forma umowy", {"contract_type": ["umowa o pracę"]}, rekord(OPIS_BIURO))
    assert o["decyzja"] == so.PRZECHODZI and o["powod"].endswith("dowód w danych: UoP")
    o = decyzja("forma umowy", {"contract_type": ["B2B"]}, rekord(OPIS_ZDALNY))
    assert o["decyzja"] == so.ODPADA and o["powod"].endswith("dowód w danych: B2B")


def test_odpada_umowy_gdy_dane_maja_tez_forme_z_profilu(konto):
    r = rekord("Umowa B2B albo umowa o pracę.")
    assert decyzja("forma umowy", {"contract_type": ["B2B"]}, r)["decyzja"] == so.ODPADA
    o = decyzja("forma umowy", {"contract_type": ["B2B", "umowa zlecenie"]}, r)
    assert o["decyzja"] == so.ODPADA


def test_kwota_widelek_spoza_danych_to_nie_wiem(konto):
    o = decyzja("pensja", _pensja((15000, 20000, "PLN", "miesiąc")), rekord("Wynagrodzenie 15 000 - 18 000 PLN."))
    assert (o["decyzja"], o["decyzja_modelu"]) == (so.NIE_WIEM, so.ODPADA)
    assert "kwot modelu nie ma w danych oferty" in o["powod"]


@pytest.mark.parametrize("r", [rekord("Wynagrodzenie 15 000 - 20 000 PLN."),
                               rekord("Zespół.", widelki_od=15000, widelki_do=20000)])
def test_kwota_widelek_w_danych(konto, r):
    assert decyzja("pensja", _pensja((15000, 20000, "PLN", "miesiąc")), r)["decyzja"] == so.ODPADA


@pytest.mark.parametrize(("r", "kraje", "oczekiwana", "decyzja_modelu"), [
    (rekord("Zespół w Berlinie.", lokalizacja="Berlin"), ["PL"], so.NIE_WIEM, so.PRZECHODZI),
    (rekord("Zespół.", lokalizacja="Warszawa, Polska"), ["PL"], so.PRZECHODZI, None),
    (rekord("Remote, Europe."), ["PL"], so.PRZECHODZI, None),
    (rekord("Zespół w Berlinie.", lokalizacja="Berlin"), ["DE"], so.ODPADA, None),
    (rekord("We hire in Poland and Germany."), ["DE"], so.NIE_WIEM, so.ODPADA),
])
def test_kraj_wobec_danych(konto, r, kraje, oczekiwana, decyzja_modelu):
    o = decyzja("kraj zamieszkania", {"candidate_allowed_countries": kraje}, r)
    assert (o["decyzja"], o.get("decyzja_modelu")) == (oczekiwana, decyzja_modelu)


def test_regiony_z_ustawien_w_dowodzie_kraju(konto):
    r = rekord("Remote role, LATAM.")
    assert decyzja("kraj zamieszkania", {"candidate_allowed_countries": ["PL"]}, r)["decyzja"] == so.NIE_WIEM
    konto(dane={"odsiew_skrypt": {"kraj": {"regiony_dopuszczone": ["LATAM"]}}})
    assert decyzja("kraj zamieszkania", {"candidate_allowed_countries": ["PL"]}, r)["decyzja"] == so.PRZECHODZI


def test_obszar_roli_bez_zasady_dowodu(konto):
    o = decyzja("stanowisko", {"obszar_roli": "programowanie"}, rekord("Bez słowa o roli."))
    assert o["decyzja"] == so.ODPADA and "decyzja_modelu" not in o


def test_dane_jak_w_prototypie():
    r = {"rodzaj_umowy": "B2B", "widelki_od": 1, "widelki_do": None, "lokalizacja": "Kraków",
         "wymagana_lokalizacja_kandydata": "", "opis": "Opis.", "tytul": "Tytuł", "tryb_z_portalu": "zdalna"}
    assert md.dane(r) == "B2B 1  Kraków  Opis."


def test_tryb_z_modelu_bez_modulu_trybu_i_agenta(konto, monkeypatch):
    def zakazane(*a, **k):
        raise AssertionError("wynik trybu z modelu nie przechodzi przez moduł trybu ani agenta trybu")

    for modul in (tryb_zapis, tryb_agent, tryb_pracy):
        for nazwa in dir(modul):
            if callable(getattr(modul, nazwa)) and getattr(getattr(modul, nazwa), "__module__", "") == modul.__name__:
                monkeypatch.setattr(modul, nazwa, zakazane)
    for wartosci in ({"work_mode": "zdalna", "work_mode_quote": "Praca w 100% zdalna"},
                     {"work_mode": "lokalna", "work_mode_quote": "nie ma"}, {}):
        o = decyzja("tryb pracy", wartosci)
        assert set(o) <= {"kryterium", "decyzja", "powod", "cytat", "krok", "decyzja_modelu"}


def test_nowe_moduly_nie_importuja_modulu_trybu():
    for modul in (md, mp, __import__("odsiew.model_decyzje", fromlist=["x"])):
        tekst = open(modul.__file__, encoding="utf-8").read()
        assert "tryb_zapis" not in tekst and "tryb_agent" not in tekst and "tryb_pracy import" not in tekst


# --- ustawienia panelu ---

def test_klucze_panelu():
    klucze = uk.po_nazwie()
    k = klucze["odsiew_skrypt.tryb.slowa_zdalnosci"]
    assert k.domyslna == ["*remote*", "zdaln*", "*home*", "z domu", "*anywhere*", "wfh", "*virtual*"]
    assert (k.zakladka, k.sekcja, k.typ, k.plik, k.zwiniete) == ("odsiew", "Odsiew skryptem: tryb pracy", "lista", "O", True)
    assert "odsiew_skrypt_portali.pracuj.tryb.slowa_zdalnosci" in klucze
    k = klucze["kraj_kod"]
    assert (k.zakladka, k.sekcja, k.typ, k.plik, k.domyslna) == ("profil", "Dane kontaktowe", "tekst", "K", "PL")


@pytest.mark.parametrize(("wpis", "zmiana", "blad"), [("de", "DE", None), ("Polska", None, "dwuliterowy"), ("P1", None, "dwuliterowy")])
def test_kod_kraju_z_panelu(wpis, zmiana, blad):
    k = uk.po_nazwie()["kraj_kod"]
    zmiany, bledy = us.zbierz_zmiany((k,), {"kraj_kod": [wpis]}, {"K": {}})
    assert zmiany.get("K", {}).get(("kraj_kod",)) == zmiana
    assert (blad in bledy.get("kraj_kod", "")) if blad else not bledy


def test_tlumacz_ustawien_prototypu():
    proto = {"tryb": {"slowa_zdalnosci": ["wfh"]}, "kraj": {"kod_kraju": "DE"},
             "stanowisko": {"obszary_pasuja": ["a"], "obszary_odpadaja": ["b"]},
             "model": {"weryfikuj_odrzucenia": []}}
    dane = su.z_prototypu(proto)
    assert dane["odsiew_skrypt"]["weryfikuj_odrzucenia"] == []
    assert dane["odsiew_skrypt"]["tryb"] == {"slowa_zdalnosci": ["wfh"]}
    assert dane["odsiew"] == {"obszary_pasuja": ["a"], "obszary_odpadaja": ["b"]}
    assert su.kandydat_z_prototypu(proto)["kraj_kod"] == "DE"


def test_porownanie_z_krokiem_8_prototypu(konto):
    wartosci = {"work_mode": "lokalna", "work_mode_quote": "nie ma", "contract_type": ["umowa o pracę"]}
    pozycje = [{"rekord": rekord(OPIS_BIURO), "krok8_wartosci": wartosci, "odsiew": [
        {"kryterium": "tryb pracy", "decyzja": so.NIE_WIEM, "decyzja_modelu": so.ODPADA, "krok": 8, "powod": ""},
        {"kryterium": "forma umowy", "decyzja": so.ODPADA, "krok": 8, "powod": ""},
        {"kryterium": "pensja", "decyzja": so.ODPADA, "krok": 6, "powod": ""}]}]
    wynik = mp.porownaj(pozycje)
    assert wynik["zmiany_dowodu"] == {("tryb pracy", so.ODPADA): 1}
    assert [(r["kryterium"], r["nasza"], r["wzorzec"]) for r in wynik["roznice"]] == [("forma umowy", so.PRZECHODZI, so.ODPADA)]
    assert any("różnic: 1" in linia for linia in mp.raport(wynik))
