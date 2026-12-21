"""Operacje na bazie faktów, koszykach i granicach dla panelu „+ Uzupełnij” przy wymogach oferty.

Obsługuje odczyt nazw koszyków, sprawdzanie wykluczonych wymogów (`00-rdzen/swiadome-braki.md`),
zapis nowego faktu ze źródłem oferty i datą, oznaczenie nowych faktów w teczce z gotowym CV,
synchroniczną aktualizację koszyków przed ponowną oceną oraz zapis i cofnięcie granicy „Nie mam tego”.
"""

from __future__ import annotations

import datetime
import json
import re
import time
from pathlib import Path

from automat import (
    baza_akcje as ba,
    baza_czytaj as bc,
    baza_dziennik as bd,
    baza_koszyki as bk,
    baza_koszyki_nowe as bkn,
    baza_propozycja as bp,
    baza_zapis as bz,
    koszyki_panel,
    ocena_pytania as op,
    oferty_magazyn as om,
    rozstrzygniecia as roz,
    rozstrzygniecia_historia as rh,
    stan as st,
    stan_oferty_opis as opis_stanu,
    teczka,
)
from automat.dopasowanie_wymogow import BRAK, CZESCIOWE, znak
from automat.magazyn import Magazyn, ZRODLO_STRONA
from automat.ocena_wymogow_zadanie import slug
from odsiew import dopasowanie_magazyn as zapis

Odmowa = ba.Odmowa
_RX_PLIK_KOSZYKA = re.compile(r"\d+-(.+)\.json")
_RX_TEMAT_POGR = re.compile(r"\*\*([^*]+)\*\*")


def klucz_wymogu(tekst: str) -> str:
    """Znormalizowany klucz brzmienia wymogu (odporny na wielkość liter, spacje i skrócenie do 180 znaków)."""
    return " ".join(str(tekst or "").replace("*", "").split())[:180].rstrip().casefold()


def czysc_zdanie(tekst: str) -> str:
    """Czyści własne zdanie przed przekazaniem do modelu albo zapisem w bazie faktów."""
    return " ".join(str(tekst or "").split()).replace("_(potw.", "(potw.").lstrip("⛔⚠ ").strip()


def czy_wyslana(oferta: dict | None, a: dict | None = None) -> bool:
    """Czy zgłoszenie dla tej oferty zostało już wysłane (stan w `stan.db` albo status w magazynie)."""
    if a and a.get("stan") in (st.WYSLANA, st.WYSLANA_NIEPOTW):
        return True
    return bool(oferta) and om.zajeta(oferta) == "Wysłane"


def nazwy_koszykow(dane: Path | None) -> dict[str, str]:
    """Mapa `NN-slug.json -> Nazwa koszyka` z `koszyki.json` kandydata."""
    if not dane:
        return {}
    try:
        koszyki = json.loads((Path(dane).expanduser() / "koszyki" / "koszyki.json").read_text(encoding="utf-8"))["koszyki"]
        return {f"{int(k['nr']):02d}-{slug(k['nazwa'])}.json": str(k["nazwa"]) for k in koszyki}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def nazwa_koszyka(koszyk: str, mapa: dict[str, str] | None = None) -> str:
    """Czytelna nazwa koszyka (zamienia nazwę pliku `NN-slug.json` na nazwę z `koszyki.json`)."""
    k = str(koszyk or "").strip()
    if not k:
        return ""
    if mapa and k in mapa:
        return mapa[k]
    m = _RX_PLIK_KOSZYKA.fullmatch(k)
    return m.group(1).replace("-", " ") if m else k


def _temat_z_wpisu(wpis: dict) -> str:
    if nazwa := str(wpis.get("nazwa") or "").strip():
        return nazwa
    tresc = str(wpis.get("tresc") or "")
    if m := _RX_TEMAT_POGR.search(tresc):
        return m.group(1).strip()
    return tresc.split(" — ", 1)[0].strip()


def wykluczone_wymogi(dane: Path | None) -> set[str]:
    """Klucze wymogów oznaczonych zakazem `⛔` w `00-rdzen/swiadome-braki.md`."""
    if not dane:
        return set()
    try:
        wpisy = bp.wpisy_pliku(Path(dane).expanduser(), op.PLIK_BRAKOW)
    except (OSError, bc.BladBazy):
        return set()
    return {
        klucz_wymogu(_temat_z_wpisu(w))
        for w in wpisy
        if w.get("znacznik") == bc.ZAKAZ and klucz_wymogu(_temat_z_wpisu(w))
    }


