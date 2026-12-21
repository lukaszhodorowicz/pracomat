"""Chroni powiązania ustawień z miejscami wykonania kryteriów ze spisu ofert."""

import re
from pathlib import Path

import pytest

from automat import ustawienia_klucze

KORZEN = Path(__file__).resolve().parents[2]

# Każdy identyfikator ze spisu ma przynajmniej jedno miejsce wykonania. Ścieżki
# różnią się od nazw zakładek, gdy bieżącą wartość przekazano przez wspólny czytnik.
ODCZYTY = {
    "T11": ("odsiew/skrypt_bramki.py", 'dedup.klucze(ust.DANE, "odsiew_wyslane")', "duplikat_wyslanego(w, wyslane)"),
    "T12": ("odsiew/skrypt_bramki.py", 'get("firmy_blokowane")', "czarna_lista(w, firmy_blokowane())"),
    "T13": ("odsiew/skrypt_bramki.py", 'filtry_zrodla.prog(zrodlo_progu, "prog_opisu_znakow", ust.PROG_OPISU)'),
    "T14": ("odsiew/skrypt_tryb_slowa.py", "dane = ust.DANE if dane is None else dane", 'dane.get("odsiew_skrypt")',
            'dane.get("odsiew_skrypt_portali")', "for pole in pola():"),
    "T15": ("odsiew/skrypt_tryb.py", "p = profil(ust.KANDYDAT if kandydat is None else kandydat)", 'p["maks_dojazd_km"] == 0'),
    "T16": ("odsiew/skrypt_kraj.py", 'ust.KANDYDAT.get("kraj")', 'ust.DANE.get("odsiew_skrypt")',
            'ust.DANE.get("odsiew_skrypt_portali")', 'wartosci["regiony_dopuszczone"]',
            'wartosci["kraje_z_jawnym_dopuszczeniem"]', 'wartosci["miejscowosci"]',
            'wartosci["zwroty_pobytu"]', 'wartosci["skroty_tylko"]'),
    "T17": ("odsiew/skrypt_jezyk.py", 'jezyk.get("dopuszczone"', 'jezyk.get("blokuj_wymagany_poza_lista"',
            'ust.DANE.get("odsiew_skrypt")', 'ust.DANE.get("odsiew_skrypt_portali")', 'wartosci["katalog"]',
            'wartosci["poziomy"]', 'wartosci["nieobowiazkowe"]', 'wartosci["naglowki_mile"]',
            'wartosci["naglowki_wymogi"]', 'wartosci["zwroty_w_tytule"]', 'wartosci["znakow_poziom_przed"]',
            'wartosci["znakow_poziom_po"]', 'wartosci["znakow_otoczenia"]', 'wartosci["znakow_naglowka"]'),
    "T18": ("odsiew/skrypt_umowa.py", 'kryteria.aktywne(ust.KANDYDAT)', 'ust.DANE.get("odsiew_skrypt")',
            'ust.DANE.get("odsiew_skrypt_portali")', 'wartosci["wartosci_pola"]', '_wzorzec(tuple(frazy))'),
    "T19": ("odsiew/skrypt_pensja.py", 'kryteria.aktywne(ust.KANDYDAT).get("stawka")', 'ust.DANE.get("odsiew_skrypt")',
            'ust.DANE.get("odsiew_skrypt_portali")', 'wartosci["bez_widelek"]', 'wartosci["slowa_nie_o_placy"]',
            'przeliczenie(stawka["waluta"])'),
    "T20": ("odsiew/skrypt_stanowisko.py", 'filtry_portalu(nazwa, ust.DANE_CZUJKI.get("filtry"), wlasne)',
            'filtry["tytul_zakazane"]', 'filtry["tytul_wyjatki"]', 'filtry["tytul_rdzen"]'),
    "T21": ("odsiew/model_dowod.py", "sl.ustawienia(r)", "wartosci[sl.POLE_ZDALNOSCI]", "sl.sito(cyt, wartosci)"),
    "T22": ("odsiew/po_odsiewie.py", 'get("oferta_do_potwierdzenia", DOMYSLNA_OFERTA_DO_POTWIERDZENIA)', "triaz_po_odsiewie(stan)"),
    "T23": ("automat/prompty/reguly-odsiewu.md", "{{odsiew_skrypt.tryb.slowa_zdalna}}",
            "{{odsiew_skrypt.tryb.slowa_zdalnosci}}", "{{odsiew.obszary_pasuja}}", "{{odsiew.obszary_odpadaja}}",
            "{{odsiew.oferta_do_potwierdzenia}}", "{{preferencje.tryb_pracy}}", "{{preferencje.forma_umowy}}",
            "{{preferencje.prog_stawki}}", "{{kraj}}", "{{kraj_kod}}", "{{triaz.jezyk.dopuszczone}}"),
    "O1": (("automat/kroki_modelu.py", "dopasowanie_magazyn.odczytaj(k.oferta)"),
           ("automat/ocena_z_wymogow.py", 'k.kon["potok"]["prog_oceny"]')),
    "O3": (("odsiew/po_odsiewie.py", 'ocena["uzyj_oceny_dubla"]'),
           ("odsiew/ocena_uruchom.py", '["uzyj_oceny_dubla"]')),
    "O4": (("odsiew/przebieg.py", 'ocena["kryteria_mapy"]'),
           ("odsiew/po_odsiewie.py", 'ocena["kryteria_mapy"]')),
    "O5": ("automat/polityka_stawki.py", 'filtry["porownywana_stawka"]'),
    "O6": (("automat/prompty/ocena-wymogow.md", "{{KATALOG}}"),
           ("odsiew/ocena_uruchom.py", "ocena_wymogow.ocen(", "polityka_oceny.punktacja_wymogow(ustawienia)",
            "brama=brama, **punktacja)"),
           ("automat/polityka_oceny.py", 'ocena["waga_kluczowy"]', 'ocena["waga_mile_widziany"]',
            '"wartosc_czesciowo": ocena["wartosc_czesciowo"]'),
           ("odsiew/ocena_wymogow.py", "policz(lista_wymogow, oceny, wagi=wagi, wartosc_czesciowo=wartosc_cz)")),
    "O7": ("odsiew/model_pol/szablon.py", 'get("obszary_pasuja"', 'get("obszary_odpadaja"'),
    "W1": ("automat/wybor.py", "priorytety_triazu", "werdykty_bez_progu", "sortowanie", "bez_daty"),
    "W2": ("automat/wybor.py", "odloz_po_wysylce_do_firmy", "limit_dzienny_masowego"),
    "W3": ("automat/wybor.py", "reguly_kanalu"),
    "W4": ("automat/kroki_kanal.py", "zasady_potoku", "prog_pewnosci"),
    "W5": ("automat/kroki_bramki.py", "min_dlugosc_opisu", "min_opis_potoku"),
    "W6": ("odsiew/przebieg.py", "ust.AUTO_ODRZUT_PO_ZWIADZIE"),
    "W7": ("odsiew/duble.py", 'dedup.klucze(ust.DANE, "odsiew_ocena")'),
    "W8": ("odsiew/prompty.py", "{polityka_kanalu}"),
    "C1": ("czujka/filtry.py", "waga_sygnalu", "kara_antysygnalu", "min_punkty_sygnalow"),
    "C2": ("czujka/zrodla/linkedin.py", "okno_margines_s", "okno_podloga_s", "stron_bez_filtra"),
    "C3": ("czujka/zrodla/workingnomads.py", "regiony_pobierania"),
    "C4": ("czujka/zrodla/euremotejobs.py", "pomin_promowane_w_liczniku_starych", "prog_starych"),
    "C5": ("czujka/zrodla/jobicy.py", "wyniki_na_fraze"),
    "C6": ("czujka/filtry.py", 'firmy_z_listy(f.get("firmy_blokowane"))'),
    "C7": ("czujka/stawka.py", 'ustawienia.get("godziny_miesiaca"', 'ustawienia.get("dni_miesiaca"', "kursy(ustawienia)"),
    "C8": ("odsiew/opisy.py", "dociagnij_opis_ponizej", "min_pobrany_opis", "limit_opisow_linkedin"),
    "C9": ("czujka/zrodla/weworkremotely.py", 'get("brak_regionu"'),
}


