"""Cykl równoległy z atrapami portali, modeli i pisania CV: wspólne dla testów wyboru w trakcie cyklu."""

from __future__ import annotations

import datetime
import json
import re
import sqlite3
import threading
from types import SimpleNamespace

import pomoc  # noqa: F401 — ustawia sys.path na korzeń repozytorium
from automat import cykl, cykl_rownolegly, konfiguracja, potok_kolejnosc, stan as st, uruchom
from czujka.oferta import Wynik
from test_cykl_rownolegly import OPIS_OK, SterowanyZegar, _atrapy_modeli, _oferta_czujki, _przygotuj_srodowisko

CZEKAJ_S = 10  # tylko wykrycie zakleszczenia
PUNKTY = re.compile(r"Wymagany poziom (\d+) punktów")


def ogloszenie(job_id: str, procent: int, firma: str | None = None, tytul: str | None = None, portal: str = "himalayas") -> dict:
    """Oferta portalu, której atrapa oceny daje podany procent."""
    return _oferta_czujki(
        portal, job_id, tytul or f"Senior AI Product Manager {job_id}", firma or f"Firma {job_id}",
        opis=f"{OPIS_OK} Wymagany poziom {procent} punktów w teście zespołu.",
    )


class Swiat:
    """Jedna instalacja z atrapami: `ocen` i `pisz` można podmienić, `zdarzenia` trzyma kolejność pracy."""

    def __init__(self, tmp_path, *, poziom=2, kanaly=None, startowe=(), **ustawienia):
        self.kat, self.automat, self.czujka_toml, self.odsiew = _przygotuj_srodowisko(tmp_path)
        self.tmp = tmp_path
        tekst = self.automat.read_text(encoding="utf-8").replace("poziom = 1", f"poziom = {poziom}")
        kolejka = ustawienia.pop("kolejka", {})
        glowne = {"limit_cv_dziennie": 999, "przelom_dnia": '"23:59"', **ustawienia}
        tekst = "\n".join(f"{k} = {v}" for k, v in glowne.items()) + "\n" + tekst
        tekst += "\n[potok]\nmin_wolna_pamiec_mb = 1\nmax_obciazenie = 10000\n"
        if kolejka:
            tekst += "[kolejka]\n" + "\n".join(f"{k} = {v}" for k, v in kolejka.items()) + "\n"
        self.automat.write_text(tekst, encoding="utf-8")
        self.kon = konfiguracja.wczytaj(str(self.automat))
        self.zegar = SterowanyZegar(0.0)
        self.atrapy_stan, self.atrapy = _atrapy_modeli(self.zegar, kanal_wynik_map=kanaly or {})
        self._model_wymogi = self.atrapy["model_wymogi"]
        self.atrapy["model_wymogi"] = self._wymogi
        self.atrapy["ocen_wymogi"] = self._ocen
        self.zamek = threading.Lock()
        self.zdarzenia: list[tuple[str, object]] = []
        self.przed_ocena = lambda procent: None
        self.przy_pisaniu = lambda job_id: None
        self.pisane: list[str] = []
        self.w_trakcie: list[str] = []
        self.pisze_teraz = self.naraz = 0

    def zapisz_zdarzenie(self, *z) -> None:
        with self.zamek:
            self.zdarzenia.append(z)

    def _wymogi(self, prompt, model_pol, *, rozgrzewka=False):
        odp = self._model_wymogi(prompt, model_pol, rozgrzewka=rozgrzewka)
        if rozgrzewka:
            return odp
        tresc = json.loads(odp["content"])
        tresc["required_qualifications"] = [PUNKTY.search(prompt).group(0)]
        return {**odp, "content": json.dumps(tresc, ensure_ascii=False)}

    def _ocen(self, wymogi, *_a, **_kw):
        procent = next(int(m.group(1)) for w in wymogi if (m := PUNKTY.search(w["tekst"])))
        self.przed_ocena(procent)
        self.zapisz_zdarzenie("procent", procent)
        return {
            "procent": procent, "liczby": {"✅": len(wymogi), "⚠️": 0, "❌": 0, "⚪": 0},
            "oceny": [{"nr": i + 1, "koszyk": "Produkt AI", "ocena": "✅", "zdania": [1]} for i in range(len(wymogi))],
        }

    def stan(self) -> st.Stan:
        return st.Stan(self.kon["sciezki.stan_db"], self.kon.poziom, wyniki=self.kon["sciezki.wyniki"])

    def job_id(self, tab, wiersz) -> str:
        db = sqlite3.connect(self.kat / "oferty.db")
        try:
            return db.execute("SELECT job_id FROM oferty WHERE tab=? AND id=?", (tab, wiersz)).fetchone()[0]
        finally:
            db.close()

    def pisz(self, tab, wiersz) -> None:
        """Atrapa potoku: te same przejścia stanu i teczka co prawdziwe pisanie, bez modelu."""
        job = self.job_id(tab, wiersz)
        with self.zamek:
            self.pisze_teraz += 1
            self.naraz = max(self.naraz, self.pisze_teraz)
            self.pisane.append(job)
        self.zapisz_zdarzenie("cv", job)
        stan = self.stan()
        try:
            stan.przejdz(tab, wiersz, st.ZWIAD, "automat", "potok: start")
            self.przy_pisaniu(job)
            app = stan.aplikacja(tab, wiersz)
            from automat import teczka
            kat = teczka.zaloz(
                self.kat / "wyniki", {"tab": tab, "id": wiersz, "firma": app["firma"], "tytul": app["tytul"], "url": app["url"]},
                st.teraz(), datetime.date.today(),
            )
            (kat / "do-wysylki.json").write_text("{}", encoding="utf-8")
            stan.przejdz(tab, wiersz, st.CV_W_TOKU, "automat", f"teczka: {kat.name}")
            stan.przejdz(tab, wiersz, st.CV_GOTOWE, "automat", f"teczka: {kat.name}")
        finally:
            stan.zamknij()
            with self.zamek:
                self.pisze_teraz -= 1

    def _automat(self, c):
        def automat(polecenie, nazwa, _na_sucho_ok):
            if polecenie == "wybierz":
                dodatkowe = c.w_trakcie.argumenty_wyboru() if c.w_trakcie else []
                self.w_trakcie = list(self.pisane)
                return "ok", uruchom.main(["wybierz", "--config", str(self.automat), *dodatkowe]), ""
            if polecenie == "potok" and self.kon.poziom >= 2:
                stan = self.stan()
                try:
                    cele = [(a["tab"], a["wiersz"]) for a in potok_kolejnosc.wybrane_po_kolei(stan)]
                finally:
                    stan.zamknij()
                for cel in cele:
                    self.pisz(*cel)
            return "ok", 0, ""
        return automat

    def cykl(self, *porcje, po_kolei=False, miedzy_porcjami=None, **wstrzykniete) -> cykl.Cykl:
        """Cały `Cykl.uruchom`; `porcje` to kolejne zapisy czujki, `miedzy_porcjami(nr)` działa po każdym z nich."""
        def czujka_fn(sesja, _kon, _a, _zegar):
            wyniki = []
            for nr, oferty in enumerate(porcje):
                w = Wynik("himalayas", tabela=625, pobrane=len(oferty), oferty=list(oferty))
                sesja.zapisz_porcje(w, w.oferty)
                wyniki.append(w)
                if miedzy_porcjami:
                    miedzy_porcjami(nr)
            return wyniki, 0

        c = cykl.Cykl(
            SimpleNamespace(config=str(self.automat), czujka=str(self.czujka_toml), odsiew=str(self.odsiew),
                            na_sucho=False, portal=[], wymus=True, po_kolei=False),
            self.kon, self.kat / "stan" / "biegi-cyklu.jsonl",
        )
        c.automat = self._automat(c)
        c._ustawienia_biegu = cykl_rownolegly.UstawieniaBiegu(
            zegar=self.zegar, czujka_fn=czujka_fn, rownolegle=not po_kolei, **{"pisz_cv": self.pisz, **self.atrapy, **wstrzykniete},
        )
        assert c.uruchom() == 0, c.statusy
        return c

    def wynik(self) -> dict:
        """Kolejka i powody z ostatniego biegu, po numerach ogłoszeń."""
        stan = self.stan()
        try:
            w = stan.ostatni_bieg()["wynik"]
            ile = stan.w_zamku(lambda db: db.execute("SELECT COUNT(*) FROM biegi").fetchone()[0])
        finally:
            stan.zamknij()
        return {
            "kolejka": [(self.job_id(o["tab"], o["id"]), o["ocena"], o["etykieta"], o["grupa"]) for o in w["kolejka"]],
            "pominiete": [(self.job_id(o["tab"], o["id"]), o["powod"], o["etykieta"]) for o in w["pominiete"]],
            "liczby": w["liczby"], "masowi": w["masowi"], "biegi": ile,
        }
