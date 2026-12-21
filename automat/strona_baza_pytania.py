"""Ekran `/baza/pytania` (zbiorcze uzupełnianie pytań i faktów): kolejka, jedno pytanie na ekran i obsługa formularzy.

Układ i teksty z makiety `docs/wyglad-2026-12/zbiorcze-uzupelnianie.html`: karta postępu z filtrami kolejki
(`?filtr=blokuje|baza`), bieżące pytanie (`?pytanie=<id>` wskazuje inne z kolejki), „Następne w kolejce” i zwijana lista
ukończonych. Pytania z `pytania.md` ofert i zbiorcze pytania z ocen składa `zbiorcze_kolejka`, karty `zbiorcze_ekran`.
"""

from __future__ import annotations

import hmac
import re
from html import escape
from pathlib import Path

from automat import baza_model as bm
from automat import baza_odpowiedz as bo
from automat import baza_pytania as bq
from automat import baza_zapis as bz
from automat import dane as katalog_danych
from automat import konfiguracja, rama, slad_etapy, strona, strona_baza_pytania_ocena as sbpo
from automat import stan as st
from automat import zbiorcze_czesci as zc
from automat import zbiorcze_ekran as ze
from automat import zbiorcze_kolejka as zk
from automat import zbiorcze_lista as zl
from automat.strona_widok import Widok
from automat.tekst_odsylacze import bez_odsylaczy
from automat.tekst_odwolania_bazy import bez_odwolan_bazy

ADRES = "baza/pytania"
TYTUL = "Tryb zbiorczego uzupełniania pytań i faktów"
AKCJE = ("odpowiedz", "recznie", "zapisz", "odrzuc", "brak", "pomin", "rozstrzygnij_ocena", "pomin_ocena")
GDZIE = {
    "baza": ("Zapisane w Twojej bazie faktów.", "Baza faktów"),
    "granica": ("Zapisane jako rzecz, której nie wolno sugerować w dokumentach.", "Zapisano jako zakaz"),
    "oferta": ("Zapisane przy tej ofercie.", "Przy ofercie"),
}
# ścieżka albo plik (także z katalogami przed nazwą) razem z numerem linii po dwukropku: „notatki/plik.md:153” to jeden ślad
RX_SCIEZKA = (
    r"(?:(?<!\w)(?:~?/|config/)[\w./~-]*[\w/~-]|(?<![\w/-])(?:[\w.-]+/)*[\w-]+\.(?:toml|md|pdf|json|html|txt|py|db|lock)\b)"
    r"(?::\d+(?:[-–]\d+)?(?!\d))?"
)
RX_KLUCZ = r"\b(?:sciezki|poczta|potok|baserow|wysylka|strona|modele|kandydat)\.[\w.]+"


def _ludzki(tekst: str) -> str:
    """Treść pytania bez śladów technicznych: odwołania do bazy faktów, ścieżki, nazwy plików i klucze ustawień to słowa."""
    t = bez_odwolan_bazy(str(tekst).split("Traceback")[0])
    t = bez_odsylaczy(re.sub(rf"\bw\s+(?:{RX_SCIEZKA}|{RX_KLUCZ})", "w ustawieniach", t))
    t = re.sub(RX_SCIEZKA, "pliku", t)
    return " ".join(re.sub(RX_KLUCZ, "ustawienia", t).split())


def _zastosuj_szkic(oferty: list[dict], szkic: tuple) -> None:
    """Przywraca w polu wpisaną odpowiedź po błędzie (szkic to (tab, wiersz, id pytania, tekst))."""
    tab, wiersz, id_, tekst = szkic
    for o in oferty:
        if (o["tab"], o["wiersz"]) == (tab, wiersz):
            for p in o["pytania"]:
                if p["id"] == id_:
                    p["odpowiedz"] = tekst


def _rodzaj_wiersza(poz: dict) -> tuple[str, str]:
    etykieta, klasa, _ = ze.ETYKIETY[poz["rodzaj"]]
    return klasa, etykieta


def _typ_wiersza(poz: dict) -> str:
    ile = len(ze.OPCJE_OCENY) if poz["zrodlo"] == "ocena" else len(poz["p"].get("opcje") or [])
    return zl.typ_odpowiedzi(ile)


