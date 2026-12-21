"""Testy składania rekordu wyniku wymogów, kontroli dosłowności, stanów błędu i kontraktu listy wymogów."""

import hashlib
import json
import math

import pytest

from odsiew import wymogi_wynik as ww

MODEL = "NuExtract3-Q8_0"

OPIS_BAZOWY = (
    "Szukamy osoby do zespołu analizy danych.\n"
    "Wymagania:\n"
    "- Praktyczna znajomość SQL i baz relacyjnych.\n"
    "- Doświadczenie w R&amp;D oraz pracy z raportami &quot;BI&quot;.\n"
    "Mile widziane:\n"
    "- Znajomość Pythona i automatyzacji zestawień.\n"
    "Praca w pełni zdalna z Polski. Umowa B2B, 12000-15000 PLN netto miesięcznie.\n"
)

TEKST_DLA_MODELU = "Tytuł (portal): Analityk danych\nTryb pracy (portal): zdalna\n\n" + OPIS_BAZOWY

POZOSTALE_15 = {
    "work_mode": "zdalna",
    "work_mode_quote": "Praca w pełni zdalna z Polski.",
    "office_cities": [],
    "candidate_allowed_countries": ["Polska"],
    "contract_type": ["B2B"],
    "seniority": "mid",
    "seniority_quote": "Analityk danych",
    "min_years_experience": 3,
    "industry": "analiza danych",
    "salary": [
        {
            "min": 12000,
            "max": 15000,
            "currency": "PLN",
            "period": "miesiąc",
            "gross_net": "netto",
            "contract_type": "B2B",
        }
    ],
    "publication_date": "2026-12-10",
    "offer_valid_until": None,
    "employer_homepage_url": "https://example.test",
    "apply_form_url": "https://example.test/aplikuj",
    "application_email": None,
}


_DOMYSLNE = object()


def _pelna_odpowiedz(kluczowe=_DOMYSLNE, mile=_DOMYSLNE, nadpisz_pola=None, pomin_pola=()):
    dane = {
        "required_qualifications": (
            [
                "Praktyczna znajomość SQL i baz relacyjnych.",
                'Doświadczenie w R&D oraz pracy z raportami "BI".',
            ]
            if kluczowe is _DOMYSLNE
            else kluczowe
        ),
        "nice_to_have_qualifications": (
            ["Znajomość Pythona i automatyzacji zestawień."] if mile is _DOMYSLNE else mile
        ),
        **POZOSTALE_15,
    }
    if nadpisz_pola:
        dane.update(nadpisz_pola)
    for klucz in pomin_pola:
        dane.pop(klucz, None)
    return dane


def _odpowiedz_serwera(tekst, *, z_tokenami=False, timings=None):
    odp = {"content": tekst}
    if z_tokenami:
        prawd = []
        for kawalek in _podziel_tokeny(tekst):
            prawd.append(
                {
                    "token": kawalek,
                    "logprob": math.log(0.95),
                    "top_logprobs": [
                        {"token": kawalek, "logprob": math.log(0.95)},
                        {"token": "X", "logprob": math.log(0.05)},
                    ],
                }
            )
        odp["completion_probabilities"] = prawd
    if timings is not None:
        odp["timings"] = timings
    return odp


def _podziel_tokeny(tekst):
    """Prosty podział tekstu na kawałki tokenów zachowujący cudzysłowy i znaki składni osobno."""
    wynik = []
    bufor = []
    for znak in tekst:
        if znak in '"{}[],:':
            if bufor:
                wynik.append("".join(bufor))
                bufor = []
            wynik.append(znak)
        else:
            bufor.append(znak)
    if bufor:
        wynik.append("".join(bufor))
    return wynik


