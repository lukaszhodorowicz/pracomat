"""Mini-cykl z kroku 7 kreatora: kilka ofert z ostatniej godziny przechodzi od pobrania do pierwszego procentu dopasowania.

    python3 -m automat.start_minicykl --config config/automat.toml [--ile 5]

Te same kroki i podprocesy co pełny cykl (`automat.cykl.Cykl`): czujka jednego szybkiego portalu, odsiew ograniczony
do `--ile` najnowszych ofert pobranych w ostatniej godzinie, pytania o tryb, odczyt wymogów i ocena — wszystkie trzy
tylko na tej samej puli (`--tylko-id`), a przy pustej puli pominięte. Bez szukania kanału
wysyłki, wyboru kolejki i pisania CV, więc trwa krótko i kosztuje tyle, co ocena kilku ofert. Liczby (pobrane, ocenione,
z procentem, najlepsza oferta) trafiają do `kreator-minicykl.json` obok stan.db; ekran kroku 7 pokazuje je i proponuje
„Napisz pierwsze CV” przy najlepszej ofercie. Kody wyjścia jak w cyklu: 0, 1 (krok padł), 2 (konfiguracja), 4 (inny cykl trwa).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

from automat import blokada, cykl as cykl_mod, cykl_ocena, cykl_wymogi, konfiguracja, oferty_filtry, oferty_magazyn
from automat.przelicz_pytania_trybu import krok_cyklu as pytania_trybu
from automat.pula_cyklu import pula_do_triazu

PORTAL = "himalayas"  # ten sam szybki portal co próba na sucho (publiczne API, bez logowania)
OKNO_GODZIN = 1
ILE_OFERT = 5
NAZWA_WYNIKU = "kreator-minicykl.json"


def plik_wyniku(kon) -> Path:
    return Path(kon["sciezki.stan_db"]).expanduser().parent / NAZWA_WYNIKU


def wynik(kon) -> dict | None:
    """Liczby ostatniego mini-cyklu albo None, gdy jeszcze go nie było."""
    try:
        dane = json.loads(plik_wyniku(kon).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return dane if isinstance(dane, dict) else None


def wybierz_pule(pula: dict, ile: int) -> dict:
    """Najwyżej `ile` najnowszych ofert (największe numery wierszy) z puli {tabela: {id}}."""
    pary = sorted(((i, t) for t, ids in pula.items() for i in ids), reverse=True)[: max(ile, 0)]
    wybrane: dict = {}
    for i, t in pary:
        wybrane.setdefault(t, set()).add(i)
    return wybrane


def podsumuj(oferty: list, pula: dict, pobrane: int) -> dict:
    """Liczby do ekranu: ile pobrano, ile poszło do oceny, ile dostało procent i która oferta jest najlepsza."""
    w_puli = [o for o in oferty if o["id"] in pula.get(o["tab"], ())]
    z_procentem = sorted(
        ((oferty_filtry.ocena_procent(o), o) for o in w_puli if oferty_filtry.ocena_procent(o) >= 0),
        key=lambda para: -para[0],
    )
    najlepsza = None
    if z_procentem:
        procent, o = z_procentem[0]
        najlepsza = {"tab": o["tab"], "id": o["id"], "tytul": o.get("tytul", ""), "firma": o.get("firma", ""), "procent": round(procent)}
    return {
        "pobrane": pobrane,
        "do_oceny": sum(len(v) for v in pula.values()),
        "z_procentem": len(z_procentem),
        "procenty": [round(p) for p, _ in z_procentem],
        "najlepsza": najlepsza,
    }


class MiniCykl(cykl_mod.Cykl):
    """Cykl ograniczony do kilku ofert: odsiew dostaje tylko wybraną pulę, a bieg kończy się na ocenie."""

    def __init__(self, a, kon, dziennik: Path, ile: int):
        super().__init__(a, kon, dziennik)
        self.ile, self.pula = ile, {}

    def odsiew_wybranych(self) -> tuple:
        self.pula = wybierz_pule(pula_do_triazu(self.kon, OKNO_GODZIN), self.ile)
        ile = sum(len(v) for v in self.pula.values())
        if not ile:
            return "pominiety", "-", "brak ofert z ostatniej godziny"
        kod = self.triaz(self.pula, scisle=True)
        return self.wynik_kodu("odsiew", kod)[0], kod, f"ofert do oceny: {ile}"

    def w_puli(self, praca):
        """Krok po odsiewie dotyka tylko wspólnej puli; przy pustej puli nie rusza wcale (bez kosztu modelu)."""
        return lambda: praca() if any(self.pula.values()) else ("pominiety", "-", "brak ofert z ostatniej godziny")

    def plik_puli(self) -> Path:
        plik = self.tmp / "pula-minicyklu.json"
        plik.write_text(json.dumps({str(t): sorted(v) for t, v in self.pula.items()}), encoding="utf-8")
        return plik

    def uruchom(self) -> int:
        print(f"MINI-CYKL {self.id}", flush=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="minicykl-"))
        t0 = time.monotonic()
        try:
            self.krok("czujka", self.czujka)
            self.krok("odsiew", self.odsiew_wybranych)
            self.krok("pytania_trybu", self.w_puli(lambda: pytania_trybu(self, cykl_mod.podproces, tylko_id=self.plik_puli())))
            self.krok("wymogi", self.w_puli(lambda: cykl_wymogi.krok_cyklu(self, cykl_mod.podproces, pula=self.pula)))
            self.krok("ocena", self.w_puli(lambda: cykl_ocena.krok_cyklu(self, cykl_mod.podproces, pula=self.pula)))
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)
        kod = 1 if any(s == "blad" for s in self.statusy.values()) else 0
        self.zapisz("koniec", "ok" if kod == 0 else "blad", kod, time.monotonic() - t0)
        self.baza.zamknij()
        return kod


def zapisz_wynik(kon, cykl: MiniCykl, kod: int) -> dict:
    try:
        oferty = oferty_magazyn.oferty(kon)
    except oferty_magazyn.BladOdczytu:
        oferty = []
    dane = {**podsumuj(oferty, cykl.pula, cykl.nowych_czujka), "kod": kod, "cykl": cykl.id}
    plik = plik_wyniku(kon)
    plik.parent.mkdir(parents=True, exist_ok=True)
    plik.write_text(json.dumps(dane, ensure_ascii=False), encoding="utf-8")
    return dane


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="automat.toml")
    ap.add_argument("--ile", type=int, default=ILE_OFERT, help="ile najnowszych ofert ocenić")
    a = ap.parse_args(argv)
    try:
        a.config = konfiguracja.sciezka_pliku(a.config)
        kon = konfiguracja.wczytaj(str(a.config))
    except konfiguracja.BladKonfiguracji as e:
        print(f"BŁĄD KONFIGURACJI: {e}", file=sys.stderr)
        return 2
    a.na_sucho, a.czujka, a.odsiew, a.portal, a.wymus, a.po_kolei = False, None, None, [PORTAL], True, True
    katalog = Path(kon["sciezki.stan_db"]).expanduser().parent
    zamek = blokada.zajmij(katalog / "cykl.lock")
    if zamek is None:
        print("mini-cykl: inny cykl już trwa (cykl.lock), kończę bez pracy", file=sys.stderr)
        return cykl_mod.KOD_BLOKADY
    try:
        cykl = MiniCykl(a, kon, katalog / "biegi-cyklu.jsonl", a.ile)
        blokada.opisz(zamek, cykl.id)
        kod = cykl.uruchom()
        liczby = zapisz_wynik(kon, cykl, kod)
        print(f"mini-cykl: pobrane {liczby['pobrane']}, do oceny {liczby['do_oceny']}, z procentem {liczby['z_procentem']}", flush=True)
        return kod
    finally:
        blokada.opisz(zamek, "")
        zamek.close()


if __name__ == "__main__":
    sys.exit(main())