def _nastepne(kolejka: list[dict], biezace: dict, filtr: str) -> str:
    reszta = [x for x in kolejka if x["id"] != biezace["id"]]
    if not reszta:
        return ""
    wiersze = [
        zl.wiersz_nastepnego(
            zl.adres_ekranu(ADRES, filtr, x["id"]), _ludzki(x["pytanie"]), _rodzaj_wiersza(x), len(x["oferty"]),
            _typ_wiersza(x),
        )
        for x in reszta
    ]
    return zl.karta_nastepnych(wiersze)


def _ukonczone(pozycje: list[dict]) -> str:
    gotowe = zk.ukonczone(pozycje)
    elementy = []
    for x in gotowe:
        firma = x["oferta"]["firma"] or "Oferta"
        if x["stan"] == "pominiete":
            elementy.append(zl.pozycja_ukonczona(_ludzki(x["pytanie"]), f"{firma} · Pominięte.", "Pominięte"))
            continue
        opis, odznaka = GDZIE.get(x["p"].get("gdzie", ""), ("Zapisane.", "Zapisane"))
        elementy.append(
            zl.pozycja_ukonczona(_ludzki(x["pytanie"]), f"{firma} · {opis}", odznaka, x["p"].get("gdzie") == "granica")
        )
    return zl.karta_ukonczonych("".join(elementy), len(gotowe))


def _koniec_filtru(filtr: str, liczniki: dict) -> str:
    """Karta, gdy w wybranym filtrze nie ma już pytań, choć w drugim jeszcze są."""
    if filtr == zk.BLOKUJE:
        tytul, inny = "Wszystkie pytania wstrzymujące CV zostały odblokowane", zk.BAZA
        n = liczniki[inny]
        zostalo = "Zostały" if (2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14) else "Zostało"
        opis = f"Żadna oferta nie czeka już na obowiązkowe odpowiedzi. {zostalo} jeszcze {zl.pytania_mianownik(n)} dla bazy faktów."
        przycisk = f"Przejdź do pytań dla bazy faktów ({n})"
    else:
        tytul, inny = "Wszystkie pytania dla bazy faktów są już uzupełnione", zk.BLOKUJE
        n = liczniki[inny]
        zostalo = "zostały" if (2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14) else "zostało"
        imieslow = "wstrzymujące" if (n == 1 or (2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14)) else "wstrzymujących"
        opis = f"Baza faktów jest uzupełniona. W kolejce {zostalo} jeszcze {zl.pytania_mianownik(n)} {imieslow} przygotowanie CV."
        przycisk = f"Przejdź do pytań wstrzymujących CV ({n})"
    akcje = zc.odnosnik(zl.adres_ekranu(ADRES, inny), przycisk) + zc.odnosnik("baza", "Wróć do widoku „Moje CV”", glowny=False)
    return zc.karta_koncowa(tytul, opis, akcje)


def _koniec_kolejki(pozycje: list[dict]) -> str:
    """Karta, gdy nic nie czeka: pusty ekran albo „wszystko ukończone” z licznikami zapisanych odpowiedzi i zakazów."""
    zapisane = [x for x in pozycje if x["stan"] == "zapisane"]
    if not pozycje:
        return zc.karta_koncowa(
            "Żadna oferta nie ma teraz pytań do Ciebie",
            "Gdy automat dopyta o coś przy ofercie, pytania pojawią się tutaj.",
            zc.odnosnik("baza", "Wróć do widoku „Moje CV”", glowny=False),
        )
    zakazy = sum(x["p"].get("gdzie") == "granica" for x in zapisane)
    oferty = {(o["tab"], o["wiersz"]) for x in zapisane for o in x["oferty"]}
    return zc.karta_koncowa(
        "Wszystkie pytania zostały uzupełnione",
        "Twoja baza faktów i deklaracje do formularzy są aktualne. Automat może teraz przygotować CV bez dodatkowych pytań.",
        zc.odnosnik("./", "Wróć do ofert w „Do zrobienia”") + zc.odnosnik("baza", "Przejrzyj zapisane wpisy w „Moje CV”", glowny=False),
        zc.statystyki([(len(zapisane) - zakazy, "Zapisane odpowiedzi"), (zakazy, "Zapisane zakazy"), (len(oferty), "Oferty z odpowiedziami")]),
    )


