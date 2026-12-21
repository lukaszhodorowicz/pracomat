"""Wznowienie potoku od wstrzymanego kroku w tej samej teczce bez archiwizacji i ponawiania ukończonych kroków."""

from __future__ import annotations

import json
import re
from pathlib import Path

from automat.zapisy_wlasciciela import zrodlo_wlasciciela
from automat.potok_kolejnosc import wybrane_po_kolei
from automat.rozstrzygniecia_podobne import RODZAJ as PODOBNE_WPISY
from automat import agent_tokeny, baza_pytania_lista, limit_konta, migracja_kanalu, migracja_logowania, migracja_research, poprawa_cv, stan as st
from automat import rozstrzygniecia as roz
from automat import rozstrzygniecia_baza as rb
from automat import rozstrzygniecia_historia as rh
from automat import teczka
from automat.weryfikacja_styl import DODATKOWA, PDF_PO_STYLU, UWAGI

KLUCZE_BIEGU = (poprawa_cv.KLUCZ, "kanal_url", "system_kanalu", "lokalizacje_strony", "list_pominiety", "pliki_wysylki", "zwiad", "spor_stylu", "niewskazane_sprzecznosci", "brak_linku_wysylki", UWAGI, DODATKOWA, PDF_PO_STYLU)
NASTEPNY_KROK = {
    ("tryb", "zdalna"): "kanal",
    ("tryb", "hybryda"): "kanal",
    ("kanal", "ta_sama_oferta"): "zywotnosc",
    ("zywotnosc", "aktualne"): "formularz",
}
_RX_TECH = re.compile(
    r"^(?:krok\s+[a-z0-9_-]+\s*:|przekroczony czas|pdf(?:\s+listu)?:|bieg przerwany|"
    r"ocena:\s*skrypt oceny nie dał wyniku|research:\s*(?:agent nie zapisał|odpowiedź bez pola|nieczytelne pole)|"
    r"[a-z0-9_-]+:\s*model nie zwrócił pól|filtr\s+\S+:\s*odpowiedź bez werdyktu|"
    r"sprzeczność w bazie:\s*nie udało się wskazać|"
    r"nie udało się zastosować rozstrzygnięcia:[^\n]*starej bazie)",
    re.IGNORECASE,
)


def ostatni_krok_potoku(kroki: list[dict] | None) -> dict:
    """Ostatni krok przygotowania dokumentów z pominięciem działań poza potokiem."""
    return next((k for k in reversed(kroki or ()) if k.get("krok") in KROKI_KOLEJNOSC), {})


def czy_blad_techniczny(powod: str, kroki: list[dict] | None = None, kat: Path | None = None) -> bool:
    """Czy zatrzymanie to błąd techniczny (model, PDF, limit czasu, brak werdyktu), który można wznowić od tego kroku."""
    if kat:
        znak = teczka.czytaj_znacznik(kat)
        if znak.get("wstrzymany_krok") and not roz.otwarte(kat, wstrzymuje=True):
            return True
    if ostatni_krok_potoku(kroki).get("wynik") in ("blad", "czas"):
        return True
    p = " ".join(str(powod or "").split())
    return bool(p and _RX_TECH.match(p))


def punkt_wznowienia(wyniki: Path, tab: int, wiersz: int) -> tuple[Path, dict] | None:
    """(teczka, znacznik `_automat.json`), gdy oferta ma wstrzymany krok i wszystkie rozstrzygnięcia są zamknięte."""
    kat = teczka.znajdz(wyniki, tab, wiersz)
    if kat is None:
        return None
    znak = teczka.czytaj_znacznik(kat)
    if not znak.get("wstrzymany_krok"):
        return None
    dane = znak.get("dane_biegu") or {}
    poprawa_od_cv = znak["wstrzymany_krok"] == "cv" and (
        dane.get(poprawa_cv.KLUCZ) or "dokumenty_przed_poprawa_cv" in dane
    )
    if not poprawa_od_cv and roz.otwarte(kat, wstrzymuje=True):
        return None
    rh.odtworz(kat)
    return kat, znak


