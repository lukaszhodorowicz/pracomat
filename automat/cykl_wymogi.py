"""Krok cyklu „wymogi”: podproces `odsiew.wymogi_uruchom` na puli nowych ofert i ofert wracających z `okno_dni`.

Pula obejmuje oferty z okna „nowych” (`[progi] okno_nowych_h`), oferty przywrócone przez ocenę trybu oraz oferty
z okna `okno_dni`, które przeszły odsiew (w tym cyklu albo wcześniej) i nadal nie mają wyniku procentowego.
Raport kroku podaje osobno liczbę ofert nowych i tych, które wróciły.
"""

import json
import time
from pathlib import Path

from automat.pula_cyklu import pula_wymogow, pula_wymogow_podzial


def krok_cyklu(cykl, podproces, zegar=time.monotonic, *, pula=None):
    """Zwraca (status, kod, uwagi); uwagi podają osobno oferty nowe i wracające. `pula` {tabela: {id}} zastępuje okna."""
    if pula is not None:
        nowe, wrocily = pula, {}
    elif cykl.kon is None:
        nowe, wrocily = pula_wymogow(cykl.kon, cykl.okno_godzin()), {}
    else:
        okno_dni = cykl.kon.dane.get("okno_dni", 7)
        nowe, wrocily = pula_wymogow_podzial(
            cykl.kon,
            cykl.okno_godzin(),
            okno_dni,
            ponowione=getattr(cykl, "ponowione_w_odsiewie", None),
        )
    tabele = sorted(set(nowe) | set(wrocily))
    pula = {t: nowe.get(t, set()) | wrocily.get(t, set()) for t in tabele}
    plik_id, plik = cykl.tmp / "wymogi-id.json", cykl.tmp / "wymogi.json"
    plik_id.write_text(json.dumps({str(t): sorted(v) for t, v in pula.items()}), encoding="utf-8")
    start = zegar()
    kod = podproces([
        "odsiew.wymogi_uruchom", "--config", str(cykl.odsiew_toml.absolute()),
        "--config-automatu", str(Path(cykl.a.config).expanduser().absolute()),
        "--tylko-id", str(plik_id), "--wynik-json", str(plik),
    ] + ["--na-sucho"] * cykl.a.na_sucho)
    ile_nowych = sum(len(v) for v in nowe.values())
    ile_wrocilo = sum(len(v) for v in wrocily.values())
    liczby = f"ofert z okna nowych: {ile_nowych}, wróciły: {ile_wrocilo}, czas: {zegar() - start:.0f} s"
    if not plik.is_file():
        return "blad", kod, f"podproces wymogów zakończył się bez wyniku; {liczby}"
    wynik = json.loads(plik.read_text(encoding="utf-8"))
    return wynik["status"], kod, f"{wynik['uwagi']}; {liczby}"
