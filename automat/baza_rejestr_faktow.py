"""Rejestr rozstrzygniętych faktów (`<dane>/_historia/rozstrzygniete-fakty.jsonl`).

Każda odpowiedź na sprzeczność bazy zapisuje temat, wybraną wersję, datę i autora.
Weryfikacja i filtry sprawdzają rejestr przed zadaniem pytania; Cofnij wycofuje wpis z rejestru.
"""

from __future__ import annotations

import json
import secrets
import sys
import threading
from pathlib import Path

from automat import baza_dziennik as bd
from automat import fakty_dopasowanie as fd, rozstrzygniecia_baza as rb

PLIK_REJESTRU = "rozstrzygniete-fakty.jsonl"
_ZAMEK = threading.RLock()


def sciezka(dane: str | Path) -> Path:
    return Path(dane).expanduser() / bd.HISTORIA / PLIK_REJESTRU


def _dopisz_jsonl(dane: str | Path, wpis: dict) -> dict:
    cel = sciezka(dane)
    linia = json.dumps(wpis, ensure_ascii=False) + "\n"
    with _ZAMEK:
        cel.parent.mkdir(parents=True, exist_ok=True)
        with open(cel, "a", encoding="utf-8") as f:
            if sys.platform != "win32":
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX)
            try:
                f.write(linia)
                f.flush()
            finally:
                if sys.platform != "win32":
                    fcntl.flock(f, fcntl.LOCK_UN)
    return wpis


def _wczytaj_wszystkie(dane: str | Path) -> list[dict]:
    cel = sciezka(dane)
    if not cel.is_file():
        return []
    with _ZAMEK:
        tekst = cel.read_text(encoding="utf-8", errors="replace")
    wynik = []
    for linia in tekst.splitlines():
        if not (s := linia.strip()):
            continue
        try:
            d = json.loads(s)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("id"):
            wynik.append(d)
    return wynik


def _czysc(tekst: str | None) -> str:
    return " ".join(str(tekst or "").split())


def _oczyszczony_wpis(w: dict | None) -> dict:
    if not isinstance(w, dict):
        return {"plik": "", "linia": None, "tresc": "", "skrot": ""}
    return {
        "plik": str(w.get("plik") or "").strip(), "linia": w.get("linia"),
        "tresc": str(w.get("tresc") or "").strip(), "skrot": str(w.get("skrot") or "").strip(),
        **{k: w[k] for k in ("skrot_tresci", "skrot_starej_bazy") if w.get(k)},
        **({"znacznik": str(w["znacznik"])} if w.get("znacznik") else {}),
    }


def zapisz(
    dane: str | Path, *, temat: str, decyzja: str, wybrana_wersja: str, odrzucona_wersja: str = "",
    wpis_wybrany: dict | None = None, wpis_odrzucony: dict | None = None, wpis_a: dict | None = None,
    wpis_b: dict | None = None, powiazane_pary: list[dict] | tuple[dict, ...] = (), wyjasnienie: str = "",
    data: str = "", kiedy: str = "", kto: str = "", uzasadnienie: str = "", decyzja_id: str = "",
    oferta: str = "", grupa_id: str = "", do_recznej_poprawki: bool = False,
) -> dict:
    """Dopisuje rozstrzygnięty fakt do rejestru (idempotentnie dla tego samego `grupa_id` albo `(decyzja_id, oferta)`)."""
    did, of, gid = _czysc(decyzja_id), _czysc(oferta), _czysc(grupa_id)
    for ist in aktywne(dane):
        if (gid and ist.get("grupa_id") == gid) or (did and not gid and ist.get("decyzja_id") == did and ist.get("oferta", "") == of):
            return ist
    teraz = _czysc(kiedy) or bd.teraz()
    pary_cz = [{"wpis_a": _oczyszczony_wpis(p.get("wpis_a")), "wpis_b": _oczyszczony_wpis(p.get("wpis_b"))} for p in (powiazane_pary or ()) if isinstance(p, dict)]
    wpis = {
        "id": secrets.token_hex(8), "akcja": "rozstrzygnieto", "temat": _czysc(temat)[:300],
        "decyzja": _czysc(decyzja), "wybrana_wersja": str(wybrana_wersja or "").strip(),
        "odrzucona_wersja": str(odrzucona_wersja or "").strip(),
        "wpis_wybrany": _oczyszczony_wpis(wpis_wybrany), "wpis_odrzucony": _oczyszczony_wpis(wpis_odrzucony),
        "wpis_a": _oczyszczony_wpis(wpis_a), "wpis_b": _oczyszczony_wpis(wpis_b),
        "wyjasnienie": str(wyjasnienie or "").strip(), "data": (_czysc(data) or teraz)[:10], "kiedy": teraz,
        "kto": _czysc(kto), "uzasadnienie": _czysc(uzasadnienie), "decyzja_id": did, "oferta": of,
        **({"do_recznej_poprawki": True} if do_recznej_poprawki else {}),
        **({"grupa_id": gid} if gid else {}), **({"powiazane_pary": pary_cz} if pary_cz else {}),
    }
    return _dopisz_jsonl(dane, wpis)


