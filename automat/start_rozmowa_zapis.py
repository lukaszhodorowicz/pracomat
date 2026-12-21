"""Zapis rozmowy „Czego szukasz” do ustawień i podsumowanie tego, co zapis zmieni.

Każda lista idzie osobno przez schemat (`ustawienia_schemat.zbierz_zmiany`) i jednym zapisem `ustawienia_zapis.zapisz_wiele`:
grupy LinkedIna, frazy Pracuj.pl, frazy agregatorów, słowa tytułu (`filtry.tytul_rdzen`) dla portali bez wyszukiwarki,
włączone portale, preferencje kandydata (tryb, miasto, dojazd, stawka, waluta, brutto/netto, umowa), poziomy agregatorów
i słowa odrzucenia. Stanowiska i frazy pasujące do słów odrzuconych szczebli albo pytań z CV zapis pomija
(`propozycja`, `start_rozmowa_odsiew`). Lista szukanych stanowisk kandydata zostaje pusta, więc kryterium oceny „Stanowisko z Twojej listy”
jest wyłączone (włącza się je w Ustawieniach). Podsumowanie (`start_rozmowa_podsumowanie`) wymienia wszystko, co zapis usunie z obecnych ustawień. Włączony portal
szukający frazą bez fraz zatrzymuje zapis (czujka by nie wystartowała).
"""

from __future__ import annotations

from pathlib import Path

from automat import start_rozmowa_odsiew as ro
from automat import start_zapis as sz
from automat import ustawienia_klucze as uk
from automat import ustawienia_klucze_szukanie as uks
from automat import ustawienia_schemat as us
from automat import ustawienia_zapis as uz
from automat.ustawienia_typy import USUN

# Wartości poziomu stanowiska, jakimi agregatory opisują oferty (pole seniority), dla każdego szczebla z rozmowy.
POZIOMY_PORTALI = {
    "mlodszy": ("junior", "entry", "entry-level", "entry level"),
    "specjalista": ("mid-level", "mid", "middle", "regular", "specialist"),
    "starszy": ("senior", "expert"),
    "kierownik": ("manager", "lead"),
    "dyrektor": ("director", "c_level", "c-level"),
}
# Słowa w tytule oferty z LinkedIna i Pracuj.pl dla szczebla, którego nie szukasz (trafiają do ustawień, edytujesz je w panelu).
SLOWA_POZIOMU = {
    "mlodszy": ("junior", "młodszy*", "młodsza*", "stażyst*", "praktykant*"),
    "starszy": ("senior", "starszy*", "starsza*"),
    "kierownik": ("kierownik*", "manager", "team lead*", "head of*"),
    "dyrektor": ("dyrektor*", "director", "chief*"),
}
OPIS_POZIOMU = {"mlodszy": "juniorskie", "starszy": "seniorskie", "kierownik": "kierownicze", "dyrektor": "dyrektorskie"}
KRAJE_ZAGRANICA = ("*poland*", "*polska*", "*europe*", "*emea*", "*worldwide*", "*anywhere*")
KRAJE_POLSKA = ("*poland*", "*polska*")
NAZWY = dict(uks.PORTALE)
BRAK_FRAZ = "włączone portale nie mają fraz ({}). Napisz frazy („Dodaj frazę”) albo wyłącz te portale („Zmień portale”)"


def zagraniczne() -> tuple[str, ...]:
    """Portale z ofertami po angielsku według opisu w słowniku portali (język fraz „en”)."""
    from automat import slownik_portali_cykl as spc

    return tuple(p for p, o in spc.opisy().items() if (o.get("jezyk") or "").strip() == "en")


def _lacz(*listy) -> list[str]:
    return list(dict.fromkeys(x for lista in listy for x in (lista or ()) if x))


def _odrzucenia(r: dict) -> tuple[list[str], list[str], list[str]]:
    """(słowa tytułu, firmy, opisy) z odpowiedzi „nie” na pytania z CV."""
    tytul, firmy, opisy = [], [], []
    for i, p in enumerate((r.get("cv") or {}).get("pytania") or []):
        if r["odpowiedzi"].get(f"cv_{i}") == "nie":
            tytul += p.get("tytul") or []
            firmy += p.get("firmy") or []
            opisy.append(p.get("opis_odrzucenia") or "")
    return tytul, firmy, [o for o in opisy if o]


def poziomy_odrzucone(odp: dict) -> list[str]:
    wybrane = set(odp.get("poziom") or [])
    return [p for p in SLOWA_POZIOMU if wybrane and p not in wybrane]


