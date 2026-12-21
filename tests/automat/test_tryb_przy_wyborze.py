"""Regresje grudniowych zatrzymań 625/13016, 12396, 12491 i 12952 na krótkich wzorcach ogłoszeń."""

from unittest import mock

import pytest

import pomoc
from test_api_agenta import BazaTestuHTTP

from automat import agent_tokeny, dubel, dzis_ekran, kroki_bramki, odlozone, rozstrzygniecia, stan, strona, teczka, uruchom, wybor, wybor_trybu
from odsiew import tryb_pracy


from automat.strona_widok import Widok


WZORCE = {
    13016: ("DO_POTWIERDZENIA_TRYB", "Gdańsk, Poland", "Wdrażanie automatyzacji w n8n lub Make."),
    12396: ("SZKOLENIE_AI", "Gdańsk, Poland", "Location: Remote from Poland (JDG required) or Romania (LTD company required)."),
    12491: ("KANDYDAT", "Poland (remote)", "Aplikuj, jeśli posiadasz: Min. 4-5 lat doświadczenia na podobnym stanowisku."),
    12952: ("SZKOLENIE_AI", "United States, Canada, United Kingdom, Germany, France", "Design and record online courses on Artificial Intelligence. Benefits: Work entirely remotely"),
}


def oferta(wiersz):
    triaz, lokalizacja, fragment = WZORCE[wiersz]
    wynik = {'werdykt': 'niepewne', 'agent': True, 'cytat': ''}
    if wiersz == 12952:
        wynik = tryb_pracy.ocen({'opis': fragment}, {})
    return pomoc.oferta(
        id=wiersz, triaz=triaz, lokalizacja=lokalizacja,
        ocena_trybu=tryb_pracy.zapisz(wynik),
        opis=fragment + " " + "Pozostałe obowiązki obejmują przygotowanie materiałów i współpracę z zespołem. " * 2,
        powod_odsiewu="CYTAT: ogłoszenie milczy o trybie" if wiersz == 13016 else "",
        posted="", pobrano=pomoc.DZIS.isoformat(),
    )


def sprawdz_krok(kon, o, kat):
    narzedzia = kroki_bramki.Narzedzia(pomoc.KORZEN)
    k = kroki_bramki.Kontekst(kon, None, narzedzia, kat, teczka.Pytania(kat), o, dane={"opis": o["opis"]})
    kroki_bramki.krok_tryb(k)
    assert not rozstrzygniecia.otwarte(kat, wstrzymuje=True)


