"""Testy wspólnej reguły dubli CV (`automat/dubel.py`): bliźniak, wiek CV, teczki, tryb diagnostyczny."""

import contextlib
import datetime
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pomoc  # noqa: F401 — ścieżka repozytorium w sys.path
from automat import dubel
from automat import stan as st

DZIS = datetime.date(2026, 11, 10)
PIKSEO = {"firma": "Pikseo", "tytul": "Social Media Manager"}


def _czas(data: str) -> str:
    return f"{data}T10:00:00+01:00"


def _stan() -> st.Stan:
    return st.Stan(":memory:", 2)


def oferta_wlasna(
    tab=624, wiersz=64, url="https://pracuj.example.test/b", **kw
) -> dict:
    return {"tab": tab, "id": wiersz, "url": url, "job_id": "", **PIKSEO, **kw}


def _krok(stan, tab, wiersz, do, data, oferta=None, zrodlo="automat") -> None:
    with mock.patch("automat.stan.teraz", return_value=_czas(data)):
        stan.przejdz(tab, wiersz, do, zrodlo, "", oferta)


DROGA = {
    st.WYBRANA: [st.WYBRANA],
    st.ZWIAD: [st.WYBRANA, st.ZWIAD],
    st.CV_W_TOKU: [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU],
    st.CZEKA: [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CZEKA],
    st.ZATRZYMANA: [st.WYBRANA, st.ZATRZYMANA],
    st.ODRZUCONA: [st.WYBRANA, st.ODRZUCONA],
    st.CV_GOTOWE: [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE],
    st.DO_WYSYLKI: [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE, st.DO_WYSYLKI],
    st.WYSLANA: [
        st.WYBRANA,
        st.ZWIAD,
        st.CV_W_TOKU,
        st.CV_GOTOWE,
        st.DO_WYSYLKI,
        st.W_WYSYLCE,
        st.WYSLANA,
    ],
    st.WYSLANA_NIEPOTW: [
        st.WYBRANA,
        st.ZWIAD,
        st.CV_W_TOKU,
        st.CV_GOTOWE,
        st.DO_WYSYLKI,
        st.W_WYSYLCE,
        st.WYSLANA_NIEPOTW,
    ],
}


def bliznik(
    stan, tab, wiersz, do, data="2026-11-07", url="https://pracuj.example.test/a", **kw
) -> None:
    """Zakłada aplikację tej samej oferty i prowadzi ją do stanu `do` (zapisy z czasem `data`)."""
    oferta = {
        "firma": kw.get("firma", PIKSEO["firma"]),
        "tytul": kw.get("tytul", PIKSEO["tytul"]),
        "url": url,
    }
    for krok in DROGA[do]:
        _krok(stan, tab, wiersz, krok, data, oferta)


def teczka(wyniki: Path, nazwa: str, tab=None, wiersz=None, gotowa=True) -> Path:
    kat = wyniki / nazwa
    kat.mkdir(parents=True)
    if tab is not None:
        (kat / "_automat.json").write_text(
            json.dumps({"tab": tab, "wiersz": wiersz}), encoding="utf-8"
        )
    if gotowa:
        (kat / "do-wysylki.json").write_text("{}", encoding="utf-8")
    return kat


class Baza(unittest.TestCase):
    def setUp(self):
        self.stan = _stan()
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.wyniki = Path(t.name)

    def szukaj(self, oferta=None, dzis=DZIS, prog=30):
        return dubel.szukaj(
            self.stan, self.wyniki, oferta or oferta_wlasna(), dzis, prog
        )