def test_poprawna_odpowiedz_sklada_kompletny_rekord_i_liste():
    dane = _pelna_odpowiedz()
    surowa = json.dumps(dane, ensure_ascii=False)
    odp = _odpowiedz_serwera(
        surowa,
        z_tokenami=True,
        timings={"prompt_n": 310, "cache_n": 12000, "prompt_ms": 1500, "predicted_n": 180, "predicted_ms": 4200},
    )

    wynik = ww.zloz_wynik(odp, TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL, sekundy=5.7)

    assert wynik["wersja_zapytania"] == "wymogi-v3"
    assert wynik["model"] == MODEL
    assert wynik["hash_wejscia"] == hashlib.sha256(TEKST_DLA_MODELU.encode("utf-8")).hexdigest()
    assert wynik["stan"] == "ok"
    assert ww.czy_gotowe(wynik) is True
    assert wynik["kluczowe"] == dane["required_qualifications"]
    assert wynik["mile_widziane"] == dane["nice_to_have_qualifications"]
    assert wynik["pola"] == POZOSTALE_15
    assert list(wynik["pola"]) == list(POZOSTALE_15)
    assert wynik["kontrola"]["wymogi_poza_tekstem"] == []
    assert wynik["kontrola"]["w_obu_listach"] == []
    assert wynik["kontrola"]["brakujace_pola"] == []
    assert wynik["czas"] == {
        "sekundy": 5.7,
        "wczytane_od_nowa": 310,
        "z_pamieci": 12000,
        "napisane": 180,
    }

    pewnosc_po_polu = {p["pole"]: p for p in wynik["pewnosc"]}
    assert "required_qualifications[0]" in pewnosc_po_polu
    assert "work_mode" in pewnosc_po_polu
    for klucz in ("min", "srednia", "tokenow", "najslabszy_token", "alternatywy"):
        assert klucz in pewnosc_po_polu["work_mode"]
        assert klucz in pewnosc_po_polu["required_qualifications[0]"]

    assert ww.jako_lista(wynik) == [
        {"typ": "kluczowy", "tekst": "Praktyczna znajomość SQL i baz relacyjnych."},
        {"typ": "kluczowy", "tekst": 'Doświadczenie w R&D oraz pracy z raportami "BI".'},
        {"typ": "mile_widziany", "tekst": "Znajomość Pythona i automatyzacji zestawień."},
    ]


def test_poprawna_oferta_bez_wymogow_ma_stan_ok_i_pusta_liste():
    dane = _pelna_odpowiedz(kluczowe=[], mile=[])
    odp = _odpowiedz_serwera(json.dumps(dane, ensure_ascii=False))

    wynik = ww.zloz_wynik(odp, TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL)

    assert wynik["stan"] == "ok"
    assert ww.czy_gotowe(wynik) is True
    assert wynik["kluczowe"] == []
    assert wynik["mile_widziane"] == []
    assert ww.jako_lista(wynik) == []


def test_wymog_spoza_opisu_zostaje_na_liscie_i_trafia_do_kontroli():
    wymyslony_k = "Certyfikat zarządzania projektami kosmicznymi"
    wymyslony_m = "Biegła obsługa obrabiarek CNC"
    dane = _pelna_odpowiedz(
        kluczowe=["Praktyczna znajomość SQL i baz relacyjnych.", wymyslony_k],
        mile=[wymyslony_m],
    )
    odp = _odpowiedz_serwera(json.dumps(dane, ensure_ascii=False))

    wynik = ww.zloz_wynik(odp, TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL)

    assert wynik["stan"] == "ok"
    assert wymyslony_k in wynik["kluczowe"]
    assert wymyslony_m in wynik["mile_widziane"]
    assert wynik["kontrola"]["wymogi_poza_tekstem"] == [wymyslony_k, wymyslony_m]
    assert [x["tekst"] for x in ww.jako_lista(wynik)] == [
        "Praktyczna znajomość SQL i baz relacyjnych.",
        wymyslony_k,
        wymyslony_m,
    ]


def test_kontrola_doslownosci_normalizuje_encje_html_biale_znaki_i_wielkosc_liter():
    opis = "Wymagane:\n  Doświadczenie\tw\tR&amp;D   oraz\n  analiza &quot;BI&quot; &nbsp;i SQL."
    dane = _pelna_odpowiedz(
        kluczowe=['doświadczenie w r&d oraz analiza "bi" i sql.'],
        mile=[],
    )
    odp = _odpowiedz_serwera(json.dumps(dane, ensure_ascii=False))

    wynik = ww.zloz_wynik(odp, TEKST_DLA_MODELU, opis, MODEL)

    assert wynik["stan"] == "ok"
    assert wynik["kontrola"]["wymogi_poza_tekstem"] == []


