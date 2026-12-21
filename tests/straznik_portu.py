"""Strażnik portu: test samego zapisu ustawień lub renderowania nie otwiera portu HTTP (zasada z AGENTS.md).

Nie zależy od nazwy ani formy testu: w kodzie pliku szuka funkcji i metod, które (także przez pomocnicze
funkcje z tego samego pliku) wywołują zapis albo renderowanie panelu w procesie testu. Tym i przypiętym niżej
testom `tests/conftest.py` blokuje `socket.bind`/`listen` od przygotowania (też odziedziczonego i z fixture)
po sprzątanie. Test pada także wtedy, gdy połknie wyjątek z otwarcia portu.
"""

from __future__ import annotations

import ast
import re
import socket
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from unittest import mock

import pytest

TESTY = Path(__file__).resolve().parent

KOMUNIKAT = (
    "otwarty port HTTP; test zapisu i renderowania ma wywoływać funkcje w procesie testu, "
    "także w odziedziczonym przygotowaniu"
)

# Moduły panelu oraz nazwy ich funkcji zapisu i renderowania.
MODULY_PANELU = re.compile(r"strona|serwer_trasy$|ustawienia_|start_zapis$|oferty_ekran$|dzis_ekran$|rama")
ZAPIS_LUB_RENDER = re.compile(
    r"_?(zapisz|obsluz|strona|widok|sekcja|karta|ekran|fragment|zloz|trasa|pasek|blok|pole|teksty"
    r"|wskaznik|podsumowani|przyciski|archiwum)"
)

