"""Testy kolejki scaleń po przeglądzie: pominięte testy, zgubiona odpowiedź, ponowione wydanie, druga aktualizacja.

UMOWA DLA KODERA (`potok/kolejka.py przetworz`; uzupełnia nagłówki `test_kolejka_obrot.py`, `test_kolejka_scalanie.py`,
`atrapa_gh.py` i `atrapa_gh_poprawki.py` — w tym ostatnim kształt odpowiedzi z wieloma przebiegami i programowane błędy):

P1. Sprawdzenie „testy / testy” w stanie `completed` z wynikiem `skipped`, `cancelled` albo `neutral` nie jest wynikiem
    testów: zgłoszenie zostaje w stanie niekońcowym (`VERIFYING` albo `QUEUED`), kolejka nie woła `gh pr merge`.
    (PR był szkicem, więc jego głowa ma pominięte „testy / testy”; po `gh pr ready` właściwy przebieg dochodzi później.)
P2. Gdy na głowie jest kilka przebiegów, rozstrzyga najnowszy ROZSTRZYGNIĘTY (`success`, `failure`, `timed_out`)
    wg `completed_at`; kolejność na liście i `id` nic nie znaczą. `success` → scalenie; `failure` i `timed_out` → `FAIL`.
    Pominięte, anulowane i neutralne nie liczą się, także gdy są nowsze od rozstrzygniętego.
P3. update-branch wykonał się po stronie GitHuba, ale `gh` zwróciło kod ≠ 0: kolejne obroty czytają głowę PR, przyjmują
    ją, gdy jest scaleniem o dwóch rodzicach (zgłoszona głowa + czubek main), czekają na jej testy i scalają.
    Zgłoszenie nie dostaje `CANCELLED`. update-branch z błędem i BEZ zmiany głowy to zwykły błąd przejściowy.
P4. `gh workflow run` z kodem ≠ 0: zgłoszenie zostaje `MERGED` z `release_requested` false, następny obrót ponawia;
    po udanym zleceniu `release_requested` true i żadnych dalszych `workflow run`.
P5. Po przyjętej aktualizacji main rusza drugi raz: kolejka aktualizuje ponownie i przyjmuje głowę o rodzicach
    (poprzednio PRZYJĘTA głowa, nowy czubek main). Głowa o innym kształcie → `BLOCKED`, bez scalenia.
P6. PR scalony poza kolejką (stan `MERGED` już przy pierwszym obrocie) → `BLOCKED` z niepustym `reason`,
    bez `gh pr merge` i bez `gh workflow run`.
"""

import unittest

from atrapa_gh_poprawki import AtrapaGhPoprawki
from pomoc_potok import KONCOWE, Stanowisko

NIEKONCOWE_CZEKANIE = ("VERIFYING", "QUEUED")


def stanowisko(test) -> Stanowisko:
    return Stanowisko(test, gh=AtrapaGhPoprawki())


def pr_z_przebiegami(test, przebiegi, odwroc=False, nr=7):
    """Aktualny PR, którego głowa ma podane przebiegi „testy / testy”: lista (wynik, minuta zakończenia)."""
    s = stanowisko(test)
    glowa = s.gh.dodaj_pr(nr, testy=None)
    for wynik, minuta in przebiegi:
        s.gh.dodaj_przebieg(glowa, wynik, minuta)
    if odwroc:
        s.gh.odwroc_przebiegi()
    s.zglos(nr)
    return s, glowa


def nieaktualny(test, po_aktualizacji="w toku", nr=7):
    s = stanowisko(test)
    zgloszona = s.gh.dodaj_pr(nr, testy="zielone")
    s.zglos(nr)
    s.gh.przesun_main()
    s.gh.testy_po_aktualizacji = po_aktualizacji
    return s, zgloszona