def cofnij(dane: str | Path, *, decyzja_id: str = "", oferta: str = "", grupa_id: str = "", kto: str = "") -> dict | None:
    """Wycofuje aktywny wpis rejestru dla cofniętego rozstrzygnięcia."""
    did, of, gid = _czysc(decyzja_id), _czysc(oferta), _czysc(grupa_id)
    if not (did or gid):
        return None
    pasujace = [
        w for w in aktywne(dane)
        if (w.get("grupa_id") == gid if gid else w.get("decyzja_id") == did and (not of or w.get("oferta", "") == of))
    ]
    ostatni = None
    for cel in pasujace:
        ostatni = _dopisz_jsonl(dane, {
            "id": secrets.token_hex(8), "akcja": "cofnieto", "cofnieto_id": cel["id"],
            "decyzja_id": cel.get("decyzja_id", ""), "oferta": cel.get("oferta", ""),
            "kiedy": bd.teraz(), "kto": _czysc(kto),
        })
    return ostatni


def aktywne(dane: str | Path) -> list[dict]:
    """Aktywne (niecofnięte) rozstrzygnięte fakty, od najnowszego."""
    wszystkie = _wczytaj_wszystkie(dane)
    cofniete = {str(w.get("cofnieto_id") or "") for w in wszystkie if w.get("akcja") == "cofnieto" and w.get("cofnieto_id")}
    return [w for w in reversed(wszystkie) if w.get("akcja") == "rozstrzygnieto" and w["id"] not in cofniete]


def przejrzane_podobne(dane, rejestr_id):
    return {tuple(stan["klucz"]): stan for w in _wczytaj_wszystkie(dane)
            if w.get("rejestr_faktu_id") == rejestr_id for stan in w.get("stan_wystapien", ())}


def zapisz_przejrzane(dane, rejestr_id, stan, *, kto):
    _dopisz_jsonl(dane, {"id": secrets.token_hex(8), "akcja": "przejrzano_podobne", "rejestr_faktu_id": rejestr_id,
                        "stan_wystapien": stan, "kto": kto, "kiedy": bd.teraz()})


def odwroc_strony(dane: Path | None, para: dict, *, zapisz: bool) -> bool:
    """Kotwiczy strony przy pierwszym pytaniu, także przed udzieleniem odpowiedzi."""
    if not dane or not all(para[f"wpis_{s}"].get("tresc") for s in "ab"):
        return False
    with _ZAMEK:
        for zapis in _wczytaj_wszystkie(dane):
            for ref in (zapis, *(zapis.get("powiazane_pary") or ())):
                if kierunek := fd.czy_ten_sam_fakt_par(ref, para):
                    return kierunek == "odwrotnie"
        if zapisz:
            wpisy = {k: {p: w[p] for p in ("tresc", "znacznik") if p in w} for k, w in para.items()}
            _dopisz_jsonl(dane, {"id": secrets.token_hex(8), "akcja": "strony_ab", **wpisy})
    return False


