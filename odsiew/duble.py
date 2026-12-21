"""Wzorce kroku oceny: kopia oferty (ta sama firma, tytuł i treść) dostaje procent wzorca zamiast wywołania modelu.

Klucz to firma plus tytuł z `automat.dedup.klucze_wiersza` (dopiski w nawiasach i formy prawne znikają).
Wzorzec to wiersz z aktualnym „Dopasowaniem wymogów” (z dowolnej tabeli) albo oceniony wcześniej w tym samym
biegu. Nieudana ocena („błąd oceny”) się nie liczy. Odsiew nie korzysta z wzorców: procentu nie przepisuje, a kanał
bierze z kopii osobno (`odsiew/kopie_wyniki.py`).
"""

import re
from dataclasses import dataclass

from automat import polityka_duplikatow as dedup
from automat.dedup import klucze_wiersza
from automat.magazyn_wspolne import POLE_STATUSU
from odsiew import kopie, log, ustawienia as ust
from odsiew.dopasowanie_magazyn import aktualny, odczytaj
from odsiew.wymogi_magazyn import odczytaj as odczytaj_wymogi
from odsiew.wymogi_wynik import jako_lista, czy_gotowe

DOPISEK_DUBLA = "dubel wiersza"
RX_OCENA = re.compile(r"(\d+)\s*%")


@dataclass(frozen=True)
class Wzorzec:
    """Wiersz, z którego bliźniak bierze ocenę: tabela, numer wiersza, ocena w procentach i dopasowanie wymogów."""

    tab: int
    id: int
    ocena: int | None
    dopasowanie: dict | None = None
    opis_hash: str = ""

    @property
    def napis(self) -> str:
        return f"{self.tab}/{self.id}"


def klucze(firma, tytul, job_id=None, url=None, *, dane=None) -> set:
    polityka = (
        dedup.klucze(ust.DANE, "odsiew_ocena") if dane is None
        else dedup.klucze(dane, "odsiew_ocena")
    )
    return dedup.pasujace(klucze_wiersza(job_id, url, firma, tytul), polityka)


class Wzorce:
    """Wzorce znane w biegu: z magazynu na starcie i oceniane po drodze."""

    def __init__(self, dane=None):
        self.dane = dane
        self.mapa: dict = {}  # klucz -> lista wzorców (kolejność dodania)

    def dodaj(
        self, tab, id_, firma, tytul, ocena_txt, *,
        job_id=None, url=None, dopasowanie=None, opis=None,
    ) -> bool:
        """Zapamiętuje wiersz z liczbową oceną albo poprawnym wynikiem `brak_procentu`; błąd oceny się nie liczy."""
        m = RX_OCENA.search(str(ocena_txt or ""))
        ks = klucze(firma, tytul, job_id, url, dane=self.dane)
        brak_proc = isinstance(dopasowanie, dict) and dopasowanie.get("stan") == "brak_procentu"
        if (not m and not brak_proc) or not ks:
            return False
        w = Wzorzec(int(tab), id_, int(m.group(1)) if m else None, dopasowanie, kopie.hash_opisu(opis))
        for k in ks:
            self.mapa.setdefault(k, []).append(w)
        return True

    def znajdz(
        self, tab, id_, firma, tytul, *, job_id=None, url=None, hash_wymogow: str | None = None,
        opis=None, wersja_koszykow: str | None = None, model: str | None = None,
        hash_ustawien_oceny: str | None = None,
    ) -> Wzorzec | None:
        """Pierwszy wzorzec o tym samym kluczu, treści i sygnaturze oceny, który nie jest samym wierszem."""
        opis_h = kopie.hash_opisu(opis)
        for k in sorted(klucze(firma, tytul, job_id, url, dane=self.dane)):
            for w in self.mapa.get(k, ()):
                if (w.tab, w.id) == (int(tab), id_):
                    continue
                if hash_wymogow is None and w.ocena is None:
                    continue
                if (opis_h or w.opis_hash) and opis_h != w.opis_hash:
                    continue
                dop = w.dopasowanie if isinstance(w.dopasowanie, dict) else None
                if hash_wymogow is not None and (not dop or dop.get("hash_wymogow") != hash_wymogow):
                    continue
                if wersja_koszykow is not None and (not dop or dop.get("wersja_koszykow") != wersja_koszykow):
                    continue
                if model is not None and (not dop or str(dop.get("model") or "") != str(model or "")):
                    continue
                if hash_ustawien_oceny and (not dop or dop.get("hash_ustawien_oceny") != hash_ustawien_oceny):
                    continue
                return w
        return None


def wczytaj(tabele, pobierz, *, dane=None) -> Wzorce:
    """Wzorce z wierszy z aktualnym dopasowaniem wymogów (także ze statusem, poza WYGASŁA i geo BLOKADA)."""
    wzorce = Wzorce(dane)
    for tab in tabele:
        try:
            wiersze = pobierz(tab)
        except Exception as e:  # noqa: BLE001 — brak wzorców to droższy bieg, nie awaria biegu
            log(f"[duble] tab {tab} padł, bez wzorców z tej tabeli: {str(e)[:100]}")
            continue
        for r in wiersze:
            if kopie.status_wyklucza_wzorzec(r.get(POLE_STATUSU)):
                continue
            if str(r.get("Kanał") or "").strip().casefold().startswith(("wygasła", "geo blokada")):
                continue
            wynik = odczytaj(r)
            wymogi = odczytaj_wymogi(r)
            if (
                not wynik or wynik.get("stan") not in ("ok", "brak_procentu") or not czy_gotowe(wymogi)
                or not aktualny(wynik, jako_lista(wymogi))
            ):
                continue
            wzorce.dodaj(
                tab,
                r["id"],
                r.get("Company"),
                r.get("Job Title"),
                r.get("Ocena wstępna"),
                job_id=r.get("Job ID"), url=r.get("Job URL"), dopasowanie=wynik,
                opis=r.get("Job Description"),
            )
    return wzorce
