"""Ocena jednego wymogu oferty do użycia przez panel: opcjonalne klucze zdań albo cała baza, zapis i przeliczenie procentu."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from automat import polityka_oceny
from automat.baza_akcje import dane_kandydata
from automat.dopasowanie_wymogow import BRAK, CZESCIOWE, policz, znak
from automat.magazyn import Magazyn
from automat.ustawienia_schemat import sciezki_plikow
from odsiew import dopasowanie_magazyn as zapis
from odsiew.ocena_wymogow_drugie import indeks_zdan_z_danych, sprawdz_wymogi, zastosuj_wyniki
from odsiew.ustawienia import brama_modelu


def _wiersz_oferty(mag, oferta) -> tuple[int, int, dict]:
    if isinstance(oferta, tuple) and len(oferta) == 2:
        tab, wiersz_id = int(oferta[0]), int(oferta[1])
        return tab, wiersz_id, mag.wiersz(tab, wiersz_id)
    tab = int(oferta["tab"])
    wiersz_id = int(oferta["id"])
    return tab, wiersz_id, dict(oferta)


def _przelicz_pozycje(pozycje: list[dict], punktacja: dict) -> dict:
    wymogi = [{"typ": p["typ"], "tekst": p["wymog"]} for p in pozycje]
    oceny = [{"nr": p["nr"], "ocena": p["znak"]} for p in pozycje]
    return policz(wymogi, oceny, **punktacja)


def _model_i_wysilek(kon, ustawienia_odsiewu: dict, model: str | None, wysilek: str | None, brama) -> tuple[str, str | None]:
    if model is not None:
        return model, wysilek
    if brama is None:
        plik_odsiewu = sciezki_plikow(kon)["O"] if hasattr(kon, "katalog") else Path(getattr(kon, "plik", ".")).with_name("odsiew.toml")
        brama_modelu.skonfiguruj_z_plikow(ustawienia_odsiewu, plik_odsiewu.parent, sciezka_automatu=getattr(kon, "plik", None))
    return brama_modelu.USTAWIENIA["ocena_wymogow"], wysilek


def _katalog_danych(kon, dane: Path | None) -> Path:
    if dane is not None:
        return Path(dane)
    if hasattr(kon, "__getitem__"):
        return dane_kandydata(kon)
    sciezki = (getattr(kon, "dane", None) or {}).get("sciezki") or {}
    return Path(sciezki["dane"]).expanduser()


def ocen_jeden_wymog(
    kon,
    oferta: dict | tuple[int, int],
    nr_wymogu: int,
    klucze_zdan: Iterable[str] = (),
    *,
    magazyn=None,
    brama=None,
    model: str | None = None,
    wysilek: str | None = None,
    dane: Path | None = None,
    ustawienia_odsiewu: dict | None = None,
    log=None,
) -> dict:
    """Ocenia jeden wymóg oferty wobec wskazanych kluczy zdań (albo całej bazy), przelicza procent i zapisuje wynik."""
    wlasny_mag = magazyn is None
    mag = Magazyn(kon) if wlasny_mag else magazyn
    try:
        tab, wiersz_id, wiersz = _wiersz_oferty(mag, oferta)
        dopasowanie = zapis.odczytaj(wiersz)
        if not dopasowanie or dopasowanie.get("stan") not in ("ok", "brak_procentu") or not dopasowanie.get("pozycje"):
            raise ValueError("oferta nie ma zapisanej oceny wymogów")

        pozycje = list(dopasowanie["pozycje"])
        cel = next((p for p in pozycje if p.get("nr") == nr_wymogu), None)
        if cel is None:
            raise ValueError(f"brak wymogu nr {nr_wymogu}")

        dane_kat = _katalog_danych(kon, dane)
        wg_nr, wg_klucza, _ = indeks_zdan_z_danych(dane_kat)
        klucze = [str(k).strip() for k in (klucze_zdan or ()) if str(k).strip()]
        wskazane_sugestia = bool(klucze)
        wybrane = (
            {z["nr"]: z for k in klucze if (z := wg_klucza.get(k)) is not None}
            if wskazane_sugestia
            else wg_nr
        )

        stary_znak = znak(cel.get("znak"))
        if stary_znak not in (CZESCIOWE, BRAK) or not wybrane:
            return {
                "zmieniono": False,
                "poprawione_wymogi": 0,
                "wynik": dopasowanie,
                "ocena_wstepna": str(wiersz.get("Ocena wstępna") or wiersz.get("ocena") or ""),
                "pozycja": dict(cel),
            }

        ust = polityka_oceny.wczytaj_dane_konta(kon) if ustawienia_odsiewu is None else ustawienia_odsiewu
        punktacja = polityka_oceny.punktacja_wymogow(ust)
        model_wyw, wysilek_wyw = _model_i_wysilek(kon, ust, model, wysilek, brama)

        try:
            wyniki_modelu = sprawdz_wymogi(
                [{"nr": nr_wymogu, "wymog": cel["wymog"]}],
                wybrane,
                model_wyw,
                brama=brama,
                wysilek=wysilek_wyw,
                log=log,
                wskazane_sugestia=wskazane_sugestia,
            )
        except Exception as e:  # noqa: BLE001 — błąd modelu nie może zepsuć zapisanej oceny oferty
            if log:
                log(f"  [ocena jednego wymogu] błąd: {e}")
            return {
                "zmieniono": False,
                "poprawione_wymogi": 0,
                "blad": str(e),
                "wynik": dopasowanie,
                "ocena_wstepna": str(wiersz.get("Ocena wstępna") or wiersz.get("ocena") or ""),
                "pozycja": dict(cel),
            }

        nowe_pozycje, podniesione = zastosuj_wyniki(pozycje, wyniki_modelu, wybrane, tylko_nr={nr_wymogu})
        wyliczenie = _przelicz_pozycje(nowe_pozycje, punktacja)
        nowy_wynik = zapis.zaktualizuj_wynik(dopasowanie, nowe_pozycje, wyliczenie)
        ocena_txt = zapis.tekst_oceny(nowy_wynik)
        powod_odsiewu = wiersz.get("Powód odsiewu") if "Powód odsiewu" in wiersz else wiersz.get("powod_odsiewu")
        wpis = {"id": wiersz_id, **zapis.wpis(nowy_wynik, ocena_txt, powod_odsiewu)}
        mag.zapisz_odsiew(tab, [wpis])

        pozycja_po = next(p for p in nowe_pozycje if p["nr"] == nr_wymogu)
        return {
            "zmieniono": podniesione > 0,
            "poprawione_wymogi": podniesione,
            "wynik": nowy_wynik,
            "ocena_wstepna": ocena_txt,
            "pozycja": pozycja_po,
        }
    finally:
        if wlasny_mag and hasattr(mag, "zamknij"):
            mag.zamknij()
