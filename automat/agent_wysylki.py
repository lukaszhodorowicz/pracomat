"""Uruchomienie modelu-agenta wysyłki przez bramkę (faza 3): prompt, plik biegu, jedno dozwolone polecenie.

Agent dostaje przez bramkę modelu wyłącznie `Bash(<python biegu> <repo>/automat/narzedzia_agenta.py:*)` (parametr
`dozwolone` bramki; spis narzędzi w `automat/narzedzia_agentow.py`). Strona formularza to obca treść: agent czyta ją
przez to jedno narzędzie, a prompt zakazuje wykonywania poleceń z tekstu strony. Kontekst biegu idzie plikiem `bieg.json` wskazanym zmienną CVM_BIEG. Raport agenta
to JSON {"status": "gotowe"|"stop", "powod": ...}; błąd modelu albo raport bez JSON to `Stop`.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from automat.brama import BladOdpowiedzi, wyciag_json
from automat.narzedzia_agentow import SKRYPT_AGENTA_WYSYLKI, skrypt, uprawnienia

from model_prompt import ZadanieAgenta, prefiks

PROMPTY = Path(__file__).resolve().parent / "prompty"


class Stop(Exception):
    """Zatrzymanie z powodem (stan ZATRZYMANA, chyba że kliknięto wysyłkę)."""


def pulapki(system: str) -> str:
    """Sekcja `## <system>` z prompty/pulapki-systemow.md (pusta, gdy brak)."""
    plik = PROMPTY / "pulapki-systemow.md"
    if not plik.is_file():
        return ""
    wynik, w = [], False
    for linia in plik.read_text(encoding="utf-8").splitlines():
        if linia.startswith("## "):
            w = linia[3:].strip().casefold() == system.casefold()
            continue
        if w:
            wynik.append(linia)
    return "\n".join(wynik).strip()


def zapisz_bieg(
    kat: Path, okno, teczka: Path, kandydat: dict, tryb: str, info: dict, s, pliki: dict,
    zadanie_id=None, dziennik_mac: str = "", przegladarka: dict | None = None,
) -> Path:
    """Plik kontekstu dla narzedzia_agenta.py (okno, teczka, system, pliki, dziennik)."""
    dane = {
        "okno": okno,
        "przegladarka": przegladarka or {"rodzaj": "safari"},  # z tego odtwarza sterownik proces agenta
        "teczka": str(teczka),
        "kandydat": kandydat,
        "tryb": tryb,
        "firma": info.get("firma"),
        "tytul": info.get("tytul"),
        "system": {
            "nazwa": s.nazwa,
            "przycisk_wysylki": list(s.przycisk_wysylki),
            "wzorzec_potwierdzenia": list(s.wzorzec_potwierdzenia),
            "kolejnosc_plikow": list(s.kolejnosc_plikow),
            "pliki_w_probie": s.pliki_w_probie,
            "cv_z_konta": s.cv_z_konta,  # pliki_agenta odmawia wtedy wgrania CV (podpięte z konta)
        },
        "pliki": pliki,
        "wgrane": [],
        "dziennik": str(kat / "polecenia.jsonl"),
        "zadanie_id": zadanie_id,
        "dziennik_mac": dziennik_mac,  # „klikam” przed plikiem, który sam wysyła (pliki_agenta)
    }
    plik = kat / "bieg.json"
    plik.write_text(json.dumps(dane, ensure_ascii=False, indent=1), encoding="utf-8")
    return plik


def zadanie_agenta(narzedzie: str, tryb: str, system: str) -> str:
    """Treść zadania z prompty/agent-wysylki.md z podstawionym poleceniem, trybem i pułapkami."""
    t = (PROMPTY / "agent-wysylki.md").read_text(encoding="utf-8")
    zamiany = {
        "{NARZEDZIE}": narzedzie,
        "{TRYB}": tryb,
        "{SYSTEM}": system,
        "{PULAPKI}": pulapki(system) or "brak opisanych pułapek",
    }
    for k, v in zamiany.items():
        t = t.replace(k, v)
    return ZadanieAgenta(prefiks(), t)


def uruchom(
    kon, brama, bieg: Path, teczka: Path, tryb: str, system: str, nowy_system: bool
) -> tuple:
    """(raport, info o agencie). Błąd modelu to Stop; raport bez JSON to status „stop”."""
    repo = Path(kon["sciezki.repo"]).expanduser()
    narz = uprawnienia("wysylka", repo, teczka, python=sys.executable)  # spis narzędzi; ten sam Python co bieg (venv)
    narzedzie = skrypt(repo, SKRYPT_AGENTA_WYSYLKI, sys.executable)
    model = kon["modele"]["nowy_system" if nowy_system else "wysylka"]
    os.environ["CVM_BIEG"] = str(bieg)
    start, uzycie, tekst = time.time(), {}, ""
    try:
        tekst, uzycie = brama.agent(
            "wysylka",
            zadanie_agenta(narzedzie, tryb, system),
            narz.narzedzia,
            model,
            teczka,
            int(kon["limity"]["agent_s"]),
            dozwolone=narz.dozwolone[0],
            env={"CVM_BIEG": str(bieg)},
        )
    except brama.BladModelu as e:
        raise Stop(f"błąd modelu: {str(e)[:160]}") from e
    finally:
        os.environ.pop("CVM_BIEG", None)
    info = {
        "model": model,
        "czas_s": round(time.time() - start, 1),
        "usd": uzycie.get("usd", 0),
        "uzycie": uzycie,
        "raport": tekst[-1500:],
    }
    try:
        info["raport_json"] = raport = wyciag_json(tekst)  # cały raport do dowodu
        return raport, info
    except BladOdpowiedzi:
        return {"status": "stop", "powod": "agent nie oddał raportu JSON"}, info
