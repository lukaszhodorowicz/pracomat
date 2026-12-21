"""Krok cyklu „ocena”: podproces `odsiew.ocena_uruchom` i podsumowanie liczb w Dzienniku cyklu."""

import json
import time
from pathlib import Path

from automat.strona_szablon import liczebnik
from odsiew import kopie


def _opis(wynik: dict, czas_s: float) -> str:
    czas = f"czas: {czas_s:.0f} s"
    status = wynik.get("status")
    if status == "na_sucho":
        czesci = [f"ofert do oceny: {wynik.get('oferty', 0)}"]
        if zdania := wynik.get("zdania_do_dopisania", 0):
            czesci.append(f"zdań do dopisania: {zdania}")
        if pon := wynik.get("oferty_do_ponowienia", 0):
            czesci.append(f"ofert do drugiego sprawdzenia: {pon}")
        czesci.append(czas)
        return ", ".join(czesci)
    czesci = []
    if powod := str(wynik.get("powod") or "").strip():
        czesci.append(powod)
    if dopisane := wynik.get("dopisane_zdania", 0):
        czesci.append(f"dopisano do koszyków: {dopisane} {liczebnik(dopisane, 'zdanie', 'zdania', 'zdań')}")
    if "ocenione" in wynik or "bez_procentu" in wynik:
        czesci.append(f"oceniono: {wynik.get('ocenione', 0)}")
        czesci.append(f"bez procentu: {wynik.get('bez_procentu', 0)}")
        if opis_k := kopie.podsumowanie_kopii(wynik.get("z_kopii_zrodla") or []):
            czesci.append(opis_k)
        elif duble_n := wynik.get("duble", 0):
            czesci.append(f"wzięło gotowy wynik: {duble_n}")
        if bledy := wynik.get("bledy_oceny", 0):
            czesci.append(f"błędy oceny: {bledy}")
        if wynik.get("ponowione_oferty") or wynik.get("poprawione_oferty") or wynik.get("poprawione_wymogi"):
            czesci.append(
                f"poprawiono: {wynik.get('poprawione_wymogi', 0)} wymogów w {wynik.get('poprawione_oferty', 0)} ofertach"
            )
    elif uwagi := str(wynik.get("uwagi") or "").strip():
        czesci.append(uwagi)
    if "nowe" in wynik or "wrocily" in wynik:
        czesci.append(f"nowych: {wynik.get('nowe', 0)}, wróciły: {wynik.get('wrocily', 0)}")
    if pozostalo := wynik.get("pozostalo", 0):
        czesci.append(f"pozostało: {pozostalo}")
    czesci.append(czas)
    tekst = ", ".join(czesci)
    if blad_koszykow := str(wynik.get("blad_koszykow") or "").strip():
        return f"{tekst}. {blad_koszykow}"
    return tekst


def krok_cyklu(cykl, podproces, zegar=time.monotonic, *, pula=None):
    """Zwraca (status, kod, uwagi) kroku `ocena`; `pula` {tabela: {id}} ocenia tylko te oferty zamiast okien czasu."""
    plik = cykl.tmp / "ocena.json"
    start = zegar()
    arg = [
        "odsiew.ocena_uruchom", "--config", str(cykl.odsiew_toml.absolute()),
        "--config-automatu", str(Path(cykl.a.config).expanduser().absolute()),
        "--wynik-json", str(plik),
    ] + ["--na-sucho"] * cykl.a.na_sucho
    if pula is not None:
        (plik_id := cykl.tmp / "ocena-id.json").write_text(json.dumps({str(t): sorted(v) for t, v in pula.items()}), encoding="utf-8")
        arg += ["--tylko-id", str(plik_id)]
    elif cykl.kon is not None:
        arg += ["--okno-dni", str(cykl.kon.dane.get("okno_dni", 7))]
        if hasattr(cykl, "okno_godzin"):
            arg += ["--okno-godzin", str(cykl.okno_godzin())]
    kod = podproces(arg)
    czas_s = zegar() - start
    if not plik.is_file():
        return "blad", kod, f"podproces oceny zakończył się bez wyniku; czas: {czas_s:.0f} s"
    wynik = json.loads(plik.read_text(encoding="utf-8"))
    status = wynik["status"]
    if cykl.a.na_sucho and status == "ok":
        status = "na_sucho"
    return status, kod, _opis(wynik, czas_s)
