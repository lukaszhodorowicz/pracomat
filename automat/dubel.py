"""Wspólna reguła dubli CV: czy do tej oferty CV już jest, jest w toku albo zgłoszenie poszło (10.11.2026).

`Rejestr` czyta stan.db (tylko odczyt) i katalog teczek RAZ, a `Rejestr.szukaj(oferta)` zwraca `Trafienie`
albo None. `wolno_pisac` rozstrzyga, czy przy trafieniu CV wolno napisać (tylko aktualizacja zlecona przez
właściciela). Reguła korzysta z `klucze_wiersza` i `pasuje_katalog`; nie zapisuje niczego i nie pyta magazynu.
Polecenie diagnostyczne (`dubel_polecenie.py`): `python3 -m automat.dubel --config automat.toml TAB/WIERSZ`,
`--porownaj T/W T/W` albo `--firma F --tytul T`.
"""

from __future__ import annotations

import datetime
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from automat import agent_tokeny, stan as st, teczka
from automat.dedup import klucze_wiersza, pasuja_slowa, slowa, slowa_katalogu
from automat.migracja_kanalu import numer_zatrzymanej_powtorki
from automat.teczka import slug

POWOD_AKTUALIZACJI = "aktualizacja CV ("
DNI_DOMYSLNIE = 30
STANY_BEZ_BLIZNIAKA = (st.NOWA, st.POMINIETA)
STANY_W_TOKU = (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.DECYZJA, st.CZEKA, st.ZATRZYMANA)
STANY_WYSLANE = (st.WYSLANA, st.WYSLANA_NIEPOTW)
# Po CV, ale bez wpisu CV_W_TOKU → CV_GOTOWE w dzienniku (dane sprzed dziennika): blokują jak „w toku”.
STANY_PO_CV = (st.CV_GOTOWE, st.DO_WYSYLKI, st.W_WYSYLCE, st.PROBA)
RANGA = {"wyslana": 0, "w_toku": 1, "cv_napisane": 2, "podobne": 3}
DATA_W_NAZWIE = re.compile(r"(\d{4}-\d{2}-\d{2})(?:-\d+)?$")
NAPISY = {
    "wyslana": "zgłoszenie już wysłane",
    "w_toku": "ta sama oferta jest już w toku",
    "cv_napisane": "CV już napisane",
    "podobne": "podobne CV",
}


@dataclass
class Trafienie:
    """Bliźniak oferty: rodzaj (`wyslana`, `w_toku`, `cv_napisane`, `podobne`), skąd i od kiedy.

    `podobne` to teczka albo bliźniak dopasowany tylko podobną nazwą teczki (nie kluczem): nie blokuje pisania.
    """

    rodzaj: str
    tab: int | None
    wiersz: int | None
    teczka: str
    data: datetime.date | None
    wiek_dni: int | None
    do_aktualizacji: bool
    powod: str


def dzis() -> datetime.date:
    return datetime.date.today()  # noqa: DTZ011


def _teczki(spis: dict[Path, dict]) -> list:
    """Teczki z wyniki/: (nazwa, (tab, wiersz) z `_automat.json` albo None, czy ma `do-wysylki.json`)."""
    lista = []
    for kat, d in sorted(spis.items()):
        klucz = None
        try:
            klucz = (int(d["tab"]), int(d["wiersz"]))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        lista.append((kat.name, klucz, (kat / "do-wysylki.json").is_file()))
    return lista


def _wpisy_cv(stan) -> dict:
    """(tab, wiersz) -> data ostatniego przejścia CV_W_TOKU → CV_GOTOWE z potoku (cofnięcie z wysyłki się nie liczy)."""
    wynik = {}
    for r in stan.ostatnie_przejscia_miedzy(st.CV_W_TOKU, st.CV_GOTOWE):
        try:
            wynik[(r["tab"], r["wiersz"])] = datetime.date.fromisoformat(str(r["czas"])[:10])
        except ValueError:
            continue
    return wynik


def klucze_oferty(oferta: dict) -> set:
    """Klucze dopasowania oferty (numer, adres, firma plus tytuł) z `klucze_wiersza`."""
    pola = (oferta.get(n) for n in ("job_id", "url", "firma", "tytul"))
    return klucze_wiersza(*pola)


def _opis(rodzaj, tab, wiersz, teczka, data, stan_b) -> str:
    """Nawias z powodu: dane zmienne stoją w nawiasie, żeby liczniki powodów (`wybor.py`) grupowały się po treści przed nim."""
    z_cv = rodzaj in ("cv_napisane", "podobne")
    czesci = [data.isoformat()] if z_cv and data else []
    if tab is not None:
        czesci.append(f"oferta {tab}/{wiersz}")
    if rodzaj == "w_toku":
        czesci.append(f"stan {stan_b}")
    if teczka and z_cv:
        czesci.append(f"teczka {teczka}")
    return ", ".join(czesci)