def _pasuje_strona_do_wybranego(kan: dict, w_wyb: dict, w_odr: dict) -> bool:
    if fd.strona_pasuje(kan, w_wyb, w_odr):
        return True
    t_kan, t_wyb, t_odr = str((kan or {}).get("tresc") or ""), str((w_wyb or {}).get("tresc") or ""), str((w_odr or {}).get("tresc") or "")
    if not (t_kan and t_wyb) or fd.czy_brak_wpisu(t_kan) or fd.rozne_projekty(t_kan, t_wyb):
        return False
    k_tw, _, k_cz = fd.rozdziel_twierdzenie_i_zakaz(t_kan, str((kan or {}).get("znacznik") or ""))
    w_tw, _, w_cz = fd.rozdziel_twierdzenie_i_zakaz(t_wyb, str((w_wyb or {}).get("znacznik") or ""))
    o_tw, _, _ = fd.rozdziel_twierdzenie_i_zakaz(t_odr, str((w_odr or {}).get("znacznik") or ""))
    if k_cz != w_cz or fd.zaprzeczenie_twierdzenia(k_tw) != fd.zaprzeczenie_twierdzenia(w_tw):
        return False
    k_por, w_por, o_por = (k_tw or fd.normalizuj_tekst_faktu(t_kan)), (w_tw or fd.normalizuj_tekst_faktu(t_wyb)), (o_tw or fd.normalizuj_tekst_faktu(t_odr))
    # Skrót zatwierdzonego cytatu może pomijać dane, ale te obecne muszą się zgadzać.
    k_okr, w_okr = fd.okresy_z_tekstu(k_por), fd.okresy_z_tekstu(w_por)
    k_licz, w_licz = fd.liczby_z_tekstu(k_por), fd.liczby_z_tekstu(w_por)
    if ((w_okr and k_okr != w_okr) or (w_licz and k_licz != w_licz) or fd.rozne_miary(k_por, w_por)
            or fd.rozne_poczatki_okresu(k_por, w_por) or fd.rozny_status_wyniku(k_por, w_por)):
        return False
    rozn_okr, rozn_licz = fd.okresy_z_tekstu(w_por) - fd.okresy_z_tekstu(o_por), fd.liczby_z_tekstu(w_por) - fd.liczby_z_tekstu(o_por)
    ma_ceche = bool((rozn_okr and (fd.okresy_z_tekstu(k_por) & rozn_okr)) or (rozn_licz and (fd.liczby_z_tekstu(k_por) & rozn_licz)))
    wsp_temat = fd.rdzenie_z_tekstu(k_por, bez_czasu=True) & (fd.rdzenie_z_tekstu(w_por, bez_czasu=True) | fd.rdzenie_z_tekstu(o_por, bez_czasu=True))
    return ma_ceche and len(wsp_temat) >= 2


def _dopasuj_ab(r: dict, reg: dict) -> str | None:
    dz = reg.get("decyzja")
    pary_ref = [(reg.get("wpis_wybrany") or {}, reg.get("wpis_odrzucony") or {})] + [
        ((p.get("wpis_a") or {}, p.get("wpis_b") or {}) if dz == "prawdziwy_a" else (p.get("wpis_b") or {}, p.get("wpis_a") or {}))
        for p in (reg.get("powiazane_pary") or ())
    ]
    wa, wb = r.get("wpis_a") or {}, r.get("wpis_b") or {}
    for w_wyb, w_odr in pary_ref:
        if kier := rb.kierunek_pary({"wpis_a": w_wyb, "wpis_b": w_odr}, r):
            return "prawdziwy_a" if kier == "prosto" else "prawdziwy_b"
        if fd.strona_pasuje(wb, w_odr, w_wyb) and _pasuje_strona_do_wybranego(wa, w_wyb, w_odr):
            return "prawdziwy_a"
        if fd.strona_pasuje(wa, w_odr, w_wyb) and _pasuje_strona_do_wybranego(wb, w_wyb, w_odr):
            return "prawdziwy_b"
    return None


def _zgodny_opis_braku_doswiadczenia(tekst: str, wzorzec: str) -> bool:
    negacje = ("nie budowal", "brak praktycznego budowania", "braku praktycznego budowania")
    t, w = (fd.normalizuj_tekst_faktu(v).split(";", 1)[0] for v in (tekst, wzorzec))
    if not all(any(n in v for n in negacje) for v in (t, w)):
        return False
    if fd.okresy_z_tekstu(t) != fd.okresy_z_tekstu(w) or fd.liczby_z_tekstu(t) != fd.liczby_z_tekstu(w):
        return False
    return len(fd.rdzenie_z_tekstu(t) & fd.rdzenie_z_tekstu(w)) >= 5


def _dopasuj_oba(r: dict, reg: dict) -> str | None:
    pary_ref = [(reg.get("wpis_a") or {}, reg.get("wpis_b") or {})] + [
        (p.get("wpis_a") or {}, p.get("wpis_b") or {}) for p in (reg.get("powiazane_pary") or ())
    ]
    if any(rb.kierunek_pary({"wpis_a": pa, "wpis_b": pb}, r) for pa, pb in pary_ref):
        return "oba_prawdziwe"
    # Dopisane wyjaśnienie może być cytowane razem z parafrazą jednej z zatwierdzonych stron.
    wyjasnienie = fd.normalizuj_tekst_faktu(reg.get("wyjasnienie") or "")
    if not wyjasnienie:
        return None
    wa, wb = r.get("wpis_a") or {}, r.get("wpis_b") or {}
    for wyj, parafraza in ((wa, wb), (wb, wa)):
        if fd.normalizuj_tekst_faktu(wyj.get("tresc") or "") != wyjasnienie:
            continue
        tekst = parafraza.get("tresc") or ""
        for para in pary_ref:
            for ref in para:
                wzorzec = ref.get("tresc") or ""
                if fd.strona_pasuje(parafraza, ref, {}) or _zgodny_opis_braku_doswiadczenia(tekst, wzorzec):
                    return "oba_prawdziwe"
    return None


