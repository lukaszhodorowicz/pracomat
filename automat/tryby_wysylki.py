"""Zakończenie wysyłki po kontroli końcowej (faza 3): tryb ręczny (klikasz Ty) i tryb wysyłki (klika kod).

Tryb ręczny zostawia okno i czeka na ekran potwierdzenia. Tryb wysyłki wysyła znacznik „klikam” na
serwer, zanim kliknie jedyny przycisk wysyłki, a potem szuka potwierdzenia; bez niego stan to
WYSLANA_NIEPOTWIERDZONA (nigdy powtórka). Funkcje działają na obiekcie `Przebieg` (pole `wynik`).
"""

from __future__ import annotations

from automat import kontrola_formularza as kf
from automat import safari_js as sj
from automat import stan as st
from automat.agent_wysylki import Stop
from automat.przegladarka import BladPrzegladarki


def po_wysylce(p, s) -> tuple:
    """(znalezione, cytat) dla bieżącej strony; zapisuje adres i tekst po wysyłce do dowodu."""
    adres = p.safari.adres()
    tekst = p.safari.js(sj.TEKST).get("tekst", "")
    p.wynik["adres_koniec"], p.teksty["po"] = adres, tekst
    return kf.potwierdzenie(adres, tekst, s.wzorzec_potwierdzenia)


def czekaj_na_potwierdzenie(p, s) -> tuple:
    """Tryb ręczny: właściciel klika wysyłkę w oknie przeglądarki; co 5 s szukamy ekranu potwierdzenia."""
    p.zrzuc("zrzut-przed")  # wypełniony formularz, zanim człowiek kliknie wysyłkę
    adres_formularza = p.safari.adres()
    limit = int(p.kon["limity"]["czekaj_na_potwierdzenie_s"])
    for _ in range(max(1, limit // 5)):
        p.spij(5)
        try:
            ok, cytat = po_wysylce(p, s)
        except BladPrzegladarki:
            return st.WYSLANA_NIEPOTW, "okno zamknięte przed ekranem potwierdzenia"
        if ok:
            p.wynik["potwierdzenie"] = {"znalezione": True, "cytat": cytat}
            return st.WYSLANA, f"wysłano ręcznie w oknie przeglądarki ({cytat[:80]})"
    if p.wynik["adres_koniec"] != adres_formularza:
        return st.WYSLANA_NIEPOTW, "adres się zmienił, ale bez ekranu potwierdzenia"
    raise Stop(f"Nie potwierdzono wysyłki w ciągu {limit} s (formularz bez zmian)")


def kliknij_wysylke(p, s, spis: dict) -> tuple:
    """Tryb wysyłki: jedyny przycisk wysyłki, „klikam” na serwerze, klik, potwierdzenie albo NIEPOTW."""
    przyciski = [
        b
        for b in spis.get("przyciski", [])
        if kf.przycisk_wysylki(b, s.przycisk_wysylki)
    ]
    if len(przyciski) != 1:
        napisy = [b.get("tekst") for b in przyciski][:5]
        raise Stop(f"przycisk wysyłki niejednoznaczny: {napisy}")
    p.zrzuc("zrzut-przed")  # wypełniony formularz tuż przed kliknięciem wysyłki
    p.klient.klikam(p.z["id"])
    p.wynik["kliknieto_wyslij"] = True
    p.safari.js(sj.klik(przyciski[0]["sel"]))
    for _ in range(12):
        p.spij(5)
        ok, cytat = po_wysylce(p, s)
        if ok:
            p.wynik["potwierdzenie"] = {"znalezione": True, "cytat": cytat}
            return st.WYSLANA, f"wysłane ({cytat[:80]})"
    bledy = p.safari.js(sj.SPIS).get("bledy", [])
    if bledy:
        return st.WYSLANA_NIEPOTW, f"błąd po kliknięciu: {' | '.join(bledy)[:200]}"
    return st.WYSLANA_NIEPOTW, "brak ekranu potwierdzenia po kliknięciu"
