"""Ślady etapów i izolacja awarii eksportera."""
import builtins
import socket

from automat import slad


@slad.wezel("Przykładowa decyzja")
def _decyzja(opis):
    return {"opis": opis, "werdykt": "dalej"}


def test_bez_sekcji_nie_importuje_sdk_i_nie_otwiera_sieci(tmp_path, monkeypatch):
    plik = tmp_path / "automat.toml"
    plik.write_text("[automat]\n")
    importuj = builtins.__import__
    proby = []

    def bez_sdk(nazwa, *args, **kwargs):
        if nazwa.split(".")[0] == "langfuse":
            proby.append("import Langfuse")
            raise AssertionError("import Langfuse")
        return importuj(nazwa, *args, **kwargs)

    def bez_sieci(*args, **kwargs):
        proby.append("połączenie sieciowe")
        raise AssertionError("próba otwarcia sieci")

    monkeypatch.setattr(builtins, "__import__", bez_sdk)
    monkeypatch.setattr(socket, "create_connection", bez_sieci)
    with slad.bieg("odsiew", plik=plik), slad.oferta(7, 1, "Firma"):
        assert _decyzja("opis")["werdykt"] == "dalej"
    assert proby == []


def test_awaria_eksportu_nie_zmienia_wyniku(caplog):
    def awaria(*args):
        raise OSError("błąd transportu")

    with slad.bieg("odsiew", eksportuj=awaria), slad.oferta(7, 1, "Firma"):
        wynik = _decyzja("pełny opis")
    assert wynik == {"opis": "pełny opis", "werdykt": "dalej"}
    assert "Langfuse" in caplog.text


def test_paczka_modelu_jest_w_pelni_widoczna_z_kazdej_oferty():
    eksport = []
    dlugi = "a" * 100_000
    with slad.bieg("odsiew", eksportuj=lambda *args: eksport.append(args)):
        with slad.oferta(7, 1, "Firma A"):
            _decyzja("opis A")
        with slad.oferty([(7, 1, "Firma A"), (7, 2, "Firma B")]):
            with slad.obserwacja("Triaż", {"prompt": dlugi}, typ="generation") as w:
                w.wyjscie = dlugi
    assert [sesja for sesja, *_ in eksport] == ["7/1", "7/2"]
    for _, _, _, wezly in eksport:
        triaz = wezly[-1]
        assert triaz.wejscie == {"prompt": dlugi}
        assert triaz.wyjscie == dlugi
        assert triaz.typ == "generation"


def test_zmiana_ustawien_wlacza_eksport_od_nastepnego_biegu(tmp_path, monkeypatch):
    from automat import slad_langfuse

    konfiguracje = []
    eksport = []

    def otworz(ustawienia):
        konfiguracje.append(ustawienia)
        return lambda *args: eksport.append(args)

    monkeypatch.setattr(slad_langfuse, "Eksporter", otworz)
    plik = tmp_path / "automat.toml"
    for klucz in ("", "env:TEST_KLUCZ"):
        plik.write_text(
            '[langfuse]\nadres = "https://example.test"\nklucz_publiczny = "publiczny"\n'
            f'klucz_tajny = "{klucz}"\n'
        )
        with slad.bieg("odsiew", plik=plik), slad.oferta(7, 1, "Firma"):
            _decyzja("opis")
    assert konfiguracje == [{
        "adres": "https://example.test", "klucz_publiczny": "publiczny", "klucz_tajny": "env:TEST_KLUCZ",
    }]
    assert len(eksport) == 1


def test_reguly_zdan_daja_tabele_i_wynik_w_eksporterze_pamieciowym():
    from odsiew.tryb_pracy import _rozpoznaj

    eksport = []
    with slad.bieg("odsiew", eksportuj=lambda *args: eksport.append(args)), slad.oferta(7, 1, "Firma"):
        wynik = _rozpoznaj(["Need an office.", "Bez deklaracji."], {
            "sygnaly_biurowe": ["office"], "adres_biura": ["need an office"],
        }, oczekiwane={"zdalna"})
    [tabela] = eksport[0][-1]
    assert tabela.nazwa == "Tryb pracy: tabela zdań"
    assert tabela.wyjscie["wynik"] == slad.migawka(wynik)
    wpis, neutralne = tabela.wyjscie["zdania"]
    assert {(f["lista"], f["fraza"]) for f in wpis["trafione frazy"]} >= {
        ("sygnaly_biurowe", "office"), ("adres_biura", "need an office"),
    }
    assert neutralne["zdanie"] == "Bez deklaracji."


def test_maskowanie_chroni_sekrety_i_zostawia_tresc():
    from automat.slad_langfuse import maskuj

    dane = {
        "token": "przykladowy-sekret",
        "opis": "Basic requirements and token counting",
        "nagłówek": "Authorization: Bearer przykladowy-sekret",
        "wiadomość": "Błąd klucza przykladowy-sekret w API",
    }
    assert maskuj(dane, ("przykladowy-sekret",)) == {
        "token": "[UKRYTO]",
        "opis": dane["opis"],
        "nagłówek": "Authorization: Bearer [UKRYTO]",
        "wiadomość": "Błąd klucza [UKRYTO] w API",
    }


def test_eksporter_przekazuje_poziom_ostrzezenia_i_bledu():
    from unittest.mock import Mock

    from automat.slad_langfuse import Eksporter

    eksporter = object.__new__(Eksporter)
    rodzic = Mock()
    for wezel, poziom in ((slad.Wezel("a", {}), "DEFAULT"), (slad.Wezel("b", {}, poziom="WARNING"), "WARNING"),
                          (slad.Wezel("c", {}, blad=True, poziom="WARNING"), "ERROR")):
        eksporter._wyslij(rodzic, wezel)
        assert rodzic.start_observation.call_args.kwargs["level"] == poziom
