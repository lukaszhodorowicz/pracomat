"""Odsiew skryptem, krok 1: wynik kroku, trzy bramki (duplikat wysłanej, czarna lista firm, długość opisu) i porównywarka.

Bramki liczą kod produkcji na ustawieniach konta w pamięci (`odsiew/skrypt_ustawienia.py`), bez plików konta,
bazy ani modelu. Dane to krótkie, zmyślone fragmenty ogłoszeń.
"""

import json
from pathlib import Path

import pomoc  # noqa: F401 — dokłada korzeń repozytorium do sys.path
import pytest

from automat import slad
from odsiew import skrypt_bramki as sb
from odsiew import skrypt_ocena as so
from odsiew import skrypt_porownanie as sp
from odsiew import skrypt_ustawienia as su
from odsiew import ustawienia as ust

FIXTURE = Path(__file__).parent / "fixtures" / "odsiew-k7-oczekiwane.json"
BLOKADA_PRZYKLADOWA = [{"nazwa": "Mglarnik / Zefiryn", "wzorzec": r"\b(mglarnik|zefiryn)\b", "powod": "próba"}]
WYSLANA = {
    "id": 41,
    "Status aplikacji": "WYSŁANE 2026-12-01",
    "Job Title": "Specjalista ds. automatyzacji marketingu — CRM",
    "Company": "Studio Alfa sp. z o.o.",
    "Job ID": "",
    "Job URL": "https://example.test/oferta/41",
}


@pytest.fixture
def konto(monkeypatch):
    """Ustawia konto w pamięci i przywraca stan modułu ustawień po teście."""
    for nazwa in su.POLA:
        monkeypatch.setattr(ust, nazwa, getattr(ust, nazwa))

    def ustaw(dane=None):
        su.zastosuj(dane or {})

    ustaw()
    return ustaw


def rekord(**pola):
    wynik = {"oferta": "625/1", "zrodlo": "linkedin", "url": "https://example.test/oferta/1",
             "tytul": "Specjalista ds. automatyzacji", "firma": "Studio Gamma", "opis": "Budujesz przepływy. " * 40}
    wynik.update(pola)
    return wynik


# --- wynik kroku ---

def test_wynik_kroku_wybiera_najsilniejsza_decyzje():
    oc = [so.ocena("a", so.PRZECHODZI, ""), so.ocena("b", so.NIE_WIEM, ""), so.ocena("c", so.DO_WERYFIKACJI, "")]
    assert so.wynik_kroku(oc) == so.DO_WERYFIKACJI
    assert so.wynik_kroku([*oc, so.ocena("d", so.DO_SPRAWDZENIA, "")]) == so.DO_SPRAWDZENIA
    assert so.wynik_kroku([*oc, so.ocena("e", so.ODPADA, ""), so.ocena("d", so.DO_SPRAWDZENIA, "")]) == so.ODPADA
    assert so.wynik_kroku([so.ocena("a", so.PRZECHODZI, "")]) == so.PRZECHODZI


def test_ocena_ma_pola_kroku_i_odrzuca_nieznana_decyzje():
    o = so.ocena("długość opisu", so.DO_SPRAWDZENIA, "krótki", "cytat", krok=1)
    assert o == {"kryterium": "długość opisu", "decyzja": "do sprawdzenia", "powod": "krótki", "cytat": "cytat", "krok": 1}
    with pytest.raises(ValueError):
        so.ocena("x", "może", "")
    assert so.decyzja_porownania({"decyzja": so.DO_WERYFIKACJI, "decyzja_skryptu": so.ODPADA}) == so.ODPADA


# --- duplikat wysłanej ---

def test_duplikat_ta_sama_rola_po_normalizacji_odpada(konto):
    r = rekord(tytul="Specjalista ds. automatyzacji marketingu - CRM", firma="Studio Alfa")
    o = sb.duplikat(r, [WYSLANA])
    assert (o["kryterium"], o["decyzja"], o["krok"]) == ("duplikat wysłanej", so.ODPADA, 1)
    assert "41" in o["powod"]


