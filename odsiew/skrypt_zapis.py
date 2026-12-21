"""Trwały wynik odsiewu skryptem oraz wpis odrzucenia z dowodem."""

import json

from automat.preferencje_trybu import profil
from odsiew import ustawienia as ust
from odsiew.skrypt_ocena import NIE_WIEM, ODPADA, wynik_kroku
from odsiew.skrypt_przebieg import W_GRZE, stan_po_kroku
from odsiew.skrypt_tryb import TRYB
from odsiew.skrypt_tryb_slowa import zdanie_sporu

POLE = "odsiew_skryptem"
KROK_MODELU = "model"
NR_KROKU_MODELU = 8


def odczytaj(wiersz):
    """Odczytaj wynik również dla wiersza sprzed dodania kolumny."""
    try:
        wynik = json.loads(wiersz.get(POLE) or "{}")
    except (TypeError, ValueError):
        return {}
    return wynik if isinstance(wynik, dict) else {}


def ocena_trybu(wiersz):
    """Ostatnia zapisana ocena trybu pracy, także po uzupełnieniu przez model."""
    oceny = odczytaj(wiersz).get("odsiew", [])
    return next((o for o in reversed(oceny) if o["kryterium"] == TRYB), {})


def tryb_pracodawcy(wiersz):
    """Zapisany wynik odczytu trybu ze strony pracodawcy (`{tryb, zrodlo, cytat, adres}`) albo None."""
    dane = odczytaj(wiersz).get("tryb_pracodawcy")
    return dane if isinstance(dane, dict) and dane.get("tryb") else None


def spor_trybu(wiersz):
    """Nierozstrzygnięty spór portalu z opisem o tryb pracy zdaniami dla właściciela; pusty tekst, gdy sporu nie ma.

    Nieczytelna odpowiedź modelu nie powtarza cytatów, więc bierze je ostatnia ocena trybu, która je ma."""
    oceny = [o for o in odczytaj(wiersz).get("odsiew", []) if o["kryterium"] == TRYB]
    if not oceny or oceny[-1]["decyzja"] != NIE_WIEM:
        return ""
    return next((zdanie for o in reversed(oceny) if (zdanie := zdanie_sporu(o["powod"]))), "")


def w_grze(wiersz):
    """Czy zapisany stan dopuszcza ofertę do następnego kroku."""
    return odczytaj(wiersz).get("status") == W_GRZE


def dopisz_oceny(wiersz, oceny, krok):
    """Zwróć wpis do magazynu z dopisanymi ocenami kroku liczbowego lub kroku modelu."""
    zapis = odczytaj(wiersz)
    zapis.setdefault("profil", profil(ust.KANDYDAT))
    zapis["odsiew"] = [*zapis.get("odsiew", []), *({**o, "krok": krok} for o in oceny)]
    najsilniejsza = wynik_kroku(zapis["odsiew"])
    krok_decyzji = next((o["krok"] for o in zapis["odsiew"] if o["decyzja"] == najsilniejsza), krok)
    nr_kroku = NR_KROKU_MODELU if krok_decyzji == KROK_MODELU else krok_decyzji
    zapis["status"] = stan_po_kroku(nr_kroku, najsilniejsza)
    return wpis_wyniku(wiersz, zapis)


def zapisz_model(wiersz, wartosci, pewnosc=None, *, blad="", sygnatura=None, skopiowano_z=""):
    """Zapisz wartości 6 pól, pewność i sygnaturę z kroku lokalnego modelu pod kluczem `model` w `odsiew_skryptem`."""
    zapis = odczytaj(wiersz)
    dane = {"wartosci": dict(wartosci or {}), "pewnosc": dict(pewnosc or {})}
    if isinstance(sygnatura, dict):
        for k in ("hash_szablonu", "hash_ustawien", "adres_modelu", "model"):
            if sygnatura.get(k) is not None:
                dane[k] = sygnatura[k]
    if skopiowano_z:
        dane["skopiowano_z"] = str(skopiowano_z)
    if blad:
        dane["blad"] = blad
    zapis["model"] = dane
    return wpis_wyniku(wiersz, zapis)


def zapisz_kanal_meta(wiersz, sygnatura: str, *, skopiowano_z: str = ""):
    """Zapisz sygnaturę zwiadu kanału (i ewentualny numer kopii) pod kluczem `kanal` w `odsiew_skryptem`."""
    zapis = odczytaj(wiersz)
    dane = {"sygnatura": str(sygnatura or "")}
    if skopiowano_z:
        dane["skopiowano_z"] = str(skopiowano_z)
    zapis["kanal"] = dane
    return wpis_wyniku(wiersz, zapis)


def wpis_wyniku(wiersz, zapis):
    """Przygotuj JSON w formacie kolumny odsiewu."""
    return {"id": wiersz["id"], POLE: json.dumps(zapis, ensure_ascii=False)}


def odrzucenie(wpis, oceny, dzis, *, zrodlo="odsiew skryptem"):
    """Dołącz status i powód z pierwszej rozstrzygającej oceny."""
    ocena = next(o for o in oceny if o["decyzja"] == ODPADA)
    powod = f"{zrodlo}: {ocena['kryterium']}: {ocena['powod']}"
    return {
        **wpis,
        "Status aplikacji": f"ODRZUCONE {dzis} ({powod})",
        "Triaż": "ODRZUC",
        "Powód odsiewu": f"{powod}\nCYTAT: {ocena['cytat']}",
    }
