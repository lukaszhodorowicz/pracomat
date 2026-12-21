"""Kwalifikacja ofert do ręcznej ponownej oceny, klasyfikacja etapów oraz komunikaty dla panelu."""

from __future__ import annotations

import re
from pathlib import Path

from automat import blokada, stan as st, start_cykl, start_proba
from odsiew import dopasowanie_magazyn as dm, model_krok, skrypt_zapis, wymogi_magazyn
from odsiew.nieocenione import PREFIKS_POWODU, nieoceniona
from odsiew.oferta_rekord import POLE_OFERTA_POLA, po_nieudanym_pobraniu, zapisano_pola
from odsiew.wymogi_wynik import STAN_ZA_DLUGIE, czy_gotowe, jako_lista

ETAPY_OPIS = {
    "opisy": "Pobieram treść",
    "odsiew": "Sprawdzam, czy pasuje do ustawień",
    "wymogi": "Czytam wymogi",
    "ocena": "Liczę dopasowanie",
}

_KANDYDACI = ("KANDYDAT", "SZKOLENIE_AI")
_PREFIKSY_POWODU = ("odsiew skryptem:", "odsiew modelem:", "model: odpada:")
_PEWNOSC_RE = re.compile(r"\s*\|\s*pewność modelu\s+\d+%.*$", re.IGNORECASE)
_PROCENT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")


def _pole(o: dict, *klucze: str) -> str:
    for k in klucze:
        if k in o and o[k] is not None:
            return str(o[k]).strip()
    return ""


def brak_opisu_do_potwierdzenia(triaz, powod="") -> bool:
    """Czy oferta stoi w worku DO_POTWIERDZENIA z powodu braku albo krótkiego opisu."""
    if str(triaz or "").strip().upper() != "DO_POTWIERDZENIA":
        return False
    p = str(powod or "").casefold()
    return any(s in p for s in ("brak", "krótki", "opis"))


def procent_oferty(o: dict | None) -> int | None:
    """Zaokrąglony procent dopasowania z `Dopasowanie wymogów` albo `Ocena wstępna`, albo None."""
    if not o:
        return None
    dop = dm.odczytaj(o)
    if dop and dop.get("stan") == "ok" and dop.get("procent") is not None:
        return round(float(dop["procent"]))
    val = o.get("ocena") if "ocena" in o else o.get("Ocena wstępna")
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return round(float(val)) if val >= 0 else None
    m = _PROCENT_RE.search(str(val or ""))
    return round(float(m.group(1).replace(",", "."))) if m else None


def ma_gotowy_wynik(o: dict | None) -> bool:
    """Czy oferta ma już gotowy wynik oceny (procent albo aktualny `brak_procentu`)."""
    if not o:
        return False
    if procent_oferty(o) is not None:
        return True
    dop = dm.odczytaj(o)
    if dop and dop.get("stan") == "brak_procentu":
        wym = wymogi_magazyn.odczytaj(o)
        return wym is None or dm.aktualny(dop, jako_lista(wym))
    return False


def przeszla_odsiew(o: dict | None) -> bool:
    """Czy oferta przeszła odsiew bez odrzutu, bez statusu aplikacji i bez otwartego kroku modelu."""
    if not o:
        return False
    if _pole(o, "status", "status_aplikacji", "Status aplikacji"):
        return False
    triaz = _pole(o, "triaz", "Triaż")
    powod = _pole(o, "powod_odsiewu", "Powód odsiewu")
    triaz_u = triaz.upper()
    if triaz_u == "ODRZUC" or nieoceniona(triaz, powod) or brak_opisu_do_potwierdzenia(triaz, powod):
        return False
    if skrypt_zapis.w_grze(o):
        return not model_krok.otwarte(o)
    return triaz_u in _KANDYDACI


def kwalifikuje(o: dict | None, stan: str = st.NOWA) -> bool:
    """Jedna funkcja kwalifikacji oferty do „Oceń ponownie” (panel, lista, API agenta)."""
    if not o:
        return False
    stan_s = str(stan or st.NOWA).strip()
    if stan_s not in ("", st.NOWA, st.POMINIETA):
        return False
    if _pole(o, "status", "status_aplikacji", "Status aplikacji"):
        return False
    triaz = _pole(o, "triaz", "Triaż")
    powod = _pole(o, "powod_odsiewu", "Powód odsiewu")
    if triaz.upper() == "ODRZUC":
        return False
    if not triaz or nieoceniona(triaz, powod) or brak_opisu_do_potwierdzenia(triaz, powod):
        return True
    return przeszla_odsiew(o) and not ma_gotowy_wynik(o)


