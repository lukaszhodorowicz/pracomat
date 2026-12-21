"""Tryb `--przelicz-bramki`: ponowna bramka narzędzi na już otriażowanych wierszach.

Bez dociągania opisów, bez etapu 3b, bez modelu i bez kosztów (D-2026-08-07-12, D-2026-08-07-13).
Przeniesione dosłownie ze starego vps/odsiew-nocny.py.
"""

from odsiew import log
from odsiew import ustawienia as ust
from odsiew.bramki import cytat_z_powodu, narzedzie_bez_odrzutu
from odsiew.werdykt import DP_WYMOG
from odsiew.wiersze import pobierz_pule, zapisz

def przelicz_bramki(dry_run=False, limit=0):
    """Przelicza tylko mechaniczne bramki na już otriażowanych wierszach.

    D-2026-08-07-12: ten tryb naprawia stare checkpointy bez dociągania opisów i bez
    modelu. D-2026-08-07-13: bramka narzędzi działa na zapisanym cytacie, bo nie ma tu
    sensu ponownie uruchamiać triażu tylko po to, żeby odbudować jego odpowiedź.
    """
    stat = {'sprawdzono': 0, 'narzedzia': 0, 'zapisane': 0}
    for table in ust.TABELE:
        rows = pobierz_pule(table)
        cele = [r for r in rows
                if str(r.get('Triaż') or '').strip()
                and not str(r.get('Status aplikacji') or '').strip()]
        if limit:
            cele = cele[:limit]
        stat['sprawdzono'] += len(cele)
        patches = []
        for r in cele:
            # Bramka narzędzi ma sens tylko dla starego werdyktu ODRZUC. Wtedy cofamy go
            # do worka wymogu, tak samo jak w normalnym triażu (D-2026-08-06-15).
            if str(r.get('Triaż') or '').strip() == 'ODRZUC':
                cytat = cytat_z_powodu(r.get('Powód odsiewu'))
                narz = narzedzie_bez_odrzutu({'cytat': cytat})
                if narz:
                    stary_powod = str(r.get('Powód odsiewu') or '').strip()
                    dopisek = (f'[werdykt ODRZUC cofnięty bramką narzędzi — „{narz}" '
                               f'jest na liście „to nie jest powód odrzutu"; '
                               f'D-2026-08-31-01: to KANDYDAT, narzędzie do nauczenia]')
                    powod = f'{stary_powod}\n\n{dopisek}' if stary_powod else dopisek
                    patches.append({'id': r['id'], 'Triaż': 'KANDYDAT',
                                    'Powód odsiewu': powod})
                    stat['narzedzia'] += 1
                    log(f'[przelicz-bramki] tab {table} #{r["id"]} — narzędzie: {narz} '
                        f'→ {DP_WYMOG}')

        if patches:  # na sucho `zapisz` tylko zapamiętuje wpisy
            zapisz(table, patches, etap='przelicz-bramki')
            stat['zapisane'] += 0 if dry_run else len(patches)

    log(f'--przelicz-bramki: sprawdzono {stat["sprawdzono"]}, '
        f'bramka narzędzi {stat["narzedzia"]}'
        + (' (dry-run: bez zapisu)' if dry_run else f', zapisano {stat["zapisane"]}'))
    return stat
