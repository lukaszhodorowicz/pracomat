"""Testy adaptera kolejki scaleń, część 3: aktualizacja gałęzi, scalenie, zlecenie wydania.

UMOWA DLA KODERA (`potok/kolejka.py przetworz`; uzupełnia nagłówki `test_kolejka_obrot.py` i `atrapa_gh.py`):
- Gałąź nieaktualna (czubek main nie jest przodkiem głowy) → kolejka woła update-branch dokładnie raz dla danej głowy,
  czyta nową głowę PR i jej rodziców (`gh api repos/<repo>/commits/<sha>`). Przyjmuje ją tylko wtedy, gdy rodziców jest
  dokładnie dwóch: zgłoszony `head` i bieżący czubek main (w dowolnej kolejności). Wtedy zapisuje ją w `updated_head`,
  a `head` na liście zostaje zgłoszony. Każdy inny commit po aktualizacji → `BLOCKED` z powodem, bez scalenia.
- Po przyjętej aktualizacji liczą się testy NOWEJ głowy; dopóki nie są zielone, stan to `VERIFYING`
  (najpóźniej po pięciu obrotach od zgłoszenia nieaktualnego PR aktualizacja jest zrobiona i przyjęta).
  Głowa PR inna niż `head` i inna niż `updated_head` → `CANCELLED`.
- Scalenie: `gh pr merge <nr> --merge --match-head-commit <bieżąca przyjęta głowa>`; po nim odczyt PR i stan `MERGED`
  z `merge_commit` = `mergeCommit.oid`. Stanu `MERGING` testy nie muszą zobaczyć (obrót może przejść przez niego od razu).
- Polecenie scalenia z kodem ≠ 0 nie przesądza wyniku: przed każdym kolejnym `gh pr merge` kolejka czyta stan PR
  (`gh pr view`). PR scalony → `MERGED` bez drugiego scalenia; nie scalony → zgłoszenie zostaje w stanie niekońcowym
  i kolejny obrót próbuje znowu. Na jeden obrót przypada najwyżej jedno `gh pr merge`.
- Wydanie: po `MERGED` jedno wywołanie `gh workflow run wypusc.yml --ref main -f commit=<merge_commit>` na zgłoszenie
  (argument z commitem zawiera tekst `commit=<pełny commit>`), potem `release_requested` = true. Kolejne obroty go nie
  powtarzają. Zgłoszenie bez scalenia nie zleca wydania.

Numery skutków: K11 aktualizacja gałęzi i przyjęcie tylko scalenia o dwóch rodzicach, K12 scalenie z
`--match-head-commit` i `MERGED` z commitem scalenia, K13 scalenie nie jest powtarzane na ślepo, K14 wydanie zlecone
dokładnie raz, K19 `list` pokazuje głowę zgłoszoną.
"""

import itertools
import unittest

from pomoc_potok import KONCOWE, Stanowisko


def nieaktualny_pr(test, nr=7, po_aktualizacji="w toku", tryb="scalenie"):
    """Zgłoszony zielony PR, po którym main poszedł do przodu; zwraca (stanowisko, zgłoszona głowa)."""
    s = Stanowisko(test)
    zgloszona = s.gh.dodaj_pr(nr, testy="zielone")
    s.zglos(nr)
    s.gh.przesun_main()
    s.gh.testy_po_aktualizacji = po_aktualizacji
    s.gh.aktualizacja = tryb
    return s, zgloszona


