"""Wątki startowe równoległego cyklu: czujka (zapis na bieżąco po każdym portalu i frazie) oraz pytania o tryb."""

from __future__ import annotations

import datetime
from pathlib import Path

from automat import harmonogram, limit_pobierania, logowanie_chatgpt, przelicz_pytania_trybu, pula_cyklu, slad, stan as st
from automat import slownik_portali, slownik_portali_cykl
from automat.cykl_kolejka import KoordynatorCyklu, blad_kroku
from automat.magazyn import BladMagazynu
from automat.polityka_oceny import wczytaj_dane_konta
from automat.polityka_stawki import normalizacja
from czujka import bieg_rownolegly, konfiguracja as cz_konf, powiadomienie, stan as cz_stan, uruchom as cz_uruchom, zapis as cz_zapis
from czujka.http import Http
from odsiew import ustawienia as ust
from odsiew.wycofane_progi import pomin_limity_tekstu


def brak_bazy_oferty(kon) -> bool:
    """Prawda, gdy magazyn SQLite nie ma jeszcze pliku bazy na dysku."""
    return kon.dane.get("magazyn") == "sqlite" and not Path(kon.dane["sqlite"]["plik"]).expanduser().is_file()


def teraz_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


class _HttpZPula:
    """Klient HTTP czujki dla LinkedIna ze wspólną pulą cyklu (`pula_linkedin`): listy i opisy dzielą ją z dociąganiem w odsiewie."""

    def __init__(self, baza, pula):
        self._baza = baza
        self.pula_linkedin = pula

    def __getattr__(self, nazwa):
        return getattr(self._baza, nazwa)


def watek_czujka(cykl, magazyn, koord: KoordynatorCyklu, ust_b, wyniki_krokow: dict) -> None:
    """Pobiera oferty ze wszystkich portali, zapisując i powiadamiając odsiew po każdym portalu i frazie LinkedIna."""
    koord.rozpocznij_krok("czujka")
    t0 = koord.zegar()
    status, kod, uwagi = "ok", 0, ""
    cykl.slownik_portali = ""
    try:
        znane = set(magazyn.znane_klucze()) if magazyn is not None and not brak_bazy_oferty(cykl.kon) else set()
        znane_chr = cz_zapis.ZnaneKlucze(znane)

        def na_porcje(_tab, _portal, ile):
            koord.powiadom_nowe("czujka", pobrane=ile, liczba=ile)

        if ust_b.czujka_fn is not None:
            sesja = None if cykl.a.na_sucho else cz_zapis.SesjaZapisu(magazyn, znane_chr, {}, None, po_zapisie_porcji=na_porcje)
            wyniki_p, kod = ust_b.czujka_fn(sesja, cykl.kon, cykl.a, koord.zegar)
            cykl.nowych_czujka = sum(len(w.nowe) for w in wyniki_p)
            if not cykl.a.na_sucho and wyniki_p:
                with koord.zamek_dziennika:
                    cykl.baza.portale(teraz_iso(), cz_uruchom.liczby_portali(wyniki_p))
                cykl.slownik_portali = slownik_portali_cykl.po_biegu_czujki(
                    slownik_portali.plik_slownika(cykl.kon.dane), wyniki_p, magazyn_sqlite=slownik_portali.magazyn_w_pliku(cykl.kon.dane)
                )
        else:
            wyniki_p, kod, nowych = _uruchom_prawdziwa_czujke(cykl, magazyn, znane_chr, na_porcje, koord)
            cykl.nowych_czujka = nowych
        status = cykl.wynik_kodu("czujka", kod)[0]
        if cykl.a.na_sucho and status == "ok":
            status = "na_sucho"
        podsumowania = [w.podsumowanie for w in wyniki_p if getattr(w, "podsumowanie", "")]
        podsumowania += [s for s in (getattr(cykl, "slownik_portali", ""),) if s]
        uwagi = f"nowych ofert: {cykl.nowych_czujka}" + (f"; {'; '.join(podsumowania)}" if podsumowania else "")
        if not cykl.a.na_sucho and not cykl.a.portal and status in ("ok", "ostrzezenie"):
            with koord.zamek_dziennika:
                cykl.baza.ostatni_start(cykl.id)
    except (Exception, SystemExit) as e:  # noqa: BLE001 — awaria czujki nie może zawiesić pozostałych kroków
        kod, uwagi = blad_kroku(e)
        status = "blad"
    finally:
        czas_pracy = max(0.0, koord.zegar() - t0)
        koord.zapisz_wynik_kroku(cykl, wyniki_krokow, "czujka", status, kod, uwagi, czas_pracy, 0.0)


