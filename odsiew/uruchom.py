"""Uruchomienie nocnego odsiewu: `python3 -m odsiew.uruchom --config <odsiew.toml> [--na-sucho] [--limit N] [--przelicz-bramki]`.

Kolejność kroków jak w starym vps/odsiew-nocny.py (D-2026-07-19-02/04):
0. dociąganie pełnych opisów (odsiew/opisy.py), 0b. worek DO_POTWIERDZENIA: wygaszanie
(odsiew/worek.py), 1-5. dla każdej tabeli: duble, czarna lista, odsiew skryptem, triaż i
zwiad kandydatów, zapis przez magazyn (odsiew/przebieg.py), 6. koszt w koszty.jsonl (odsiew/koszty.py),
7. raport do pliku i powiadomienie tylko przy alarmie (odsiew/raport.py).
`--na-sucho`: magazyn tylko do odczytu, wpisy do pliku `<katalog>/na-sucho/`, bez powiadomień; koszt
modelu i tak jest liczony i dopisany. Awaria biegu idzie do powiadomienia (poza próbą na sucho).
"""

import argparse
import os
import json
import sys
import traceback
from pathlib import Path

from automat import konfiguracja, logowanie_chatgpt, pamiec_tablic
from odsiew import kanal_biegu, kopie, koszty, log, opisy, opisy_linkedin, raport, wiersze, worek
from odsiew import ustawienia as ust
from odsiew.bramki import firmy_blokowane
from odsiew.przebieg import Bieg, tabela, zapisz_reszte
from odsiew.przelicz import przelicz_bramki
from odsiew.tryb_agent import AgentTrybu
from odsiew.tryb_zapis import ocen_wiersz, wpis
from odsiew.werdykt import DP_TRYB, DP_WYMOG
from automat import slad