class TestAktualizacjaGalezi(unittest.TestCase):
    def test_k11_nieaktualna_galaz_kolejka_sama_aktualizuje_i_czeka_na_testy_nowej_glowy(
        self,
    ):
        s, zgloszona = nieaktualny_pr(self)
        s.obroty(5)
        self.assertEqual(
            len(s.gh.aktualizacje()), 1, "aktualizacja gałęzi wołana dokładnie raz"
        )
        nowa = s.gh.pr[7]["head"]
        self.assertNotEqual(nowa, zgloszona)
        w = s.wiersz(7)
        self.assertEqual(w["state"], "VERIFYING")
        self.assertEqual(w.get("updated_head"), nowa)
        self.assertEqual(
            s.gh.scalenia(),
            [],
            "stara zieleń nie wystarcza: testy nowej głowy są w toku",
        )

    def test_k11_po_zielonych_testach_nowej_glowy_scala_wlasnie_ja(self):
        s, _ = nieaktualny_pr(self)
        s.obroty(5)
        nowa = s.gh.pr[7]["head"]
        s.gh.testy[nowa] = "zielone"
        s.obracaj_do(7, "MERGED")
        (scalenie,) = s.gh.scalenia()
        self.assertEqual(scalenie[scalenie.index("--match-head-commit") + 1], nowa)

    def test_k11_czerwone_testy_nowej_glowy_daja_fail(self):
        s, _ = nieaktualny_pr(self, po_aktualizacji="czerwone")
        s.obracaj_do(7, "FAIL")
        self.assertEqual(s.gh.scalenia(), [])

    def test_k11_zwykly_commit_zamiast_scalenia_daje_blocked(self):
        s, _ = nieaktualny_pr(self, po_aktualizacji="zielone", tryb="zwykly-commit")
        w = s.obracaj_do(7, "BLOCKED")
        self.assertTrue(str(w.get("reason") or "").strip())
        self.assertEqual(s.gh.scalenia(), [])
        self.assertEqual(s.gh.pr[7]["state"], "OPEN")

    def test_k11_scalenie_z_obcym_rodzicem_zamiast_zgloszonej_glowy_daje_blocked(self):
        s, _ = nieaktualny_pr(self, po_aktualizacji="zielone", tryb="obcy-rodzic")
        s.obracaj_do(7, "BLOCKED")
        self.assertEqual(s.gh.scalenia(), [])
        self.assertEqual(s.gh.pr[7]["state"], "OPEN")

    def test_k08_glowa_zmieniona_po_przyjetej_aktualizacji_daje_cancelled(self):
        s, _ = nieaktualny_pr(self)
        s.obroty(5)
        s.gh.nowa_glowa(7, testy="zielone")  # commit dopchnięty już po aktualizacji
        s.obracaj_do(7, "CANCELLED")
        self.assertEqual(s.gh.scalenia(), [])

    def test_k19_lista_pokazuje_glowe_zgloszona_takze_po_aktualizacji_i_scaleniu(self):
        s, zgloszona = nieaktualny_pr(self, po_aktualizacji="zielone")
        s.obroty(2)
        self.assertEqual(s.wiersz(7)["head"], zgloszona)
        w = s.obracaj_do(7, "MERGED")
        self.assertEqual(w["head"], zgloszona)
        self.assertNotEqual(w.get("updated_head"), zgloszona)


