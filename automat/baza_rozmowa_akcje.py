"""Akcje ekranu rozmowy uzupełniającej (bez HTTP): start rozmowy, odpowiedzi z ekranu → propozycje, zapis zatwierdzonych.

Logikę rozmowy (pytania, ekrany, propozycje, zapis) mają `baza_rozmowa` i `baza_propozycja`; tu jest tylko to, czego
potrzebuje strona: odczyt odpowiedzi z pól formularza, przechowanie propozycji między „Dalej” a „Zapisz” w
`<dane>/_rozmowa_prop/<id>.json` i jednorazowe przejęcie ich przy zapisie (podwójny klik daje 409, nie dubel).
Do bazy trafia tylko to, co użytkownik zaznaczył „zapisz” albo „dopisz jako nowy”. Błąd użytkownika to `Odmowa`.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import time
from pathlib import Path

from automat import baza_akcje as ba
from automat import baza_czytaj as bc
from automat import baza_model as bm
from automat import baza_odpowiedz as bo
from automat import baza_propozycja as bp
from automat import baza_rozmowa as br
from automat import baza_zapis as bz
from automat import konfiguracja
from automat.brama import BladOdpowiedzi
from automat.magazyn import ZRODLO_STRONA

Odmowa = ba.Odmowa
KATALOG = "_rozmowa_prop"
RX_ID = re.compile(r"^[0-9a-f]{16}$")
WYBORY = ("zapisz", "nowy", "nie")
WAZNOSC_S = 24 * 3600  # propozycje czekają na zatwierdzenie najwyżej dobę


def brama_etapu(kon, etap: str) -> tuple:
    """(Brama, model, wysiłek) etapu z modele.toml obok konfiguracji albo z CV_MATCH_MODELE; testy podmieniają tę funkcję."""
    plik = konfiguracja.modele_plik.znajdz(katalog_obok=getattr(kon, "katalog", None))
    if plik is None:
        raise Odmowa(503, "Brak ustawień modelu AI (plik modele.toml).")
    try:
        return bm.brama_z_pliku(str(plik), etap, kon=kon)
    except (konfiguracja.modele_plik.BladPlikuModeli, OSError, KeyError) as e:
        raise Odmowa(503, "Brak ustawień modelu AI (plik modele.toml).") from e


def stanowiska_kandydata(kon) -> list[str]:
    """Szukane stanowiska: z karty kandydata, a gdy pusto, z grup LinkedIna (`baza_rozmowa_stanowiska.szukane`)."""
    from automat import baza_rozmowa_stanowiska as brs

    return brs.szukane(kon)


def rozmowa(kon, stan=None, utworz: bool = True) -> dict | None:
    """Zapisana rozmowa albo nowa (paczki 1-4 kodem, paczka 5 modelem tylko gdy kandydat ma stanowiska).

    None = baza jeszcze pusta albo (przy `utworz=False`, czyli w podglądzie `--na-sucho`) rozmowy jeszcze nie ma:
    wtedy nic się nie zapisuje i nie wołamy modelu. Błąd modelu przy paczce 5 zostawia paczki 1-4.
    """
    dane = ba.dane_kandydata(kon)
    if (r := br.wczytaj(dane)) is not None or not utworz:
        return r
    stanowiska = stanowiska_kandydata(kon)
    brama, model, wysilek = None, "", ""
    if stanowiska:
        try:
            brama, model, wysilek = brama_etapu(kon, "baza_pytania")
        except Odmowa:
            brama = None  # bez modelu zostają paczki 1-4
    bledy_modelu = (BladOdpowiedzi,) + (
        (brama.BladModelu,) if brama is not None else ()
    )
    try:
        try:
            return br.zacznij(dane, stanowiska, brama, model, stan, wysilek)
        except bledy_modelu:
            return br.zacznij(dane, stanowiska, None)
    except bc.BladBazy:
        return None


def cyfry(tekst: str) -> bool:
    """Tylko cyfry ASCII (str.isdigit przepuszcza też np. „²”, a int() na nich rzuca)."""
    return tekst.isascii() and tekst.isdigit()


def _szczegoly(p: dict, pola: dict) -> str:
    """Opcjonalny dopisek z pola „Dopisz szczegóły”, oczyszczony z adnotacji źródła i znaków ⛔/⚠."""
    tekst = " ".join(pola.get(f"d_{p['id']}", "").split())[:500]
    return tekst.replace("_(potw.", "(potw.").lstrip("⛔⚠ ").strip()


def _dopisz_szczegoly(propozycje: list[dict], szczegoly: str) -> None:
    """Dopisuje szczegóły użytkownika do propozycji z pytań wyboru, zanim trafią na ekran zatwierdzania."""
    if not szczegoly:
        return
    for prop in propozycje:
        tresc = (prop.get("tresc") or "").rstrip()
        if not tresc:
            continue
        if tresc.endswith("."):
            prop["tresc"] = f"{tresc[:-1]} ({szczegoly})."
        else:
            prop["tresc"] = f"{tresc} ({szczegoly})"


def _odpowiedz(p: dict, pola: dict):
    """Odpowiedź na pytanie z pól formularza albo None (pominięte lub puste)."""
    id_ = p["id"]
    if pola.get(f"p_{id_}") == "1":
        return None
    opcje = p.get("opcje", [])
    if p["typ"] == "tekst":
        glowna = " ".join(pola.get(f"o_{id_}", "").split())
        dodatkowa = _szczegoly(p, pola)
        return " ".join(x for x in (glowna, dodatkowa) if x) or None
    if p["typ"] == "wybor_wiele":
        wybrane = [o for k, o in enumerate(opcje) if pola.get(f"o_{id_}_{k}") == "1"]
        return wybrane or None
    wartosc = pola.get(f"o_{id_}", "")
    if not cyfry(wartosc) or int(wartosc) >= len(opcje):
        return None
    if p["typ"] == "jezyk":
        return {
            "poziom": opcje[int(wartosc)],
            "codziennie": pola.get(f"c_{id_}") == "1",
        }
    return opcje[int(wartosc)]


def _pytania_do_obslugi(r: dict, pola: dict) -> list[dict]:
    """Jedno pytanie (pole `pytanie` z nowego ekranu) albo cały ekran (zgodność wstecz z `ekran`)."""
    if "pytanie" in pola:
        id_ = pola.get("pytanie", "")
        p = next((x for x in r["pytania"] if x["id"] == id_), None)
        if p is None:
            raise Odmowa(400, "Nieprawidłowe pytanie rozmowy.")
        return [p]
    n = pola.get("ekran", "")
    if not cyfry(n) or not 1 <= int(n) <= br.liczba_ekranow(r):
        raise Odmowa(400, "Nieprawidłowy ekran rozmowy.")
    return br.ekran(r, int(n) - 1)


def _posprzataj(dane: Path) -> None:
    """Kasuje propozycje porzucone dawniej niż `WAZNOSC_S` (komunikat „wygasły” mówi prawdę)."""
    for f in (dane / KATALOG).glob("*.json*"):
        try:
            if time.time() - f.stat().st_mtime > WAZNOSC_S:
                f.unlink()
        except OSError:
            pass


def _plik(dane: Path, id_: str) -> Path:
    if not RX_ID.match(id_ or ""):
        raise Odmowa(400, "Nieprawidłowy numer propozycji. Odpowiedz jeszcze raz.")
    return dane / KATALOG / f"{id_}.json"

def odpowiedzi(kon, stan, pola: dict) -> tuple[str | None, list[dict]]:
    """Przetwarza odpowiedzi i zwraca (id zestawu, propozycje) przed zatwierdzeniem zapisu."""
    dane = ba.dane_kandydata(kon)
    r = br.wczytaj(dane)
    if r is None:
        raise Odmowa(404, "Rozmowa jeszcze się nie zaczęła.")
    _posprzataj(dane)
    lista = _pytania_do_obslugi(r, pola)
    brama = None
    wszystkie = []
    for p in lista:
        if p["stan"] != "nowe":
            continue
        if pola.get("brak") == "1" and pola.get("pytanie") == p["id"]:
            if not bo.mozna_wykluczyc_doswiadczenie(p):
                raise Odmowa(400, "Ta odpowiedź jest dostępna przy pytaniach o doświadczenie.")
            wszystkie.append(bo.propozycja_braku_doswiadczenia(dane, p))
            continue
        odp = _odpowiedz(p, pola)
        if odp is None:
            br.pomin(dane, p["id"])
            continue
        recznie = p["typ"] == "tekst" and pola.get("recznie") == "1"
        if p["typ"] == "tekst" and len(odp) > bo.MAKS_ODPOWIEDZ:
            raise Odmowa(400, f"Odpowiedź może mieć do {bo.MAKS_ODPOWIEDZ} znaków.")
        if p["typ"] == "tekst" and not recznie and brama is None:
            try:
                brama = brama_etapu(kon, "baza_odpowiedz")
            except Odmowa as e:
                raise Odmowa(
                    e.kod, "Asystent chwilowo nie odpowiada. Możesz zapisać odpowiedź własnymi słowami."
                ) from e
        b, model, wysilek = brama or (None, "", "")
        bledy_modelu = (BladOdpowiedzi,) + ((b.BladModelu,) if b is not None else ())
        try:
            if recznie:
                prop = bo.propozycja_reczna(dane, p, odp)
                props = [prop] if prop else []
            else:
                props = br.odpowiedz(dane, p["id"], odp, b, model, stan, wysilek)
        except bledy_modelu as e:
            raise Odmowa(
                502,
                "Asystent nie odczytał odpowiedzi. Możesz zapisać odpowiedź własnymi słowami.",
            ) from e
        except br.BladRozmowy as e:
            raise Odmowa(400, "Tego pytania nie da się teraz zapisać.") from e
        if props:
            if p["typ"] != "tekst":
                _dopisz_szczegoly(props, _szczegoly(p, pola))
            wszystkie += props
        else:
            br.pomin(dane, p["id"])
    if not wszystkie:
        return None, []
    id_ = secrets.token_hex(8)
    plik = _plik(dane, id_)
    plik.parent.mkdir(parents=True, exist_ok=True)
    plik.write_text(
        json.dumps({"propozycje": wszystkie}, ensure_ascii=False), encoding="utf-8"
    )
    return id_, wszystkie

def _wybory(propozycje: list[dict], pola: dict) -> list[str]:
    """Wybór dla każdej propozycji; przetworzone w poprzedniej próbie („wynik”) i bez treści nie wymagają wyboru."""
    wybory = []
    for i, p in enumerate(propozycje):
        if p.get("wynik") or not p.get("tresc"):
            wybory.append("")
            continue
        w = pola.get(f"w{i}", "")
        if w not in WYBORY or (w == "nowy" and p.get("rodzaj") != "zastap"):
            raise Odmowa(400, "Wybierz dla każdej propozycji: zapisz albo nie zapisuj.")
        wybory.append(w)
    return wybory


def zapisz(kon, pola: dict) -> None:
    """Zapisuje zaznaczone propozycje. Przejmuje je jednorazowo (drugi klik: 409).

    Błąd w środku serii oddaje CAŁĄ listę do ponownej próby, z oznaczeniem („wynik”) tych, które już przetworzono:
    numery pól `w<i>` zostają takie same jak na stronie, a przetworzone nie zapiszą się drugi raz.
    """
    dane = ba.dane_kandydata(kon)
    plik = _plik(dane, pola.get("rozmowa", ""))
    przejete = plik.with_name(plik.name + ".zapis")
    try:
        os.replace(plik, przejete)
    except FileNotFoundError as e:
        raise Odmowa(
            409,
            "Te propozycje zostały już zapisane albo wygasły. Odpowiedz jeszcze raz.",
        ) from e
    propozycje = json.loads(przejete.read_text(encoding="utf-8"))["propozycje"]
    try:
        wybory = _wybory(propozycje, pola)
        for p, w in zip(propozycje, wybory, strict=True):
            if not w:
                continue
            if w == "nie":
                p["wynik"] = "odrzucono"
            else:
                br.zatwierdz(
                    dane,
                    [p if w == "zapisz" else bp.jako_nowy(p)],
                    kto=ZRODLO_STRONA,
                )
                p["wynik"] = "zapisano"
        zapisane = {p["pytanie"] for p in propozycje if p.get("wynik") == "zapisano"}
        for p in propozycje:
            if p.get("wynik") == "odrzucono" and p["pytanie"] not in zapisane:
                br.pomin(dane, p["pytanie"])
    except bz.KonfliktZapisu as e:
        _oddaj(przejete, plik, propozycje)
        raise Odmowa(
            409,
            "Ktoś zmienił ten fakt w międzyczasie. Odśwież stronę i odpowiedz jeszcze raz.",
        ) from e
    except bz.BladZapisu as e:
        _oddaj(przejete, plik, propozycje)
        raise Odmowa(400, str(e)) from e
    except Exception:
        _oddaj(przejete, plik, propozycje)
        raise
    przejete.unlink(missing_ok=True)


def _oddaj(przejete: Path, plik: Path, propozycje: list[dict]) -> None:
    """Przywraca plik propozycji (z oznaczeniem przetworzonych), żeby ponowne wysłanie formularza miało te same numery pól."""
    przejete.write_text(
        json.dumps({"propozycje": propozycje}, ensure_ascii=False), encoding="utf-8"
    )
    os.replace(przejete, plik)
