"""Decyzje kryteriów odsiewu z wartości modelu pól (D-2026-12-12-01, -02): model tylko wyciąga dane, decyduje kod regułami z ustawień.

`ocena_z_wartosci(kryterium, wartosci, rekord, ustawienia)` zwraca rekord oceny karty o2-1 (`odsiew/skrypt_ocena.py`)
z `krok` = „model”, według reguł prototypu ofert (krok8_model.decyzja, etap6_nuextract.ocena_umowy i ocena_pensji):

- tryb pracy: `work_mode` (słownik odpowiedzi w `model_pol/wartosci_modelu.json`) wobec trybów z `preferencje.tryb_pracy`;
  zwykła ocena kryterium, bez zapisu w formacie modułu trybu i bez agenta trybu;
- kraj zamieszkania: kod kraju z Profilu (`kraj_kod`) na liście `candidate_allowed_countries`, bez wielkości liter;
- forma umowy: formy z `contract_type` i z umów przy `salary` wobec `preferencje.forma_umowy` (pusta lista = przechodzi);
- pensja: górny koniec widełek na miesiąc w walucie progu (`miesiecznie` ze skryptu etapu 2, pola `stawka.*`) wobec
  `preferencje.prog_stawki`; sama dolna granica poniżej progu = „nie wiem”; brak widełek według
  `odsiew_skrypt.pensja.bez_widelek`; próg 0 wyłącza kryterium; netto i brutto nie są porównywane;
- stanowisko: `obszar_roli` na liście `odsiew.obszary_pasuja` = przechodzi, na `odsiew.obszary_odpadaja` = odpada.

Kryterium bez pola modelu (miasto, język) i pole puste albo nieczytelne dają „nie wiem” z powodem, bez wyjątku.
`ustawienia` to moduł ustawień konta (`odsiew.ustawienia`); listy dla źródła oferty czytają z niego funkcje etapu 2.
"""

import json
from functools import lru_cache
from pathlib import Path

from automat import kryteria, slad
from automat.preferencje_trybu import profil
from odsiew import skrypt_kraj, skrypt_pensja, skrypt_stanowisko, skrypt_tryb, skrypt_umowa
from odsiew import ustawienia as ust
from odsiew.skrypt_ocena import NIE_WIEM, ODPADA, PRZECHODZI, do_sladu, ocena
from odsiew.skrypt_widelki import miesiecznie, przeliczenie
from odsiew.wzorce import DOMYSLNE_OBSZARY_ROLI

KROK = "model"
TRYB, KRAJ, UMOWA = skrypt_tryb.TRYB, skrypt_kraj.KRAJ, skrypt_umowa.UMOWA
PENSJA, STANOWISKO = skrypt_pensja.PENSJA, skrypt_stanowisko.STANOWISKO


@lru_cache(maxsize=1)
def slownik():
    """Słownik odpowiedzi modelu: tryb, forma umowy i okres widełek na kody Profilu i przeliczenia."""
    return json.loads(Path(__file__).with_name("model_pol").joinpath("wartosci_modelu.json").read_text(encoding="utf-8"))


def _lista(x):
    if isinstance(x, list):
        return x
    return [x] if isinstance(x, str) and x.strip() else []


def _liczba(x):
    """Kwota z odpowiedzi modelu albo None (brak, zero albo zapis nieczytelny)."""
    if isinstance(x, bool):
        return None
    try:
        return float(x) or None
    except (TypeError, ValueError):
        return None


def tryb_modelu(wartosci):
    """Tryb Profilu (zdalna, hybrydowa, stacjonarna) z pola `work_mode` albo None."""
    return slownik()["work_mode"].get(str(wartosci.get("work_mode") or "").strip().lower())


def formy_modelu(wartosci):
    """Formy umowy z `contract_type` i z umów przy widełkach `salary`, w kodach Profilu."""
    surowe = [x for x in _lista(wartosci.get("contract_type")) if isinstance(x, str) and x.strip()]
    for s in _lista(wartosci.get("salary")):
        if isinstance(s, dict):
            surowe += [x for x in _lista(s.get("contract_type")) if isinstance(x, str) and x.strip()]
    mapa = slownik()["contract_type"]
    return {mapa.get(x.strip().lower(), x.strip()) for x in surowe}


