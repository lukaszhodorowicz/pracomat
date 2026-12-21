"""Program wysyłki na ogłoszeniu Pracuj.pl z formularzem pracodawcy: bez „Kontynuuj aplikowanie” i bez podmiany CV na koncie.

Po otwarciu ogłoszenia program czyta z danych strony (`pracuj_aplikacja.sposob`), czy aplikacja jest zewnętrzna.
Zewnętrzny formularz w obsługiwanym systemie (bez captcha i logowania, `wysylka_obsluga.powod_formularza`): program
idzie pod ten adres i pracuje w tamtym systemie, więc CV na koncie Pracuj.pl zostaje bez zmian. Tryb biegu
liczy się od nowa dla tamtego systemu: bez jego zaliczenia wysyłkę klika człowiek. Inaczej
zatrzymanie z adresem formularza w dowodzie (`pracuj_formularz_pracodawcy`), a panel daje „Wyślę sam”.
"""

from __future__ import annotations

from automat import pracuj_aplikacja as pa
from automat import safari_js as sj
from automat import wysylka_obsluga as wo
from automat.agent_wysylki import Stop
from automat.przegladarka import BladPrzegladarki
from automat.systemy import system_dla_adresu


def formularz_pracodawcy(p, s):
    """System, w którym program dalej pracuje: `s` dla formularza Pracuj.pl, system pracodawcy po przejściu; Stop, gdy go nie obsłuży."""
    if not pa.czy_system_pracuj(s.nazwa):
        return s
    try:
        html = p.safari.js(sj.HTML).get("html", "")
    except BladPrzegladarki:
        return s
    sposob = pa.sposob(html)
    if not sposob or not sposob["zewnetrzny"]:
        return s
    adres = sposob["adres"]
    p.wynik["pracuj_formularz_pracodawcy"] = sposob
    cel = system_dla_adresu(p.kon.systemy, adres)
    powod = wo.powod_formularza(cel, adres)
    if powod:
        raise Stop(
            f"Pracuj.pl prowadzi do formularza pracodawcy ({wo.nazwa_formularza(cel, adres)}), CV nie idzie przez "
            f"Pracuj.pl. {powod} Wyślij sam: {adres}"
        )
    p.safari.idz(adres)
    p._czekaj_na_strone()
    p.ustaw_tryb(wo.tryb_po_przejsciu(p.z, cel))
    p.wynik["system"] = cel.nazwa
    p.wynik["adres_formularza"] = p.safari.adres()
    return cel
