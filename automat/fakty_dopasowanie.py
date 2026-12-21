"""Dopasowanie treści faktów w obu bazach: wykrywanie kopii odrzuconego wpisu i łączenie par o tym samym fakcie."""

from __future__ import annotations

from pathlib import Path

from automat import baza_czytaj as bc
from automat.fakty_cechy import (  # noqa: F401
    bez_ogonkow,
    czasowniki_z_tekstu,
    czy_brak_wpisu,
    liczby_z_tekstu,
    nazwa_projektu,
    normalizuj_tekst_faktu,
    okresy_z_tekstu,
    przedmiot_zakazu,
    rdzenie_z_tekstu,
    rozdziel_twierdzenie_i_zakaz,
    rozne_miary,
    rozne_poczatki_okresu,
    rozne_projekty,
    tryb_pracy,
    wspolny_podciag,
    zaprzeczenie_twierdzenia,
)
from automat.fakty_wynik import rozny_status_wyniku


def porzadkuj_okresy(a: dict, b: dict) -> bool:
    normy = [normalizuj_tekst_faktu(w["tresc"]) for w in (a, b)]
    return all(okresy_z_tekstu(n) for n in normy) and len(
        rdzenie_z_tekstu(normy[0], bez_czasu=True) & rdzenie_z_tekstu(normy[1], bez_czasu=True)
    ) >= 2


def uporzadkuj_strony(a: dict, b: dict) -> tuple[dict, dict]:
    """Ustala strony pary na podstawie treści, niezależnie od kolejności cytatów."""
    ma_oznaczenie = any(
        w.get("znacznik") == bc.ZAKAZ or w["tresc"].lstrip().startswith(bc.ZAKAZ)
        for w in (a, b)
    )

    def klucz(wpis: dict, druga_strona: dict) -> tuple:
        tresc = wpis["tresc"]
        norma = normalizuj_tekst_faktu(tresc)
        twierdzenie, zakaz, czy_zakaz = rozdziel_twierdzenie_i_zakaz(tresc, wpis.get("znacznik", ""))
        tekst = zakaz if czy_zakaz else twierdzenie
        okresy = sorted((jednostka, int(n)) for n, jednostka in okresy_z_tekstu(tekst))
        liczby = sorted(float(n) for n in liczby_z_tekstu(tekst))
        # Zachowujemy dotychczasową kolejność przy jawnie oznaczonym zakazie.
        kolejnosc_zakazu = (bool(okresy) and not czy_zakaz) if ma_oznaczenie else (czy_zakaz != bool(okresy))
        # Wspólny temat i szyk zdania nie decydują o kolejności wersji.
        druga_norma = normalizuj_tekst_faktu(druga_strona["tresc"])
        rdzenie_drugiej = rdzenie_z_tekstu(druga_norma)
        czasowniki = [] if ma_oznaczenie else sorted(czasowniki_z_tekstu(norma) - czasowniki_z_tekstu(druga_norma))
        roznice = [] if ma_oznaczenie else sorted(rdzenie_z_tekstu(norma) - rdzenie_drugiej)
        tryb = tryb_pracy(tekst)
        przeciwne_tryby = tryb * tryb_pracy(druga_norma) < 0
        return (
            not czy_brak_wpisu(tresc), okresy, kolejnosc_zakazu, liczby,
            zaprzeczenie_twierdzenia(twierdzenie), tryb if przeciwne_tryby else 0,
            czasowniki, roznice, norma, wpis["plik"],
        )

    return (a, b) if klucz(a, b) <= klucz(b, a) else (b, a)


