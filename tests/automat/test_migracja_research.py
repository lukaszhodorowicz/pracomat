import datetime
import sqlite3
from contextlib import closing
from types import SimpleNamespace
from unittest import mock

import pytest

import atrapa_bramy as ab
from automat import migracja_research, potok_wznowienie, strona_dziennik, teczka
from automat import stan as st


@pytest.mark.parametrize("stara_migracja_wykonana", [False, True])
def test_otwarcie_starej_bazy_przywraca_tylko_oferty_z_wycofana_blokada(tmp_path, stara_migracja_wykonana):
    sciezka = tmp_path / "stan.db"
    powod = "research: konkurent w edukacji AI: we sell AI courses — https://a"
    powod_625_6297 = (
        'research: agent nie zapisał research-firmy.md: e zweryfikowano niezależnie.\n'
        '\n'
        '{"blokada":{"rodzaj":"konkurent w edukacji AI","cytat":"Through its AI Agency Incubator, AI Accelerator, and AI Agency Launchpad, it provides systems, training, and support to entrepreneurs building AI businesses.","url":"https://www.linkedin.com/jobs/view/4439640117"}}'
    )
    inna_blokada = "research: zakaz AI: konkurent w edukacji AI"
    with closing(sqlite3.connect(sciezka)) as db, db:
        db.executescript(st.SCHEMAT)
        if stara_migracja_wykonana:
            db.execute("INSERT INTO migracje (nazwa) VALUES (?)", ("cv-match-65",))
        db.executemany(
            "INSERT INTO aplikacje (tab, wiersz, stan, zrodlo, powod, firma, utworzono, zmieniono) "
            "VALUES (625, ?, ?, 'wlasciciel', ?, 'Alfa', '2026-12-04', '2026-12-04')",
            [
                (6297, st.ZATRZYMANA, powod_625_6297),
                (6298, st.ZATRZYMANA, inna_blokada),
                (6299, st.ODRZUCONA, powod_625_6297),
                (6300, st.ZATRZYMANA, powod),
                (6301, st.ZATRZYMANA, powod_625_6297.replace(
                    '"rodzaj":"konkurent w edukacji AI"', '"rodzaj":"zakaz AI"'
                ).replace('Through its', 'konkurent w edukacji AI. Through its')),
            ],
        )

    stan = st.Stan(sciezka, tylko_odczyt=True)
    assert stan.stan_wiersza(625, 6297) == st.ZATRZYMANA
    stan.zamknij()

    stan = st.Stan(sciezka)
    assert {(a["tab"], a["wiersz"]) for a in stan.aplikacje(st.CV_W_TOKU)} == {(625, 6297), (625, 6300)}
    a = stan.aplikacja(625, 6297)
    assert (a["zrodlo"], a["firma"]) == ("wlasciciel", "Alfa")
    wpis = stan.ostatnie_przejscie(625, 6297, st.CV_W_TOKU)
    assert wpis["z_stanu"] == st.ZATRZYMANA
    assert "blokad" in wpis["powod"]
    assert stan.aplikacja(625, 6298)["powod"] == inna_blokada
    assert stan.stan_wiersza(625, 6299) == st.ODRZUCONA
    assert stan.stan_wiersza(625, 6301) == st.ZATRZYMANA
    widok = SimpleNamespace(s=stan, okno="dzis", dzis=datetime.date.fromisoformat(wpis["czas"][:10]))
    html = strona_dziennik.zmiany_researchu(widok, strona_dziennik._czas_wysylki)
    assert 'href="oferta/625/6297"' in html
    assert "Wznowiono ofertę" in html
    stan.przejdz(625, 6297, st.ZATRZYMANA, "wlasciciel", powod)
    stan.zamknij()

    stan = st.Stan(sciezka)
    assert stan.stan_wiersza(625, 6297) == st.ZATRZYMANA
    assert len(stan.decyzje_akcji("przejscie")) == 3
    stan.zamknij()


def test_potok_podejmuje_przywrocona_oferte(tmp_path):
    p, stan, wyniki = ab.zbuduj(katalog=tmp_path)
    stan.przejdz(625, 7, st.ZWIAD, "automat")
    stan.przejdz(625, 7, st.CV_W_TOKU, "automat", migracja_research.POWOD)
    kat = teczka.zaloz(wyniki, {"tab": 625, "id": 7, "firma": "Alfa", "tytul": "Rola"}, st.teraz(), p.dzis)
    kroki = list(potok_wznowienie.KROKI_PRZED_CV)
    teczka.zapisz_stan_biegu(kat, kroki[:kroki.index("research")], "")

    assert p.sprzatnij() == []
    with mock.patch("automat.potok.bezpiecznik.sprawdz", return_value="serwer zajęty"):
        assert p.uruchom() == [(625, 7, "czeka")]
    assert p.sprzatnij() == []
    with mock.patch.object(p, "_krok") as krok:
        assert p.uruchom() == [(625, 7, st.CV_GOTOWE)]
    assert krok.call_args_list[0].args[2] == "cv"