@pytest.mark.parametrize(
    "surowa",
    [
        "",
        "Nie udało się odczytać pól oferty.",
        '{"required_qualifications": ["SQL"',
        '["SQL"]',
        "```json\n```",
    ],
    ids=["pusta", "tekst", "uciety_json", "lista_zamiast_obiektu", "puste_ogrodzenie"],
)
def test_nieczytelna_odpowiedz_daje_blad_odpowiedzi_a_nie_puste_listy(surowa):
    odp = _odpowiedz_serwera(surowa, timings={"prompt_n": 100, "cache_n": 500, "predicted_n": 12})

    wynik = ww.zloz_wynik(odp, TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL, sekundy=1.2)

    assert wynik["stan"] == "blad_odpowiedzi"
    assert ww.czy_gotowe(wynik) is False
    assert wynik["surowa_odpowiedz"] == surowa
    assert wynik["kluczowe"] == []
    assert wynik["mile_widziane"] == []
    assert wynik["pola"] == {}
    assert wynik["czas"] == {"sekundy": 1.2, "wczytane_od_nowa": 100, "z_pamieci": 500, "napisane": 12}
    with pytest.raises(ValueError):
        ww.jako_lista(wynik)


def test_odpowiedz_z_sama_klamra_to_blad_odpowiedzi():
    odp = _odpowiedz_serwera("{}")

    wynik = ww.zloz_wynik(odp, TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL)

    assert wynik["stan"] == "blad_odpowiedzi"
    assert wynik["stan"] != "ok"
    assert ww.czy_gotowe(wynik) is False
    assert wynik["surowa_odpowiedz"] == "{}"
    assert wynik["kluczowe"] == []
    assert wynik["mile_widziane"] == []
    with pytest.raises(ValueError):
        ww.jako_lista(wynik)


def test_brak_klucza_required_qualifications_to_blad_odpowiedzi():
    dane = _pelna_odpowiedz(pomin_pola=("required_qualifications",))
    surowa = json.dumps(dane, ensure_ascii=False)
    odp = _odpowiedz_serwera(surowa)

    wynik = ww.zloz_wynik(odp, TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL)

    assert wynik["stan"] == "blad_odpowiedzi"
    assert ww.czy_gotowe(wynik) is False
    assert wynik["surowa_odpowiedz"] == surowa
    assert wynik["kluczowe"] == []
    assert wynik["mile_widziane"] == []
    with pytest.raises(ValueError):
        ww.jako_lista(wynik)


@pytest.mark.parametrize(
    "zla_wartosc",
    [None, "SQL", 42, ["SQL", 123]],
    ids=["null", "napis", "liczba", "nie_napis_na_liscie"],
)
def test_bledny_typ_required_qualifications_to_blad_odpowiedzi(zla_wartosc):
    dane = _pelna_odpowiedz(kluczowe=zla_wartosc)
    surowa = json.dumps(dane, ensure_ascii=False)
    odp = _odpowiedz_serwera(surowa)

    wynik = ww.zloz_wynik(odp, TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL)

    assert wynik["stan"] == "blad_odpowiedzi"
    assert ww.czy_gotowe(wynik) is False
    assert wynik["surowa_odpowiedz"] == surowa
    with pytest.raises(ValueError):
        ww.jako_lista(wynik)


@pytest.mark.parametrize(
    "brakujace",
    ["nice_to_have_qualifications", "application_email", "work_mode"],
)
def test_brak_jednego_z_pozostalych_pol_nie_psuje_wyniku_i_zapisuje_brak(brakujace):
    dane = _pelna_odpowiedz(pomin_pola=(brakujace,))
    odp = _odpowiedz_serwera(json.dumps(dane, ensure_ascii=False))

    wynik = ww.zloz_wynik(odp, TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL)

    assert wynik["stan"] == "ok"
    assert ww.czy_gotowe(wynik) is True
    assert brakujace in wynik["kontrola"]["brakujace_pola"]
    if brakujace == "nice_to_have_qualifications":
        assert wynik["mile_widziane"] == []
        assert wynik["pola"] == POZOSTALE_15
    else:
        assert brakujace not in wynik["pola"]
        assert len(wynik["pola"]) == 14


