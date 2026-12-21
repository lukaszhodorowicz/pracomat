"""Ponowna ocena otwartych pytań o tryb pracy przed wyborem dnia.

python3 -m automat.przelicz_pytania_trybu --config automat.toml [--na-sucho]
Próba na sucho ocenia te same oferty i może zużyć zwykły budżet agenta.
"""

import argparse
import json
import sqlite3
from contextlib import nullcontext
from pathlib import Path

from automat import blokada, konfiguracja, logowanie_chatgpt, rozstrzygniecia as roz, slad, stan as st, teczka, wybor, wybor_trybu
from automat.cykl_pula_modelu import PraceOfert
from automat.cykl_pytania_podproces import krok_cyklu, podsumowanie  # noqa: F401
from automat.historyczne_blokady_trybu import pozostale_blokady
from automat.magazyn import Magazyn, OdmowaZapisu
from automat.pula_cyklu import pula_po_pytaniu_o_tryb
from odsiew import kanal_biegu, log, przebieg, tryb_pracy as tryb, tryb_zapis
from odsiew.opisy import pakiet
from odsiew.skrypt_tryb_pracodawcy import KLUCZ_SPORU
from odsiew.ustawienia import brama_modelu


def _pytania(kat):
    lista = roz.wczytaj(kat)
    if any(
        r['odpowiedz'] != 'zastąpione'
        for folder in (kat, *(kat / '_archiwum').glob('*'))
        for r in roz.rozstrzygniete(folder, 'tryb')
    ):
        return lista, None
    otwarte = roz.otwarte(lista, 'tryb')
    if any(r.get(KLUCZ_SPORU) for r in otwarte):
        return lista, None  # spór ogłoszenia ze stroną pracodawcy rozstrzyga właściciel, nie reguły ani agent
    return lista, otwarte


@slad.wezel('Pytania o tryb: treść pytania')
def _wpis(oferta, wynik):
    wpis = {'id': oferta['id'], tryb.POLE: tryb.zapisz(wynik)}
    if wynik['werdykt'] == tryb.NIE_PASUJE:
        wpis.update(Triaż='ODRZUC', **{'Powód odsiewu': _powod(wynik)})
    else:
        triaz = oferta.get('Triaż')
        powod = oferta.get('Powód odsiewu') or ''
        pozostaly = pozostale_blokady(powod, worek_trybu=triaz == tryb.TRYB_TRIAZ)
        if triaz == tryb.TRYB_TRIAZ or (triaz == 'DO_POTWIERDZENIA' and pozostaly != powod):
            wpis.update(Triaż='DO_POTWIERDZENIA' if pozostaly else 'KANDYDAT',
                        **{'Powód odsiewu': pozostaly or _powod(wynik)})
    return wpis


@slad.wezel('Pytania o tryb: odpowiedź')
def _wpis_po_ocenie(oferta, wynik, kandydat):
    wpis = _wpis(oferta, wynik)
    werdykt = wpis.get('Triaż', oferta.get('Triaż'))
    if werdykt in wybor.KANDYDACI and not oferta.get('Kanał'):
        pakiet_oferty = {**pakiet(oferta), tryb.KLUCZ: wpis[tryb.POLE]}
        zwiad = przebieg.ocen_kandydata(pakiet_oferty, kandydat, werdykt, wpis.get('Powód odsiewu', _powod(wynik)))
        if zwiad is None:
            return None
        wpis.update(zwiad[0])
    return wpis


def _powod(wynik):
    powod = tryb_zapis.POWOD_ODRZUTU if wynik['werdykt'] == tryb.NIE_PASUJE else 'Tryb pracy pasuje do Profilu'
    return f'{powod}\nCYTAT: {wynik["cytat"]}'


def _przejdz_po_ocenie(stan, tab, wiersz, lista, ocena):
    if ocena['werdykt'] == tryb.NIE_PASUJE:
        cel = st.POMINIETA
    elif roz.otwarte(lista):
        return
    else:
        cel = st.NOWA
    stan.przejdz(tab, wiersz, cel, st.ZRODLO_PRZELICZENIA_TRYBU, _powod(ocena))


