"""Regresje sporów stylu z grudnia i dodatkowa runda uruchamiana z teczki."""

import atrapa_bramy as ab
import pytest

from automat import oferta_ekran, oferta_kontrola, rozstrzygniecia as roz, serwer_klik, serwer_strony, stan as st, strona, teczka
from automat.strona_widok import Widok

JASNOSC = "cv-filtr-jasnosci"
KRYTYK = "cv-krytyk-dopasowania"
JEZYK = "cv-filtr-jezyka"
AKCJA = "popraw_styl"


@pytest.fixture
def potok(tmp_path, monkeypatch):
    monkeypatch.setattr(teczka, "uruchom_skrypt", ab.pdf_atrapa)
    monkeypatch.setattr(teczka, "strony_pdf", lambda *_: 2)
    return ab.zbuduj(katalog=tmp_path, potok={"rundy_poprawek": 2})


def ustaw_uwagi(p, uwagi):
    p.brama.odp.update({f"filtr-{n}": f"{t}\nWERDYKT: POPRAW" for n, t in uwagi.items()})


@pytest.mark.parametrize("uwagi", [
    {JASNOSC: "[ogólnik] zestawia kroki wdrożenia z zapisami w bazie"},
    {JASNOSC: "[ogólnik] W firmie z branży spożywczej", KRYTYK: "Dopasuj przykład do wymagań oferty."},
    {JASNOSC: "[rytm] The agent cut purchasing costs"},
], ids=["13016-1953", "13016-2009", "13178-1919"])
def test_grudniowy_spor_stylu_po_dwoch_rundach(potok, uwagi):
    p, stan, wyniki = potok
    ustaw_uwagi(p, uwagi)
    # Te zatrzymania wystąpiły przy wznowieniu po prawdziwym rozstrzygnięciu.
    p.brama.odp["filtr-cv-filtr-faktow"] = "Sprawdź pokrycie zdania w bazie.\nWERDYKT: POPRAW"
    assert p.przetworz(625, 7) == st.DECYZJA
    kat = teczka.znajdz(wyniki, 625, 7)
    pytanie, = roz.otwarte(kat)
    roz.odpowiedz(stan, kat, 625, 7, {pytanie["id"]: ("zostaw_mimo_uwagi", "")}, kto="test")
    stan.przejdz(625, 7, st.WYBRANA, "test", "rozstrzygnięto")
    assert p.przetworz(625, 7) == st.CV_GOTOWE, stan.aplikacja(625, 7)["powod"]
    assert [n for n in p.brama.wywolania if n.startswith("poprawka-")] == ["poprawka-1", "poprawka-2"]
    protokol = (kat / "weryfikacja.md").read_text()
    assert "Całość: OK" in protokol
    assert "Nierozwiązane uwagi stylu" in protokol
    for uwaga in uwagi.values():
        assert uwaga in protokol


def klik(p, stan, akcja, **pola):
    return serwer_strony.obsluz_klik(p.kon, p.magazyn, stan, {
        "akcja": akcja, "tab": "625", "wiersz": "7",
        "znacznik": strona.znacznik(p.kon["strona.token"]), **pola,
    })[0]


def test_przycisk_popraw_styl_jeszcze_raz(potok, monkeypatch):
    p, stan, wyniki = potok
    uwaga = "Podziel za długie zdanie na dwa."
    ustaw_uwagi(p, {JASNOSC: uwaga})
    p.przetworz(625, 7)
    widok = Widok(p.kon, stan, strona.znacznik(p.kon["strona.token"]))
    html = oferta_ekran.strona_oferta(widok, 625, 7)
    assert "Popraw styl jeszcze raz" in html
    assert f'value="{AKCJA}"' in html
    assert "Nierozwiązane uwagi stylu" not in html
    assert uwaga not in html
    assert uwaga in (teczka.znajdz(wyniki, 625, 7) / "weryfikacja.md").read_text(encoding="utf-8")
    assert stan.stan_wiersza(625, 7) == st.CV_GOTOWE

    przed = len(p.brama.wywolania)

    def popraw(_krok, kw):
        assert uwaga in kw["tresc"]
        p.brama.odp[f"filtr-{JASNOSC}"] = "WERDYKT: OK BEZ ZMIAN"
        return '{"poprawiono": ["Podzielono zdanie"], "jak_aplikowac_md": "Nowy tekst instrukcji."}'

    p.brama.odp["poprawka"] = popraw
    starty = []
    monkeypatch.setattr(serwer_klik.potok_w_tle, "uruchom", lambda _kon, tab, wiersz: starty.append((tab, wiersz)))
    assert klik(p, stan, AKCJA) == 303
    assert klik(p, stan, AKCJA) == 409
    assert starty == [(625, 7)]
    assert serwer_klik.adres_po_kliku({"akcja": AKCJA, "tab": "625", "wiersz": "7"}) == "oferta/625/7"
    assert p.przetworz(625, 7) == st.CV_GOTOWE
    po = p.brama.wywolania[przed:]
    assert sum(n.startswith("poprawka-") for n in po) == 1
    assert "filtr-cv-filtr-faktow" not in po
    assert "filtr-cv-filtr-deklaracji" not in po
    assert "cv" not in po
    kat = teczka.znajdz(wyniki, 625, 7)
    assert "Nowy tekst instrukcji." in (kat / "jak-aplikowac.md").read_text()
    assert "Podzielono zdanie" in (kat / "weryfikacja.md").read_text()
    assert all(poz["ok"] for poz in oferta_kontrola.kontrola_teczki(kat))
    assert f'value="{AKCJA}"' not in oferta_ekran.strona_oferta(widok, 625, 7)
    assert klik(p, stan, AKCJA) == 409


