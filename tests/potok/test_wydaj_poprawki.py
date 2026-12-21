"""Testy pobierania wydania po przeglądzie (`potok/wydaj.py`): kilka blokad naraz i dokończenie po błędzie.

UMOWA DLA KODERA (uzupełnia nagłówek `test_wydaj.py`; wszystko tam zapisane dalej obowiązuje):
- `--blokada PLIK` można podać WIELE razy (`--blokada a.lock --blokada b.lock`); jedna albo żadna działa jak dotąd.
  Wydanie rusza tylko wtedy, gdy uda się zająć WSZYSTKIE podane blokady (`automat.blokada.zajmij`, bez czekania).
  Zajęta którakolwiek, bez względu na kolejność podania → kod 0, HEAD bez zmian, żadnej linii w dzienniku, polecenie
  po wydaniu nie startuje. Po zakończeniu (także po „bez pracy”) wszystkie zajęte przez wydanie blokady są zwolnione.
- Blokady, której nie da się sprawdzić (pliku blokady nie można założyć ani otworzyć), nie wolno uznać za wolną:
  wynik to kod ≠ 0 albo wyjątek, HEAD bez zmian, żadnej linii `wdrozono`.
- Dokończenie: dziennik ma linię `blad <commit>` i nie ma `wdrozono <commit>`, a HEAD jest już na tym commicie (cel)
  → uruchomienie wykonuje polecenie `--po-wydaniu` i po jego sukcesie dopisuje `wdrozono <commit>`. Kolejne
  uruchomienie nic nie robi (kod 0, bez polecenia, bez nowej linii). Pusty dziennik i HEAD = cel → bez pracy (W01).

Numery skutków: W08 wiele blokad, W09 dokończenie po błędzie polecenia po wydaniu.
"""

import importlib
import sys
import unittest

from pomoc_potok import KORZEN, Repozytoria, TestZGitem, glowa, uruchom
from test_wydaj import RX_KONFIGURATORA, ZAPISZ_ARGUMENT


class PodstawaWydaj(TestZGitem):
    def setUp(self):
        super().setUp()
        self.assertTrue((KORZEN / "automat" / "blokada.py").exists())
        self.r = Repozytoria(self)
        self.dziennik = self.r.baza / "dziennik" / "wydania.log"
        self.dziennik.parent.mkdir()
        self.slad = self.r.baza / "slad.txt"
        self.cykl = self.r.baza / "stan" / "cykl.lock"
        self.potok = self.r.baza / "stan" / "potok.lock"

    def wydaj(self, *dodatkowe) -> int:
        return uruchom(
            "wydaj",
            ["--wydanie", self.r.wydanie, "--dziennik", self.dziennik, *dodatkowe],
        )[0]

    def po_wydaniu(self, tekst="uruchomione"):
        return ["--po-wydaniu", sys.executable, "-c", ZAPISZ_ARGUMENT, self.slad, tekst]

    def linie(self) -> list[str]:
        return (
            self.dziennik.read_text(encoding="utf-8").splitlines()
            if self.dziennik.exists()
            else []
        )

    def wdrozone(self) -> list[str]:
        return RX_KONFIGURATORA.findall("\n".join(self.linie()))

    def zajmij(self, plik):
        zamek = importlib.import_module("automat.blokada").zajmij(plik)
        self.assertIsNotNone(zamek, f"test nie zajął blokady {plik}")
        self.addCleanup(zamek.close)
        return zamek