def powody_odrzucenia(r: dict) -> list[tuple[str, tuple]]:
    """[(opis zwykłymi słowami, słowa tytułu)] odrzuconych szczebli i odpowiedzi „nie” na pytania z CV."""
    wynik = [(ro.STANOWISKA + OPIS_POZIOMU[x], SLOWA_POZIOMU[x]) for x in poziomy_odrzucone(r["odpowiedzi"])]
    for i, p in enumerate((r.get("cv") or {}).get("pytania") or []):
        if r["odpowiedzi"].get(f"cv_{i}") == "nie" and p.get("tytul"):
            wynik.append((p.get("opis_odrzucenia") or "te oferty", tuple(p["tytul"])))
    return wynik


def propozycja(r: dict) -> dict:
    """Propozycja bez stanowisk i fraz, które odrzuca filtr tytułu dla odrzuconych szczebli i pytań z CV."""
    return ro.odsiej(r.get("propozycja") or {}, powody_odrzucenia(r))[0]


def wlaczone(r: dict) -> dict[str, bool]:
    """{portal: włączony} po rozmowie: pominięte przez asystenta i zagraniczne przy „tylko polskie” są wyłączone."""
    p = r.get("propozycja") or {}
    if isinstance(p.get("portale"), dict):
        return {n: bool(p["portale"].get(n)) for n, _ in uks.PORTALE}
    pomin = {x["portal"] for x in p.get("pomijam") or []}
    if r["odpowiedzi"].get("zagranica") != "tak":
        pomin |= set(zagraniczne())
    return {n: n not in pomin for n, _ in uks.PORTALE}


def frazowe() -> tuple[str, ...]:
    """Portale, które szukają frazą (słownik portali): włączone muszą mieć frazy, inaczej czujka nie wystartuje."""
    from automat import slownik_portali_cykl as spc

    return tuple(p for p, o in spc.opisy().items() if (o.get("sposob") or "") == "fraza")


def _frazy_po_zapisie(n: str, p: dict, c: dict) -> list:
    """Frazy portalu `n` po zapisie: z propozycji, a gdy jej lista jest pusta, z obecnych ustawień (zapis ich nie rusza)."""
    wlasne = us.pobierz(c, ("portale", n, "frazy"))
    if n == "pracuj":
        return p.get("pracuj") or wlasne or []
    return wlasne or p.get("zagraniczne") or us.pobierz(c, ("agregatory", "frazy")) or []


def brak_fraz(kon, r: dict) -> list[str]:
    """Włączone portale szukające frazą, które po zapisie nie miałyby żadnej frazy."""
    try:
        dane, _, _ = sz.wczytaj(kon, "C")
    except us.BladPliku:
        return []
    c, p, wl = dane.get("C") or {}, propozycja(r), wlaczone(r)
    return [n for n in frazowe() if wl.get(n) and not _frazy_po_zapisie(n, p, c)]


def _pola(r: dict, dane: dict) -> dict:
    """Pola formularza {nazwa klucza: [tekst]} dla `zbierz_zmiany` z odpowiedzi i propozycji."""
    odp, p = r["odpowiedzi"], propozycja(r)
    c = dane["C"]
    tryb = odp.get("tryb") or ["zdalna"]
    pola = {
        "preferencje.stanowiska": [""],
        "preferencje.tryb_pracy": list(tryb),
        "preferencje.miasto_pracy": [(odp.get("miasto") or "") if set(tryb) - {"zdalna"} else ""],
        "preferencje.maks_dojazd_km": [str(odp.get("dojazd") or 0)],
        "preferencje.prog_stawki": [str(odp.get("stawka") or 0)],
        "preferencje.forma_umowy": list(odp.get("umowa") or []),
        "portale.linkedin.tryb_listingu": [{("zdalna",): "2", ("hybrydowa",): "3", ("stacjonarna",): "1"}.get(tuple(tryb), "0")],
        "filtry.tytul_rdzen": ["\n".join(p.get("rdzen") or [])],
        "filtry.tytul_trener": [""],
    }
    if odp.get("stawka"):
        pola["preferencje.waluta_stawki"] = [odp.get("waluta") or "PLN"]
        pola["preferencje.rozliczenie_stawki"] = [odp.get("rozliczenie") or "brutto"]
    if p.get("pracuj"):  # Pracuj.pl pominięty w rozmowie: frazy zostają, portal jest wyłączony
        pola["portale.pracuj.frazy"] = ["\n".join(p["pracuj"])]
    if p.get("zagraniczne"):
        pola["agregatory.frazy"] = ["\n".join(p["zagraniczne"])]
    for n, wl in wlaczone(r).items():
        pola[f"portale.{n}.wlaczony"] = ["1" if wl else "0"]
    if odp.get("poziom"):
        pola["filtry.poziomy_ok"] = ["\n".join(_lacz(*(POZIOMY_PORTALI[x] for x in odp["poziom"])))]
    if "zagranica" in odp:
        pola["filtry.kraje_ok"] = ["\n".join(KRAJE_ZAGRANICA if odp["zagranica"] == "tak" else KRAJE_POLSKA)]
    tytul, firmy, _ = _odrzucenia(r)
    wspolne = us.obecna(uk.po_nazwie()["filtry.tytul_zakazane"], c)
    pola["filtry.tytul_zakazane"] = ["\n".join(_lacz(wspolne, tytul))]
    pola["filtry.firmy_blokowane"] = ["\n".join(_lacz(us.obecna(uk.po_nazwie()["filtry.firmy_blokowane"], c), firmy))]
    poziom = [s for x in poziomy_odrzucone(odp) for s in SLOWA_POZIOMU[x]]
    for portal in ("linkedin", "pracuj"):
        wlasne = us.pobierz(c, ("portale", portal, "filtry", "tytul_zakazane"))
        pola[f"portale.{portal}.filtry.tytul_zakazane"] = ["\n".join(_lacz(wspolne if wlasne is None else wlasne, tytul, poziom))]
    return pola


