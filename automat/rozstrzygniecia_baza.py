"""Rozstrzygnięcia dla sprzeczności w bazie faktów (`baza-nowa/`) i ich zapis przez `baza_zapis.py`."""

from __future__ import annotations

import re
from pathlib import Path

from automat import baza_czytaj as bc, rozstrzygniecia as roz
from automat import baza_rejestr_faktow as brf, fakty_dopasowanie as fd
from automat.rozstrzygniecia_baza_cytaty import _oczyszc_tresc, _tresc_pasuje
from automat.rozstrzygniecia_baza_raport import _nastepny_nr, dopasuj_ab, surowy_fragment as surowy_fragment
from automat.rozstrzygniecia_wpisy import skrot_tresci, ten_sam_wpis

_RX_SEKCJA_SPRZ = re.compile(r"^(?:#+\s*)?(?:\*{0,2})?SPRZECZNOŚCI\s+(?:W\s+NOWEJ\s+)?BAZ(?:Y|IE)", re.IGNORECASE)
_RX_KONIEC_SEKCJI_SPRZ = re.compile(
    r"^(?:---+|\*\*\*+|#+\s+|(?:[-*•]\s*)?(?:\*{0,2})?(?:WERDYKT\b|TWIERDZENIA\b"
    r"|(?:CV|List|Formularz|Odpowiedzi\s+do\s+formularza)(?:\s*\([^)]*\))?\s*(?:\*{0,2}\s*:|:\s*\*{0,2}|\*{0,2}\s*$)"
    r"|PODSUMOWANIE\b|ZAPYTANIA\s+WYKONANE\b|POPRAWKI\s+WRACAJĄ\b|Gdzie\s+wracają\b|Dokąd\s+wracają\b"
    r"|Do\s+popraw(?:y|ki)\b|Poprawki\s*(?:\*{0,2}\s*:|:\s*\*{0,2}|\*{0,2}\s*$)|Potwierdzone\b|Czego\s+nie\b|Poza\s+zakresem\b))",
    re.IGNORECASE,
)
_RX_WERDYKT_TWIERDZENIA = re.compile(r"(?:→|->)\s*\*{0,2}(?:PRZEKŁAMANE|BRAK POKRYCIA|POTWIERDZONE)\b", re.IGNORECASE)
_RX_ZARZUT_ETYKIETA_KONIEC = re.compile(
    r"(?:(?:—|–|:|\s-)\*{0,2}\s*\*{0,2}|^\s*(?:[-*•]|\d+\.)?\s*\*{0,2})(?:PRZEKŁAMANE|BRAK POKRYCIA)\b",
    re.IGNORECASE,
)
_RX_PLIK_LINIA = re.compile(r"([a-z0-9_./-]+\.md):(\d+)", re.IGNORECASE)
_RX_BRAK_WPISU = re.compile(
    r"^(?:brak wpisu|nie ma wpisu)(?: w (?:nowej|starej) bazie(?: faktów)?)?\.?$",
    re.IGNORECASE,
)
def _czy_brak_wpisu(tresc: str) -> bool:
    return bool(_RX_BRAK_WPISU.match(_oczyszc_tresc(tresc)))


def odpowiedzi_dla_sprzecznosci_bazy(wa=None, wb=None) -> list[dict]:
    """3 odpowiedzi panelu dla sprzecznych wpisów w bazie faktów (API agenta dopuszcza także `nowe_brzmienie`)."""
    return [
        {"dzialanie": "prawdziwy_a", "etykieta": fd.etykieta_wersji(wa) if wa is not None else "Prawdziwy jest A", "skutek": "Zapisze wybór A i usunie wpis B, jeśli można go wskazać."},
        {"dzialanie": "prawdziwy_b", "etykieta": fd.etykieta_wersji(wb) if wb is not None else "Prawdziwy jest B", "skutek": "Zapisze wybór B i usunie wpis A, jeśli można go wskazać."},
        {"dzialanie": "oba_prawdziwe", "etykieta": "Oba prawdziwe, wyjaśnię", "skutek": "Oba wpisy zostają w bazie razem z Twoim wyjaśnieniem.", "wymaga_wlasne": True},
    ]