def czy_kopia_odrzuconego(
    kandydat_tresc: str,
    odrzucony_tresc: str,
    wybrany_tresc: str = "",
    *,
    kandydat_znacznik: str = "",
    odrzucony_znacznik: str = "",
    wybrany_znacznik: str = "",
) -> bool:
    """Czy `kandydat_tresc` powtarza odrzucony fakt (ta sama liczba, okres, projekt/temat) i nie jest wersją wybraną."""
    if not (kandydat_tresc and odrzucony_tresc) or czy_brak_wpisu(odrzucony_tresc):
        return False
    if rozne_projekty(kandydat_tresc, odrzucony_tresc):
        return False
    k_tw, k_zak, k_cz = rozdziel_twierdzenie_i_zakaz(kandydat_tresc, kandydat_znacznik)
    o_tw, _, o_cz = rozdziel_twierdzenie_i_zakaz(odrzucony_tresc, odrzucony_znacznik)
    w_tw, _, w_cz = rozdziel_twierdzenie_i_zakaz(wybrany_tresc, wybrany_znacznik) if wybrany_tresc else ("", "", False)
    k_caly, o_caly = normalizuj_tekst_faktu(kandydat_tresc), normalizuj_tekst_faktu(odrzucony_tresc)
    w_caly = normalizuj_tekst_faktu(wybrany_tresc) if wybrany_tresc else ""
    if not (k_caly and o_caly) or (w_caly and wspolny_podciag(k_caly, w_caly, prog=24)):
        return False

    o_por, w_por = (o_caly if o_cz else o_tw), (w_caly if w_cz else w_tw)
    o_okr, w_okr = okresy_z_tekstu(o_por), okresy_z_tekstu(w_por)
    o_licz, w_licz = liczby_z_tekstu(o_por), liczby_z_tekstu(w_por)
    rozn_okr_wyb, rozn_okr_odr = w_okr - o_okr, o_okr - w_okr
    rozn_licz_wyb, rozn_licz_odr = w_licz - o_licz, o_licz - w_licz
    o_temat = rdzenie_z_tekstu(o_por, bez_czasu=True)
    ow_temat = o_temat | rdzenie_z_tekstu(w_por, bez_czasu=True)

    # Zakaz w bazie (⛔) wprost zabraniający wybranej wersji (np. „⛔ nie pisać w dwa tygodnie” po wyborze „dwa tygodnie”).
    if k_cz and not o_cz and not w_cz and wybrany_tresc:
        zabronione = przedmiot_zakazu(k_zak)
        k_okr_z, k_licz_z = okresy_z_tekstu(zabronione), liczby_z_tekstu(zabronione)
        zabrania_wybr = bool(
            (rozn_okr_wyb and (k_okr_z & rozn_okr_wyb) and not (k_okr_z & rozn_okr_odr))
            or (rozn_licz_wyb and (k_licz_z & rozn_licz_wyb) and not (k_licz_z & rozn_licz_odr))
        )
        return zabrania_wybr and len(rdzenie_z_tekstu(k_zak, bez_czasu=True) & ow_temat) >= 2

    if o_cz != k_cz or zaprzeczenie_twierdzenia(k_tw) != zaprzeczenie_twierdzenia(o_tw):
        return False
    k_por = k_caly if o_cz else k_tw
    if (not k_por or rozne_miary(k_por, o_por) or rozne_poczatki_okresu(k_por, o_por)
            or rozny_status_wyniku(k_por, o_por)):
        return False
    k_okr, k_licz = okresy_z_tekstu(k_por), liczby_z_tekstu(k_por)
    if (rozn_okr_wyb and (k_okr & rozn_okr_wyb) and not (k_okr & rozn_okr_odr)) or (
        rozn_licz_wyb and (k_licz & rozn_licz_wyb) and not (k_licz & rozn_licz_odr)
    ):
        return False
    wsp_licz, wsp_okr = k_licz & o_licz, k_okr & o_okr
    if (o_okr and k_okr != o_okr) or (o_licz and not (wsp_licz and (k_licz <= o_licz or o_licz <= k_licz))):
        return False
    k_temat = rdzenie_z_tekstu(k_por, bez_czasu=True)
    wsp_temat = k_temat & o_temat
    if (rozn_okr_odr and not (k_okr & rozn_okr_odr)) or (rozn_licz_odr and not (k_licz & rozn_licz_odr)):
        return False
    if wspolny_podciag(k_por, o_por, prog=18):
        return True
    if wsp_licz and wsp_okr and len(wsp_temat) >= 2:
        return True
    stos = len(wsp_temat) / max(1, min(len(k_temat), len(o_temat)))
    if (wsp_licz or wsp_okr) and ((len(wsp_temat) >= 2 and stos >= 0.45) or (len(wsp_temat) >= 3 and stos >= 0.35)):
        return True
    return not o_okr and not o_licz and len(wsp_temat) >= 3 and stos >= 0.65


def ten_sam_wpis(w1: dict, w2: dict) -> bool:
    s1, s2 = str((w1 or {}).get("skrot") or "").strip(), str((w2 or {}).get("skrot") or "").strip()
    a, b = (w1 or {}).get("tresc", ""), (w2 or {}).get("tresc", "")
    if rozne_projekty(a, b):
        return False
    tw1, _, zak1 = rozdziel_twierdzenie_i_zakaz(a, (w1 or {}).get("znacznik", ""))
    tw2, _, zak2 = rozdziel_twierdzenie_i_zakaz(b, (w2 or {}).get("znacznik", ""))
    if zak1 != zak2 or zaprzeczenie_twierdzenia(tw1) != zaprzeczenie_twierdzenia(tw2):
        return False
    if s1 and s1 == s2:
        return not sprzeczne_cechy(a, b)
    t1, t2 = normalizuj_tekst_faktu(a), normalizuj_tekst_faktu(b)
    return bool(
        t1 and t2 and not czy_brak_wpisu(t1) and not czy_brak_wpisu(t2)
        and not rozne_miary(t1, t2)
        and not rozne_poczatki_okresu(t1, t2)
        and not rozny_status_wyniku(t1, t2)
        and okresy_z_tekstu(t1) == okresy_z_tekstu(t2)
        and liczby_z_tekstu(t1) == liczby_z_tekstu(t2)
        and wspolny_podciag(t1, t2, prog=24)
    )


