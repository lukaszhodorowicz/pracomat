"""Postęp pisania CV jednej oferty: lista kroków potoku ze stanem (gotowe, trwa, czeka, błąd), czasem i kosztem, z tabeli `kroki`."""

from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo

from automat import kontrole_pominiecia as kp
from automat import poprawa_cv, potok, potok_wznowienie
from automat import stan as st, stan_proby, straznik_krokow, straznik_przerwanie

NAZWY = {
    "wiersz": "Sprawdzam ofertę",
    "tryb": "Ustalam sposób aplikowania",
    "kanal": "Sprawdzam, gdzie się aplikuje",
    "zywotnosc": "Sprawdzam, czy ogłoszenie jest aktualne",
    "formularz": "Sprawdzam formularz",
    "oferta": "Czytam ogłoszenie",
    "ocena": "Oceniam dopasowanie",
    "research": "Poznaję firmę",
    "cv": "Piszę CV",
    "list": "Piszę list",
    "odpowiedzi": "Odpowiadam na pytania z formularza",
    "jak-aplikowac": "Opisuję, jak aplikować",
    "weryfikacja": "Sprawdzam fakty i język",
    "pdf": "Robię PDF",
    "wyjscie": "Składam teczkę",
}
W_TOKU = stan_proby.W_TOKU


def _ostatni_bieg(wpisy: list[dict]) -> list[dict]:
    """Wpisy ostatniego biegu tej oferty."""
    return [w for w in wpisy if w["bieg"] == wpisy[-1]["bieg"]] if wpisy else []


def _od_klikniecia(stan, tab: int, wiersz: int) -> tuple[datetime.datetime | None, str]:
    """Czas ostatniego startu nowego biegu (przejścia do WYBRANA innego niż wznowienie z DECYZJA albo „wznów: …”)."""
    r = stan.w_zamku(
        lambda db: db.execute(
            "SELECT czas, powod FROM decyzje WHERE tab=? AND wiersz=? AND akcja='przejscie' AND do_stanu=? "
            "AND (z_stanu<>? OR powod=?) AND NOT (z_stanu=? AND (powod LIKE 'wznów%' OR powod LIKE 'właściwy link: %')) "
            "ORDER BY id DESC LIMIT 1",
            (tab, wiersz, st.WYBRANA, st.DECYZJA, poprawa_cv.POWOD, st.ZATRZYMANA),
        ).fetchone()
    )
    if not r:
        r = stan.ostatnie_przejscie(tab, wiersz, st.WYBRANA)
    return (datetime.datetime.fromisoformat(r["czas"]), r["powod"]) if r else (None, "")


def w_toku(stan, a: dict | None) -> bool:
    return bool(a and (a["stan"] in W_TOKU or straznik_krokow.biezacy(stan, a["tab"], a["wiersz"])))


def stan_do_panelu(stan, a: dict | None) -> dict | None:
    if a and a["stan"] not in W_TOKU and w_toku(stan, a):
        return {**a, "stan": st.CV_W_TOKU, "powod": ""}
    return a


def _czas(iso: str) -> str:
    od = datetime.datetime.fromisoformat(iso)
    sekundy = max(0, int((datetime.datetime.now(od.tzinfo) - od).total_seconds()))
    h, reszta = divmod(sekundy, 3600)
    m, s = divmod(reszta, 60)
    czas = f"{h} godz. {m} min {s} s" if h else (f"{m} min {s} s" if m else f"{s} s")
    return f'trwa od {od.astimezone(ZoneInfo("Europe/Warsaw")):%H:%M} ({czas})'


def szczegoly(kr: dict, kon) -> str:
    if not kr.get("od_kiedy"):
        return ""
    od = kr["od_kiedy"]
    czesci = [_czas(od)]
    czesci.extend(f'{p["nazwa"]} · {_czas(p["od_kiedy"])}' for p in kr["podkroki"])
    if kr["rodzaj"] == "oferta_utknela" or straznik_krokow._za_dlugo(
        kr, straznik_krokow.prog(kon), datetime.datetime.now(datetime.timezone.utc)
    ):
        czesci.append("⚠ Krok trwa dłużej niż zwykle")
    return " · ".join(czesci)


def aktywny(stan, tab: int, wiersz: int) -> dict | None:
    r = straznik_krokow.biezacy(stan, tab, wiersz)
    return {**r, "nazwa": NAZWY.get(r["krok"], r["krok"])} if r else None


def _powod(w: dict) -> str:
    if w["wynik"] == "stop":
        return w["powod"]
    return straznik_krokow.opis_bledu(w["wynik"])


