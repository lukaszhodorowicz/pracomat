"""Testy drugiego sprawdzenia wymogów w całej bazie, podpowiedzi, oceny jednego wymogu, ponowienia po zmianie bazy i ocena.md."""

from __future__ import annotations

import datetime
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import atrapa_bramy as ab
import pomoc
from automat import cykl_ocena, kontrole_pominiecia, kroki_modelu, obca_tresc, oferta_wymogi, oferty_liczniki
from automat import ocena_z_wymogow as oz
from automat import stan as st
from automat import strona_karty, teczka
from model_api import BladModelu
from odsiew import dopasowanie_magazyn as zapis
from odsiew import ocena_uruchom as bieg
from odsiew import ocena_wymogow, ocena_wymogow_drugie, ocena_wymogu

WYMOGI = [
    {"typ": "kluczowy", "tekst": "Budowa raportów SQL i wskaźników"},
    {"typ": "mile_widziany", "tekst": "Tworzenie dokumentacji technicznej"},
]

KOSZYKI = [
    {"plik": "01-analityka.json", "nazwa": "Analityka", "opis": "Pomiar, raporty i zapytania SQL."},
    {"plik": "02-dokumentacja.json", "nazwa": "Dokumentacja", "opis": "Specyfikacje techniczne i opisy procesów."},
    {"plik": "03-osiagniecia.json", "nazwa": "Osiągnięcia", "opis": "Mierzalne wyniki z projektów."},
]

KLUCZE_ZDAN = {10: "klucz-10", 20: "klucz-20", 30: "klucz-30"}