def dopasuj(dane: str | Path | None, r: dict) -> tuple[dict, str] | None:
    """Sprawdza rejestr rozstrzygniętych faktów; zwraca `(wpis_rejestru, decyzja)` albo `None`."""
    if not dane:
        return None
    for reg in aktywne(dane):
        dz = reg.get("decyzja")
        if dz in ("prawdziwy_a", "prawdziwy_b") and (wyn := _dopasuj_ab(r, reg)):
            return reg, wyn
        if dz == "oba_prawdziwe" and (wyn := _dopasuj_oba(r, reg)):
            return reg, wyn
        if dz == "nowe_brzmienie" and _dopasuj_oba(r, reg):
            return reg, "pomin"
    return None


def sprawdz_i_polacz(
    dane: Path | None, r: dict, istniejace, wynik_nowe: list[dict], *, oferta: str = "", stosuj_rejestr: bool = True,
) -> bool | None:
    """Zwraca True po zastosowaniu decyzji lub połączeniu pytań, None gdy decyzji nie udało się zastosować."""
    if r.get("surowa_pozycja_filtra") or any((r.get(f"wpis_{s}") or {}).get("niepewny_cytat") for s in "ab"):
        return False
    zastosowano = False
    if dopas := dopasuj(dane, r):
        reg, dz = dopas
        if stosuj_rejestr and dane and not reg.get("do_recznej_poprawki") and dz in ("prawdziwy_a", "prawdziwy_b"):
            from automat.rozstrzygniecia_wybor_ab import sprobuj_zastosowac_z_rejestru

            zastosowano = sprobuj_zastosowac_z_rejestru(dane, r, reg, dz, istniejace, wynik_nowe, oferta)
        else:
            return True
        if zastosowano:
            return True
    wa, wb = r.get("wpis_a") or {}, r.get("wpis_b") or {}
    for ist in (*istniejace, *wynik_nowe):
        if ist.get("rodzaj") != "sprzecznosc_bazy" or ist.get("odpowiedz"):
            continue
        if not (kier := rb.kierunek_pary(ist, r)):
            continue
        pa, pb = (wa, wb) if kier == "prosto" else (wb, wa)
        powiazane = ist.setdefault("powiazane_pary", [])
        if not any(fd.ten_sam_wpis(p.get("wpis_a"), pa) and fd.ten_sam_wpis(p.get("wpis_b"), pb) for p in powiazane):
            if not (fd.ten_sam_wpis(ist.get("wpis_a"), pa) and fd.ten_sam_wpis(ist.get("wpis_b"), pb)):
                powiazane.append(dict(r, wpis_a=pa, wpis_b=pb, odwrocony_raport=bool(r.get("odwrocony_raport")) != (kier == "odwrotnie")))
        return True
    return zastosowano


def sprawdz_odpowiedzi(lista: list[dict]) -> None:
    """Blokuje sprzeczne decyzje także w starszych teczkach z odwróconymi stronami."""
    from automat.rozstrzygniecia import BladRozstrzygniecia

    decyzje = [r for r in lista if r.get("rodzaj") == "sprzecznosc_bazy"]
    for i, lewa in enumerate(decyzje):
        for prawa in decyzje[i + 1:]:
            kierunek = rb.kierunek_pary(lewa, prawa) or rb.kierunek_pary(prawa, lewa)
            if not kierunek:
                continue
            dz_l, dz_p = lewa["odpowiedz"], prawa["odpowiedz"]
            if kierunek == "odwrotnie":
                dz_p = {"prawdziwy_a": "prawdziwy_b", "prawdziwy_b": "prawdziwy_a"}.get(dz_p, dz_p)
            if dz_l != dz_p or lewa.get("wlasne_brzmienie") != prawa.get("wlasne_brzmienie"):
                raise BladRozstrzygniecia(
                    f"Sprzeczne odpowiedzi o tym samym fakcie ({lewa['id']}, {prawa['id']}). "
                    "Wybierz zgodne wersje i zapisz ponownie."
                )