def _znormalizowana_nazwa(nazwa: str) -> str:
    """Nazwa bez daty i sufiksu liczbowego, z normalizacją także dla starszych teczek."""
    baza = DATA_W_NAZWIE.sub("", nazwa).rstrip("-")
    return slug(baza, 100) if baza else ""


class Rejestr:
    """Stan aplikacji, wpisy dziennika i teczki wczytane raz; odpowiada na pytanie o dubel dla wielu ofert."""

    def __init__(
        self,
        stan,
        wyniki,
        dzis_: datetime.date | None = None,
        prog_dni: int = DNI_DOMYSLNIE,
        *, spis: dict[Path, dict] | None = None,
    ):
        self.dzis_, self.prog = dzis_ or dzis(), prog_dni
        self.teczki = _teczki(teczka.spis(Path(wyniki)) if spis is None else spis)
        self.nazwy = {n: _znormalizowana_nazwa(n) for n, _, _ in self.teczki}
        self.slowa = {n: slowa_katalogu(n) for n, _, _ in self.teczki}
        self.gotowe = {n for n, _, g in self.teczki if g}  # teczki z `do-wysylki.json`
        po_numerze = {k: n for n, k, _ in self.teczki if k}
        self.wpisy = _wpisy_cv(stan)
        wiersze = stan.wszystkie_aplikacje()
        self.znane = {(a["tab"], a["wiersz"]) for a in wiersze}
        from automat.wybor_trybu import PYTANIE

        self.czekaja_na_wybor = {
            (a["tab"], a["wiersz"]) for a in wiersze
            if a["stan"] == st.DECYZJA and a["powod"] == PYTANIE
        }
        self.zatrzymane_powtorki = {
            (a["tab"], a["wiersz"]) for a in wiersze
            if a["stan"] == st.ZATRZYMANA and numer_zatrzymanej_powtorki(a["powod"])
        }
        self.bliznicy = [  # aplikacje, które mogą być bliźniakiem: stan inny niż NOWA i POMINIETA_AUTOMAT
            (
                (a["tab"], a["wiersz"]),
                a["stan"],
                po_numerze.get((a["tab"], a["wiersz"]), ""),
                klucze_wiersza(None, a["url"], a["firma"], a["tytul"]),
            )
            for a in wiersze
            if a["stan"] not in STANY_BEZ_BLIZNIAKA
        ]

    def teczka_powtorki_przed_kanalem(self, kat: Path, znak: dict) -> bool:
        """Teczka zatrzymanej kopii utworzona na początku zwiadu, bez śladów CV."""
        numer = (znak.get("tab"), znak.get("wiersz"))
        kroki = znak.get("kroki_ok")
        return (
            all(isinstance(n, int) for n in numer)
            and numer in self.zatrzymane_powtorki
            and numer not in self.wpisy
            and isinstance(kroki, list)
            and kroki == ["wiersz", "tryb"]
            and znak.get("wstrzymany_krok", "") in ("", "kanal")
            and kat.name not in self.gotowe
            and not (kat / "_archiwum").exists()
            and not any(kat.glob("cv-dopasowane.*"))
        )

    def _trafienie(self, rodzaj, numer, teczka, data=None, stan_b="") -> Trafienie:
        tab, wiersz = numer if numer else (None, None)
        wiek = (self.dzis_ - data).days if data else None
        stare = rodzaj == "cv_napisane" and wiek is not None and wiek >= self.prog
        napis = "CV do aktualizacji" if stare else NAPISY[rodzaj]
        przedrostek = "" if rodzaj == "podobne" else "duplikat: "
        powod = f"{przedrostek}{napis} ({_opis(rodzaj, tab, wiersz, teczka, data, stan_b)})"
        return Trafienie(rodzaj, tab, wiersz, teczka, data, wiek, stare, powod)

    def _data_teczki(self, nazwa: str) -> datetime.date | None:
        """Data z końcówki nazwy teczki z `do-wysylki.json` (CV napisane) albo None."""
        m = DATA_W_NAZWIE.search(nazwa or "")
        return datetime.date.fromisoformat(m.group(1)) if m and nazwa in self.gotowe else None

    def szukaj(self, oferta: dict) -> Trafienie | None:
        """Najsilniejszy bliźniak oferty (wysłana, potem w toku, potem najświeższe CV, na końcu `podobne`) albo None."""
        wlasny = (oferta.get("tab"), oferta.get("id", oferta.get("wiersz")))
        klucze, firma, tytul = klucze_oferty(oferta), oferta.get("firma"), oferta.get("tytul")
        nazwa_oferty = f"{slug(firma, 30)}-{slug(tytul, 50)}"
        firma_s, tytul_s = slowa(firma), slowa(tytul)
        trafienia = []
        for numer, stan_b, nazwa, klucze_b in self.bliznicy:
            if numer == wlasny:
                continue
            if not (klucze & klucze_b or self.nazwy.get(nazwa) == nazwa_oferty):
                data = self.wpisy.get(numer) or self._data_teczki(nazwa)
                if nazwa and data and pasuja_slowa(self.slowa[nazwa], firma_s, tytul_s):  # KW1: sama podobna nazwa nie blokuje
                    trafienia.append(self._trafienie("podobne", numer, nazwa, data))
                continue
            data_teczki = self._data_teczki(nazwa) if stan_b in STANY_PO_CV else None
            if stan_b in STANY_WYSLANE:
                trafienia.append(self._trafienie("wyslana", numer, nazwa))
            elif numer in self.wpisy or data_teczki:  # KD1: stan po CV bez wpisu, ale z gotową teczką
                data = self.wpisy.get(numer) or data_teczki
                trafienia.append(self._trafienie("cv_napisane", numer, nazwa, data))
            elif (
                numer not in self.czekaja_na_wybor
                and numer not in self.zatrzymane_powtorki
                and (stan_b in STANY_W_TOKU or stan_b in STANY_PO_CV)
            ):
                trafienia.append(self._trafienie("w_toku", numer, nazwa, None, stan_b))
        for nazwa, klucz, gotowa in self.teczki:  # teczka bez aplikacji z `do-wysylki.json`
            data = self._data_teczki(nazwa)
            if not data or klucz == wlasny or klucz in self.znane:
                continue
            if self.nazwy.get(nazwa) == nazwa_oferty:
                trafienia.append(self._trafienie("cv_napisane", None, nazwa, data))
            elif pasuja_slowa(self.slowa[nazwa], firma_s, tytul_s):  # KW1: podobna nazwa to tylko ostrzeżenie
                trafienia.append(self._trafienie("podobne", None, nazwa, data))
        if not trafienia:
            return None
        return min(trafienia, key=lambda t: (RANGA[t.rodzaj], -(t.data.toordinal() if t.data else 0)))