def _znajdz_plik(dane: Path | None, nazwa: str) -> str:
    if not dane or not nazwa:
        return ""
    sciezka = nazwa.removeprefix(f"{bc.BAZA}/")
    try:
        katalog = bc.katalog_bazy(dane)
        pliki = [p.relative_to(katalog).as_posix() for p in bc.pliki_bazy(dane) if p.name == Path(sciezka).name]
        if "/" in sciezka:
            return sciezka if sciezka in pliki else ""
        return pliki[0] if len(pliki) == 1 else ""
    except bc.BladBazy:
        return ""


def znajdz_wpis_bazy(dane: Path | None, plik: str, linia: int | None, tresc: str, *, skrot: str = "", po_samej_linii: bool = False, surowy_fragment: str = "") -> dict | None:
    """Sprawdza cytat wyłącznie w podanym pliku i, jeśli podano, w podanej linii."""
    rel = _znajdz_plik(dane, plik)
    if not rel:
        return None
    pasujace = [
        w for w in bc.wpisy(dane)
        if w["plik"] == rel and (linia is None or str(w["nr"]) == str(linia))
        and (_tresc_pasuje(w["tresc"], tresc, surowy_fragment=surowy_fragment) or (po_samej_linii and linia is not None and not tresc))
    ]
    if len(pasujace) == 1 and (not skrot or pasujace[0]["skrot"] == skrot):
        return pasujace[0]
    return None


def _uzupelnij_wpis(dane: Path | None, wpis: dict, *, szukaj_po_tresci: bool) -> dict:
    plik, tresc = str(wpis.get("plik") or "").strip(), str(wpis.get("tresc") or "").strip()
    linia = int(wpis["linia"]) if str(wpis.get("linia") or "").isdigit() else None
    skrot = str(wpis.get("skrot") or "").strip()
    wynik = {
        "plik": _znajdz_plik(dane, plik) or plik, "linia": linia, "tresc": tresc, "skrot": skrot,
        "plik_filtra": plik, "linia_filtra": linia, "cytat_filtra": tresc,
        "niepewny_cytat": bool(wpis.get("niepewny_cytat")),
        "surowy_fragment_filtra": wpis.get("surowy_fragment_filtra", ""),
    }
    if wynik["niepewny_cytat"]:
        return wynik
    z = znajdz_wpis_bazy(dane, plik, linia, tresc, skrot=skrot, po_samej_linii=True)
    if not z and szukaj_po_tresci and tresc:
        z = znajdz_wpis_bazy(dane, plik, None, tresc, skrot=skrot)
        if z:
            wynik.update(linia_filtra=z["nr"])
    if z:
        wynik.update(plik=z["plik"], linia=z["nr"], tresc=z["tresc"], skrot=z["skrot"],
                     skrot_tresci=skrot_tresci(z["tresc"]))
        if z.get("znacznik"):
            wynik["znacznik"] = z["znacznik"]
    # Przy parafrazie adres pozwala odczytać bieżącą treść do porównania pytań.
    # Skrót do zapisu bazy wymaga dopasowania cytatu powyżej.
    elif linia and plik and not skrot and not _czy_brak_wpisu(tresc):
        if z := znajdz_wpis_bazy(dane, plik, linia, "", po_samej_linii=True):
            wynik["skrot_tresci"] = skrot_tresci(z["tresc"])
    return wynik