def _zapisz_koszyki_kat(kat: Path) -> Path:
    kat.mkdir(parents=True, exist_ok=True)
    (kat / "01-analityka.json").write_text(
        json.dumps({"koszyk": "Analityka", "zdania": {"10": "Przygotowuje raporty sprzedaży."}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (kat / "02-dokumentacja.json").write_text(
        json.dumps(
            {
                "koszyk": "Dokumentacja",
                "zdania": {
                    "20": "Projektuje zapytania SQL i buduje hurtownie raportowe dla zespołów.",
                    "30": "Tworzy instrukcje wdrożeniowe i specyfikacje techniczne.",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    # Zdanie 20 jest obecne w dwóch koszykach — w drugim sprawdzeniu ma trafić do modelu tylko raz.
    (kat / "03-osiagniecia.json").write_text(
        json.dumps(
            {
                "koszyk": "Osiągnięcia",
                "zdania": {"20": "Projektuje zapytania SQL i buduje hurtownie raportowe dla zespołów."},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return kat


def _utworz_dane_koszykow(dane: Path, *, wersja: str = "wersja-1") -> Path:
    cel = dane / "koszyki"
    cel.mkdir(parents=True, exist_ok=True)
    (cel / "katalog.json").write_text(json.dumps({"zatwierdzony": "2026-01-01"}), encoding="utf-8")
    (cel / "zdania.json").write_text(
        json.dumps(
            [
                {"nr": 10, "klucz": "klucz-10", "tekst": "Przygotowuje raporty sprzedaży."},
                {"nr": 20, "klucz": "klucz-20", "tekst": "Projektuje zapytania SQL i buduje hurtownie raportowe dla zespołów."},
                {"nr": 30, "klucz": "klucz-30", "tekst": "Tworzy instrukcje wdrożeniowe i specyfikacje techniczne."},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (cel / "koszyki.json").write_text(
        json.dumps(
            {
                "skrot_zdan": wersja,
                "koszyki": [
                    {"nr": 1, "nazwa": "Analityka", "opis": "Pomiar i raporty", "rodzaj": "tematyczny", "zdania": [10]},
                    {"nr": 2, "nazwa": "Dokumentacja", "opis": "Opisy i SQL", "rodzaj": "tematyczny", "zdania": [20, 30]},
                    {"nr": 3, "nazwa": "Osiągnięcia", "opis": "Wyniki", "rodzaj": "osiagniecia", "zdania": [20]},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return dane


class AtrapaBramyPelnej:
    """Atrapa obsługująca pierwsze sprawdzenie (`uruchom_agenta`) i drugie (`zapytaj_model`)."""

    def __init__(self, akcje_agenta=(), odpowiedzi_drugie=()):
        self._agenta = list(akcje_agenta)
        self._drugie = list(odpowiedzi_drugie)
        self.wywolania_agenta: list[dict] = []
        self.wywolania_drugie: list[dict] = []

    def uruchom_agenta(self, zadanie, narzedzia="", *, katalog, model=None, wysilek=None, rodzaj="", **kw):
        idx = len(self.wywolania_agenta)
        self.wywolania_agenta.append({"zadanie": zadanie, "model": model, "wysilek": wysilek, "rodzaj": rodzaj})
        akcja = self._agenta[idx]
        if isinstance(akcja, Exception):
            raise akcja
        tresc = akcja if isinstance(akcja, str) else json.dumps(akcja, ensure_ascii=False)
        (Path(katalog) / "ocena.json").write_text(tresc, encoding="utf-8")
        return "Zapisano."

    def zapytaj_model(
        self, system, tresc, model=None, wysilek=None, prob=4, rodzaj="inne", log=None, timeout=None, system_staly="", **kw
    ):
        idx = len(self.wywolania_drugie)
        self.wywolania_drugie.append(
            {
                "system": system,
                "tresc": tresc,
                "model": model,
                "wysilek": wysilek,
                "rodzaj": rodzaj,
                "system_staly": system_staly,
            }
        )
        odp = self._drugie[idx]
        if isinstance(odp, Exception):
            raise odp
        return odp if isinstance(odp, str) else json.dumps(odp, ensure_ascii=False)


class MagazynProbny:
    def __init__(self, wiersze):
        self.wiersze = {r["id"]: dict(r) for r in wiersze}
        self.zapisy = []

    def wiersze_odsiewu(self, tab):
        return list(self.wiersze.values())

    def wiersz(self, tab, wiersz_id):
        return dict(self.wiersze[wiersz_id])

    def zapisz_odsiew(self, tab, wpisy):
        for wpis in wpisy:
            if str(self.wiersze[wpis["id"]].get("Status aplikacji") or "").strip():
                return 1
            self.zapisy.append(wpis)
            self.wiersze[wpis["id"]].update(wpis)
        return 0


def _oferta_wiersz(nr=1, **zmiany):
    dzis = datetime.date.today().isoformat()
    return {
        "id": nr,
        "Company": f"Pracodawca {nr}",
        "Job Title": f"Rola {nr}",
        "Posted": dzis,
        "Pobrano": dzis,
        "odsiew_skryptem": json.dumps({"status": "w grze"}),
        "Wymogi": json.dumps(
            {"stan": "ok", "kluczowe": ["Budowa raportów SQL i wskaźników"], "mile_widziane": []},
            ensure_ascii=False,
        ),
        "Powód odsiewu": "Przeszło odsiew.",
        **zmiany,
    }


def test_podniesienie_ostrzezenia_do_pelnego_ze_zdaniem_zmienia_koszyk_i_procent(tmp_path):
    kat = _zapisz_koszyki_kat(tmp_path / "koszyki")
    pierwsza = [
        {"nr": 1, "koszyk": "01-analityka.json", "ocena": "⚠️"},
        {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
    ]
    druga = {"wyniki": [{"nr": 1, "ocena": "✅", "zdania": [20, 10]}]}
    brama = AtrapaBramyPelnej([pierwsza], [druga])

    wynik = ocena_wymogow.ocen(
        WYMOGI, KOSZYKI, kat, "model-test", brama=brama, klucze_zdan=KLUCZE_ZDAN
    )

    assert wynik["procent"] == 100
    assert wynik["liczby"] == {"✅": 2, "⚠️": 0, "❌": 0, "➖": 0}
    poz1, poz2 = wynik["oceny"]
    assert poz1["ocena"] == "✅"
    assert poz1["koszyk"] == "02-dokumentacja.json"
    assert poz1["zdania"] == [20, 10]
    assert "podpowiedzi" not in poz1
    assert poz2 == {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"}

    assert len(brama.wywolania_drugie) == 1
    w2 = brama.wywolania_drugie[0]
    assert w2["model"] == "model-test"
    assert w2["rodzaj"] == "ocena_wymogow"
    # Zdanie 20 jest w dwóch koszykach, ale do promptu trafia raz (z koszykiem Dokumentacja).
    caly_system = "\n".join(w2["system_staly"]) + "\n" + w2["system"]
    assert caly_system.count("Projektuje zapytania SQL") == 1
    assert "Dokumentacja" in caly_system
    assert obca_tresc.REGULA in caly_system
    assert obca_tresc.w_granicach(w2["tresc"], "Budowa raportów SQL")
    assert "Tworzenie dokumentacji" not in w2["tresc"]


def test_podniesienie_braku_do_czesciowego_ma_zdania_i_podpowiedzi(tmp_path):
    kat = _zapisz_koszyki_kat(tmp_path / "koszyki")
    pierwsza = [
        {"nr": 1, "koszyk": "01-analityka.json", "ocena": "❌"},
        {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
    ]
    druga = {"wyniki": [{"nr": 1, "ocena": "⚠️", "zdania": [20]}]}
    brama = AtrapaBramyPelnej([pierwsza], [druga])

    wynik = ocena_wymogow.ocen(WYMOGI, KOSZYKI, kat, "m", brama=brama, klucze_zdan=KLUCZE_ZDAN)

    assert wynik["procent"] == 62
    poz1 = wynik["oceny"][0]
    assert poz1["ocena"] == "⚠️"
    assert poz1["koszyk"] == "02-dokumentacja.json"
    assert poz1["zdania"] == [20]
    assert poz1["podpowiedzi"] == [
        {
            "nr": 20,
            "klucz": "klucz-20",
            "tekst": "Projektuje zapytania SQL i buduje hurtownie raportowe dla zespołów.",
            "koszyk": "Dokumentacja",
        }
    ]


def test_podpowiedzi_filtruje_nieznane_i_ogranicza_do_trzech(tmp_path):
    kat = _zapisz_koszyki_kat(tmp_path / "koszyki")
    pierwsza = [
        {"nr": 1, "koszyk": "01-analityka.json", "ocena": "⚠️"},
        {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
    ]
    druga = {"wyniki": [{"nr": 1, "ocena": "⚠️", "zdania": [999, 20, 10, 20, 30]}]}
    brama = AtrapaBramyPelnej([pierwsza], [druga])

    wynik = ocena_wymogow.ocen(WYMOGI, KOSZYKI, kat, "m", brama=brama, klucze_zdan=KLUCZE_ZDAN)

    poz1 = wynik["oceny"][0]
    assert poz1["ocena"] == "⚠️"
    assert poz1["koszyk"] == "01-analityka.json"
    assert "zdania" not in poz1
    assert [p["klucz"] for p in poz1["podpowiedzi"]] == ["klucz-20", "klucz-10", "klucz-30"]
    assert [p["koszyk"] for p in poz1["podpowiedzi"]] == ["Dokumentacja", "Analityka", "Dokumentacja"]


def test_proba_obnizenia_znaku_odrzucona(tmp_path):
    kat = _zapisz_koszyki_kat(tmp_path / "koszyki")
    pierwsza = [
        {"nr": 1, "koszyk": "01-analityka.json", "ocena": "⚠️"},
        {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
    ]
    druga = {"wyniki": [{"nr": 1, "ocena": "❌", "zdania": [10]}]}
    brama = AtrapaBramyPelnej([pierwsza], [druga])

    wynik = ocena_wymogow.ocen(WYMOGI, KOSZYKI, kat, "m", brama=brama, klucze_zdan=KLUCZE_ZDAN)

    assert wynik["procent"] == 62
    assert wynik["oceny"][0]["ocena"] == "⚠️"
    assert wynik["oceny"][0]["koszyk"] == "01-analityka.json"
    assert "zdania" not in wynik["oceny"][0]


@pytest.mark.parametrize(
    "zdania_odp",
    [[], [999], ["nie-liczba", True, -5], None],
    ids=["pusta-lista", "nieznany-numer", "bledne-typy", "brak-listy"],
)
def test_podniesienie_bez_numeru_i_z_nieznanym_numerem_odrzucone(tmp_path, zdania_odp):
    kat = _zapisz_koszyki_kat(tmp_path / "koszyki")
    pierwsza = [
        {"nr": 1, "koszyk": "01-analityka.json", "ocena": "⚠️"},
        {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
    ]
    druga = {"wyniki": [{"nr": 1, "ocena": "✅", "zdania": zdania_odp}]}
    brama = AtrapaBramyPelnej([pierwsza], [druga])

    wynik = ocena_wymogow.ocen(WYMOGI, KOSZYKI, kat, "m", brama=brama, klucze_zdan=KLUCZE_ZDAN)

    assert wynik["procent"] == 62
    assert wynik["oceny"][0]["ocena"] == "⚠️"
    assert wynik["oceny"][0]["koszyk"] == "01-analityka.json"
    assert "zdania" not in wynik["oceny"][0]


@pytest.mark.parametrize(
    "odp_drugie",
    [BladModelu("timeout drugiego sprawdzenia"), "to nie jest json", '{"zly": 1}'],
    ids=["blad-modelu", "zly-json", "brak-listy-wynikow"],
)
def test_blad_drugiego_wywolania_zostawia_pierwsza_ocene(tmp_path, odp_drugie):
    kat = _zapisz_koszyki_kat(tmp_path / "koszyki")
    pierwsza = [
        {"nr": 1, "koszyk": "01-analityka.json", "ocena": "⚠️"},
        {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "✅"},
    ]
    brama = AtrapaBramyPelnej([pierwsza], [odp_drugie])

    wynik = ocena_wymogow.ocen(WYMOGI, KOSZYKI, kat, "m", brama=brama, klucze_zdan=KLUCZE_ZDAN)

    assert wynik["procent"] == 62
    assert wynik["oceny"] == pierwsza
    assert len(brama.wywolania_drugie) == 1


def test_oferta_bez_ostrzezen_i_brakow_nie_wola_modelu_drugi_raz(tmp_path):
    kat = _zapisz_koszyki_kat(tmp_path / "koszyki")
    pierwsza = [
        {"nr": 1, "koszyk": "01-analityka.json", "ocena": "✅"},
        {"nr": 2, "koszyk": "02-dokumentacja.json", "ocena": "➖"},
    ]
    brama = AtrapaBramyPelnej([pierwsza], [])

    wynik = ocena_wymogow.ocen(WYMOGI, KOSZYKI, kat, "m", brama=brama, klucze_zdan=KLUCZE_ZDAN)

    assert wynik["procent"] == 100
    assert brama.wywolania_drugie == []


def test_ocena_jednego_wymogu_nie_zmienia_innych_i_aktualizuje_ocene(tmp_path):
    dane = _utworz_dane_koszykow(tmp_path / "dane")
    poczatkowy = {
        "stan": "ok",
        "procent": 50,
        "liczby": {"mocne": 1, "czesciowe": 0, "braki": 1, "nie_dotyczy": 0},
        "pozycje": [
            {"nr": 1, "typ": "kluczowy", "wymog": "Prowadzenie spotkań", "koszyk": "01-analityka.json", "znak": "✅"},
            {"nr": 2, "typ": "kluczowy", "wymog": "Budowa raportów SQL", "koszyk": "01-analityka.json", "znak": "❌"},
        ],
        "hash_wymogow": "abc",
        "wersja_koszykow": "wersja-1",
        "model": "m",
    }
    wiersz = _oferta_wiersz(
        10,
        **{
            zapis.KOLUMNA: json.dumps(poczatkowy, ensure_ascii=False),
            "Ocena wstępna": zapis.tekst_oceny(poczatkowy),
        },
    )
    mag = MagazynProbny([wiersz])
    brama = AtrapaBramyPelnej([], [{"wyniki": [{"nr": 2, "ocena": "✅", "zdania": [20]}]}])
    kon = SimpleNamespace(dane={"sciezki": {"dane": str(dane)}}, tabele=[625], plik=tmp_path / "automat.toml")

    wynik = ocena_wymogu.ocen_jeden_wymog(
        kon,
        {"tab": 625, **wiersz},
        2,
        ["klucz-20"],
        magazyn=mag,
        brama=brama,
        model="model-oceny",
        ustawienia_odsiewu={},
    )

    assert wynik["zmieniono"] is True
    assert wynik["wynik"]["procent"] == 100
    zapisany = zapis.odczytaj(mag.wiersze[10])
    assert zapisany["procent"] == 100
    assert zapisany["pozycje"][0] == poczatkowy["pozycje"][0]
    assert zapisany["pozycje"][1]["znak"] == "✅"
    assert zapisany["pozycje"][1]["zdania"] == [20]
    assert zapisany["pozycje"][1]["koszyk"] == "02-dokumentacja.json"
    assert mag.wiersze[10]["Ocena wstępna"].startswith("100%")
    # Wskazano tylko klucz-20: model nie dostaje innych zdań z bazy.
    caly = "\n".join(brama.wywolania_drugie[0]["system_staly"]) + "\n" + brama.wywolania_drugie[0]["system"]
    assert "Projektuje zapytania SQL" in caly
    assert "Przygotowuje raporty sprzedaży" not in caly


def test_ocena_jednego_wymogu_sugestia_nie_gwarantuje_sukcesu_a_puste_klucze_biora_cala_baze(tmp_path):
    dane = _utworz_dane_koszykow(tmp_path / "dane")
    poczatkowy = {
        "stan": "ok",
        "procent": 0,
        "liczby": {"mocne": 0, "czesciowe": 0, "braki": 1, "nie_dotyczy": 0},
        "pozycje": [
            {"nr": 1, "typ": "kluczowy", "wymog": "Budowa raportów SQL", "koszyk": "01-analityka.json", "znak": "❌"},
        ],
        "hash_wymogow": "abc",
        "wersja_koszykow": "wersja-1",
        "model": "m",
    }
    wiersz = _oferta_wiersz(11, **{zapis.KOLUMNA: json.dumps(poczatkowy, ensure_ascii=False)})
    mag = MagazynProbny([wiersz])
    kon = SimpleNamespace(dane={"sciezki": {"dane": str(dane)}}, tabele=[625], plik=tmp_path / "automat.toml")

    # 1. Wskazane zdanie to sugestia: model może zostawić ❌.
    brama1 = AtrapaBramyPelnej([], [{"wyniki": [{"nr": 1, "ocena": "❌", "zdania": [10]}]}])
    r1 = ocena_wymogu.ocen_jeden_wymog(
        kon, (625, 11), 1, ["klucz-10"], magazyn=mag, brama=brama1, model="m", ustawienia_odsiewu={}
    )
    assert r1["zmieniono"] is False
    assert zapis.odczytaj(mag.wiersze[11])["pozycje"][0]["znak"] == "❌"
    assert zapis.odczytaj(mag.wiersze[11])["procent"] == 0

    # 2. Pusta lista kluczy -> cała baza trafia do modelu.
    brama2 = AtrapaBramyPelnej([], [{"wyniki": [{"nr": 1, "ocena": "✅", "zdania": [20]}]}])
    r2 = ocena_wymogu.ocen_jeden_wymog(
        kon, (625, 11), 1, [], magazyn=mag, brama=brama2, model="m", ustawienia_odsiewu={}
    )
    assert r2["zmieniono"] is True
    assert zapis.odczytaj(mag.wiersze[11])["procent"] == 100
    caly = "\n".join(brama2.wywolania_drugie[0]["system_staly"]) + "\n" + brama2.wywolania_drugie[0]["system"]
    assert "Przygotowuje raporty sprzedaży" in caly
    assert "Projektuje zapytania SQL" in caly
    assert "Tworzy instrukcje wdrożeniowe" in caly


def _przygotuj_bieg_ponowny(tmp_path, monkeypatch, wiersze, *, wersja="wersja-2", stan_db=None, wyniki_kat=None):
    dane = _utworz_dane_koszykow(tmp_path / "dane", wersja=wersja)
    mag = MagazynProbny(wiersze)
    sciezki = {"dane": str(dane)}
    if stan_db is not None:
        sciezki["stan_db"] = str(stan_db)
    if wyniki_kat is not None:
        sciezki["wyniki"] = str(wyniki_kat)
    kon = SimpleNamespace(dane={"okno_dni": 7, "sciezki": sciezki}, tabele=[625], plik=tmp_path / "automat.toml")
    plik = tmp_path / "modele.toml"
    plik.write_text('[model]\ndostawca = "claude-cli"\nmodel = "claude-sonnet-5-5"\n', encoding="utf-8")
    monkeypatch.setenv("CV_MATCH_MODELE", str(plik))
    import model_ustawienia
    from odsiew.ustawienia import brama_modelu

    ust = model_ustawienia.USTAWIENIA.copy()
    monkeypatch.setattr(model_ustawienia, "USTAWIENIA", ust)
    monkeypatch.setattr(model_ustawienia, "PLIK_MODELI", None)
    monkeypatch.setattr(brama_modelu, "USTAWIENIA", ust)
    monkeypatch.setattr(bieg, "_konfiguracja", lambda a: (kon, dane, {}, tmp_path / "odsiew.toml"))
    monkeypatch.setattr(bieg.bezpiecznik, "sprawdz", lambda _: "")
    monkeypatch.setattr(bieg, "Magazyn", lambda *args, **kwargs: mag)
    return mag, kon


def _dopasowanie_stare(wymogi_lista, znak_wymogu, *, wersja="wersja-1"):
    oceny = [{"nr": i, "koszyk": "01-analityka.json", "ocena": znak_wymogu} for i in range(1, len(wymogi_lista) + 1)]
    wyliczenie = ocena_wymogow.policz(wymogi_lista, oceny)
    return zapis.wynik_oceny(wymogi_lista, {**wyliczenie, "oceny": oceny}, wersja, "m")


def test_po_zmianie_bazy_ten_sam_wymog_w_dwoch_ofertach_to_jedno_wywolanie(tmp_path, monkeypatch):
    wymogi_lista = [{"typ": "kluczowy", "tekst": "Budowa raportów SQL i wskaźników"}]
    w1 = _oferta_wiersz(1, **{zapis.KOLUMNA: json.dumps(_dopasowanie_stare(wymogi_lista, "⚠️"), ensure_ascii=False)})
    w2 = _oferta_wiersz(2, **{zapis.KOLUMNA: json.dumps(_dopasowanie_stare(wymogi_lista, "❌"), ensure_ascii=False)})
    mag, _ = _przygotuj_bieg_ponowny(tmp_path, monkeypatch, [w1, w2], wersja="wersja-2")

    brama = AtrapaBramyPelnej([], [{"wyniki": [{"nr": 1, "ocena": "✅", "zdania": [20]}]}])
    wynik = bieg.uruchom([], brama=brama)

    assert wynik["status"] == "ok"
    assert brama.wywolania_agenta == []
    assert len(brama.wywolania_drugie) == 1
    assert wynik["poprawione_oferty"] == 2
    assert wynik["poprawione_wymogi"] == 2
    for nr in (1, 2):
        dop = zapis.odczytaj(mag.wiersze[nr])
        assert dop["procent"] == 100
        assert dop["wersja_koszykow"] == "wersja-2"
        assert dop["pozycje"][0]["zdania"] == [20]
        assert mag.wiersze[nr]["Ocena wstępna"].startswith("100%")

    # Kolejny cykl bez zmiany wersji nie woła modelu.
    brama_pusta = AtrapaBramyPelnej([], [])
    wynik2 = bieg.uruchom([], brama=brama_pusta)
    assert wynik2["status"] == "ok"
    assert brama_pusta.wywolania_drugie == []


def test_po_zmianie_bazy_pomija_napisane_cv_status_i_poza_oknem(tmp_path, monkeypatch):
    wymogi_lista = [{"typ": "kluczowy", "tekst": "Budowa raportów SQL i wskaźników"}]
    stare_warn = json.dumps(_dopasowanie_stare(wymogi_lista, "⚠️"), ensure_ascii=False)
    stare_ok = json.dumps(_dopasowanie_stare(wymogi_lista, "✅"), ensure_ascii=False)
    dawno = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()

    # Oferta 1: CV_GOTOWE w stan.db -> pominięta
    stan_plik = tmp_path / "stan.db"
    s = st.Stan(stan_plik)
    s.przejdz(625, 1, st.WYBRANA, "test")
    s.przejdz(625, 1, st.CV_W_TOKU, "test")
    s.przejdz(625, 1, st.CV_GOTOWE, "test")
    s.zamknij()

    # Oferta 2: cv-dopasowane.md w teczce -> pominięta
    wyniki_kat = tmp_path / "wyniki"
    kat2 = wyniki_kat / "pracodawca-2-rola-2-2026-01-01"
    kat2.mkdir(parents=True)
    (kat2 / teczka.ZNACZNIK).write_text(json.dumps({"tab": 625, "wiersz": 2}), encoding="utf-8")
    (kat2 / "cv-dopasowane.md").write_text("# CV", encoding="utf-8")

    wiersze = [
        _oferta_wiersz(1, **{zapis.KOLUMNA: stare_warn}),
        _oferta_wiersz(2, **{zapis.KOLUMNA: stare_warn}),
        _oferta_wiersz(3, **{"Status aplikacji": "WYSŁANE", zapis.KOLUMNA: stare_warn}),
        _oferta_wiersz(4, Posted=dawno, Pobrano=dawno, **{zapis.KOLUMNA: stare_warn}),
        _oferta_wiersz(5, **{zapis.KOLUMNA: stare_ok}),
        _oferta_wiersz(6, **{zapis.KOLUMNA: stare_warn}),
    ]
    mag, _ = _przygotuj_bieg_ponowny(
        tmp_path, monkeypatch, wiersze, wersja="wersja-2", stan_db=stan_plik, wyniki_kat=wyniki_kat
    )

    brama = AtrapaBramyPelnej([], [{"wyniki": [{"nr": 1, "ocena": "✅", "zdania": [20]}]}])
    wynik = bieg.uruchom([], brama=brama)

    assert wynik["status"] == "ok"
    assert len(brama.wywolania_drugie) == 1
    assert wynik["poprawione_oferty"] == 1
    assert wynik["poprawione_wymogi"] == 1
    assert [w["id"] for w in mag.zapisy] == [6]


def test_raport_kroku_cykl_ocena_podaje_poprawione_wymogi_i_oferty(tmp_path):
    wynik = {
        "status": "ok",
        "zapisane": 0,
        "ocenione": 0,
        "bez_procentu": 0,
        "bledy_oceny": 0,
        "ponowione_oferty": 3,
        "poprawione_oferty": 2,
        "poprawione_wymogi": 4,
    }
    cykl_atrapa = SimpleNamespace(
        kon=None, tmp=tmp_path, odsiew_toml=tmp_path / "odsiew.toml",
        a=SimpleNamespace(config=str(tmp_path / "automat.toml"), na_sucho=False),
    )

    def podproces(arg):
        Path(arg[arg.index("--wynik-json") + 1]).write_text(json.dumps(wynik), encoding="utf-8")
        return 0

    status, kod, uwagi = cykl_ocena.krok_cyklu(cykl_atrapa, podproces, iter((0.0, 4.0)).__next__)
    assert (status, kod) == ("ok", 0)
    assert "4" in uwagi and "2" in uwagi
    assert "poprawiono" in uwagi


def test_stary_wpis_bez_nowych_pol_czytany_bez_bledu(tmp_path):
    stary = {
        "stan": "ok",
        "procent": 75,
        "liczby": {"mocne": 1, "czesciowe": 1, "braki": 0, "nie_dotyczy": 0},
        "pozycje": [
            {"nr": 1, "typ": "kluczowy", "wymog": "SQL", "koszyk": "01-analityka.json", "znak": "✅"},
            {"nr": 2, "typ": "mile_widziany", "wymog": "Dokumentacja", "koszyk": "02-dokumentacja.json", "znak": "⚠️"},
        ],
        "hash_wymogow": "abc",
        "wersja_koszykow": "stara",
        "model": "m",
    }
    wiersz = {"tab": 625, "id": 1, "dopasowanie": json.dumps(stary, ensure_ascii=False), "ocena": "75%"}
    odczyt = zapis.odczytaj(wiersz)
    assert odczyt == stary
    widok = oferta_wymogi.stan_karty(wiersz)
    assert widok is not None and widok.klucz == "ocenione" and widok.procent == 75
    dop = oz.z_nazwami_koszykow(odczyt, tmp_path)
    wpisy = oz.mapa(dop, {"2": "Częściowo."})
    assert len(wpisy) == 2


def test_ocena_md_zawiera_zdanie_z_bazy_przy_podniesionym_wymogu(tmp_path, monkeypatch):
    dane = _utworz_dane_koszykow(tmp_path / "dane")
    dop = {
        "stan": "ok",
        "procent": 88,
        "liczby": {"mocne": 1, "czesciowe": 1, "braki": 0, "nie_dotyczy": 0},
        "pozycje": [
            {
                "nr": 1,
                "typ": "kluczowy",
                "wymog": "Budowa raportów SQL",
                "koszyk": "02-dokumentacja.json",
                "znak": "✅",
                "zdania": [20],
            },
            {
                "nr": 2,
                "typ": "mile_widziany",
                "wymog": "Raportowanie sprzedaży",
                "koszyk": "01-analityka.json",
                "znak": "⚠️",
                "zdania": [10],
                "podpowiedzi": [
                    {"nr": 10, "klucz": "klucz-10", "tekst": "Przygotowuje raporty sprzedaży.", "koszyk": "Analityka"}
                ],
            },
        ],
    }
    kon = pomoc.kon(2)
    kon.dane["potok"]["prog_oceny"] = 40
    kon.dane["sciezki"]["dane"] = str(dane)

    class BramaDowodow:
        BladModelu = ab.BladModelu

        def zapytaj(self, *a, **kw):
            return json.dumps({"dowody": {"2": "Masz podstawy raportowania."}, "luki": []}), {}

    monkeypatch.setattr(kroki_modelu.op, "dodaj_luki_oceny", lambda *a, **kw: None)
    k = SimpleNamespace(
        kon=kon,
        kat=tmp_path,
        brama=BramaDowodow(),
        limit=lambda krok: 10,
        uzycie={},
        model="",
        narzedzia=SimpleNamespace(baza=lambda: "BAZA", repo=pomoc.KORZEN),
        dane={"opis": "Opis", "pomin_kontrole": set()},
        oferta={"firma": "Beta", "tytul": "Analityk", "dopasowanie": json.dumps(dop, ensure_ascii=False)},
    )
    kroki_modelu.krok_ocena(k)
    tekst = (tmp_path / "ocena.md").read_text(encoding="utf-8")

    assert "Projektuje zapytania SQL i buduje hurtownie raportowe dla zespołów." in tekst
    assert "Przygotowuje raporty sprzedaży." in tekst
    assert oferty_liczniki.ocena_z_pliku(tmp_path) == 88
    dlaczego, braki = strona_karty.ocena_z_teczki(tmp_path)
    assert "Projektuje zapytania SQL" in dlaczego
    assert "Raportowanie sprzedaży" in braki
    oc = kontrole_pominiecia.ocena_ponizej_progu("ocena 88%: x", tmp_path)
    assert oc.wynik == 88 and len(oc.mocne) == 1


def test_odtworz_nie_uruchamia_drugiego_sprawdzenia(tmp_path, monkeypatch):
    from automat import ocena_wymogow_odtworzenie as odtw

    wywolania_drugiego = []

    class OdtwarzaczZDrugim(odtw.Odtwarzacz):
        def zapytaj_model(self, *args, **kwargs):
            wywolania_drugiego.append((args, kwargs))
            return json.dumps({"wyniki": [{"nr": 1, "ocena": "✅", "zdania": [1]}]})

    kopia = tmp_path / "oferty.db"
    wymogi_plik = tmp_path / "wymogi.json"
    wymogi_plik.write_text(
        json.dumps([{"oferta": "625/1", "firma": "Alfa", "typ": "kluczowy", "tekst": "SQL"}], ensure_ascii=False),
        encoding="utf-8",
    )
    kat_ocen = tmp_path / "oceny"
    kat_ocen.mkdir()
    (kat_ocen / "oferta-01-wymogi.json").write_text(
        json.dumps([{"nr": 1, "wymog": "SQL"}], ensure_ascii=False), encoding="utf-8"
    )
    (kat_ocen / "ocena-01.json").write_text(
        json.dumps([{"nr": 1, "koszyk": "01-analityka.json", "ocena": "⚠️"}], ensure_ascii=False), encoding="utf-8"
    )
    kat_kosz = tmp_path / "koszyki"
    kat_kosz.mkdir()
    (kat_kosz / "01-analityka.json").write_text(
        json.dumps({"koszyk": "Analityka", "zdania": {"1": "Pisze zapytania SQL."}}, ensure_ascii=False),
        encoding="utf-8",
    )
    kat_v2 = tmp_path / "katalog-v2.json"
    kat_v2.write_text(json.dumps([{"nazwa": "Analityka", "opis": "SQL"}], ensure_ascii=False), encoding="utf-8")

    from automat.magazyn_sqlite import MagazynSqlite
    mag_db = MagazynSqlite(SimpleNamespace(tabele=[625]), plik=str(kopia))
    mag_db.wstaw(625, [{"id": 99, "Company": "Inna", "Job Title": "Inna"}], zachowaj_id=True)
    mag_db.zamknij()
    monkeypatch.setattr(odtw, "Odtwarzacz", OdtwarzaczZDrugim)

    raport = odtw.odtworz(kopia, wymogi_plik, kat_ocen, kat_kosz, kat_v2)

    assert raport["bieg"]["status"] == "ok"
    assert raport["zgodne_procenty"] == (1, 1)
    assert raport["zgodne_znaki"] == (1, 1)
    assert wywolania_drugiego == []

