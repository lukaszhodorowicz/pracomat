"""Połączenie przebiegu skryptu z pulą i zapisem zwykłego biegu odsiewu."""

from automat.preferencje_trybu import profil
from odsiew import skrypt_tryb_pracodawcy as stp, skrypt_zapis, tryb_pracy, ustawienia as ust
from odsiew.oferta_rekord import rekord_ujednolicony
from odsiew.skrypt_przebieg import DO_SPRAWDZENIA_STAN, W_GRZE, przebieg_skryptu
from odsiew.slad_etapu import sledz


def _wynik(tab, wiersz, *, bez_kopii: bool = False):
    zapis = skrypt_zapis.odczytaj(wiersz)
    aktualny_profil = profil(ust.KANDYDAT)
    skopiowany = bool((zapis.get("model") or {}).get("skopiowano_z") or (zapis.get("kanal") or {}).get("skopiowano_z"))
    if (
        wiersz.get("Triaż")
        and zapis.get("profil") == aktualny_profil
        and zapis.get("status") == W_GRZE
        and not (bez_kopii and skopiowany)
    ):
        # Ponowienie triażu po braku werdyktu modelu wykorzystuje oceny skryptu.
        return zapis["status"], {"id": wiersz["id"], skrypt_zapis.POLE: wiersz[skrypt_zapis.POLE]}, zapis["odsiew"]
    # Tryb ze strony pracodawcy i utrwalone dowody zostają na karcie: reguła liczy je od nowa z bieżącym Profilem.
    z_pracodawcy = {k: zapis[k] for k in (stp.KLUCZ_ZAPISU, stp.KLUCZ_DOWODOW) if zapis.get(k) is not None}
    with sledz(tab, wiersz):
        pozycja = {"rekord": {**rekord_ujednolicony(wiersz, tab), **z_pracodawcy}, "wiersz_po_bramkach": wiersz}
        wynik, = przebieg_skryptu([pozycja])["oferty"]
    zapis = {**z_pracodawcy, **{k: wynik[k] for k in ("odsiew", "status", "tryb_oferty")}}
    zapis["profil"] = aktualny_profil
    wpis = skrypt_zapis.wpis_wyniku(wiersz, zapis)
    if wiersz.get(tryb_pracy.POLE):
        # Przy ponownej ocenie nie zostawiaj starej blokady wyboru opartej na wyniku agenta.
        wpis[tryb_pracy.POLE] = ""
    return zapis["status"], wpis, zapis["odsiew"]


def ocen_pule(tab, pula, *, bez_kopii: bool = False):
    """Podziel pulę po bramkach i przygotuj zapis zarówno dla przejść, jak i odrzuceń."""
    dlugie, za_krotkie, odrzucone = [], [], []
    wpisy = {}
    for wiersz in pula:
        status, wpis, oceny = _wynik(tab, wiersz, bez_kopii=bez_kopii)
        if status == W_GRZE:
            dlugie.append(wiersz)
        elif status == DO_SPRAWDZENIA_STAN:
            za_krotkie.append(wiersz)
        else:
            odrzucone.append(skrypt_zapis.odrzucenie(wpis, oceny, ust.DZIS))
            continue
        wpisy[wiersz["id"]] = wpis
    return dlugie, za_krotkie, odrzucone, wpisy
