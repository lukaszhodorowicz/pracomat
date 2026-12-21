"""Zapis wspólnego werdyktu i skierowanie oferty do odpowiedniej kolejki odsiewu."""

from automat.preferencje_trybu import profil
from odsiew import filtry_zrodla, log, skrypt_zapis, ustawienia as ust
from odsiew import tryb_pracy as t
from odsiew.nieocenione import NIEOCENIONA, PREFIKS_POWODU, nieoceniona
from odsiew.wzorce import szukaj
from automat import slad


POWOD_ODRZUTU = 'Tryb pracy nie pasuje do Profilu'
POWOD_OCZEKIWANIA = 'Tryb pracy czeka na sprawdzenie przez agenta'
POWOD_NIEPOTWIERDZENIA = 'Agent nie potwierdził trybu pracy'


def _checkpoint_trybu(r):
    triaz = r.get('Triaż')
    powod = str(r.get('Powód odsiewu') or '')
    return (
        triaz == t.TRYB_TRIAZ
        or triaz == 'ODRZUC' and powod.partition('\n')[0] == POWOD_ODRZUTU
        or triaz == NIEOCENIONA and powod == POWOD_OCZEKIWANIA
    )


def bez_werdyktu_modelu(r):
    """cv-match-143: bezpiecznik triażu to brak werdyktu, więc ponowienie traktuje ofertę jak bez triażu."""
    powod = str(r.get('Powód odsiewu') or '')
    return nieoceniona(r.get('Triaż'), powod) and powod.strip().lower().startswith(PREFIKS_POWODU)


def historyczna_blokada_3b(r):
    """Rozpoznaje dawną blokadę także po zapisaniu samej oceny trybu."""
    return r.get('Triaż') == 'DO_POTWIERDZENIA' and szukaj(
        'blokada_3b', (r.get('Powód odsiewu') or '').partition('\n')[0],
        filtry_zrodla.wzorce(r).get('blokada_3b')
    )


def stara_blokada_3b(r):
    return not t.odczytaj(r) and historyczna_blokada_3b(r)


@slad.wezel('Tryb pracy: dopuszczenie do triażu')
def gotowa_do_triazu(r, triaz):
    """Triaż profilowy może ruszyć po zdjęciu blokady trybu lub przy ponowieniu."""
    return not triaz or nieoceniona(triaz, r.get('Powód odsiewu')) or stara_blokada_3b(r)


def zapisany_profil(r):
    """Profil skryptu ma pierwszeństwo przed historyczną oceną agenta."""
    return skrypt_zapis.odczytaj(r).get("profil", t.odczytaj(r).get("profil"))


def profil_zmieniony(r, kandydat):
    """Porównaj zapisany Profil aktywnej oferty z bieżącymi preferencjami."""
    if str(r.get("Status aplikacji") or r.get("status") or "").strip():
        return False
    zapisany = zapisany_profil(r)
    return zapisany is not None and zapisany != profil(kandydat)


def wymaga_ponowienia(r, kandydat, *, ponow_nieocenione=False):
    """Wspólna kwalifikacja ponowień w biegu odsiewu i w cyklu."""
    from odsiew.sprzecznosci_triazu import TRIAZ

    triaz = str(r.get("Triaż") or r.get("triaz") or "").strip()
    if triaz == TRIAZ or str(r.get("Status aplikacji") or r.get("status") or "").strip():
        return False
    return profil_zmieniony(r, kandydat) or (
        ponow_nieocenione and nieoceniona(triaz, r.get("Powód odsiewu"))
    )


@slad.wezel('Tryb pracy: ocena oferty')
def ocen_wiersz(r, agent, *, od_nowa=False):
    poprzedni = t.odczytaj(r)
    if not od_nowa and r.get('Triaż') and poprzedni.get('profil') == profil(ust.KANDYDAT) and (
        poprzedni.get('werdykt') in (t.PASUJE, t.NIE_PASUJE) or poprzedni.get('agent')
    ):
        return poprzedni
    return t.rozstrzygnij(r, ust.KANDYDAT, agent)


@slad.wezel('Tryb pracy: przygotowanie zapisu')
def wpis(r, wynik, *, sam_tryb=False):
    oid = r['id']
    w = {'id': oid, t.POLE: t.zapisz(wynik)}
    werdykt = wynik['werdykt']
    log(f'[tryb] #{oid}: {werdykt} — {wynik["cytat"]}')
    checkpoint_trybu = _checkpoint_trybu(r)
    triaz = '' if bez_werdyktu_modelu(r) else r.get('Triaż')
    if triaz and not checkpoint_trybu and (
        sam_tryb or not (stara_blokada_3b(r) or triaz in ('KANDYDAT', 'SZKOLENIE_AI'))
    ):
        return w
    if werdykt == t.PASUJE and checkpoint_trybu:
        w.update({'Triaż': '', 'Powód odsiewu': ''})
    elif werdykt == t.NIE_PASUJE:
        w.update({'Triaż': 'ODRZUC',
                  'Powód odsiewu': f'{POWOD_ODRZUTU}\nCYTAT: {wynik["cytat"]}'})
    elif werdykt == t.NIEPEWNE:
        if wynik.get('agent'):
            w.update({'Triaż': t.TRYB_TRIAZ, 'Powód odsiewu': f'{POWOD_NIEPOTWIERDZENIA}\n'
                      f'CYTAT: {wynik["cytat"]}\nZADANIE: rozstrzygnij przy wyborze oferty'})
        else:
            w.update({'Triaż': NIEOCENIONA, 'Powód odsiewu': POWOD_OCZEKIWANIA})
    return w
