"""Krok cyklu „kanal” przy liczeniu po kolei: szukanie adresu wysyłki osobnym procesem."""

from __future__ import annotations

import json
from pathlib import Path


def krok_cyklu(cykl, podproces) -> tuple:
    """Krok szukania adresu wysyłki w trybie sekwencyjnym (`odsiew.kanal_uruchom`)."""
    plik = cykl.tmp / "kanal.json"
    arg = [
        "odsiew.kanal_uruchom", "--config", str(cykl.odsiew_toml.absolute()),
        "--config-automatu", str(Path(cykl.a.config).expanduser().absolute()),
        "--wynik-json", str(plik), "--okno-dni", str(cykl.kon.dane.get("okno_dni", 7)),
        "--okno-godzin", str(cykl.okno_godzin()),
    ] + ["--na-sucho"] * cykl.a.na_sucho
    kod = podproces(arg)
    if not plik.is_file():
        return ("na_sucho" if cykl.a.na_sucho and kod == 0 else cykl.wynik_kodu("kanal", kod)[0]), kod, ""
    w = json.loads(plik.read_text(encoding="utf-8"))
    st = "na_sucho" if cykl.a.na_sucho and w.get("status") == "ok" else w.get("status", "ok")
    return st, kod, w.get("uwagi") or w.get("powod") or f"kanały: {w.get('zapisane', 0)}, odrzucono: {w.get('odrzucone', 0)}"
