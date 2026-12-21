"""Testy adaptera kolejki scaleń, część 1: tożsamość (`projekt`), lista (`list`) i przyjmowanie zgłoszeń (`submit`).

UMOWA DLA KODERA (`potok/kolejka.py`; wywołania `gh`/`git` opisuje `atrapa_gh.py`, wspólne zasady `pomoc_potok.py`):
- `main(argv, wykonaj=..., stdin=..., stdout=...) -> int`; `argv` = `["--stan", KATALOG, <polecenie>]`. Katalog stanu
  może jeszcze nie istnieć: kolejka go zakłada. Stan przeżywa między wywołaniami (każde polecenie to osobny proces).
- Repozytorium `właściciel/nazwa` pochodzi z `git remote get-url origin` (przez `wykonaj`): ostatnie dwa człony adresu
  bez końcówki `.git`, dla adresów `https://host/w/n.git` i `git@host:w/n.git`. Gdy git nie poda origin: kod ≠ 0 i żadnego
  JSON-u z polem `repo` na stdout.
- `projekt` → stdout: obiekt JSON `{"repo": "właściciel/nazwa"}`, kod 0, także przy pustej kolejce.
- `list` → stdout: LISTA JSON (pusta kolejka to `[]`), kod 0. Każde zgłoszenie ma `pr` (liczba całkowita), `head`
  (commit zgłoszony, nigdy głowa po aktualizacji) i `state`. Pola dodatkowe, których nazw testy używają:
  `updated_head` (głowa po aktualizacji gałęzi), `merge_commit` (commit scalenia), `reason` (powód dla BLOCKED, FAIL,
  CANCELLED, INFRA; niepusty tekst), `release_requested` (true po zleceniu wydania).
- `submit` → czyta ze stdin jeden obiekt JSON `{repo, pr, head, review, authorization, requested_by}`. Kod 0 = zgłoszenie
  jest w kolejce (nowe dostaje `QUEUED`; powtórka tej samej trójki repo+pr+head nie dodaje wiersza). Kod ≠ 0 i brak
  zapisu: inne `repo` niż origin, puste wejście, wejście niebędące obiektem JSON, brak `pr` albo `head`.
  `submit` nie woła `gh` ani razu (wraca szybko; scalaniem zajmuje się `przetworz`).

Numery skutków w nazwach testów: K01-K06 to punkty `projekt`, `list`, `submit` ze zlecenia; K07-K20 są w
`test_kolejka_obrot.py` i `test_kolejka_scalanie.py`.
"""

import json
import subprocess
import sys
import unittest

from atrapa_gh import AtrapaGh, sha
from pomoc_potok import KORZEN, Stanowisko, katalog_tymczasowy


class TestProjektILista(unittest.TestCase):
    def test_k01_projekt_podaje_repo_z_origin_takze_przy_pustej_kolejce(self):
        s = Stanowisko(self)
        kod, tekst = s.polecenie("projekt")
        self.assertEqual(kod, 0)
        self.assertEqual(json.loads(tekst), {"repo": "przyklad/aplikacja"})

    def test_k01_projekt_rozumie_adres_ssh(self):
        s = Stanowisko(
            self,
            AtrapaGh(repo="inny/projekt", adres="git@" + "github.com:inny/projekt.git"),
        )
        kod, tekst = s.polecenie("projekt")
        self.assertEqual(kod, 0)
        self.assertEqual(json.loads(tekst)["repo"], "inny/projekt")

    def test_k01_projekt_bez_origin_konczy_sie_bledem_a_nie_zmyslonym_repo(self):
        s = Stanowisko(self)
        s.gh.brak_origin = True
        kod, tekst = s.polecenie("projekt")
        self.assertNotEqual(kod, 0)
        self.assertNotIn('"repo"', tekst)

    def test_k02_lista_pustej_kolejki_to_pusta_lista_json(self):
        s = Stanowisko(self)
        kod, tekst = s.polecenie("list")
        self.assertEqual(kod, 0)
        self.assertEqual(json.loads(tekst), [])

    def test_k02_zgloszenie_na_liscie_ma_pr_head_i_state(self):
        s = Stanowisko(self)
        glowa = s.gh.dodaj_pr(7)
        self.assertEqual(s.zglos(7), 0)
        (z,) = s.lista()
        self.assertIs(type(z["pr"]), int)
        self.assertEqual((z["pr"], z["head"], z["state"]), (7, glowa, "QUEUED"))

    @unittest.skipUnless((KORZEN / ".git").exists(), "brak repozytorium git")
    def test_k01_k02_prawdziwy_program_w_korzeniu_repo(self):
        """Tak woła go wspólny potok: `python3 potok/kolejka.py --stan KATALOG projekt|list`, cwd = korzeń repo."""
        stan = katalog_tymczasowy(self) / "stan"
        origin = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=KORZEN,
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        if not origin:
            self.skipTest("repozytorium bez origin")
        oczekiwane = "/".join(
            origin.removesuffix(".git").replace(":", "/").split("/")[-2:]
        )

        def program(polecenie):
            return subprocess.run(
                [sys.executable, "potok/kolejka.py", "--stan", str(stan), polecenie],
                cwd=KORZEN,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )

        projekt = program("projekt")
        self.assertEqual(projekt.returncode, 0, projekt.stderr)
        self.assertEqual(json.loads(projekt.stdout), {"repo": oczekiwane})
        lista = program("list")
        self.assertEqual(lista.returncode, 0, lista.stderr)
        self.assertEqual(json.loads(lista.stdout), [])


