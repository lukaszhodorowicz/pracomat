"""LinkedIn bez filtra czasu: od 20.11.2026 gościnny endpoint na `f_TPR` odpowiada stroną błędu 500.

Przypadek z serwera: to samo zapytanie bez `f_TPR` daje oferty (według trafności, `sortBy` pomija), z `f_TPR` stronę
„LinkedIn wkrótce wróci” z każdego adresu (serwer, IPv6 serwera, Mac). Przy `filtr_czasu = false` czujka pyta bez `f_TPR`
i `sortBy`, bierze tylko pierwsze `stron_bez_filtra` stron frazy i odrzuca karty starsze niż `dni_bez_filtra` dni.
"""

import re
import unittest

from atrapy import AtrapaHttp, fx, kontekst
from czujka.konfiguracja import BladKonfiguracji
from pomoc_frazy import sprawdz
from czujka.zrodla import linkedin

GRUPY = {"a": ["a1", "a2"]}
LISTA = fx("li-listing.html")
NUMERY = sorted(set(re.findall(r"urn:li:jobPosting:(\d+)", LISTA)))
NUMER_FRAZY = {"a1": 1, "a2": 2}


def ustawienia(**zmiany) -> dict:
    surowe = {"kolejnosc": ["a"], "grupy": GRUPY, "zapytan_naraz": 1, **zmiany}
    return sprawdz({"portale": {"linkedin": surowe}}).portale["linkedin"]


def strona(fraza: str, start: int, stara_data: bool = False, bez_daty: bool = False, data: str = "") -> str:
    """Prawdziwa lista z 6.11 z numerami ofert innymi dla każdej frazy i strony (endpoint bez filtra ma wiele stron)."""
    tresc = LISTA
    for i, numer in enumerate(NUMERY):
        tresc = tresc.replace(numer, f"9{NUMER_FRAZY[fraza]}{start:04d}{i:04d}")
    if stara_data:
        data = data or "2026-10-01"
    if data:
        tresc = tresc.replace('datetime="2026-11-05"', f'datetime="{data}"')
    if bez_daty:
        tresc = re.sub(r'<time[^>]*datetime="2026-11-05"[^>]*>.*?</time>', "", tresc, flags=re.S)
    return tresc


def bieg(ust: dict, stara_data: bool = False, bez_daty: bool = False, data: str = ""):
    def lista(url, p, d):
        return strona(p["keywords"], p["start"], stara_data, bez_daty, data)

    http = AtrapaHttp(
        [(linkedin.BAZA_LISTING, lista), (linkedin.BAZA_OFERTA, fx("li-oferta.html"))]
    )
    stan: dict = {}
    k = kontekst(ust, http, stan=stan)
    w = linkedin.zbierz(k)
    listy = [p for u, p, _ in http.zapytania if u.startswith(linkedin.BAZA_LISTING)]
    return w, stan, listy


