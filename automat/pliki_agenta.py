"""Wgrywanie plików przez agenta wysyłki (faza 3): strażnicy kolejności, sha256, próby i pliku, który sam wysyła.

Na systemach z `pliki_w_probie = false` (pracuj.pl) samo wgranie ostatniego pliku z `kolejnosc_plikow`
wysyła zgłoszenie. Dlatego ten plik: w próbie nie wchodzi wcale, w trybie ręcznym wgrywa kandydat,
a w trybie wysyłki agent może go wgrać dopiero po znaczniku „klikam” w pliku biegu i w dzienniku Maca
(przerwany bieg kończy się wtedy WYSLANA_NIEPOTWIERDZONA). Po każdym pliku do 10 s patrzymy na adres.
Przy `cv_z_konta` (pracuj.pl) CV podpina formularz z konta po podmianie w kodzie: agent go nie wgrywa,
a list nie wysyła zgłoszenia, więc żaden plik nie jest „wysyłający”.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import json
import time
from pathlib import Path

from automat import kontrola_formularza as kf
from automat import safari_js as sj

PROBY_ADRESU = 5  # odczyty adresu co 2 s po wgraniu pliku


class Odmowa(Exception):
    """Strażnik odmówił (ta sama klasa co w narzedzia_agenta)."""


def plik_wysylajacy(system: dict, pliki: dict) -> str:
    """Nazwa pliku, którego samo wgranie wysyła zgłoszenie (ostatni w kolejności) albo pusty tekst."""
    if system.get("pliki_w_probie", True) or system.get("cv_z_konta"):
        return ""
    kolejnosc = list(system.get("kolejnosc_plikow", ["cv", "list"]))
    obecne = [n for r in kolejnosc for n, p in pliki.items() if p["rola"] == r]
    return obecne[-1] if obecne else ""


def _klikam(b, nazwa: str) -> None:
    """Znacznik „klikam” przed wgraniem pliku, który wysyła: plik biegu i dziennik Maca."""
    teraz = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    b.d["kliknieto"] = teraz
    b.zapisz()
    if b.d.get("dziennik_mac"):
        wpis = {
            "czas": teraz,
            "zdarzenie": "klikam",
            "id": b.d.get("zadanie_id"),
            "przez": f"plik {nazwa}",
        }
        with open(b.d["dziennik_mac"], "a", encoding="utf-8") as f:
            f.write(json.dumps(wpis, ensure_ascii=False) + "\n")


def wgraj(b, polecenie: str, argumenty: list, spij=None) -> str:
    """Polecenia `plik` i `plik-linkedin` agenta; `b` to Bieg z narzedzia_agenta."""
    spij = spij or time.sleep
    pliki = b.d["pliki"]
    if len(argumenty) != 2 or argumenty[1] not in pliki:
        raise Odmowa(
            f"{polecenie} <sel> <nazwa>: nazwa spoza do-wysylki.json ({list(pliki)})"
        )
    sel, nazwa = argumenty
    info, system, tryb = pliki[nazwa], b.system(), b.d["tryb"]
    if system.get("cv_z_konta") and info["rola"] == "cv":
        raise Odmowa(
            f"{nazwa}: CV jest podpięte z konta (kod podmienił je przed formularzem), nie wgrywasz go"
        )
    if tryb == "proba" and not system.get("pliki_w_probie", True):
        raise Odmowa(
            "w próbie na tym systemie nic nie wgrywamy (samo wgranie może wysłać zgłoszenie)"
        )
    wysylajacy = nazwa == plik_wysylajacy(system, pliki)
    if wysylajacy and tryb == "reczna":
        raise Odmowa(
            f"{nazwa} wgrywa kandydat: samo wgranie wysyła zgłoszenie. Zakończ ze statusem gotowe"
        )
    kolejnosc = list(system.get("kolejnosc_plikow", ["cv", "list"]))
    wgrane = b.d.setdefault("wgrane", [])
    przed = (
        kolejnosc[: kolejnosc.index(info["rola"])] if info["rola"] in kolejnosc else []
    )
    brakujace = [n for n, p in pliki.items() if p["rola"] in przed and n not in wgrane]
    if brakujace:
        raise Odmowa(
            f"najpierw {', '.join(brakujace)}: kolejność plików w tym systemie {kolejnosc}"
        )
    dane = Path(info["sciezka"]).read_bytes()
    if hashlib.sha256(dane).hexdigest() != info["sha256"]:
        raise Odmowa(
            f"sha256 pliku {nazwa} różni się od do-wysylki.json: plik zmieniony po weryfikacji"
        )
    if polecenie == "plik-linkedin":
        przycisk = b.przycisk(sel)
        if kf.przycisk_wysylki(przycisk, system.get("przycisk_wysylki", ())):
            raise Odmowa("to przycisk wysyłki, nie przycisk wgrania pliku")
    else:
        pole = b.pole_formularza(sel)
        if pole.get("typ") != "file":
            raise Odmowa("to nie jest pole pliku")
    if wysylajacy:
        _klikam(b, nazwa)
    b64 = base64.b64encode(dane).decode()
    if polecenie == "plik-linkedin":
        b.safari.js(sj.podmiana_click(b64, nazwa))
        w = b.safari.js(sj.klik(sel))
    else:
        w = b.safari.js(sj.plik(sel, b64, nazwa))
    wgrane.append(nazwa)
    b.zapisz()
    for _ in range(PROBY_ADRESU):
        spij(2)
        stop = b.sprawdz_przeskok()
        if stop:
            return json.dumps({"wynik": w, "uwaga": stop}, ensure_ascii=False)
    return json.dumps(w, ensure_ascii=False)