class TestScalenie(unittest.TestCase):
    def test_k12_zielony_i_aktualny_pr_scalany_z_match_head_commit(self):
        s = Stanowisko(self)
        glowa = s.gh.dodaj_pr(7, testy="zielone")
        s.zglos(7)
        w = s.obracaj_do(7, "MERGED")
        (scalenie,) = s.gh.scalenia()
        self.assertIn("--merge", scalenie)
        self.assertEqual(scalenie[scalenie.index("--match-head-commit") + 1], glowa)
        self.assertEqual(
            s.gh.aktualizacje(), [], "aktualnej gałęzi nie trzeba aktualizować"
        )
        self.assertEqual(s.gh.pr[7]["state"], "MERGED")
        self.assertEqual(w.get("merge_commit"), s.gh.pr[7]["merge"])

    def test_k13_blad_scalenia_bez_scalenia_wraca_do_kolejki_i_nie_ponawia_na_slepo(
        self,
    ):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="zielone")
        s.zglos(7)
        s.gh.scalenie = "blad"
        s.obroty(4)
        self.assertNotIn(s.wiersz(7)["state"], KONCOWE)
        self.assertEqual(s.gh.pr[7]["state"], "OPEN")
        proby = [i for i, a in enumerate(s.gh.wywolania) if a in s.gh.scalenia()]
        self.assertTrue(proby, "kolejka miała spróbować scalić")
        self.assertLessEqual(len(proby), 4, "najwyżej jedno scalenie na obrót")
        for poprzednia, nastepna in itertools.pairwise(proby):
            miedzy = s.gh.wywolania[poprzednia + 1 : nastepna]
            self.assertTrue(
                any(a[0] == "gh" and "pr" in a and "view" in a for a in miedzy),
                "przed ponownym scaleniem kolejka czyta stan PR",
            )
        s.gh.scalenie = "ok"
        w = s.obracaj_do(7, "MERGED")
        self.assertEqual(w.get("merge_commit"), s.gh.pr[7]["merge"])

    def test_k13_blad_polecenia_przy_scalonym_pr_konczy_sie_merged_bez_drugiego_scalenia(
        self,
    ):
        """Odpowiedź zginęła po drodze: GitHub scalił, a polecenie zwróciło błąd."""
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="zielone")
        s.zglos(7)
        s.gh.scalenie = "blad-ale-scalone"
        w = s.obracaj_do(7, "MERGED")
        self.assertEqual(len(s.gh.scalenia()), 1)
        self.assertEqual(w.get("merge_commit"), s.gh.pr[7]["merge"])
        s.obroty(2)
        self.assertEqual(len(s.gh.scalenia()), 1)
        self.assertEqual(
            len(s.gh.wydania()),
            1,
            "wydanie zlecone także po scaleniu wykrytym odczytem",
        )


class TestWydanie(unittest.TestCase):
    def test_k14_po_merged_wydanie_zlecone_dokladnie_raz_z_commitem_scalenia(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="zielone")
        s.zglos(7)
        s.obracaj_do(7, "MERGED")
        s.obroty(3)
        (wydanie,) = s.gh.wydania()
        self.assertIn("wypusc.yml", wydanie)
        self.assertEqual(wydanie[wydanie.index("--ref") + 1], "main")
        self.assertTrue(
            any(x.endswith("commit=" + s.gh.pr[7]["merge"]) for x in wydanie),
            f"brak commit=<commit scalenia> w {wydanie}",
        )
        self.assertIs(s.wiersz(7).get("release_requested"), True)

    def test_k14_bez_scalenia_nie_ma_wydania(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="czerwone")
        s.gh.dodaj_pr(8, szkic=True)
        s.zglos(7)
        s.zglos(8)
        s.obracaj_do(7, "FAIL")
        s.obracaj_do(8, "BLOCKED")
        s.obroty(2)
        self.assertEqual(s.gh.wydania(), [])
        self.assertFalse(s.wiersz(7).get("release_requested"))

    def test_k14_dwa_zgloszenia_po_kolei_kazde_scalone_i_wydane_raz(self):
        """Pełna droga: drugi PR po scaleniu pierwszego jest nieaktualny, więc przechodzi przez aktualizację."""
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="zielone")
        s.gh.dodaj_pr(8, testy="zielone")
        s.gh.testy_po_aktualizacji = "zielone"
        s.zglos(7)
        s.zglos(8)
        s.obracaj_do(7, "MERGED")
        s.obracaj_do(8, "MERGED", limit=12)
        s.obroty(2)
        commity = [
            next(x.split("commit=")[1] for x in a if "commit=" in x)
            for a in s.gh.wydania()
        ]
        self.assertEqual(commity, [s.gh.pr[7]["merge"], s.gh.pr[8]["merge"]])
        self.assertEqual(len(s.gh.aktualizacje()), 1)
        self.assertEqual(len(s.gh.scalenia()), 2)


if __name__ == "__main__":
    unittest.main()