@slad.wezel('Pytania o tryb: zapis pytania i stanu')
def _zastosuj(magazyn, stan, aplikacja, kat, wpis, ocena):
    tab, wiersz = aplikacja['tab'], aplikacja['wiersz']
    lista, otwarte = _pytania(kat)
    if stan.aplikacja(tab, wiersz) != aplikacja or not otwarte:
        return False
    if magazyn.zapisz_odsiew(tab, [wpis]):
        return False
    przed = slad.migawka(otwarte) if slad.aktywny() else None
    for r in otwarte:
        r.update(
            odpowiedz='zastąpione', zastapione_przez=st.ZRODLO_PRZELICZENIA_TRYBU,
            zastosowano=True, ocena_trybu=ocena, stan_przed_ocena=aplikacja['zmieniono'],
        )
    roz.zapisz(kat, lista)
    _przejdz_po_ocenie(stan, tab, wiersz, lista, ocena)
    slad.dane({"pytania": {"przed": przed, "po": otwarte}, "wpis": wpis, "zapisano": True})
    return True


def _dokoncz_przejscie(stan, wyniki, aplikacja, kat, lista):
    # Zapis teczki mógł się udać tuż przed przerwaniem procesu lub błędem stan.db.
    ocena = wybor_trybu.ocena_zamknietego_pytania(lista, aplikacja)
    if not ocena:
        return
    tab, wiersz = aplikacja['tab'], aplikacja['wiersz']
    if (zamek := wybor_trybu.zamek_oferty(wyniki, tab, wiersz)) is not None:
        with zamek:
            aktualna, otwarte = _pytania(kat)
            if aktualna == lista and otwarte == [] and stan.aplikacja(tab, wiersz) == aplikacja:
                _przejdz_po_ocenie(stan, tab, wiersz, aktualna, ocena)


@slad.wezel("Pytania o tryb: zapis ponownego sprawdzenia")
def _zapisz_sprawdzenie(kat, lista, otwarte):
    przed = slad.migawka(otwarte) if slad.aktywny() else None
    for r in otwarte:
        r['ostatnie_sprawdzenie_trybu'] = st.teraz()
    roz.zapisz(kat, lista)
    slad.dane({"pytania": {"przed": przed, "po": otwarte}})


def przelicz(magazyn, stan, wyniki, kandydat, agent, *, na_sucho=False, pula=None, po_zamknieciu=None, tylko=None):
    """Ponowna ocena ofert z otwartym pytaniem o tryb (`tylko`: zbiór (tab, id) puli); zwiad adresu jak w kroku kanału."""
    with kanal_biegu.zbieraj():
        liczby = _przelicz(magazyn, stan, wyniki, kandydat, agent, na_sucho=na_sucho, pula=pula, po_zamknieciu=po_zamknieciu, tylko=tylko)
        if opis_adresow := kanal_biegu.opis():
            liczby['adresy'] = opis_adresow
    return liczby