class TestPrzebiegiTestow(unittest.TestCase):
    def _czeka_bez_scalenia(self, wynik):
        s, _ = pr_z_przebiegami(self, [(wynik, 0)])
        s.obroty(4)
        w = s.wiersz(7)
        self.assertIn(
            w["state"],
            NIEKONCOWE_CZEKANIE,
            f"przebieg {wynik} to nie wynik testów; powód: {w.get('reason')}",
        )
        self.assertEqual(s.gh.scalenia(), [])
        self.assertEqual(s.gh.pr[7]["state"], "OPEN")

    def test_p1_pominiete_testy_na_glowie_zgloszenie_czeka_bez_scalenia(self):
        self._czeka_bez_scalenia("skipped")

    def test_p1_anulowane_testy_na_glowie_zgloszenie_czeka_bez_scalenia(self):
        self._czeka_bez_scalenia("cancelled")

    def test_p1_neutralne_testy_na_glowie_zgloszenie_czeka_bez_scalenia(self):
        self._czeka_bez_scalenia("neutral")

    def test_p1_po_pominietych_dochodzi_zielony_przebieg_i_dopiero_wtedy_scalenie(self):
        """Droga z życia: szkic → `gh pr ready` → nowy przebieg pojawia się po kilku minutach."""
        s, glowa = pr_z_przebiegami(self, [("skipped", 0)])
        s.obroty(3)
        self.assertEqual(s.gh.scalenia(), [])
        s.gh.dodaj_przebieg(glowa, None, 5)
        s.obroty(2)
        self.assertEqual(s.gh.scalenia(), [], "nowy przebieg jeszcze trwa")
        self.assertIn(s.wiersz(7)["state"], NIEKONCOWE_CZEKANIE)
        s.gh.przebiegi[glowa][-1].update(
            status="completed",
            conclusion="success",
            completed_at="2026-01-01T10:09:30Z",
        )
        s.obracaj_do(7, "MERGED")

    def _wynik(self, przebiegi, oczekiwany):
        for odwroc in (False, True):
            with self.subTest(odwrocona_lista=odwroc):
                s, glowa = pr_z_przebiegami(self, przebiegi, odwroc=odwroc)
                s.obracaj_do(7, oczekiwany)
                if oczekiwany == "MERGED":
                    (scalenie,) = s.gh.scalenia()
                    self.assertEqual(
                        scalenie[scalenie.index("--match-head-commit") + 1], glowa
                    )
                else:
                    self.assertEqual(s.gh.scalenia(), [])

    def test_p2_starszy_pominiety_i_nowszy_zielony_scalenie(self):
        self._wynik([("skipped", 0), ("success", 5)], "MERGED")

    def test_p2_starszy_zielony_i_nowszy_czerwony_fail(self):
        self._wynik([("success", 0), ("failure", 5)], "FAIL")

    def test_p2_starszy_czerwony_i_nowszy_zielony_scalenie(self):
        self._wynik([("failure", 0), ("success", 5)], "MERGED")

    def test_p2_nowszy_pominiety_nie_przeslania_starszego_zielonego(self):
        self._wynik([("success", 0), ("skipped", 5)], "MERGED")

    def test_p2_nowszy_anulowany_nie_przeslania_starszego_czerwonego(self):
        self._wynik([("failure", 0), ("cancelled", 5)], "FAIL")

    def test_p2_przekroczony_czas_testow_daje_fail(self):
        self._wynik([("timed_out", 0)], "FAIL")
        self._wynik([("success", 0), ("timed_out", 5)], "FAIL")

    def test_p2_o_kolejnosci_decyduje_czas_zakonczenia_a_nie_startu(self):
        """Czerwony przebieg ruszył wcześniej, ale skończył się później niż zielony: liczy się `completed_at`."""
        for odwroc in (False, True):
            with self.subTest(odwrocona_lista=odwroc):
                s, glowa = pr_z_przebiegami(
                    self, [("failure", 9), ("success", 5)], odwroc=odwroc
                )
                for p in s.gh.przebiegi[glowa]:
                    if p["conclusion"] == "failure":
                        p["started_at"] = "2026-01-01T10:01:00Z"
                s.obracaj_do(7, "FAIL")
                self.assertEqual(s.gh.scalenia(), [])