def main(argv=None):
    """Jeden bieg odsiewu; zwraca 0 po zakończeniu (błąd biegu to wyjątek)."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--config", default="", help="plik odsiew.toml (albo zmienna CV_MATCH_ODSIEW)"
    )
    ap.add_argument("--config-automatu", help="plik automat.toml wskazujący wspólną konfigurację modeli")
    ap.add_argument(
        "--na-sucho",
        action="store_true",
        help="bez zapisu do magazynu i bez powiadomień",
    )
    ap.add_argument(
        "--limit",
        type=int,
        default=0,
        help="najwyżej tyle wierszy na tabelę (także w etapie 3b)",
    )
    ap.add_argument(
        "--przelicz-bramki",
        action="store_true",
        help="przelicz tylko mechaniczne bramki na otriażowanych wierszach",
    )
    ap.add_argument("--tylko-opisy", action="store_true", help="wykonaj samo dociąganie opisów bez modeli")
    ap.add_argument('--przelicz-tryb', action='store_true', help='ponów ocenę trybu dla ofert z --tylko-id')
    ap.add_argument(
        "--tylko-id",
        metavar="PLIK_JSON",
        help='triaż tylko wierszy z pliku {"<tabela>": [id, …]} (cykl: oferty z tego biegu czujki)',
    )
    ap.add_argument(
        "--scisle-id", action="store_true",
        help="ogranicz ręczną ocenę i kroki poprzedzające do wierszy z --tylko-id",
    )
    ap.add_argument(
        "--bez-kopii", action="store_true",
        help="licz wskazane oferty od nowa bez brania wyniku z kopii tego samego ogłoszenia",
    )
    ap.add_argument("--budzet-trybu", type=Path, help=argparse.SUPPRESS)
    ap.add_argument("--linkedin-json", type=Path, help=argparse.SUPPRESS)  # cykl po kolei: zatrzymanie i miary LinkedIna
    ap.add_argument("--czujka", type=Path, help="czujka.toml z ustawieniami LinkedIna (domyślnie z konta albo obok odsiew.toml)")
    a = ap.parse_args(argv)
    if a.tylko_opisy and (a.przelicz_bramki or a.przelicz_tryb):
        ap.error("--tylko-opisy wyklucza przeliczanie bramek i trybu")
    if a.przelicz_tryb and (not a.tylko_id or a.przelicz_bramki):
        ap.error('--przelicz-tryb wymaga --tylko-id i wyklucza --przelicz-bramki')
    if a.scisle_id and (not a.tylko_id or a.przelicz_bramki):
        ap.error("--scisle-id wymaga --tylko-id i zwykłego biegu odsiewu")
    wiersze.wyzeruj()
    raport.ALARM_AI.clear()
    try:
        wiersze.SCISLE_ID = a.scisle_id
        if a.tylko_id:
            with open(a.tylko_id, encoding="utf-8") as f:
                wiersze.TYLKO_ID = {int(k): {int(i) for i in v} for k, v in json.load(f).items()}
        ust.wczytaj(a.config or None, sciezka_automatu=a.config_automatu)
        sciezka = a.config_automatu or os.environ.get("CV_MATCH_CONFIG")
        ustawienia_sladu = ust.KON_AUTOMATU.dane.get("langfuse") if a.config_automatu else None
        with slad.bieg("odsiew", plik=sciezka or ust.KON_AUTOMATU, ustawienia=ustawienia_sladu), opisy_linkedin.bieg_procesu(
            a.linkedin_json, a.czujka or ust.CZUJKA_TOML
        ):
            return _wykonaj(a)
    finally:
        raport.ALARM_AI.clear()
        wiersze.wyzeruj()


def _wykonaj(a):
    if a.scisle_id and a.config_automatu:
        ust.KON = konfiguracja.wczytaj(a.config_automatu)
        ust.TABELE = ust.KON.tabele
    if not (a.przelicz_bramki or a.przelicz_tryb or a.tylko_opisy) and logowanie_chatgpt.wylogowany(ust.brama_modelu.USTAWIENIA["dostawca"]):
        log(logowanie_chatgpt.BLOKADA)
        a.tylko_opisy = True
    (ust.KATALOG / "logi").mkdir(parents=True, exist_ok=True)
    wiersze.otworz(a.na_sucho)
    try:
        if a.przelicz_bramki:
            # D-2026-08-07-12: naprawa starych checkpointów ma własną, krótką ścieżkę: bez
            # dociągania, etapu 3b, modelu i kosztów.
            przelicz_bramki(dry_run=a.na_sucho, limit=a.limit)
            return 0
        if a.przelicz_tryb:
            agent = AgentTrybu(a.budzet_trybu)
            liczba = 0
            for tab in ust.TABELE:
                cele = [r for r in wiersze.pobierz_pule(tab) if wiersze.wskazany(tab, r['id'])]
                liczba += len(cele)
                wpisy = []
                for r in cele:
                    with slad.oferta(tab, r['id'], r.get('Company', '')):
                        wpisy.append(wpis(r, ocen_wiersz(r, agent, od_nowa=True), sam_tryb=True))
                wiersze.zapisz(tab, wpisy, etap='tryb')
            if agent.uzyto:
                koszty.zapisz_koszt(a.na_sucho)
            if not liczba:
                log('[tryb] nie znaleziono wskazanych ofert bez statusu aplikacji')
            return 0 if liczba else 1
        if a.config_automatu:
            from automat.przelicz_pytania_trybu import zarezerwowane_dla_pytan

            wiersze.ZAREZERWOWANE_DLA_PYTAN.update(
                zarezerwowane_dla_pytan(konfiguracja.wczytaj(a.config_automatu))
            )
        if a.tylko_opisy:
            return int(bool(_dociagnij_opisy(a.na_sucho)["bledy_tabel"]))
        wynik_biegu = bieg(a.na_sucho, a.limit, bez_kopii=a.bez_kopii)
        return 1 if wynik_biegu.blad_modelu else 0
    finally:
        wiersze.ZAREZERWOWANE_DLA_PYTAN.clear()
        wiersze.zapisz_plan()


def _dociagnij_opisy(dry_run):
    suma = {"ok": 0, "cele": 0, "blad": 0, "krotkie": 0}
    bledy_tabel = 0
    for tab_dociag in ust.TABELE:
        try:
            d0 = opisy.dociagnij_opisy(dry_run=dry_run, tab=tab_dociag, log=log)
            for k in suma:
                suma[k] += d0[k]
        except Exception as e:
            bledy_tabel += 1
            log(f"[dociąganie] tab {tab_dociag} padł, idę dalej: {str(e)[:120]}")
    return {**suma, "bledy_tabel": bledy_tabel}


def bieg(dry_run, limit, *, bez_kopii=False):
    """Pełny bieg odsiewu na wszystkich tabelach magazynu."""
    b = Bieg(dry_run=dry_run, limit=limit, firmy_ban=firmy_blokowane(), bez_kopii=bez_kopii)
    if b.firmy_ban:
        log(f"czarna lista pracodawców: {len(b.firmy_ban)} wpisów")
    linie = [
        f"🌙 Nocny odsiew {ust.DZIS}" + (" (PRÓBA — bez zapisu)" if dry_run else "")
    ]

    # D-2026-08-07-13: oba źródła wysłanych aplikacji przed triażem. Błąd odczytu otwiera
    # drogę dalej, bo awaria magazynu nie może sama oznaczyć duplikatów.
    for tab_wyslane in ust.TABELE:
        try:
            b.wyslane += wiersze.pobierz_wyslane(tab_wyslane)
        except Exception as e:
            log(f"[duplikaty] tab {tab_wyslane} padł, bramka pominięta: {str(e)[:100]}")

    # krok 0 (D-2026-07-24-02): brakujące opisy PRZED budową puli, żeby pula zobaczyła
    # wypełniony opis i wyczyszczony Triaż → normalny triaż
    suma = _dociagnij_opisy(dry_run)
    linie.append(
        f"Dociąganie opisów: ok {suma['ok']}/{suma['cele']} "
        f"(błąd {suma['blad']}, krótkie {suma['krotkie']})"
    )

    wygaszone = 0
    for table in ust.TABELE:
        try:
            rows = wiersze.pobierz_pule(table)
            if wiersze.SCISLE_ID:
                rows = wiersze.ogranicz(table, rows)
            wygaszone += worek.wygaszanie(table, rows, dry_run)
        except Exception as e:
            log(f"[worek] tab {table} padł, idę dalej: {str(e)[:120]}")
    linie.append(f"Worek DO_POTWIERDZENIA: wygaszone {wygaszone}")

    if not dry_run:  # pierwsze uruchomienie wypełnia pamięć tablic z adresów zapisanych w bazie ofert
        pamiec_tablic.przygotuj(kanal_biegu.stan_db(dry_run), wiersze.MAG, ust.TABELE)
    with kanal_biegu.zbieraj() as zbior_kanalu:
        for table in ust.TABELE:
            tabela(table, b)
        zapisz_reszte(b)
        opis_adresow = kanal_biegu.opis()

    usd, pln, kurs, kurs_data = koszty.zapisz_koszt(dry_run)
    linie += raport.linie_wyniku(
        b.patches, b.odrzuty, b.kandydaci, b.do_potw, b.pominiete_duplikaty
    )
    for krok, zrodla in (("Odczyt pól", b.z_kopii_model), ("Szukanie adresu", b.z_kopii_kanal)):
        if opis_k := kopie.podsumowanie_kopii(zrodla):
            linie.append(f"{krok}: {opis_k}")
    if opis_adresow:
        linie.append(f"Szukanie adresu: {opis_adresow}")
    b.adresy = dict(zbior_kanalu.metryki)
    if b.nieocenione:
        linie.append(
            f"Nieocenione (model nie dał werdyktu, cykl ponowi triaż): {b.nieocenione}"
        )
    if b.blad_modelu:
        linie.append(f"Błąd modelu lokalnego: {b.blad_modelu}")

    # puls worka (D-2026-07-29-04): jedna linia alarmu, gdy rośnie trzeci dzień z rzędu
    try:
        w_worku = [
            r for t in ust.TABELE for r in wiersze.pobierz_pule(t) if worek.w_worku(r)
        ]
        n_tryb = sum(1 for r in w_worku if str(r.get("Triaż") or "").strip() == DP_TRYB)
        n_wymog = sum(
            1 for r in w_worku if str(r.get("Triaż") or "").strip() == DP_WYMOG
        )
        rosnie = worek.zapisz_puls_worka(len(w_worku))
        linie.append(
            f"\n📦 Worek DO_POTWIERDZENIA: {len(w_worku)} "
            f"(tryb {n_tryb}, wymóg {n_wymog}, stary worek {len(w_worku) - n_tryb - n_wymog})"
            + (
                "\n🚨 ALARM: rośnie trzeci dzień z rzędu — reguły triażu do przeglądu."
                if rosnie
                else ""
            )
        )
    except Exception as e:
        log(f"[puls worka] pominięty: {str(e)[:80]}")
    linie += koszty.linie_kosztu(usd, pln, kurs, kurs_data)
    tekst = "\n".join(linie)
    log("\n" + tekst)
    raport.zapisz_raport(tekst)
    if not dry_run and raport.czy_alarm(tekst):
        raport.powiadom("CV-MATCH ODSIEW — WYMAGA UWAGI\n\n" + tekst)
    # D-2026-08-31-03: alarm o ofertach AI idzie OSOBNĄ wiadomością, niezależnie od błędów biegu
    if not dry_run:
        try:
            raport.wyslij_alarm_ai()
        except Exception as e:  # noqa: BLE001 — alarm nie może wywrócić biegu
            log(f"[alarm-ai] powiadomienie padło: {type(e).__name__}: {e}")
    return b


def start(argv=None):
    """Bieg z powiadomieniem o awarii (D-2026-08-29: bieg, który padnie, ma się odezwać)."""
    argv = sys.argv[1:] if argv is None else argv
    try:
        return main(argv)
    except Exception as e:  # noqa: BLE001 — każdy błąd biegu ma trafić do powiadomienia
        slad = traceback.format_exc()[-1500:]
        if "--na-sucho" not in argv:
            try:
                raport.powiadom(
                    f"CV-MATCH ODSIEW — BIEG PADŁ\n\n{type(e).__name__}: {str(e)[:300]}\n\n{slad}"
                )
            except Exception:  # noqa: BLE001
                pass
        raise


if __name__ == "__main__":
    sys.exit(start())
