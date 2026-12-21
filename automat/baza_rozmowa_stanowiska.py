"""Szukane stanowiska dla pytań o doświadczenie i dopisanie tych pytań do zaczętej rozmowy, gdy stanowiska znane są później.

W kreatorze CV (krok „Twoje CV”) idzie przed rozmową „Czego szukasz”, więc rozmowa uzupełniająca bazę powstaje zwykle
bez szukanych stanowisk. Po zapisie rozmowy `dopisz_w_tle` dokłada pytania zależne od stanowisk (granica stanowisk
z paczki 3 i pytania modelu z paczki 5) na koniec zapisanej rozmowy, bez ruszania udzielonych odpowiedzi.
Szukane stanowiska to lista z karty kandydata, a gdy jest pusta (kreator jej nie wypełnia), nazwy stanowisk z grup
LinkedIna w ustawieniach szukania.
"""

from __future__ import annotations

import threading
import tomllib
from pathlib import Path

from automat import baza_akcje as ba
from automat import baza_czytaj as bc
from automat import baza_paczki as bpk
from automat import baza_rozmowa as br
from automat import ustawienia_schemat as us

NOWYCH = 10  # najwięcej dopisanych pytań naraz


def _toml(sciezka) -> dict:
    try:
        return tomllib.loads(Path(sciezka).expanduser().read_text(encoding="utf-8"))
    except (OSError, TypeError, tomllib.TOMLDecodeError):
        return {}


def szukane(kon) -> list[str]:
    """Stanowiska z `[preferencje] stanowiska` karty kandydata; gdy pusto, z grup LinkedIna w czujka.toml."""
    lista = ((_toml(kon["sciezki"].get("kandydat") or "").get("preferencje") or {}).get("stanowiska")) or []
    if isinstance(lista, list) and lista:
        return [str(s) for s in lista]
    try:
        czujka = us.sciezki_plikow(kon)["C"]
    except (AttributeError, KeyError, TypeError):
        return []
    return list(dict.fromkeys(s for _, grupa in us.grupy_z_pliku(_toml(czujka)) for s in grupa))


def dopisz(dane, stanowiska: list[str], brama=None, model: str = "", stan=None, wysilek: str = "") -> int:
    """Dopisuje do zapisanej rozmowy pytania zależne od `stanowiska`; zwraca liczbę dopisanych (0 bez rozmowy)."""
    r = br.wczytaj(dane)
    stanowiska = [" ".join(str(s).split()) for s in stanowiska if str(s).strip()]
    if r is None or not stanowiska or r.get("stanowiska") == stanowiska:
        return 0
    znane = {p["tresc"] for p in r["pytania"]}
    try:
        nowe = [p for p in bpk.paczki_kodem(dane, stanowiska) if p["tresc"] not in znane][:NOWYCH]
    except bc.BladBazy:
        nowe = []
    if brama is not None:
        nowe += bpk.paczka_5(dane, stanowiska, NOWYCH - len(nowe), brama, model, stan, wysilek)
    start = len(r["pytania"]) + 1
    r["pytania"] += [{**p, "id": f"p{i:02d}", "stan": "nowe"} for i, p in enumerate(nowe, start=start)]
    r["stanowiska"] = stanowiska
    br.zapisz_stan(dane, r)
    return len(nowe)


def dopisz_w_tle(kon, stanowiska: list[str], *, w_tle: bool = True) -> None:
    """`dopisz` w wątku (model układa pytania kilkanaście sekund); błąd modelu zostawia same pytania kodem."""
    from automat import baza_rozmowa_akcje as bra

    def bieg():
        dane = ba.dane_kandydata(kon)
        try:
            brama, model, wysilek = bra.brama_etapu(kon, bpk.ETAP)
        except bra.Odmowa:
            brama, model, wysilek = None, "", ""
        try:
            dopisz(dane, stanowiska, brama, model, None, wysilek)
        except Exception:  # noqa: BLE001 — model albo baza: zostają pytania bez modelu
            try:
                dopisz(dane, stanowiska)
            except Exception:  # noqa: BLE001 — uszkodzona baza nie może zatrzymać kreatora
                pass

    if w_tle:
        threading.Thread(target=bieg, daemon=True, name="kreator-pytania").start()
    else:
        bieg()
