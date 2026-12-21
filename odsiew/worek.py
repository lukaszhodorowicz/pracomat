"""Wygaszanie starych ofert do potwierdzenia i dzienny puls kolejki."""

import datetime
import json

from odsiew import filtry_zrodla, log, sprzecznosci_triazu, ustawienia as ust
from odsiew.nieocenione import nieoceniona
from odsiew.werdykt import DP
from odsiew.wiersze import zapisz


def wiek_dni(r):
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(str(r.get('Pobrano') or '')[:10])).days
    except ValueError:
        return -1


def w_worku(r, rodzaj=None):
    t = str(r.get('Triaż') or '').strip()
    if not t.startswith(DP) or str(r.get('Status aplikacji') or '').strip():
        return False
    if nieoceniona(t, r.get('Powód odsiewu')):
        return False
    return t == rodzaj if rodzaj else True


def wygaszanie(table, rows, dry_run):
    cele = [(r, filtry_zrodla.prog(r, "dni_wygaszenia", ust.DNI_WYGASZENIA)) for r in rows
            if w_worku(r) and r.get("Triaż") != sprzecznosci_triazu.TRIAZ]
    cele = [(r, dni) for r, dni in cele if wiek_dni(r) > dni]
    if cele:
        zapisz(table, [{'id': r['id'], 'Status aplikacji': f'ODRZUCONE {ust.DZIS} (wygasło bez rozstrzygnięcia '
                       f'po {dni} dniach)'} for r, dni in cele], etap='wygaszanie')
    for r, _ in cele:
        log(f'[wygaszanie] {r["id"]} {str(r.get("Job Title"))[:45]} — {wiek_dni(r)} dni')
    return len(cele)


def zapisz_puls_worka(n):
    plik = ust.KATALOG / 'worek.jsonl'
    historia = []
    if plik.exists():
        for linia in plik.read_text(encoding='utf-8').splitlines():
            try:
                historia.append(json.loads(linia))
            except ValueError:
                pass
    historia = [h for h in historia if h.get('data') != ust.DZIS] + [{'data': ust.DZIS, 'worek': n}]
    with plik.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'data': ust.DZIS, 'worek': n}, ensure_ascii=False) + '\n')
    ost = [h['worek'] for h in historia[-3:] if isinstance(h.get('worek'), int)]
    return len(ost) == 3 and ost[0] < ost[1] < ost[2]