def _przelicz(magazyn, stan, wyniki, kandydat, agent, *, na_sucho=False, pula=None, po_zamknieciu=None, tylko=None):
    teczki = teczka.indeks(wyniki)
    cele = []
    for a in stan.aplikacje(st.DECYZJA):
        klucz = (a['tab'], a['wiersz'])
        if not (kat := teczki.get(klucz)) or tylko is not None and klucz not in tylko:
            continue
        lista, otwarte = _pytania(kat)
        if otwarte and any(r.get('spor_portalu') for r in otwarte):
            continue  # spór portalu z opisem zamyka tylko właściciel, nie ponowna ocena agenta
        if otwarte:
            ostatnie = max(r.get('ostatnie_sprawdzenie_trybu', '') for r in otwarte)
            cele.append((ostatnie, *klucz, kat, a))
        elif otwarte == [] and not na_sucho:
            _dokoncz_przejscie(stan, wyniki, a, kat, lista)

    oferty, stare_tabele = {}, set()
    for tab in {tab for _, tab, _, _, _ in cele}:
        try:
            oferty[tab] = {r['id']: r for r in magazyn.wiersze_odsiewu(tab)}
        except OdmowaZapisu:
            # Odczyt wierszy odmawia wyłącznie dla tabel spoza konfiguracji.
            stare_tabele.add(tab)
    uzyto = getattr(agent, "uzyto_w_ofercie", lambda: getattr(agent, "uzyto", 0))
    def sprawdz(cel):
        _, tab, wiersz, kat, aplikacja = cel
        oferta = oferty.get(tab, {}).get(wiersz)
        if oferta is None or not _pytania(kat)[1] or stan.aplikacja(tab, wiersz) != aplikacja:
            return False
        with slad.oferta(tab, wiersz, oferta.get('Company', '')), slad.obserwacja(
            "Pytania o tryb: przeliczenie", {"oferta": oferta, "pytania": _pytania(kat)[1]} if slad.aktywny() else None
        ):
            przed = uzyto()
            wynik = tryb.rozstrzygnij(oferta, kandydat, agent)
            pewny = wynik['werdykt'] in (tryb.PASUJE, tryb.NIE_PASUJE) and bool(wynik['cytat'])
            slad.dane({"ocena": wynik, "rozstrzygnięte przez reguły lub agenta": pewny})
            if na_sucho:
                return pewny
            if not pewny and uzyto() == przed:
                return False
            wpis = _wpis_po_ocenie(oferta, wynik, kandydat) if pewny else None
            if pewny and wpis is None:
                return False
            zamek = wybor_trybu.zamek_oferty(wyniki, tab, wiersz)
            if zamek is None:
                return False
            with zamek:
                if pewny:
                    if _zastosuj(magazyn, stan, aplikacja, kat, wpis, wynik):
                        # spór o adres ze zwiadu po ocenie staje się pytaniem z przyciskami (zasada 3)
                        kanal_biegu.zglos_spor(tab, {**oferta, **wpis}, kon={"sciezki.wyniki": str(wyniki)}, stan=stan)
                        return True
                else:
                    lista, otwarte = _pytania(kat)
                    if otwarte and stan.aplikacja(tab, wiersz) == aplikacja:
                        _zapisz_sprawdzenie(kat, lista, otwarte)
        return False

    def przelicz_oferte(cel):
        with kanal_biegu.zbieraj():
            try:
                zamknieto = sprawdz(cel)
            except brama_modelu.BladModelu:
                raise  # błąd dostawcy modelu kończy krok statusem „blad”, jak przy liczeniu po kolei
            except Exception as e:  # noqa: BLE001 — błąd jednej oferty nie zatrzymuje pytań
                log(f"[pytania o tryb] tab {cel[1]} #{cel[2]}: {type(e).__name__}: {str(e)[:120]}")
                zamknieto = False
            if zamknieto and po_zamknieciu:
                po_zamknieciu(cel[1], cel[2])
            return zamknieto, kanal_biegu.metryki()

    if pula is None:
        zamkniete = sum(sprawdz(cel) for cel in sorted(cele))
    else:
        with PraceOfert(pula) as prace:
            zamkniete = 0
            for zamknieto, metryki in prace.wykonaj(przelicz_oferte, sorted(cele)):
                zamkniete += zamknieto
                kanal_biegu.dolicz_metryki(metryki)
    liczby = {'przed': len(cele), 'zamkniete': zamkniete, 'zostaje': len(cele) - zamkniete}
    if stare_tabele:
        liczby['pominiete_stara_tabela'] = sum(cel[1] in stare_tabele for cel in cele)
    return liczby


def zarezerwowane_dla_pytan(kon):
    """Wiersze poza zwykłym odsiewem, dopóki obsługuje je krok pytań o tryb."""
    sc = kon['sciezki']
    stan = st.Stan(sc['stan_db'], tylko_odczyt=True)
    try:
        aplikacje = stan.aplikacje(st.DECYZJA)
    finally:
        stan.zamknij()
    if not aplikacje:
        return set()
    indeks = teczka.indeks(Path(sc['wyniki']).expanduser())
    klucze = ((a['tab'], a['wiersz']) for a in aplikacje)
    return {
        klucz for klucz in klucze
        if any(r.get('krok') == 'tryb' for r in roz.wczytaj(indeks.get(klucz)))
    }