def widelki_modelu(wartosci):
    """Wpisy `salary` z co najmniej jedną czytelną kwotą: {min, max (liczby albo None), surowe (wpis modelu)}."""
    wynik = []
    for s in _lista(wartosci.get("salary")):
        if isinstance(s, dict) and (_liczba(s.get("min")) or _liczba(s.get("max"))):
            wynik.append({"min": _liczba(s.get("min")), "max": _liczba(s.get("max")), "surowe": s})
    return wynik


def kod_kraju(ustawienia=ust):
    """Kod kraju zamieszkania z Profilu (`kraj_kod`), wielkimi literami; brak w pliku = wartość początkowa pola."""
    return kryteria.kod_kraju(ustawienia.KANDYDAT)


def obszary(ustawienia=ust):
    """(pasujące, odpadające) obszary roli z `odsiew.obszary_*`, jak w szablonie modelu."""
    d = ustawienia.DANE.get("odsiew") or {}
    return (list(d.get("obszary_pasuja", DOMYSLNE_OBSZARY_ROLI["obszary_pasuja"])),
            list(d.get("obszary_odpadaja", DOMYSLNE_OBSZARY_ROLI["obszary_odpadaja"])))


def _kwota(x):
    return f"{x:,.0f}".replace(",", " ")


def _tryb(w, rekord, u):
    t = tryb_modelu(w)
    cyt = f"model: work_mode = {w.get('work_mode')!r}, cytat: {w.get('work_mode_quote')!r}"
    if not t:
        return ocena(TRYB, NIE_WIEM, "model nie podał trybu", cyt, krok=KROK), "preferencje.tryb_pracy"
    tryby = profil(u.KANDYDAT)["tryby"]
    decyzja = PRZECHODZI if t in tryby else ODPADA
    return ocena(TRYB, decyzja, f"tryb według modelu: {t}; w Profilu: {', '.join(tryby)}", cyt, krok=KROK), "preferencje.tryb_pracy"


def _kraj(w, rekord, u):
    kraje = [str(x).strip().upper() for x in _lista(w.get("candidate_allowed_countries")) if str(x).strip()]
    cyt = f"model: candidate_allowed_countries = {kraje}"
    if not kraje:
        return ocena(KRAJ, NIE_WIEM, "model nie podał krajów kandydata", cyt, krok=KROK), "kraj_kod"
    kod = kod_kraju(u)
    decyzja = PRZECHODZI if kod in kraje else ODPADA
    return ocena(KRAJ, decyzja, f"kraje według modelu: {', '.join(kraje)}; kraj z Profilu: {kod}", cyt, krok=KROK), "kraj_kod"


def _umowa(w, rekord, u):
    regula = skrypt_umowa.PROFIL
    profil_formy = kryteria.aktywne(u.KANDYDAT).get("forma_umowy")
    if not profil_formy:
        return ocena(UMOWA, PRZECHODZI, "kryterium wyłączone: lista form umowy pusta", krok=KROK), regula
    akceptowane = profil_formy["wartosc"]
    znalezione = formy_modelu(w)
    cyt = f"model: contract_type = {json.dumps(w.get('contract_type'), ensure_ascii=False)}"
    if not znalezione:
        return ocena(UMOWA, NIE_WIEM, "model nie podał formy umowy", cyt, krok=KROK), regula
    decyzja = PRZECHODZI if znalezione & set(akceptowane) else ODPADA
    powod = f"forma umowy według modelu: {', '.join(sorted(znalezione))}; w Profilu: {', '.join(akceptowane)}"
    return ocena(UMOWA, decyzja, powod, cyt, krok=KROK), regula


