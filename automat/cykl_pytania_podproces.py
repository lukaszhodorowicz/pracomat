"""Uruchomienie pytań o tryb w sekwencyjnym cyklu i opis wyniku kroku."""

import json

from automat import cykl_linkedin, logowanie_chatgpt


def krok_cyklu(cykl, podproces, tylko_id=None):
    """Krok pytań o tryb; `tylko_id` (plik JSON {tabela: [id]}) zawęża go do puli mini-cyklu."""
    plik = cykl.tmp / 'pytania-trybu.json'
    arg = [
        'automat.przelicz_pytania_trybu', '--config', str(cykl.a.config),
        '--odsiew', str(cykl.odsiew_toml), '--wynik-json', str(plik),
        '--budzet-trybu', str(cykl.tmp / 'budzet-trybu'),
    ] + (['--tylko-id', str(tylko_id)] if tylko_id else [])
    if cykl.a.na_sucho:
        arg += ['--na-sucho', '--bez-agenta']
    kod = podproces(arg)
    wynik = json.loads(plik.read_text(encoding='utf-8')) if plik.is_file() else {}
    uwagi = podsumowanie(wynik) if wynik else ''
    if kod == 0 and not cykl.a.na_sucho and (pula := wynik.get('do_triazu')):
        if not logowanie_chatgpt.wylogowany(logowanie_chatgpt.dostawca_na_biezaco(cykl.kon)):
            kod = cykl.triaz(pula, scisle=True)
            uwagi = cykl_linkedin.z_miarami(cykl.tmp, uwagi)
    status = 'na_sucho' if cykl.a.na_sucho and kod == 0 else cykl.wynik_kodu('pytania_trybu', kod)[0]
    return status, kod, uwagi


def podsumowanie(liczby):
    tekst = 'pytań o tryb: przed {przed}, zamknięte {zamkniete}, zostaje {zostaje}'.format(**liczby)
    if pominiete := liczby.get('pominiete_stara_tabela'):
        tekst += f', pominięte: stara tabela {pominiete}'
    return tekst + (f'; {liczby["adresy"]}' if liczby.get('adresy') else '')
