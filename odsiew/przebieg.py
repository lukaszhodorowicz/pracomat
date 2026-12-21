"""Przebieg odsiewu jednej tabeli: duplikaty, czarna lista, skrypt, model lokalny, kryteria i zwiad."""

from dataclasses import dataclass, field

from automat import kryteria
from automat import polityka_oceny
from automat.polityka_stawki import ustawienia_mapy
from odsiew import kanal_biegu, kopie, log, model_krok, opisy, po_odsiewie, skrypt_tabela, skrypt_zapis, tryb_pracodawcy, tryb_zapis, wiersze
from odsiew import ustawienia as ust
from odsiew.bramki import duplikat_wyslanego
from odsiew.kanal_wpis import zloz_wpis_kanalu
from odsiew.slad_etapu import czarna_lista, dupel, sledz, przebieg_tabeli
from odsiew.ustawienia import brama_modelu
from odsiew.werdykt import DP
from odsiew.wiersze import ogranicz, pobierz_pule, wskazany, zapisz
from odsiew.zwiad import kanal_recon
from automat import slad


@dataclass
class Bieg:
    """Stan jednego biegu odsiewu, wspólny dla wszystkich tabel."""

    dry_run: bool = False
    limit: int = 0
    wyslane: list = field(default_factory=list)
    firmy_ban: list = field(default_factory=list)
    patches: dict = field(default_factory=dict)
    zapisane: dict = field(default_factory=dict)  # ile wpisów już poszło do magazynu (zapis przyrostowy)
    kandydaci: list = field(default_factory=list)
    do_potw: list = field(default_factory=list)
    kand_oferty: dict = field(default_factory=dict)
    odrzuty: int = 0
    nieocenione: int = 0  # oferty bez werdyktu modelu (NIEOCENIONA), czekają na ponowienie w cyklu
    pominiete_duplikaty: int = 0
    stan_modelu: object = None  # `model_krok.StanModelu`: jedna rozgrzewka modelu na cały bieg
    blad_modelu: str = ""  # pierwsza awaria lokalnego modelu (status błędu biegu z powodem w Dzienniku)
    bez_kopii: bool = False  # True przy ręcznym „Oceń ponownie” — liczy od nowa bez brania wyniku kopii
    kopie_model: object = None  # indeks gotowych wyników modelu lokalnego w biegu
    kopie_kanal: dict = field(default_factory=dict)  # indeks gotowych kanałów w biegu
    z_kopii_model: list = field(default_factory=list)
    z_kopii_kanal: list = field(default_factory=list)
    adresy: dict = field(default_factory=dict)  # grupy szukania adresu z czasem (z pamięci, skrypt, ChatGPT, brak)


@slad.wezel('Odsiew: kryteria i szukanie kanału')
def ocen_kandydata(o, kandydat, v, powod):
    """Przygotuj jeden wpis z kryteriami i zwiadem kanału, bez oceny wstępnej modelem."""
    ocena = polityka_oceny.ustawienia(ust.DANE)
    lista_kryt = kryteria.zloz(
        o, kandydat, {}, mapa=ocena["kryteria_mapy"],
        stawka=ustawienia_mapy(o, ust.DANE, ust.DANE_CZUJKI),
    )
    kryt_json = kryteria.zapisz_json(lista_kryt)
    log(f'[kanał] {o["id"]} {o["title"][:40]}...')
    try:
        # Pamięć tablic, zamek firmy, podsumowanie grup i spór do pytania jak w kroku kanału (odsiew/kanal_biegu.py).
        k = kanal_biegu.szukaj(o, lambda oferta: kanal_recon(oferta), na_sucho=wiersze.NA_SUCHO)
    except brama_modelu.BladModelu as e:
        log(f'  [kanał] {o["id"]}: model niedostępny ({str(e)[:90]}) — zwiad czeka na ponowienie')
        return None
    wpis_k, kanal_info = zloz_wpis_kanalu(o, k, powod=powod, dzis=ust.DZIS, auto_odrzut=ust.AUTO_ODRZUT_PO_ZWIADZIE)
    wpis = {'id': o['id'], 'Triaż': v, 'Powód odsiewu': powod}
    if kryt_json:
        wpis['Kryteria'] = kryt_json
    wpis.update(wpis_k)
    if k is not None and kanal_info not in ('WYGASŁA', 'geo BLOKADA'):
        wpis_tryb, m_tryb = tryb_pracodawcy.sprawdz_dla_kanalu(
            opisy.wiersz_z_pakietu(o), o.get('tab') or 0, k, dzis=ust.DZIS, kandydat=kandydat, dane=ust.DANE)
        if wpis_tryb:
            wpis.update(wpis_tryb)
            if m_tryb.get('odpadlo'):
                kanal_info = tryb_pracodawcy.ODRZUT_TRYBU
    return wpis, kanal_info