def strona_pytania(
    w: Widok, komunikat: str = "", stale: bool = False, szkic: tuple | None = None,
    zapytanie: dict | None = None, zadane: str = "",
) -> str:
    """Cała strona: kolejka pytań z ofert i z ocen (bez dubli), jedno pytanie na ekran, postęp i filtry."""
    z = w.kolejka_pytan
    if szkic:
        _zastosuj_szkic(z["oferty"], szkic)
    pozycje = zk.zbierz_grupy(w.s, w.wyniki, ukonczone=True, teczki=w.teczki_ofert) + z["pozycje"]
    filtr = zk.filtr_z_zapytania(zapytanie)
    zadane = zadane or ((zapytanie or {}).get("pytanie") or [""])[0]
    kolejka = zk.otwarte(pozycje, filtr)
    biezace = zk.biezace(kolejka, zadane)
    liczniki = zk.liczniki(pozycje)
    tresc = ""
    p = zk.postep(pozycje)
    if p["razem"] > 0:
        tresc += zc.karta_postepu(
            p["zapisane"], p["razem"], p["procent"],
            zl.filtry(ADRES, filtr, liczniki) if liczniki[zk.WSZYSTKIE] else "", zc.notatka_zapisu(),
        )
    if biezace:
        nr = kolejka.index(biezace) + 1
        tresc += ze.karta_pytania(w.zn, biezace, nr, len(kolejka), w.aktywna, filtr, stale, komunikat, _ludzki)
        tresc += _nastepne(kolejka, biezace, filtr)
    else:
        tresc += zc.alarm(komunikat)
        tresc += _koniec_filtru(filtr, liczniki) if liczniki[zk.WSZYSTKIE] else _koniec_kolejki(pozycje)
    if liczniki[zk.WSZYSTKIE]:
        tresc += _ukonczone(pozycje)
    return rama.zloz(
        w, TYTUL, "baza", zc.ekran("", tresc), arkusz_ekranu=rama.ADRES_ZBIORCZE,
        pasek_lewa=zc.naglowek_lewa(TYTUL), pasek_prawa=zc.naglowek_prawa(),
    )


def brama_modelu(kon) -> tuple:
    """(Brama, model, wysiłek) etapu odpowiedzi z modele.toml obok konfiguracji albo z CV_MATCH_MODELE; testy ją podmieniają."""
    plik = konfiguracja.modele_plik.znajdz(katalog_obok=getattr(kon, "katalog", None))
    if plik is None:
        raise bq.BladPytania("Asystent nie jest jeszcze skonfigurowany.")
    return bm.brama_z_pliku(str(plik), bo.ETAP, kon=kon)


def _wykonaj(kon, stan, kat: Path, pola: dict, dane, brama_fn, zapis_stalej) -> None:
    akcja, id_ = pola["akcja"], pola.get("id", "")
    tab, wiersz = int(pola["tab"]), int(pola["wiersz"])
    if akcja == "zapisz":
        bq.zatwierdz(dane, kat, tab, wiersz, id_)
    elif akcja == "odrzuc":
        bq.odrzuc(kat, id_)
    elif akcja == "pomin":
        bq.pomin(kat, id_)
    elif akcja == "brak":
        bq.odpowiedz_brak(dane, kat, tab, wiersz, id_)
    else:
        p = bq.znajdz_pytanie(kat, id_)
        brama, model, wysilek = None, "", ""
        if akcja == "odpowiedz" and p and p["rodzaj"] == "uzupełnij bazę":
            try:
                brama, model, wysilek = brama_fn(kon)
            except (Exception, SystemExit):  # zepsuty albo brakujący modele.toml to komunikat, nie błąd serwera
                brama = None
        bq.odpowiedz(
            dane, kat, id_, pola.get("odpowiedz", ""), brama, model, stan, wysilek,
            pola.get("stala") == "1", zapis_stalej, recznie=akcja == "recznie",
        )