class TestSubmit(unittest.TestCase):
    def test_k03_inne_repo_niz_origin_to_odmowa_bez_zapisu(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7)
        self.assertNotEqual(s.zglos(7, repo="obcy/projekt"), 0)
        self.assertEqual(s.lista(), [])

    def test_k04_to_samo_zgloszenie_drugi_raz_nie_dodaje_wiersza(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7)
        self.assertEqual(s.zglos(7), 0)
        self.assertEqual(s.zglos(7), 0)
        self.assertEqual(len(s.lista()), 1)

    def test_k04_powtorka_nie_cofa_stanu_zgloszenia_w_toku(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7, testy="czerwone")
        s.zglos(7)
        s.obracaj_do(7, "FAIL")
        self.assertEqual(s.zglos(7), 0)
        self.assertEqual([z["state"] for z in s.lista()], ["FAIL"])

    def test_k04_ten_sam_pr_z_inna_glowa_to_osobne_zgloszenie(self):
        s = Stanowisko(self)
        pierwsza = s.gh.dodaj_pr(7)
        s.zglos(7)
        druga = s.gh.nowa_glowa(7)
        self.assertEqual(s.zglos(7), 0)
        self.assertEqual(
            sorted(z["head"] for z in s.lista()), sorted([pierwsza, druga])
        )

    def test_k05_nowe_zgloszenie_dostaje_stan_queued(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7)
        s.zglos(7)
        self.assertEqual(s.wiersz(7)["state"], "QUEUED")

    def test_k06_submit_wraca_szybko_nie_wola_gh_i_niczego_nie_scala(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7)
        self.assertEqual(s.zglos(7), 0)
        self.assertEqual(s.gh.gh(), [], "submit nie rozmawia z GitHubem")
        self.assertEqual(s.gh.pr[7]["state"], "OPEN")

    def test_k03_puste_albo_zepsute_wejscie_to_blad_bez_zapisu(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7)
        bez_glowy = json.dumps(
            {"repo": s.gh.repo, "pr": 7, "requested_by": "druzyna-testowa"}
        )
        bez_pr = json.dumps(
            {
                "repo": s.gh.repo,
                "head": sha("cokolwiek"),
                "requested_by": "druzyna-testowa",
            }
        )
        for wejscie in ("", "to nie jest json", "[]", bez_glowy, bez_pr):
            with self.subTest(wejscie=wejscie):
                kod, _ = s.polecenie("submit", wejscie=wejscie)
                self.assertNotEqual(kod, 0)
                self.assertEqual(s.lista(), [])

    def test_k03_submit_bez_origin_odmawia_zamiast_przyjac_w_ciemno(self):
        s = Stanowisko(self)
        s.gh.dodaj_pr(7)
        s.gh.brak_origin = True
        self.assertNotEqual(s.zglos(7), 0)
        s.gh.brak_origin = False
        self.assertEqual(s.lista(), [])


if __name__ == "__main__":
    unittest.main()
