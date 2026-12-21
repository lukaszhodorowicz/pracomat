"""Wspólny model „rozstrzygnięcia” dla każdego kroku potoku i panelu (`_rozstrzygniecia.json` + tabela `decyzje`).

Każda sprzeczność w potoku (najpierw filtr faktów i filtr deklaracji, dalej kolejne kroki) ma jeden format:
`id`, `krok`, `dokument` (CV, list, odpowiedzi, baza, ogłoszenie), `sporna_rzecz`, `z_czym_sie_kloci`
(cytat z bazy z plikiem i linią, cytat ze strony, uwaga filtra), `odpowiedzi` (etykieta, skutek, działanie),
opcjonalne `wlasne_brzmienie`, `odpowiedz`, `kto`, `kiedy`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from automat.zapisy_wlasciciela import ZRODLO_STRONA, odczytaj_wpis
from automat import slad, stan as st, teczka
from automat.rozstrzygniecia_kanal import pobierz_do_odpowiedzi, potwierdz_wybor_kanalu
PLIK = "_rozstrzygniecia.json"
DOKUMENTY = ("CV", "list", "odpowiedzi", "baza", "ogłoszenie")
AKCJA_DZIENNIKA = "rozstrzygniecie"
WYMAGAJACE_WLASNE = {
    "wlasne": "przy wyborze „Napiszę sam” wpisz własne brzmienie",
    "wlasny_link": "przy wyborze „Właściwy link” podaj poprawny adres http(s)",
    "oba_prawdziwe": "przy wyborze „Oba prawdziwe, wyjaśnię” wpisz wyjaśnienie",
    "nowe_brzmienie": "przy wyborze „Nowe brzmienie spornej linii” wpisz nowe brzmienie linii",
    "rozstrzygnij_podobne": "Przy każdym podobnym wpisie wybierz Usuń lub Zostaw.",
    "deklaracja_wlasne": "wpisz odpowiedź na pytanie z oferty",
}
DZIALANIA_ODRZUTU = {
    "odrzuc": "",
    "nie_zdalna": "tryb pracy: nie pasuje do Profilu",
    "wygaslo": "rola wygasła",
}

_RX_WSTEP_PROCEDURY = re.compile(
    r"^(?:Weryfikacja przeprowadzona punktowo|Jak sprawdzałem|Sprawdzone pliki|Naruszenie zasad|"
    r"Wszystkie twierdzenia w obu bazach|Jedno odstępstwo od procedury|Wynik filtra faktów)[^\n]*",
    re.IGNORECASE,
)


class OczekujeNaDecyzje(Exception):
    """Krok zapisał rozstrzygnięcia i wstrzymuje potok w stanie DECYZJA do czasu odpowiedzi użytkownika."""

    def __init__(self, krok: str, liczba: int, powod: str = ""):
        self.krok = krok
        self.liczba = int(liczba)
        self.powod = powod or f"czeka na decyzję: {self.liczba} ({krok})"
        super().__init__(self.powod)


class BladRozstrzygniecia(ValueError):
    """Niepoprawna definicja albo odpowiedź na rozstrzygnięcie."""

def normalizuj_tekst(tekst: str) -> str:
    t = str(tekst or "").strip()
    t = re.sub(r"[„”\"»«]", '"', t)
    t = re.sub(r"[–—]", "-", t)
    return " ".join(t.split()).casefold()

def usun_wstep_procedury(tekst: str) -> str:
    """Usuwa z tekstu filtra opisy procedury (np. „Weryfikacja przeprowadzona punktowo…”), które nie trafiają na ekran."""
    linie = []
    for linia in str(tekst or "").splitlines():
        s = linia.strip()
        if not s or _RX_WSTEP_PROCEDURY.match(s):
            continue
        linie.append(linia)
    return "\n".join(linie).strip()

def odpowiedzi_dla_faktu(propozycja: str = "") -> list[dict]:
    """Standardowe 3–4 odpowiedzi dla spornego zdania z filtra faktów."""
    opcje = [
        {"dzialanie": "zostaw", "etykieta": "Prawda, zostaw", "skutek": "Zdanie zostaje w dokumencie bez zmian, a fakt trafi do Twojej bazy."},
        {"dzialanie": "usun", "etykieta": "Fałsz, usuń zdanie", "skutek": "Zdanie zniknie z dokumentu, a do bazy trafi zakaz ⛔."},
    ]
    prop = " ".join(str(propozycja or "").split())
    if prop:
        from automat.weryfikacja_fakty_parser import skroc_po_slowach
        skrot = skroc_po_slowach(prop, 140)
        opcje.append({"dzialanie": "zmien", "etykieta": f"Zmień na: {skrot}", "skutek": "Sporne zdanie zostanie podmienione dosłownie na tę wersję.", "wartosc": prop})
    opcje.append({"dzialanie": "wlasne", "etykieta": "Napiszę sam", "skutek": "Wpisane brzmienie podmieni sporne zdanie w dokumencie.", "wymaga_wlasne": True})
    return opcje


def odpowiedzi_dla_deklaracji() -> list[dict]:
    """Standardowe 2 odpowiedzi dla niepotwierdzonej deklaracji."""
    return [
        {"dzialanie": "potwierdz", "etykieta": "Potwierdzam", "skutek": "Deklaracja zostaje w dokumencie i zapisze się w deklaracjach w bazie."},
        {"dzialanie": "usun_deklaracje", "etykieta": "Usuń z dokumentu", "skutek": "Deklaracja zostanie usunięta z dokumentu."},
    ]


def odpowiedzi_dla_luki() -> list[dict]:
    """Standardowe 3 odpowiedzi dla nieblokującego pytania „uzupełnij bazę” z oceny."""
    return [
        {"dzialanie": "tak", "etykieta": "Tak", "skutek": "Dopiszę ten fakt ze szczegółami do Twojej bazy faktów."},
        {"dzialanie": "nie", "etykieta": "Nie", "skutek": "Zapiszę w bazie zakaz, żeby przy pisaniu CV nie sugerować tej umiejętności."},
        {"dzialanie": "pomin", "etykieta": "Pomiń", "skutek": "Zostawię bez zapisu do bazy i nie będę o to pytać ponownie."},
    ]

@slad.wezel("Pytanie do właściciela: rozstrzygnięcie")
def utworz(
    *,
    id: str,
    krok: str,
    dokument: str,
    sporna_rzecz: str,
    z_czym_sie_kloci: dict,
    odpowiedzi: list[dict],
    pole_wlasne: bool = False,
    propozycja: str = "",
    zrodlo: str = "",
    rodzaj: str = "fakt",
    plik: str = "",
    dodatkowe: dict | None = None,
    wstrzymuje: bool = True,
) -> dict:
    """Tworzy i sprawdza pojedynczy słownik rozstrzygnięcia we wspólnym formacie."""
    if dokument not in DOKUMENTY:
        raise BladRozstrzygniecia(f"nieznany dokument: {dokument!r}")
    minimum = 1 if rodzaj in ("pytanie_oferty", "podobne_wpisy_bazy") else 2
    if len(odpowiedzi) < minimum or (len(odpowiedzi) > 4 and rodzaj not in ("pytanie_oferty", "kanal")):
        raise BladRozstrzygniecia(f"nieprawidłowa liczba odpowiedzi dla rozstrzygnięcia {rodzaj!r}: {len(odpowiedzi)}")
    czyste_odp = []
    for o in odpowiedzi:
        et, sk, dz = str(o.get("etykieta") or "").strip(), str(o.get("skutek") or "").strip(), str(o.get("dzialanie") or "").strip()
        if not (et and sk and dz):
            raise BladRozstrzygniecia("każda odpowiedź musi mieć etykietę, skutek i działanie")
        wpis = {"dzialanie": dz, "etykieta": et, "skutek": sk}
        for k_op in ("wartosc", "wymaga_wlasne", "wymaga_powodu"):
            if o.get(k_op):
                wpis[k_op] = o[k_op] if isinstance(o[k_op], bool) else str(o[k_op])
        czyste_odp.append(wpis)
    kloci = {
        "cytat_bazy": usun_wstep_procedury(str(z_czym_sie_kloci.get("cytat_bazy") or "")),
        "plik_bazy": str(z_czym_sie_kloci.get("plik_bazy") or "").strip(),
        "linia_bazy": z_czym_sie_kloci.get("linia_bazy"),
        "cytat_strony": str(z_czym_sie_kloci.get("cytat_strony") or "").strip(),
        "uwaga_filtra": usun_wstep_procedury(str(z_czym_sie_kloci.get("uwaga_filtra") or "")),
    }
    wynik = {
        "id": str(id).strip(),
        "krok": str(krok).strip(),
        "zrodlo": str(zrodlo).strip(),
        "rodzaj": str(rodzaj).strip(),
        "dokument": dokument,
        "plik": str(plik).strip(),
        "sporna_rzecz": str(sporna_rzecz).strip(),
        "z_czym_sie_kloci": kloci,
        "propozycja": str(propozycja or "").strip(),
        "odpowiedzi": czyste_odp,
        "pole_wlasne": bool(pole_wlasne),
        "wstrzymuje": bool(wstrzymuje),
        "wlasne_brzmienie": "",
        "odpowiedz": "",
        "kto": "",
        "kiedy": "",
        "zastosowano": False,
    }
    for kl, wart in (dodatkowe or {}).items():
        if kl not in wynik:
            wynik[kl] = wart
    return wynik

def wczytaj(kat: Path | None) -> list[dict]:
    if not kat or not (kat / PLIK).is_file():
        return []
    try:
        dane = json.loads((kat / PLIK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    from automat.fakty_dopasowanie import uzupelnij_etykiety_ab
    from automat.rozstrzygniecia_baza_zalegle import odzyskaj_pozycje_raportu
    from automat.rozstrzygniecia_kroki import uzupelnij_odpowiedzi_trybu
    return uzupelnij_etykiety_ab([odzyskaj_pozycje_raportu(kat, odczytaj_wpis(r)) for r in uzupelnij_odpowiedzi_trybu(dane)]) if isinstance(dane, list) else []


def zapisz(kat: Path, lista: list[dict]) -> Path:
    return teczka.zapisz(kat, PLIK, lista)


def otwarte(
    kat_lub_lista: Path | list[dict] | None, krok: str | None = None, *, wstrzymuje: bool | None = None
) -> list[dict]:
    """Rozstrzygnięcia jeszcze bez odpowiedzi (opcjonalnie dla jednego kroku i trybu wstrzymywania)."""
    lista = wczytaj(kat_lub_lista) if isinstance(kat_lub_lista, Path) or kat_lub_lista is None else kat_lub_lista
    return [
        r for r in lista
        if not r.get("odpowiedz")
        and (krok is None or r.get("krok") == krok)
        and (wstrzymuje is None or bool(r.get("wstrzymuje", True)) is wstrzymuje)
    ]


def rozstrzygniete(kat_lub_lista: Path | list[dict] | None, krok: str | None = None, *, do_zastosowania: bool = False) -> list[dict]:
    """Rozstrzygnięcia z zapisaną odpowiedzią; `do_zastosowania=True` zwraca tylko jeszcze niezastosowane."""
    lista = wczytaj(kat_lub_lista) if isinstance(kat_lub_lista, Path) or kat_lub_lista is None else kat_lub_lista
    return [
        r
        for r in lista
        if r.get("odpowiedz")
        and (krok is None or r.get("krok") == krok)
        and (not do_zastosowania or not (r.get("zastosowano") or r.get("do_recznej_poprawki")))
    ]


def policz_otwarte(kat: Path | None, *, wstrzymuje: bool | None = None) -> int:
    return len(otwarte(kat, wstrzymuje=wstrzymuje))


def czy_rozstrzygniete_zdanie(lista: list[dict], dokument: str, zdanie: str, *, plik: str | None = None) -> bool:
    """Czy użytkownik już rozstrzygnął dokładnie to zdanie w tym dokumencie (nie wraca do filtra)."""
    cel = normalizuj_tekst(zdanie)
    if not cel:
        return False
    return any(
        r.get("odpowiedz") and r["odpowiedz"] != "zastąpione"
        and r.get("dokument") == dokument
        and (plik is None or dokument != "odpowiedzi" or (r.get("plik") or "") == plik)
        and normalizuj_tekst(r.get("sporna_rzecz", "")) == cel
        for r in lista
    )

@slad.wezel("Odpowiedź właściciela")
def odpowiedz(
    stan: st.Stan, kat: Path, tab: int, wiersz: int, wybory: dict[str, tuple[str, str]],
    *, kto: str = ZRODLO_STRONA, kiedy: str | None = None, uzasadnienie: str = "", szczegoly: dict[str, dict] | None = None,
) -> list[dict]:
    """Zapisuje odpowiedzi użytkownika lub agenta do `_rozstrzygniecia.json` oraz po jednym wierszu na odpowiedź w `decyzje`."""
    lista = wczytaj(kat)
    if not lista:
        raise BladRozstrzygniecia("brak otwartych rozstrzygnięć w teczce")
    po_id, czas, z_stanu = {r["id"]: r for r in lista}, kiedy or st.teraz(), stan.stan_wiersza(tab, wiersz)
    uzas, zapisane = " ".join(str(uzasadnienie or "").split()), []
    for rid, para in wybory.items():
        r = pobierz_do_odpowiedzi(po_id, rid)
        dzialanie, wlasne = para if isinstance(para, tuple) else (str(para), "")
        dzialanie, wlasne = str(dzialanie or "").strip(), " ".join(str(wlasne or "").split())
        dozwolone = {o["dzialanie"]: o for o in r.get("odpowiedzi", [])}
        if r.get("rodzaj") == "sprzecznosc_bazy" and "nowe_brzmienie" not in dozwolone:
            dozwolone["nowe_brzmienie"] = {"dzialanie": "nowe_brzmienie", "wymaga_wlasne": True}
        if dzialanie not in dozwolone:
            raise BladRozstrzygniecia(f"nieznana odpowiedź {dzialanie!r} dla pozycji {rid}")
        if dzialanie in WYMAGAJACE_WLASNE:
            if not wlasne:
                raise BladRozstrzygniecia(WYMAGAJACE_WLASNE[dzialanie])
            if dzialanie == "wlasny_link" and (not wlasne.startswith(("http://", "https://")) or len(wlasne) > 2000 or any(ch.isspace() for ch in wlasne)):
                raise BladRozstrzygniecia(WYMAGAJACE_WLASNE["wlasny_link"])
        from automat.rozstrzygniecia_podobne import DZIALANIE, odpowiedzi as odpowiedzi_podobnych
        if dzialanie == DZIALANIE:
            odpowiedzi_podobnych(r, wlasne)
        dzialanie = potwierdz_wybor_kanalu(r, dozwolone[dzialanie])
        r.pop("do_recznej_poprawki", None)
        r["odpowiedz"] = dzialanie
        r["wlasne_brzmienie"] = wlasne if (dzialanie in WYMAGAJACE_WLASNE or dzialanie in ("odrzuc", "tak")) else ""
        r["kto"], r["kiedy"] = kto, czas
        if uzas:
            r["uzasadnienie"] = uzas
        meta_r = (szczegoly or {}).get(rid) or {}
        if isinstance(meta_r, dict):
            for k_z, k_cel in (("cel", "cel_linii"), ("skrot", "cel_skrot")):
                if meta_r.get(k_z):
                    r[k_cel] = str(meta_r[k_z]).strip().lower() if k_z == "cel" else str(meta_r[k_z]).strip()
            if "znacznik" in meta_r and meta_r["znacznik"] is not None:
                r["cel_znacznik"] = str(meta_r["znacznik"])
        zapisane.append(r)
    from automat.baza_rejestr_faktow import sprawdz_odpowiedzi
    sprawdz_odpowiedzi([r for r in lista if r.get("odpowiedz") and not r.get("zastosowano")])
    zapisz(kat, lista)
    for r in zapisane:
        url_strony = r.get("wybrany_kanal_url") or str(((r.get("linki") or {}).get("strona") or {}).get("url") or "")
        opis_powodu = json.dumps({
            "id": r["id"], "krok": r["krok"], "dokument": r["dokument"], "dzialanie": r["odpowiedz"], "sporna_rzecz": r["sporna_rzecz"][:200],
            **({"url": url_strony} if r["odpowiedz"] == "ta_sama_oferta" and url_strony else {}),
            **({"wlasne_brzmienie": r["wlasne_brzmienie"][:200]} if r["wlasne_brzmienie"] else {}),
            **({"uzasadnienie": uzas[:300]} if uzas else {}),
        }, ensure_ascii=False)
        stan.dziennik(AKCJA_DZIENNIKA, tab, wiersz, z_stanu, z_stanu, opis_powodu, kto, uzasadnienie=uzas)
        adres = {"wlasny_link": r["wlasne_brzmienie"], "ta_sama_oferta": r.get("wybrany_kanal_url")}.get(r["odpowiedz"])
        if adres:
            stan.dziennik("kanal-url", tab, wiersz, z_stanu, z_stanu, adres, kto, uzasadnienie=uzas)
    from automat import agent_propozycje  # noqa: PLC0415
    agent_propozycje.zamknij_dla_rozstrzygniec(stan, tab, wiersz, wybory.keys())
    return lista


def oznacz_zastosowane(kat: Path, ids: set[str] | list[str], *, do_recznej_poprawki: bool = False) -> list[dict]:
    """Oznacza wykonanie decyzji albo przekazanie poprawki bazy do ręcznego wykonania."""
    pole = "do_recznej_poprawki" if do_recznej_poprawki else "zastosowano"
    zbior = set(ids)
    lista = wczytaj(kat)
    zmiana = False
    for r in lista:
        if r.get("id") in zbior and not r.get(pole):
            r[pole] = True
            zmiana = True
    if zmiana:
        zapisz(kat, lista)
    return lista
