"""Ocena stanowiska i porównanie kroku 7 na krótkich tytułach."""

import json

import pytest

from odsiew import skrypt_porownanie, skrypt_ustawienia, ustawienia
from odsiew.skrypt_stanowisko import stanowisko


@pytest.mark.parametrize(("tytul", "decyzja", "trafienie"), [
    ("Senior Python Developer", "odpada", "Developer"),
    ("Developer Relations Manager", "nie wiem", "developer relations"),
    ("Developer Relations Manager AI", "przechodzi", "AI"),
    ("Marketing Automation Specialist", "przechodzi", "Automation"),
    ("Office Manager", "nie wiem", ""),
    ("AI-powered Office Manager", "przechodzi", "AI"),
    ("AI Python Developer", "odpada", "Developer"),
])
def test_stanowisko_z_domyslnych_list(monkeypatch, tytul, decyzja, trafienie):
    monkeypatch.setattr(ustawienia, "DANE_CZUJKI", {})
    wynik = stanowisko({"tytul": tytul, "zrodlo": "linkedin"})
    assert wynik["krok"] == 7
    assert wynik["decyzja"] == decyzja
    assert trafienie.casefold() in wynik["powod"].casefold()
    assert wynik["cytat"] == tytul


def test_portal_nadpisuje_liste_wspolna(monkeypatch):
    monkeypatch.setattr(ustawienia, "DANE_CZUJKI", {
        "filtry": {"tytul_rdzen": ["office"]},
        "portale": {"justjoin": {"filtry": {"tytul_rdzen": []}}},
    })
    rekord = {"tytul": "Office Manager", "zrodlo": "linkedin"}
    assert stanowisko(rekord)["decyzja"] == "przechodzi"
    assert stanowisko({**rekord, "zrodlo": "czujka:justjoin"})["decyzja"] == "nie wiem"


def test_puste_listy_z_prototypu(monkeypatch):
    for pole in skrypt_ustawienia.POLA:
        monkeypatch.setattr(ustawienia, pole, getattr(ustawienia, pole))
    proto = {"stanowisko": {"tytul_odpada": [], "tytul_wyjatki": [], "tytul_pasuje": []}}
    skrypt_ustawienia.zastosuj(skrypt_ustawienia.z_prototypu(proto))
    assert stanowisko({"tytul": "AI Python Developer"})["decyzja"] == "nie wiem"


def _wiersze(oferta, *oceny):
    return [{"oferta": oferta, "krok": krok, "kryterium": kryterium, "decyzja": decyzja, **dodatki}
            for krok, kryterium, decyzja, dodatki in oceny]


DLUGI = ("długość opisu", "przechodzi", {})


def _tabela_wzorca():
    """Oferta 1 odpada w kroku 2, 2 czeka na sprawdzenie w kroku 1, 3 idzie do weryfikacji, 4 nie wie, 5 przechodzi."""
    return [
        *_wiersze("1", (1, *DLUGI), (2, "tryb pracy", "odpada", {})),
        *_wiersze("2", (1, "długość opisu", "do sprawdzenia", {})),
        *_wiersze("3", (1, *DLUGI), (6, "pensja", "do weryfikacji", {"decyzja_skryptu": "odpada"}),
                  (7, "stanowisko", "przechodzi", {})),
        *_wiersze("4", (1, *DLUGI), (2, "tryb pracy", "nie wiem", {}), (7, "stanowisko", "przechodzi", {})),
        *_wiersze("5", (1, *DLUGI), (5, "język", "przechodzi", {}), (7, "stanowisko", "przechodzi", {})),
    ]


def _format(wiersze, pelny):
    if not pelny:
        return wiersze
    oferty = {}
    for w in wiersze:
        oferty.setdefault(w["oferta"], []).append({k: v for k, v in w.items() if k != "oferta"})
    return {"oferty": [{"rekord": {"oferta": o}, "odsiew": lista} for o, lista in oferty.items()]}


@pytest.mark.parametrize("pelny", [False, True], ids=["tabela wierszy", "wynik prototypu"])
@pytest.mark.parametrize("kryteria", [["stanowisko"], ["długość opisu", "stanowisko"]], ids=["sam krok 7", "z krokiem 1"])
def test_porownanie_kroku_7_uwzglednia_wyniki_wczesniejszych_krokow(monkeypatch, tmp_path, capsys, pelny, kryteria):
    for pole in skrypt_ustawienia.POLA:
        monkeypatch.setattr(ustawienia, pole, getattr(ustawienia, pole))
    oferty = [{"oferta": str(i), "tytul": "Office Manager", "zrodlo": "linkedin", "opis": "Opis roli. " * 60}
              for i in range(1, 7)]
    oferty[1]["opis"] = "Krótki opis roli."
    plik_ofert = tmp_path / "oferty.json"
    plik_wzorca = tmp_path / "wzorzec.json"
    plik_ustawien = tmp_path / "prototyp.toml"
    plik_ofert.write_text(json.dumps(oferty[:5]), encoding="utf-8")
    plik_wzorca.write_text(json.dumps(_format(_tabela_wzorca(), pelny)), encoding="utf-8")
    plik_ustawien.write_text('[stanowisko]\ntytul_pasuje = ["office"]\n[bramki]\nprog_opisu_znakow = 400\n',
                             encoding="utf-8")
    argumenty = ["--oferty", str(plik_ofert), "--wzorzec", str(plik_wzorca), "--ustawienia-prototypu", str(plik_ustawien)]
    argumenty += [a for k in kryteria for a in ("--kryterium", k)]

    assert skrypt_porownanie.main(argumenty) == 0
    wydruk = capsys.readouterr().out
    assert "krok 7 · stanowisko: przechodzi: 3 |" in wydruk and "różnic: 1" not in wydruk
    wynik = skrypt_porownanie.porownaj(
        oferty[:5], skrypt_porownanie.wczytaj_wzorzec(plik_wzorca), kryteria=kryteria,
        zatrzymania=skrypt_porownanie.kroki_zatrzymania(skrypt_porownanie.wiersze_wzorca(plik_wzorca)))
    assert wynik["stanowisko"]["liczniki"] == {"przechodzi": 3}  # oferty 3, 4 i 5; 1 i 2 zatrzymane

    plik_ofert.write_text(json.dumps(oferty), encoding="utf-8")
    assert skrypt_porownanie.main(argumenty) == 1
    assert "różnica 6:" in capsys.readouterr().out