class TestWyborTrybuHTTP(BazaTestuHTTP):
    def przygotuj(self, wiersz):
        o = oferta(wiersz)
        self.magazyn.wiersz = mock.Mock(return_value=o)
        self.stan.zapisz_bieg(wybor.wybierz([o], [], [], self.kon, dzis=pomoc.DZIS))
        return o

    def klik(self, wiersz, akcja, **pola):
        return self.html_req(
            "POST", "klik",
            {"znacznik": strona.znacznik(self.kon["strona.token"]), "tab": 625, "wiersz": wiersz, "akcja": akcja, **pola},
            {"X-Fragment": "1", "X-Adres": "oferty"},
        )

    def sprawdz_panel(self, wiersz, odpowiedz="zdalna"):
        o = self.przygotuj(wiersz)
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            kod, html, naglowki = self.klik(wiersz, "napisz")
            assert kod == 200
            assert naglowki.get("X-Adres-Nowy") == f"oferta/625/{wiersz}"
            assert "Pasuje — pisz CV" in html
            assert self.stan.stan_wiersza(625, wiersz) == stan.DECYZJA
            start.assert_not_called()
            kat = teczka.znajdz(self.wyniki, 625, wiersz)
            r, = rozstrzygniecia.otwarte(kat, wstrzymuje=True)

            def uruchom_po_zapisie(*args):
                assert rozstrzygniecia.wczytaj(kat)[0]["odpowiedz"] == odpowiedz
                sprawdz_krok(self.kon, o, kat)

            start.side_effect = uruchom_po_zapisie
            assert self.klik(wiersz, "rozstrzygnij", **{f"odp_{r['id']}": odpowiedz})[0] == 200
            start.assert_called_once()
            assert self.stan.stan_wiersza(625, wiersz) == stan.WYBRANA
        return o

    def test_13016_panel_i_nowy_bieg(self):
        o = self.sprawdz_panel(13016)
        for bieg in ("pierwszy", "ponowny"):
            kat = teczka.zaloz(self.wyniki, o, bieg, pomoc.DZIS)
            sprawdz_krok(self.kon, o, kat)
            assert [r["odpowiedz"] for r in rozstrzygniecia.wczytaj(kat)] == ["zdalna"]

    def test_12396_szkolenia_zdalne_i_osobiste(self):
        self.sprawdz_panel(12396)

    def test_12491_zdalnie_tylko_w_lokalizacji(self):
        self.sprawdz_panel(12491)

    def test_12952_entirely_remotely_nie_pyta(self):
        self.przygotuj(12952)
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            assert self.klik(12952, "napisz")[0] == 200
            assert self.stan.stan_wiersza(625, 12952) == stan.WYBRANA
            start.assert_called_once()

    def test_ponowna_ocena_12952_zamyka_stare_pytanie_bez_odpowiedzi(self):
        o = self.przygotuj(12952)
        self.magazyn.wiersz.return_value = {**o, 'ocena_trybu': {'werdykt': 'niepewne', 'agent': True}}
        with mock.patch('automat.potok_w_tle.uruchom') as start:
            assert self.klik(12952, 'napisz')[0] == 200
            assert self.stan.stan_wiersza(625, 12952) == stan.DECYZJA
            kat = teczka.znajdz(self.wyniki, 625, 12952)
            assert len(rozstrzygniecia.otwarte(kat, 'tryb')) == 1
            self.magazyn.wiersz.return_value = o
            assert self.klik(12952, 'napisz')[0] == 200
            assert not rozstrzygniecia.otwarte(kat, 'tryb')
            start.assert_called_once()

    def test_odrzucenie_i_cofniecie_decyzji_o_trybie(self):
        self.przygotuj(13016)
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            assert self.klik(13016, "napisz")[0] == 200
            kat = teczka.znajdz(self.wyniki, 625, 13016)
            r, = rozstrzygniecia.otwarte(kat, wstrzymuje=True)
            assert self.klik(13016, "napisz")[0] == 200
            assert rozstrzygniecia.otwarte(kat, wstrzymuje=True) == [r]
            assert self.klik(13016, "rozstrzygnij", **{f"odp_{r['id']}": "nie_zdalna"})[0] == 200
            assert self.stan.stan_wiersza(625, 13016) == stan.ODRZUCONA
            assert rozstrzygniecia.wczytaj(kat)[0]["odpowiedz"] == "nie_zdalna"
            assert self.klik(13016, "cofnij_odrzucenie")[0] == 200
            assert self.stan.stan_wiersza(625, 13016) == stan.DECYZJA
            assert rozstrzygniecia.otwarte(kat, wstrzymuje=True)[0]["id"] == r["id"]
            start.assert_not_called()

    def test_napisz_z_czeka_najpierw_pyta_o_tryb(self):
        o = self.przygotuj(13016)
        for etap in (stan.WYBRANA, stan.CV_W_TOKU, stan.CZEKA):
            self.stan.przejdz(625, 13016, etap, "automat", oferta=o)
        self.stan.zapisz_bieg(wybor.wybierz([], [], [], self.kon, dzis=pomoc.DZIS))
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            kod, html, _ = self.klik(13016, "napisz")
            assert kod == 200
            assert "Pasuje — pisz CV" in html
            start.assert_not_called()
            kat = teczka.znajdz(self.wyniki, 625, 13016)
            r, = rozstrzygniecia.otwarte(kat, wstrzymuje=True)
            start.side_effect = lambda *args: sprawdz_krok(self.kon, o, kat)
            assert self.klik(13016, "rozstrzygnij", **{f"odp_{r['id']}": "zdalna"})[0] == 200
            start.assert_called_once()

    def test_pisz_po_odrzuceniu_trybu_czeka_na_nowa_odpowiedz(self):
        o = self.przygotuj(13016)
        kat = teczka.zaloz(self.wyniki, o, "starszy-bieg", pomoc.DZIS)
        assert wybor_trybu.zatrzymaj(self.kon, self.magazyn, self.stan, self.wyniki, o, 'automat') == wybor_trybu.PYTANIE
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            r, = rozstrzygniecia.otwarte(kat, wstrzymuje=True)
            assert self.klik(13016, "rozstrzygnij", **{f"odp_{r['id']}": "nie_zdalna"})[0] == 200
            assert self.stan.stan_wiersza(625, 13016) == stan.ODRZUCONA

            kod, html, naglowki = self.klik(13016, "pisz_po_odrzuceniu")
            assert kod == 200
            assert self.stan.stan_wiersza(625, 13016) == stan.DECYZJA
            assert naglowki.get("X-Adres-Nowy") == "oferta/625/13016"
            assert "Pasuje — pisz CV" in html
            start.assert_not_called()
            ponowione, = rozstrzygniecia.otwarte(kat, wstrzymuje=True)
            assert ponowione["id"] == r["id"]
            start.side_effect = lambda *args: sprawdz_krok(self.kon, o, kat)
            assert self.klik(13016, "rozstrzygnij", **{f"odp_{r['id']}": "zdalna"})[0] == 200
            start.assert_called_once()

    def przygotuj_stara_migawke(self):
        aktualna = self.przygotuj(13016)
        stara = {**aktualna, "triaz": "NIEOCENIONA", "powod_odsiewu": "", 'ocena_trybu': ''}
        self.stan.zapisz_bieg(wybor.wybierz([stara], [], [], self.kon, dzis=pomoc.DZIS))

    def test_panel_napisz_uzywa_triazu_po_ponownej_ocenie(self):
        self.przygotuj_stara_migawke()
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            kod, html, _ = self.klik(13016, "napisz")
            assert kod == 200
            assert "Pasuje — pisz CV" in html
            assert self.stan.stan_wiersza(625, 13016) == stan.DECYZJA
            start.assert_not_called()

    def test_api_napisz_uzywa_triazu_po_ponownej_ocenie(self):
        self.przygotuj_stara_migawke()
        _, token = agent_tokeny.utworz(self.stan, "agent-testowy", ["odczyt", "decyzje"])
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            kod, wynik = self.api("POST", "oferta/625/13016/napisz", token, {
                "uzasadnienie": "Oferta pasuje do profilu.",
            })
            assert (kod, wynik.get("stan")) == (200, stan.DECYZJA)
            r, = wynik["rozstrzygniecia"]
            assert r["krok"] == "tryb"
            start.assert_not_called()

    def odrzuc_po_probie(self, o):
        for etap in (stan.WYBRANA, stan.CV_W_TOKU, stan.CV_GOTOWE, stan.DO_WYSYLKI, stan.PROBA):
            self.stan.przejdz(625, 13016, etap, "automat", oferta=o)
        assert self.klik(13016, "odrzuc", seria="1")[0] == 200

    def test_pisz_po_odrzuceniu_z_proby_pyta_o_niejasny_tryb(self):
        self.odrzuc_po_probie(self.przygotuj(13016))
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            kod, html, _ = self.klik(13016, "pisz_po_odrzuceniu")
            assert kod == 200
            assert "Pasuje — pisz CV" in html
            assert self.stan.stan_wiersza(625, 13016) == stan.DECYZJA
            start.assert_not_called()
            kat = teczka.znajdz(self.wyniki, 625, 13016)
            r, = rozstrzygniecia.otwarte(kat, wstrzymuje=True)
            assert self.klik(13016, "rozstrzygnij", **{f"odp_{r['id']}": "zdalna"})[0] == 200
            start.assert_called_once()

    def test_pisz_po_odrzuceniu_z_proby_uruchamia_cv_przy_jasnym_trybie(self):
        o = oferta(13016)
        o.update(triaz="KANDYDAT", opis="This role is fully remote. " + o["opis"], powod_odsiewu="")
        o['ocena_trybu'] = tryb_pracy.zapisz(tryb_pracy.ocen(o, {}))
        self.magazyn.wiersz = mock.Mock(return_value=o)
        self.odrzuc_po_probie(o)
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            assert self.klik(13016, "pisz_po_odrzuceniu")[0] == 200
            assert self.stan.stan_wiersza(625, 13016) == stan.WYBRANA
            start.assert_called_once()

    def test_api_wznow_po_bledzie_wiersza_pyta_o_tryb(self):
        o = self.przygotuj(13016)
        self.stan.przejdz(625, 13016, stan.WYBRANA, "automat", oferta=o)
        self.stan.przejdz(625, 13016, stan.ZATRZYMANA, "automat", "błąd odczytu wiersza", o)
        kat = teczka.zaloz(self.wyniki, o, "starszy-bieg", pomoc.DZIS)
        teczka.zapisz_stan_biegu(kat, [], "wiersz")
        self.stan.zapisz_bieg(wybor.wybierz([], [], [], self.kon, dzis=pomoc.DZIS))
        _, token = agent_tokeny.utworz(self.stan, "agent-testowy", ["odczyt", "decyzje"])
        uzas = {"uzasadnienie": "Magazyn znów odpowiada."}
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            kod, wynik = self.api("POST", "oferta/625/13016/wznow", token, uzas)
            assert (kod, wynik.get("stan")) == (200, stan.DECYZJA)
            r, = wynik["rozstrzygniecia"]
            assert r["krok"] == "tryb"
            start.assert_not_called()

            def uruchom_po_zapisie(*args):
                assert teczka.czytaj_znacznik(kat)["wstrzymany_krok"] == "wiersz"
                sprawdz_krok(self.kon, o, kat)

            start.side_effect = uruchom_po_zapisie
            kod, wynik = self.api("POST", "oferta/625/13016/rozstrzygnij", token, {
                **uzas, "odpowiedzi": {r["id"]: "zdalna"},
            })
            assert (kod, wynik.get("stan")) == (200, stan.WYBRANA)
            start.assert_called_once()

    def test_odlozenie_blokuje_odpowiedz_uruchamiajaca_potok(self):
        o = self.przygotuj(13016)
        assert odlozone.Rejestr(self.stan).zmien(625, 13016, True, "strona", "odłożono", o)
        # Stan pozostawiony przez poprzednią wersję lub cykl ze starszą migawką.
        assert self.stan.mozna(625, 13016, stan.DECYZJA)
        self.stan.przejdz(625, 13016, stan.DECYZJA, "automat", oferta=o)
        kat = teczka.zaloz(self.wyniki, o, "bieg", pomoc.DZIS)
        assert wybor_trybu.zatrzymaj(self.kon, self.magazyn, self.stan, self.wyniki, o, 'automat') == wybor_trybu.PYTANIE
        r, = rozstrzygniecia.otwarte(kat, wstrzymuje=True)
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            assert self.klik(13016, "rozstrzygnij", **{f"odp_{r['id']}": "zdalna"})[0] == 409
            assert rozstrzygniecia.otwarte(kat, wstrzymuje=True) == [r]
            start.assert_not_called()
            assert self.klik(13016, odlozone.PRZYWROC)[0] == 200
            assert self.klik(13016, "rozstrzygnij", **{f"odp_{r['id']}": "zdalna"})[0] == 200
            start.assert_called_once()

    def test_blizniacze_pytania_nie_blokuja_pierwszego_cv(self):
        o = oferta(13016)
        blizniak = {**o, "id": 13017}
        wynik = wybor.wybierz([o, blizniak], [], [], self.kon, dzis=pomoc.DZIS)
        s = stan.Stan(self.kon["sciezki.stan_db"], 2, wyniki=self.wyniki)
        self.addCleanup(s.zamknij)
        uruchom.zapisz_wynik(s, wynik)
        assert dubel.rejestr_z_konfiguracji(self.stan, self.kon).szukaj(o) is None
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            for wiersz, kod in ((13016, 200), (13017, 409)):
                kat = teczka.znajdz(self.wyniki, 625, wiersz)
                r, = rozstrzygniecia.otwarte(kat, wstrzymuje=True)
                pola = {f"odp_{r['id']}": "zdalna", "odp_nieistniejace": "nie_zdalna"}
                assert self.klik(wiersz, "rozstrzygnij", **pola)[0] == kod
                if kod == 409:
                    assert rozstrzygniecia.otwarte(kat, wstrzymuje=True) == [r]
            start.assert_called_once()
            assert dubel.odbij(self.stan, self.kon, self.stan.aplikacja(625, 13016)) is None

    def test_api_agenta_zwraca_pytanie_i_zapisuje_odpowiedz_przed_startem(self):
        o = self.przygotuj(13016)
        _, token = agent_tokeny.utworz(self.stan, "agent-testowy", ["odczyt", "decyzje"])
        uzas = {"uzasadnienie": "Oferta pasuje do profilu."}
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            kod, wynik = self.api("POST", "oferta/625/13016/napisz", token, uzas)
            assert (kod, wynik["stan"]) == (200, stan.DECYZJA)
            assert wynik["rozstrzygniecia"][0]["krok"] == "tryb"
            start.assert_not_called()
            kod, wynik = self.api("GET", "oferta/625/13016/rozstrzygniecia", token)
            assert kod == 200
            r, = wynik["rozstrzygniecia"]
            assert [odp["dzialanie"] for odp in r["odpowiedzi"]] == ["zdalna", "nie_zdalna"]
            start.side_effect = lambda *args: sprawdz_krok(self.kon, o, teczka.znajdz(self.wyniki, 625, 13016))
            kod, wynik = self.api("POST", "oferta/625/13016/rozstrzygnij", token, {
                **uzas, "odpowiedzi": {r["id"]: {"dzialanie": "zdalna"}},
            })
            assert (kod, wynik["stan"]) == (200, stan.WYBRANA)
            start.assert_called_once()


    def sprawdz_kanal_z_linkiem(self, otwarte=False):
        o = self.przygotuj(13016)
        _, token = agent_tokeny.utworz(self.stan, "agent-testowy", ["odczyt", "decyzje"])
        url = "https://example.org/apply"
        uzas = {"uzasadnienie": "Znalazłem formularz."}
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            if otwarte:
                assert wybor_trybu.zatrzymaj(self.kon, self.magazyn, self.stan, self.wyniki, o, 'automat') == wybor_trybu.PYTANIE
                kat = teczka.znajdz(self.wyniki, 625, 13016)
                pytanie, = rozstrzygniecia.otwarte(kat, wstrzymuje=True)
            kod, wynik = self.api("POST", "oferta/625/13016/kanal", token, {
                **uzas, "akcja": "pisz_z_linkiem", "kanal_url": url,
            })
            assert (kod, wynik.get("stan")) == (200, stan.DECYZJA)
            r, = wynik["rozstrzygniecia"]
            assert r["krok"] == "tryb"
            if otwarte:
                assert r["id"] == pytanie["id"]
            start.assert_not_called()

            def uruchom_po_zapisie(*args):
                assert self.stan.wlasny_kanal_url(625, 13016) == url
                sprawdz_krok(self.kon, o, teczka.znajdz(self.wyniki, 625, 13016))

            start.side_effect = uruchom_po_zapisie
            kod, wynik = self.api("POST", "oferta/625/13016/rozstrzygnij", token, {
                **uzas, "odpowiedzi": {r["id"]: "zdalna"},
            })
            assert (kod, wynik.get("stan")) == (200, stan.WYBRANA)
            start.assert_called_once()

    def test_api_kanal_z_linkiem_pyta_o_tryb(self):
        self.sprawdz_kanal_z_linkiem()

    def test_api_kanal_z_linkiem_zwraca_juz_otwarte_pytanie_o_tryb(self):
        self.sprawdz_kanal_z_linkiem(otwarte=True)

    def test_odlozenie_blokuje_pisanie_z_linkiem(self):
        o = self.przygotuj(13016)
        odlozone.Rejestr(self.stan).zmien(625, 13016, True, "strona", "odłożono", o)
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            assert self.klik(13016, "pisz_z_linkiem", kanal_url="https://example.org/apply")[0] == 409
            assert not self.stan.wlasny_kanal_url(625, 13016)
            assert self.stan.stan_wiersza(625, 13016) == stan.NOWA
            start.assert_not_called()

    def test_pisz_mimo_to_po_zatrzymaniu_na_kanale_pyta_o_tryb(self):
        o = self.przygotuj(13016)
        self.stan.przejdz(625, 13016, stan.WYBRANA, "automat", oferta=o)
        self.stan.przejdz(625, 13016, stan.ZATRZYMANA, "automat", "kanał płatny", o)
        with mock.patch("automat.potok_w_tle.uruchom") as start:
            kod, html, _ = self.klik(13016, "pisz_mimo_to")
            assert kod == 200
            assert "Pasuje — pisz CV" in html
            start.assert_not_called()
            kat = teczka.znajdz(self.wyniki, 625, 13016)
            r, = rozstrzygniecia.otwarte(kat, wstrzymuje=True)
            assert self.klik(13016, "rozstrzygnij", **{f"odp_{r['id']}": "zdalna"})[0] == 200
            assert self.stan.pominiete_kontrole(625, 13016) == {"kanal:platny"}
            start.assert_called_once()