def test_dodatkowy_styl_nie_dopuszcza_za_dlugiego_pdf(potok, monkeypatch):
    p, stan, _ = potok
    ustaw_uwagi(p, {JASNOSC: "Skróć zdanie."})
    assert p.przetworz(625, 7) == st.CV_GOTOWE
    monkeypatch.setattr(serwer_klik.potok_w_tle, "uruchom", lambda *_: None)
    assert klik(p, stan, AKCJA) == 303
    monkeypatch.setattr(teczka, "strony_pdf", lambda *_: 5)
    assert p.przetworz(625, 7) == st.ZATRZYMANA
    assert "CV ma 5 stron" in stan.aplikacja(625, 7)["powod"]
    assert "skrocenie" not in p.brama.wywolania
    assert p.brama.wywolania.count("filtr-cv-filtr-faktow") == 1
    # Wznowienie nie może ominąć kontroli długości ani dopisać kolejnej poprawki stylu.
    assert klik(p, stan, "wznow") == 303
    assert p.przetworz(625, 7) == st.ZATRZYMANA
    monkeypatch.setattr(teczka, "strony_pdf", lambda *_: 2)
    assert klik(p, stan, "wznow") == 303
    assert p.przetworz(625, 7) == st.CV_GOTOWE
    assert p.brama.wywolania.count("poprawka-styl") == 1
    assert p.brama.wywolania.count("filtr-cv-filtr-faktow") == 1


def test_zatrzymana_poprawka_stylu_blokuje_wysylke_mimo_starej_proby(potok, monkeypatch):
    p, stan, _ = potok
    ustaw_uwagi(p, {JASNOSC: "Skróć zdanie."})
    assert p.przetworz(625, 7) == st.CV_GOTOWE
    assert klik(p, stan, "proba") == 303
    assert klik(p, stan, "cofnij") == 303

    monkeypatch.setattr(serwer_klik.potok_w_tle, "uruchom", lambda *_: None)
    assert klik(p, stan, AKCJA) == 303
    monkeypatch.setattr(teczka, "strony_pdf", lambda *_: 5)
    assert p.przetworz(625, 7) == st.ZATRZYMANA
    for akcja in ("reczna", "wyslij", "proba"):
        assert klik(p, stan, akcja) == 409
    widok = Widok(p.kon, stan, strona.znacznik(p.kon["strona.token"]))
    html = oferta_ekran.strona_oferta(widok, 625, 7)
    assert 'value="reczna"' not in html

    monkeypatch.setattr(teczka, "strony_pdf", lambda *_: 2)
    assert klik(p, stan, "wznow") == 303
    assert p.przetworz(625, 7) == st.CV_GOTOWE
    assert klik(p, stan, "reczna") == 303