def _adres_po_zapisie(pola: dict, kotwica: str = "", pytanie: str = "") -> str:
    """Adres po udanej czynności: ten sam ekran z zachowanym filtrem kolejki (jeśli formularz go przysłał)."""
    filtr = pola.get("filtr", "")
    return zl.adres_ekranu(ADRES, filtr if filtr in zk.FILTRY else zk.WSZYSTKIE, pytanie) + kotwica


@slad_etapy.klik_pytania
def obsluz(
    kon, stan, pola: dict, dane=None, brama_fn=brama_modelu, zapis_stalej=None, aktywna: bool = True,
    *, w: Widok | None = None,
) -> tuple[int, str, str]:
    """POST jednego przycisku z `/baza/pytania`: (kod, treść HTML albo komunikat, adres przekierowania względem tokenu).

    303 po udanej czynności; błąd użytkownika (pusta odpowiedź, asystent nie odpowiada, zmieniona linia) to 200 ze stroną
    i komunikatem; zły znacznik 403; zła akcja albo numer 400; oferta bez pytań 409.
    """
    token = kon["strona.token"]
    if not hmac.compare_digest(pola.get("znacznik", ""), strona.znacznik(token)):
        return 403, "zły znacznik formularza", ""
    if pola.get("akcja") not in AKCJE:
        return 400, "nieznana akcja", ""
    w = w if w is not None else Widok(kon, stan, strona.znacznik(token), aktywna)
    zapytanie = {"filtr": [pola["filtr"]]} if pola.get("filtr") in zk.FILTRY else {}
    if pola.get("akcja") in ("rozstrzygnij_ocena", "pomin_ocena"):
        if pola["akcja"] == "pomin_ocena":
            pola = {**pola, "odpowiedz": "pomin", "szczegoly": ""}
        blad = sbpo.obsluz_ocena(w, pola, dane)
        if not blad:
            return 303, "", _adres_po_zapisie(pola)
        zadane = zk.id_pozycji_grupy({"klucz": str(pola.get("klucz") or "").strip()})
        return 200, strona_pytania(w, blad, zapis_stalej is not None, None, zapytanie, zadane), ""
    try:
        tab, wiersz = int(pola.get("tab", "")), int(pola.get("wiersz", ""))
    except ValueError:
        return 400, "zły numer tabeli albo wiersza", ""
    if stan.stan_wiersza(tab, wiersz) not in bq.STANY_OFERT:
        return 409, "ta oferta nie ma już pytań do odpowiedzi", ""
    kat = w.teczki_ofert.get((tab, wiersz))
    if kat is None:
        return 404, "nie ma teczki tej oferty", ""
    dane = dane if dane is not None else katalog_danych.katalog(kon["sciezki"], kon["sciezki.repo"])
    blad = ""
    try:
        _wykonaj(kon, stan, kat, pola, dane, brama_fn, zapis_stalej)
    except bq.BladPytania as e:
        blad = str(e)
    except bz.KonfliktZapisu:
        try:
            bq.odrzuc(kat, pola.get("id", ""))
        except bq.BladPytania:  # drugie równoległe żądanie już to zrobiło
            pass
        blad = "Ten fakt zmienił się w międzyczasie. Odpowiedz jeszcze raz."
    except bz.BladZapisu as e:
        blad = str(e)
    except Exception as e:  # BladModelu bramy ma klasę zależną od dostawcy, więc rozpoznajemy go po nazwie
        if not isinstance(e, bm.BladOdpowiedzi) and type(e).__name__ != "BladModelu":
            raise
        blad = "Asystent nie odpowiedział. Możesz zapisać odpowiedź własnymi słowami."
    if not blad:
        pyt = f"o.{tab}.{wiersz}.{pola.get('id', '')}" if pola.get("akcja") == "odrzuc" else ""
        return 303, "", _adres_po_zapisie(pola, f"#o-{tab}-{wiersz}", pyt)
    szkic = (tab, wiersz, pola.get("id", ""), pola.get("odpowiedz", ""))
    zadane = f"o.{tab}.{wiersz}.{pola.get('id', '')}"
    return 200, strona_pytania(w, blad, zapis_stalej is not None, szkic, zapytanie, zadane), ""