class TestBliznik(Baza):
    def test_brak_blizniaka_brak_trafienia(self):
        self.assertIsNone(self.szukaj())

    def test_wzor_pikseo_inny_adres_pusty_numer(self):
        bliznik(self.stan, 624, 63, st.CV_GOTOWE, url="https://pracuj.example.test/a")
        t = self.szukaj()
        self.assertEqual((t.rodzaj, t.tab, t.wiersz), ("cv_napisane", 624, 63))
        self.assertEqual(t.data, datetime.date(2026, 11, 7))
        self.assertEqual(t.wiek_dni, 3)
        self.assertFalse(t.do_aktualizacji)

    def test_granica_29_i_30_dni(self):
        bliznik(self.stan, 624, 63, st.CV_GOTOWE, data="2026-10-12")  # 29 dni
        self.assertFalse(self.szukaj().do_aktualizacji)
        self.assertEqual(self.szukaj().wiek_dni, 29)
        self.assertTrue(
            self.szukaj(dzis=DZIS + datetime.timedelta(days=1)).do_aktualizacji
        )  # 30 dni

    def test_inny_prog_dni(self):
        bliznik(self.stan, 624, 63, st.CV_GOTOWE)
        self.assertTrue(self.szukaj(prog=3).do_aktualizacji)
        self.assertFalse(self.szukaj(prog=4).do_aktualizacji)

    def test_stany_w_toku(self):
        for stan_b in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CZEKA, st.ZATRZYMANA):
            with self.subTest(stan=stan_b):
                self.stan = _stan()
                bliznik(self.stan, 624, 63, stan_b)
                t = self.szukaj()
                self.assertEqual(t.rodzaj, "w_toku")
                self.assertFalse(t.do_aktualizacji)

    def test_nowa_i_pominieta_nie_sa_bliznikiem(self):
        _krok(
            self.stan,
            624,
            63,
            st.NOWA,
            "2026-11-07",
            {**PIKSEO, "url": "https://pracuj.example.test/a"},
        )
        self.assertIsNone(self.szukaj())
        _krok(self.stan, 624, 63, st.POMINIETA, "2026-11-07")
        self.assertIsNone(self.szukaj())

    def test_odrzucona_bez_cv_brak_trafienia_po_cv_trafienie(self):
        bliznik(self.stan, 624, 63, st.ODRZUCONA)
        self.assertIsNone(self.szukaj())
        bliznik(self.stan, 624, 65, st.CV_GOTOWE, data="2026-11-05")
        _krok(self.stan, 624, 65, st.ODRZUCONA, "2026-11-06")
        t = self.szukaj()
        self.assertEqual(
            (t.rodzaj, t.wiersz, t.data),
            ("cv_napisane", 65, datetime.date(2026, 11, 5)),
        )

    def test_wyslana_i_niepotwierdzona(self):
        for stan_b in (st.WYSLANA, st.WYSLANA_NIEPOTW):
            with self.subTest(stan=stan_b):
                self.stan = _stan()
                bliznik(self.stan, 624, 63, stan_b)
                self.assertEqual(self.szukaj().rodzaj, "wyslana")

    def test_wlasny_wiersz_i_wlasna_teczka_nie_sa_trafieniem(self):
        bliznik(self.stan, 624, 64, st.CV_GOTOWE, url="https://pracuj.example.test/b")
        teczka(self.wyniki, "pikseo-social-media-manager-2026-11-07", 624, 64)
        self.assertIsNone(self.szukaj())

    def test_dwa_bliznikow_stary_i_swiezy_liczy_sie_swiezy(self):
        bliznik(self.stan, 624, 61, st.CV_GOTOWE, data="2026-09-01")
        bliznik(self.stan, 624, 63, st.CV_GOTOWE, data="2026-11-07")
        t = self.szukaj()
        self.assertEqual(
            (t.wiersz, t.data, t.do_aktualizacji),
            (63, datetime.date(2026, 11, 7), False),
        )

    def test_wygrywa_wyslana_potem_w_toku_potem_cv(self):
        bliznik(self.stan, 624, 61, st.CV_GOTOWE)
        self.assertEqual(self.szukaj().rodzaj, "cv_napisane")
        bliznik(self.stan, 624, 62, st.CV_W_TOKU)
        self.assertEqual(self.szukaj().rodzaj, "w_toku")
        bliznik(self.stan, 624, 63, st.WYSLANA)
        self.assertEqual(self.szukaj().rodzaj, "wyslana")

    def test_data_nie_zmienia_sie_po_cofnij_ani_po_wysylce(self):
        bliznik(self.stan, 624, 63, st.DO_WYSYLKI, data="2026-11-02")
        _krok(self.stan, 624, 63, st.CV_GOTOWE, "2026-11-09")  # „cofnij”
        self.assertEqual(self.szukaj().data, datetime.date(2026, 11, 2))
        _krok(self.stan, 624, 63, st.DO_WYSYLKI, "2026-11-09")
        _krok(self.stan, 624, 63, st.W_WYSYLCE, "2026-11-09")
        _krok(self.stan, 624, 63, st.PROBA, "2026-11-09")
        t = self.szukaj()  # stan PROBA, wpis CV_W_TOKU → CV_GOTOWE sprzed wysyłki
        self.assertEqual(
            (t.rodzaj, t.data), ("cv_napisane", datetime.date(2026, 11, 2))
        )

    def test_stan_po_cv_bez_wpisu_dziennika_blokuje_jak_w_toku(self):
        self.stan.db.execute(
            "INSERT INTO aplikacje (tab, wiersz, stan, firma, tytul, url, utworzono, zmieniono) VALUES (?,?,?,?,?,?,?,?)",
            (
                624,
                63,
                st.CV_GOTOWE,
                "Pikseo",
                "Social Media Manager",
                "u",
                _czas("2026-11-07"),
                _czas("2026-11-07"),
            ),
        )
        t = self.szukaj()
        self.assertEqual((t.rodzaj, t.do_aktualizacji), ("w_toku", False))