class TestZgubionaOdpowiedzAktualizacji(unittest.TestCase):
    def test_p3_aktualizacja_wykonana_mimo_bledu_polecenia_nowa_glowa_przyjeta_i_scalona(
        self,
    ):
        s, zgloszona = nieaktualny(self)
        s.gh.aktualizacja_wynik = "blad-ale-wykonane"
        s.obroty(6)
        nowa = s.gh.pr[7]["head"]
        self.assertNotEqual(nowa, zgloszona, "atrapa miała wykonać aktualizację")
        self.assertEqual(s.gh.commity[nowa], [zgloszona, s.gh.main])
        w = s.wiersz(7)
        self.assertNotEqual(
            w["state"], "CANCELLED", "nową głowę zrobiła kolejka, nie autor"
        )
        self.assertEqual(w["state"], "VERIFYING", f"powód: {w.get('reason')}")
        self.assertEqual(w.get("updated_head"), nowa)
        self.assertEqual(s.gh.scalenia(), [], "testy nowej głowy jeszcze trwają")
        s.gh.aktualizacja_wynik = "ok"
        s.gh.testy[nowa] = "zielone"
        w = s.obracaj_do(7, "MERGED")
        (scalenie,) = s.gh.scalenia()
        self.assertEqual(scalenie[scalenie.index("--match-head-commit") + 1], nowa)
        self.assertEqual(s.gh.pr[7]["head"], nowa, "bez drugiego commita aktualizacji")
        self.assertEqual(w["head"], zgloszona)

    def test_p3_aktualizacja_z_bledem_bez_zmiany_glowy_to_blad_przejsciowy_do_ponowienia(
        self,
    ):
        s, zgloszona = nieaktualny(self, po_aktualizacji="zielone")
        s.gh.aktualizacja_wynik = "blad"
        s.obroty(3)
        w = s.wiersz(7)
        self.assertNotIn(w["state"], KONCOWE, f"powód: {w.get('reason')}")
        self.assertEqual(s.gh.pr[7]["head"], zgloszona)
        self.assertTrue(s.gh.aktualizacje(), "kolejka miała spróbować aktualizacji")
        self.assertEqual(s.gh.scalenia(), [])
        s.gh.aktualizacja_wynik = "ok"
        s.obracaj_do(7, "MERGED")
        self.assertEqual(s.gh.commity[s.gh.pr[7]["head"]][0], zgloszona)


class TestPonowioneWydanie(unittest.TestCase):
    def test_p4_nieudane_zlecenie_wydania_jest_ponawiane_a_po_sukcesie_juz_nie(self):
        s = stanowisko(self)
        s.gh.dodaj_pr(7, testy="zielone")
        s.zglos(7)
        s.gh.wydanie_bledy = 1
        s.obracaj_do(7, "MERGED")
        for _ in range(3):
            if s.gh.wydania():
                break
            s.obroty(1)
        self.assertEqual(len(s.gh.wydania()), 1, "pierwsza próba zlecenia wydania")
        w = s.wiersz(7)
        self.assertEqual(w["state"], "MERGED")
        self.assertIs(w.get("release_requested"), False)
        s.obroty(1)
        self.assertEqual(len(s.gh.wydania()), 2, "następny obrót ponawia zlecenie")
        self.assertEqual(len(s.gh.wydania_udane), 1)
        w = s.wiersz(7)
        self.assertEqual(w["state"], "MERGED")
        self.assertIs(w.get("release_requested"), True)
        self.assertTrue(
            any(x.endswith("commit=" + s.gh.pr[7]["merge"]) for x in s.gh.wydania()[-1])
        )
        s.obroty(3)
        self.assertEqual(
            len(s.gh.wydania()), 2, "po sukcesie wydania nie zlecamy znowu"
        )