def kroki(stan, tab: int, wiersz: int) -> list[dict]:
    """Historia ostatniego biegu z bieżącym krokiem zapisanym przez potok."""
    nazwy = [n for n, _ in (*potok.KROKI_ZWIADU, *potok.KROKI_CV)]
    a = stan.aplikacja(tab, wiersz) or {}
    stan_teraz = a.get("stan", st.NOWA)
    w_toku = stan_teraz in W_TOKU
    aktualny = aktywny(stan, tab, wiersz)
    wszystkie = stan.kroki_oferty(tab, wiersz)
    bieg = aktualny.get("bieg") if aktualny else None
    od, powod = _od_klikniecia(stan, tab, wiersz)
    if bieg:
        wpisy = [w for w in wszystkie if w["bieg"] == bieg]
    else:
        if od:  # tylko kroki po ostatnim kliknięciu rozpoczynającym nowy bieg
            wszystkie = [w for w in wszystkie if datetime.datetime.fromisoformat(w["poczatek"]) >= od]
        if powod == poprawa_cv.POWOD and stan_teraz == st.WYBRANA:
            wszystkie = []
        wpisy = _ostatni_bieg(wszystkie)
    po_kroku = {w["krok"]: w for w in wpisy}
    if powod == poprawa_cv.POWOD:
        przed_cv = potok_wznowienie.KROKI_PRZED_CV
        trwa_zwiad = aktualny and aktualny["krok"] in przed_cv
        wykonano_zwiad = any(
            w["krok"] in przed_cv and datetime.datetime.fromisoformat(w["poczatek"]) >= od
            for w in wpisy
        )
        if not trwa_zwiad and not wykonano_zwiad:
            nazwy = [n for n in nazwy if n not in przed_cv]
    granica = stan_proby.granica(stan, tab, wiersz) if w_toku else None
    zmieniono = datetime.datetime.fromisoformat(a["zmieniono"]) if w_toku else None
    zatrzymanie = stan.ostatnie_przejscie(tab, wiersz, st.ZATRZYMANA) if w_toku and granica is None else None
    zatrzymano = datetime.datetime.fromisoformat(zatrzymanie["czas"]) if zatrzymanie else None

    def z_poprzedniej_proby(w):
        if granica is not None:
            return w["id"] <= granica
        if not zmieniono:
            return False
        koniec = datetime.datetime.fromisoformat(w["koniec"])
        return koniec < zmieniono or koniec == zmieniono == zatrzymano

    kanal = po_kroku.get("kanal")
    if w_toku and kanal and kanal["wynik"] == "stop" and z_poprzedniej_proby(kanal):
        start = stan.ostatnie_przejscie(tab, wiersz, st.WYBRANA)
        if start and start["z_stanu"] == st.ZATRZYMANA and start["powod"].startswith("właściwy link: "):
            # Potok powtarza kanał w tym samym biegu, zachowując wcześniejsze kroki.
            del po_kroku["kanal"]
    indeks_ostatniego = max((nazwy.index(n) for n in po_kroku if n in nazwy), default=-1)
    # krok zatrzymany na kontroli, którą właściciel pominął („Pisz mimo to”), jest zrobiony, gdy potok poszedł dalej
    pominiete = {kp.krok_kontroli(x) for x in stan.pominiete_kontrole(tab, wiersz)}
    przeszly = {
        n for n, w in po_kroku.items()
        if w["wynik"] == "stop" and w["powod"] != straznik_przerwanie.POWOD
        and n in pominiete and n in nazwy and (w_toku or nazwy.index(n) < indeks_ostatniego)
    }
    wynik = []
    for nazwa in nazwy:
        w = po_kroku.get(nazwa)
        if aktualny and aktualny["krok"] == nazwa:
            wynik.append({**aktualny, "stan": "trwa", "czas_s": None, "usd": None, "koniec": None})
            continue
        if not w:
            stan_kroku = "czeka"
        elif w["wynik"] == "ok" or nazwa in przeszly:
            stan_kroku = "gotowe"
        elif w["wynik"] in ("stop", "blad", "czas") and (
            aktualny or z_poprzedniej_proby(w)
        ):
            w, stan_kroku = None, "czeka"
        elif w["wynik"] == "decyzja":
            stan_kroku = "decyzja" if stan_teraz == st.DECYZJA and w is wpisy[-1] else "gotowe"
        else:
            stan_kroku = "blad"
        wynik.append({
            "krok": nazwa, "nazwa": NAZWY.get(nazwa, nazwa), "stan": stan_kroku,
            "czas_s": w["czas_s"] if w else None, "usd": w["usd"] if w else None,
            "koniec": w["koniec"] if w else None, "powod": _powod(w) if stan_kroku == "blad" else "",
        })
    return wynik