def _uruchom_prawdziwa_czujke(cykl, magazyn, znane_chr, na_porcje, koord: KoordynatorCyklu):
    ust_cz = cz_konf.wczytaj(cykl.czujka_toml)
    dane_konta = wczytaj_dane_konta(obok_czujki=cykl.czujka_toml)
    pomin_limity_tekstu(dane_konta)
    if "linkedin" in ust_cz.portale:
        ust_cz.portale["linkedin"]["normalizacja_stawki"] = normalizacja(dane_konta)
        koord.zamek_linkedin.ustaw_z(ust_cz.portale["linkedin"])
    for p in cykl.a.portal:
        if p not in ust_cz.portale:
            raise cz_konf.BladKonfiguracji(f"portal {p!r} jest wyłączony albo nieznany")
    if cykl.a.portal:
        ust_cz.portale = {n: u for n, u in ust_cz.portale.items() if n in cykl.a.portal}
    limit_li, limit_cal = limit_pobierania.limity_harmonogramu(cykl.kon.dane.get("harmonogram"), harmonogram.teraz())
    teraz = datetime.datetime.now(datetime.timezone.utc)
    http = Http(odstep_s=ust_cz.odstep_s)
    stan_cz = cz_stan.wczytaj(ust_cz.plik_stanu)
    sesja = None if cykl.a.na_sucho else cz_zapis.SesjaZapisu(
        magazyn, znane_chr, stan_cz, ust_cz.plik_stanu, po_zapisie_porcji=na_porcje
    )

    def fabryka_http(rola: str):
        klient = http.kopia()
        return _HttpZPula(klient, koord.zamek_linkedin) if rola == "linkedin" else klient

    with slad.bieg("czujka", plik=cykl.a.config):
        wyniki = bieg_rownolegly.zbierz_portale(
            ust_cz, znane_chr, stan_cz, teraz, http,
            portale=cz_uruchom.PORTALE,
            kolejnosc_zrodel=ust_cz.kolejnosc_zrodel,
            klucze_duplikatu=ust_cz.klucze_duplikatu,
            limit_linkedin_s=limit_li,
            limit_calosci_s=limit_cal,
            sesja=sesja,
            fabryka_http=fabryka_http,
        )
    if cykl.a.na_sucho:
        cz_zapis.wybierz_nowe(wyniki, set(znane_chr))
    cz_uruchom.wypisz(wyniki, http)
    if not cykl.a.na_sucho:
        cz_stan.zapisz(ust_cz.plik_stanu, stan_cz)
        with koord.zamek_dziennika:
            cykl.baza.portale(teraz_iso(), cz_uruchom.liczby_portali(wyniki))
        powiadomienie.wyslij(
            ust_cz.powiadomienie,
            powiadomienie.raport_biegu(wyniki, False, int(ust_cz.powiadomienie["max_ofert"])),
        )
        for w in wyniki:
            for t in w.alarmy:
                powiadomienie.wyslij(ust_cz.powiadomienie, t)
        cykl.slownik_portali = slownik_portali_cykl.po_biegu_czujki(
            slownik_portali.plik_slownika(cykl.kon.dane), wyniki, http=http.kopia(),
            posrednicy={n: u.get("posrednik", "") for n, u in ust_cz.portale.items()}, ustawienia=ust_cz.portale,
            magazyn_sqlite=slownik_portali.magazyn_w_pliku(cykl.kon.dane),
        )
    kod = cz_uruchom.kod_wyjscia(wyniki)
    return wyniki, kod, sum(len(w.nowe) for w in wyniki)


def watek_pytania_trybu(cykl, magazyn, koord: KoordynatorCyklu, ust_b, wyniki_krokow: dict, przywrocone_zbior: set) -> None:
    """Przelicza otwarte pytania o tryb pracy i przekazuje przywrócone oferty do odsiewu/wymogów."""
    koord.rozpocznij_krok("pytania_trybu")
    t0 = koord.zegar()
    status, kod, uwagi = "ok", 0, ""
    try:
        if cykl.a.na_sucho:
            status, kod, uwagi = "na_sucho", 0, "próba na sucho"
        elif ust_b.pytania_trybu_fn is not None:
            liczby = ust_b.pytania_trybu_fn(cykl.kon, magazyn)
            uwagi = przelicz_pytania_trybu.podsumowanie(liczby)
            if liczby.get("zamkniete"):
                przywrocone_zbior.update(pula_cyklu._przywrocone_przez_tryb(cykl.kon))
                koord.powiadom_nowe("pytania_trybu", liczba=int(liczby["zamkniete"]))
        else:
            sc = cykl.kon["sciezki"]
            stan_db = Path(sc["stan_db"]).expanduser()
            wyniki_kat = Path(sc["wyniki"]).expanduser()
            if not stan_db.is_file() or brak_bazy_oferty(cykl.kon):
                liczby = {"przed": 0, "zamkniete": 0, "zostaje": 0}
            else:
                from odsiew.tryb_agent import AgentTrybu
                stan = st.Stan(stan_db, cykl.kon.poziom)
                try:
                    agent = AgentTrybu(cykl.tmp / "budzet-trybu")
                    dostawca = ust.brama_modelu.USTAWIENIA["dostawca"]
                    sprawdz = (lambda _, w: w) if logowanie_chatgpt.wylogowany(dostawca) else agent
                    def po_zamknieciu(tab, row_id):
                        a = stan.aplikacja(tab, row_id)
                        if a and a["stan"] == st.NOWA:
                            przywrocone_zbior.add((tab, row_id))
                        koord.powiadom_nowe("pytania_trybu", liczba=1)

                    with slad.bieg("pytania o tryb", ustawienia=cykl.kon.dane.get("langfuse")):
                        liczby = przelicz_pytania_trybu.przelicz(
                            magazyn, stan, wyniki_kat, ust.KANDYDAT, sprawdz,
                            pula=koord.pula_modelu, po_zamknieciu=po_zamknieciu,
                        )
                    przywrocone_zbior.update(pula_cyklu._przywrocone_przez_tryb(cykl.kon))
                finally:
                    stan.zamknij()
            uwagi = przelicz_pytania_trybu.podsumowanie(liczby)
    except (Exception, SystemExit) as e:  # noqa: BLE001
        kod, uwagi = blad_kroku(e)
        status = "blad"
    finally:
        czas_pracy = max(0.0, koord.zegar() - t0)
        koord.zapisz_wynik_kroku(cykl, wyniki_krokow, "pytania_trybu", status, kod, uwagi, czas_pracy, 0.0)