@pytest.mark.parametrize("wiersz", (13016, 12396, 12491))
def test_poziom_2_przenosi_niejasny_tryb_do_zrobienia(tmp_path, wiersz):
    o = oferta(wiersz)
    kon = pomoc.kon(2, sciezki={"wyniki": str(tmp_path), "dane": "dane/przyklad", "stan_db": ":memory:"})
    s = stan.Stan(":memory:", 2, wyniki=tmp_path)
    try:
        wynik = wybor.wybierz([o], [], [], kon, dzis=pomoc.DZIS)
        uruchom.zapisz_wynik(s, wynik)
        assert s.stan_wiersza(625, wiersz) == stan.DECYZJA
        kat = teczka.znajdz(tmp_path, 625, wiersz)
        assert len(rozstrzygniecia.otwarte(kat, wstrzymuje=True)) == 1
        assert s.aplikacje(stan.WYBRANA) == []
        widok = Widok(kon, s, "")
        widok.dzis_warszawa = pomoc.DZIS
        html = dzis_ekran.strona(widok)
        assert "Potwierdź tryb pracy" in html
        assert f"oferta/625/{wiersz}" in html
    finally:
        s.zamknij()


def test_krok_trybu_nie_zadaje_pytania(tmp_path):
    o = oferta(13016)
    kat = teczka.zaloz(tmp_path, o, "bieg", pomoc.DZIS)
    sprawdz_krok(pomoc.kon(), o, kat)
    assert (kat / '_surowe/tryb-pracy.json').is_file()


def test_poziom_2_pomija_odlozona_oferte_z_migawki(tmp_path):
    o = oferta(13016)
    kon = pomoc.kon(2, sciezki={"wyniki": str(tmp_path), "dane": "dane/przyklad", "stan_db": ":memory:"})
    s = stan.Stan(":memory:", 2, wyniki=tmp_path)
    try:
        wynik = wybor.wybierz([o], [], [], kon, dzis=pomoc.DZIS)
        assert odlozone.Rejestr(s).zmien(625, 13016, True, "strona", "odłożono", o)
        uruchom.zapisz_wynik(s, wynik)
        assert s.stan_wiersza(625, 13016) == stan.NOWA
        assert teczka.znajdz(tmp_path, 625, 13016) is None
    finally:
        s.zamknij()
