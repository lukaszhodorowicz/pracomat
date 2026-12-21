"""Testy adaptera kolejki scaleń, część 2: obrót `przetworz` — odmowy, czekanie na testy, błędy sieci, kolejność.

UMOWA DLA KODERA (`potok/kolejka.py przetworz`; uzupełnia nagłówki `test_kolejka_zgloszenia.py` i `atrapa_gh.py`):
- `przetworz` kończy się kodem 0 zawsze, gdy obrót się odbył albo został pominięty: także gdy zgłoszenie dostało
  FAIL, BLOCKED, CANCELLED albo INFRA, gdy kolejka jest pusta i gdy inny obrót trwa.
- Ile kroków robi jeden obrót, wybiera koder; testy obracają kolejkę do skutku (do 8 obrotów na przejście).
  Zgłoszenie czekające na wynik testów ma stan `VERIFYING` najpóźniej po trzech obrotach.
- Obrót zajmuje się wyłącznie najstarszym zgłoszeniem w stanie niekońcowym; młodsze czekają w `QUEUED` i kolejka nie
  woła dla nich `gh pr merge` ani update-branch. Zgłoszenia w stanie końcowym nie są ruszane nigdy więcej.
- O zieleni decyduje wyłącznie sprawdzenie „testy / testy” na bieżącej głowie. Brak tego sprawdzenia albo nieudany
  odczyt = nie scalamy (zgłoszenie zostaje w stanie niekońcowym); inne zielone sprawdzenia się nie liczą.
- Błąd przejściowy: wywołanie `gh` z kodem ≠ 0 (poza `gh pr merge`). Obrót z takim błędem zostawia stan bez zmiany
  i dolicza jedną próbę; obrót bez błędu zeruje licznik. Piąty obrót z błędem z rzędu daje `INFRA`, czwarty jeszcze nie.
- Jeden obrót naraz: blokada pliku w katalogu stanu, zakładana bez czekania, tak jak `automat/blokada.py` (`flock`).
  Musi działać także między dwoma wywołaniami `main` w jednym procesie, więc nie `lockf` (ten w obrębie procesu nie
  odmawia). Drugi obrót wraca z kodem 0 i nie woła `gh` ani razu.

Numery skutków: K07 szkic/zamknięty → BLOCKED, K08 inna głowa → CANCELLED, K09 testy w toku → VERIFYING,
K10 czerwone → FAIL, K15 pięć błędów z rzędu → INFRA, K16 jeden obrót naraz, K17 najstarsze niezakończone,
K18 stany końcowe. K11-K14 i K19 są w `test_kolejka_scalanie.py`.
"""

import unittest

from atrapa_gh import AtrapaGh
from pomoc_potok import KONCOWE, Stanowisko


class TestOdmowy(unittest.TestCase):
    def test_k07_szkic_dostaje_blocked_z_powodem(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, szkic=True)
        s.zglos(7)
        w = s.obracaj_do(7, "BLOCKED")
        self.assertTrue(
            str(w.get("reason") or "").strip(), "BLOCKED ma mieć powód w polu reason"
        )
        self.assertEqual(s.gh.scalenia(), [])

    def test_k07_zamkniety_pr_dostaje_blocked_z_powodem(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, stan="CLOSED")
        s.zglos(7)
        w = s.obracaj_do(7, "BLOCKED")
        self.assertTrue(str(w.get("reason") or "").strip())
        self.assertEqual(s.gh.scalenia(), [])

    def test_k08_glowa_inna_niz_zgloszona_daje_cancelled(self):
        s = Stanowisko(self)
        zgloszona = s.gh.dodaj_pr(7)
        s.zglos(7)
        s.gh.nowa_glowa(7, testy="zielone")  # autor dopchnął commit po zgłoszeniu
        w = s.obracaj_do(7, "CANCELLED")
        self.assertEqual(w["head"], zgloszona)
        self.assertEqual(
            s.gh.scalenia(), [], "nie scalamy wersji, której nikt nie zgłosił"
        )
        self.assertEqual(s.gh.pr[7]["state"], "OPEN")