# Konkretne testy zapisu i renderowania ustawień: muszą istnieć i przejść bez portu, także po przeniesieniu
# do innej klasy albo przerobieniu na żądania HTTP. Zmieniasz nazwę testu: zmień ją też tutaj.
PRZYPIETE = {
    "test_baza_koszyki_katalog": "test_zapis_modelu_z_formularza_dziala_od_nastepnego_wywolania",
    "test_baza_koszyki_porzadek": "test_etap_ma_wlasny_model_z_panelu_od_nastepnego_wywolania",
    "test_harmonogram_rytm": "test_zapis_w_panelu_zmienia_plik_i_pokazuje_nastepne_szukanie_bez_starego_dopisku",
    "test_kryteria": "test_stary_plik_kandydata_wczytuje_sie_i_daje_tylko_kryteria_z_kodu",
    "test_kryteria_zrodla_i_sesji": "test_sesja_czyta_te_same_pliki_co_panel",
    "test_model_pol_szablon": """
        test_domyslne_obszary_i_usuniecie_przykladu
        test_puste_listy_pomijaja_pole_i_przyklady
    """,
    "test_ocena_stare_pola": """
        test_zakladka_ocena_nie_pokazuje_starych_pol
        test_zakladka_ocena_otwiera_sie_i_zapisuje_ze_starymi_kluczami_w_pliku
    """,
    "test_odsiew_bieg": "test_zapis_z_panelu_kieruje_otwarte_kryterium_do_kolejki",
    "test_odsiew_skrypt_jezyk": """
        test_widok_zawiera_grupe_jezyka
        test_zapis_panelu
    """,
    "test_odsiew_skrypt_kraj": """
        test_widok_zawiera_grupe_kraju
        test_zapis_panelu
    """,
    "test_odsiew_skrypt_pensja": """
        test_lista_slow_nie_o_placy_zmienia_wynik
        test_pole_bez_widelek_zmienia_wynik
    """,
    "test_odsiew_skrypt_przebieg": "test_pole_panelu_zmienia_stan_oferty",
    "test_odsiew_skrypt_tryb": """
        test_widok_zakladki_pokazuje_grupe_i_pola_zrodel
        test_zapis_z_panelu_zmienia_nastepny_bieg
    """,
    "test_odsiew_skrypt_umowa": "test_lista_panelu_zmienia_wynik",
    "test_odsiew_wzorce_ustawienia": "test_klucze_wzorcow_i_alarmu_ai_sa_w_panelu_i_zapisuja_do_odsiew_toml",
    "test_oferta_adresy": """
        test_widok_wzorcow_odsiewu_pokazuje_grupe_adresow
        test_zmiana_w_panelu_zapisuje_odsiew_toml_i_dziala_od_nastepnego_biegu
    """,
    "test_po_odsiewie": "test_panel_opisuje_skutki_wyboru",
    "test_polityka_ofert": "test_eksport_uzywa_zapisanej_polityki",
    "test_reguly_odsiewu": """
        test_oferta_do_potwierdzenia_zmienia_opis_wyniku_otwartego_kryterium
        test_panel_bez_polityki_triazu_a_jezyki_w_grupie_odsiewu_skryptem
        test_stary_plik_konta_z_usunietymi_kluczami_wczytuje_sie_bez_bledu
        test_tlumaczenie_ustawien_prototypu_wchodzi_do_eksportu
        test_zmiana_klucza_odsiewu_zmienia_eksport_odsiew
    """,
    "test_strona_start": "test_zapis_zmienia_tylko_zlecone_klucze_czujki",
    "test_ustawienia_krytyk": """
        test_blad_zapisu_drugiego_pliku_cofa_pierwszy
        test_brak_klucza_nie_podsuwa_odpowiedzi_i_zapis_bez_zmian_niczego_nie_dopisuje
        test_dopisanie_jednego_narzedzia_w_odsiewie_zmienia_jedna_linie
        test_dopisanie_jednej_frazy_agregatorow_zmienia_jedna_linie
        test_dopisanie_pozycji_do_listy_z_komentarzem_to_jedna_dodana_linia
        test_lista_jednowierszowa_zostaje_jednowierszowa_z_komentarzem
        test_pozycje_liczbowe_i_zamiana_w_srodku
        test_usuniecie_pozycji_to_jedna_usunieta_linia
        test_wyczyszczenie_programu_przy_chrome_to_blad_a_nie_zapis
    """,
    "test_ustawienia_schemat": """
        test_blad_zakresu_nie_daje_zmian
        test_brakujace_pole_formularza_to_blad
        test_chrome_wymaga_programu_i_profilu
        test_klucz_nieobecny_w_pliku_i_rowny_domyslnej_nie_jest_dopisywany
        test_nic_nie_zmienione_to_brak_zmian_na_kazdej_zakladce
        test_sufit_okna_nie_moze_byc_mniejszy_od_zasiewu
        test_zmiana_jednej_wartosci_to_jedna_zmiana
    """,
    "test_ustawienia_zapis": """
        test_blad_w_drugim_pliku_oznacza_brak_zapisu_w_pierwszym
        test_czytnik_automatu_odmawia_poziomu_3_bez_zgody
        test_czytnik_czujki_odmawia_pustej_kolejnosci_linkedina
        test_czytnik_modeli_odmawia_api_bez_klucza
        test_jedna_wartosc_to_jedna_linia_komentarz_zostaje_i_jest_kopia
        test_lista_wielowierszowa_zostaje_wielowierszowa
        test_nieaktualny_czas_to_konflikt_i_plik_bez_zmiany
        test_nowy_klucz_w_nieistniejacej_sekcji_i_usuniecie_klucza
        test_po_zapisie_nie_zostaja_pliki_tymczasowe_a_prawa_pliku_te_same
        test_stary_blad_nie_blokuje_innej_poprawki
        test_wartosci_zmienione_czytaja_sie_jak_zlecono
        test_zapis_bez_zmian_nie_dotyka_pliku
        test_zapis_do_wielu_plikow_naraz
        test_zepsuty_plik_nie_jest_zapisywany
        test_zmiana_w_zagniezdzonej_sekcji_i_liscie_jednowierszowej
        test_zostaje_najwyzej_piec_kopii
    """,
}

# Testy sprzed zasady, które renderują w procesie, ale dziedziczą `setUp` z serwerem, oraz jeden, który
# naprawdę wysyła formularz przez HTTP (import listy firm). Listy nie wydłużamy: nowy test wywołuje funkcje.
ZASTANE_Z_SERWEREM = {
    "test_dzis_ekran": """
        test_chipy_zrodel_przelaczaja_sie_i_na_sucho_blokuje_przyciski_bez_skryptow
        test_pusty_ekran_gdy_nie_ma_zadnych_ofert_do_decyzji
    """,
    "test_kreator_wyglad": "test_rama_strona_html_ma_tryb_bez_menu_i_paska_gornego",
    "test_kryteria_formularze": "test_import_list_firm_zachowuje_zakres_i_oryginalny_wzorzec",
    "test_odrzuc_modal": "test_na_sucho_wylacza_przycisk_otwarcia_modala_kafelki_i_pole_wlasne",
    "test_strona_baza": "test_niepewny_fakt_ze_znakiem_zakazu_nie_pokazuje_znaku",
    "test_strona_baza_fakty": "test_na_sucho_blokuje_przyciski_zapisu_i_usuwania",
    "test_ustawienia_nowy_wyglad": "test_wspolne_kontrolki_niezmienione_dla_kreatora",
    "test_ustawienia_runda2": """
        test_podpis_kont_liczy_sprawdzone_sesje
        test_podpisy_z_zapisanych_ustawien
        test_status_chatgpt_odswieza_sie_bez_restartu
        test_status_openai_wymaga_dostepnego_klucza
    """,
}