def wymaga_opisu(o: dict | None) -> bool:
    """Czy oferta wymaga kroku 1 (dociągnięcie brakującego opisu albo zbudowanie `oferta_pola`)."""
    if not o:
        return False
    triaz = _pole(o, "triaz", "Triaż")
    powod = _pole(o, "powod_odsiewu", "Powód odsiewu")
    if brak_opisu_do_potwierdzenia(triaz, powod):
        return True
    pola = _pole(o, "oferta_pola", POLE_OFERTA_POLA)
    return not pola or po_nieudanym_pobraniu(o)


def _skopiowany_odsiew(o: dict | None) -> bool:
    zapis = skrypt_zapis.odczytaj(o or {})
    return bool((zapis.get("model") or {}).get("skopiowano_z") or (zapis.get("kanal") or {}).get("skopiowano_z"))


def _skopiowane_wymogi(o: dict | None) -> bool:
    wym = wymogi_magazyn.odczytaj(o) if o else None
    return bool(wym and wym.get("skopiowano_z"))


def _skopiowana_ocena(o: dict | None) -> bool:
    if not o:
        return False
    dop = dm.odczytaj(o)
    return bool((dop and dop.get("skopiowano_z")) or "dubel wiersza" in _pole(o, "ocena", "Ocena wstępna"))


def wymaga_odsiewu(o: dict | None) -> bool:
    """Czy oferta wymaga kroku 2 (odsiewu i kryteriów z ustawień)."""
    if not o:
        return False
    if _pole(o, "status", "status_aplikacji", "Status aplikacji"):
        return False
    triaz = _pole(o, "triaz", "Triaż")
    powod = _pole(o, "powod_odsiewu", "Powód odsiewu")
    if triaz.upper() == "ODRZUC":
        return False
    if not triaz or nieoceniona(triaz, powod) or brak_opisu_do_potwierdzenia(triaz, powod):
        return True
    if _skopiowany_odsiew(o):
        return True
    return not skrypt_zapis.w_grze(o) or bool(model_krok.otwarte(o))


def gotowa_do_wymogow(o: dict | None, *, ignoruj_kopie: bool = False) -> bool:
    """Czy oferta przeszła odsiew w bieżącym formacie i nie ma jeszcze gotowego wyniku."""
    if not o:
        return False
    if _pole(o, "status", "status_aplikacji", "Status aplikacji"):
        return False
    triaz = _pole(o, "triaz", "Triaż")
    powod = _pole(o, "powod_odsiewu", "Powód odsiewu")
    if triaz.upper() == "ODRZUC" or nieoceniona(triaz, powod) or brak_opisu_do_potwierdzenia(triaz, powod):
        return False
    gotowy = ma_gotowy_wynik(o) and not (ignoruj_kopie and _skopiowana_ocena(o))
    return skrypt_zapis.w_grze(o) and not model_krok.otwarte(o) and not gotowy


def wymaga_wymogow(o: dict | None) -> bool:
    """Czy oferta gotowa do wymogów nie ma jeszcze własnej gotowej listy wymogów."""
    return gotowa_do_wymogow(o, ignoruj_kopie=True) and (
        not czy_gotowe(wymogi_magazyn.odczytaj(o)) or _skopiowane_wymogi(o)
    )


def gotowa_do_oceny(o: dict | None) -> bool:
    """Czy oferta ma gotowe wymogi i nadal czeka na własne policzenie procentu."""
    if not gotowa_do_wymogow(o, ignoruj_kopie=True):
        return False
    wym = wymogi_magazyn.odczytaj(o)
    dop = dm.odczytaj(o)
    return czy_gotowe(wym) and (not dm.aktualny(dop, jako_lista(wym)) or _skopiowana_ocena(o))


def _wyczysc_powod(tekst: str) -> str:
    linia = str(tekst or "").split("\n", 1)[0].strip()
    niski = linia.casefold()
    for pref in _PREFIKSY_POWODU:
        if niski.startswith(pref):
            linia = linia[len(pref):].strip()
            niski = linia.casefold()
    linia = _PEWNOSC_RE.sub("", linia).strip()
    return linia


def powod_odrzutu_zwykly(o: dict) -> str:
    """Zwięzły powód odpadnięcia oferty zwykłym zdaniem, bez surowych znaczników dziennika."""
    status = _pole(o, "status", "status_aplikacji", "Status aplikacji")
    status_l = status.casefold()
    if "rola wygasła" in status_l:
        return "ogłoszenie wygasło"
    if "geo poza pl" in status_l:
        return "lokalizacja poza Polską"
    powod = _wyczysc_powod(_pole(o, "powod_odsiewu", "Powód odsiewu"))
    if powod:
        return powod
    return "nie pasuje do ustawień"