def punkt_wznowienia_z_linkiem(wyniki: Path, stan, tab: int, wiersz: int, *, przygotowanie: bool = False) -> tuple[Path, dict] | None:
    """Odtwarza punkt zatrzymania na kanale, także przed zapisaniem odpowiedzi podczas przygotowania."""
    kat = teczka.znajdz(wyniki, tab, wiersz)
    if kat is None or (not przygotowanie and roz.otwarte(kat, wstrzymuje=True)):
        return None
    kroki = stan.kroki_oferty(tab, wiersz)
    if not kroki or (kroki[-1]["krok"], kroki[-1]["wynik"]) != ("kanal", "stop"):
        return None
    bieg = kroki[-1]["bieg"]
    # Po zaakceptowanej decyzji o trybie potok rusza prosto od kanału.
    ukonczone = {
        w["krok"] for w in kroki
        if w["bieg"] == bieg and (w["wynik"] == "ok" or (w["krok"], w["wynik"]) == ("tryb", "decyzja"))
    }
    if not {"wiersz", "tryb"} <= ukonczone or not (kat / "_surowe" / "wiersz-baserow.json").is_file():
        return None
    znak = teczka.czytaj_znacznik(kat)
    return kat, {**znak, "bieg": bieg, "kroki_ok": ["wiersz", "tryb"], "wstrzymany_krok": "kanal"}


def kroki_do_wykonania(kroki_zwiadu: tuple, kroki_cv: tuple, wstrzymany_krok: str) -> tuple[list, list]:
    """Zwraca (pozostałe kroki zwiadu, pozostałe kroki CV) począwszy od `wstrzymany_krok`."""
    nazwy_zw = [n for n, _ in kroki_zwiadu]
    if wstrzymany_krok in nazwy_zw:
        idx = nazwy_zw.index(wstrzymany_krok)
        return list(kroki_zwiadu[idx:]), list(kroki_cv)
    nazwy_cv = [n for n, _ in kroki_cv]
    if wstrzymany_krok in nazwy_cv:
        idx = nazwy_cv.index(wstrzymany_krok)
        return [], list(kroki_cv[idx:])
    return list(kroki_zwiadu), list(kroki_cv)