def cofalne_braki_oferty(dane: Path | None, tab: int, wiersz: int) -> dict[str, str]:
    """Mapa `klucz_wymogu -> id_zmiany` dla niecofniętych wpisów „Nie mam tego” zapisanych z tej oferty."""
    if not dane:
        return {}
    sciezka = Path(dane).expanduser()
    aktywne = wykluczone_wymogi(sciezka)
    if not aktywne:
        return {}
    oferta_id = f"{int(tab)}/{int(wiersz)}"
    cofniete = bd.cofniete_ids(sciezka)
    wynik: dict[str, str] = {}
    for w in bd.czytaj(sciezka):
        if (
            w.get("akcja") != "dodaj"
            or w.get("plik") != op.PLIK_BRAKOW
            or str(w.get("oferta") or "") != oferta_id
            or w["id"] in cofniete
        ):
            continue
        m = _RX_TEMAT_POGR.search(str(w.get("linia_po") or ""))
        if not m:
            continue
        kl = klucz_wymogu(m.group(1))
        if kl in aktywne and kl not in wynik:
            wynik[kl] = str(w["id"])
    return wynik


def wczytaj_cel(kon, stan: st.Stan | None, tab: int, wiersz: int, nr: int, magazyn=None) -> tuple[object, bool, dict, dict, dict]:
    """Sprawdza ofertę (niewysłana, oceniona) i wskazany wymóg (`!` lub `✕`); otwiera magazyn, jeśli nie podano."""
    wlasny = magazyn is None
    mag = Magazyn(kon) if wlasny else magazyn

    def zamknij():
        if wlasny and hasattr(mag, "zamknij"):
            mag.zamknij()

    try:
        rekord = mag.wiersz(tab, wiersz)
    except Exception as e:
        zamknij()
        raise Odmowa(404, "Nie znaleziono tej oferty w magazynie.") from e
    a = stan.aplikacja(tab, wiersz) if stan is not None else None
    if czy_wyslana(rekord, a):
        zamknij()
        raise Odmowa(409, "Zgłoszenie zostało już wysłane — nie można uzupełniać wymogów.")
    dop = zapis.odczytaj(rekord)
    if not dop or dop.get("stan") not in ("ok", "brak_procentu") or not dop.get("pozycje"):
        zamknij()
        raise Odmowa(409, "Ta oferta nie ma jeszcze ocenionych wymogów.")
    cel = next((p for p in dop["pozycje"] if p.get("nr") == nr), None)
    if cel is None:
        zamknij()
        raise Odmowa(404, "Nie znaleziono wskazanego wymogu.")
    if znak(cel.get("znak")) not in (CZESCIOWE, BRAK):
        zamknij()
        raise Odmowa(409, "Ten wymóg nie wymaga już uzupełnienia.")
    return mag, wlasny, rekord, dop, cel


def zapisz_nowy_fakt_do_bazy(
    dane_kat: Path, tresc: str, tab: int, wiersz: int, firma: str, tytul: str, data: str, kto: str
) -> bool:
    """Dopisuje pojedynczy fakt do `10-umiejetnosci/odpowiedzi-z-ofert.md` ze źródłem (oferta, data), z deduplikacją."""
    istniejace = bp.wpisy_pliku(dane_kat, op.PLIK_FAKTOW)
    if any(op.klucz_pytania(w["tresc"]) == op.klucz_pytania(tresc) for w in istniejace):
        return False
    zrodlo = f"oferta {tab}/{wiersz}: {firma}; {tytul}"
    bz.dodaj(
        dane_kat, op.PLIK_FAKTOW, tresc, "", zrodlo, op.SEKCJA_FAKTOW,
        data=data, kto=kto, uzasadnienie=f"uzupełnienie wymogu w ofercie {tab}/{wiersz}", oferta=f"{tab}/{wiersz}",
    )
    return True


