"""Klucze, sygnatury ważności, komunikaty i synchronizacja równoległa kopii tego samego ogłoszenia.

Kopia to oferta tej samej firmy o tym samym tytule i identycznej treści ogłoszenia (po ujednoliceniu odstępów
i wielkości liter). Miasto i adres ogłoszenia mogą się różnić; podobna, ale nieidentyczna treść to nie kopia.
`KoordynatorKopii` zapewnia, że gdy dwie kopie trafią do tego samego kroku jednocześnie, druga czeka na wynik
pierwszej zamiast powtarzać wywołanie modelu.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from contextlib import contextmanager
from pathlib import Path

from automat.dedup import normalizuj_firme_tytul
from automat.ocena_wymogow_zadanie import SZABLON as SZABLON_OCENY
from automat.polityka_kanalu import polityka as polityka_kanalu
from odsiew import prompty, skrypt_zapis, ustawienia as ust
from odsiew.model_pol import klient, zapytanie
from odsiew.model_pol.tekst import bez_encji
from odsiew.ocena_wymogow_drugie import SZABLON as SZABLON_OCENY_DRUGIE
from odsiew.ustawienia import brama_modelu
from odsiew.wymogi_wynik import WERSJA_ZAPYTANIA

AKCJA_HISTORII = "wynik-kopii"
PREFIKS_KOMUNIKATU = "Wynik wzięty z tego samego ogłoszenia: "


def normalizuj_tekst(tekst) -> str:
    """Ujednolica encje HTML, odstępy i wielkość liter (z zachowaniem liter narodowych)."""
    return bez_encji(tekst).casefold()


def hash_opisu(opis) -> str:
    """Skrót SHA-256 znormalizowanej treści ogłoszenia albo pusty napis dla pustej treści."""
    norm = normalizuj_tekst(opis)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest() if norm else ""


def _pole(wiersz, *klucze: str) -> str:
    for k in klucze:
        if k in wiersz and wiersz[k] is not None:
            return str(wiersz[k])
    return ""


def klucz_kopii(wiersz) -> str:
    """Kanoniczny klucz kopii: ta sama firma, ten sam tytuł i identyczna treść ogłoszenia (bez miasta i URL)."""
    if not wiersz:
        return ""
    firma, tytul = normalizuj_firme_tytul(
        bez_encji(_pole(wiersz, "Company", "firma")),
        bez_encji(_pole(wiersz, "Job Title", "tytul")),
    )
    opis_h = hash_opisu(_pole(wiersz, "Job Description", "opis"))
    if not (firma and tytul and opis_h):
        return ""
    return f"{firma}|{tytul}|{opis_h}"


def numer_oferty(tab, row_id) -> str:
    """Jednolity numer oferty `tab/id` (albo samo `id`, gdy brak tabeli)."""
    return f"{int(tab)}/{int(row_id)}" if tab is not None and str(tab) != "" else str(row_id)


def komunikat_kopii(numer: str) -> str:
    """Jedno zdanie wpisywane do historii oferty i Dziennika."""
    return f"{PREFIKS_KOMUNIKATU}{numer}"


def dopisz_komunikat_kopii(powod: str, numer: str) -> str:
    """Dopisuje komunikat o kopii do `Powód odsiewu` najwyżej raz, przed ogonem `Ocena: `."""
    zdanie = komunikat_kopii(numer)
    tekst = str(powod or "")
    if zdanie in tekst:
        return tekst
    glowa, sep, ogon = tekst.partition("\n\nOcena: ")
    glowa = glowa.rstrip()
    nowa_glowa = f"{glowa}\n\n{zdanie}" if glowa else zdanie
    return f"{nowa_glowa}{sep}{ogon}" if sep else nowa_glowa


_RX_LINIA_KOPII = re.compile(r"(?:\n\n|\n)?" + re.escape(PREFIKS_KOMUNIKATU) + r"[^\n]*")


def usun_komunikat_kopii(powod: str) -> str:
    """Usuwa zdanie o wyniku wziętym z kopii z `Powód odsiewu` przy ręcznym „Oceń ponownie”."""
    return _RX_LINIA_KOPII.sub("", str(powod or "")).strip()


def kanal_poprawny(kanal) -> bool:
    """Czy wartość kolumny `Kanał` oznacza poprawny wynik zwiadu (w tym „nie znaleziono”), a nie awarię/odrzut."""
    niski = str(kanal or "").strip().casefold()
    return bool(niski) and not niski.startswith(("zwiad padł", "wygasła", "geo blokada", "dubel wiersza", "do potwierdzenia"))


def status_wyklucza_wzorzec(status) -> bool:
    """Czy status pochodzi z auto-odrzutu zwiadu (rola wygasła / geo poza PL), którego nie wolno przenosić na kopie."""
    niski = str(status or "").casefold()
    return "rola wygasła" in niski or "geo poza pl" in niski or "auto-kanał" in niski


def ma_skopiowany_odsiew(wiersz) -> bool:
    """Czy w `odsiew_skryptem` zapisano wynik odczytu pól lub kanału wzięty z kopii."""
    zapis = skrypt_zapis.odczytaj(wiersz or {})
    return bool((zapis.get("model") or {}).get("skopiowano_z") or (zapis.get("kanal") or {}).get("skopiowano_z"))


def nazwa_modelu_serwera(model_pol: dict | None, parametry_fn=None) -> str:
    """Odczytuje aktywną nazwę modelu lokalnego z `/props` serwera (albo pusty napis przy braku połączenia)."""
    if not isinstance(model_pol, dict) or not model_pol.get("adres"):
        return ""
    fn = klient.parametry_serwera if parametry_fn is None else parametry_fn
    try:
        nazwa, _ = fn(model_pol)
        return str(nazwa or "")
    except klient.BladModelu:
        return ""


def podsumowanie_kopii(zrodla: list[str], *, limit: int = 5) -> str:
    """Fragment podsumowania kroku: ile ofert wzięło gotowy wynik i skąd."""
    if not zrodla:
        return ""
    unikalne = list(dict.fromkeys(str(z) for z in zrodla if z))
    podglad = ", ".join(unikalne[:limit]) + ("…" if len(unikalne) > limit else "")
    return f"wzięło gotowy wynik: {len(zrodla)} ({komunikat_kopii(podglad)})"


def _sha_json(dane) -> str:
    surowy = json.dumps(dane, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(surowy.encode("utf-8")).hexdigest()


def _czytaj_plik(sciezka: Path) -> str:
    try:
        return sciezka.read_text(encoding="utf-8")
    except OSError:
        return ""


def sygnatura_modelu(szablon, przyklady, ustawienia=ust, model_pol=None, model_nazwa: str = "") -> dict:
    """Sygnatura ważności wyniku lokalnego modelu odsiewu (szablon, ustawienia odsiewu i model)."""
    dane = getattr(ustawienia, "DANE", None) or {}
    kandydat = getattr(ustawienia, "KANDYDAT", None) or {}
    przedrostek = zapytanie.przedrostek(szablon, przyklady)
    mp = model_pol if isinstance(model_pol, dict) else {}
    return {
        "hash_szablonu": hashlib.sha256(przedrostek.encode("utf-8")).hexdigest(),
        "hash_ustawien": _sha_json({
            "kandydat": kandydat,
            "odsiew": dane.get("odsiew") or {},
            "odsiew_skrypt": dane.get("odsiew_skrypt") or {},
        }),
        "adres_modelu": str(mp.get("adres") or ""),
        "model": str(model_nazwa or mp.get("model") or ""),
    }


def sygnatura_wymogow(wzor, przyklady, model: str, adres_modelu: str = "") -> dict:
    """Sygnatura ważności wyniku kroku wymogów (wersja zapytania, szablon, model)."""
    przedrostek = zapytanie.przedrostek(wzor, przyklady)
    return {
        "wersja_zapytania": WERSJA_ZAPYTANIA,
        "hash_szablonu": hashlib.sha256(przedrostek.encode("utf-8")).hexdigest(),
        "model": str(model or ""),
        "adres_modelu": str(adres_modelu or ""),
    }


def sygnatura_kanalu(ustawienia=ust, model_kanalu: str | None = None) -> str:
    """Sygnatura ważności wyniku szukania kanału (model agenta, szablon promptu, polityka kanału i auto-odrzut)."""
    dane = getattr(ustawienia, "DANE", None) or {}
    kandydat = getattr(ustawienia, "KANDYDAT", None) or {}
    auto_odrzut = getattr(ustawienia, "AUTO_ODRZUT_PO_ZWIADZIE", ()) or ()
    model = brama_modelu.USTAWIENIA.get("agent", "") if model_kanalu is None else model_kanalu
    return _sha_json({
        "model": str(model or ""),
        "prompt": prompty.PROMPT_KANAL,
        "polityka": polityka_kanalu(dane, kandydat),
        "auto_odrzut": sorted(str(x) for x in auto_odrzut),
    })


def sygnatura_oceny(wersja: str, model: str, punktacja: dict, *, drugie: bool = True) -> dict:
    """Sygnatura ważności procentu dopasowania (wersja koszyków, model, punktacja i szablony pytań)."""
    return {
        "wersja_koszykow": str(wersja or ""),
        "model": str(model or ""),
        "hash_ustawien_oceny": _sha_json({
            "punktacja": punktacja or {},
            "drugie": bool(drugie),
            "szablon": _czytaj_plik(SZABLON_OCENY),
            "szablon_drugie": _czytaj_plik(SZABLON_OCENY_DRUGIE) if drugie else "",
        }),
    }


class KoordynatorKopii:
    """Single-flight dla kopii tego samego ogłoszenia w obrębie kroku: druga kopia czeka na wynik pierwszej."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._w_toku: set[tuple[str, str]] = set()

    @contextmanager
    def rezerwuj(self, etap: str, klucz: str):
        """Serializuje dostęp dla tej samej pary `(etap, klucz)`; dla pustego klucza nie blokuje."""
        if not klucz:
            yield
            return
        para = (str(etap), str(klucz))
        with self._cond:
            while para in self._w_toku:
                self._cond.wait()
            self._w_toku.add(para)
        try:
            yield
        finally:
            with self._cond:
                self._w_toku.discard(para)
                self._cond.notify_all()


KOORDYNATOR = KoordynatorKopii()
