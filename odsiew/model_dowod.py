"""Zasada dowodu dla decyzji z wartości modelu pól (prototyp ofert: odsiew_dowody.py, D-2026-12-13-08).

Kod przyjmuje „przechodzi” albo „odpada” z `odsiew/model_decyzje.py` tylko wtedy, gdy dane oferty to potwierdzają.
Bez dowodu decyzja zmienia się w „nie wiem” (oferta zostaje w grze „do potwierdzenia”, odpowiedź 12 z 13.12), z polem
`decyzja_modelu` i powodem „model: <decyzja> (<powód>), ale <brak dowodu> → do potwierdzenia”.

- tryb pracy: cytat modelu stoi dosłownie (bez wielkości liter i różnic odstępów) w tekście dla modelu
  (`model_pol.tekst.tekst_dla_modelu`); „przechodzi” wymaga w cytacie słów trybu z Profilu (sito słów etapu 2,
  `odsiew_skrypt.tryb.slowa_<tryb>`) albo, przy pracy zdalnej w Profilu, słowa zdalności
  (`odsiew_skrypt.tryb.slowa_zdalnosci`); „odpada” wymaga słów trybu podanego przez model i braku słów zdalności;
  tak jest, gdy portal milczy. Tryb modelu równy jedynemu trybowi z pola portalu jest ważny bez dalszego dowodu, a tryb
  spoza pola portalu, który zmienia decyzję, daje „nie wiem” z oboma cytatami dla właściciela (D-2026-12-16-09);
- forma umowy: liczą się formy podane przez model, które rozpoznaje też skrypt etapu 2 (`skrypt_umowa.formy`);
- pensja: każda kwota widełek modelu występuje w danych oferty;
- kraj zamieszkania: „przechodzi” wymaga w danych kraju z Profilu albo regionu z `odsiew_skrypt.kraj.regiony_dopuszczone`,
  „odpada” ich braku;
- stanowisko (obszar roli): bez zmian, model nie podaje cytatu.

Dane do sprawdzenia umowy, pensji i kraju to `dane(rekord)`: węższe niż tekst dla modelu (bez nagłówka z polami portalu,
m.in. tytułu i pola trybu). Rozbieżność przeniesiona 1:1 z prototypu (D-2026-12-13-08). Kryterium wyłączone w Profilu
(pusta lista form, próg 0) zostaje bez zmian.
"""

import re

from automat import kryteria, slad
from automat.preferencje_trybu import TRYBY, profil
from odsiew import ustawienia as ust
from odsiew.model_decyzje import (KRAJ, PENSJA, TRYB, UMOWA, formy_modelu, ocena_z_wartosci, tryb_modelu,
                                  widelki_modelu)
from odsiew.model_pol.tekst import tekst_dla_modelu
from odsiew import skrypt_kraj, skrypt_tryb_slowa as sl
from odsiew.skrypt_ocena import NIE_WIEM, PRZECHODZI, do_sladu
from odsiew.skrypt_umowa import formy
from odsiew.wzorce import wzorce_osobno

ZDALNA = TRYBY[0]
POLA_DANYCH = ("rodzaj_umowy", "widelki_od", "widelki_do", "lokalizacja", "wymagana_lokalizacja_kandydata", "opis")


def _n(t):
    return " ".join(str(t or "").split()).casefold()


def dane(r):
    """Pola portalu i opis jednym napisem, jak `dane()` prototypu: umowa, widełki od i do, lokalizacja, kraje kandydata, opis."""
    return " ".join(str(r.get(p) or "") for p in POLA_DANYCH)


def trafienie(slowa, tekst):
    """Pierwsze słowo z listy (składnia list panelu) obecne w tekście: (słowo, trafiony fragment) albo None."""
    for wz, slowo in wzorce_osobno(slowa):
        if m := wz.search(tekst or ""):
            return slowo, m.group()
    return None


def bez_dowodu(o, powod):
    """„Nie wiem” z decyzją modelu w polu `decyzja_modelu` i w powodzie; „nie wiem” zostaje bez zmian."""
    if o["decyzja"] == NIE_WIEM:
        return o
    return {**o, "decyzja": NIE_WIEM, "decyzja_modelu": o["decyzja"],
            "powod": f"model: {o['decyzja']} ({o['powod']}), ale {powod} → do potwierdzenia"}


def _spor_z_portalem(w, r, o, u, t, wartosci, portal):
    """Ocena „nie wiem” z cytatem portalu i opisu, gdy model przeczy portalowi albo nie rozstrzygnął ich sporu; inaczej `o`."""
    slowa = sl.sito(r.get("opis") or "", wartosci)
    tryby = profil(u.KANDYDAT)["tryby"]
    zmienia = t and any((p in tryby) != (t in tryby) for p in portal)
    nierozstrzygniety = o["decyzja"] == NIE_WIEM and slowa and not portal & set(slowa)
    if not (zmienia or nierozstrzygniety):
        return o
    inne = {k: v for k, v in slowa.items() if k not in portal}
    spor = sl.spor(r.get("tryb_z_portalu"), inne, str(w.get("work_mode_quote") or ""))
    wynik = {**o, "decyzja": NIE_WIEM, "powod": f"{spor}{sl.PO_SPORZE_MODEL}{t or 'nie podał trybu'} → do potwierdzenia",
             "cytat": f"{spor} | {o['cytat']}"}
    return wynik if o["decyzja"] == NIE_WIEM else {**wynik, "decyzja_modelu": o["decyzja"]}


