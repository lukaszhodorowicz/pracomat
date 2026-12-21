"""Czy „Wyślij zgłoszenie” dotrzyma obietnicy: program wysyłki działa i obsługuje system tej oferty bez captcha i logowania, a system jest zaliczony.

Gdy nie, panel daje „Wyślę sam” (formularz pracodawcy w nowej karcie i pliki do pobrania) z jednym zdaniem
dlaczego. Ocenie podlega system, do którego zgłoszenie naprawdę trafi (`wysylka_adres`: formularz pracodawcy
z dowodów wysyłki na Pracuj.pl albo kanał). Te same zasady stosuje serwer przy kliknięciu (`tryb_dla`)
i program wysyłki po przejściu do formularza pracodawcy (`powod_formularza`, `tryb_po_przejsciu`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from automat import pracuj_aplikacja as pa
from automat import stan as st
from automat import teczka
from automat import wysylka_adres as wa
from automat import wysylka_puls as wp
from automat.stan_wysylki import Wysylki
from automat.systemy import system_dla_adresu

AKCJA = "sam"  # POST: zamyka zlecenie, którego nikt nie przyjął
AKCJA_FORMULARZ = "sam_formularz"  # odnośnik: formularz pracodawcy w nowej karcie i pliki do pobrania
AKCJE_SAM = (AKCJA, AKCJA_FORMULARZ)
AKCJE_PROGRAMU = ("wyslij", "reczna", "proba")  # przyciski, które zlecają pracę programowi wysyłki
NAPIS_WYPELNIJ = "Wypełnij, kliknę sam"  # tryb „reczna” obok głównego „Wyślę sam”
NIE_DZIALA = "Program wysyłki nie działa na tym serwerze."


@dataclass
class Reczna:
    """Wynik oceny: `powod` pusty = program wyśle sam; `adres` formularza i `pliki` do pobrania (nazwy z teczki)."""

    powod: str = ""
    adres: str = ""
    pliki: list = field(default_factory=list)
    wypelni: bool = False  # program wypełni formularz, ale wysyłkę klika człowiek (system ręczny albo niezaliczony)


def nazwa_formularza(system, adres: str) -> str:
    """Nazwa systemu do zdania dla człowieka (SmartRecruiters, Pracuj.pl albo host)."""
    if system is not None:
        return "Pracuj.pl" if pa.czy_system_pracuj(system.nazwa) else (pa.nazwa_ats(adres) or system.nazwa)
    return pa.nazwa_ats(adres) or pa.host(adres) or "tej oferty"


def powod_formularza(system, adres: str) -> str:
    """Zdanie, dlaczego program wysyłki nie wypełni formularza tego systemu w żadnym trybie; pusty tekst = wypełni."""
    nazwa = nazwa_formularza(system, adres)
    if system is None:
        return f"Program wysyłki nie obsługuje formularza {nazwa}."
    if system.captcha:
        return f"Formularz {nazwa} ma captcha, której program wysyłki nie obchodzi."
    if system.wymaga_logowania:
        return f"Formularz {nazwa} wymaga logowania, którego program wysyłki nie robi."
    if system.wymaga_czlowieka:
        return f"Formularz {nazwa} wysyła tylko człowiek."
    return ""


def tryb_dla(kon, w: Wysylki, system, zadany: str) -> str:
    """proba zostaje próbą; wyslij tylko w systemie zaliczonym bez trybu ręcznego i captcha, inaczej reczna."""
    if zadany == "proba":
        return "proba"
    if zadany == "reczna" or system is None or system.tryb_wysylki == "reczna" or system.wymaga_czlowieka or system.captcha:
        return "reczna"
    return "wyslij" if w.zaliczony(system.nazwa, system.zaliczony) else "reczna"


def tryb_po_przejsciu(zadanie: dict, system) -> str:
    """Tryb biegu w systemie `system`; `zadanie` ma tryb policzony przez serwer dla `zadanie["system"]`.

    Przy innym systemie samo „wyslij” przechodzi dalej tylko wtedy, gdy serwer podał go w `zaliczone_systemy`
    i nie jest to system ręczny; próba i tryb ręczny zostają bez zmian.
    """
    tryb = str(zadanie["tryb"])
    if tryb != "wyslij" or system.nazwa == pa.nazwa_systemu(zadanie.get("system")):
        return tryb
    wolno = system.nazwa in (zadanie.get("zaliczone_systemy") or ()) and system.tryb_wysylki != "reczna"
    return "wyslij" if wolno else "reczna"


def powod_reczny(kon, w: Wysylki, system, adres: str) -> str:
    """Zdanie, dlaczego wysyłkę w obsługiwanym systemie klika człowiek; pusty tekst = program klika sam."""
    if tryb_dla(kon, w, system, "wyslij") == "wyslij":
        return ""
    nazwa = nazwa_formularza(system, adres)
    if system.tryb_wysylki == "reczna":
        return f"Formularz {nazwa} wysyła tylko człowiek."
    return f"Automatyczna wysyłka przez formularz {nazwa} nie jest jeszcze zaliczona."


def ocena(kon, s: st.Stan, tab: int, wiersz: int, kat: Path | None = None, teraz=None) -> Reczna:
    """Czy program wysyłki wyśle tę ofertę; gdy nie, zdanie dlaczego, adres formularza i pliki do pobrania."""
    if kat is None and s.wyniki:
        kat = teczka.znajdz(s.wyniki, tab, wiersz)
    if kat is None:
        kat = teczka.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz)
    d, adres = wa.do_wysylki(kat), wa.adres_formularza(s, tab, wiersz, kat)
    pliki = [n for n in (d.get("cv"), d.get("list")) if n and kat and (kat / n).is_file()]
    w = Wysylki(s)
    system = system_dla_adresu(kon.systemy, adres)
    powod = _powod_programu(s, w.ostatnie(tab, wiersz), teraz) or powod_formularza(system, adres)
    if powod:
        return Reczna(powod, adres, pliki)
    powod = powod_reczny(kon, w, system, adres)
    return Reczna(powod, adres, pliki, wypelni=bool(powod))


def _powod_programu(s: st.Stan, z: dict | None, teraz=None) -> str:
    """Zdanie, gdy program wysyłki nie działa albo nie przyjął ostatniego zlecenia `z`; pusty tekst = działa."""
    if wp.zamkniete_jako_nieprzyjete(z) and not wp.puls_po(s, z.get("zakonczono") or ""):
        return f"Program wysyłki nie przyjął zlecenia w ciągu {wp.NIEPRZYJETE_MIN} minut."
    return "" if wp.program_dziala(s, teraz) else NIE_DZIALA


def etykieta_akcji(akcja: str, napis: str, domyslna: str) -> str:
    """Napis przycisku; „reczna” obok „Wyślę sam” mówi, że program wypełni formularz, a wyśle człowiek."""
    return napis if akcja == "reczna" and napis == NAPIS_WYPELNIJ else domyslna


def akcje_wysylki(kon, s: st.Stan, o: dict, stan: str, akcje: list, kat: Path | None = None, teraz=None) -> list:
    """Podmienia przyciski programu wysyłki na „Wyślę sam”, gdy program nie wyśle albo nikt nie przyjął zlecenia."""
    if stan == st.DO_WYSYLKI:
        if wp.nieprzyjete(Wysylki(s).ostatnie(o["tab"], o["id"]), teraz):
            return [(AKCJA, wp.ZDANIE_NIEPRZYJETE)]
        return akcje
    if "wyslij" not in dict(akcje):
        return akcje
    r = ocena(kon, s, o["tab"], o["id"], kat, teraz)
    if not r.powod:
        return akcje
    reszta = [(a, n) for a, n in akcje if a not in AKCJE_PROGRAMU]
    if r.wypelni:  # system obsługiwany, klika człowiek: próba i wypełnienie zostają (tak system się zalicza)
        reszta = [(a, NAPIS_WYPELNIJ if a == "reczna" else n) for a, n in akcje if a != "wyslij"]
    return [(AKCJA_FORMULARZ, r.powod), *reszta]


def klik_sam(s: st.Stan, w: Wysylki, tab: int, wiersz: int, zrodlo: str) -> tuple:
    """„Wyślę sam” przy zleceniu, którego nikt nie przyjął: zamyka je i wraca do gotowego CV (kod HTTP, komunikat)."""
    if s.stan_wiersza(tab, wiersz) != st.DO_WYSYLKI:
        return 303, "ok"  # przy gotowym CV „Wyślę sam” to odnośnik, serwer nie ma nic do zrobienia
    if not wp.nieprzyjete(w.ostatnie(tab, wiersz)):
        return 409, f"zlecenie wysyłki czeka krócej niż {wp.NIEPRZYJETE_MIN} minut albo program już je przyjął"
    w.anuluj_niezaczete(tab, wiersz, wp.POWOD_NIEPRZYJETE)
    s.przejdz(tab, wiersz, st.CV_GOTOWE, zrodlo, "nikt nie przyjął wysyłki: wysyłasz sam")
    return 303, "ok"
