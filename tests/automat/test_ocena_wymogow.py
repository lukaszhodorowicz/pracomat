"""Testy agenta oceniającego wymogi jednej oferty: uprawnienia, walidacja kodem, ponowienie, błędy i CLI."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from unittest import mock

import pytest

from automat.dopasowanie_wymogow import BladOceny
from automat.narzedzia_agentow import uprawnienia
from model_api import BladModelu
from model_prompt import ZadanieAgenta
from pomoc import KORZEN

WYMOGI_PROBA = [
    {"typ": "kluczowy", "tekst": "Projektowanie potoków danych w SQL"},
    {"typ": "mile_widziany", "tekst": "Tworzenie dokumentacji wdrożeniowej"},
]

KOSZYKI_PROBA = [
    {"plik": "01-analityka.json", "opis": "Pomiar, raporty i zapytania SQL."},
    {"plik": "02-dokumentacja.json", "opis": "Specyfikacje techniczne i opisy procesów."},
]


def _utworz_koszyki(kat: Path) -> Path:
    kat.mkdir(parents=True, exist_ok=True)
    (kat / "01-analityka.json").write_text(
        json.dumps({"koszyk": "Analityka", "zdania": {"1": "Pisze zapytania SQL."}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (kat / "02-dokumentacja.json").write_text(
        json.dumps({"koszyk": "Dokumentacja", "zdania": {"2": "Tworzy instrukcje."}}, ensure_ascii=False),
        encoding="utf-8",
    )
    return kat


class AtrapaBramyOceny:
    """Atrapa bramy modelu zapisująca wywołania `uruchom_agenta` i wykonująca akcje dla kolejnych prób."""

    def __init__(self, akcje):
        self._akcje = list(akcje)
        self.wywolania: list[dict] = []

    def uruchom_agenta(
        self,
        zadanie,
        narzedzia="",
        model=None,
        wysilek=None,
        katalog=None,
        timeout=600,
        rodzaj="zwiad",
        log=None,
        dozwolone=None,
        env=None,
    ):
        idx = len(self.wywolania)
        kat = Path(katalog)
        ocena_plik = kat / "ocena.json"
        istnial_przed = ocena_plik.exists()
        self.wywolania.append(
            {
                "zadanie": zadanie,
                "narzedzia": narzedzia,
                "model": model,
                "wysilek": wysilek,
                "katalog": kat,
                "timeout": timeout,
                "rodzaj": rodzaj,
                "dozwolone": tuple(dozwolone or ()),
                "istnial_ocena_przed": istnial_przed,
            }
        )
        akcja = self._akcje[idx]
        if isinstance(akcja, Exception):
            raise akcja
        if callable(akcja):
            return akcja(kat, zadanie)
        if akcja is not None:
            tresc = akcja if isinstance(akcja, str) else json.dumps(akcja, ensure_ascii=False)
            ocena_plik.write_text(tresc, encoding="utf-8")
        return "Zapisano ocenę."


def test_uprawnienia_ocena_wymogow_bez_bash_i_zapis_tylko_ocena_json(tmp_path):
    teczka = tmp_path / "zadanie"
    koszyki = _utworz_koszyki(tmp_path / "koszyki")
    teczka.mkdir()
    (teczka / "wymogi.json").write_text("[]", encoding="utf-8")

    upr = uprawnienia("ocena-wymogow", KORZEN, teczka=teczka, dane=koszyki)
    assert upr.narzedzia == "Read,Write"
    assert "Bash" not in upr.narzedzia
    assert not any(z.startswith("Bash") for z in upr.dozwolone)
    zapisy = [z for z in upr.dozwolone if z.startswith("Write(")]
    assert zapisy == [f"Write(/{(teczka / 'ocena.json').resolve()})"]

    import codex_narzedzia_mcp as mcp

    serwer = mcp.Serwer({"katalog": str(teczka), "narzedzia": upr.narzedzia, "dozwolone": list(upr.dozwolone)})
    nazwy_mcp = [d["name"] for d in serwer.definicje()]
    assert nazwy_mcp == ["read", "write"]
    _, blad_wymogi = serwer.wywolaj("read", {"sciezka": str(teczka / "wymogi.json")})
    assert not blad_wymogi
    _, blad_koszyk = serwer.wywolaj("read", {"sciezka": str(koszyki / "01-analityka.json")})
    assert not blad_koszyk
    _, blad_zapis_ok = serwer.wywolaj("write", {"sciezka": str(teczka / "ocena.json"), "tresc": "[]"})
    assert not blad_zapis_ok
    _, blad_zapis_inny = serwer.wywolaj("write", {"sciezka": str(teczka / "inny.json"), "tresc": "x"})
    assert blad_zapis_inny
    _, blad_bash = serwer.wywolaj("bash", {"polecenie": "echo x"})
    assert blad_bash


def test_poprawna_odpowiedz_liczy_procent_przekazuje_model_i_sprzata_katalog(tmp_path):
    from odsiew.ocena_wymogow import LIMIT_AGENTA_S, ocen

    koszyki = _utworz_koszyki(tmp_path / "koszyki")
    odpowiedz = [
        {"nr": 1, "koszyk": "01-analityka.json", "ocena": "✅"},
        {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "❌"},
    ]
    brama = AtrapaBramyOceny([odpowiedz])

    wynik = ocen(WYMOGI_PROBA, KOSZYKI_PROBA, koszyki, "model-testowy-v2", brama=brama)

    assert wynik["procent"] == 75
    assert wynik["liczby"] == {"✅": 1, "⚠️": 0, "❌": 1, "➖": 0}
    assert wynik["nie_licza"] == []
    assert wynik["powod"] is None
    assert wynik["ponowienia"] == 0
    assert wynik["oceny"] == odpowiedz
    assert wynik["narzedzia"] == "Read,Write"

    assert len(brama.wywolania) == 1
    wyw = brama.wywolania[0]
    assert isinstance(wyw["zadanie"], ZadanieAgenta)
    assert wyw["model"] == "model-testowy-v2"
    assert wyw["timeout"] == LIMIT_AGENTA_S == 600
    assert wyw["rodzaj"] == "ocena_wymogow"
    assert wyw["narzedzia"] == "Read,Write"
    assert "Bash" not in wyw["narzedzia"]
    assert not wyw["katalog"].exists()


def test_znak_ostrzezenia_bez_selektora_wariantu_jest_akceptowany_i_normalizowany(tmp_path):
    from odsiew.ocena_wymogow import ocen

    koszyki = _utworz_koszyki(tmp_path / "koszyki")
    odpowiedz = [
        {"nr": 1, "koszyk": "01-analityka.json", "ocena": "\u26a0"},
        {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
    ]
    brama = AtrapaBramyOceny([odpowiedz])

    wynik = ocen(WYMOGI_PROBA, KOSZYKI_PROBA, koszyki, "claude-sonnet-5-5", brama=brama)

    assert wynik["procent"] == 62  # (3*0.5 + 1*1.0) / 4 = 62.5 -> round(62.5) == 62
    assert wynik["oceny"][0]["ocena"] == "⚠️"
    assert wynik["ponowienia"] == 0


def test_brak_numeru_wywoluje_ponowienie_z_dopiskiem_i_usuwa_stary_plik(tmp_path):
    from odsiew.ocena_wymogow import ocen

    koszyki = _utworz_koszyki(tmp_path / "koszyki")
    pierwsza = [{"nr": 1, "koszyk": "01-analityka.json", "ocena": "✅"}]
    druga = [
        {"nr": 1, "koszyk": "01-analityka.json", "ocena": "✅"},
        {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
    ]
    brama = AtrapaBramyOceny([pierwsza, druga])

    wynik = ocen(WYMOGI_PROBA, KOSZYKI_PROBA, koszyki, "claude-sonnet-5-5", brama=brama)

    assert wynik["procent"] == 100
    assert wynik["ponowienia"] == 1
    assert len(brama.wywolania) == 2
    assert brama.wywolania[1]["istnial_ocena_przed"] is False
    tresc_ponowienia = brama.wywolania[1]["zadanie"].tresc
    assert "UWAGA: poprzednia odpowiedź była niepoprawna:" in tresc_ponowienia
    assert "brak oceny wymogów: 2" in tresc_ponowienia
    assert "Zapisz plik od nowa." in tresc_ponowienia


@pytest.mark.parametrize(
    "bledna_odp, fragment",
    [
        ([{"nr": 1, "koszyk": "01-analityka.json", "ocena": "✅"}], "brak oceny"),
        (
            [
                {"nr": 1, "koszyk": "99-nieistniejacy.json", "ocena": "✅"},
                {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
            ],
            "nieznany koszyk",
        ),
        (
            [
                {"nr": 1, "koszyk": "01-analityka.json", "ocena": "tak"},
                {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
            ],
            "nieznany znak",
        ),
        (
            [
                {"nr": 1, "koszyk": "01-analityka.json", "ocena": "✅"},
                {"nr": 1, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
            ],
            "podwojony",
        ),
        ({"nr": 1}, "listą JSON"),
        ("{niepoprawny json", "niepoprawny JSON"),
        (None, "brak pliku wyniku"),
    ],
    ids=[
        "brak-numeru",
        "nieznany-koszyk",
        "nieznany-znak",
        "podwojony-numer",
        "nie-lista",
        "zly-json",
        "brak-pliku",
    ],
)
def test_dwa_bledy_pod_rzad_rzucaja_blad_oceny(tmp_path, bledna_odp, fragment):
    from odsiew.ocena_wymogow import ocen

    koszyki = _utworz_koszyki(tmp_path / "koszyki")
    brama = AtrapaBramyOceny([bledna_odp, bledna_odp])

    with pytest.raises(BladOceny) as exc:
        ocen(WYMOGI_PROBA, KOSZYKI_PROBA, koszyki, "claude-sonnet-5-5", brama=brama)

    assert len(brama.wywolania) == 2
    assert any(fragment in p for p in exc.value.powody), exc.value.powody
    assert not brama.wywolania[0]["katalog"].exists()


def test_blad_modelu_propaguje_bez_ponowienia(tmp_path):
    from odsiew.ocena_wymogow import ocen

    koszyki = _utworz_koszyki(tmp_path / "koszyki")
    brama = AtrapaBramyOceny([BladModelu("awaria dostawcy")])

    with pytest.raises(BladModelu, match="awaria dostawcy"):
        ocen(WYMOGI_PROBA, KOSZYKI_PROBA, koszyki, "claude-sonnet-5-5", brama=brama)

    assert len(brama.wywolania) == 1
    assert not brama.wywolania[0]["katalog"].exists()


def test_wagi_i_wartosc_czesciowo_zmieniaja_procent(tmp_path):
    from odsiew.ocena_wymogow import ocen

    koszyki = _utworz_koszyki(tmp_path / "koszyki")
    odpowiedz = [
        {"nr": 1, "koszyk": "01-analityka.json", "ocena": "⚠️"},
        {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
    ]
    w_domyslne = ocen(WYMOGI_PROBA, KOSZYKI_PROBA, koszyki, "m", brama=AtrapaBramyOceny([odpowiedz]))
    w_wagi = ocen(
        WYMOGI_PROBA,
        KOSZYKI_PROBA,
        koszyki,
        "m",
        wagi={"kluczowy": 1, "mile_widziany": 1},
        wartosc_czesciowo=0.2,
        brama=AtrapaBramyOceny([odpowiedz]),
    )
    assert w_domyslne["procent"] == 62
    assert w_wagi["procent"] == 60  # (0.2 + 1.0) / 2 = 60%


def test_puste_wymogi_i_same_nie_dotyczy_daja_brak_procentu(tmp_path):
    from odsiew.ocena_wymogow import ocen

    koszyki = _utworz_koszyki(tmp_path / "koszyki")
    brama_pusta = AtrapaBramyOceny([])
    w_puste = ocen([], KOSZYKI_PROBA, koszyki, "m", brama=brama_pusta)
    assert w_puste["procent"] is None
    assert w_puste["powod"]
    assert brama_pusta.wywolania == []

    odp_minus = [
        {"nr": 1, "koszyk": "01-analityka.json", "ocena": "➖"},
        {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "➖"},
    ]
    w_minus = ocen(WYMOGI_PROBA, KOSZYKI_PROBA, koszyki, "m", brama=AtrapaBramyOceny([odp_minus]))
    assert w_minus["procent"] is None
    assert w_minus["powod"]


def test_cli_podkomenda_ocen_wypisuje_znaki_i_procent(tmp_path, capsys):
    spec = importlib.util.spec_from_file_location("ocena_wymogow_cli", KORZEN / "bin/ocena-wymogow.py")
    narzedzie = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(narzedzie)

    kat_koszykow = _utworz_koszyki(tmp_path / "koszyki")
    katalog_v2 = tmp_path / "krok2-katalog-cv-v2.json"
    katalog_v2.write_text(
        json.dumps(
            [
                {"nazwa": "Analityka", "opis": "Pomiar, raporty i zapytania SQL."},
                {"nazwa": "Dokumentacja", "opis": "Specyfikacje techniczne."},
                {"nazwa": "Nowszy koszyk", "opis": "Pomijany, bo w katalogu są 2 pliki."},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    oferta_wymogi = tmp_path / "oferta-17-wymogi.json"
    oferta_wymogi.write_text(
        json.dumps(
            [
                {"nr": 1, "wymog": "Projektowanie potoków danych w SQL"},
                {"nr": 2, "wymog": "Tworzenie dokumentacji wdrożeniowej"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    brama = AtrapaBramyOceny(
        [
            [
                {"nr": 1, "koszyk": "01-analityka.json", "ocena": "⚠️"},
                {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
            ]
        ]
    )
    slad_plik = tmp_path / "slad.json"
    with mock.patch.object(narzedzie, "_skonfiguruj_brame", return_value=(brama, "model-cli-test")):
        kod = narzedzie.main(
            [
                "ocen",
                "--oferta-wymogi",
                str(oferta_wymogi),
                "--koszyki",
                str(kat_koszykow),
                "--katalog-v2",
                str(katalog_v2),
                "--model",
                "model-cli-test",
                "--slad-json",
                str(slad_plik),
            ]
        )

    assert kod == 0
    wyjscie = capsys.readouterr().out
    assert "⚠️" in wyjscie and "✅" in wyjscie
    assert "75%" in wyjscie
    assert brama.wywolania[0]["model"] == "model-cli-test"
    slad_dane = json.loads(slad_plik.read_text(encoding="utf-8"))
    assert slad_dane[0]["nazwa"] == "Odsiew: ocena dopasowania wymogów"
    assert slad_dane[0]["wyjscie"]["procent"] == 75