def _tryb(w, r, o, u):
    t = tryb_modelu(w)
    wartosci, _ = sl.ustawienia(r)
    pole = r.get("tryb_z_portalu")
    portal = sl.tryby_portalu(pole, sl.mapa_pola(wartosci[sl.POLE_PORTALU]))
    if t and portal == {t}:
        return {**o, "powod": f"{o['powod']} | zgodny z polem trybu portalu „{pole}”"}
    wynik = _dowod_trybu(w, r, o, u, t, wartosci)
    return _spor_z_portalem(w, r, wynik, u, t, wartosci, portal) if portal and t not in portal else wynik


def _dowod_trybu(w, r, o, u, t, wartosci):
    """Zasada dowodu dla samego cytatu modelu, bez pola portalu."""
    cyt = str(w.get("work_mode_quote") or "")
    if not t or o["decyzja"] == NIE_WIEM:
        return o
    if not cyt or _n(cyt) not in _n(tekst_dla_modelu(r)):
        return bez_dowodu(o, "cytatu modelu nie ma w danych oferty")
    kosze = set(sl.sito(cyt, wartosci))
    zdalnosc = trafienie(wartosci[sl.POLE_ZDALNOSCI], cyt)
    if o["decyzja"] == PRZECHODZI:
        tryby = profil(u.KANDYDAT)["tryby"]
        ok = any(x in kosze for x in tryby) or (ZDALNA in tryby and zdalnosc)
        return o if ok else bez_dowodu(o, "cytat nie zawiera słów trybu z ustawień")
    if t not in kosze:
        return bez_dowodu(o, f"cytat nie zawiera słów trybu „{t}”")
    if zdalnosc:
        return bez_dowodu(o, f"cytat zawiera słowo zdalności „{zdalnosc[1]}”")
    return o


def _umowa(w, r, o, u):
    profil_formy = kryteria.aktywne(u.KANDYDAT).get("forma_umowy")
    if o["decyzja"] == NIE_WIEM or not profil_formy:
        return o
    model = formy_modelu(w)
    w_danych, _ = formy(r)
    pewne, akceptowane = model & w_danych, set(profil_formy["wartosc"])
    w_danych_tekst = ", ".join(sorted(w_danych)) or "brak"
    if o["decyzja"] == PRZECHODZI:
        if pewne & akceptowane:
            return {**o, "powod": o["powod"] + f" | dowód w danych: {', '.join(sorted(pewne & akceptowane))}"}
        return bez_dowodu(o, f"dane nie potwierdzają formy z ustawień (w danych: {w_danych_tekst})")
    if pewne and not (model & akceptowane):
        return {**o, "powod": o["powod"] + f" | dowód w danych: {', '.join(sorted(pewne))}"}
    return bez_dowodu(o, f"dane nie potwierdzają form podanych przez model (w danych: {w_danych_tekst})")


def _kwota_w_danych(surowa, tekst):
    """Kwota modelu w danych: część całkowita wśród cyfr danych albo zapis modelu (z kropką albo przecinkiem)."""
    try:
        calk = str(int(float(surowa)))
    except (TypeError, ValueError):
        return False
    return calk in re.sub(r"\D", "", tekst) or str(surowa).replace(".", ",") in tekst or str(surowa) in tekst


def _pensja(w, r, o, u):
    widelki = widelki_modelu(w)
    if o["decyzja"] == NIE_WIEM or not kryteria.aktywne(u.KANDYDAT).get("stawka") or not widelki:
        return o
    tekst = dane(r)
    kwoty = [s["surowe"].get(k) for s in widelki for k, v in (("max", s["max"]), ("min", s["min"])) if v]
    if all(_kwota_w_danych(x, tekst) for x in kwoty):
        return o
    return bez_dowodu(o, "kwot modelu nie ma w danych oferty")


def _kraj(w, r, o, u):
    if o["decyzja"] == NIE_WIEM:
        return o
    wartosci, _ = skrypt_kraj.ustawienia(r)
    kraj = str(u.KANDYDAT.get("kraj") or "").strip()
    jest = trafienie([x for x in (kraj, *wartosci["regiony_dopuszczone"]) if x], dane(r))
    if o["decyzja"] == PRZECHODZI:
        return o if jest else bez_dowodu(o, "dane nie wymieniają kraju ani regionu z ustawień")
    return bez_dowodu(o, f"dane wymieniają „{jest[1]}”") if jest else o


ZASADA = {TRYB: _tryb, UMOWA: _umowa, PENSJA: _pensja, KRAJ: _kraj}
REGULY = {TRYB: "odsiew_skrypt.tryb.slowa_*, odsiew_skrypt.tryb.slowa_zdalnosci, odsiew_skrypt.tryb.wartosci_pola_portalu", UMOWA: "odsiew_skrypt.umowa.*",
          PENSJA: "preferencje.prog_stawki", KRAJ: "kraj, odsiew_skrypt.kraj.regiony_dopuszczone"}


@slad.wezel("Odsiew: zasada dowodu decyzji modelu")
def z_dowodem(kryterium, wartosci, rekord, o, ustawienia=ust):
    """Ocena z `ocena_z_wartosci` po zasadzie dowodu; kryterium bez zasady (stanowisko, inne) zostaje bez zmian."""
    f = ZASADA.get(kryterium)
    if f is None:
        return o
    wynik = f(wartosci if isinstance(wartosci, dict) else {}, rekord, o, ustawienia)
    return do_sladu(wynik, REGULY[kryterium], decyzja_modelu=wynik.get("decyzja_modelu"))


def ocena_modelu(kryterium, wartosci, rekord, ustawienia=ust):
    """Decyzja kryterium z wartości modelu po zasadzie dowodu (jedno wywołanie dla kroku odsiewu)."""
    return z_dowodem(kryterium, wartosci, rekord, ocena_z_wartosci(kryterium, wartosci, rekord, ustawienia), ustawienia)