def utworz_sprzecznosc_bazy(*, krok: str, zrodlo: str, wpis_a: dict, wpis_b: dict, opis: str = "", dane: Path | None = None, nr: int = 1, surowa_pozycja: str = "", poprzednie=(), zapisz_strony: bool = False) -> dict:
    """Buduje rozstrzygnięcie A/B dla dwóch sprzecznych wpisów bazy."""
    wa, wb = (_uzupelnij_wpis(dane, w, szukaj_po_tresci=zrodlo.startswith("piszacy:")) for w in (wpis_a, wpis_b))
    odwrocono = False
    if not surowa_pozycja and not any(w["niepewny_cytat"] for w in (wa, wb)):
        para = {"wpis_a": wa, "wpis_b": wb}
        kierunek = next((k for p in poprzednie if (k := kierunek_pary(p, para))), None)
        if kierunek == "odwrotnie" or (
            not kierunek and (zrodlo != "cv-filtr-faktow" or fd.porzadkuj_okresy(wa, wb))
            and fd.uporzadkuj_strony(wa, wb)[0] is wb
        ):
            wa, wb = wb, wa
            odwrocono = True
        if not kierunek and brf.odwroc_strony(dane, {"wpis_a": wa, "wpis_b": wb}, zapisz=zapisz_strony):
            wa, wb = wb, wa
            odwrocono = not odwrocono
    loc_a = f"{wa['plik']}:{wa['linia']}" if wa["linia"] else wa["plik"]
    loc_b = f"{wb['plik']}:{wb['linia']}" if wb["linia"] else wb["plik"]
    sporna = surowa_pozycja or opis.strip() or f"Sprzeczność w bazie: {loc_a} kontra {loc_b}"
    cytat_a = wa["surowy_fragment_filtra"] or f"„{wa['tresc']}”"
    cytat_b = wb["surowy_fragment_filtra"] or f"„{wb['tresc']}”"
    cytat = f"A ({loc_a}): {cytat_a} | B ({loc_b}): {cytat_b}"
    return roz.utworz(
        id=f"{krok}-b{nr}", krok=krok, zrodlo=zrodlo, rodzaj="sprzecznosc_bazy", dokument="baza",
        sporna_rzecz=sporna,
        z_czym_sie_kloci={} if surowa_pozycja else {"cytat_bazy": cytat, "plik_bazy": wa["plik"], "linia_bazy": wa["linia"], "uwaga_filtra": "Sprzeczność w bazie faktów"},
        odpowiedzi=odpowiedzi_dla_sprzecznosci_bazy(None, None) if surowa_pozycja else odpowiedzi_dla_sprzecznosci_bazy(wa, wb), pole_wlasne=True,
        dodatkowe={
            **({"surowa_pozycja_filtra": surowa_pozycja} if surowa_pozycja else {"wpis_a": wa, "wpis_b": wb}),
            **({"odwrocony_raport": True} if odwrocono and zrodlo == "cv-filtr-faktow" else {}),
            "etykieta_wlasne": "Własne brzmienie lub wyjaśnienie",
            "placeholder_wlasne": "Wyjaśnij, jak pogodzić oba wpisy…",
        },
    )


def ta_sama_para(r1: dict, r2: dict) -> bool:
    """Porównuje oba wpisy niezależnie od opisu sprzeczności i kolejności A/B."""
    if r1.get("surowa_pozycja_filtra") or r2.get("surowa_pozycja_filtra"):
        return r1.get("surowa_pozycja_filtra") == r2.get("surowa_pozycja_filtra")
    return bool(kierunek_pary(r1, r2))


def kierunek_pary(r1: dict, r2: dict) -> str | None:
    a, b = r1.get("wpis_a"), r1.get("wpis_b")
    c, d = r2.get("wpis_a"), r2.get("wpis_b")
    prosto = ten_sam_wpis(a, c) and ten_sam_wpis(b, d)
    odwrotnie = ten_sam_wpis(a, d) and ten_sam_wpis(b, c)
    if prosto != odwrotnie:
        return "prosto" if prosto else "odwrotnie"
    return fd.czy_ten_sam_fakt_par(r1, r2)


def _konczy_sekcje_sprzecznosci(s: str, linia: str) -> bool:
    return bool(
        _RX_KONIEC_SEKCJI_SPRZ.match(s)
        or (not dopasuj_ab(linia) and (_RX_WERDYKT_TWIERDZENIA.search(s) or _RX_ZARZUT_ETYKIETA_KONIEC.search(s)))
    )