def test_duplikat_inna_rola_tej_samej_firmy_przechodzi(konto):
    o = sb.duplikat(rekord(tytul="Specjalista ds. treści", firma="Studio Alfa"), [WYSLANA])
    assert o["decyzja"] == so.PRZECHODZI


def test_duplikat_pusta_lista_kluczy_wylacza_bramke(konto):
    konto({"wzorce": {"klucze_duplikatu": {"odsiew_wyslane": []}}})
    r = rekord(tytul="Specjalista ds. automatyzacji marketingu - CRM", firma="Studio Alfa")
    o = sb.duplikat(r, [WYSLANA])
    assert o["decyzja"] == so.PRZECHODZI
    assert "wyłączone" in o["powod"]


def test_duplikat_bierze_prawdziwy_wiersz_gdy_podany(konto):
    wiersz = {"Job Title": WYSLANA["Job Title"], "Company": "Studio Alfa", "Job ID": "", "Job URL": ""}
    assert sb.duplikat(rekord(tytul="Inna", firma="Inna"), [WYSLANA], wiersz=wiersz)["decyzja"] == so.ODPADA


# --- czarna lista firm ---

def test_czarna_lista_wpis_regex_z_ustawien_trafia_podobna_nazwa_nie(konto):
    assert sb.czarna_lista_firm(rekord(firma="Zefiryn"))["decyzja"] == so.PRZECHODZI
    konto(su.z_prototypu({"bramki": {"firmy_blokowane": BLOKADA_PRZYKLADOWA}}))
    assert sb.czarna_lista_firm(rekord(firma="Zefiryn"))["decyzja"] == so.ODPADA
    assert "Mglarnik / Zefiryn" in sb.czarna_lista_firm(rekord(firma="Mglarnik Global"))["powod"]
    assert sb.czarna_lista_firm(rekord(firma="Mglarnikowo Studio"))["decyzja"] == so.PRZECHODZI


def test_czarna_lista_nadpisanie_dla_zrodla(konto):
    konto({**su.z_prototypu({"bramki": {"firmy_blokowane": BLOKADA_PRZYKLADOWA}}), "wzorce_portali": {"justjoin": {"firmy_blokowane": ["Studio Beta"]}}})
    assert sb.czarna_lista_firm(rekord(zrodlo="justjoin", firma="Studio Beta"))["decyzja"] == so.ODPADA
    assert sb.czarna_lista_firm(rekord(zrodlo="justjoin", firma="Zefiryn"))["decyzja"] == so.PRZECHODZI
    assert sb.czarna_lista_firm(rekord(zrodlo="linkedin", firma="Studio Beta"))["decyzja"] == so.PRZECHODZI
    assert sb.czarna_lista_firm(rekord(zrodlo="linkedin", firma="Zefiryn"))["decyzja"] == so.ODPADA


# --- długość opisu ---

@pytest.mark.parametrize(("znakow", "decyzja"), [(399, so.DO_SPRAWDZENIA), (400, so.DO_SPRAWDZENIA), (401, so.PRZECHODZI)])
def test_dlugosc_opisu_prog_wlacznie(konto, znakow, decyzja):
    konto({"progi": {"prog_opisu_znakow": 400}})
    o = sb.dlugosc_opisu(rekord(opis="a" * znakow))
    assert o["decyzja"] == decyzja
    assert f"{znakow} znaków" in o["powod"]


def test_dlugosc_opisu_prog_z_panelu_i_nadpisanie_dla_zrodla(konto):
    konto({"progi": {"prog_opisu_znakow": 100}, "progi_portali": {"justjoin": {"prog_opisu_znakow": 500}}})
    assert sb.dlugosc_opisu(rekord(zrodlo="linkedin", opis="a" * 300))["decyzja"] == so.PRZECHODZI
    assert sb.dlugosc_opisu(rekord(zrodlo="justjoin", opis="a" * 300))["decyzja"] == so.DO_SPRAWDZENIA