class TestKlucze(Baza):
    def test_inna_rola_tej_samej_firmy_brak_trafienia(self):
        bliznik(self.stan, 624, 63, st.CV_GOTOWE)
        self.assertIsNone(self.szukaj(oferta_wlasna(tytul="Copywriter")))

    def test_senior_wobec_bez_senior_bez_teczki_brak_trafienia(self):
        bliznik(self.stan, 624, 63, st.CV_GOTOWE, tytul="Social Media Manager")
        self.assertIsNone(
            self.szukaj(oferta_wlasna(tytul="Senior Social Media Manager"))
        )

    def test_sp_z_oo_i_mfd_to_trafienie(self):
        bliznik(
            self.stan,
            624,
            63,
            st.CV_GOTOWE,
            firma="Pikseo Sp. z o.o.",
            tytul="Social Media Manager (m/f/d)",
        )
        self.assertEqual(self.szukaj().wiersz, 63)

    def test_ten_sam_adres_to_trafienie(self):
        bliznik(
            self.stan,
            624,
            63,
            st.CV_GOTOWE,
            firma="Inna",
            tytul="Inny",
            url="https://pracuj.example.test/b?x=1",
        )
        self.assertEqual(self.szukaj().wiersz, 63)


class TestTeczki(Baza):
    def test_teczka_powiazanego_bliznika_pasuje_nazwa(self):
        bliznik(self.stan, 624, 63, st.CV_GOTOWE, firma="", tytul="", url="")
        teczka(self.wyniki, "pikseo-social-media-manager-2026-11-07", 624, 63)
        t = self.szukaj()
        self.assertEqual(
            (t.wiersz, t.teczka), (63, "pikseo-social-media-manager-2026-11-07")
        )

    def test_teczka_bez_aplikacji_z_do_wysylki_to_cv_z_data_z_nazwy(self):
        teczka(self.wyniki, "pikseo-social-media-manager-2026-10-01")
        t = self.szukaj()
        self.assertEqual(
            (t.rodzaj, t.data, t.wiek_dni, t.tab),
            ("cv_napisane", datetime.date(2026, 10, 1), 40, None),
        )
        self.assertTrue(t.do_aktualizacji)
        self.assertEqual(t.teczka, "pikseo-social-media-manager-2026-10-01")

    def test_teczka_z_numerem_przy_kolizji_nazw(self):
        teczka(self.wyniki, "pikseo-social-media-manager-2026-11-07-2")
        self.assertEqual(self.szukaj().data, datetime.date(2026, 11, 7))

    def test_teczka_bez_do_wysylki_to_nie_cv(self):
        teczka(self.wyniki, "pikseo-social-media-manager-2026-11-07", gotowa=False)
        self.assertIsNone(self.szukaj())

    def test_teczka_innej_roli_nie_pasuje(self):
        teczka(self.wyniki, "pikseo-copywriter-2026-11-07")
        self.assertIsNone(self.szukaj())

    def test_brak_katalogu_wynikow(self):
        self.wyniki = self.wyniki / "brak"
        self.assertIsNone(self.szukaj())


class TestPowod(Baza):
    def test_formaty_powodow(self):
        bliznik(self.stan, 624, 63, st.CV_GOTOWE, data="2026-11-07")
        teczka(self.wyniki, "pikseo-social-media-manager-2026-11-07", 624, 63)
        self.assertEqual(
            self.szukaj().powod,
            "duplikat: CV już napisane (2026-11-07, oferta 624/63, teczka pikseo-social-media-manager-2026-11-07)",
        )
        self.assertTrue(
            self.szukaj(prog=1).powod.startswith(
                "duplikat: CV do aktualizacji (2026-11-07, oferta 624/63"
            )
        )

    def test_powod_w_toku_i_wyslane(self):
        bliznik(self.stan, 624, 62, st.WYBRANA)
        self.assertEqual(
            self.szukaj().powod,
            "duplikat: ta sama oferta jest już w toku (oferta 624/62, stan WYBRANA)",
        )
        bliznik(self.stan, 624, 63, st.WYSLANA)
        self.assertEqual(
            self.szukaj().powod, "duplikat: zgłoszenie już wysłane (oferta 624/63)"
        )

    def test_powody_grupuja_sie_licznikiem_wyboru(self):
        bliznik(self.stan, 624, 63, st.CV_GOTOWE)
        sedno = re.sub(r"\(.*", "", self.szukaj().powod).strip(" :")
        self.assertEqual(sedno, "duplikat: CV już napisane")