def tekst_bez_sprzecznosci_bazy(tekst: str) -> str:
    """Zwraca odpowiedź filtra faktów po usunięciu sekcji `SPRZECZNOŚCI BAZY:` i pozycji formatu A/B."""
    linie, w_sekcji = [], False
    for linia in str(tekst or "").splitlines():
        s = linia.strip()
        if _RX_SEKCJA_SPRZ.match(s):
            w_sekcji = True
            continue
        if w_sekcji and _konczy_sekcje_sprzecznosci(s, linia):
            w_sekcji = False
        if w_sekcji or dopasuj_ab(linia):
            continue
        linie.append(linia)
    return "\n".join(linie)


def _klasyfikuj(dane: Path | None, r: dict, istniejace, wynik: dict[str, list], *, oferta: str, stosuj_rejestr: bool) -> bool:
    """Dodaje `r` do `nowe` albo `pominiete` (nigdy nie odrzuca sprzeczności bazy do zatrzymania); zwraca True dla `nowe`."""
    wa, wb = r.get("wpis_a") or {}, r.get("wpis_b") or {}
    if not (r.get("surowa_pozycja_filtra") or wa.get("tresc") or wa.get("plik") or wb.get("tresc") or wb.get("plik")):
        return False
    if (
        wa.get("skrot") and wa["skrot"] == wb.get("skrot")
        and wa.get("linia_filtra") and wb.get("linia_filtra")
        and (wa["plik"], wa["linia"]) == (wb["plik"], wb["linia"])
        and all(not w["surowy_fragment_filtra"] or _tresc_pasuje(
            w["tresc"], w["cytat_filtra"], surowy_fragment=w["surowy_fragment_filtra"]
        ) for w in (wa, wb))
    ):
        return False
    ta_sama = any(
        p.get("rodzaj") == "sprzecznosc_bazy" and ta_sama_para(p, r)
        for p in [*istniejace, *wynik["nowe"]]
    )
    polaczona = brf.sprawdz_i_polacz(
        dane, r, istniejace, wynik["nowe"], oferta=oferta, stosuj_rejestr=stosuj_rejestr,
    )
    if polaczona or (polaczona is not None and (ta_sama)):
        wynik["pominiete"].append(r)
        return False
    wynik["nowe"].append(r)
    return True


def analizuj_sprzecznosci_bazy(tekst: str, *, krok: str = "weryfikacja", dane: Path | None = None, istniejace: list[dict] = (), start_nr: int = 1, oferta: str = "", stosuj_rejestr: bool = True) -> dict[str, list]:
    """Analizuje pozycje formatu A/B (oraz `kontra` w sekcji) z odpowiedzi filtra faktów -> nowe/pominiete/niewskazane."""
    wynik: dict[str, list] = {"nowe": [], "pominiete": [], "niewskazane": []}
    widziane, nr, w_sekcji = set(), start_nr, False

    def _dodaj(wa: dict, wb: dict, opis: str, surowa_pozycja: str = "", *, pozycja_raportu: str = "") -> None:
        nonlocal nr
        nr = _nastepny_nr(krok, istniejace, wynik["nowe"], nr)
        r = utworz_sprzecznosc_bazy(krok=krok, zrodlo="cv-filtr-faktow", wpis_a=wa, wpis_b=wb, opis=opis, dane=dane, nr=nr, surowa_pozycja=surowa_pozycja, poprzednie=[*istniejace, *wynik["nowe"]], zapisz_strony=stosuj_rejestr)
        if pozycja_raportu and not surowa_pozycja:
            r["pozycja_raportu_filtra"] = pozycja_raportu
        if _klasyfikuj(dane, r, istniejace, wynik, oferta=oferta, stosuj_rejestr=stosuj_rejestr):
            nr += 1

    for linia in str(tekst or "").splitlines():
        s = linia.strip()
        if _RX_SEKCJA_SPRZ.match(s):
            w_sekcji = True
            continue
        if w_sekcji and _konczy_sekcje_sprzecznosci(s, linia):
            w_sekcji = False
        if para := dopasuj_ab(linia):
            _dodaj(*para, pozycja_raportu=linia)
        elif w_sekcji and "kontra" in s.lower() and dane and (dane / bc.BAZA).is_dir():
            pliki = _RX_PLIK_LINIA.findall(s)
            if len(pliki) >= 2 and (pliki[0], pliki[-1]) not in widziane:
                widziane.add((pliki[0], pliki[-1]))
                _dodaj({"plik": pliki[0][0], "linia": pliki[0][1], "tresc": ""}, {"plik": pliki[-1][0], "linia": pliki[-1][1], "tresc": ""}, s.lstrip(" -*•"))
    return wynik