def _czytaj_json(sciezka: Path) -> dict:
    if not sciezka.is_file():
        return {}
    try:
        d = json.loads(sciezka.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def odtworz_kontekst(k, kat: Path, znak: dict) -> None:
    """Wypełnia `k.oferta`, `k.dane` i `k.pytania` z plików teczki oraz `_automat.json` dla kroków po wznowieniu."""
    wiersz = _czytaj_json(kat / "_surowe" / "wiersz-baserow.json")
    if wiersz:
        k.oferta.update({kl: v for kl, v in wiersz.items() if kl not in ("tab", "id") or not k.oferta.get(kl)})
    opis_plik = kat / "_surowe" / "opis-oferty.txt"
    if opis_plik.is_file():
        k.dane["opis"] = opis_plik.read_text(encoding="utf-8")
    elif k.oferta.get("opis"):
        k.dane["opis"] = str(k.oferta["opis"])
    form = _czytaj_json(kat / "formularz.json")
    k.dane["formularz"] = form
    dane_biegu = znak.get("dane_biegu") if isinstance(znak.get("dane_biegu"), dict) else {}
    if "dokumenty_przed_poprawa_cv" in dane_biegu:
        k.dane[poprawa_cv.KLUCZ] = True
    for kl in KLUCZE_BIEGU:
        if kl in dane_biegu and dane_biegu[kl] is not None:
            k.dane[kl] = dane_biegu[kl]
    if not k.dane.get("kanal_url"):
        kanal = _czytaj_json(kat / "_surowe" / "kanal.json")
        k.dane["kanal_url"] = (
            kanal.get("url")
            or form.get("adres")
            or k.oferta.get("kanal_url")
            or k.oferta.get("url")
            or ""
        )
    if isinstance(znak.get("pytania_lista"), list):
        k.pytania.lista = list(znak["pytania_lista"])


def zastosuj_przed_wznowieniem(k, kat: Path, znak: dict, kroki_ok: list[str]) -> tuple[str, str]:
    """Stosuje rozstrzygnięcia wstrzymanego kroku (poza weryfikacją); zwraca (krok_startu, powod_odrzutu)."""
    wstrzymany = str(znak.get("wstrzymany_krok") or "")
    if not wstrzymany or wstrzymany == "weryfikacja":
        return wstrzymany, ""
    do_zast = roz.rozstrzygniete(kat, wstrzymany, do_zastosowania=True)
    if not do_zast:
        return wstrzymany, ""
    for r in do_zast:
        dz = r.get("odpowiedz")
        if dz in roz.DZIALANIA_ODRZUTU:
            powod = roz.DZIALANIA_ODRZUTU[dz] or str(r.get("wlasne_brzmienie") or "inny powód")
            roz.oznacz_zastosowane(kat, [x["id"] for x in do_zast])
            return wstrzymany, powod
    if wstrzymany in ("tryb", "kanal", "zywotnosc"):
        r = do_zast[-1]
        dz = r.get("odpowiedz")
        if dz == "wlasny_link" and r.get("wlasne_brzmienie"):
            k.dane["wlasny_kanal_url"] = r["wlasne_brzmienie"]
            roz.oznacz_zastosowane(kat, [x["id"] for x in do_zast])
            return "kanal", ""
        if (wstrzymany, dz) == ("kanal", "ta_sama_oferta") and r.get("wybrany_kanal_url"):
            k.dane["wlasny_kanal_url"] = r["wybrany_kanal_url"]
            roz.oznacz_zastosowane(kat, [x["id"] for x in do_zast])
            return "kanal", ""
        if (wstrzymany, dz) in NASTEPNY_KROK:
            roz.oznacz_zastosowane(kat, [x["id"] for x in do_zast])
            if (wstrzymany, dz) == ("kanal", "ta_sama_oferta"):
                from automat import kroki_kanal as kk

                kk.sprawdz_kraj(k)
            if wstrzymany not in kroki_ok:
                kroki_ok.append(wstrzymany)
            return NASTEPNY_KROK[(wstrzymany, dz)], ""
    sprzecznosci = [r for r in do_zast if r.get("rodzaj") in ("sprzecznosc_bazy", PODOBNE_WPISY)]
    if sprzecznosci:
        _, bledy = rb.zastosuj_sprzecznosci_bazy(k, sprzecznosci)
        if bledy:
            from automat.kroki_bramki import Zatrzymanie

            raise Zatrzymanie("nie udało się zastosować rozstrzygnięcia", "; ".join(bledy))
    return wstrzymany, ""


def zapisz_wstrzymanie(kat: Path, kroki_ok: list[str], wstrzymany_krok: str, k) -> None:
    """Zapisuje w `_automat.json` kroki ukończone przed pytaniem albo błędem oraz stan `k.dane` i `k.pytania`."""
    dane_biegu = {kl: k.dane[kl] for kl in KLUCZE_BIEGU if kl in k.dane}
    teczka.zapisz_stan_biegu(kat, kroki_ok, wstrzymany_krok, dane_biegu, list(k.pytania.lista))


def wyczysc_wstrzymanie(kat: Path, kroki_ok: list[str], k=None) -> None:
    """Zamyka punkt wznowienia w `_automat.json` po dokończeniu biegu (zachowując `dane_biegu`)."""
    dane_biegu = {kl: k.dane[kl] for kl in KLUCZE_BIEGU if kl in k.dane and kl != poprawa_cv.KLUCZ} if k is not None else None
    teczka.zapisz_stan_biegu(kat, kroki_ok, wstrzymany_krok="", dane_biegu=dane_biegu)


KROKI_KOLEJNOSC = (
    "wiersz", "tryb", "kanal", "zywotnosc", "formularz", "oferta", "ocena",
    "research", "cv", "list", "odpowiedzi", "jak-aplikowac", "weryfikacja", "pdf", "wyjscie",
)
KROKI_PRZED_CV = KROKI_KOLEJNOSC[: KROKI_KOLEJNOSC.index("cv")]


def ustaw_wznowienie_od_kroku(
    kat: Path, krok: str = "cv", *, dane_biegu: dict | None = None,
) -> None:
    """Ustawia punkt wznowienia w istniejącej teczce (np. `cv` po odpowiedzi „Tak” albo `weryfikacja` przy starych zatrzymaniach)."""
    znak = teczka.czytaj_znacznik(kat)
    if krok in KROKI_KOLEJNOSC:
        kroki_ok = list(KROKI_KOLEJNOSC[: KROKI_KOLEJNOSC.index(krok)])
    else:
        kroki_ok = list(znak.get("kroki_ok") or [])
    from automat.weryfikacja_historia import przygotuj_do_ponownego_pisania

    przygotuj_do_ponownego_pisania(kat, krok)
    teczka.zapisz_stan_biegu(kat, kroki_ok, wstrzymany_krok=krok, dane_biegu=dane_biegu)


def ustaw_wznowienie_po_kontroli(kat: Path, krok_kontroli: str, krok_dalej: str, kroki: list[dict]) -> bool:
    """Ustawia punkt wznowienia po kontroli, także gdy starsza teczka ma historię biegu tylko w bazie."""
    if krok_kontroli not in KROKI_PRZED_CV or not krok_dalej:
        return False
    znak = teczka.czytaj_znacznik(kat)
    kroki_ok = list(znak.get("kroki_ok") or [])
    wymagane = KROKI_PRZED_CV[: KROKI_PRZED_CV.index(krok_kontroli)]
    if not set(wymagane) <= set(kroki_ok) and kroki:
        bieg = znak.get("bieg")
        ostatni = kroki[-1]
        if bieg and ostatni["bieg"] == bieg and ostatni["krok"] == krok_kontroli and ostatni["wynik"] == "stop":
            wyniki = {k["krok"]: k["wynik"] for k in kroki if k["bieg"] == bieg}
            kroki_ok = [krok for krok in wymagane if wyniki.get(krok) == "ok"]
    if not set(wymagane) <= set(kroki_ok):
        return False
    pytania = None if isinstance(znak.get("pytania_lista"), list) else baza_pytania_lista.czytaj_pytania(kat)
    teczka.zapisz_stan_biegu(kat, [*kroki_ok, krok_kontroli], wstrzymany_krok=krok_dalej, pytania_lista=pytania)
    return True


def punkt_wznowienia_po_migracji(wyniki: Path, stan: st.Stan, tab: int, wiersz: int) -> tuple[Path, dict] | None:
    """Przywrócona oferta może przejść od researchu do CV w zapisanej teczce."""
    kat = teczka.znajdz(wyniki, tab, wiersz)
    if kat is None or roz.otwarte(kat, wstrzymuje=True):
        return None
    if ustaw_wznowienie_po_kontroli(kat, "research", "cv", stan.kroki_oferty(tab, wiersz)):
        return punkt_wznowienia(wyniki, tab, wiersz)
    return None


def punkt_wznowienia_po_migracji_kanalu(wyniki: Path, stan: st.Stan, tab: int, wiersz: int) -> tuple[Path, dict] | None:
    """Przywrócona oferta po zatrzymaniu na kanale może ruszyć prosto od kroku `kanal` w tej samej teczce."""
    return punkt_wznowienia_z_linkiem(wyniki, stan, tab, wiersz)


def oczekuje_na_wznowienie(a):
    return a["stan"] == st.CV_W_TOKU and a["powod"] in (
        migracja_research.POWOD, migracja_logowania.POWOD, migracja_kanalu.POWOD, limit_konta.POWOD,
    )


def kolejka_potoku(stan: st.Stan, tylko: tuple | None, tylko_zrodla=None):
    """Przywrócone oferty, potem WYBRANA: najpierw decyzje właściciela (najstarsza pierwsza), dalej od najwyższego procentu."""
    if isinstance(tylko_zrodla, str):
        tylko_zrodla = zrodlo_wlasciciela(tylko_zrodla)
    filtr_poziom1 = (
        tylko_zrodla is True
        or tylko_zrodla == agent_tokeny.ZRODLO_WLASCICIELA
        or tylko_zrodla is agent_tokeny.czy_decyzja_wlasciciela
    )
    agenty = agent_tokeny.nazwy_agentow(stan) if filtr_poziom1 else frozenset()
    przywrocone = [a for a in stan.aplikacje(st.CV_W_TOKU) if oczekuje_na_wznowienie(a)]
    for a in [*reversed(przywrocone), *wybrane_po_kolei(stan)]:
        tab, wiersz = a["tab"], a["wiersz"]
        if tylko and (tab, wiersz) != tylko:
            continue
        if tylko_zrodla:
            start = stan.ostatnie_przejscie(tab, wiersz, st.WYBRANA)
            zrodlo = start["zrodlo"] if start is not None else a["zrodlo"]
            if filtr_poziom1:
                if not agent_tokeny.czy_decyzja_wlasciciela(zrodlo, agenty=agenty):
                    continue
            elif callable(tylko_zrodla):
                if not tylko_zrodla(zrodlo, stan):
                    continue
            elif not str(zrodlo or "").startswith(str(tylko_zrodla)):
                continue
        yield tab, wiersz
