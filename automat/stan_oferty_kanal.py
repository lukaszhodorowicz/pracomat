"""Rozpoznawanie zatrzymań kroku `kanal` i wyciąganie porównania linków dla `stan_oferty_opis`.

Rozpoznaje zatrzymanie kroku `kanal` (kontrole z `kontrole_pominiecia`), decyduje czy pokazać formularz na link
w karcie postępu oraz składa `PorownanieKanalu` z danych wiersza, powodu i pliku `_surowe/kanal.json`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from automat import kontrole_pominiecia as kp
from automat import migracja_kanalu
from automat import potok_wznowienie as pw
from automat import stan as st
from automat.strona_slowa import czy_odwolana_zgoda_chatgpt

_RX_URL = re.compile(r"https?://[^\s,)\]>\"']+")
_RX_NA_STRONIE = re.compile(r"na stronie:\s*„([^”]+)”\s*\(([^)]*)\)")
_RX_W_WIERSZU = re.compile(r"w wierszu:\s*„([^”]+)”\s*\(([^)]*)\)")
_RX_INNA_FIRMA = re.compile(r"na stronie:\s*([^,„]+),\s*w wierszu:\s*([^,]+)")


@dataclass(frozen=True)
class PorownanieKanalu:
    wiersz_url: str = ""
    wiersz_tytul: str = ""
    wiersz_firma: str = ""
    strona_url: str = ""
    strona_tytul: str = ""
    strona_firma: str = ""


kontrola_do_pominiecia = kp.kontrola_do_pominiecia  # jedna lista kontroli do pominięcia: `kontrole_pominiecia.KONTROLE`


def czy_krok_kanal(stan: str, powod: str, kroki: list[dict] | None = None) -> bool:
    """Czy oferta zatrzymała się na kroku `kanal` (po tabeli `kroki` albo po treści powodu)."""
    if stan != st.ZATRZYMANA or czy_odwolana_zgoda_chatgpt(powod) or pw.czy_blad_techniczny(powod, kroki):
        return False
    if migracja_kanalu.numer_powtorki(powod):
        return False
    if kontrola_do_pominiecia(powod) == "tryb":  # tryb z formularza pracodawcy: decyzja „Pisz wyjątkowo”, nie link
        return False
    if kroki and kroki[-1].get("krok") == "kanal" and kroki[-1].get("wynik") != "ok":
        return True
    return kp.czy_kanalu(kontrola_do_pominiecia(powod))


def czy_pokazac_link_w_postepie(stan: str, powod: str) -> bool:
    """Czy pod nieudanym krokiem `kanal` na liście postępu pokazać pole na link do formularza."""
    return stan == st.ZATRZYMANA and kontrola_do_pominiecia(powod) in ("kanal:brak_sciezki", "kanal:platny")


def _czysty_url(url: str) -> str:
    u = str(url or "").strip().rstrip(".,;)")
    return u if u.startswith(("http://", "https://")) else ""


def wyciagnij_porownanie_kanalu(o: dict | None, powod: str, kat: Path | None = None) -> PorownanieKanalu:
    """Wyciąga adres, tytuł i firmę ogłoszenia z wiersza oraz strony docelowej (z powodu, `kanal.json` i oferty)."""
    dane_o = o or {}
    w_url = _czysty_url(dane_o.get("url", ""))
    w_tytul = str(dane_o.get("tytul") or "").strip()
    w_firma = str(dane_o.get("firma") or "").strip()
    s_url = s_tytul = s_firma = ""
    p = " ".join((powod or "").split())
    if m := _RX_NA_STRONIE.search(p):
        s_tytul, s_firma = m.group(1).strip(), m.group(2).strip()
    elif m := _RX_INNA_FIRMA.search(p):
        s_firma = m.group(1).strip()
        w_firma = w_firma or m.group(2).strip()
    if m := _RX_W_WIERSZU.search(p):
        w_tytul = w_tytul or m.group(1).strip()
        w_firma = w_firma or m.group(2).strip()
    if m := _RX_URL.search(p):
        s_url = _czysty_url(m.group(0))
    if kat and (kat / "_surowe" / "kanal.json").is_file():
        try:
            kd = json.loads((kat / "_surowe" / "kanal.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kd = {}
        if isinstance(kd, dict):
            s_url = s_url or _czysty_url(kd.get("url", ""))
            strona = kd.get("zwiad_api") or kd.get("strona") or {}
            if isinstance(strona, dict):
                s_tytul = s_tytul or str(strona.get("tytul") or "").strip()
                s_firma = s_firma or str(strona.get("firma") or strona.get("tablica") or strona.get("system") or "").strip()
    s_url = s_url or _czysty_url(dane_o.get("kanal_url", ""))
    return PorownanieKanalu(w_url, w_tytul, w_firma, s_url, s_tytul, s_firma)