def parsuj_sprzecznosci_bazy(tekst: str, *, krok: str = "weryfikacja", dane: Path | None = None, istniejace: list[dict] = (), start_nr: int = 1, **kw) -> list[dict]:
    """Wyciąga sprzeczności bazy w ustalonym formacie z odpowiedzi filtra faktów."""
    return analizuj_sprzecznosci_bazy(tekst, krok=krok, dane=dane, istniejace=istniejace, start_nr=start_nr, **kw)["nowe"]


def _normalizuj_wpis_json(wart) -> dict | None:
    return wart if isinstance(wart, dict) else ({"plik": "", "linia": None, "tresc": wart.strip()} if isinstance(wart, str) and wart.strip() else None)


def analizuj_sprzecznosci_z_pisania(lista_json, *, krok: str, dane: Path | None = None, istniejace: list[dict] = (), start_nr: int = 1, oferta: str = "", stosuj_rejestr: bool = True) -> dict[str, list]:
    """Analizuje pole JSON `sprzecznosci_bazy` piszącego -> nowe/pominiete/niewskazane."""
    wynik: dict[str, list] = {"nowe": [], "pominiete": [], "niewskazane": []}
    if not isinstance(lista_json, list):
        return wynik
    nr = start_nr
    for item in lista_json:
        if not isinstance(item, dict):
            continue
        wa, wb = _normalizuj_wpis_json(item.get("wpis_a")), _normalizuj_wpis_json(item.get("wpis_b"))
        if not (wa and wb):
            continue
        nr = _nastepny_nr(krok, istniejace, wynik["nowe"], nr)
        r = utworz_sprzecznosc_bazy(
            krok=krok, zrodlo=f"piszacy:{krok}", wpis_a=wa, wpis_b=wb,
            opis=str(item.get("temat") or item.get("opis") or ""), dane=dane, nr=nr,
            poprzednie=[*istniejace, *wynik["nowe"]], zapisz_strony=stosuj_rejestr,
        )
        if _klasyfikuj(dane, r, istniejace, wynik, oferta=oferta, stosuj_rejestr=stosuj_rejestr):
            nr += 1
    return wynik


def sprzecznosci_z_pisania(lista_json, *, krok: str, dane: Path | None = None, istniejace: list[dict] = (), start_nr: int = 1, **kw) -> list[dict]:
    """Zamienia pole JSON `sprzecznosci_bazy` piszącego na wykonalne rozstrzygnięcia A/B."""
    return analizuj_sprzecznosci_z_pisania(lista_json, krok=krok, dane=dane, istniejace=istniejace, start_nr=start_nr, **kw)["nowe"]


def zastosuj_sprzecznosci_bazy(k, lista: list[dict]) -> tuple[list[str], list[str]]:
    """Wykonuje decyzje A/B/wyjaśnienie na `baza-nowa/` wyłącznie przez `baza_zapis.py`."""
    from automat.rozstrzygniecia_baza_zapis import zastosuj_sprzecznosci_bazy as _zastosuj
    return _zastosuj(k, lista)