def test_bramki_licza_wszystkie_trzy_bez_przerywania(konto):
    konto(su.z_prototypu({"bramki": {"firmy_blokowane": BLOKADA_PRZYKLADOWA}}))
    r = rekord(tytul=WYSLANA["Job Title"], firma="Zefiryn", opis="krótko")
    oceny = sb.bramki(r, [{**WYSLANA, "Company": "Zefiryn"}])
    assert [(o["kryterium"], o["decyzja"]) for o in oceny] == [
        ("duplikat wysłanej", so.ODPADA), ("czarna lista firm", so.ODPADA), ("długość opisu", so.DO_SPRAWDZENIA)]
    assert so.wynik_kroku(oceny) == so.ODPADA


def test_wezly_sladu_krokow(konto):
    zachowane = []

    def nazwy(wezly):
        for w in wezly:
            yield w.nazwa, w.wyjscie
            yield from nazwy(w.dzieci)

    with slad.bieg("odsiew", eksportuj=lambda *a: zachowane.append(a)), slad.oferta(625, 1, "Studio Gamma"):
        sb.bramki(rekord(), [WYSLANA])
    [(_, _, _, wezly)] = zachowane
    wyjscia = dict(nazwy(wezly))
    for kryterium in ("duplikat wysłanej", "czarna lista firm", "długość opisu"):
        dane = wyjscia[f"Odsiew skryptem: {kryterium}"]
        assert dane["powód"] and dane["reguła"] and dane["decyzja"] == so.PRZECHODZI


# --- ustawienia prototypu ---

def test_tlumaczenie_ustawien_prototypu(konto):
    proto = {"bramki": {"firmy_blokowane": [{"nazwa": "Studio Delta", "wzorzec": r"\bdelta\b", "powod": "test"}],
                        "prog_opisu_znakow": 50, "duplikat_wyslanego": False}}
    dane = su.z_prototypu(proto)
    assert dane["wzorce"]["klucze_duplikatu"]["odsiew_wyslane"] == []
    konto(dane)
    assert sb.czarna_lista_firm(rekord(firma="Studio Delta"))["decyzja"] == so.ODPADA
    assert sb.czarna_lista_firm(rekord(firma="Zefiryn"))["decyzja"] == so.PRZECHODZI
    assert sb.dlugosc_opisu(rekord(opis="a" * 60))["decyzja"] == so.PRZECHODZI
    assert su.z_prototypu({"bramki": {"duplikat_wyslanego": True}})["wzorce"]["klucze_duplikatu"]["odsiew_wyslane"] == ["ft"]


# --- porównywarka ---

def _pliki(tmp_path, wzorzec):
    oferty = [
        {"rekord": rekord(oferta="625/1")},
        {"rekord": rekord(oferta="625/2", firma="Zefiryn")},
        {"rekord": rekord(oferta="625/3", opis="Krótki opis roli.")},
    ]
    (tmp_path / "oferty.json").write_text(json.dumps(oferty), encoding="utf-8")
    (tmp_path / "wzorzec.json").write_text(json.dumps(wzorzec), encoding="utf-8")
    (tmp_path / "proto.toml").write_text(
        '[bramki]\nprog_opisu_znakow = 400\nduplikat_wyslanego = true\n'
        '[[bramki.firmy_blokowane]]\nnazwa = "Zefiryn"\nwzorzec = "zefiryn"\npowod = "próba"\n',
        encoding="utf-8",
    )
    return ["--oferty", str(tmp_path / "oferty.json"), "--wzorzec", str(tmp_path / "wzorzec.json"),
            "--ustawienia-prototypu", str(tmp_path / "proto.toml")]


def _wzorzec(dlugosc_3=so.DO_SPRAWDZENIA):
    wiersze = []
    for oferta, firma, dlugosc in (("625/1", so.PRZECHODZI, so.PRZECHODZI), ("625/2", so.DO_WERYFIKACJI, so.PRZECHODZI),
                                   ("625/3", so.PRZECHODZI, dlugosc_3)):
        wiersze += [{"oferta": oferta, "krok": 1, "kryterium": "duplikat wysłanej", "decyzja": so.PRZECHODZI},
                    {"oferta": oferta, "krok": 1, "kryterium": "czarna lista firm", "decyzja": firma,
                     **({"decyzja_skryptu": so.ODPADA} if firma == so.DO_WERYFIKACJI else {})},
                    {"oferta": oferta, "krok": 1, "kryterium": "długość opisu", "decyzja": dlugosc}]
        if dlugosc == so.PRZECHODZI:  # oferta zatrzymana w kroku 1 nie ma oceny kroku 7
            wiersze.append({"oferta": oferta, "krok": 7, "kryterium": "stanowisko", "decyzja": so.NIE_WIEM})
    return wiersze