class TestCzekanieNaTesty(unittest.TestCase):
    def test_k09_testy_w_toku_zgloszenie_czeka_w_verifying(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="w toku")
        s.zglos(7)
        s.obroty(3)
        self.assertEqual(s.wiersz(7)["state"], "VERIFYING")
        s.obroty(2)
        self.assertEqual(s.wiersz(7)["state"], "VERIFYING")
        self.assertEqual(s.gh.scalenia(), [])

    def test_k09_po_zazielenieniu_czekajace_zgloszenie_idzie_dalej(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="w toku")
        s.zglos(7)
        s.obroty(3)
        s.gh.testy[s.gh.pr[7]["head"]] = "zielone"
        s.obracaj_do(7, "MERGED")

    def test_k10_czerwone_testy_daja_fail_bez_scalenia(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="czerwone")
        s.zglos(7)
        s.obracaj_do(7, "FAIL")
        self.assertEqual(s.gh.scalenia(), [])
        self.assertEqual(s.gh.pr[7]["state"], "OPEN")

    def test_k09_brak_sprawdzenia_testow_nie_jest_zielenia(self):
        """Na głowie jest tylko inne zielone sprawdzenie; „testy / testy” jeszcze nie wystartowały."""
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy=None)
        s.zglos(7)
        s.obroty(4)
        self.assertEqual(s.gh.scalenia(), [])
        self.assertNotIn(s.wiersz(7)["state"], KONCOWE | {"MERGING"})
        self.assertEqual(s.gh.pr[7]["state"], "OPEN")


class TestBledySieci(unittest.TestCase):
    def test_k15_piaty_blad_gh_z_rzedu_daje_infra_czwarty_jeszcze_nie(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="w toku")
        s.zglos(7)
        s.gh.awaria = True
        s.obroty(4)
        self.assertNotIn(s.wiersz(7)["state"], KONCOWE)
        s.obroty(1)
        w = s.wiersz(7)
        self.assertEqual(w["state"], "INFRA")
        self.assertEqual(s.gh.scalenia(), [])

    def test_k15_udany_obrot_zeruje_licznik_bledow(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="w toku")
        s.zglos(7)
        for _ in range(2):
            s.gh.awaria = True
            s.obroty(4)
            s.gh.awaria = False
            s.obroty(1)
        self.assertNotIn(
            s.wiersz(7)["state"], KONCOWE, "osiem błędów, ale nigdy pięć z rzędu"
        )

    def test_k15_blad_gh_nie_zmienia_stanu_i_nie_scala(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="zielone")
        s.zglos(7)
        s.gh.awaria = True
        s.obroty(2)
        self.assertEqual(s.wiersz(7)["state"], "QUEUED")
        self.assertEqual(s.gh.pr[7]["state"], "OPEN")
        s.gh.awaria = False
        s.obracaj_do(7, "MERGED")


class TestKolejnosc(unittest.TestCase):
    def test_k16_drugi_obrot_w_trakcie_pierwszego_konczy_bez_pracy(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="w toku")
        s.zglos(7)
        druga = AtrapaGh()
        druga.pr, druga.commity, druga.testy = s.gh.pr, s.gh.commity, s.gh.testy
        wynik = []
        s.gh.w_trakcie = lambda: wynik.append(s.polecenie("przetworz", gh=druga)[0])
        s.obroty(1)
        self.assertEqual(
            wynik,
            [0],
            "drugi obrót ma wystartować w środku pierwszego i wrócić z kodem 0",
        )
        self.assertEqual(druga.gh(), [], "drugi obrót nie robi żadnej pracy")
        self.assertEqual(druga.nieznane, [])
        self.assertTrue(s.gh.gh(), "pierwszy obrót pracował normalnie")
        s.obroty(3)  # po zakończeniu pierwszego blokada jest wolna, praca idzie dalej
        self.assertEqual(s.wiersz(7)["state"], "VERIFYING")

    def test_k17_mlodsze_zgloszenie_czeka_az_starsze_sie_zakonczy(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="w toku")
        s.gh.dodaj_pr(8, testy="zielone")
        s.zglos(7)
        s.zglos(8)
        s.obroty(4)
        self.assertEqual(s.wiersz(8)["state"], "QUEUED")
        self.assertEqual(s.gh.scalenia(), [])
        s.gh.testy[s.gh.pr[7]["head"]] = "czerwone"
        s.obracaj_do(7, "FAIL")
        s.obracaj_do(8, "MERGED")
        self.assertEqual(s.gh.pr[7]["state"], "OPEN")

    def test_k17_pusta_kolejka_obrot_konczy_sie_kodem_0(self):
        s = Stanowisko(self)
        s.obroty(2)
        self.assertEqual(s.lista(), [])
        self.assertEqual(s.gh.scalenia() + s.gh.wydania(), [])

    def test_k18_stan_koncowy_nie_jest_ruszany_przy_kolejnych_obrotach(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="czerwone")
        s.zglos(7)
        s.obracaj_do(7, "FAIL")
        s.gh.testy[s.gh.pr[7]["head"]] = (
            "zielone"  # ktoś puścił testy jeszcze raz; zgłoszenie już zamknięte
        )
        s.obroty(3)
        self.assertEqual(s.wiersz(7)["state"], "FAIL")
        self.assertEqual(s.gh.scalenia(), [])


if __name__ == "__main__":
    unittest.main()