def tabela(table, b):
    """Triaż wierszy bez statusu i bez triażu w jednej tabeli; wpisy w `b.patches[table]`."""
    b.patches.setdefault(table, [])
    b.zapisane.setdefault(table, 0)
    pula = pobierz_pule(table)
    # idempotencja: wiersz z wypełnionym Triaż = etap zaliczony (checkpoint w Baserow),
    # nie przeliczaj co noc kandydatów czekających na decyzję właściciela. Wyjątek: oferta
    # NIEOCENIONA (model nie dał werdyktu), którą cykl wskazał do ponowienia w `--tylko-id`;
    # cykl pilnuje limitu sztuk (automat.cykl.pula_ponowien).
    pula = [
        r
        for r in pula
        if not (r.get("Triaż") or "").strip()
        or tryb_zapis.wymaga_ponowienia(
            r, ust.KANDYDAT, ponow_nieocenione=wskazany(table, r["id"]),
        )
        or (
            wiersze.SCISLE_ID
            and wskazany(table, r["id"])
            and (
                (b.bez_kopii and kopie.ma_skopiowany_odsiew(r))
                or (
                    not skrypt_zapis.w_grze(r)
                    and (
                        str(r.get("Triaż") or "").strip().upper() in ("KANDYDAT", "SZKOLENIE_AI")
                        or (
                            str(r.get("Triaż") or "").strip().upper() == DP
                            and any(s in str(r.get("Powód odsiewu") or "").casefold() for s in ("brak", "krótki", "opis"))
                        )
                    )
                )
            )
        )
    ]
    pula = ogranicz(table, pula)
    if b.limit:
        pula = pula[:b.limit]
    log(f'tab {table}: {len(pula)} wierszy bez statusu i bez triażu')
    if not pula:
        return

    with przebieg_tabeli(table, pula, b.patches[table]):
        _ocen_pule(table, b, pula)


def _ocen_pule(table, b, pula):
    # D-2026-08-07-13: duplikat zatrzymujemy przed oceną trybu i przed
    # pakietem do modelu. Porównanie nie korzysta z portalu ani długości opisu.
    duplikaty = [(r, dupel(table, r, b.wyslane, duplikat_wyslanego)) for r in pula]
    duplikaty = [(r, id_wyslanej) for r, id_wyslanej in duplikaty if id_wyslanej is not None]
    for r, id_wyslanej in duplikaty:
        powod = f'duplikat wysłanego {id_wyslanej}'
        wpis = {'id': r['id'], 'Status aplikacji': f'POMINIĘTE {ust.DZIS} ({powod})'}
        if wiersze.SCISLE_ID:
            wpis.update({'Triaż': 'ODRZUC', 'Powód odsiewu': powod})
        b.patches[table].append(wpis)
        b.pominiete_duplikaty += 1
        log(f'[duplikat] tab {table} #{r["id"]} → pominięte, wysłane #{id_wyslanej}')
    odsiane_duplikaty = {r['id'] for r, _ in duplikaty}
    pula = [r for r in pula if r['id'] not in odsiane_duplikaty]
    if not pula:
        return

    # Czarna lista pracodawców (firmy-blokowane.json): firma raz odrzucona przez
    # właściciela wraca co tydzień z tym samym opisem pod nowym tytułem. Odrzut idzie
    # PRZED bramkami i modelem — zero tokenów, zero wierszy w worku.
    blokowane = []
    for r in pula:
        with sledz(table, r):
            trafienie = czarna_lista(r, b.firmy_ban)
        if trafienie:
            blokowane.append((r, trafienie[0], trafienie[1]))
    for r, nazwa, powod in blokowane:
        b.patches[table].append({
            'id': r['id'],
            'Status aplikacji': f'ODRZUCONE {ust.DZIS} (czarna lista pracodawców: {nazwa})',
            'Triaż': 'ODRZUC',
            'Powód odsiewu': f'pracodawca na czarnej liście: {nazwa}\n{powod}'})
        b.odrzuty += 1
    if blokowane:
        log(f'tab {table}: {len(blokowane)} wierszy odrzuconych z czarnej listy '
            f'pracodawców (bez pytania modelu)')
        odsiane_firmy = {r['id'] for r, _, _ in blokowane}
        pula = [r for r in pula if r['id'] not in odsiane_firmy]
    if not pula:
        return

    dlugie, za_krotkie, odrzucone, wpisy_skryptu = skrypt_tabela.ocen_pule(table, pula, bez_kopii=b.bez_kopii)
    if odrzucone:
        b.patches[table].extend(odrzucone)
        b.odrzuty += len(odrzucone)
        zapisz(table, b.patches[table][b.zapisane[table]:])
        b.zapisane[table] = len(b.patches[table])
    dlugie = model_krok.ocen_tabele(table, b, dlugie, wpisy_skryptu)

    for r in za_krotkie:
        # Brak treści to nie blokada trybu — wiersz zostaje w ogólnym worku, bo obsługuje go
        # krok 0 (odsiew/opisy.py czyści `Triaż`, gdy dociągnie opis). Wrzucenie go do
        # worka trybu zniekształcałoby licznik i słało go do etapu 3b (recenzja 31.07).
        b.patches[table].append({**wpisy_skryptu[r['id']], 'Triaż': DP,
                               'Powód odsiewu': 'brak/za krótki opis — oceń ręcznie\n'
                                                'CYTAT: ogłoszenie nie ma treści w bazie\n'
                                                'ZADANIE: dociągnij pełny opis z adresu oferty'})
        b.do_potw.append((r['id'], (r.get('Job Title') or '')[:45], 'brak opisu', 'ogólna'))

    po_odsiewie.ocen_oferty_w_grze(table, b, dlugie, wpisy_skryptu, ocen_kandydata)


def zapisz_reszte(b):
    """Zapis wpisów, które nie poszły zapisem przyrostowym."""
    for table in ust.TABELE:
        reszta = b.patches.get(table, [])[b.zapisane.get(table, 0):]
        if reszta:
            zapisz(table, reszta)
            b.zapisane[table] = len(b.patches[table])
    log('Magazyn ' + ('(na sucho, bez zapisu)' if b.dry_run else 'zapisane') + ': '
        + ', '.join(f'{t}={len(b.patches.get(t, []))}' for t in ust.TABELE))