def _grupy(p: dict, c: dict) -> dict:
    """Zmiany grup LinkedIna: nowe grupy z propozycji zastępują wszystkie dotychczasowe."""
    nowe = {g["grupa"]: g["stanowiska"] for g in p.get("linkedin") or [] if g.get("stanowiska")}
    zm = {("portale", "linkedin", "grupy", g): USUN for g in us.pobierz(c, ("portale", "linkedin", "grupy")) or {} if g not in nowe}
    zm.update({("portale", "linkedin", "grupy", g): lista for g, lista in nowe.items()})
    zm[("portale", "linkedin", "kolejnosc")] = list(nowe)
    return zm


def zmiany(kon, r: dict) -> tuple[dict, dict, dict, dict]:
    """(zmiany, błędy, ścieżki plików, czasy plików) zapisu rozmowy."""
    dane, czasy, pliki = sz.wczytaj(kon, "K", "C")
    if "K" not in dane or "C" not in dane:
        return {}, {"": "Brakuje pliku z Twoimi danymi albo ustawień szukania. Uruchom instalację jeszcze raz."}, pliki, czasy
    pola = _pola(r, dane)
    po_nazwie = uk.po_nazwie()
    klucze = tuple(po_nazwie[n] for n in pola)
    zm, bledy = us.zbierz_zmiany(klucze, pola, dane)
    zm.setdefault("C", {}).update(_grupy(propozycja(r), dane["C"]))
    return zm, bledy, pliki, czasy


def _czujka_po_zapisie(pliki: dict, zm: dict) -> str:
    """Pusty napis, gdy czujka wczyta `czujka.toml` po zapisie; inaczej zdanie o błędzie (nic nie zapisuję)."""
    import tomllib

    from czujka import konfiguracja as ck

    if not zm.get("C") or "C" not in pliki:
        return ""
    try:
        ck.sprawdz(tomllib.loads(uz.zloz(Path(pliki["C"]).read_text(encoding="utf-8"), zm["C"])))
    except (OSError, uz.BladZapisu, ck.BladKonfiguracji) as e:
        return f"ustawienia szukania byłyby błędne, czujka by nie wystartowała ({e})"
    return ""


def zapisz(kon, r: dict) -> str:
    """Zapisuje ustawienia z rozmowy; zwraca pusty napis albo zdanie o błędzie (nic nie zapisane)."""
    try:
        zm, bledy, pliki, czasy = zmiany(kon, r)
    except us.BladPliku as e:
        return f"Plik z ustawieniami ma błąd: {e}"
    if bledy:
        return "; ".join(f"{uk.po_nazwie()[n].etykieta if n in uk.po_nazwie() else 'ustawienia'}: {b}" for n, b in bledy.items())
    if brak := brak_fraz(kon, r):
        return BRAK_FRAZ.format(", ".join(NAZWY.get(n, n) for n in brak))
    if blad := _czujka_po_zapisie(pliki, zm):
        return blad
    try:
        uz.zapisz_wiele(pliki, zm, czasy)
    except uz.BladZapisu as e:
        return f"Nic nie zapisałem: {e}"
    return ""


def usuwane(kon, r: dict) -> tuple[list[str], list[str]]:
    """Co zapis usunie z obecnych ustawień (`start_rozmowa_podsumowanie.usuwane`)."""
    from automat import start_rozmowa_podsumowanie as rpo

    return rpo.usuwane(kon, r)


def podsumowanie(kon, r: dict) -> str:
    """Jedna wiadomość z tym, co zapis ustawi i usunie (`start_rozmowa_podsumowanie.podsumowanie`)."""
    from automat import start_rozmowa_podsumowanie as rpo

    return rpo.podsumowanie(kon, r)