def test_spis_ma_pokrycie_straznika():
    spis = (KORZEN / "docs/kryteria-spis.md").read_text()
    assert set(re.findall(r"^\| ([TOWC]\d+) \|", spis, re.M)) == set(ODCZYTY)


@pytest.mark.parametrize("kryterium", ODCZYTY)
def test_odczyt_ustawien_w_sciezce_oferty(kryterium):
    odczyty = ODCZYTY[kryterium]
    for plik, *markery in ((odczyty,) if isinstance(odczyty[0], str) else odczyty):
        tresc = (KORZEN / plik).read_text()
        assert all(marker in tresc for marker in markery), plik


@pytest.mark.parametrize(("sciezka", "wzorzec"), [
    ("automat/prompty/reguly-odsiewu.md", r"must reside in the US|USA/Kanada|języka innego niż angielski/polski|praktyczne budowanie"),
    ("skills/cv-ocena-dopasowania/SKILL.md", r"(wynik|score)\s*≥\s*\d+%|relevancy"),
    ("automat/agenci/cv-triaz-puli.md", r"USA/Kanada|osiągalnoś\w+ z Polski|angielski/polski|poza profilem.*software"),
    ("skills/dopasuj-cv/SKILL.md", r"Himalayas Plus|75–80%|co najmniej 40%|rola z pozycjonowaniem.*rdzeniem"),
    ("skills/cv-pula/SKILL.md", r"\b(?:75|85)%"),
])
def test_sciezki_wykonania_bez_powielonych_regul(sciezka, wzorzec):
    assert not re.search(wzorzec, (KORZEN / sciezka).read_text(), re.I), sciezka