class TestWieleBlokad(PodstawaWydaj):
    def _zajeta(self, zajeta, kolejnosc):
        przed = glowa(self.r.wydanie)
        nowy = self.r.wydaj_nowa_wersje()
        zamek = self.zajmij(zajeta)
        blokady = [x for plik in kolejnosc for x in ("--blokada", plik)]
        self.assertEqual(self.wydaj(*blokady, *self.po_wydaniu()), 0)
        self.assertEqual(
            glowa(self.r.wydanie), przed, "przy zajętej blokadzie kod się nie zmienia"
        )
        self.assertEqual(self.linie(), [])
        self.assertFalse(self.slad.exists())
        zamek.close()
        self.assertEqual(self.wydaj(*blokady, *self.po_wydaniu()), 0)
        self.assertEqual(glowa(self.r.wydanie), nowy)
        self.assertEqual(self.wdrozone(), [nowy])

    def test_w08_zajeta_druga_z_podanych_blokad_bez_pracy_a_po_zwolnieniu_wydanie(self):
        self._zajeta(self.potok, [self.cykl, self.potok])

    def test_w08_zajeta_pierwsza_z_podanych_blokad_bez_pracy_a_po_zwolnieniu_wydanie(
        self,
    ):
        self._zajeta(self.cykl, [self.cykl, self.potok])

    def test_w08_zajeta_srodkowa_z_trzech_blokad_bez_pracy(self):
        self._zajeta(
            self.potok, [self.cykl, self.potok, self.r.baza / "stan" / "c.lock"]
        )

    def test_w08_wszystkie_blokady_wolne_przewiniecie_i_blokady_zwolnione(self):
        nowy = self.r.wydaj_nowa_wersje()
        self.assertEqual(
            self.wydaj(
                "--blokada", self.cykl, "--blokada", self.potok, *self.po_wydaniu()
            ),
            0,
        )
        self.assertEqual(glowa(self.r.wydanie), nowy)
        self.assertEqual(self.wdrozone(), [nowy])
        self.assertTrue(self.slad.exists())
        self.zajmij(self.cykl)  # wydanie nie zostawia po sobie zajętych blokad
        self.zajmij(self.potok)

    def test_w08_po_bez_pracy_wolna_blokada_nie_zostaje_zajeta(self):
        self.r.wydaj_nowa_wersje()
        self.zajmij(self.potok)
        self.assertEqual(self.wydaj("--blokada", self.cykl, "--blokada", self.potok), 0)
        self.zajmij(self.cykl)

    def test_w08_jedna_blokada_dziala_jak_dotad(self):
        przed = glowa(self.r.wydanie)
        nowy = self.r.wydaj_nowa_wersje()
        zamek = self.zajmij(self.potok)
        self.assertEqual(self.wydaj("--blokada", self.potok), 0)
        self.assertEqual(glowa(self.r.wydanie), przed)
        zamek.close()
        self.assertEqual(self.wydaj("--blokada", self.potok), 0)
        self.assertEqual(glowa(self.r.wydanie), nowy)

    def _nie_do_sprawdzenia(self, zepsuta_pierwsza: bool):
        """Strażnik nie może zadziałać: katalogiem pliku blokady jest zwykły plik, więc blokady nie da się założyć."""
        przed = glowa(self.r.wydanie)
        self.r.wydaj_nowa_wersje()
        przeszkoda = self.r.baza / "przeszkoda"
        przeszkoda.write_text("to nie katalog\n", encoding="utf-8")
        kolejnosc = [przeszkoda / "x.lock", self.cykl]
        if not zepsuta_pierwsza:
            kolejnosc.reverse()
        blokady = [x for plik in kolejnosc for x in ("--blokada", plik)]
        try:
            kod = self.wydaj(*blokady, *self.po_wydaniu())
        except OSError:
            kod = 1
        self.assertNotEqual(kod, 0, "niesprawdzona blokada to błąd, nie zgoda")
        self.assertEqual(glowa(self.r.wydanie), przed)
        self.assertEqual(self.wdrozone(), [])
        self.assertFalse(self.slad.exists())

    def test_w08_pierwsza_blokada_nie_do_sprawdzenia_nie_liczy_sie_jako_wolna(self):
        self._nie_do_sprawdzenia(zepsuta_pierwsza=True)

    def test_w08_druga_blokada_nie_do_sprawdzenia_nie_liczy_sie_jako_wolna(self):
        self._nie_do_sprawdzenia(zepsuta_pierwsza=False)