def oznacz_nowy_fakt_w_teczce(kon, tab: int, wiersz: int, wymog: str, tresc: str, kto: str) -> None:
    """Gdy oferta ma już napisane CV, zapisuje rozstrzygnięty wpis „tak” (`uzyto_w_cv=False`), aby zadziałał pasek poprawy CV."""
    wyniki = Path(kon["sciezki.wyniki"]).expanduser()
    kat = teczka.znajdz(wyniki, tab, wiersz)
    if kat is None or not opis_stanu.ma_cv(kat):
        return
    lista = roz.wczytaj(kat)
    if any(
        r.get("krok") == op.KROK and r.get("odpowiedz") == "tak" and not r.get("uzyto_w_cv")
        and op.klucz_pytania(r.get("wlasne_brzmienie", "")) == op.klucz_pytania(tresc)
        for r in lista
    ):
        return
    wpis = op.utworz_luke(rh.nastepny_nr(lista), wymog, tresc)
    wpis.update(
        zrodlo="uzupelnij_wymog", odpowiedz="tak", wlasne_brzmienie=tresc,
        kto=kto, kiedy=st.teraz(), zastosowano=True, uzyto_w_cv=False,
    )
    roz.zapisz(kat, lista + [wpis])


def synchronizuj_koszyk(kon, dane_kat: Path, brama_koszykow=None) -> str | None:
    """Synchronicznie dopisuje nowy fakt do koszyków przed oceną; przy błędzie zwraca komunikat i uruchamia tło."""
    if not (dane_kat / "koszyki" / "koszyki.json").is_file():
        koszyki_panel.po_zmianie_bazy(kon)
        return None
    for _ in range(25):
        try:
            bkn.synchronizuj(kon, dane_kat, brama=brama_koszykow)
            return None
        except bk.BiegJuzTrwa:
            time.sleep(0.2)
        except Exception as e:  # noqa: BLE001 — błąd modelu zostawia fakt w bazie
            koszyki_panel.po_zmianie_bazy(kon)
            return str(e)
    koszyki_panel.po_zmianie_bazy(kon)
    return "synchronizacja koszyków trwa zbyt długo"


def zapisz_granice_nie_mam(
    kon, stan: st.Stan | None, tab: int, wiersz: int, nr: int,
    *, magazyn=None, dzis: datetime.date | None = None, kto: str = ZRODLO_STRONA,
) -> dict:
    """Zapisuje granicę `⛔` w `00-rdzen/swiadome-braki.md` (jak „nie” w pytaniach z oceny) i zwraca `zmiana_id`."""
    mag, wlasny, rekord, _, cel = wczytaj_cel(kon, stan, tab, wiersz, nr, magazyn)
    try:
        dane_kat = ba.dane_kandydata(kon)
        wymog = str(cel.get("wymog") or "")
        data = (dzis or datetime.date.today()).isoformat()
        firma = str(rekord.get("firma") or "oferta").strip()
        tytul = str(rekord.get("tytul") or "stanowisko").strip()
        kl = klucz_wymogu(wymog)
        if kl not in wykluczone_wymogi(dane_kat):
            op._zapisz_do_bazy(
                dane_kat, "nie", wymog, "", firma, tytul, data,
                kto=kto, uzasadnienie=f"„Nie mam tego” przy wymogu oferty {tab}/{wiersz}", oferta=f"{tab}/{wiersz}",
            )
        wyniki_kat = Path(kon["sciezki.wyniki"]).expanduser()
        if wyniki_kat.is_dir():
            op._synchronizuj_inne_teczki(wyniki_kat, wyniki_kat / "__brak__", wymog, "nie", "", kto, st.teraz())
        zmiana_id = cofalne_braki_oferty(dane_kat, tab, wiersz).get(kl, "")
        if not zmiana_id:
            for w in bd.czytaj(dane_kat):
                if w.get("akcja") == "dodaj" and w.get("plik") == op.PLIK_BRAKOW and kl in klucz_wymogu(w.get("linia_po", "")):
                    zmiana_id = str(w["id"])
                    break
        return {"ok": True, "stan": "niemam", "zmiana_id": zmiana_id}
    finally:
        if wlasny and hasattr(mag, "zamknij"):
            mag.zamknij()


def cofnij_granice_nie_mam(kon, zmiana_id: str, *, kto: str = ZRODLO_STRONA) -> dict:
    """Cofa zapis „Nie mam tego” z `baza_dziennik` i przywraca przycisk „+ Uzupełnij”."""
    if not str(zmiana_id or "").strip():
        raise Odmowa(400, "Brak identyfikatora zmiany do cofnięcia.")
    dane_kat = ba.dane_kandydata(kon)
    try:
        bz.cofnij(dane_kat, str(zmiana_id).strip(), kto=kto, uzasadnienie="cofnięcie „Nie mam tego” z ekranu oferty")
    except (bz.BladZapisu, bz.KonfliktZapisu) as e:
        raise Odmowa(409, str(e)) from e
    return {"ok": True}
