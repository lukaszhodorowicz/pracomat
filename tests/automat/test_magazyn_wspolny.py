"""Ten sam zestaw testów interfejsu magazynu na obu wejściach: SQLite (plik w pamięci) i Baserow (atrapa serwera)."""

import unittest

import pomoc
from atrapa_baserow import AtrapaBaserow, wiersz_baserow
from automat.magazyn import BladMagazynu, Magazyn, OdmowaZapisu

STRONA = "ODRZUCONE 2026-11-04 (decyzja właściciela: strona, rola wygasła)"
AUTO = 'ODRZUCONE 2026-11-04 (auto: rola wygasła, cytat: "closed")'
OFERTY = [
    pomoc.oferta(
        tab=625,
        id=1,
        firma="Alfa",
        tytul="Marketing Lead",
        job_id="j1",
        url="https://a.test/1",
    ),
    pomoc.oferta(
        tab=625,
        id=2,
        firma="Beta",
        tytul="Content Lead",
        job_id="j2",
        url="https://a.test/2",
        status="WYSŁANE 2026-11-01 (Beta / formularz)",
    ),
    pomoc.oferta(
        tab=625,
        id=3,
        firma="Gamma",
        tytul="Growth",
        job_id="j3",
        url="https://a.test/3",
        status="wysłane 2026-11-02 (x)",
    ),
    pomoc.oferta(
        tab=624,
        id=1,
        firma="Delta",
        tytul="Praca zdalna",
        job_id="",
        url="https://pracuj.test/d",
        status="",
        work_mode="Praca zdalna, Praca hybrydowa",
        opis="Pełny opis oferty Delta.",
        research_szkic="szkic",
    ),
    pomoc.oferta(
        tab=624,
        id=2,
        firma="Epsilon",
        tytul="Stara",
        job_id="",
        url="https://pracuj.test/e",
        status="ODRZUCONE 2026-10-01 (x)",
    ),
]


def sqlite_z(oferty):
    kon = pomoc.kon(magazyn="sqlite", sqlite={"plik": ":memory:"})
    m = Magazyn(kon)
    for tab in (625, 624):
        m.wstaw(tab, [o for o in oferty if o["tab"] == tab], zachowaj_id=True)
    return m, None


def baserow_z(oferty):
    tabele = {625: [], 624: []}
    for o in oferty:
        tabele[o["tab"]].append(wiersz_baserow(o))
    http = AtrapaBaserow(
        tabele, na_strone=2
    )  # strona po dwa wiersze: wymusza stronicowanie
    return Magazyn(pomoc.kon(), otworz=http), http