def strona_pasuje(kan: dict, cel: dict, druga_cel: dict) -> bool:
    t_kan, t_cel = str((kan or {}).get("tresc") or ""), str((cel or {}).get("tresc") or "")
    if czy_brak_wpisu(t_kan) and czy_brak_wpisu(t_cel):
        return True
    if czy_brak_wpisu(t_kan) or czy_brak_wpisu(t_cel):
        return False
    return ten_sam_wpis(kan, cel) or czy_kopia_odrzuconego(
        t_kan, t_cel, str((druga_cel or {}).get("tresc") or ""),
        kandydat_znacznik=str((kan or {}).get("znacznik") or ""),
        odrzucony_znacznik=str((cel or {}).get("znacznik") or ""),
        wybrany_znacznik=str((druga_cel or {}).get("znacznik") or ""),
    )


def czy_ten_sam_fakt_par(r1: dict, r2: dict) -> str | None:
    """Zwraca `'prosto'`, `'odwrotnie'` albo `None`, gdy pary dotyczą różnych faktów."""
    a1, b1 = r1.get("wpis_a") or {}, r1.get("wpis_b") or {}
    a2, b2 = r2.get("wpis_a") or {}, r2.get("wpis_b") or {}
    prosto = strona_pasuje(a2, a1, b1) and strona_pasuje(b2, b1, a1)
    odwrotnie = strona_pasuje(a2, b1, a1) and strona_pasuje(b2, a1, b1)
    if prosto or odwrotnie:
        return None if prosto and odwrotnie else ("prosto" if prosto else "odwrotnie")
    kierunki = {
        kier
        for kier, (wsp1, inn1, wsp2, inn2) in (
            ("prosto", (b1, a1, b2, a2)), ("prosto", (a1, b1, a2, b2)),
            ("odwrotnie", (b1, a1, a2, b2)), ("odwrotnie", (a1, b1, b2, a2)),
        )
        if ten_sam_wpis(wsp1, wsp2) and (strona_pasuje(inn2, inn1, wsp1) or strona_pasuje(inn1, inn2, wsp2))
    }
    return kierunki.pop() if len(kierunki) == 1 else None


def sprzeczne_cechy(a: str, b: str) -> bool:
    """Odcisk linii nie potwierdza parafrazy, która jawnie zmienia treść faktu."""
    if not (a and b) or a == b:
        return False
    x, y = normalizuj_tekst_faktu(a), normalizuj_tekst_faktu(b)
    if rozne_projekty(a, b) or rozne_miary(x, y) or rozne_poczatki_okresu(x, y) or rozny_status_wyniku(x, y):
        return True
    for cechy in (okresy_z_tekstu, liczby_z_tekstu):
        cx, cy = cechy(x), cechy(y)
        if cx and cy and not (cx <= cy or cy <= cx):
            return True
    return False


def znajdz_kopie_w_nowej_bazie(
    dane: Path, do_usuniecia: dict, zostaje: dict, *, wyklucz_skroty: set[str] = frozenset(), wyklucz_teksty: tuple[str, ...] = ()
) -> list[dict]:
    """Wszystkie wpisy w `baza-nowa/` (poza `_sortowanie/`) powtarzające `do_usuniecia`."""
    t_odr, t_wyb = str((do_usuniecia or {}).get("tresc") or "").strip(), str((zostaje or {}).get("tresc") or "").strip()
    if not t_odr or czy_brak_wpisu(t_odr) or not (dane / bc.BAZA).is_dir():
        return []
    wykl_sk = {s for s in wyklucz_skroty if s} | ({str(zostaje["skrot"]).strip()} if (zostaje or {}).get("skrot") else set())
    wykl_norm = [normalizuj_tekst_faktu(t) for t in (*wyklucz_teksty, t_wyb) if t and not czy_brak_wpisu(t)]
    trafienia = []
    for w in bc.wpisy(dane):
        if w["skrot"] in wykl_sk:
            continue
        wn = normalizuj_tekst_faktu(w["tresc"])
        if any(wspolny_podciag(wn, x, prog=24) for x in wykl_norm):
            continue
        if czy_kopia_odrzuconego(
            w["tresc"], t_odr, t_wyb,
            kandydat_znacznik=w.get("znacznik", ""),
            odrzucony_znacznik=str((do_usuniecia or {}).get("znacznik") or ""),
            wybrany_znacznik=str((zostaje or {}).get("znacznik") or ""),
        ):
            trafienia.append(w)
    return trafienia


def etykieta_wersji(wpis: dict) -> str:
    tresc = str(wpis.get("tresc") or "").strip() or "brak wpisu"
    return f"Prawdziwe: {tresc}"


def uzupelnij_etykiety_ab(lista: list[dict]) -> list[dict]:
    """Pokazuje treść także dla pytań zapisanych przed zmianą etykiet."""
    for r in lista:
        if r.get("rodzaj") != "sprzecznosc_bazy":
            continue
        etykiety = {f"prawdziwy_{s}": etykieta_wersji(r.get(f"wpis_{s}") or {}) for s in "ab"}
        for opcja in r.get("odpowiedzi") or ():
            if opcja.get("dzialanie") in etykiety:
                opcja["etykieta"] = etykiety[opcja["dzialanie"]]
    return lista