def test_reczne_prompty_wskazuja_zrodlo_regul():
    for sciezka in (
        "automat/agenci/cv-triaz-puli.md", "skills/dopasuj-cv/SKILL.md",
        "skills/cv-ocena-dopasowania/SKILL.md", "skills/agent-wlasciciela/SKILL.md",
    ):
        assert "python3 -m automat.reguly_sesji" in (KORZEN / sciezka).read_text()


def test_ustawienia_duplikatow_i_stawki_w_schemacie():
    nazwy = ustawienia_klucze.po_nazwie()
    assert all(f"wzorce.klucze_duplikatu.{etap}" in nazwy for etap in (
        "kolejka_wyslane", "kolejka_dnia", "odsiew_wyslane", "odsiew_ocena", "agregatory",
    ))
    assert all(f"stawka.{pole}" in nazwy for pole in (
        "godziny_miesiaca", "dni_miesiaca", "kursy_pln.eur", "kursy_pln.usd", "kursy_pln.gbp",
    ))


@pytest.mark.parametrize(("progi", "oczekiwana"), [([90, 75], [2, 1]), ([80, 75], [1, 2])])
def test_prog_gorny_konta_zmienia_grupe_i_kolejnosc(progi, oczekiwana):
    from automat.kolejka_kryteria import kolejnosc

    oferty = [
        {"id": 1, "triaz": "KANDYDAT", "ocena": 88, "posted": "2026-11-02"},
        {"id": 2, "triaz": "KANDYDAT", "ocena": 78, "posted": "2026-11-03"},
    ]
    assert [o["id"] for o in kolejnosc(oferty, progi)] == oczekiwana


@pytest.mark.parametrize("sciezka", ["czujka/uruchom.py", "odsiew/bramki.py", "bin/linkedin-api.py"])
def test_bieg_nie_czyta_starszego_pliku_firm(sciezka):
    assert not re.search(r"wczytaj_firmy_blokowane|SCIEZKI.*firmy_blokowane", (KORZEN / sciezka).read_text())


@pytest.mark.parametrize("dopisek", [
    "Wymagana rezydencja w Kanadzie zawsze oznacza ODRZUC",
    "Kandydat musi mieszkać w Japonii, w innym przypadku odrzuć ofertę.",
])
def test_szablon_odsiewu_wykrywa_dopisane_kryterium(dopisek):
    tresc = (KORZEN / "automat/prompty/reguly-odsiewu.md").read_text()
    assert _zatwierdzony_szablon_odsiewu(tresc)
    assert not _zatwierdzony_szablon_odsiewu(tresc + "\n" + dopisek)


def _zatwierdzony_szablon_odsiewu(tresc):
    # Zmiana instrukcji wymaga przeglądu całego diffu pod kątem kryteriów konta.
    # Odcisk wykrywa również nowe reguły sformułowane bez znanych słów kluczowych.
    import hashlib

    return hashlib.sha256(tresc.encode()).hexdigest() == (
        "5d8cbae01b18fb139de7272e92f0bd91dc0148f8691f39386e8cec7fa38bda41"
    )
