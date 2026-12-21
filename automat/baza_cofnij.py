"""Cofanie jednej zmiany z dziennika zmian bazy faktów (`baza_dziennik.py`) przez `baza_zapis.py`.

Sprawdza, czy zmiana nie została już cofnięta i czy linia w pliku nie zmieniła się od tamtej pory;
w razie konfliktu podnosi `baza_zapis.KonfliktZapisu` i niczego nie nadpisuje. Po przywróceniu składa
`cv-bazowe.md` na nowo i dopisuje wpis `cofnij` do dziennika zmian.
"""

from __future__ import annotations

from pathlib import Path

from automat import baza_czytaj as bc
from automat import baza_dziennik as bd
from automat import baza_rejestr_faktow as brf
from automat import baza_zapis as bz


def _znajdz_linie_do_cofniecia(linie: list[str], wzor: str, nr_linii: int | None) -> int:
    """Zwraca indeks linii `wzor` w pliku; brak albo niejednoznaczność daje KonfliktZapisu."""
    if nr_linii is not None and 1 <= int(nr_linii) <= len(linie):
        if linie[int(nr_linii) - 1].rstrip("\n") == wzor:
            return int(nr_linii) - 1
    trafienia = [i for i, x in enumerate(linie) if x.rstrip("\n") == wzor]
    if len(trafienia) == 1:
        return trafienia[0]
    raise bz.KonfliktZapisu("Ta linia zmieniła się od tamtej pory — nic nie nadpisano.")


def _miejsce_przywrocenia(
    linie: list[str], nr_linii: int | None, sekcja: str, kotwica_przed: str, kotwica_po: str
) -> int:
    """Indeks wstawienia przywracanej linii: dokładne miejsce usunięcia, kotwice, sekcja, koniec."""
    if nr_linii is not None and 1 <= int(nr_linii) <= len(linie) + 1:
        idx = int(nr_linii) - 1
        przed_ok = not kotwica_przed or (idx > 0 and linie[idx - 1].rstrip("\n") == kotwica_przed)
        po_ok = not kotwica_po or (idx < len(linie) and linie[idx].rstrip("\n") == kotwica_po)
        if przed_ok and po_ok:
            return idx
    if kotwica_przed and kotwica_po:
        for i in range(len(linie) - 1):
            if linie[i].rstrip("\n") == kotwica_przed and linie[i + 1].rstrip("\n") == kotwica_po:
                return i + 1
    if kotwica_przed:
        traf = [i for i, x in enumerate(linie) if x.rstrip("\n") == kotwica_przed]
        if len(traf) == 1:
            return traf[0] + 1
    if sekcja and (gdzie := bz._miejsce(linie, sekcja)) is not None:
        return gdzie
    if nr_linii is not None:
        poczatek = 1 if linie and linie[0].startswith("# ") else 0
        return min(max(int(nr_linii) - 1, poczatek), len(linie))
    return len(linie)


def zmien_naglowek(
    dane: str | Path, plik: str, stary: str, nowy: str,
    *, kto: str = "", uzasadnienie: str = "", decyzja_id: str = "", oferta: str = "",
) -> None:
    """Podmienia nagłówek sekcji `## <stary>` na `## <nowy>` i dopisuje zmianę do dziennika."""
    with bz._ZAMEK_TEMATU:
        sciezka = bz.plik_bazy(dane, plik)
        linie = sciezka.read_text(encoding="utf-8").splitlines(keepends=True) if sciezka.is_file() else []
        nr = [i for i, x in enumerate(linie) if x.rstrip("\n") == f"## {stary}"]
        if len(nr) != 1:
            raise bz.KonfliktZapisu("ta rola zmieniła się w międzyczasie; odśwież i spróbuj jeszcze raz")
        nowy = " ".join(nowy.split())
        if not nowy or "\n" in nowy:
            raise bz.BladZapisu("pusty nagłówek roli")
        idx, stara_linia, nowa_linia = nr[0], linie[nr[0]].rstrip("\n"), f"## {nowy}"
        linie[idx] = nowa_linia + ("\n" if linie[idx].endswith("\n") else "")
        if bz.zapisz_zmiane(dane, sciezka, linie):
            bd.dopisz(
                dane, akcja="naglowek", plik=plik, nr_linii=idx + 1, linia_przed=stara_linia,
                linia_po=nowa_linia, kto=kto, uzasadnienie=uzasadnienie, decyzja_id=decyzja_id, oferta=oferta,
            )


def _grupa_do_cofniecia(dane: str | Path, wpis: dict, cofniete: set[str]) -> list[dict]:
    """Zwraca niecofnięte wpisy tego samego rozstrzygnięcia (w kolejności od najnowszego) albo `[wpis]`."""
    if wpis.get("akcja") == "cofnij":
        return [wpis]
    gid = str(wpis.get("grupa_id") or "").strip()
    did = str(wpis.get("decyzja_id") or "").strip()
    oferta = str(wpis.get("oferta") or "").strip()
    if not (gid or did):
        return [wpis]
    wszystkie = bd.czytaj(dane)  # od najnowszego
    if gid:
        grupa = [w for w in wszystkie if bc.czy_plik_tematu(w.get("plik") or "") and w.get("akcja") != "cofnij" and w.get("grupa_id") == gid and w["id"] not in cofniete]
    else:
        grupa = [
            w for w in wszystkie
            if bc.czy_plik_tematu(w.get("plik") or "") and w.get("akcja") != "cofnij" and w.get("decyzja_id") == did and str(w.get("oferta") or "").strip() == oferta and w["id"] not in cofniete
        ]
    return grupa or [wpis]