class TestDrugaAktualizacja(unittest.TestCase):
    def _po_pierwszej_aktualizacji(self):
        s, zgloszona = nieaktualny(self)
        s.obroty(5)
        pierwsza = s.gh.pr[7]["head"]
        self.assertEqual(s.wiersz(7).get("updated_head"), pierwsza)
        s.gh.przesun_main()  # main rusza drugi raz, testy pierwszej aktualizacji jeszcze trwają
        s.gh.testy[pierwsza] = "zielone"
        return s, zgloszona, pierwsza

    def test_p5_main_rusza_drugi_raz_druga_aktualizacja_przyjeta_i_scalona(self):
        s, zgloszona, pierwsza = self._po_pierwszej_aktualizacji()
        s.gh.testy_po_aktualizacji = "zielone"
        w = s.obracaj_do(7, "MERGED", limit=12)
        druga = s.gh.pr[7]["head"]
        self.assertEqual(len(s.gh.aktualizacje()), 2)
        self.assertEqual(
            s.gh.commity[druga], [pierwsza, s.gh.commity[s.gh.pr[7]["merge"]][0]]
        )
        (scalenie,) = s.gh.scalenia()
        self.assertEqual(scalenie[scalenie.index("--match-head-commit") + 1], druga)
        self.assertEqual(w["head"], zgloszona)
        self.assertEqual(w.get("updated_head"), druga)

    def test_p5_druga_aktualizacja_czeka_na_testy_swojej_glowy(self):
        s, _, pierwsza = self._po_pierwszej_aktualizacji()
        s.gh.testy_po_aktualizacji = "w toku"
        s.obroty(6)
        self.assertNotEqual(s.gh.pr[7]["head"], pierwsza)
        self.assertEqual(s.wiersz(7)["state"], "VERIFYING")
        self.assertEqual(
            s.gh.scalenia(), [], "zieleń pierwszej aktualizacji nie wystarcza"
        )

    def _druga_o_zlym_ksztalcie(self, **ustawienia):
        s, zgloszona, pierwsza = self._po_pierwszej_aktualizacji()
        s.gh.testy_po_aktualizacji = "zielone"
        for pole, wartosc in ustawienia.items():
            setattr(s.gh, pole, zgloszona if wartosc == "ZGLOSZONA" else wartosc)
        w = s.obracaj_do(7, "BLOCKED", limit=12)
        self.assertTrue(str(w.get("reason") or "").strip())
        self.assertNotEqual(s.gh.pr[7]["head"], pierwsza)
        self.assertEqual(s.gh.scalenia(), [])
        self.assertEqual(s.gh.pr[7]["state"], "OPEN")

    def test_p5_druga_aktualizacja_zwyklym_commitem_daje_blocked(self):
        self._druga_o_zlym_ksztalcie(aktualizacja="zwykly-commit")

    def test_p5_druga_aktualizacja_z_obcym_rodzicem_daje_blocked(self):
        self._druga_o_zlym_ksztalcie(aktualizacja="obcy-rodzic")

    def test_p5_druga_aktualizacja_od_glowy_zgloszonej_zamiast_przyjetej_daje_blocked(
        self,
    ):
        """Scalenie (zgłoszona głowa + nowy main) gubi pierwszą aktualizację: to nie jest poprzednio przyjęta głowa."""
        self._druga_o_zlym_ksztalcie(aktualizacja_z_glowy="ZGLOSZONA")


class TestScalonyPozaKolejka(unittest.TestCase):
    def test_p6_pr_scalony_poza_kolejka_dostaje_blocked_i_nie_ma_wydania(self):
        s = stanowisko(self)
        glowa = s.gh.dodaj_pr(7, testy="zielone")
        s.zglos(7)
        # ktoś scalił PR ręcznie, zanim kolejka zrobiła pierwszy obrót
        s.gh.pr[7]["merge"] = s.gh.nowy_commit("scalenie-reczne", [s.gh.main, glowa])
        s.gh.pr[7]["state"], s.gh.main = "MERGED", s.gh.pr[7]["merge"]
        w = s.obracaj_do(7, "BLOCKED")
        self.assertTrue(
            str(w.get("reason") or "").strip(), "BLOCKED ma mieć powód w polu reason"
        )
        s.obroty(3)
        w = s.wiersz(7)
        self.assertEqual(w["state"], "BLOCKED")
        self.assertFalse(w.get("release_requested"))
        self.assertEqual(s.gh.scalenia(), [], "kolejka nie scalała")
        self.assertEqual(s.gh.wydania(), [], "wydania cudzego scalenia nie zlecamy")


if __name__ == "__main__":
    unittest.main()