class Kontrakt:
    """Mieszanka: klasa testowa podaje `wejscie` (fabrykę magazynu z listą ofert)."""

    wejscie = None

    def nowy(self, oferty=None):
        m, self.http = type(self).wejscie(OFERTY if oferty is None else oferty)
        return m

    def test_kandydaci_to_wiersze_z_pustym_statusem_ze_wszystkich_tabel(self):
        wynik = self.nowy().kandydaci()
        self.assertEqual(
            sorted((o["tab"], o["id"]) for o in wynik), [(624, 1), (625, 1)]
        )
        o = next(x for x in wynik if x["tab"] == 625)
        self.assertEqual(
            (o["firma"], o["tytul"], o["job_id"], o["kanal"]),
            ("Alfa", "Marketing Lead", "j1", "lever"),
        )
        self.assertEqual((o["triaz"], o["status"]), ("KANDYDAT", ""))
        self.assertEqual(o["pobrano"], "2026-11-03T08:00:00Z")

    def test_wyslane_lapie_duze_i_male_litery(self):
        self.assertEqual(sorted(o["id"] for o in self.nowy().wyslane()), [2, 3])

    def test_status_i_pelny_wiersz(self):
        m = self.nowy()
        if self.http is not None:
            przerwy = []
            m.czekaj = przerwy.append
        self.assertEqual(m.status(625, 2), "WYSŁANE 2026-11-01 (Beta / formularz)")
        w = m.wiersz(624, 1)
        self.assertEqual(
            (w["opis"], w["work_mode"], w["research_szkic"], w["status"]),
            ("Pełny opis oferty Delta.", "Praca zdalna, Praca hybrydowa", "szkic", ""),
        )
        with self.assertRaises(BladMagazynu):
            m.wiersz(999, 1)
        with self.assertRaises(BladMagazynu):
            m.wiersz(625, 404)

    def test_odrzucenie_ze_strony_zapisuje_a_drugie_odmawia(self):
        m = self.nowy()
        m.ustaw_status(625, 1, STRONA, "wlasciciel:strona")
        self.assertEqual(m.status(625, 1), STRONA)
        self.assertNotIn(1, [o["id"] for o in m.kandydaci() if o["tab"] == 625])
        with self.assertRaises(OdmowaZapisu):
            m.ustaw_status(625, 1, AUTO, "automat")

    def test_odrzucenie_automatu_tylko_z_powodem_z_listy(self):
        m = self.nowy()
        with self.assertRaises(OdmowaZapisu):
            m.ustaw_status(
                625, 1, "ODRZUCONE 2026-11-04 (auto: lubię sobie)", "automat"
            )
        m.ustaw_status(625, 1, AUTO, "automat")

    def test_bramka_wyslane_i_obce_statusy_odmowa_zero_zapisow(self):
        m = self.nowy()
        for status, zrodlo in (
            ("WYSŁANE 2026-11-04 (x)", "automat"),
            ("WYSŁANE 2026-11-04 (x)", "wlasciciel:strona"),
            ("POMINIĘTE 2026-11-04 (duplikat)", "wlasciciel:strona"),
            ("", "wlasciciel:strona"),
        ):
            with self.assertRaises(OdmowaZapisu, msg=status):
                m.ustaw_status(625, 1, status, zrodlo)
        self.assertEqual(m.status(625, 1), "")

    def test_wysylka_zlecona_na_stronie_zapisuje_wyslane(self):
        m = self.nowy()
        m.ustaw_status(
            625, 1, "WYSŁANE 2026-11-04 (Alfa, automat)", "wlasciciel:strona:wysylka"
        )
        self.assertIn(1, [o["id"] for o in m.wyslane() if o["tab"] == 625])

    def test_zapis_odmawia_dla_tabeli_spoza_konfiguracji_i_trybu_tylko_odczyt(self):
        m = self.nowy()
        with self.assertRaises(OdmowaZapisu):
            m.ustaw_status(999, 1, STRONA, "wlasciciel:strona")
        m.tylko_odczyt = True
        for zapis in (
            lambda: m.ustaw_status(625, 1, STRONA, "wlasciciel:strona"),
            lambda: m.zapisz_werdykt(625, 1, {"triaz": "ODRZUC"}),
            lambda: m.dodaj_oferty([pomoc.oferta(job_id="nowy")]),
        ):
            with self.assertRaises(OdmowaZapisu):
                zapis()
        self.assertEqual(m.status(625, 1), "")

    def test_znane_klucze_to_job_id_a_bez_niego_adres(self):
        self.assertEqual(
            self.nowy().znane_klucze(),
            {"j1", "j2", "j3", "https://pracuj.test/d", "https://pracuj.test/e"},
        )

    def test_dodaj_oferty_pomija_znane_i_powtorzone_w_paczce(self):
        m = self.nowy()
        nowa = pomoc.oferta(
            job_id="nowy-1", url="https://a.test/nowy-1", firma="Zeta", opis="Opis Zeta"
        )
        dub_paczki = dict(nowa)
        znana = pomoc.oferta(job_id="j1", url="https://a.test/inny-adres")
        z_pracuj = pomoc.oferta(job_id="", url="https://pracuj.test/d")
        self.assertEqual(m.dodaj_oferty([nowa, dub_paczki, znana, z_pracuj]), 1)
        zeta = [o for o in m.kandydaci() if o["firma"] == "Zeta"]
        self.assertEqual(len(zeta), 1)
        self.assertEqual(m.wiersz(zeta[0]["tab"], zeta[0]["id"])["opis"], "Opis Zeta")
        self.assertEqual(m.dodaj_oferty([nowa]), 0)  # drugi raz to samo: nic nowego

    def test_dodaj_oferty_do_wskazanej_tabeli_i_bez_klucza_blad(self):
        m = self.nowy()
        self.assertEqual(
            m.dodaj_oferty(
                [
                    pomoc.oferta(
                        job_id="p1", firma="Pracuj Sp.", url="https://pracuj.test/p1"
                    )
                ],
                tab=624,
            ),
            1,
        )
        self.assertEqual(
            {o["tab"] for o in m.kandydaci() if o["firma"] == "Pracuj Sp."}, {624}
        )
        with self.assertRaises(BladMagazynu):
            m.dodaj_oferty([pomoc.oferta(job_id="", url="")])
        with self.assertRaises(OdmowaZapisu):
            m.dodaj_oferty([pomoc.oferta(job_id="x")], tab=999)

    def test_zapisz_werdykt_zmienia_tylko_pola_odsiewu(self):
        m = self.nowy()
        m.zapisz_werdykt(
            625,
            1,
            {
                "triaz": "ODRZUC",
                "ocena": "40% (odsiew)",
                "powod_odsiewu": "za niskie dopasowanie",
                "kanal": "ashby",
                "kanal_url": "https://jobs.ashbyhq.com/a/1",
                "research_szkic": "nowy szkic",
            },
        )
        w = m.wiersz(625, 1)
        self.assertEqual(
            (w["triaz"], w["ocena"], w["kanal"], w["research_szkic"]),
            ("ODRZUC", "40% (odsiew)", "ashby", "nowy szkic"),
        )
        self.assertEqual((w["firma"], w["status"]), ("Alfa", ""))

    def test_zapisz_werdykt_odmawia_statusu_obcych_pol_i_pustego(self):
        m = self.nowy()
        for zly in ({"status": "ODRZUCONE x"}, {"triaz": "OK", "firma": "Inna"}, {}):
            with self.assertRaises(OdmowaZapisu, msg=str(zly)):
                m.zapisz_werdykt(625, 1, zly)
        self.assertEqual(m.status(625, 1), "")

    def test_dodaj_oferty_nie_zapisuje_statusu_z_pominieciem_bramki(self):
        m = self.nowy()
        zla = pomoc.oferta(job_id="n1", url="https://n.test/1", firma="Zeta", status="WYSŁANE 2026-11-06 (x)")
        self.assertEqual(m.dodaj_oferty([zla]), 1)
        nowy = next(o for o in m.kandydaci() if o["firma"] == "Zeta")  # status pusty, więc jest kandydatem
        self.assertEqual(m.status(nowy["tab"], nowy["id"]), "")
        self.assertNotIn("Zeta", [o["firma"] for o in m.wyslane()])

    def test_zapisz_werdykt_zachowuje_zero_jako_tekst(self):
        m = self.nowy()
        m.zapisz_werdykt(625, 1, {"ocena": 0})
        self.assertEqual(m.wiersz(625, 1)["ocena"], "0")


class TestWspolnySqlite(Kontrakt, unittest.TestCase):
    wejscie = staticmethod(sqlite_z)


class TestWspolnyBaserow(Kontrakt, unittest.TestCase):
    wejscie = staticmethod(baserow_z)


if __name__ == "__main__":
    unittest.main()
