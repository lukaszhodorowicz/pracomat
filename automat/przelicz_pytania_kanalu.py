"""Przeliczanie otwartych pytań kanału według nowej reguły wyboru adresu wysyłki.

Domyślnie tylko wypisuje tabelę wyników; z `--zapisz` zamyka zbędne pytania przez
`rozstrzygniecia.odpowiedz` (`ta_sama_oferta`, kto=`automat`) i skraca pozostałe do <= 3 adresów.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

from automat import kanal_zrodla, konfiguracja, polityka_kanalu, rozstrzygniecia as roz, stan as st, teczka
from automat import pracuj_aplikacja as pa, wybor_kanalu, wybor_trybu
from automat.dopasowanie_kanalu import host
from automat.rozstrzygniecia_kanal import nazwa_dla_czlowieka, opis_zmiany_adresu
from automat.rozstrzygniecia_kroki import rozstrzygniecie_kanalu

_STANY_KONCOWE = {st.WYSLANA, st.WYSLANA_NIEPOTW, st.ODRZUCONA, st.POMINIETA}


def _czytaj_json(sciezka: Path) -> dict:
    if not sciezka.is_file():
        return {}
    try:
        dane = json.loads(sciezka.read_text(encoding="utf-8"))
        return dane if isinstance(dane, dict) else {}
    except (OSError, ValueError):
        return {}


def _proby_z_teczki(kat: Path, otwarte: list[dict]) -> tuple[list[dict], dict[str, list[str]], bool]:
    zwiad = _czytaj_json(kat / "_surowe" / "zwiad-kanalu.json") or _czytaj_json(
        kat / "_surowe" / "zwiad-kanalu-po-researchu.json"
    )
    proby = list(zwiad.get("proby") or [])
    zrodla_url: dict[str, list[str]] = {}
    for pyt in otwarte:
        for c in pyt.get("kandydaci") or ():
            u = str(c.get("url") or "").strip()
            if u:
                zrodla_url[u] = list(c.get("zrodlo") or ["otwarte pytanie"])
    if not proby and zwiad.get("adres"):
        proby = [zwiad]
    if not proby:
        for pyt in otwarte:
            for c in pyt.get("kandydaci") or ():
                if c.get("url"):
                    proby.append({"adres": c["url"], "powod": c.get("powod") or ""})
            if not proby and (u := ((pyt.get("linki") or {}).get("strona") or {}).get("url")):
                str_ = (pyt.get("linki") or {}).get("strona") or {}
                proby.append({"adres": u, "tytul": str_.get("tytul") or "", "firma": str_.get("firma") or "",
                              "powod": ((pyt.get("z_czym_sie_kloci") or {}).get("cytat_strony") or "")})
    return proby, zrodla_url, bool(zwiad.get("z_researchu"))


def _odswiez_pliki_teczki(kat: Path, url: str, wynik: dict | None = None) -> None:
    znak = teczka.czytaj_znacznik(kat)
    zmiana_znaku = False
    dane = znak.get("dane_biegu")
    if isinstance(dane, dict):
        dane["kanal_url"] = url
        dane.pop("brak_linku_wysylki", None)
        zmiana_znaku = True
    pyt_lista = znak.get("pytania_lista")
    if isinstance(pyt_lista, list):
        nowe_pyt = [p for p in pyt_lista if not str((p or {}).get("pytanie") or "").startswith("Brak linku do wysyłki (")]
        if len(nowe_pyt) != len(pyt_lista):
            znak["pytania_lista"] = nowe_pyt
            zmiana_znaku = True
            pyt = teczka.Pytania(kat)
            pyt.lista = nowe_pyt
            pyt.zapisz()
    if zmiana_znaku:
        teczka.zapisz(kat, "_automat.json", znak)
    system = pa.nazwa_systemu(((wynik or {}).get("zwiad_api") or {}).get("system") or (wynik or {}).get("ats") or host(url))
    for nazwa, klucz in (("formularz.json", "adres"), ("do-wysylki.json", "kanal_url")):
        plik = kat / nazwa
        if not plik.is_file():
            continue
        dane_p = _czytaj_json(plik)
        if dane_p:
            dane_p[klucz] = url
            dane_p.pop("brak_linku_wysylki", None)
            if nazwa == "formularz.json" and dane_p.get("system") == "brak formularza" and system:
                dane_p["system"] = system
            teczka.zapisz(kat, nazwa, dane_p)


def _zamknij_zbedne(stan: st.Stan, kat: Path, tab: int, wiersz: int, oferta: dict, otwarte: list[dict],
                    wynik: dict, zapisany: str, app: dict | None) -> bool:
    wybrany = wynik["kanal_url"]
    if zapisany and zapisany != wybrany:
        dlaczego = str(wynik.get("powod_wyboru") or "lepszy potwierdzony adres oferty").strip()
        powod = opis_zmiany_adresu(zapisany, wybrany, dlaczego)
    else:
        powod = f"Automat przyjął potwierdzony adres wysyłki ({host(wybrany)})."

    lista = roz.wczytaj(kat)
    po_id = {r["id"]: r for r in lista}
    wybory: dict[str, tuple[str, str]] = {}
    zmiana_opcji = False
    for r_otw in otwarte:
        r = po_id[r_otw["id"]]
        opcje = r.setdefault("odpowiedzi", [])
        pasujaca = next(
            (o for o in opcje if o.get("dzialanie", "").startswith("ta_sama_oferta") and o.get("wartosc") == wybrany),
            None,
        )
        if pasujaca is None:
            pasujaca = next((o for o in opcje if o.get("dzialanie") == "ta_sama_oferta"), None)
            if pasujaca is not None:
                pasujaca["wartosc"] = wybrany
            else:
                pasujaca = {
                    "dzialanie": "ta_sama_oferta",
                    "etykieta": f"{nazwa_dla_czlowieka(wybrany, wynik)} ({host(wybrany)})",
                    "skutek": "Potwierdzasz ten adres — potok ruszy dalej.",
                    "wartosc": wybrany,
                }
                opcje.insert(0, pasujaca)
            zmiana_opcji = True
        wybory[r["id"]] = (pasujaca["dzialanie"], "")
    if zmiana_opcji:
        roz.zapisz(kat, lista)

    roz.odpowiedz(stan, kat, tab, wiersz, wybory, kto="automat", uzasadnienie=powod)
    if zapisany and zapisany != wybrany:
        teraz = stan.stan_wiersza(tab, wiersz)
        stan.dziennik("zmiana-kanalu", tab, wiersz, teraz, teraz, powod, "automat")
    znak = teczka.czytaj_znacznik(kat)
    if znak.get("wstrzymany_krok") != "kanal":
        roz.oznacz_zastosowane(kat, list(wybory))
    _odswiez_pliki_teczki(kat, wybrany, wynik)

    if not roz.otwarte(kat, wstrzymuje=True):
        if app and wybor_trybu.pominieta_z_powodu_trybu(kat, app):
            return False
        if stan.mozna(tab, wiersz, st.WYBRANA):
            stan.przejdz(tab, wiersz, st.WYBRANA, "automat", f"rozstrzygnięto: {len(wybory)}", oferta, uzasadnienie=powod)
            return True
    return False


def _skroc_pytanie(kat: Path, oferta: dict, otwarte: list[dict], wynik: dict) -> None:
    lista = roz.wczytaj(kat)
    po_id = {r["id"]: r for r in lista}
    glowne = po_id[otwarte[-1]["id"]]
    kandydaci = wynik.get("kandydaci") or []
    powod = (
        wynik.get("powod_ekranu") or "Wybrany wcześniej adres nie został potwierdzony."
        if wynik.get("wybrany_niepotwierdzony")
        else (
            "kanał: zwiad znalazł niepewny adres"
            if kandydaci else (wynik.get("powod_ekranu") or "kanał: firma i tytuł niepotwierdzone na stronie docelowej")
        )
    )
    nowe = rozstrzygniecie_kanalu(
        SimpleNamespace(oferta=oferta), powod, wynik.get("powod") or powod, wynik, wynik.get("adres") or "",
    )
    for pole in ("sporna_rzecz", "z_czym_sie_kloci", "odpowiedzi", "linki"):
        glowne[pole] = nowe[pole]
    if nowe.get("kandydaci"):
        glowne["kandydaci"] = nowe["kandydaci"]
    else:
        glowne.pop("kandydaci", None)
    if nowe.get("wartosc_wlasne"):
        glowne["wartosc_wlasne"] = nowe["wartosc_wlasne"]
    for r_stare in otwarte[:-1]:
        po_id[r_stare["id"]].update(odpowiedz="zastąpione", zastosowano=True, kto="automat", zastapione_przez=glowne["id"])
    roz.zapisz(kat, lista)


def przelicz(stan: st.Stan, wyniki: Path, *, zapisz: bool = False, prog_pewnosci: float | None = None) -> list[dict]:
    """Ocenia wszystkie otwarte pytania kanału; z `zapisz=True` zamyka zbędne i skraca pozostałe."""
    raport = []
    for (tab, wiersz), kat in sorted(teczka.indeks(wyniki).items()):
        otwarte = roz.otwarte(kat, "kanal")
        if not otwarte:
            continue
        app = stan.aplikacja(tab, wiersz)
        if app and app.get("stan") in _STANY_KONCOWE:
            continue
        wiersz_dane = _czytaj_json(kat / "_surowe" / "wiersz-baserow.json")
        oferta = {
            "tab": tab, "id": wiersz,
            "firma": str(wiersz_dane.get("firma") or (app or {}).get("firma") or "").strip(),
            "tytul": str(wiersz_dane.get("tytul") or (app or {}).get("tytul") or "").strip(),
            "url": str(wiersz_dane.get("url") or (app or {}).get("url") or "").strip(),
            "kanal_url": str(wiersz_dane.get("kanal_url") or "").strip(),
        }
        zapisany = oferta["kanal_url"]
        adresow_dzis = len(otwarte[-1].get("kandydaci") or [])
        proby, zrodla_url, z_res = _proby_z_teczki(kat, otwarte)
        pracodawca = kanal_zrodla.research(kat)[0]
        zgoda = stan.wlasny_kanal_url(tab, wiersz) or kanal_zrodla.wybrany_adres(SimpleNamespace(stan=stan, oferta=oferta))
        wynik = wybor_kanalu.wybierz_kanal(
            proby, firma=oferta["firma"], tytul=oferta["tytul"], zapisany=zapisany, zgoda=zgoda,
            zrodla_url=zrodla_url, pracodawca_researchu=pracodawca, z_researchu=z_res, prog_pewnosci=prog_pewnosci,
        )
        wybrany = wynik.get("kanal_url") or ""
        wrocila = False
        if wybrany:
            et = "zapisany adres" if wybrany == zapisany else nazwa_dla_czlowieka(wybrany, wynik)
            opis = f"przyjęty: {et} ({host(wybrany)})"
            if zapisz:
                wrocila = _zamknij_zbedne(stan, kat, tab, wiersz, oferta, otwarte, wynik, zapisany, app)
        else:
            nowi = wynik.get("kandydaci") or []
            if nowi:
                domenki = ", ".join(c["domena"] for c in nowi)
                slowo = "adres" if len(nowi) == 1 else "adresy"
                opis = f"pytanie: {len(nowi)} {slowo} ({domenki})"
            else:
                opis = "pytanie: bez listy (0 adresów)"
            if zapisz:
                _skroc_pytanie(kat, oferta, otwarte, wynik)
        raport.append({
            "oferta": f"{tab}/{wiersz}",
            "tab": tab,
            "wiersz": wiersz,
            "adresow_dzis": adresow_dzis,
            "wynik": opis,
            "zamkniete": bool(wybrany),
            "wybrany_url": wybrany,
            "adresow_po": 0 if wybrany else len(wynik.get("kandydaci") or []),
            "wrocila_do_potoku": wrocila,
        })
    return raport


def formatuj_tabele(raport: list[dict]) -> str:
    """Czytelna tabela bez nazw firm: oferta, adresów dziś, wynik nowej reguły."""
    if not raport:
        return "Brak otwartych pytań kanału."
    nag = ("Oferta", "Adresów dziś", "Wynik nowej reguły")
    wiersze = [(r["oferta"], str(r["adresow_dzis"]), r["wynik"]) for r in raport]
    szer = [max(len(nag[i]), *(len(w[i]) for w in wiersze)) for i in range(3)]
    linie = [
        f"{nag[0]:<{szer[0]}} | {nag[1]:>{szer[1]}} | {nag[2]}",
        f"{'-' * szer[0]}-+-{'-' * szer[1]}-+-{'-' * szer[2]}",
        *(f"{w[0]:<{szer[0]}} | {w[1]:>{szer[1]}} | {w[2]}" for w in wiersze),
    ]
    zam = sum(1 for r in raport if r["zamkniete"])
    zost = len(raport) - zam
    linie.append(f"\nRazem: {len(raport)} (zamknięte/do zamknięcia: {zam}, zostają pytania: {zost})")
    return "\n".join(linie)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", help="plik automat.toml")
    ap.add_argument("--zapisz", action="store_true", help="zapisz zamknięcia zbędnych pytań i skrócenie pozostałych")
    a = ap.parse_args(argv)
    try:
        config = konfiguracja.sciezka_pliku(a.config)
        kon = konfiguracja.wczytaj(str(config))
    except konfiguracja.BladKonfiguracji as e:
        print(f"BŁĄD KONFIGURACJI: {e}", file=sys.stderr)
        return 2
    sc = kon["sciezki"]
    wyniki = Path(sc["wyniki"]).expanduser()
    stan = st.Stan(sc["stan_db"], kon.poziom, tylko_odczyt=not a.zapisz)
    try:
        prog = polityka_kanalu.prog_pewnosci(kon)
        raport = przelicz(stan, wyniki, zapisz=a.zapisz, prog_pewnosci=prog)
        print(formatuj_tabele(raport))
    finally:
        stan.zamknij()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