KROK1 = [arg for nazwa in (sb.DUPLIKAT, sb.CZARNA_LISTA, sb.DLUGOSC) for arg in ("--kryterium", nazwa)]


def test_porownywarka_zgodna_na_trzech_ofertach(konto, tmp_path, capsys):
    assert sp.main(_pliki(tmp_path, _wzorzec()) + KROK1) == 0
    wydruk = capsys.readouterr().out
    assert "długość opisu" in wydruk and "do sprawdzenia: 1" in wydruk and "różnic: 0" in wydruk
    assert sp.skrot([("625/1", so.PRZECHODZI), ("625/2", so.PRZECHODZI), ("625/3", so.DO_SPRAWDZENIA)]) in wydruk


def test_porownywarka_wypisuje_roznice_i_zwraca_1(konto, tmp_path, capsys):
    assert sp.main(_pliki(tmp_path, _wzorzec(dlugosc_3=so.PRZECHODZI)) + ["--kryterium", "długość opisu"]) == 1
    wydruk = capsys.readouterr().out
    assert "625/3" in wydruk and "duplikat wysłanej" not in wydruk


def test_porownywarka_czyta_wzorzec_prototypu_i_historie_wyslanych(konto, tmp_path):
    proto = {"oferty": [{"rekord": {"oferta": "625/1"}, "odsiew": [
        {"kryterium": "duplikat wysłanej", "decyzja": so.ODPADA, "krok": 1},
        {"kryterium": "tryb pracy", "decyzja": so.NIE_WIEM, "krok": 2}]}]}
    sciezka = tmp_path / "k7.json"
    sciezka.write_text(json.dumps(proto), encoding="utf-8")
    assert sp.wczytaj_wzorzec(sciezka) == {("625/1", "duplikat wysłanej"): [so.ODPADA], ("625/1", "tryb pracy"): [so.NIE_WIEM]}
    wyslane = [{**WYSLANA, "Job Title": "Specjalista ds. automatyzacji", "Company": "Studio Gamma"}]
    wynik = sp.porownaj([rekord()], sp.wczytaj_wzorzec(sciezka), wyslane, ["duplikat wysłanej"])
    assert wynik["duplikat wysłanej"]["roznice"] == []


def test_skrot_to_16_znakow_sha256_posortowanych_wierszy():
    import hashlib
    pary = [("625/2", "odpada"), ("625/1", "przechodzi")]
    assert sp.skrot(pary) == hashlib.sha256(b"625/1|przechodzi\n625/2|odpada").hexdigest()[:16]


@pytest.mark.skip(reason="wersja publiczna: brak decyzji odsiewu względem profilu autora")
def test_tabela_oczekiwan_prototypu():
    wiersze = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert len(wiersze) == 867
    assert all(set(w) == {"oferta", "krok", "kryterium", "decyzja"} for w in wiersze)
    krok1 = [w for w in wiersze if w["krok"] == 1]
    assert len(krok1) == 300
    assert [(w["oferta"], w["kryterium"]) for w in krok1 if w["decyzja"] != so.PRZECHODZI] == [("625/13406", "długość opisu")]
    assert {w["kryterium"] for w in krok1} == {nazwa for nazwa, (krok, _) in sp.KRYTERIA.items() if krok == 1}


