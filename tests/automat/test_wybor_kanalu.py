"""Testy reguły wyboru adresu wysyłki (D-2026-12-15-13), pól do ekranu, historii zmian i przeliczania pytań."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import pomoc
from automat import (
    kanal_zrodla,
    kroki_bramki,
    kroki_formularz,
    kroki_kanal,
    oferta_historia,
    przelicz_pytania_kanalu as przelicz,
    rozstrzygniecia as roz,
    rozstrzygniecia_kroki as rk,
    stan as st,
    teczka,
    wybor_kanalu,
    zwiad_api,
)

UUID_A = "11111111-2222-3333-4444-555555555555"
UUID_B = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
LEVER_A = f"https://jobs.lever.co/alfa/{UUID_A}/apply"
LEVER_B = f"https://jobs.lever.co/alfa/{UUID_B}/apply"
GREENHOUSE_A = "https://boards.greenhouse.io/alfasystems/jobs/987654"
PORTAL_JJ = "https://justjoin.it/job-offer/alfa-systems-technical-consultant-warszawa"
PORTAL_RJ = "https://rocketjobs.pl/oferta-pracy/beta-group-technology-consultant-warszawa"


@pytest.fixture
def skrypt(monkeypatch):
    repo = pomoc.KORZEN
    kroki_bramki.Narzedzia(repo)
    modul = kroki_bramki._modul(repo / "bin/zwiad-kanal-bez-ai.py", "zwiad_wybor_test")
    monkeypatch.setattr(modul, "pobierz", lambda url: (404, "", url))
    monkeypatch.setattr(modul, "kod", lambda url: (404, url))
    monkeypatch.setattr(modul, "z_mapy", lambda *a, **kw: [])
    monkeypatch.setattr(modul, "SYSTEMY", [])
    monkeypatch.setattr(zwiad_api, "zwiad", lambda _: None)
    return modul


def _kontekst(tmp_path, firma, tytul, *, stan=None, **oferta):
    narzedzia = Mock()
    narzedzia.zwiad_kanalu.return_value = {}
    narzedzia.zwiad_api.return_value = None
    return kroki_kanal.Kontekst(
        None, None, narzedzia, tmp_path, teczka.Pytania(tmp_path),
        {"tab": 625, "id": 101, "firma": firma, "tytul": tytul, "url": PORTAL_JJ, **oferta},
        stan=stan,
    )


def _jsonld(firma, tytul):
    return (
        '<script type="application/ld+json">'
        f'{{"@type":"JobPosting","title":"{tytul}","hiringOrganization":{{"name":"{firma}"}}}}'
        "</script>"
    )


def test_odpowiednik_14265_przyjmuje_formularz_lever_i_zapisuje_zmiane_w_historii(tmp_path, skrypt, monkeypatch):
    strona_firmy = f"https://careers.alfasystems.test/job/{UUID_A}/technical-consultant/"
    blogi = [f"https://alfasystems.test/blog/post-{i}" for i in range(1, 12)]
    strony = {
        PORTAL_JJ: _jsonld("Alfa Systems", "Technical Consultant"),
        strona_firmy: _jsonld("Alfa Systems", "Technical Consultant") + f'<main><a href="{LEVER_A}">Apply</a></main>',
        LEVER_A: "<h1>Alfa Systems - Technical Consultant</h1><form><input type='file'></form>",
        **{u: f"<h1>Aktualności {i}</h1>" for i, u in enumerate(blogi, 1)},
    }
    skrypt.pobierz = lambda url: (200, strony[url], url) if url in strony else (404, "", url)
    monkeypatch.setattr(zwiad_api, "zwiad", lambda url: {
        "system": "lever", "na_liscie": True, "tytul": "Technical Consultant",
        "firma": "", "tablica": "alfa", "lokalizacje": ["Poland"],
    } if url == LEVER_A else None)
    monkeypatch.setattr(kroki_formularz, "krok_formularz", lambda k: None)

    stan = st.Stan(tmp_path / "stan.db")
    k = _kontekst(tmp_path, "Alfa Systems", "Technical Consultant", stan=stan, kanal_url=PORTAL_JJ)
    k.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link

    kroki_kanal.krok_kanal(k)
    assert k.dane["kanal_url"] == PORTAL_JJ
    assert not roz.otwarte(tmp_path, "kanal")

    (tmp_path / "research-firmy.md").write_text(
        "\n".join(["Pracodawca: Alfa Systems", strona_firmy, LEVER_A, PORTAL_JJ, *blogi]),
        encoding="utf-8",
    )
    kanal_zrodla.ponow_po_researchu(k)

    assert k.dane["kanal_url"] == LEVER_A
    assert "brak_linku_wysylki" not in k.dane
    assert roz.otwarte(tmp_path, "kanal") == []

    zmiany = stan.decyzje_akcji("zmiana-kanalu")
    assert len(zmiany) == 1
    assert PORTAL_JJ in zmiany[0]["powod"]
    assert LEVER_A in zmiany[0]["powod"]
    assert "formularz" in zmiany[0]["powod"].lower()
    ik, tytul_hist, _ = oferta_historia._opis_zdarzenia(zmiany[0])
    assert ik == "info" and LEVER_A in tytul_hist


def test_odpowiednik_14431_bez_formularza_zostawia_zapisany_adres_bez_pytania(tmp_path, skrypt, monkeypatch):
    strona_firmy = "https://betagroup.test/pl-pl/careers/jobdetails?id=R12345"
    szum = [f"https://newsroom.betagroup.test/news/{i}" for i in range(1, 16)]
    strony = {
        PORTAL_RJ: _jsonld("Beta Group", "Technology Consultant"),
        strona_firmy: _jsonld("Beta Group", "Technology Consultant") + "<main><p>Opis oferty</p></main>",
        **{u: f"<h1>Raport kwartalny {i}</h1>" for i, u in enumerate(szum, 1)},
    }
    skrypt.pobierz = lambda url: (200, strony[url], url) if url in strony else (404, "", url)
    formularz_mock = Mock()
    monkeypatch.setattr(kroki_formularz, "krok_formularz", formularz_mock)

    k = _kontekst(tmp_path, "Beta Group", "Technology Consultant", url=PORTAL_RJ, kanal_url=PORTAL_RJ)
    k.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link

    kroki_kanal.krok_kanal(k)
    assert k.dane["kanal_url"] == PORTAL_RJ
    (tmp_path / "research-firmy.md").write_text("\n".join(["Pracodawca: Beta Group", strona_firmy, *szum]), encoding="utf-8")
    kanal_zrodla.ponow_po_researchu(k)

    assert k.dane["kanal_url"] == PORTAL_RJ
    assert roz.otwarte(tmp_path, "kanal") == []
    formularz_mock.assert_not_called()


def test_zapisany_adres_dobry_i_10_niepasujacych_linkow_zero_pytan(tmp_path, skrypt):
    szum = [f"https://gamma.test/blog/{i}" for i in range(1, 11)]
    strony = {
        PORTAL_JJ: _jsonld("Gamma Lab", "AI Specialist"),
        **{u: f"<h1>Artykuł {i}</h1>" for i, u in enumerate(szum, 1)},
    }
    skrypt.pobierz = lambda url: (200, strony[url], url)
    k = _kontekst(tmp_path, "Gamma Lab", "AI Specialist", kanal_url=PORTAL_JJ)
    k.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link
    (tmp_path / "research-firmy.md").write_text("\n".join(szum), encoding="utf-8")

    kroki_kanal.krok_kanal(k)
    assert k.dane["kanal_url"] == PORTAL_JJ
    assert roz.otwarte(tmp_path, "kanal") == []


def test_zapisany_adres_dobry_bez_pytania_gdy_research_wskazuje_innego_pracodawce(tmp_path, skrypt, monkeypatch):
    url_inny = f"https://jobs.lever.co/delta/{UUID_A}/apply"
    strony = {
        PORTAL_JJ: _jsonld("Gamma Lab", "AI Specialist"),
        url_inny: _jsonld("Delta Corp", "AI Specialist") + "<form><input type='file'></form>",
    }
    skrypt.pobierz = lambda url: (200, strony[url], url)
    monkeypatch.setattr(zwiad_api, "zwiad", lambda url: {
        "system": "lever", "na_liscie": True, "tytul": "AI Specialist", "firma": "Delta Corp", "tablica": "delta", "lokalizacje": [],
    } if url == url_inny else None)
    k = _kontekst(tmp_path, "Gamma Lab", "AI Specialist", kanal_url=PORTAL_JJ)
    k.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link
    (tmp_path / "research-firmy.md").write_text(f"Pracodawca: Delta Corp\n{url_inny}\n", encoding="utf-8")

    kroki_kanal.krok_kanal(k)
    assert k.dane["kanal_url"] == PORTAL_JJ
    assert roz.otwarte(tmp_path, "kanal") == []


def test_inny_pracodawca_bez_zapisanego_adresu_daje_pytanie_z_1_adresem_i_czystymi_etykietami(tmp_path, skrypt, monkeypatch):
    url_inny = f"https://jobs.lever.co/delta/{UUID_A}/apply"
    skrypt.pobierz = lambda u: (200, "<h1>Delta - AI Associate</h1><form><input type='file'></form>", u)
    monkeypatch.setattr(zwiad_api, "zwiad", lambda _: {
        "system": "lever", "na_liscie": True, "tytul": "AI Associate", "firma": "", "tablica": "delta", "lokalizacje": [],
    })
    k = _kontekst(tmp_path, "Agencja Posrednik", "AI Associate", kanal_url="")
    k.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link
    (tmp_path / "research-firmy.md").write_text(f"Pracodawca: Delta\n{url_inny}\n", encoding="utf-8")

    kroki_kanal.krok_kanal(k)
    [decyzja] = roz.otwarte(tmp_path, "kanal")
    assert len(decyzja["kandydaci"]) == 1
    kand = decyzja["kandydaci"][0]
    assert kand["url"] == url_inny
    assert kand["nazwa"] == "Formularz pracodawcy"
    assert kand["domena"] == "jobs.lever.co"
    assert kand["pasuje"] is True
    assert "http" not in kand["opis"]
    opcja = next(o for o in decyzja["odpowiedzi"] if o["dzialanie"] == "ta_sama_oferta")
    assert opcja["etykieta"] == "Formularz pracodawcy (jobs.lever.co)"
    assert "http" not in opcja["etykieta"] and "http" not in opcja["skutek"]
    assert "Research wskazuje" not in opcja["skutek"]


def test_dwa_formularze_tej_samej_roli_daja_pytanie_z_2_adresami(tmp_path, skrypt, monkeypatch):
    strony = {
        LEVER_A: _jsonld("Alfa Systems", "AI Associate") + "<form><input type='file'></form>",
        GREENHOUSE_A: _jsonld("Alfa Systems", "AI Associate") + "<form><input type='file'></form>",
    }
    skrypt.pobierz = lambda url: (200, strony[url], url)
    monkeypatch.setattr(zwiad_api, "zwiad", lambda url: {
        "system": "lever" if "lever" in url else "greenhouse",
        "na_liscie": True, "tytul": "AI Associate", "firma": "Alfa Systems", "tablica": "alfa", "lokalizacje": [],
    })
    k = _kontekst(tmp_path, "Alfa Systems", "AI Associate", kanal_url="")
    k.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link
    (tmp_path / "research-firmy.md").write_text(f"{LEVER_A}\n{GREENHOUSE_A}\n", encoding="utf-8")

    kroki_kanal.krok_kanal(k)
    [decyzja] = roz.otwarte(tmp_path, "kanal")
    assert {c["url"] for c in decyzja["kandydaci"]} == {LEVER_A, GREENHOUSE_A}
    assert all(c["nazwa"] == "Formularz pracodawcy" and c["pasuje"] for c in decyzja["kandydaci"])
    for o in decyzja["odpowiedzi"]:
        assert "http" not in o["etykieta"] and "http" not in o["skutek"]


def test_piec_pasujacych_skrocone_do_najwyzej_3_najlepszy_pierwszy():
    proby = [
        {"adres": f"https://portal{i}.test/jobs/role", "tytul": "AI Associate", "firma": "", "rola_zgodna": True, "wymaga_potwierdzenia": True}
        for i in range(1, 5)
    ] + [
        {"adres": LEVER_A, "tytul": "AI Associate", "firma": "Inna Firma", "rola_zgodna": True, "wymaga_potwierdzenia": True, "ma_formularz": True},
    ]
    wynik = wybor_kanalu.wybierz_kanal(proby, firma="Alfa Systems", tytul="AI Associate")
    assert wynik["kanal_url"] is None
    assert len(wynik["kandydaci"]) == 3
    assert wynik["kandydaci"][0]["url"] == LEVER_A
    assert wynik["kandydaci"][0]["nazwa"] == "Formularz pracodawcy"
    assert all(c["pasuje"] is True for c in wynik["kandydaci"])


def test_zaden_nie_pasuje_pytanie_bez_listy_i_powod_jednym_zdaniem(tmp_path, skrypt):
    u1, u2 = "https://alfa.test/blog", "https://alfa.test/o-nas"
    skrypt.pobierz = lambda url: (200, "<h1>O nas</h1>", url)
    k = _kontekst(tmp_path, "Alfa Systems", "AI Associate", kanal_url=u1)
    k.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link
    (tmp_path / "research-firmy.md").write_text(f"{u2}\n", encoding="utf-8")

    kroki_kanal.krok_kanal(k)
    [decyzja] = roz.otwarte(tmp_path, "kanal")
    assert not decyzja.get("kandydaci")
    assert [o["dzialanie"] for o in decyzja["odpowiedzi"]] == ["wlasny_link", "odrzuc"]
    assert decyzja["pole_wlasne"] is True
    assert "http" not in decyzja["sporna_rzecz"]
    assert decyzja["sporna_rzecz"].endswith(".")


def test_podobna_nazwa_firmy_bez_odsylacza_ze_strony_pracodawcy_formularz_nieprzyjęty(tmp_path, skrypt, monkeypatch):
    strony = {
        LEVER_A: "<h1>Alfa Systems - Technical Consultant</h1><form><input type='file'></form>",
        "https://careers.alfasystems.test/job/other": _jsonld("Alfa Systems", "Technical Consultant") + "<main><p>Brak odsyłacza</p></main>",
    }
    skrypt.pobierz = lambda url: (200, strony[url], url)
    monkeypatch.setattr(zwiad_api, "zwiad", lambda url: {
        "system": "lever", "na_liscie": True, "tytul": "Technical Consultant",
        "firma": "", "tablica": "alfa", "lokalizacje": [],
    } if url == LEVER_A else None)

    # Przypadek 1: sam formularz z podobną nazwą tablicy ("alfa" != "Alfa Systems"), bez strony pracodawcy.
    k1 = _kontekst(tmp_path / "bez-strony", "Alfa Systems", "Technical Consultant", kanal_url="")
    (tmp_path / "bez-strony").mkdir()
    k1.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link
    (tmp_path / "bez-strony" / "research-firmy.md").write_text(f"{LEVER_A}\n", encoding="utf-8")
    kroki_kanal.krok_kanal(k1)
    assert k1.dane.get("brak_linku_wysylki")
    [decyzja] = roz.otwarte(tmp_path / "bez-strony", "kanal")
    assert decyzja["kandydaci"][0]["url"] == LEVER_A

    # Przypadek 2: jest strona pracodawcy, ale NIE linkuje do formularza Lever -> przyjęta strona (pkt 3), NIE formularz!
    k2 = _kontekst(tmp_path / "bez-linku", "Alfa Systems", "Technical Consultant", kanal_url="")
    (tmp_path / "bez-linku").mkdir()
    k2.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link
    (tmp_path / "bez-linku" / "research-firmy.md").write_text(
        f"https://careers.alfasystems.test/job/other\n{LEVER_A}\n", encoding="utf-8",
    )
    kroki_kanal.krok_kanal(k2)
    assert k2.dane["kanal_url"] == "https://careers.alfasystems.test/job/other"


def test_wybor_wlasny_wlasciciela_ma_pierwszenstwo_przed_formularzem(tmp_path, skrypt):
    strony = {
        PORTAL_JJ: _jsonld("Alfa Systems", "AI Associate"),
        LEVER_A: _jsonld("Alfa Systems", "AI Associate") + "<form><input type='file'></form>",
    }
    skrypt.pobierz = lambda url: (200, strony[url], url)
    k = _kontekst(tmp_path, "Alfa Systems", "AI Associate", kanal_url=PORTAL_JJ)
    k.dane["wlasny_kanal_url"] = PORTAL_JJ
    k.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link
    (tmp_path / "research-firmy.md").write_text(f"{LEVER_A}\n", encoding="utf-8")

    kroki_kanal.krok_kanal(k)
    assert k.dane["kanal_url"] == PORTAL_JJ
    assert roz.otwarte(tmp_path, "kanal") == []


@pytest.mark.parametrize("zrodlo_wyboru", ["wlasny_kanal_url", "ta_sama_oferta"])
@pytest.mark.parametrize("przypadek", [
    "a_inny_tytul_zapisany_dobry",
    "b_inny_tytul_formularz_researchu",
    "c_404_zapisany_dobry",
    "d_bez_tytulu_zapisany_dobry",
    "e_inny_adres_pasujacy_bez_zapisanego",
    "f_brak_innych_kandydatow",
])
def test_wybor_wlasciciela_niepotwierdzony_nie_podstawia_innego_adresu(
    tmp_path, skrypt, monkeypatch, zrodlo_wyboru, przypadek
):
    wybrany = "https://wlasny-wybor.test/apply/job-99"
    inny_lever = f"https://jobs.lever.co/delta/{UUID_A}/apply"
    strony = {
        PORTAL_JJ: (200, _jsonld("Alfa Systems", "AI Associate")),
        LEVER_A: (200, _jsonld("Alfa Systems", "AI Associate") + "<form><input type='file'></form>"),
        inny_lever: (200, "<h1>Delta Corp - AI Associate</h1><form><input type='file'></form>"),
    }
    if przypadek in ("a_inny_tytul_zapisany_dobry", "b_inny_tytul_formularz_researchu", "f_brak_innych_kandydatow"):
        strony[wybrany] = (200, _jsonld("Alfa Systems", "Sales Director"))
    elif przypadek == "c_404_zapisany_dobry":
        strony[wybrany] = (404, "")
    else:
        strony[wybrany] = (200, "<div>Formularz aplikacji</div>")

    skrypt.pobierz = lambda url: (*strony.get(url, (404, "")), url)
    monkeypatch.setattr(zwiad_api, "zwiad", lambda url: {
        "system": "lever", "na_liscie": True, "tytul": "AI Associate",
        "firma": "Alfa Systems" if url == LEVER_A else "Delta Corp",
        "tablica": "alfa" if url == LEVER_A else "delta", "lokalizacje": [],
    } if url in (LEVER_A, inny_lever) else None)

    zapisany = PORTAL_JJ if przypadek in (
        "a_inny_tytul_zapisany_dobry", "c_404_zapisany_dobry", "d_bez_tytulu_zapisany_dobry"
    ) else ""
    stan = st.Stan(tmp_path / "stan.db")
    k = _kontekst(tmp_path, "Alfa Systems", "AI Associate", stan=stan, kanal_url=zapisany)
    k.narzedzia.sprawdz_link_kanalu.side_effect = skrypt.sprawdz_link
    if zrodlo_wyboru == "wlasny_kanal_url":
        k.dane["wlasny_kanal_url"] = wybrany
    else:
        stan.dziennik(
            roz.AKCJA_DZIENNIKA, 625, 101, "", "",
            json.dumps({"dzialanie": "ta_sama_oferta", "url": wybrany}), "test",
        )
    if przypadek == "b_inny_tytul_formularz_researchu":
        (tmp_path / "research-firmy.md").write_text(f"Pracodawca: Alfa Systems\n{LEVER_A}\n", encoding="utf-8")
    elif przypadek == "e_inny_adres_pasujacy_bez_zapisanego":
        (tmp_path / "research-firmy.md").write_text(f"Pracodawca: Delta Corp\n{inny_lever}\n", encoding="utf-8")

    kroki_kanal.krok_kanal(k)

    assert k.dane.get("brak_linku_wysylki"), f"automat podstawił adres po cichu: {k.dane.get('kanal_url')}"
    [decyzja] = roz.otwarte(tmp_path, "kanal")
    assert decyzja.get("wartosc_wlasne") == wybrany
    assert "wlasny-wybor.test" in decyzja["sporna_rzecz"]
    assert "http" not in decyzja["sporna_rzecz"]
    assert decyzja["sporna_rzecz"].endswith(".")
    kandydaci = decyzja.get("kandydaci") or []
    assert all(c["pasuje"] is True and c["url"] != wybrany for c in kandydaci)
    if przypadek == "f_brak_innych_kandydatow":
        assert not kandydaci
        assert [o["dzialanie"] for o in decyzja["odpowiedzi"]] == ["wlasny_link", "odrzuc"]
    else:
        oczekiwany = (
            LEVER_A if przypadek == "b_inny_tytul_formularz_researchu"
            else inny_lever if przypadek == "e_inny_adres_pasujacy_bez_zapisanego"
            else PORTAL_JJ
        )
        assert [c["url"] for c in kandydaci] == [oczekiwany]
    for o in decyzja["odpowiedzi"]:
        assert "http" not in o["etykieta"] and "http" not in o["skutek"]
    stan.zamknij()


@pytest.mark.parametrize("zrodlo_wyboru", ["wlasny_kanal_url", "ta_sama_oferta"])
def test_przelicz_nie_zamyka_pytania_gdy_wybor_wlasciciela_niepotwierdzony(tmp_path, zrodlo_wyboru):
    stan = st.Stan(tmp_path / "stan.db")
    wyniki = tmp_path / "wyniki"
    wybrany = "https://wlasny-wybor.test/apply/job-77"
    o = pomoc.oferta(id=109, firma="Alfa Systems", tytul="AI Associate", url=PORTAL_JJ, kanal_url=PORTAL_JJ)
    kat = teczka.zaloz(wyniki, o, "b9", pomoc.DZIS)
    teczka.zapisz(kat, "_surowe/wiersz-baserow.json", o)
    teczka.zapisz(kat, "_surowe/zwiad-kanalu.json", {
        "proby": [
            {"adres": PORTAL_JJ, "kanal_url": PORTAL_JJ, "firma": "Alfa Systems", "tytul": "AI Associate",
             "pewnosc_dopasowania": 1.0, "zyje": True},
            {"adres": wybrany, "kanal_url": None, "firma": "Alfa Systems", "tytul": "Sales Director",
             "powod": "Na stronie: „Sales Director”, w ofercie: „AI Associate”.", "rola_zgodna": False},
        ],
    })
    pyt = rk.rozstrzygniecie_kanalu(
        SimpleNamespace(oferta=o), "kanał", "powód",
        {"kandydaci": [
            {"url": PORTAL_JJ, "zrodlo": ["zapisany kanał"], "pasuje": True, "powod": "ok"},
            {"url": wybrany, "zrodlo": ["wybrany adres"], "pasuje": False, "powod": "zły"},
        ]},
        PORTAL_JJ,
    )
    roz.zapisz(kat, [pyt])
    stan.przejdz(o["tab"], o["id"], st.DECYZJA, "automat", "czeka na decyzję", o)
    if zrodlo_wyboru == "wlasny_kanal_url":
        stan.dziennik("kanal-url", o["tab"], o["id"], st.DECYZJA, st.DECYZJA, wybrany, "wlasciciel")
    else:
        stan.dziennik(
            roz.AKCJA_DZIENNIKA, o["tab"], o["id"], st.DECYZJA, st.DECYZJA,
            json.dumps({"dzialanie": "ta_sama_oferta", "url": wybrany}), "wlasciciel",
        )

    raport = przelicz.przelicz(stan, wyniki, zapisz=True)
    assert len(raport) == 1
    assert raport[0]["zamkniete"] is False
    assert stan.stan_wiersza(o["tab"], o["id"]) == st.DECYZJA
    [otw] = roz.otwarte(kat, "kanal")
    assert otw.get("wartosc_wlasne") == wybrany
    assert "wlasny-wybor.test" in otw["sporna_rzecz"]
    assert [c["url"] for c in otw["kandydaci"]] == [PORTAL_JJ]
    assert all(c["pasuje"] is True for c in otw["kandydaci"])
    stan.zamknij()


def test_przelicz_pytania_kanalu_na_sucho_i_z_zapisem(tmp_path):
    stan = st.Stan(tmp_path / "stan.db")
    wyniki = tmp_path / "wyniki"

    # 1. Oferta tylko z pytaniem kanału (odpowiednik 14265) -> zamknięte, wraca do WYBRANA.
    o1 = pomoc.oferta(id=101, firma="Alfa Systems", tytul="Technical Consultant", url=PORTAL_JJ, kanal_url=PORTAL_JJ)
    kat1 = teczka.zaloz(wyniki, o1, "b1", pomoc.DZIS)
    teczka.zapisz(kat1, "_surowe/wiersz-baserow.json", o1)
    teczka.zapisz(kat1, "formularz.json", {"system": "brak formularza", "adres": PORTAL_JJ, "brak_linku_wysylki": {"powod": "brak"}})
    teczka.zapisz(kat1, "_automat.json", {
        **teczka.czytaj_znacznik(kat1),
        "dane_biegu": {"kanal_url": PORTAL_JJ, "brak_linku_wysylki": {"powod": "brak"}},
        "pytania_lista": [
            {"krok": "0.5 kanał", "pytanie": "Brak linku do wysyłki (kanał); wysyłka czeka na link.", "zrodlo": PORTAL_JJ, "rodzaj": "flaga"},
            {"krok": "0.5 kraj", "pytanie": "Inna uwaga.", "zrodlo": "", "rodzaj": "flaga"},
        ],
    })
    teczka.zapisz(kat1, "_surowe/zwiad-kanalu.json", {
        "proby": [
            {"adres": PORTAL_JJ, "kanal_url": PORTAL_JJ, "firma": "Alfa Systems", "tytul": "Technical Consultant", "pewnosc_dopasowania": 1.0, "zyje": True},
            {"adres": f"https://careers.alfasystems.test/job/{UUID_A}/tech/", "kanal_url": None, "firma": "Alfa Systems", "tytul": "Technical Consultant", "pewnosc_dopasowania": 1.0, "zyje": True},
            {"adres": LEVER_A, "kanal_url": None, "firma": "alfa", "tytul": "Alfa Systems - Technical Consultant",
             "zwiad_api": {"system": "lever", "na_liscie": True, "tytul": "Technical Consultant", "tablica": "alfa"},
             "wymaga_potwierdzenia": True, "sprzeczny_formularz": True},
            {"adres": "https://alfasystems.test/blog", "kanal_url": None, "firma": "", "tytul": "Blog"},
        ],
    })
    pyt1 = rk.rozstrzygniecie_kanalu(
        SimpleNamespace(oferta=o1), "kanał: zwiad znalazł niepewny adres", "powód",
        {"kandydaci": [
            {"url": PORTAL_JJ, "zrodlo": ["zapisany kanał"], "pasuje": True, "powod": "ok"},
            {"url": LEVER_A, "zrodlo": ["research"], "pasuje": True, "powod": "ok"},
            {"url": "https://alfasystems.test/blog", "zrodlo": ["research"], "pasuje": False, "powod": "zły"},
        ]},
        LEVER_A,
    )
    roz.zapisz(kat1, [pyt1])
    stan.przejdz(o1["tab"], o1["id"], st.DECYZJA, "automat", "czeka na decyzję", o1)

    # 2. Oferta z pytaniem kanału + innym otwartym pytaniem weryfikacji (zapisany dobry) -> zamknięte kanal, zostaje DECYZJA.
    o2 = pomoc.oferta(id=102, firma="Beta Group", tytul="Technology Consultant", url=PORTAL_RJ, kanal_url=PORTAL_RJ)
    kat2 = teczka.zaloz(wyniki, o2, "b2", pomoc.DZIS)
    teczka.zapisz(kat2, "_surowe/wiersz-baserow.json", o2)
    teczka.zapisz(kat2, "_surowe/zwiad-kanalu.json", {
        "proby": [
            {"adres": PORTAL_RJ, "kanal_url": PORTAL_RJ, "firma": "Beta Group", "tytul": "Technology Consultant", "pewnosc_dopasowania": 1.0, "zyje": True},
            {"adres": "https://betagroup.test/news", "kanal_url": None, "firma": "", "tytul": "News"},
        ],
    })
    pyt2_k = rk.rozstrzygniecie_kanalu(SimpleNamespace(oferta=o2), "kanał", "powód", {"kandydaci": [
        {"url": PORTAL_RJ, "zrodlo": ["zapisany kanał"], "pasuje": True, "powod": "ok"},
        {"url": "https://betagroup.test/news", "zrodlo": ["research"], "pasuje": False, "powod": "zły"},
    ]}, PORTAL_RJ)
    pyt2_w = roz.utworz(
        id="weryfikacja-1", krok="weryfikacja", dokument="CV", sporna_rzecz="Sporne zdanie.",
        z_czym_sie_kloci={}, odpowiedzi=roz.odpowiedzi_dla_faktu(),
    )
    roz.zapisz(kat2, [pyt2_k, pyt2_w])
    stan.przejdz(o2["tab"], o2["id"], st.DECYZJA, "automat", "czeka na decyzję", o2)

    # 3. Oferta z 5 pasującymi (inny pracodawca) i 3 niepasującymi -> skrócone do 3, zero pasuje: False.
    o3 = pomoc.oferta(id=103, firma="Posrednik", tytul="AI Associate", url=PORTAL_JJ, kanal_url="")
    kat3 = teczka.zaloz(wyniki, o3, "b3", pomoc.DZIS)
    teczka.zapisz(kat3, "_surowe/wiersz-baserow.json", o3)
    proby3 = [
        {"adres": f"https://firma{i}.test/jobs/ai-associate", "tytul": "AI Associate", "firma": f"Inna {i}", "wymaga_potwierdzenia": True}
        for i in range(1, 6)
    ] + [
        {"adres": f"https://blog{i}.test/post", "tytul": "Post", "firma": ""}
        for i in range(1, 4)
    ]
    teczka.zapisz(kat3, "_surowe/zwiad-kanalu.json", {"proby": proby3})
    pyt3 = rk.rozstrzygniecie_kanalu(
        SimpleNamespace(oferta=o3), "kanał", "powód",
        {"kandydaci": [{"url": p["adres"], "zrodlo": ["research"], "pasuje": p["tytul"] == "AI Associate", "powod": "p"} for p in proby3]},
        proby3[0]["adres"],
    )
    roz.zapisz(kat3, [pyt3])
    stan.przejdz(o3["tab"], o3["id"], st.DECYZJA, "automat", "czeka na decyzję", o3)

    # Domyślnie bez zapisu: nic nie zmienia.
    sucho = przelicz.przelicz(stan, wyniki, zapisz=False)
    assert len(sucho) == 3
    tabela = przelicz.formatuj_tabele(sucho)
    assert "625/101" in tabela and "jobs.lever.co" in tabela
    assert "Alfa Systems" not in tabela and "Beta Group" not in tabela
    assert stan.stan_wiersza(625, 101) == st.DECYZJA
    assert len(roz.otwarte(kat1, "kanal")) == 1

    # Z --zapisz:
    zapisane = przelicz.przelicz(stan, wyniki, zapisz=True)
    assert len(zapisane) == 3
    assert roz.otwarte(kat1, "kanal") == []
    assert stan.stan_wiersza(625, 101) == st.WYBRANA
    zam1 = roz.wczytaj(kat1)[0]
    assert zam1["odpowiedz"] == "ta_sama_oferta"
    assert zam1["kto"] == "automat"
    assert zam1["wybrany_kanal_url"] == LEVER_A
    form1 = json.loads((kat1 / "formularz.json").read_text(encoding="utf-8"))
    assert form1["system"] == "lever" and form1["adres"] == LEVER_A and "brak_linku_wysylki" not in form1
    znak1 = teczka.czytaj_znacznik(kat1)
    assert [p["pytanie"] for p in znak1["pytania_lista"]] == ["Inna uwaga."]

    assert roz.otwarte(kat2, "kanal") == []
    assert len(roz.otwarte(kat2, wstrzymuje=True)) == 1
    assert stan.stan_wiersza(625, 102) == st.DECYZJA

    [otw3] = roz.otwarte(kat3, "kanal")
    assert len(otw3["kandydaci"]) == 3
    assert all(c["pasuje"] is True for c in otw3["kandydaci"])
    for o in otw3["odpowiedzi"]:
        assert "http" not in o["etykieta"] and "http" not in o["skutek"]
    stan.zamknij()