def _cofnij_na_liniach(linie: list[str], wpis: dict) -> tuple[int, str, str, str, str]:
    """Cofa jedną zmianę w buforze `linie` in-place; zwraca `(nowy_nr, przed, po, kotwica_przed, kotwica_po)`."""
    przed, po = str(wpis.get("linia_przed") or ""), str(wpis.get("linia_po") or "")
    nr, sekcja = wpis.get("nr_linii"), str(wpis.get("sekcja") or "")
    kotwica_przed, kotwica_po = "", ""
    if przed and po:
        idx = _znajdz_linie_do_cofniecia(linie, po, nr)
        koniec = "\n" if linie[idx].endswith("\n") else ""
        linie[idx] = przed + koniec
        return idx + 1, po, przed, kotwica_przed, kotwica_po
    if po:
        idx = _znajdz_linie_do_cofniecia(linie, po, nr)
        kotwica_przed = linie[idx - 1].rstrip("\n") if idx > 0 else ""
        kotwica_po = linie[idx + 1].rstrip("\n") if idx + 1 < len(linie) else ""
        del linie[idx]
        return idx + 1, po, "", kotwica_przed, kotwica_po
    if przed:
        if sum(x.rstrip("\n") == przed for x in linie) != wpis.get("pozostale_kopie", 0):
            raise bz.KonfliktZapisu(
                "Ta linia zmieniła się od tamtej pory albo jest już w pliku — nic nie nadpisano."
            )
        idx = _miejsce_przywrocenia(
            linie, nr, sekcja, str(wpis.get("kotwica_przed") or ""), str(wpis.get("kotwica_po") or "")
        )
        if idx == len(linie) and linie and not linie[-1].endswith("\n"):
            linie[-1] += "\n"
        linie.insert(idx, przed + "\n")
        return idx + 1, "", przed, kotwica_przed, kotwica_po
    raise bz.BladZapisu("Tej zmiany nie da się cofnąć.")


def cofnij(dane: str | Path, id_zmiany: str, *, kto: str = "", uzasadnienie: str = "") -> dict:
    """Cofa zmianę z dziennika (a dla rozstrzygnięcia — wszystkie jego zmiany atomowo), składa `cv-bazowe.md` i wycofuje rejestr."""
    with bz._ZAMEK_TEMATU:
        wpis = bd.znajdz(dane, id_zmiany)
        if wpis is None:
            raise bz.BladZapisu("Nie znaleziono tej zmiany w dzienniku.")
        if wpis["akcja"] == "rozstrzygniecie":
            raise bz.BladZapisu("Decyzja w dzienniku nie zmieniła pliku bazy.")
        cofniete = bd.cofniete_ids(dane)
        if wpis["id"] in cofniete:
            raise bz.KonfliktZapisu("Ta zmiana została już wcześniej cofnięta — nic nie nadpisano.")
        if not bc.czy_plik_tematu(wpis.get("plik") or ""):
            raise bz.BladZapisu("Nie można cofnąć archiwalnego wpisu.")
        grupa = _grupa_do_cofniecia(dane, wpis, cofniete)
        bufory: dict[Path, list[str]] = {}
        operacje: list[tuple[dict, int, str, str, str, str]] = []
        for elem in grupa:
            sciezka = bz.plik_bazy(dane, elem["plik"])
            if sciezka not in bufory:
                if not sciezka.is_file():
                    raise bz.KonfliktZapisu("Plik z tej zmiany już nie istnieje — nic nie nadpisano.")
                bufory[sciezka] = sciezka.read_text(encoding="utf-8").splitlines(keepends=True)
            linie = bufory[sciezka]
            operacje.append((elem, *_cofnij_na_liniach(linie, elem)))

        for sciezka, linie in bufory.items():
            bz.zapisz_zmiane(dane, sciezka, linie, zloz=False)
        bz.zloz_cv(dane)

        wyniki: dict[str, dict] = {}
        for elem, nowy_nr, nowa_przed, nowa_po, kp, kpo in operacje:
            uzas = " ".join(str(uzasadnienie or "").split()) or f"cofnięcie zmiany {elem['id']}"
            wyniki[elem["id"]] = bd.dopisz(
                dane, akcja="cofnij", plik=elem["plik"], sekcja=str(elem.get("sekcja") or ""), nr_linii=nowy_nr,
                linia_przed=nowa_przed, linia_po=nowa_po, kto=kto, uzasadnienie=uzas,
                oferta=str(elem.get("oferta") or ""), cofnieto_id=elem["id"],
                kotwica_przed=kp, kotwica_po=kpo,
            )
        if wpis.get("akcja") != "cofnij" and (wpis.get("grupa_id") or wpis.get("decyzja_id")):
            brf.cofnij(
                dane,
                decyzja_id=str(wpis.get("decyzja_id") or ""),
                oferta=str(wpis.get("oferta") or ""),
                grupa_id=str(wpis.get("grupa_id") or ""),
                kto=kto,
            )
        return wyniki[wpis["id"]]
