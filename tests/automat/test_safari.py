"""Most do Safari (faza 3) na atrapie osascript: okno po id, odmowa przy obcych kartach, JavaScript z pliku."""

import unittest
from pathlib import Path

import pomoc  # noqa: F401 — ścieżka repozytorium
from automat import safari_js as sj
from automat.safari import BLAD, BladSafari, Safari


class AtrapaOsascript:
    """Zapisuje treść skryptów (i dołączonego JavaScriptu) i zwraca kolejne odpowiedzi."""

    def __init__(self, *odpowiedzi):
        self.odpowiedzi = list(odpowiedzi)
        self.skrypty, self.js = [], []

    def __call__(self, plik, limit):
        tresc = Path(plik).read_text(encoding="utf-8")
        self.skrypty.append(tresc)
        if "read POSIX file" in tresc:
            sciezka = tresc.split('read POSIX file "', 1)[1].split('"', 1)[0]
            self.js.append(Path(sciezka).read_text(encoding="utf-8"))
        return self.odpowiedzi.pop(0)


class TestSafari(unittest.TestCase):
    def test_otworz_zwraca_nowe_okno_bez_front_document(self):
        a = AtrapaOsascript("4242")
        s = Safari(wykonawca=a)
        self.assertEqual(s.otworz("https://jobs.example.test/1"), 4242)
        self.assertIn("make new document", a.skrypty[0])
        self.assertNotIn("front document", a.skrypty[0])

    def test_otworz_zamyka_karty_poza_ostatnia_tylko_w_nowym_oknie(self):
        a = AtrapaOsascript("4242")
        Safari(wykonawca=a).otworz("https://jobs.example.test/1")
        skrypt = a.skrypty[0]
        self.assertIn("set w to (first window whose id is (item 1 of nowe))", skrypt)
        self.assertIn("repeat with i from ((count of tabs of w) - 1) to 1 by -1", skrypt)
        self.assertIn("close tab i of w", skrypt)
        self.assertLess(skrypt.index("close tab i of w"), skrypt.index("return (item 1 of nowe)"))
        self.assertIn(f'if (count of tabs of w) is not 1 then return "{BLAD}', skrypt)
        self.assertIn("if (count of nowe) is 1 then", skrypt)

    def test_dwa_nowe_okna_to_blad(self):
        s = Safari(wykonawca=AtrapaOsascript(f"{BLAD}nowych okien: 2"))
        with self.assertRaises(BladSafari):
            s.otworz("https://jobs.example.test/1")
        self.assertIsNone(s.okno)

    def test_js_w_oknie_po_id_z_kontrola_kart(self):
        a = AtrapaOsascript('{"adres": "https://x.test", "tekst": "t"}')
        s = Safari(okno=4242, wykonawca=a)
        self.assertEqual(s.js(sj.TEKST)["tekst"], "t")
        self.assertIn("whose id is 4242", a.skrypty[0])
        self.assertIn("count of tabs of w", a.skrypty[0])
        self.assertEqual(a.js[0], sj.TEKST)

    def test_obce_karty_albo_zamkniete_okno_to_blad(self):
        s = Safari(
            okno=1, wykonawca=AtrapaOsascript(f"{BLAD}w oknie biegu są obce karty")
        )
        with self.assertRaises(BladSafari):
            s.adres()

    def test_bez_okna_nic_nie_wykonuje(self):
        a = AtrapaOsascript()
        with self.assertRaises(BladSafari):
            Safari(wykonawca=a).js(sj.TEKST)
        self.assertEqual(a.skrypty, [])

    def test_wynik_bez_json_to_blad(self):
        with self.assertRaises(BladSafari):
            Safari(okno=1, wykonawca=AtrapaOsascript("missing value")).js(sj.SPIS)

    def test_parametry_jako_literaly_json(self):
        kod = sj.ustaw('[data-cvm="p1"]', 'Cytat "w cudzysłowie"\nnowa linia')
        self.assertIn('"[data-cvm=\\"p1\\"]"', kod)
        self.assertIn("\\n", kod)


if __name__ == "__main__":
    unittest.main()