def test_ten_sam_wymog_w_obu_listach_zostaje_w_obu_i_trafia_do_kontroli():
    wymog = "Praktyczna znajomość SQL i baz relacyjnych."
    dane = _pelna_odpowiedz(kluczowe=[wymog], mile=[wymog.lower()])
    odp = _odpowiedz_serwera(json.dumps(dane, ensure_ascii=False))

    wynik = ww.zloz_wynik(odp, TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL)

    assert wynik["stan"] == "ok"
    assert wynik["kluczowe"] == [wymog]
    assert wynik["mile_widziane"] == [wymog.lower()]
    assert wynik["kontrola"]["w_obu_listach"] == [wymog.lower()]
    assert ww.jako_lista(wynik) == [
        {"typ": "kluczowy", "tekst": wymog},
        {"typ": "mile_widziany", "tekst": wymog.lower()},
    ]


def test_stan_za_dlugie_bez_ucinania_tekstu_i_z_wyjatkiem_w_jako_lista():
    dlugi_tekst = TEKST_DLA_MODELU + (" bardzo długi opis" * 1000)

    wynik = ww.zloz_wynik(None, dlugi_tekst, OPIS_BAZOWY, MODEL, stan="za_dlugie")

    assert wynik["stan"] == "za_dlugie"
    assert wynik["hash_wejscia"] == hashlib.sha256(dlugi_tekst.encode("utf-8")).hexdigest()
    assert ww.czy_gotowe(wynik) is False
    assert wynik["kluczowe"] == []
    assert wynik["mile_widziane"] == []
    assert wynik["pola"] == {}
    assert wynik["pewnosc"] == []
    with pytest.raises(ValueError):
        ww.jako_lista(wynik)


def test_nieznany_stan_wejsciowy_rzuca_wyjatek():
    with pytest.raises(ValueError):
        ww.zloz_wynik({}, TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL, stan="ok")


def test_round_trip_json_bez_utraty_i_w_stalej_kolejnosci_kluczy():
    # Odwrócona kolejność pól w odpowiedzi modelu nie zmienia kolejności kluczy w wyniku.
    odwrocone = dict(reversed(list(_pelna_odpowiedz().items())))
    ok_odp = _odpowiedz_serwera(
        json.dumps(odwrocone, ensure_ascii=False),
        z_tokenami=True,
        timings={"prompt_n": 10, "cache_n": 20, "prompt_ms": 400, "predicted_n": 30, "predicted_ms": 600},
    )
    przypadki = [
        ww.zloz_wynik(ok_odp, TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL),
        ww.zloz_wynik(_odpowiedz_serwera("nie json"), TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL),
        ww.zloz_wynik(None, TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL, stan="za_dlugie"),
    ]

    for wynik in przypadki:
        zapis = json.dumps(wynik, ensure_ascii=False)
        odtworzony = json.loads(zapis)
        assert odtworzony == wynik
        assert list(odtworzony.keys()) == list(wynik.keys())
        assert list(odtworzony["pola"].keys()) == list(wynik["pola"].keys())
        assert list(odtworzony["kontrola"].keys()) == list(wynik["kontrola"].keys())
        assert list(odtworzony["czas"].keys()) == list(wynik["czas"].keys())
        assert json.dumps(odtworzony, ensure_ascii=False) == zapis

    # Kolejność 15 pól zawsze jak w szablonie.
    assert list(przypadki[0]["pola"].keys()) == list(POZOSTALE_15.keys())
    # Czas policzony automatycznie z prompt_ms + predicted_ms, gdy nie podano sekundy.
    assert przypadki[0]["czas"]["sekundy"] == 1.0


def test_odpowiedz_w_ogrodzeniu_json_i_po_mysleniu_dziala():
    dane = _pelna_odpowiedz()
    tekst = "<think>\nnamysł\n</think>\n```json\n" + json.dumps(dane, ensure_ascii=False) + "\n```"
    wynik = ww.zloz_wynik(_odpowiedz_serwera(tekst), TEKST_DLA_MODELU, OPIS_BAZOWY, MODEL)

    assert wynik["stan"] == "ok"
    assert wynik["kluczowe"] == dane["required_qualifications"]
    assert wynik["pola"] == POZOSTALE_15