class TestBezFiltraCzasu(unittest.TestCase):
    def test_zapytania_bez_f_tpr_i_bez_sortowania(self):
        _, _, listy = bieg(ustawienia(filtr_czasu=False))
        self.assertTrue(listy)
        for p in listy:
            self.assertNotIn("f_TPR", p)
            self.assertNotIn("sortBy", p)
            self.assertEqual((p["location"], p["f_E"]), ("Poland", "4"))
            self.assertNotIn('f_WT', p)

    def test_tylko_pierwsze_strony_kazdej_frazy(self):
        _, _, listy = bieg(ustawienia(filtr_czasu=False, stron_bez_filtra=2))
        for fraza in GRUPY["a"]:
            self.assertEqual(
                [p["start"] for p in listy if p["keywords"] == fraza], [0, 10]
            )

    def test_obie_frazy_dostaja_wpis_postepu(self):
        w, stan, _ = bieg(ustawienia(filtr_czasu=False))
        self.assertFalse(w.przerwany)
        self.assertEqual(set(stan["linkedin"]["grupy"]["a"]["frazy"]), {"a1", "a2"})
        self.assertGreater(len(w.oferty), 0)

    def test_karty_starsze_niz_dni_bez_filtra_odpadaja(self):
        # TERAZ = 6.11.2026, dni_bez_filtra = 2: karty z 1.10 odpadają jako „za stare”, z 6.11 zostają
        ust = ustawienia(filtr_czasu=False, stron_bez_filtra=1)
        pelne, _, _ = bieg(ust)
        w, _, _ = bieg(ust, stara_data=True)
        self.assertNotIn("za stare", pelne.odrzucone)
        self.assertGreater(w.odrzucone.get("za stare", 0), 0)
        # każda karta, która przeszła filtry tytułu i firmy, a ma starą datę, odpada; reszta dochodzi do zapisu
        self.assertEqual(len(w.oferty) + w.odrzucone["za stare"], len(pelne.oferty))

    def test_karta_bez_daty(self):
        # tryb filtr_czasu = false: karty bez daty nie przechodzą filtra wieku po cichu — odpadają jako „bez daty”
        ust = ustawienia(filtr_czasu=False, stron_bez_filtra=1)
        pelne, _, _ = bieg(ust)
        w, _, _ = bieg(ust, bez_daty=True)
        self.assertNotIn("bez daty", pelne.odrzucone)
        self.assertGreater(w.odrzucone.get("bez daty", 0), 0)
        self.assertEqual(len(w.oferty) + w.odrzucone["bez daty"], len(pelne.oferty))
        self.assertTrue(all(o["posted"] == "2026-11-06" for o in w.oferty))

    def test_granica_dni_bez_filtra(self):
        # TERAZ = 6.11.2026 14:00 UTC, dni_bez_filtra = 2: najstarsza dopuszczona data to 4.11, karta z 3.11 odpada
        ust = ustawienia(filtr_czasu=False, stron_bez_filtra=1, dni_bez_filtra=2)
        pelne, _, _ = bieg(ust)
        zostaje, _, _ = bieg(ust, data="2026-11-04")
        odpada, _, _ = bieg(ust, data="2026-11-03")
        self.assertGreater(len(pelne.oferty), 0)
        self.assertNotIn("za stare", zostaje.odrzucone)
        self.assertEqual(len(zostaje.oferty), len(pelne.oferty))
        # odpadają tylko karty z podmienioną datą 3.11; karty z nowszą datą z próbki dochodzą do zapisu
        self.assertGreater(odpada.odrzucone.get("za stare", 0), 0)
        self.assertEqual(len(odpada.oferty) + odpada.odrzucone["za stare"], len(pelne.oferty))

    def test_duze_dni_bez_filtra_nic_nie_odrzucaja(self):
        # dni_bez_filtra = 40 sięga 27.09, więc karta z 1.10 przechodzi
        ust = ustawienia(filtr_czasu=False, stron_bez_filtra=1, dni_bez_filtra=40)
        pelne, _, _ = bieg(ust)
        stare, _, _ = bieg(ust, stara_data=True)
        self.assertNotIn("za stare", pelne.odrzucone)
        self.assertNotIn("za stare", stare.odrzucone)
        self.assertEqual(len(stare.oferty), len(pelne.oferty))

    def test_domyslnie_filtr_czasu_i_sortowanie_zostaja(self):
        _, _, listy = bieg(ustawienia())
        self.assertTrue(listy)
        for p in listy:
            self.assertTrue(p["f_TPR"].startswith("r"))
            self.assertEqual(p["sortBy"], "DD")


class TestUstawieniaBezFiltra(unittest.TestCase):
    def test_domyslne_wartosci(self):
        u = ustawienia()
        self.assertEqual(
            (u["filtr_czasu"], u["stron_bez_filtra"], u["dni_bez_filtra"]), (True, 3, 2)
        )

    def test_zle_wartosci_zatrzymuja_start(self):
        for zmiana in (
            {"filtr_czasu": "nie"},
            {"stron_bez_filtra": 0},
            {"dni_bez_filtra": True},
            {"stron_bez_filtra": "3"},
        ):
            with self.subTest(zmiana=zmiana), self.assertRaises(BladKonfiguracji):
                ustawienia(**zmiana)


if __name__ == "__main__":
    unittest.main()


def test_filtr_trybu_z_panelu_trafia_do_zapytania_i_ofert():
    for kod, tryb in (('1', 'On-site'), ('2', 'Remote'), ('3', 'Hybrid')):
        wynik, _, zapytania = bieg(ustawienia(filtr_czasu=False, tryb_listingu=kod))
        assert zapytania and {p['f_WT'] for p in zapytania} == {kod}
        assert wynik.oferty and {o['work_mode'] for o in wynik.oferty} == {tryb}