def _powod_bledu(o: dict | None, blad_kroku: str) -> str:
    if blad_kroku:
        return _wyczysc_powod(blad_kroku) or blad_kroku.strip()
    if not o:
        return "nie znaleziono oferty"
    dop = dm.odczytaj(o)
    if dop and dop.get("stan") == "blad_oceny":
        return str(dop.get("powod") or "błąd liczenia dopasowania").strip()
    if dop and dop.get("stan") == "brak_procentu":
        return str(dop.get("powod") or "brak wymogów do oceny").strip()
    wym = wymogi_magazyn.odczytaj(o)
    if wym and not czy_gotowe(wym):
        if wym.get("stan") == STAN_ZA_DLUGIE:
            return "ogłoszenie jest za długie do odczytu wymogów"
        return "nie udało się odczytać wymogów z ogłoszenia"
    triaz = _pole(o, "triaz", "Triaż")
    powod = _pole(o, "powod_odsiewu", "Powód odsiewu")
    if brak_opisu_do_potwierdzenia(triaz, powod):
        return "brak pełnego opisu ogłoszenia"
    if nieoceniona(triaz, powod):
        czysty = _wyczysc_powod(powod)
        if czysty.casefold().startswith(PREFIKS_POWODU):
            czysty = czysty[len(PREFIKS_POWODU):].strip()
        return czysty or "model nie zwrócił wyniku"
    return "nie udało się policzyć dopasowania"


def klasyfikuj_oferte(o: dict | None, *, blad_kroku: str = "") -> tuple[str, str]:
    """Zwraca (kategoria, komunikat) dla pojedynczej oferty po zakończeniu biegu."""
    proc = procent_oferty(o)
    if proc is not None:
        return "procent", f"Dopasowanie {proc}%"
    if o:
        triaz_u = _pole(o, "triaz", "Triaż").upper()
        status_u = _pole(o, "status", "status_aplikacji", "Status aplikacji").upper()
        if triaz_u == "ODRZUC" or status_u.startswith(("ODRZUCON", "POMINI")):
            return "odpada", f"Odpada: {powod_odrzutu_zwykly(o)}"
    return "blad", f"Nie udało się: {_powod_bledu(o, blad_kroku)}"


def podsumuj(oferty_po: dict, klucze: list, *, blad_kroku: str = "") -> dict:
    """Liczy podsumowanie biegu (dla jednej oferty dokładny wynik, dla wielu trzy liczniki)."""
    wyniki = [klasyfikuj_oferte(oferty_po.get(k), blad_kroku=blad_kroku) for k in klucze]
    z_procentem = sum(kat == "procent" for kat, _ in wyniki)
    odpadlo = sum(kat == "odpada" for kat, _ in wyniki)
    nie_udalo_sie = sum(kat == "blad" for kat, _ in wyniki)
    if len(klucze) == 1 and wyniki:
        komunikat = wyniki[0][1]
    else:
        komunikat = (
            f"Z procentem: {z_procentem}, odpadło: {odpadlo}, nie udało się: {nie_udalo_sie}."
        )
    return {
        "z_procentem": z_procentem,
        "odpadlo": odpadlo,
        "nie_udalo_sie": nie_udalo_sie,
        "oceniono": z_procentem + odpadlo,
        "komunikat": komunikat,
    }


def powod_zajetej_blokady(kon, aktywny_bieg: dict | None = None) -> str:
    """Komunikat przy zajętej blokadzie cyklu: mówi, co trwa, i że można spróbować później."""
    if aktywny_bieg is not None:
        etap = ETAPY_OPIS.get(aktywny_bieg.get("etap") or "", "")
        dodatek = f" ({etap.lower()})" if etap else ""
        return f"Trwa już ponowna ocena ofert{dodatek}. Możesz spróbować później."
    if start_proba.trwa(kon):
        return "Trwa próbne szukanie ofert. Możesz spróbować później."
    katalog = Path(kon["sciezki.stan_db"]).expanduser().resolve().parent
    if start_cykl.trwa(kon) or blokada.opis(katalog / "cykl.lock") is not None:
        return "Trwa cykl szukania i oceny ofert. Możesz spróbować później."
    return "Trwa szukanie ofert lub ponowna ocena. Możesz spróbować później."
