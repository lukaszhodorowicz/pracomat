"""Odtwarza bieg oceny wymogów w kopii bazy z zapisanych odpowiedzi prototypu (bez agenta)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from automat import baza_koszyki
from automat.baza_koszyki_podglad import rozpakuj
from automat.dopasowanie_wymogow import ZNAKI, policz
from automat.magazyn_sqlite import MagazynSqlite
from model_obca_tresc import _oczysc
from odsiew import dopasowanie_magazyn, ocena_uruchom, wymogi_magazyn
from odsiew.skrypt_przebieg import W_GRZE
from odsiew.wymogi_wynik import (
    POLE_KLUCZOWE, POLE_MILE_WIDZIANE, STAN_OK, TYP_KLUCZOWY, TYP_MILE_WIDZIANY, WERSJA_ZAPYTANIA,
)

KORZEN = Path(__file__).resolve().parents[1]
DATA_ZATWIERDZENIA = "2026-12-13"
_RX_OFERTA_WYMOGI = re.compile(r"^oferta-(\d+)-wymogi\.json$")
_RX_NAGLOWEK_SEKCJI = re.compile(r"^\[([^\]]+)\] (.*)$", re.S)


def _klucz_wymogow(wpisy: list[dict], *, oczysc: bool = False) -> str:
    tekst = json.dumps(wpisy, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return _oczysc(tekst) if oczysc else tekst


class Odtwarzacz:
    """Atrapa bramy modelu odtwarzająca `ocena-NN.json` dla pasującego `oferta-NN-wymogi.json`."""

    def __init__(self, katalog_ocen: str | Path, oferty: list[dict] | None = None):
        kat = Path(katalog_ocen)
        self._mapa: dict[str, list[tuple[int, str]]] = {}
        self.odtworzone: list[int] = []
        kolejnosc = {o["nn"]: (o["tab"], o["id"]) for o in (oferty or ())}
        for plik in sorted(kat.glob("oferta-*-wymogi.json")):
            m = _RX_OFERTA_WYMOGI.match(plik.name)
            if not m:
                continue
            nn = int(m.group(1))
            ocena_plik = kat / f"ocena-{nn:02d}.json"
            if not ocena_plik.is_file():
                raise FileNotFoundError(f"Brak pliku odpowiedzi {ocena_plik}")
            wpisy = json.loads(plik.read_text(encoding="utf-8"))
            ocena_tresc = ocena_plik.read_text(encoding="utf-8")
            para = (nn, ocena_tresc)
            for klucz in {_klucz_wymogow(wpisy), _klucz_wymogow(wpisy, oczysc=True)}:
                self._mapa.setdefault(klucz, []).append(para)
        for pary in self._mapa.values():
            pary.sort(key=lambda p: kolejnosc.get(p[0], (0, p[0])))

    def uruchom_agenta(self, zadanie, narzedzia="", *, katalog, model=None, **kwargs):
        kat = Path(katalog)
        wpisy = json.loads(rozpakuj((kat / "wymogi.json").read_text(encoding="utf-8")))
        k1, k2 = _klucz_wymogow(wpisy), _klucz_wymogow(wpisy, oczysc=True)
        pary = self._mapa.get(k1) or self._mapa.get(k2)
        if not pary:
            raise KeyError(f"Brak pliku oferta-NN-wymogi.json dla {len(wpisy)} wymogów")
        nn, ocena_tresc = pary.pop(0) if len(pary) > 1 else pary[0]
        if k2 != k1 and k2 in self._mapa and len(self._mapa[k2]) > 1:
            self._mapa[k2] = [p for p in self._mapa[k2] if p[0] != nn]
        (kat / "ocena.json").write_text(ocena_tresc, encoding="utf-8")
        self.odtworzone.append(nn)
        return f"Odtworzono ocena-{nn:02d}.json"


def _rekord_oferty(nn, oferta, tab, wid, firma, tytul, kluczowe, mile):
    wymogi = [
        *({"typ": TYP_KLUCZOWY, "tekst": t} for t in kluczowe),
        *({"typ": TYP_MILE_WIDZIANY, "tekst": t} for t in mile),
    ]
    return {
        "nn": nn, "oferta": oferta, "tab": tab, "id": wid,
        "firma": firma, "tytul": tytul, "kluczowe": kluczowe, "mile_widziane": mile, "wymogi": wymogi,
    }


def oferty_z_pliku(sciezka: str | Path) -> list[dict]:
    """Wczytuje wymogi ofert z `wymogi.json` (lista wymogów) albo `wynik-krok9-wymogi.json`."""
    surowe = json.loads(Path(sciezka).read_text(encoding="utf-8"))
    if not isinstance(surowe, list) or not surowe:
        raise ValueError("Plik wymogów musi być niepustą listą JSON.")
    if "wartosci" in surowe[0]:
        wynik = []
        for nn, r in enumerate(surowe, 1):
            tab, wid = map(int, str(r["oferta"]).split("/"))
            wart = r.get("wartosci") or {}
            wynik.append(_rekord_oferty(
                nn, r["oferta"], tab, wid, r.get("firma", ""), r.get("tytul", ""),
                list(wart.get(POLE_KLUCZOWE) or []), list(wart.get(POLE_MILE_WIDZIANE) or []),
            ))
        return wynik

    grupy: dict[str, dict] = {}
    for w in surowe:
        rek = grupy.setdefault(str(w["oferta"]), {"firma": w.get("firma", ""), "kluczowe": [], "mile": []})
        if w["typ"] == TYP_KLUCZOWY:
            rek["kluczowe"].append(str(w["tekst"]))
        elif w["typ"] == TYP_MILE_WIDZIANY:
            rek["mile"].append(str(w["tekst"]))
        else:
            raise ValueError(f"Nieznany typ wymogu: {w['typ']!r}")
    return [
        _rekord_oferty(nn, oferta, *map(int, oferta.split("/")), rek["firma"], "", rek["kluczowe"], rek["mile"])
        for nn, (oferta, rek) in enumerate(grupy.items(), 1)
    ]


def przygotuj_koszyki(katalog_koszykow: str | Path, katalog_v2: str | Path, cel_danych: str | Path) -> Path:
    """Buduje zatwierdzony katalog `dane/koszyki/` odtwarzający pliki z `katalog_koszykow`."""
    pliki = sorted(Path(katalog_koszykow).glob("*.json"))
    if not pliki:
        raise ValueError(f"Brak plików koszyków w {katalog_koszykow}")
    opisy = json.loads(Path(katalog_v2).read_text(encoding="utf-8"))
    surowe = [(nr, json.loads(p.read_text(encoding="utf-8"))) for nr, p in enumerate(pliki, 1)]
    zdania_mapa = {
        int(k): v for _, d in surowe for k, v in d["zdania"].items() if not _RX_NAGLOWEK_SEKCJI.match(v)
    }
    koszyki_wpisy, pozycje = [], []
    for nr, dane in surowe:
        opis = opisy[nr - 1]["opis"] if nr - 1 < len(opisy) else ""
        sekcje: dict[str, list[int]] = {}
        z_nrs: list[int] = []
        for k, v in dane["zdania"].items():
            znr = int(k)
            z_nrs.append(znr)
            m = _RX_NAGLOWEK_SEKCJI.match(v)
            if m and (znr not in zdania_mapa or zdania_mapa[znr] == m.group(2)):
                sekcje.setdefault(m.group(1), []).append(znr)
                zdania_mapa.setdefault(znr, m.group(2))
            else:
                zdania_mapa[znr] = v
        wpis = {"nr": nr, "nazwa": dane["koszyk"], "opis": opis, "zdania": z_nrs}
        if sekcje:
            wpis["sekcje"] = [{"naglowek": nag, "zdania": nrs} for nag, nrs in sekcje.items()]
        koszyki_wpisy.append(wpis)
        pozycje.append({"nr": nr, "nazwa": dane["koszyk"], "opis": opis, "rodzaj": "tematyczny"})

    cel = Path(cel_danych) / "koszyki"
    cel.mkdir(parents=True, exist_ok=True)
    wynik = {
        "koszyki": koszyki_wpisy, "bez_koszyka": [],
        "maks_nr": max(zdania_mapa, default=0), "zbudowano": f"{DATA_ZATWIERDZENIA}T00:00:00Z",
    }
    wynik["skrot_zdan"] = baza_koszyki.odcisk(wynik)
    baza_koszyki.zapisz(cel / "katalog.json", {"zatwierdzony": DATA_ZATWIERDZENIA, "pozycje": pozycje})
    baza_koszyki.zapisz(cel / "zdania.json", [{"nr": nr, "tekst": zdania_mapa[nr]} for nr in sorted(zdania_mapa)])
    baza_koszyki.zapisz(cel / "koszyki.json", wynik)
    return cel


def skrot_pozostalych(kopia: str | Path, wykluczone: set[tuple[int, int]], kolumny: list[str] | None = None):
    """Liczy (liczba_wierszy, kolumny, sha256) wszystkich wierszy `oferty` spoza `wykluczone`."""
    h, liczba = hashlib.sha256(), 0
    with sqlite3.connect(kopia) as db:
        if kolumny is None:
            kolumny = [r[1] for r in db.execute("PRAGMA table_info(oferty)").fetchall()]
        lista_kol = ", ".join(f'"{k}"' for k in kolumny)
        for wiersz in db.execute(f"SELECT tab, id, {lista_kol} FROM oferty ORDER BY tab, id"):
            if (wiersz[0], wiersz[1]) in wykluczone:
                continue
            liczba += 1
            h.update(json.dumps(list(wiersz[2:]), ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
    return liczba, kolumny, h.hexdigest()


def wprowadz_oferty(kopia: str | Path, oferty: list[dict]) -> None:
    """Ustawia w kopii bazy oferty jako „w grze” z kolumną „Wymogi” w stanie `ok`."""
    tabele = list(dict.fromkeys(o["tab"] for o in oferty))
    MagazynSqlite(SimpleNamespace(tabele=tabele), plik=str(kopia)).zamknij()
    odsiew_json = json.dumps({"status": W_GRZE}, ensure_ascii=False)
    with sqlite3.connect(kopia) as db:
        for o in oferty:
            wymogi_pole = wymogi_magazyn.wpis({
                "wersja_zapytania": WERSJA_ZAPYTANIA, "stan": STAN_OK,
                "kluczowe": o["kluczowe"], "mile_widziane": o["mile_widziane"],
            })["Wymogi"]
            if db.execute("SELECT 1 FROM oferty WHERE tab=? AND id=?", (o["tab"], o["id"])).fetchone():
                db.execute(
                    'UPDATE oferty SET status_aplikacji="", triaz="KANDYDAT", ocena_wstepna="", '
                    '"Dopasowanie wymogów"="", odsiew_skryptem=?, wymogi=? WHERE tab=? AND id=?',
                    (odsiew_json, wymogi_pole, o["tab"], o["id"]),
                )
            else:
                db.execute(
                    'INSERT INTO oferty (tab, id, tytul, firma, status_aplikacji, triaz, ocena_wstepna, '
                    '"Dopasowanie wymogów", odsiew_skryptem, wymogi) VALUES (?, ?, ?, ?, "", "KANDYDAT", "", "", ?, ?)',
                    (o["tab"], o["id"], o["tytul"], o["firma"], odsiew_json, wymogi_pole),
                )
        db.commit()


def _zapisz_konfiguracje_tymczasowa(kat: Path, kopia: Path, tabele: list[int], uzyj_dubli: bool):
    shutil.copy(KORZEN / "config" / "przyklad" / "systemy.toml", kat / "systemy.toml")
    (kat / "modele.toml").write_text('[model]\ndostawca = "claude-cli"\nmodel = "odtworzenie-prototypu"\n', encoding="utf-8")
    tabele_toml = ", ".join(str(t) for t in tabele)
    kopia_str, dane_str = json.dumps(str(Path(kopia).resolve())), json.dumps(str((kat / "dane").resolve()))
    automat_toml = kat / "automat.toml"
    automat_toml.write_text(
        f'poziom = 1\nmagazyn = "sqlite"\nokno_dni = 7\nprogi_kolejki = [85, 75]\nlimit_cv_dziennie = 999\n'
        f'prog_masowy = 20\nprzelom_dnia = "18:00"\nauto_odrzut_powody = ["rola wygasła"]\n\n'
        f'[sqlite]\nplik = {kopia_str}\ntabele = [{tabele_toml}]\n\n'
        f'[sciezki]\nwyniki = {json.dumps(str((kat / "wyniki").resolve()))}\n'
        f'stan_db = {json.dumps(str((kat / "stan.db").resolve()))}\ndane = {dane_str}\n\n'
        f'[strona]\nbind = "127.0.0.1"\nport = 18899\ntoken = "odtworzenie-oceny-wymogow"\n\n'
        f'[potok]\nmin_wolna_pamiec_mb = 1\nmax_obciazenie = 999\n',
        encoding="utf-8",
    )
    odsiew_toml = kat / "odsiew.toml"
    odsiew_toml.write_text(
        f'magazyn = "sqlite"\n\n[sqlite]\nplik = {kopia_str}\ntabele = [{tabele_toml}]\n\n'
        f'[ocena]\nuzyj_oceny_dubla = {"true" if uzyj_dubli else "false"}\n',
        encoding="utf-8",
    )
    return odsiew_toml, automat_toml


def _porownaj_wyniki(kopia: Path, oferty: list[dict], katalog_ocen: Path) -> dict:
    with sqlite3.connect(kopia) as db:
        db.row_factory = sqlite3.Row
        wiersze = {
            o["oferta"]: dict(r) if (r := db.execute(
                'SELECT ocena_wstepna, "Dopasowanie wymogów" as dopasowanie, powod_odsiewu '
                "FROM oferty WHERE tab=? AND id=?", (o["tab"], o["id"]),
            ).fetchone()) else {}
            for o in oferty
        }
    zestawienie, zgodne_proc, zgodne_znaki, razem_znakow = [], 0, 0, 0
    sumy_prod, sumy_proto = dict.fromkeys(ZNAKI, 0), dict.fromkeys(ZNAKI, 0)
    for o in oferty:
        ref_oceny = json.loads((katalog_ocen / f"ocena-{o['nn']:02d}.json").read_text(encoding="utf-8"))
        proto = policz(o["wymogi"], ref_oceny)
        for z, ile in proto["liczby"].items():
            sumy_proto[z] += ile
        w = wiersze[o["oferta"]]
        dop = dopasowanie_magazyn.odczytaj(w) or {}
        proc_prod, ocena_txt = dop.get("procent"), str(w.get("ocena_wstepna") or "")
        zgodny_p = proc_prod == proto["procent"] and (proc_prod is None or ocena_txt.startswith(f"{proc_prod}%"))
        zgodne_proc += int(zgodny_p)
        pozycje = dop.get("pozycje") or []
        for p in pozycje:
            if p.get("znak") in sumy_prod:
                sumy_prod[p["znak"]] += 1
        razem_znakow += len(ref_oceny)
        zgodne_o = sum(
            poz.get("nr") == idx and poz.get("typ") == wym["typ"] and poz.get("wymog") == wym["tekst"]
            and poz.get("koszyk") == ref["koszyk"] and poz.get("znak") == ref["ocena"]
            for idx, (poz, ref, wym) in enumerate(zip(pozycje, ref_oceny, o["wymogi"]), 1)
        ) if len(pozycje) == len(ref_oceny) else 0
        zgodne_znaki += zgodne_o
        zestawienie.append({
            "nn": o["nn"], "oferta": o["oferta"], "procent_prototyp": proto["procent"],
            "procent_produkcja": proc_prod, "ocena_wstepna": ocena_txt, "zgodny_procent": zgodny_p,
            "zgodne_znaki": zgodne_o, "razem_znakow": len(ref_oceny), "pozycji_produkcji": len(pozycje),
        })
    kol = lambda k: [r["nn"] for r in sorted(zestawienie, key=lambda r: (r[k] is None, -(r[k] or 0), r["nn"]))]
    kol_prod, kol_proto = kol("procent_produkcja"), kol("procent_prototyp")
    return {
        "oferty": zestawienie, "zgodne_procenty": (zgodne_proc, len(oferty)),
        "zgodne_znaki": (zgodne_znaki, razem_znakow), "sumy_znakow": sumy_prod, "sumy_znakow_prototyp": sumy_proto,
        "kolejnosc_produkcji": kol_prod, "kolejnosc_prototypu": kol_proto, "kolejnosc_zgodna": kol_prod == kol_proto,
    }


def odtworz(kopia, wymogi, oceny, koszyki, katalog_v2, *, uzyj_dubli: bool = True) -> dict:
    """Wprowadza oferty do kopii bazy, uruchamia `odsiew.ocena_uruchom` z odtwarzaczem i zwraca raport."""
    kopia_p, oferty = Path(kopia), oferty_z_pliku(wymogi)
    wykluczone = {(o["tab"], o["id"]) for o in oferty}
    poz_liczba_przed, kolumny, poz_skrot_przed = skrot_pozostalych(kopia_p, wykluczone)
    wprowadz_oferty(kopia_p, oferty)
    odtwarzacz, tabele = Odtwarzacz(oceny, oferty=oferty), list(dict.fromkeys(o["tab"] for o in oferty))
    with TemporaryDirectory(prefix="ocena-odtworz-") as tmp:
        kat = Path(tmp)
        przygotuj_koszyki(koszyki, katalog_v2, kat / "dane")
        odsiew_toml, automat_toml = _zapisz_konfiguracje_tymczasowa(kat, kopia_p, tabele, uzyj_dubli)
        start = time.monotonic()
        bieg = ocena_uruchom.uruchom(
            ["--config", str(odsiew_toml), "--config-automatu", str(automat_toml), "--bez-drugiego"],
            brama=odtwarzacz,
        )
        czas_s = round(time.monotonic() - start, 3)
    poz_liczba_po, _, poz_skrot_po = skrot_pozostalych(kopia_p, wykluczone, kolumny)
    return {
        **_porownaj_wyniki(kopia_p, oferty, Path(oceny)),
        "bieg": bieg, "odtworzone_oferty": len(odtwarzacz.odtworzone), "uzyj_dubli": uzyj_dubli,
        "pozostale_liczba": poz_liczba_po, "pozostale_skrot_przed": poz_skrot_przed, "pozostale_skrot_po": poz_skrot_po,
        "pozostale_bez_zmian": poz_liczba_przed == poz_liczba_po and poz_skrot_przed == poz_skrot_po, "czas_s": czas_s,
    }