def _wynik_widelek(s, p, prog):
    """(decyzja, opis) jednego wpisu widełek modelu wobec progu miesięcznego."""
    surowe = s["surowe"]
    okres = slownik()["period"].get(str(surowe.get("period") or "").strip().lower())
    waluta = str(surowe.get("currency") or "").strip().upper()
    gorny = s["max"] is not None
    m = miesiecznie({"do": s["max"] if gorny else s["min"], "waluta": waluta, "okres": okres}, p)
    if m is None:
        return NIE_WIEM, f"{surowe.get('min')}–{surowe.get('max')} {waluta or '?'} bez okresu albo kursu"
    opis = f"{surowe.get('min')}–{surowe.get('max')} {waluta}/{surowe.get('period')} {surowe.get('gross_net') or ''}".strip()
    if gorny:
        return (PRZECHODZI if m >= prog else ODPADA), f"{opis}: górny koniec ≈ {_kwota(m)} {p['waluta']}/mies."
    return (PRZECHODZI if m >= prog else NIE_WIEM), f"{opis}: tylko dolna granica ≈ {_kwota(m)} {p['waluta']}/mies., górnej brak"


def _pensja(w, rekord, u):
    stawka = kryteria.aktywne(u.KANDYDAT).get("stawka")
    if not stawka:
        return ocena(PENSJA, PRZECHODZI, "kryterium wyłączone: próg 0", krok=KROK), skrypt_pensja.PROFIL
    cyt = f"model: salary = {json.dumps(w.get('salary'), ensure_ascii=False)}"
    widelki = widelki_modelu(w)
    if not widelki:
        wartosci, reguly = skrypt_pensja.ustawienia(rekord)
        bez = wartosci["bez_widelek"] if wartosci["bez_widelek"] in skrypt_pensja.BEZ_WIDELEK else NIE_WIEM
        return ocena(PENSJA, bez, "model nie podał widełek", cyt, krok=KROK), f"{skrypt_pensja.PROFIL}, {reguly['bez_widelek']}"
    p = przeliczenie(stawka["waluta"])
    prog = stawka["wartosc"]
    wyniki = [_wynik_widelek(s, p, prog) for s in widelki]
    decyzja = next(d for d in (PRZECHODZI, NIE_WIEM, ODPADA) if any(x[0] == d for x in wyniki))
    powod = ("; ".join(x[1] for x in wyniki)
             + f"; próg {_kwota(prog)} {p['waluta']} {stawka['rozliczenie']}/mies.; netto/brutto nie porównane")
    return ocena(PENSJA, decyzja, powod, cyt, krok=KROK), (f"{skrypt_pensja.PROFIL}, preferencje.waluta_stawki, "
                                                           f"{skrypt_pensja.PRZELICZENIE}")


def _stanowisko(w, rekord, u):
    pasuja, odpadaja = obszary(u)
    regula = "odsiew.obszary_pasuja, odsiew.obszary_odpadaja"
    ob = w.get("obszar_roli")
    cyt = f"model: obszar_roli = {ob!r}"
    if not pasuja and not odpadaja:
        return ocena(STANOWISKO, NIE_WIEM, "brak list obszarów w ustawieniach", cyt, krok=KROK), regula
    if isinstance(ob, str) and ob in pasuja:
        return ocena(STANOWISKO, PRZECHODZI, f"obszar roli według modelu: {ob} (na liście pasujących)", cyt, krok=KROK), regula
    if isinstance(ob, str) and ob in odpadaja:
        return ocena(STANOWISKO, ODPADA, f"obszar roli według modelu: {ob} (na liście odpadających)", cyt, krok=KROK), regula
    return ocena(STANOWISKO, NIE_WIEM, "model nie podał obszaru z listy", cyt, krok=KROK), regula


REGULY = {TRYB: _tryb, KRAJ: _kraj, UMOWA: _umowa, PENSJA: _pensja, STANOWISKO: _stanowisko}


@slad.wezel("Odsiew: decyzja z wartości modelu")
def ocena_z_wartosci(kryterium, wartosci, rekord, ustawienia=ust):
    """Ocena kryterium z wartości modelu regułami z ustawień konta (rekord karty o2-1, `krok` = „model”)."""
    w = wartosci if isinstance(wartosci, dict) else {}
    f = REGULY.get(kryterium)
    if f is None:
        return do_sladu(ocena(kryterium, NIE_WIEM, "kryterium bez pola modelu", krok=KROK), "")
    o, regula = f(w, rekord, ustawienia)
    return do_sladu(o, regula)
