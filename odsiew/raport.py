"""Raport biegu odsiewu i powiadomienia: alarm o ofertach AI, alarm błędu, zapis raportu do pliku.

Raport zawsze trafia do dziennika biegu i do pliku `<katalog>/raporty/odsiew-<data>.txt`. Powiadomienie
(alarm biegu, alarm AI, awaria) idzie do programu z `[powiadomienie] polecenie` w odsiew.toml (treść na
wejściu standardowym), a bez niego tylko do pliku `<katalog>/alarmy.log`. Reguły alarmów jak w starym
vps/odsiew-nocny.py (D-2026-08-29, D-2026-08-31-03, D-2026-09-01-03).
"""

import datetime
import shlex
import subprocess

from odsiew import filtry_zrodla, log
from odsiew import ustawienia as ust
from odsiew.wzorce import czysc, wzorzec_alarm_ai

# --- ALARM AI (D-2026-08-31-03, polecenie właściciela 31.08) ---
# Osobne powiadomienie po KAŻDYM biegu, w którym wpadła oferta z AI albo
# automatyzacją w nazwie, albo z gęstym AI w treści (listy i próg w `[alarm_ai]` odsiew.toml).
ALARM_AI = []              # (tytuł, firma) — zbierane przez cały bieg


def zbierz_alarm_ai(o):
    """Kwalifikuje ofertę do alarmu: słowo z `[alarm_ai] tytul` ALBO co najmniej `prog_tresc` trafień z `tresc`."""
    tyt = str(o.get('title') or '')
    tresc = czysc(o.get('_pelny') or o.get('desc') or '')
    alarm = filtry_zrodla.alarm(o)
    rx_tytul = wzorzec_alarm_ai('tytul', alarm.get('tytul'))
    rx_tresc = wzorzec_alarm_ai('tresc', alarm.get('tresc'))
    prog = alarm.get('prog_tresc', ust.PROG_AI_TRESC)
    w_tytule = bool(rx_tytul and rx_tytul.search(tyt))
    w_tresci = bool(prog > 0 and rx_tresc and len(rx_tresc.findall(tresc)) >= prog)
    if w_tytule or w_tresci:
        wpis = (tyt.strip()[:90], str(o.get('company') or '').strip()[:50])
        if wpis not in ALARM_AI:
            ALARM_AI.append(wpis)


def wyslij_alarm_ai():
    """Wiadomość w formacie zamówionym przez właściciela: nagłówek, zdanie, same nazwy."""
    if not ALARM_AI:
        return
    linie = ['ALARM OFERT PRACY', '', 'masz nowe oferty zwiazane z AI', '']
    for tyt, firma in ALARM_AI:
        linie.append(f'{tyt} — {firma}' if firma else tyt)
    powiadom('\n'.join(linie))
    log(f'[alarm-ai] powiadomienie o {len(ALARM_AI)} ofertach')


def powiadom(tekst):
    """Powiadomienie: zawsze wpis w `<katalog>/alarmy.log`, a przy ustawionym poleceniu także ten program."""
    with open(ust.KATALOG / 'alarmy.log', 'a', encoding='utf-8') as f:
        f.write(f'--- {datetime.datetime.now().isoformat(timespec="seconds")}\n{tekst}\n')
    if ust.POLECENIE_POWIADOMIENIA:
        subprocess.run(shlex.split(ust.POLECENIE_POWIADOMIENIA), input=tekst, text=True,
                       timeout=60, check=True)


def linie_wyniku(patches, odrzuty, kandydaci, do_potw, pominiete_duplikaty):
    """Podsumowanie puli, lista kandydatów i pierwszych 12 wierszy do potwierdzenia."""
    linie = [f'Pula: {sum(len(p) for p in patches.values())} ofert → odrzucone: {odrzuty}, '
             f'kandydaci: {len(kandydaci)}, do potwierdzenia: {len(do_potw)}, '
             f'pominięte duplikaty: {pominiete_duplikaty}']
    if kandydaci:
        linie.append('\n🎯 KANDYDACI:')
        for id_, t, c in kandydaci:
            linie.append(f'  • {t} ({c}) [#{id_}]')
    if do_potw:
        linie.append('\n❓ DO POTWIERDZENIA:')
        for id_, t, powod, rodzaj in do_potw[:12]:
            linie.append(f'  • [{rodzaj}] {t} — {powod} [#{id_}]')
        if len(do_potw) > 12:
            linie.append(f'  …i {len(do_potw) - 12} kolejnych (kolumna Triaż w magazynie)')
    return linie


def zapisz_raport(raport):
    """Raport biegu do `<katalog>/raporty/odsiew-<data>.txt` (dopisany, kilka biegów dziennie)."""
    kat = ust.KATALOG / 'raporty'
    kat.mkdir(parents=True, exist_ok=True)
    with open(kat / f'odsiew-{ust.DZIS}.txt', 'a', encoding='utf-8') as f:
        f.write(raport + '\n\n')


def czy_alarm(raport):
    """D-2026-08-29: powiadomienie TYLKO przy błędach i alarmach, codzienna lista ofert to szum."""
    return ('🚨' in raport) or ('błąd oceny' in raport) or ('brak JSON' in raport)