def pary(slownik: dict[str, str]) -> set[tuple[str, str]]:
    return {(f"automat/{plik}.py", nazwa) for plik, nazwy in slownik.items() for nazwa in nazwy.split()}


def _wywolania(funkcja: ast.AST, panel: dict[str, tuple[str, str]]) -> tuple[bool, set[str]]:
    """Czy funkcja woła wprost zapis lub renderowanie panelu oraz nazwy wywołanych funkcji pomocniczych."""
    wprost, pomocnicze = False, set()
    for w in ast.walk(funkcja):
        if not isinstance(w, ast.Call):
            continue
        f = w.func
        if isinstance(f, ast.Name):
            modul, nazwa = panel.get(f.id, ("", ""))
            pomocnicze.add(f.id)
        elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
            modul, nazwa = panel.get(f.value.id, ("", ""))[0], f.attr
            if f.value.id in ("self", "cls"):
                pomocnicze.add(f.attr)
        else:
            continue
        wprost = wprost or bool(MODULY_PANELU.match(modul) and ZAPIS_LUB_RENDER.match(nazwa))
    return wprost, pomocnicze


@lru_cache(maxsize=None)
def wykryj(plik: Path) -> frozenset[str]:
    """Nazwy testów (funkcji i metod dowolnej klasy), które dochodzą do zapisu lub renderowania panelu."""
    zrodlo = plik.read_text(encoding="utf-8")
    if "automat" not in zrodlo:
        return frozenset()
    drzewo = ast.parse(zrodlo)
    panel: dict[str, tuple[str, str]] = {}
    wywolania: dict[str, list[tuple[bool, set[str]]]] = defaultdict(list)
    for w in ast.walk(drzewo):
        if isinstance(w, ast.ImportFrom) and (w.module or "").split(".")[0] == "automat":
            for a in w.names:
                modul = a.name if w.module == "automat" else w.module.split(".")[1]
                panel[a.asname or a.name] = (modul, a.name)
        elif isinstance(w, ast.Import):
            for a in w.names:
                if a.asname and a.name.startswith("automat."):
                    panel[a.asname] = (a.name.split(".")[1], "")
    for w in ast.walk(drzewo):
        if isinstance(w, (ast.FunctionDef, ast.AsyncFunctionDef)):
            wywolania[w.name].append(_wywolania(w, panel))

    def dochodzi(nazwa: str) -> bool:
        odwiedzone, kolejka = {nazwa}, [nazwa]
        while kolejka:
            for wprost, pomocnicze in wywolania[kolejka.pop()]:
                if wprost:
                    return True
                nowe = {p for p in pomocnicze if p in wywolania} - odwiedzone
                odwiedzone |= nowe
                kolejka += nowe
        return False

    return frozenset(n for n in list(wywolania) if n.startswith("test") and dochodzi(n))


def klucz(item: pytest.Item, katalog: Path = TESTY) -> tuple[str, str]:
    """(plik względem `katalog`, nazwa testu bez parametrów i klasy)."""
    return item.path.relative_to(katalog).as_posix(), item.name.split("[")[0]


class StraznikPortu:
    """Wtyczka pytest blokująca port w testach zapisu i renderowania z podanego katalogu."""

    def __init__(self, katalog: Path = TESTY) -> None:
        self.katalog = katalog
        self.otwarty = False

    def pilnuje(self, item: pytest.Item) -> bool:
        if not item.path.is_relative_to(self.katalog):
            return False
        k = klucz(item, self.katalog)
        return k in pary(PRZYPIETE) or (k[1] in wykryj(item.path) and k not in pary(ZASTANE_Z_SERWEREM))

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):
        self.otwarty = False
        if not self.pilnuje(item):
            yield
            return

        def bez_portu(*_a, **_k):
            self.otwarty = True
            raise AssertionError(KOMUNIKAT)

        with mock.patch.object(socket.socket, "bind", bez_portu), mock.patch.object(
            socket.socket, "listen", bez_portu
        ):
            yield

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        wynik = yield
        raport = wynik.get_result()
        if call.when == "teardown" and self.otwarty and raport.passed:
            raport.outcome, raport.longrepr = "failed", f"{item.nodeid}: {KOMUNIKAT}"