@pytest.mark.parametrize(("zrodlo", "regula"), [
    ("linkedin", "progi.prog_opisu_znakow"),
    ("justjoin", "progi_portali.justjoin.prog_opisu_znakow"),
])
@pytest.mark.parametrize(("prog", "decyzja"), [(745, so.PRZECHODZI), (747, so.DO_SPRAWDZENIA)])
def test_dlugosc_zachowuje_biale_znaki_i_fragmenty_w_nawiasach(konto, zrodlo, regula, prog, decyzja):
    konto({"progi": {"prog_opisu_znakow": prog if zrodlo == "linkedin" else 900},
           "progi_portali": {"justjoin": {"prog_opisu_znakow": prog}}})
    opis = " \t" + "Zadania  <CRM>\n\t" + "a" * 731 + "\n "
    assert len(opis.strip()) == 747
    zachowane = []
    with slad.bieg("odsiew", eksportuj=lambda *a: zachowane.append(a)), slad.oferta(625, 1, "Studio Gamma"):
        ocena = sb.dlugosc_opisu(rekord(zrodlo=zrodlo, opis=opis))
    assert ocena["decyzja"] == decyzja
    assert "747 znaków" in ocena["powod"] and f"próg {prog}" in ocena["powod"]
    assert ocena["cytat"] == (opis[:300] if decyzja == so.DO_SPRAWDZENIA else "")
    [(_, _, _, [wezel])] = zachowane
    assert wezel.wyjscie == {"decyzja": decyzja, "powód": ocena["powod"], "reguła": regula,
                             "prog": prog, "dlugosc": 747}


@pytest.mark.parametrize("wybrane", [False, True])
@pytest.mark.parametrize(("przypadek", "identyfikatory", "powod", "wywolania"), [
    ("dodatkowa oferta", ["625/4"], "brak oceny we wzorcu", 4),
    ("brak oferty", ["625/3"], "brak oferty w pliku ofert", 2),
    ("brak oceny", ["625/3"], "brak oceny we wzorcu", 3),
    ("brak kryterium", ["625/1", "625/2", "625/3"], "brak oceny we wzorcu", 3),
    ("pusty wzorzec", ["625/1", "625/2", "625/3"], "brak oceny we wzorcu", 3),
    ("powtórzona oferta", ["625/1"], "powtórzony identyfikator oferty", 4),
    ("sprzeczne oceny", ["625/1"], "powtórzona ocena we wzorcu", 3),
])
def test_porownywarka_sprawdza_pelne_pokrycie_i_powtorzenia(
    konto, tmp_path, capsys, monkeypatch, wybrane, przypadek, identyfikatory, powod, wywolania,
):
    wzorzec = _wzorzec()
    dlugosci = [w for w in wzorzec if w["kryterium"] == sb.DLUGOSC]
    if przypadek == "brak oceny":
        wzorzec.remove(dlugosci[-1])
    elif przypadek == "brak kryterium":
        wzorzec = [w for w in wzorzec if w not in dlugosci]
    elif przypadek == "pusty wzorzec":
        wzorzec = []
    elif przypadek == "sprzeczne oceny":
        wzorzec.append({**dlugosci[0], "decyzja": so.DO_SPRAWDZENIA})

    argv = _pliki(tmp_path, wzorzec)
    plik_ofert = tmp_path / "oferty.json"
    oferty = json.loads(plik_ofert.read_text(encoding="utf-8"))
    if przypadek == "dodatkowa oferta":
        oferty.append({"rekord": rekord(oferta="625/4")})
    elif przypadek == "brak oferty":
        oferty.pop()
    elif przypadek == "powtórzona oferta":
        oferty.append({"rekord": rekord(oferta="625/1", opis="Krótko.")})
    plik_ofert.write_text(json.dumps(oferty), encoding="utf-8")

    policzone = []
    krok, funkcja = sp.KRYTERIA[sb.DLUGOSC]

    def licz(rekord, kontekst):
        policzone.append(rekord["oferta"])
        return funkcja(rekord, kontekst)

    monkeypatch.setitem(sp.KRYTERIA, sb.DLUGOSC, (krok, licz))
    if wybrane:
        argv += ["--kryterium", sb.DLUGOSC]
    assert sp.main(argv) == 1
    assert len(policzone) == wywolania
    wydruk = capsys.readouterr().out
    sekcja = wydruk.split(f"krok 1 · {sb.DLUGOSC}:", 1)[1]
    assert f"różnic: {len(identyfikatory)}" in sekcja
    for oferta in identyfikatory:
        assert any(f"różnica {oferta}:" in wiersz and powod in wiersz for wiersz in sekcja.splitlines())