def odczytaj_zarezerwowane(kon) -> set:
    """Oferty z otwartym pytaniem o tryb pracy; brak bazy lub tabeli `aplikacje` daje pusty zbiór."""
    if not Path(kon['sciezki.stan_db']).expanduser().is_file():
        return set()
    try:
        return set(zarezerwowane_dla_pytan(kon))
    except sqlite3.OperationalError as e:
        if 'no such table' not in str(e):
            raise
        return set()


def main(argv=None):
    from odsiew import koszty, ustawienia
    from odsiew.tryb_agent import AgentTrybu

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--config', help='plik automat.toml')
    ap.add_argument('--odsiew', help='plik odsiew.toml')
    ap.add_argument('--na-sucho', action='store_true', help='bez zapisu ofert, stanu i teczek; agent w zwykłym limicie')
    ap.add_argument('--bez-agenta', action='store_true', help='tylko w próbie cyklu na sucho, bez płatnego modelu')
    ap.add_argument('--wynik-json', type=Path, help='zapisz liczniki kroku do pliku')
    ap.add_argument("--budzet-trybu", type=Path, help=argparse.SUPPRESS)
    ap.add_argument("--tylko-id", type=Path, help="plik JSON {tabela: [id]}: tylko te oferty (mini-cykl kreatora)")
    a = ap.parse_args(argv)
    tylko = {(int(t), int(i)) for t, ids in json.loads(a.tylko_id.read_text(encoding="utf-8")).items() for i in ids} if a.tylko_id else None
    if a.bez_agenta and not a.na_sucho:
        ap.error('--bez-agenta wymaga --na-sucho')
    try:
        config = konfiguracja.sciezka_pliku(a.config)
        kon = konfiguracja.wczytaj(str(config))
    except konfiguracja.BladKonfiguracji as e:
        ap.exit(2, f'BŁĄD KONFIGURACJI: {e}\n')
    sc = kon['sciezki']
    wyniki = Path(sc['wyniki']).expanduser()
    zamek = nullcontext() if a.na_sucho else blokada.zajmij(wyniki / '.wybor-trybu' / 'przelicz.lock')
    if zamek is None:
        ap.exit(4, 'Trwa przeliczanie pytań o tryb pracy.\n')
    with zamek:
        ustawienia.wczytaj(str(a.odsiew or sc.get('odsiew') or config.parent / 'odsiew.toml'), sciezka_automatu=str(config))
        magazyn = Magazyn(kon, tylko_odczyt=a.na_sucho)
        stan = st.Stan(sc['stan_db'], kon.poziom, tylko_odczyt=a.na_sucho)
        agent = AgentTrybu(a.budzet_trybu)
        dostawca = ustawienia.brama_modelu.USTAWIENIA['dostawca']
        sprawdz = (lambda _, wynik: wynik) if a.bez_agenta or logowanie_chatgpt.wylogowany(dostawca) else agent
        try:
            with slad.bieg("pytania o tryb", ustawienia=kon.dane.get("langfuse")):
                liczby = przelicz(magazyn, stan, wyniki, ustawienia.KANDYDAT, sprawdz, na_sucho=a.na_sucho, tylko=tylko)
            if a.wynik_json:
                if not a.na_sucho:
                    liczby["do_triazu"] = pula_po_pytaniu_o_tryb(kon.tabele, stan, magazyn, tylko)
                a.wynik_json.write_text(json.dumps(liczby), encoding='utf-8')
            else:
                print(podsumowanie(liczby))
        finally:
            stan.zamknij()
            getattr(magazyn, 'zamknij', lambda: None)()
            if agent.uzyto or any(ustawienia.brama_modelu.UZYCIE.values()):
                koszty.zapisz_koszt(a.na_sucho)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