class TestDokonczeniePoBledzie(PodstawaWydaj):
    def test_w09_po_bledzie_polecenia_kolejne_uruchomienie_konczy_wydanie_a_trzecie_nic_nie_robi(
        self,
    ):
        nowy = self.r.wydaj_nowa_wersje()
        kod = self.wydaj(
            "--po-wydaniu", sys.executable, "-c", "import sys; sys.exit(3)"
        )
        self.assertNotEqual(kod, 0)
        self.assertEqual(
            glowa(self.r.wydanie), nowy, "kod już przewinięty, padł restart"
        )
        self.assertEqual(self.wdrozone(), [])
        self.assertEqual(self.wydaj(*self.po_wydaniu("drugie")), 0)
        self.assertEqual(self.slad.read_text(encoding="utf-8"), "drugie")
        self.assertEqual(self.wdrozone(), [nowy])
        linie = self.linie()
        self.assertTrue(linie[0].startswith(f"blad {nowy}"))
        self.assertEqual(len(linie), 2)
        self.slad.unlink()
        self.assertEqual(self.wydaj(*self.po_wydaniu("trzecie")), 0)
        self.assertFalse(self.slad.exists(), "po wdrozono polecenie już nie startuje")
        self.assertEqual(self.linie(), linie)

    def test_w09_linia_blad_w_dzienniku_i_head_na_celu_polecenie_rusza(self):
        cel = glowa(self.r.wydanie)
        self.dziennik.write_text(
            f"blad {cel} 2026-01-01T10:00:00+00:00 polecenie po wydaniu skończyło kodem 3\n",
            encoding="utf-8",
        )
        self.assertEqual(self.wydaj(*self.po_wydaniu()), 0)
        self.assertTrue(self.slad.exists())
        self.assertEqual(self.wdrozone(), [cel])
        self.assertEqual(glowa(self.r.wydanie), cel)

    def test_w09_dokonczenie_ktore_znow_pada_zostaje_do_nastepnego_razu(self):
        nowy = self.r.wydaj_nowa_wersje()
        pada = ["--po-wydaniu", sys.executable, "-c", "import sys; sys.exit(3)"]
        self.assertNotEqual(self.wydaj(*pada), 0)
        self.assertNotEqual(self.wydaj(*pada), 0)
        self.assertEqual(self.wdrozone(), [])
        self.assertEqual(self.wydaj(*self.po_wydaniu()), 0)
        self.assertEqual(self.wdrozone(), [nowy])

    def test_w09_blad_innego_commita_nie_uruchamia_polecenia(self):
        """Linia `blad` dotyczy starszej wersji; HEAD = cel i nie ma dla niego błędu → bez pracy, jak w W01."""
        self.dziennik.write_text(
            f"blad {'a' * 40} 2026-01-01T10:00:00+00:00 opis\n", encoding="utf-8"
        )
        self.assertEqual(self.wydaj(*self.po_wydaniu()), 0)
        self.assertFalse(self.slad.exists())
        self.assertEqual(self.wdrozone(), [])

    def test_w09_dokonczenie_czeka_gdy_blokada_zajeta(self):
        nowy = self.r.wydaj_nowa_wersje()
        self.assertNotEqual(
            self.wydaj("--po-wydaniu", sys.executable, "-c", "import sys; sys.exit(3)"),
            0,
        )
        zamek = self.zajmij(self.potok)
        blokady = ["--blokada", self.cykl, "--blokada", self.potok]
        self.assertEqual(self.wydaj(*blokady, *self.po_wydaniu()), 0)
        self.assertFalse(
            self.slad.exists(), "restart nie rusza w trakcie cudzego biegu"
        )
        self.assertEqual(self.wdrozone(), [])
        zamek.close()
        self.assertEqual(self.wydaj(*blokady, *self.po_wydaniu()), 0)
        self.assertEqual(self.wdrozone(), [nowy])


if __name__ == "__main__":
    unittest.main()