def szukaj(
    stan, wyniki, oferta: dict, dzis_: datetime.date, prog_dni: int = DNI_DOMYSLNIE
) -> Trafienie | None:
    """Jednorazowe pytanie o dubel (buduje `Rejestr` i pyta raz); przy wielu ofertach użyj `Rejestr`."""
    return Rejestr(stan, wyniki, dzis_, prog_dni).szukaj(oferta)


def wolno_pisac(trafienie: Trafienie | None, zrodlo: str, stan=None, *, aktualizacja: bool = False) -> bool:
    """Pisać wolno bez trafienia, przy `podobne` albo przy jawnym zleceniu aktualizacji CV przez właściciela lub jego agenta."""
    if trafienie is None or trafienie.rodzaj == "podobne":
        return True
    return aktualizacja and trafienie.rodzaj == "cv_napisane" and agent_tokeny.czy_decyzja_wlasciciela(zrodlo, stan)


def rejestr_z_konfiguracji(stan, kon, dzis_: datetime.date | None = None, *, spis: dict[Path, dict] | None = None) -> Rejestr:
    """`Rejestr` na teczkach z `sciezki.wyniki` i progu `dni_aktualizacji_cv` z konfiguracji."""
    wyniki = Path(kon["sciezki.wyniki"]).expanduser()
    return Rejestr(stan, wyniki, dzis_ or dzis(), kon.dane.get("dni_aktualizacji_cv", DNI_DOMYSLNIE), spis=spis)


def odbij(stan, kon, app: dict, dzis_: datetime.date | None = None) -> Trafienie | None:
    """Trafienie zabraniające pisać CV dla aplikacji `app` (wiersz stan.db) albo None, gdy pisać wolno."""
    oferta = {"tab": app["tab"], "id": app["wiersz"], **{n: app[n] for n in ("firma", "tytul", "url")}}
    trafienie = rejestr_z_konfiguracji(stan, kon, dzis_).szukaj(oferta)
    start = stan.ostatnie_przejscie(app["tab"], app["wiersz"], st.WYBRANA) if trafienie else None
    aktualizacja = bool(start and start["powod"].startswith(POWOD_AKTUALIZACJI))
    return None if wolno_pisac(trafienie, app["zrodlo"], stan, aktualizacja=aktualizacja) else trafienie


def main(argv=None) -> int:
    """Polecenie diagnostyczne (tylko odczyt); treść w `dubel_polecenie.py`."""
    from automat.dubel_polecenie import main as polecenie  # noqa: PLC0415 — argparse i konfiguracja tylko z linii poleceń

    return polecenie(argv)


if __name__ == "__main__":
    sys.exit(main())
