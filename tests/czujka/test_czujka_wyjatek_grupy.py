"""Wyjątek spoza Blokada/BladHttp w późniejszej grupie LinkedIna nie gubi ofert grup zakończonych sukcesem; Http zamienia HTTPException w BladHttp."""

import contextlib
import http.client
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from atrapy import TERAZ, AtrapaHttp, fx, kontekst
from czujka import uruchom
from czujka.http import BladHttp, Http
from pomoc_frazy import sprawdz
from czujka.zrodla import linkedin
from test_czujka_http import AtrapaOtworz

UST = sprawdz({"portale": {"linkedin": {"kolejnosc": ["g", "h"], "grupy": {"g": ["AI Consultant"], "h": ["Inna fraza"]}, "zapytan_naraz": 1}}}).portale["linkedin"]


def atrapa() -> AtrapaHttp:
    def lista(u, p, d):
        if p["keywords"] == "Inna fraza" and p.get("start") == 10:
            return http.client.IncompleteRead(b"")
        return fx("li-listing.html") if p.get("start") == 0 else ""

    return AtrapaHttp([(linkedin.BAZA_LISTING, lista), (linkedin.BAZA_OFERTA, fx("li-oferta.html"))])


class TestWyjatekWGrupie(unittest.TestCase):
    def test_oferty_pierwszej_grupy_zostaja_a_znacznik_drugiej_nie_idzie_do_przodu(self):
        k = kontekst(UST, atrapa())
        w = linkedin.zbierz(k)
        self.assertGreater(len(w.oferty), 0)
        self.assertTrue(w.przerwany)
        self.assertTrue(any("IncompleteRead" in b for b in w.bledy))
        grupy = k.stan["linkedin"]["grupy"]
        self.assertIn("g", grupy)
        self.assertNotIn("h", grupy)

    def test_uruchom_zapisuje_oferty_pierwszej_grupy_do_magazynu(self):
        wylaczone = ("pracuj", "himalayas", "jobicy", "remoteok", "nofluffjobs", "justjoin", "rocketjobs", "weworkremotely",
                     "workingnomads", "n8n_zlecenia", "euremotejobs", "remoterocketship")  # fmt: skip
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            sekcje = "".join(f"[portale.{n}]\nwlaczony = false\n" for n in wylaczone)
            (t / "c.toml").write_text(
                f'[magazyn]\nplik = "{t}/oferty.db"\n[stan]\nplik = "{t}/stan.json"\n[portale.linkedin]\nkolejnosc = ["g","h"]\n'
                f'zapytan_naraz = 1\n[portale.linkedin.grupy]\ng = ["AI Consultant"]\nh = ["Inna fraza"]\n' + sekcje
            )
            with contextlib.redirect_stdout(io.StringIO()):
                kod = uruchom.main(["--config", str(t / "c.toml")], teraz=TERAZ, http=atrapa())
            n = sqlite3.connect(t / "oferty.db").execute("select count(*) from oferty").fetchone()[0]
        self.assertEqual(kod, 2)
        self.assertGreater(n, 0)


class TestHttpException(unittest.TestCase):
    def test_incomplete_read_to_blad_http(self):
        http_, _ = Http(odstep_s=0, otworz=AtrapaOtworz(http.client.IncompleteRead(b"")), spij=lambda s: None, zegar=lambda: 0.0), None
        with self.assertRaises(BladHttp):
            http_.tekst("https://x.test/a")
        self.assertEqual(http_.licznik["bledy_http"], 1)


if __name__ == "__main__":
    unittest.main()
