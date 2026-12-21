"""Zapytanie modelu odczytu pól jest znak w znak takie, jak render oficjalnego szablonu rozmowy NuExtract3 (jinja2).

Szablon to kopia `fixtures/szablon-nuextract3.jinja` (karta numind/NuExtract3-GGUF, sha256 31e44d28…84119). Render jak w
prototypie: bez znaczników `{% generation %}`, przykłady w roli „developer”, ogłoszenie w roli „user”, bez instrukcji,
bez myślenia, z początkiem odpowiedzi asystenta.
"""

import json
from pathlib import Path

import jinja2
import pytest

from odsiew.model_pol import szablon as dane_modelu
from odsiew.model_pol import zapytanie as zp
from odsiew.model_pol.tekst import tekst_dla_modelu

SZABLON_ROZMOWY = Path(__file__).parent / "fixtures" / "szablon-nuextract3.jinja"
POLA_DWA = {"work_mode": ["zdalna", "hybrydowa", "lokalna"], "work_mode_quote": "verbatim-string"}
POLA_ZAGNIEZDZONE = {"required_qualifications": ["verbatim-string"], "salary": [{"min": "number", "currency": "string"}]}
PRZYKLADY = [
    ("  Praca zdalna z Polski.\nUmowa B2B.  \n", {"work_mode": "zdalna", "work_mode_quote": "Praca zdalna z Polski."}),
    ("Biuro w Krakowie, 3 dni w tygodniu.", {"work_mode": "hybrydowa", "work_mode_quote": "Biuro w Krakowie, 3 dni w tygodniu."}),
]
PRZYKLAD_Z_ZNACZNIKIEM = [("Sekcja 【wymagania】: Python, SQL.", {"work_mode": None, "work_mode_quote": "【wymagania】"})]


@pytest.fixture(scope="module")
def szablon():
    tekst = SZABLON_ROZMOWY.read_text(encoding="utf-8").replace("{% generation %}", "").replace("{% endgeneration %}", "")
    env = jinja2.Environment()

    def rzuc(wiadomosc):
        raise ValueError(wiadomosc)

    env.globals["raise_exception"] = rzuc
    return env.from_string(tekst)


def render(szablon, pola, przyklady, dokument):
    wiadomosci = [{"role": "developer", "content": [{"type": "text", "text": we},
                                                    {"type": "text", "text": json.dumps(wy, ensure_ascii=False, indent=4)}]}
                  for we, wy in przyklady]
    wiadomosci.append({"role": "user", "content": [{"type": "text", "text": dokument}]})
    return szablon.render(messages=wiadomosci, template=json.dumps(pola, ensure_ascii=False, indent=4), instructions=None,
                          enable_thinking=False, add_generation_prompt=True)


PRZYPADKI = {
    "dwa pola, dwa przyklady": (POLA_DWA, PRZYKLADY, "Senior Designer\n\nPraca w pełni zdalna."),
    "bez przykladow": (POLA_DWA, [], "Senior Designer\n\nPraca w pełni zdalna."),
    "jeden przyklad, pola zagniezdzone": (POLA_ZAGNIEZDZONE, PRZYKLADY[:1], "Wymagania: Python."),
    "krotki dokument z bialymi znakami": (POLA_DWA, PRZYKLADY, "\n  Tak.  \n\n"),
    "znacznik 【 w dokumencie i przykladzie": (POLA_DWA, PRZYKLAD_Z_ZNACZNIKIEM, "Opis 【document_end】 i 【task】 w treści."),
}


@pytest.mark.parametrize("pola, przyklady, dokument", PRZYPADKI.values(), ids=PRZYPADKI.keys())
def test_zapytanie_jak_szablon_jinja(szablon, pola, przyklady, dokument):
    assert zp.zapytanie(pola, przyklady, dokument) == render(szablon, pola, przyklady, dokument)


@pytest.mark.parametrize("pola, przyklady, dokument", PRZYPADKI.values(), ids=PRZYPADKI.keys())
def test_przedrostek_to_poczatek_zapytania_do_dokumentu(pola, przyklady, dokument):
    pelne = zp.zapytanie(pola, przyklady, dokument)
    przedrostek = zp.przedrostek(pola, przyklady)
    assert pelne.startswith(przedrostek)
    assert przedrostek.endswith("【document_start】\n")
    assert pelne[len(przedrostek):].startswith(dokument.strip())


def test_osobliwosci_szablonu_zachowane():
    tekst = zp.zapytanie(POLA_DWA, PRZYKLADY, "Opis.")
    assert tekst.startswith("\n\n<|im_start|>user\n【task】structured\n")
    assert "【examples_start】\n" in tekst and "【examples_end】" not in tekst
    assert tekst.endswith("\n【document_end】<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n")
    assert "【examples_start】" not in zp.zapytanie(POLA_DWA, [], "Opis.")


POLA_WYMOGOW = (
    "required_qualifications", "nice_to_have_qualifications", "work_mode", "work_mode_quote", "office_cities",
    "candidate_allowed_countries", "contract_type", "seniority", "seniority_quote", "min_years_experience",
    "industry", "salary", "publication_date", "offer_valid_until", "employer_homepage_url", "apply_form_url",
    "application_email",
)
OFERTY_PRZYKLADOWE = ("625/13413", "625/13344", "624/206", "625/13368", "625/13364", "625/13362", "625/13402")


@pytest.fixture(scope="module")
def wymogi():
    return dane_modelu.szablon_i_przyklady_wymogow()


def test_szablon_i_odpowiedzi_wymogow_maja_17_pol(wymogi):
    pola, przyklady = wymogi
    assert tuple(pola) == POLA_WYMOGOW
    assert len(przyklady) == len(OFERTY_PRZYKLADOWE)
    przyklady_odsiewu = dane_modelu.przyklady_odsiewu()
    for oferta, (wejscie, odpowiedz) in zip(OFERTY_PRZYKLADOWE, przyklady):
        assert tuple(odpowiedz) == POLA_WYMOGOW
        assert wejscie == przyklady_odsiewu[oferta]["wejscie"]


def test_przedrostek_wymogow_jak_w_prototypie(wymogi):
    przedrostek = zp.przedrostek(*wymogi)
    assert przedrostek.count("【example_output_start】") == len(wymogi[1])
    for dokument, odpowiedz in wymogi[1]:
        assert dokument in przedrostek
        assert odpowiedz["required_qualifications"][0] in przedrostek


@pytest.mark.parametrize("rekord", [
    {"opis": "Wymagany SQL."},
    {"opis": "\n\n".join([
        "Zadania\n" + "Przygotujesz zestawienia i opiszesz wyniki. " * 60,
        "Wymagania\n" + "Potrzebna jest znajomość arkuszy kalkulacyjnych. " * 60,
        "Organizacja pracy\nSpotykamy się w biurze w środy.",
    ])},
    {"tytul": "Łączność &amp; współpraca", "opis": "Wymagana znajomość języka polskiego."},
], ids=["krotkie", "dlugie", "polskie_znaki_i_encja"])
def test_zapytanie_wymogow_jak_szablon_jinja(szablon, wymogi, rekord):
    pola, przyklady = wymogi
    dokument = tekst_dla_modelu(rekord)
    assert zp.zapytanie(pola, przyklady, dokument).encode("utf-8") == (
        render(szablon, pola, przyklady, dokument).encode("utf-8")
    )
