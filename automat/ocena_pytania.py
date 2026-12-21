"""Pytania „uzupełnij bazę” z kroku `ocena`: nieblokujące rozstrzygnięcia, deduplikacja i zapis do bazy faktów.
Pytania z oceny trafiają do `_rozstrzygniecia.json` z `wstrzymuje=False` (oferta idzie dalej bez zatrzymywania).
Odpowiedzi „Tak: …” i „Nie” zapisują się natychmiast przez `baza_zapis` (źródło „decyzja w panelu: <firma>, <stanowisko>, <data>”)
oraz w `decyzje`, a „Pomiń” zamyka pytanie bez zapisu do bazy. Kolejna ocena sprawdza bazę i dotychczasowe odpowiedzi,
żeby nie pytać o to samo drugi raz. Na `/baza/pytania` powtarzające się pytania z różnych ofert łączą się w jedną pozycję.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from pathlib import Path

from automat import rozstrzygniecia_historia as rh, agent_zdarzenia, baza_czytaj as bc, baza_propozycja as bp, baza_zapis as bz, dane as dane_mod, rozstrzygniecia as roz, stan as st, teczka
from automat.zapisy_wlasciciela import ZRODLO_STRONA

KROK = "ocena"
PLIK_FAKTOW = "10-umiejetnosci/odpowiedzi-z-ofert.md"
SEKCJA_FAKTOW = "Z ocen ofert"
PLIK_BRAKOW = "00-rdzen/swiadome-braki.md"
SEKCJA_BRAKOW = "Z pytań w ofertach"
_ZAMEK = threading.RLock()

_STOP = frozenset({
    "czy", "lub", "albo", "oraz", "dla", "także", "również", "też", "jako", "przy", "pod", "nad", "bez",
    "przez", "który", "która", "które", "masz", "miałeś", "miałaś", "pracowałeś", "pracowałaś",
    "używałeś", "używałaś", "robiłeś", "robiłaś", "kiedykolwiek", "jakie", "jaki", "jaka", "ile",
    "gdzie", "kiedy", "wiesz", "znasz", "umiesz", "swoje", "twoje", "doświadczenie", "doświadczenia",
    "pracy", "pracę", "nie", "tak", "jest", "był", "byłeś", "byłaś", "mam", "kandydat", "tego", "tym",
})
_RX_NAWIAS = re.compile(r"\(([^()]{2,120})\)")


def klucz_pytania(tekst: str) -> str:
    """Normalizowana postać pytania do wykrywania dubli i porównywania z bazą."""
    t = str(tekst or "").replace("⛔", " ").replace("⚠", " ").replace("*", " ")
    return " ".join(re.sub(r"[^\w]+", " ", t, flags=re.UNICODE).casefold().split())


def id_grupy(tekst: str) -> str:
    """Stały identyfikator grupy jednakowych pytań (12 znaków hex)."""
    return hashlib.sha1(klucz_pytania(tekst).encode("utf-8")).hexdigest()[:12]


def _tokeny(tekst: str) -> set[str]:
    return {s for s in klucz_pytania(tekst).split() if len(s) >= 3 and s not in _STOP}


def _terminy_nawiasowe(tekst: str) -> list[str]:
    return [c for m in _RX_NAWIAS.findall(str(tekst or "")) for cz in re.split(r"[,;/|]+", m) if len(c := " ".join(cz.split()).casefold()) >= 2]


def te_same_pytania(a: str, b: str) -> bool:
    """Czy dwa pytania (albo pytanie i nagłówek wpisu) dotyczą tej samej luki."""
    ka, kb = klucz_pytania(a), klucz_pytania(b)
    if not (ka and kb):
        return False
    if ka == kb:
        return True
    ta, tb = _tokeny(a), _tokeny(b)
    wsp = len(ta & tb)
    return len(ta) >= 3 and len(tb) >= 3 and wsp >= 3 and (wsp / len(ta | tb) >= 0.75 or wsp / min(len(ta), len(tb)) >= 0.85)


def _odpowiedzi_z_decyzji(stan: st.Stan | None) -> list[str]:
    if stan is None:
        return []
    wynik = []
    for w in stan.decyzje_akcji(roz.AKCJA_DZIENNIKA):
        try:
            d = json.loads(w.get("powod") or "{}")
        except (TypeError, ValueError):
            continue
        if isinstance(d, dict) and d.get("sporna_rzecz"):
            wynik.append(str(d["sporna_rzecz"]))
    return wynik


def _odpowiedzi_z_teczek(wyniki: Path | None) -> list[str]:
    if not wyniki or not Path(wyniki).is_dir():
        return []
    return [str(r["sporna_rzecz"]) for p in Path(wyniki).glob(f"*/{roz.PLIK}") for r in roz.wczytaj(p.parent) if r.get("odpowiedz") and r.get("sporna_rzecz")]


def czy_juz_rozstrzygniete(
    pytanie: str, *, dane: Path | None = None, stan: st.Stan | None = None,
    wyniki: Path | None = None, biezace: list[dict] | None = None,
) -> bool:
    """Sprawdza w bieżącej teczce, w dotychczasowych odpowiedziach (`decyzje`, teczki) i w bazie faktów."""
    cel = klucz_pytania(pytanie)
    if not cel or any(te_same_pytania(pytanie, r.get("sporna_rzecz", "")) for r in biezace or ()):
        return True
    if any(te_same_pytania(pytanie, p) for p in (*_odpowiedzi_z_decyzji(stan), *_odpowiedzi_z_teczek(wyniki))):
        return True
    if dane is None:
        return False
    try:
        wpisy = bc.wpisy(dane)
    except bc.BladBazy:
        return False
    terminy = _terminy_nawiasowe(pytanie)
    for w in wpisy:
        nazwa, tresc = w.get("nazwa") or "", w.get("tresc") or ""
        if (nazwa and te_same_pytania(pytanie, nazwa)) or cel in klucz_pytania(tresc):
            return True
        if len(terminy) >= 2 and (w.get("znacznik") in (bc.ZAKAZ, bc.GRANICA) or w.get("plik") in (PLIK_BRAKOW, PLIK_FAKTOW)) and all(t in tresc.casefold() for t in terminy):
            return True
    return False


def _kontekst_z_mapy(pytanie: str, mapa: list | None) -> str:
    tok = _tokeny(pytanie)
    for m in mapa or ():
        if not isinstance(m, dict) or m.get("znak") == "✓":
            continue
        wym, dow = str(m.get("wymaganie") or "").strip(), str(m.get("dowod") or "").strip()
        if wym and len(tok & _tokeny(f"{wym} {dow}")) >= 2:
            return f"{wym} — {dow}".strip(" —")
    return "Brak jednoznacznej informacji w Twojej bazie faktów."


def utworz_luke(nr: int, pytanie: str, kontekst: str = "") -> dict:
    """Tworzy pojedyncze nieblokujące rozstrzygnięcie dla luki z kroku `ocena`."""
    return roz.utworz(
        id=f"ocena-{nr}", krok=KROK, zrodlo=KROK, rodzaj="uzupelnij_baze", dokument="baza", plik="ocena.md",
        sporna_rzecz=" ".join(str(pytanie or "").split()),
        z_czym_sie_kloci={"uwaga_filtra": kontekst or "Brak jednoznacznej informacji w Twojej bazie faktów."},
        odpowiedzi=roz.odpowiedzi_dla_luki(), pole_wlasne=True, wstrzymuje=False,
    )


def dodaj_luki_oceny(k, luki: list, mapa: list | None = None) -> list[dict]:
    """Zamienia nierozstrzygnięte luki oceny w nieblokujące rozstrzygnięcia i dopisuje je do `_rozstrzygniecia.json`."""
    istniejace = roz.wczytaj(k.kat)
    dane = dane_mod.katalog(k.kon["sciezki"], k.narzedzia.repo) if getattr(k, "kon", None) else None
    wyniki = Path(k.kon["sciezki.wyniki"]).expanduser() if getattr(k, "kon", None) else k.kat.parent
    stan, nowe, nr = getattr(k, "stan", None), [], rh.nastepny_nr(istniejace)
    for luka in luki or ():
        tekst = " ".join(str(luka or "").split())
        if not tekst or czy_juz_rozstrzygniete(tekst, dane=dane, stan=stan, wyniki=wyniki, biezace=istniejace + nowe):
            continue
        nowe.append(utworz_luke(nr, tekst, _kontekst_z_mapy(tekst, mapa)))
        nr += 1
    if nowe:
        roz.zapisz(k.kat, istniejace + nowe)
        agent_zdarzenia.emituj_luki(stan, getattr(k, "oferta", None), KROK, nowe)
    return nowe


def _czysc(tekst: str, maks: int, bez_gwiazdek: bool = False) -> str:
    t = str(tekst or "").replace("_(potw.", "(potw.")
    if bez_gwiazdek:
        t = t.replace("*", "")
    return " ".join(t.lstrip("⛔⚠ ").split())[:maks].rstrip()


def _dane_oferty(stan: st.Stan, kat: Path, tab: int, wiersz: int, oferta: dict | None = None) -> tuple[str, str]:
    app, znak, o = stan.aplikacja(tab, wiersz) or {}, teczka.czytaj_znacznik(kat), oferta or {}
    firma = str(o.get("firma") or app.get("firma") or znak.get("firma") or "oferta").strip()
    tytul = str(o.get("tytul") or app.get("tytul") or znak.get("tytul") or "stanowisko").strip()
    return firma, tytul


def _zapisz_do_bazy(
    dane: Path | str | None, dzialanie: str, pytanie: str, szczegoly: str, firma: str, stanowisko: str, data: str,
    *, kto: str = ZRODLO_STRONA, uzasadnienie: str = "", decyzja_id: str = "", oferta: str = "",
) -> None:
    if not dane or dzialanie not in ("tak", "nie"):
        return
    sciezka_d = Path(dane).expanduser()
    if not (sciezka_d / bc.BAZA).is_dir():
        return
    zrodlo, temat = f"decyzja w panelu: {firma}, {stanowisko}, {data}", _czysc(pytanie, 180, bez_gwiazdek=True)
    meta = dict(kto=kto, uzasadnienie=uzasadnienie or f"odpowiedź na pytanie z oceny ({dzialanie}): {temat}", decyzja_id=decyzja_id, oferta=oferta)
    if dzialanie == "tak":
        szcz = _czysc(szczegoly, 1000)
        tresc = f"**{temat}** — {szcz}" if szcz else f"**{temat}** — potwierdzone przez kandydata."
        if not any(klucz_pytania(w["tresc"]) == klucz_pytania(tresc) for w in bp.wpisy_pliku(sciezka_d, PLIK_FAKTOW)):
            bz.dodaj(sciezka_d, PLIK_FAKTOW, tresc, "", zrodlo, SEKCJA_FAKTOW, data=data, **meta)
    else:
        tresc = f"**{temat}** — kandydat nie ma takiego doświadczenia; nie sugeruj go w CV ani w liście."
        if not bp.kandydaci(sciezka_d, PLIK_BRAKOW, tresc):
            bz.dodaj(sciezka_d, PLIK_BRAKOW, tresc, bc.ZAKAZ, zrodlo, SEKCJA_BRAKOW, data=data, **meta)


def _synchronizuj_inne_teczki(
    wyniki: Path | None, pomin_kat: Path, pytanie: str, dzialanie: str, wlasne: str, kto: str, czas: str
) -> None:
    if not wyniki or dzialanie not in ("tak", "nie") or not Path(wyniki).is_dir():
        return
    pomin = pomin_kat.resolve()
    for plik in Path(wyniki).glob(f"*/{roz.PLIK}"):
        if plik.parent.resolve() == pomin:
            continue
        lista, zmiana = roz.wczytaj(plik.parent), False
        for r in lista:
            if r.get("krok") == KROK and not r.get("odpowiedz") and te_same_pytania(pytanie, r.get("sporna_rzecz", "")):
                r.update(odpowiedz=dzialanie, wlasne_brzmienie=wlasne if dzialanie == "tak" else "", kto=kto, kiedy=czas)
                _oznacz_pozycje_oceny(r, dzialanie)
                zmiana = True
        if zmiana:
            roz.zapisz(plik.parent, lista)


def _oznacz_pozycje_oceny(r: dict, dzialanie: str) -> None:
    r["zastosowano"] = True
    if dzialanie == "tak":
        r["uzyto_w_cv"] = False


def odpowiedz_w_ofercie(
    stan: st.Stan, dane: Path | str | None, kat: Path, tab: int, wiersz: int, wybory: dict[str, tuple[str, str]],
    *, wyniki: Path | None = None, oferta: dict | None = None, kto: str = ZRODLO_STRONA, kiedy: str | None = None,
    uzasadnienie: str = "",
) -> list[dict]:
    """Zapisuje odpowiedzi na nieblokujące pytania z oceny, wpisuje fakty/zakazy do bazy i wiersze do `decyzje`."""
    if not wybory:
        raise roz.BladRozstrzygniecia("wybierz odpowiedź przy przynajmniej jednym pytaniu")
    with _ZAMEK:
        czas = kiedy or st.teraz()
        data, (firma, stanowisko) = czas[:10] or bz.dzis(), _dane_oferty(stan, kat, tab, wiersz, oferta)
        lista = roz.odpowiedz(stan, kat, tab, wiersz, wybory, kto=kto, kiedy=czas, uzasadnienie=uzasadnienie)
        po_id = {r["id"]: r for r in lista}
        for rid in wybory:
            r = po_id[rid]
            dz = r["odpowiedz"]
            if not r.get("zastosowano"):
                _zapisz_do_bazy(dane, dz, r["sporna_rzecz"], r.get("wlasne_brzmienie", ""), firma, stanowisko, data, kto=kto, uzasadnienie=uzasadnienie, decyzja_id=str(r["id"]), oferta=f"{tab}/{wiersz}")
                _oznacz_pozycje_oceny(r, dz)
            _synchronizuj_inne_teczki(wyniki, kat, r["sporna_rzecz"], dz, r.get("wlasne_brzmienie", ""), kto, czas)
        roz.zapisz(kat, lista)
        return lista


def zbierz_zbiorczo(stan: st.Stan, wyniki: Path | str, *, ukonczone: bool = False, teczki: dict | None = None) -> list[dict]:
    """Pytania z oceny aktywnych ofert, zgrupowane bez dubli, osobno dla otwartych i ukończonych."""
    teczki = teczka.indeks(Path(wyniki).expanduser()) if teczki is None else teczki
    if not teczki:
        return []
    apki = sorted((a for a in stan.wszystkie_aplikacje() if a.get("stan") != st.ODRZUCONA), key=lambda a: str(a.get("zmieniono") or ""), reverse=True)
    grupy = {}
    for a in apki:
        kat = teczki.get((int(a["tab"]), int(a["wiersz"])))
        if kat is None:
            continue
        for r in roz.wczytaj(kat):
            odp = r.get("odpowiedz")
            if r.get("krok") != KROK or r.get("wstrzymuje", True) or bool(odp) != ukonczone:
                continue
            pyt = r.get("sporna_rzecz") or ""
            zdarzenie = (r.get("odpowiedz"), r.get("kiedy"), r.get("kto")) if ukonczone else ()
            klucz = next((k for k, g in grupy.items() if k[0] == zdarzenie and te_same_pytania(pyt, g["pytanie"])), (zdarzenie, id_grupy(pyt)))
            if klucz not in grupy:
                grupy[klucz] = {"klucz": klucz[1], "pytanie": pyt, "kontekst": (r.get("z_czym_sie_kloci") or {}).get("uwaga_filtra") or "", "oferty": [], **({"odpowiedz": odp} if ukonczone else {})}
            grupy[klucz]["oferty"].append({
                "tab": int(a["tab"]), "wiersz": int(a["wiersz"]), "firma": a.get("firma") or "",
                "tytul": a.get("tytul") or "", "stan": a.get("stan") or "", "rid": r["id"], "kat": kat,
            })
    return list(grupy.values())

def odpowiedz_zbiorcza(
    stan: st.Stan, dane: Path | str | None, wyniki: Path | str, klucz: str, dzialanie: str, szczegoly: str = "",
    *, kto: str = ZRODLO_STRONA, kiedy: str | None = None, teczki: dict | None = None,
) -> dict:
    """Odpowiada na zgrupowane pytanie z `/baza/pytania`: zamyka je we wszystkich ofertach i raz zapisuje do bazy."""
    with _ZAMEK:
        grupa = next((g for g in zbierz_zbiorczo(stan, wyniki, teczki=teczki) if g["klucz"] == klucz), None)
        if grupa is None:
            raise roz.BladRozstrzygniecia("to pytanie ma już odpowiedź albo nie istnieje")
        czas = kiedy or st.teraz()
        data, p0 = czas[:10] or bz.dzis(), grupa["oferty"][0]
        firma, stanowisko = _dane_oferty(stan, p0["kat"], p0["tab"], p0["wiersz"], p0)
        zapisano_baze = False
        for o in grupa["oferty"]:
            lista = roz.odpowiedz(stan, o["kat"], o["tab"], o["wiersz"], {o["rid"]: (dzialanie, szczegoly)}, kto=kto, kiedy=czas)
            r = next(x for x in lista if x["id"] == o["rid"])
            if not zapisano_baze:
                _zapisz_do_bazy(dane, dzialanie, r["sporna_rzecz"], r.get("wlasne_brzmienie", ""), firma, stanowisko, data, kto=kto, decyzja_id=str(r["id"]), oferta=f"{p0['tab']}/{p0['wiersz']}")
                zapisano_baze = True
            _oznacz_pozycje_oceny(r, dzialanie)
            roz.zapisz(o["kat"], lista)
        return grupa

def ma_nowe_fakty_do_cv(kat: Path | None) -> bool:
    """Czy w teczce odpowiedziano „Tak” na pytanie z oceny i nie poprawiono jeszcze po tym CV."""
    return any(r.get("krok") == KROK and r.get("odpowiedz") == "tak" and not r.get("uzyto_w_cv") for r in roz.wczytaj(kat))

def oznacz_fakty_uzyte_w_cv(kat: Path | None) -> None:
    """Oznacza fakty z odpowiedzi „Tak” jako włączone do bieżącego CV."""
    if not kat:
        return
    lista, zmiana = roz.wczytaj(kat), False
    for r in lista:
        if r.get("krok") == KROK and r.get("odpowiedz") == "tak" and not r.get("uzyto_w_cv"):
            r["uzyto_w_cv"] = True
            zmiana = True
    if zmiana:
        roz.zapisz(kat, lista)
