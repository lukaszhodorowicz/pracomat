"""Koszt biegu odsiewu: zużycie z bramy modelu w USD, przeliczenie na PLN po średnim kursie NBP, wiersz w koszty.jsonl.

Wiersz biegu dopisujemy zawsze, także na sucho (pole `dry_run`), jak w starym skrypcie. Tokeny,
koszt i czas liczy brama vps/model.py (`pola_kosztow`, przedrostek `claude_`).
"""

import datetime
import json
import urllib.request

from odsiew import ustawienia as ust
from odsiew.ustawienia import brama_modelu


def kurs_nbp():
    """Średni kurs USD z NBP (tabela A) i jego data; awaria NBP = 4,00 z opisem."""
    try:
        d = json.load(
            urllib.request.urlopen(
                "https://api.nbp.pl/api/exchangerates/rates/a/usd/?format=json",
                timeout=15,
            )
        )
        return d["rates"][0]["mid"], d["rates"][0]["effectiveDate"]
    except Exception:
        return 4.00, "awaryjny (NBP niedostępne)"


def zapisz_koszt(dry_run):
    """Dopisuje wiersz biegu do `<katalog>/koszty.jsonl`; zwraca (usd, pln, kurs, data kursu)."""
    usd = float(brama_modelu.UZYCIE.get("usd") or 0.0)
    kurs, kurs_data = kurs_nbp()
    pln = usd * kurs
    wpis = {
        "data": ust.DZIS,
        "czas": datetime.datetime.now().isoformat(timespec="seconds"),
        "usd": round(usd, 5),
        "kurs_nbp": kurs,
        "pln": round(pln, 4),
        "dry_run": dry_run,
        **brama_modelu.pola_kosztow(),
    }
    with open(ust.KATALOG / "koszty.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(wpis, ensure_ascii=False) + "\n")
    return usd, pln, kurs, kurs_data


def linie_kosztu(usd, pln, kurs, kurs_data):
    """Linie kosztu do raportu: suma w USD i PLN oraz szczegóły bramy modelu (gdy były wywołania)."""
    linie = [
        f"\n💰 Koszt modelu: {usd:.4f} USD ≈ {pln:.2f} zł (kurs NBP {kurs} z {kurs_data})"
    ]
    if brama_modelu.linia_raportu():
        linie.append(brama_modelu.linia_raportu())
    return linie