@pytest.mark.parametrize("dodatkowa", [False, True], ids=["zwykla", "dodatkowa"])
@pytest.mark.parametrize("odpowiedz", ["zostaw_mimo_uwagi", "popraw_jeszcze_raz"])
@pytest.mark.parametrize("werdykt", ["POPRAW", "`POPRAW`"], ids=["tekst", "kod"])
def test_popraw_filtra_jezyka_wymaga_decyzji(potok, monkeypatch, dodatkowa, odpowiedz, werdykt):
    p, stan, wyniki = potok
    monkeypatch.setattr(serwer_klik.potok_w_tle, "uruchom", lambda *_: None)
    if dodatkowa:
        ustaw_uwagi(p, {JASNOSC: "Skróć zdanie."})
        assert p.przetworz(625, 7) == st.CV_GOTOWE
        assert klik(p, stan, AKCJA) == 303
    uwaga = "Nieprzetłumaczony nagłówek."
    p.brama.odp[f"filtr-{JEZYK}"] = f"{uwaga}\nWERDYKT: {werdykt}"
    assert p.przetworz(625, 7) == st.DECYZJA
    kat = teczka.znajdz(wyniki, 625, 7)
    pytanie, = roz.otwarte(kat)
    assert pytanie["zrodlo"] == JEZYK
    assert uwaga in pytanie["sporna_rzecz"]
    assert {o["dzialanie"] for o in pytanie["odpowiedzi"]} == {"zostaw_mimo_uwagi", "popraw_jeszcze_raz"}
    przed = p.brama.wywolania.count("poprawka-styl")
    assert przed == int(dodatkowa)
    assert p.brama.wywolania.count("poprawka-1") == 1
    assert p.brama.wywolania.count("poprawka-2") == 1

    assert klik(p, stan, "rozstrzygnij", **{f"odp_{pytanie['id']}": odpowiedz}) == 303
    if odpowiedz == "popraw_jeszcze_raz":
        def popraw(_krok, kw):
            assert uwaga in kw["tresc"]
            return '{"poprawiono": ["Poprawiono nagłówek"]}'

        p.brama.odp["poprawka"] = popraw
        assert p.przetworz(625, 7) == st.DECYZJA
        ponowne, = roz.otwarte(kat)
        assert ponowne["id"] != pytanie["id"]
        assert klik(p, stan, "rozstrzygnij", **{f"odp_{ponowne['id']}": "zostaw_mimo_uwagi"}) == 303
        przed += 1
    filtr_przed = p.brama.wywolania.count(f"filtr-{JEZYK}")
    assert p.przetworz(625, 7) == st.CV_GOTOWE
    assert p.brama.wywolania.count("poprawka-styl") == przed
    assert p.brama.wywolania.count(f"filtr-{JEZYK}") == filtr_przed
    assert p.brama.wywolania.count("filtr-cv-filtr-faktow") == 1
    assert "Całość: OK" in (kat / "weryfikacja.md").read_text()
    assert not roz.otwarte(kat)


@pytest.mark.parametrize("dodatkowa", [False, True], ids=["zwykla", "dodatkowa"])
def test_poprawka_stylu_zachowuje_odpowiedz_z_poprzedniego_biegu(potok, monkeypatch, dodatkowa):
    import datetime
    import json

    from automat import weryfikacja_uwagi as wu

    p, stan, wyniki = potok
    sporne = "I built the whole platform."
    nowe = "I prepared a prototype."
    filtr = f"## CV\n1. „{sporne}” → BRAK POKRYCIA\nWERDYKT: POPRAW"
    r, = wu.parsuj_filtr_faktow(filtr)
    kat = teczka.zaloz(wyniki, ab.WIERSZ, "pierwszy", datetime.date(2026, 12, 9))
    roz.zapisz(kat, [dict(r, odpowiedz="wlasne", wlasne_brzmienie=nowe, zastosowano=True)])
    poprawka = json.dumps({"cv_html": f"<h1>Anna</h1><p>{sporne}</p>", "poprawiono": ["Podzielono zdanie"]})
    ustaw_uwagi(p, {JASNOSC: "Podziel zdanie."})
    p.brama.odp["poprawka"] = poprawka
    assert p.przetworz(625, 7) == st.CV_GOTOWE
    if dodatkowa:
        monkeypatch.setattr(serwer_klik.potok_w_tle, "uruchom", lambda *_: None)
        assert klik(p, stan, AKCJA) == 303
        assert p.przetworz(625, 7) == st.CV_GOTOWE
        assert p.brama.wywolania.count("filtr-cv-filtr-faktow") == 1
    assert "poprawka-1" in p.brama.wywolania
    html = (kat / "cv-dopasowane.html").read_text(encoding="utf-8")
    assert nowe in html
    assert sporne not in html
    assert "Odpowiedzi z poprzednich biegów" in (kat / "weryfikacja.md").read_text(encoding="utf-8")


def test_popraw_cv_po_przerwanej_poprawce_stylu_wykonuje_pelna_kontrole(potok, monkeypatch):
    p, stan, _ = potok
    ustaw_uwagi(p, {JASNOSC: "Skróć zdanie."})
    assert p.przetworz(625, 7) == st.CV_GOTOWE
    monkeypatch.setattr(serwer_klik.potok_w_tle, "uruchom", lambda *_: None)
    assert klik(p, stan, AKCJA) == 303
    p.brama.odp[f"filtr-{JASNOSC}"] = "Przerwana odpowiedź filtra"
    assert p.przetworz(625, 7) == st.ZATRZYMANA

    przed = len(p.brama.wywolania)
    p.brama.odp[f"filtr-{JASNOSC}"] = "WERDYKT: OK BEZ ZMIAN"
    assert klik(p, stan, "popraw_cv_fakty") == 303
    assert p.przetworz(625, 7) == st.CV_GOTOWE
    po = p.brama.wywolania[przed:]
    assert "cv" in po
    assert "filtr-cv-filtr-faktow" in po
    assert "filtr-cv-filtr-deklaracji" in po
