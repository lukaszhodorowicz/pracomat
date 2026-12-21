"""Tryb pracy ze strony pracodawcy w kroku kanału potoku (adres od właściciela, ChatGPT albo ponownie sprawdzony).

Najpierw decyzja właściciela: odpowiedź na pytanie o tryb albo „Pisz wyjątkowo” kończy sprawdzanie bez czytania
i bez zapisu. Potem odczyt z treści już pobranej przy potwierdzaniu adresu (jedno pobranie, gdy jej nie ma) i ta
sama reguła skryptu z aktualnym Profilem (`kandydat` potoku) i ustawieniami konta (`odsiew.toml`). Wynik trafia na
kartę oferty. Niezgodny tryb zatrzymuje ofertę (kontrola „tryb”, „Pisz wyjątkowo”); spór z ogłoszeniem tworzy jedno
rozstrzygnięcie z oboma cytatami (`automat/tryb_spor.py`) i wstrzymuje potok na kroku `tryb`; zgodny zamyka pytania.
"""

from __future__ import annotations

from automat import polityka_oceny, rozstrzygniecia as roz, tryb_spor
from automat.kroki_bramki import Kontekst, Zatrzymanie
from automat.preferencje_trybu import profil

KROK_PYTANIA = "tryb"
POWOD_ODRZUTU = "tryb pracy nie pasuje do Profilu"


def _magazyn_zapisz(k: Kontekst, tab: int, wpis: dict) -> None:
    if wpis and tab and k.magazyn is not None and hasattr(k.magazyn, "zapisz_odsiew"):
        k.magazyn.zapisz_odsiew(tab, [wpis])


def sprawdz(k: Kontekst, url: str, odkrycie: dict, zw: dict | None) -> None:
    """Czyta tryb ze strony pracodawcy dla zapisanego adresu kanału i stosuje wynik (zatrzymanie, pytanie, zamknięcie)."""
    from odsiew import tryb_pracodawcy as tp_mod  # noqa: PLC0415 — moduł odsiewu ładowany tylko przy potrzebie
    from odsiew import skrypt_zapis  # noqa: PLC0415
    from odsiew.oferta_rekord import rekord_ujednolicony  # noqa: PLC0415

    czytaj = getattr(k.narzedzia, "czytaj_tryb_strony", None)
    if czytaj is None or not url or KROK_PYTANIA in (k.dane.get("pomin_kontrole") or set()):
        return
    lista = roz.wczytaj(k.kat)
    if tryb_spor.potwierdzony(lista) or not tp_mod.czy_adres_pracodawcy(str(k.oferta.get("url") or ""), url):
        return
    tab = int(k.oferta.get("tab") or 0)
    rekord = rekord_ujednolicony(k.oferta, tab)
    kandydat = k.dane.get("kandydat")
    kandydat = kandydat if isinstance(kandydat, dict) else {}
    dane = polityka_oceny.wczytaj_dane_konta(k.kon)
    zapisany = skrypt_zapis.tryb_pracodawcy(k.oferta)
    if zapisany and zapisany.get("adres") == url:
        tryb_p = zapisany  # ten sam adres przeczytany w cyklu: tylko reguła z bieżącym Profilem, bez pobrania
    else:
        dane_strony = czytaj(url, html=str(odkrycie.get("_html") or ""), zwiad_api_dane=zw,
                             tytuly=tp_mod.tytuly_oferty(k.oferta, rekord, odkrycie),
                             pole_rozstrzyga=tp_mod.pole_rozstrzyga(rekord, dane),
                             tekst_ma_tryb=tp_mod.tekst_ma_tryb(rekord, dane))
        tryb_p = tp_mod.rozpoznaj_z_danych(rekord, dane_strony, dane) if isinstance(dane_strony, dict) else None
    if not tryb_p:
        return
    wynik = tp_mod.zastosuj_na_wierszu(k.oferta, tab, tryb_p, kandydat=kandydat, dane=dane, pelny_wpis=False)
    _magazyn_zapisz(k, tab, wynik["wpis"])
    k.oferta.update({kl: w for kl, w in wynik["wpis"].items() if kl != "id"})
    if wynik["odpada"]:
        raise Zatrzymanie(POWOD_ODRZUTU, wynik["ocena"].get("powod") or tryb_p["cytat"])
    if wynik["spor"]:
        lista = tryb_spor.dopisz_pytanie(k.oferta, lista, wynik["spor"], profil(kandydat))
        roz.zapisz(k.kat, lista)
        raise roz.OczekujeNaDecyzje(KROK_PYTANIA, len(roz.otwarte(lista, KROK_PYTANIA, wstrzymuje=True)) or 1,
                                    "czeka na decyzję: tryb pracy w ogłoszeniu i na stronie pracodawcy się różni")
    if tryb_spor.zamknij_pytania(lista):
        roz.zapisz(k.kat, lista)