class TestWolnoPisac(Baza):
    def test_macierz(self):
        self.assertTrue(dubel.wolno_pisac(None, "automat"))
        bliznik(self.stan, 624, 63, st.CV_GOTOWE, data="2026-11-07")
        swieze = self.szukaj()
        self.assertFalse(dubel.wolno_pisac(swieze, "wlasciciel:strona"))
        self.assertFalse(dubel.wolno_pisac(swieze, "automat"))
        self.assertTrue(dubel.wolno_pisac(swieze, "wlasciciel:strona", aktualizacja=True))
        stare = self.szukaj(prog=1)
        self.assertTrue(dubel.wolno_pisac(stare, "wlasciciel:strona", aktualizacja=True))
        self.assertFalse(dubel.wolno_pisac(stare, "automat", aktualizacja=True))
        self.assertFalse(dubel.wolno_pisac(stare, "polecenie", aktualizacja=True))

    def test_w_toku_i_wyslana_nigdy(self):
        bliznik(self.stan, 624, 62, st.WYBRANA)
        self.assertFalse(dubel.wolno_pisac(self.szukaj(), "wlasciciel:strona"))


class TestDiagnostyka(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kat = Path(t.name)
        self.stan_db = self.kat / "stan.db"
        s = st.Stan(self.stan_db, 2)
        for tab, wiersz, url in (
            (624, 63, "https://pracuj.example.test/a"),
            (624, 64, "https://pracuj.example.test/b"),
        ):
            _krok(s, tab, wiersz, st.NOWA, "2026-11-07", {**PIKSEO, "url": url})
        _krok(
            s,
            624,
            65,
            st.NOWA,
            "2026-11-07",
            {"firma": "Pikseo", "tytul": "Copywriter", "url": "u3"},
        )
        s.zamknij()
        (self.kat / "wyniki").mkdir()
        (self.kat / "systemy.toml").write_text((pomoc.KORZEN / "config/przyklad/systemy.toml").read_text(encoding="utf-8"), encoding="utf-8")
        self.plik = self.kat / "automat.toml"
        self.plik.write_text(
            f'poziom = 2\n[sciezki]\nwyniki = "{self.kat / "wyniki"}"\nstan_db = "{self.stan_db}"\n'
            '[strona]\nbind = "127.0.0.1"\nport = 1\ntoken = "tajny-token-strony-testowy-01"\n'
            '[sqlite]\nplik = ":memory:"\n',
            encoding="utf-8",
        )

    def uruchom(self, *arg):
        wy = io.StringIO()
        with contextlib.redirect_stdout(wy):
            kod = dubel.main(["--config", str(self.plik), *arg])
        return kod, wy.getvalue()

    def test_porownaj_pikseo_jedna_linia(self):
        kod, tekst = self.uruchom("--porownaj", "624/63", "624/64")
        self.assertEqual(kod, 0)
        self.assertEqual(len(tekst.strip().splitlines()), 1)
        self.assertTrue(tekst.startswith("ta sama oferta"), tekst)

    def test_porownaj_inne_oferty(self):
        _, tekst = self.uruchom("--porownaj", "624/63", "624/65")
        self.assertTrue(tekst.startswith("inne oferty"), tekst)

    def test_wiersz_bez_dubla_jedna_linia(self):
        _, tekst = self.uruchom("624/63")
        self.assertEqual(tekst.strip(), "brak dubla")

    def test_firma_i_tytul_znajduje_cv(self):
        s = st.Stan(self.stan_db, 2)
        bliznik(s, 624, 70, st.CV_GOTOWE, data="2026-11-07")
        s.zamknij()
        with mock.patch("automat.dubel.dzis", return_value=DZIS):
            _, tekst = self.uruchom(
                "--firma", "Pikseo", "--tytul", "Social Media Manager"
            )
        self.assertIn("CV już napisane (2026-11-07, oferta 624/70", tekst)
        self.assertEqual(len(tekst.strip().splitlines()), 1)

    def test_tryb_tylko_do_odczytu(self):
        przed = self.stan_db.read_bytes()
        self.uruchom("--porownaj", "624/63", "624/64")
        self.uruchom("624/63")
        self.assertEqual(self.stan_db.read_bytes(), przed)

    def test_brak_wiersza_w_stan_db(self):
        kod, _ = self.uruchom("624/999")
        self.assertEqual(kod, 1)


if __name__ == "__main__":
    unittest.main()
