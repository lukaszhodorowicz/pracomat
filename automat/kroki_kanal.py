"""Krok kanału (bramka 0.5 skilla `dopasuj-cv`): adres aplikowania, firma i tytuł na stronie docelowej, kraj.

Każdy automatycznie wybrany kanał przechodzi sprawdzenie HTML. API dostarcza metadane formularza.
"""

from __future__ import annotations

from automat import kanal_zrodla, migracja_kanalu, slad, slad_etapy
from automat import kroki_kanal_tryb as kanal_tryb, rozstrzygniecia as roz
from automat import pamiec_tablic, polityka_kanalu, pracuj_aplikacja as pa, teczka
from automat.kroki_bramki import Kontekst, Zatrzymanie, sprawdz_zywotnosc_ogloszenia
from automat.rozstrzygniecia_kanal import opis_zmiany_adresu
from automat.tryb_strony_html import wyczysc_surowe


class _NiezgodnoscKanalu(Zatrzymanie):
    """Niezgodność lub brak potwierdzenia strony docelowej: po ewentualnym obejściu pracuj.pl staje się rozstrzygnięciem."""

    def __init__(self, powod: str, cytat: str, strona: dict, url: str):
        super().__init__(powod, cytat)
        self.strona, self.url = strona, url


def _kraj(k: Kontekst, lokalizacje: list) -> None:
    """Zdanie wykluczające Polskę z cytatem zatrzymuje; brak Polski w lokalizacjach to flaga."""
    pomin = k.dane.get("pomin_kontrole") or set()
    opis = k.dane.get("opis") or ""
    zasady = polityka_kanalu.zasady_potoku(k.kon)
    kraj = zasady.kraj
    for ograniczenie in zasady.ograniczenia:
        for m in ograniczenie.finditer(opis):
            region = next((g for g in m.groups() if g), m.group())
            if not zasady.dopuszcza(region):
                a = max(0, m.start() - 60)
                cytat = opis[a : m.end() + 60].strip()
                if "kanal:kraj" in pomin:
                    k.pytania.dodaj(f"0.5 osiągalność z {kraj}", "Pominięto kontrolę kraju decyzją użytkownika.", cytat)
                    break
                raise Zatrzymanie(
                    f"kraj: ogłoszenie wyklucza kandydata z {kraj}",
                    cytat,
                )
    if zasady.pytaj and lokalizacje and not any(
        zasady.dopuszcza(x) or "remote" in x.lower() for x in lokalizacje
    ):
        k.pytania.dodaj(
            f"0.5 osiągalność z {kraj}",
            f"Strona pracodawcy nie potwierdza dostępności z {kraj}; brak zdania wykluczającego (NIEJASNE).",
            "lokalizacje: " + ", ".join(lokalizacje),
        )


def sprawdz_kraj(k: Kontekst) -> None:
    """Wykonuje kontrolę kraju i lokalizacji strony docelowej dla bieżącego kontekstu."""
    lok = k.dane.get("lokalizacje_strony")
    if lok is None and isinstance(k.dane.get("zwiad"), dict):
        lok = k.dane["zwiad"].get("lokalizacje")
    _kraj(k, list(lok or []))


def _czy_potwierdzony_kanal(k: Kontekst, url: str) -> bool:
    return bool(url and url == kanal_zrodla.wybrany_adres(k))


def _platny(k, url):
    opis = k.oferta.get("kanal") or ""
    zasady = polityka_kanalu.zasady_potoku(k.kon)
    if zasady.platny(url, opis) and "kanal:platny" not in (
        k.dane.get("pomin_kontrole") or set()
    ):
        raise Zatrzymanie("kanał płatny", f"{opis} {url}".strip())


@slad.wezel("Kanał: decyzja o adresie", pomin=("k",))
def _wynik_adresu(k, wynik):
    adres = wynik.get("adres") or ""
    slad.wejscie({"wynik": wynik, "własny_adres": k.dane.get("wlasny_kanal_url"),
                  "pominięte_kontrole": k.dane.get("pomin_kontrole")})
    if url := wynik.get("kanal_url"):
        return url
    if (
        adres and not wynik.get("kandydaci") and not wynik.get("wybrany_niepotwierdzony")
        and not wynik.get("brak_pasujacych") and wynik.get("wymaga_potwierdzenia")
        and (adres == k.dane.get("wlasny_kanal_url") or _czy_potwierdzony_kanal(k, adres))
    ):
        return adres
    api = wynik.get("zwiad_api") or {}
    # Zachowaj zatrzymanie dla braku karty w API bez dowodu z HTML ani researchu.
    if (not wynik.get("wybrany_niepotwierdzony")
            and api.get("na_liscie") is False and not (wynik.get("tytul") or wynik.get("z_researchu"))
            and len(wynik.get("kandydaci") or []) < 2):
        if "kanal:brak_w_api" not in (k.dane.get("pomin_kontrole") or set()):
            raise Zatrzymanie("kanał: ogłoszenia nie ma w publicznym API systemu (możliwe, że wygasło)", adres)
        k.pytania.dodaj("0.5 kanał", "Pominięto brak ogłoszenia w API decyzją użytkownika.", adres)
    powod = wynik.get("powod") or ""
    if wynik.get("kandydaci"):
        opis = wynik.get("rodzaj_niezgodnosci") or (
            wynik.get("powod_ekranu") if wynik.get("wybrany_niepotwierdzony") else "kanał: zwiad znalazł niepewny adres"
        )
        if not any(c["pasuje"] for c in wynik["kandydaci"]):
            opis = wynik.get("rodzaj_niezgodnosci") or (
                "kanał prowadzi do innej oferty lub firmy" if wynik.get("tytul")
                else "kanał: firma i tytuł niepotwierdzone na stronie docelowej"
            )
        raise _NiezgodnoscKanalu(opis, powod, wynik, adres)
    if wynik.get("wybrany_niepotwierdzony"):
        raise _NiezgodnoscKanalu(
            wynik.get("powod_ekranu") or "Wybrany wcześniej adres nie został potwierdzony.", powod, wynik, adres
        )
    if adres and wynik.get("tytul"):
        opis = "kanał: zwiad znalazł niepewny adres" if wynik.get("wymaga_potwierdzenia") else (
            wynik.get("rodzaj_niezgodnosci") or "kanał prowadzi do innej oferty lub firmy"
        )
        raise _NiezgodnoscKanalu(opis, powod, wynik, adres)
    if adres:
        raise _NiezgodnoscKanalu("kanał: firma i tytuł niepotwierdzone na stronie docelowej", powod, wynik, adres)
    raise Zatrzymanie("kanał: brak darmowej ścieżki aplikowania", powod or k.oferta.get("kanal") or "zwiad bez wyniku")


def _sprawdz(k, url):
    return k.narzedzia.sprawdz_link_kanalu(url, k.oferta.get("firma", ""), k.oferta.get("tytul", "")) or {}


@slad.wezel("Kanał: adres z oferty", pomin=("k",))
def _adres(k: Kontekst) -> str:
    wlasny = str(k.dane.get("wlasny_kanal_url") or "").strip()
    zapisany = str(k.oferta.get("kanal_url") or "").strip()
    slad.wejscie({"własny": wlasny, "zapisany": zapisany, "ponowiony": k.dane.get("ponowiony_zwiad") is not None})
    _platny(k, wlasny or zapisany)
    wynik = k.dane.get("ponowiony_zwiad")
    if wynik is None:
        wynik = kanal_zrodla.odkryj(k, zapisany, wlasny=wlasny)
    kanal_zrodla.zapisz_zwiad(k, wynik)
    url = _wynik_adresu(k, wynik)
    _platny(k, url)
    return url


@slad_etapy.kontekst("Kanał: zapis adresu")
def _zapisz_kanal(k, url, odkrycie, *, poprzedni: str = ""):
    zw = odkrycie.get("zwiad_api") or k.narzedzia.zwiad_api(url)
    wlasny = str(k.dane.get("wlasny_kanal_url") or "").strip()
    zmiana = ""
    if poprzedni and poprzedni != url and url != wlasny and not _czy_potwierdzony_kanal(k, url):
        dlaczego = str(odkrycie.get("powod_wyboru") or "lepszy potwierdzony adres oferty").strip()
        zmiana = opis_zmiany_adresu(poprzedni, url, dlaczego)
        odkrycie = {**odkrycie, "zmiana_adresu": zmiana}
        tab, wiersz = k.oferta.get("tab"), k.oferta.get("id")
        if k.stan is not None and tab and wiersz:
            teraz = k.stan.stan_wiersza(tab, wiersz)
            k.stan.dziennik("zmiana-kanalu", tab, wiersz, teraz, teraz, zmiana, "automat")
    k.dane.update(kanal_url=url, zwiad=zw)
    wlasciciel = url == wlasny or _czy_potwierdzony_kanal(k, url)
    if not pamiec_tablic.kanal_posrednika(k.oferta.get("kanal")):  # kanał pośrednika nie jest tablicą firmy
        pamiec_tablic.zapamietaj_z_potoku(k.kon, k.oferta.get("firma", ""), url, "właściciel" if wlasciciel else "potok")
    system = (zw or {}).get("system") or (pa.SYSTEM if pa.czy_pracuj(url) else pa.nazwa_systemu(odkrycie.get("ats")))
    if system:
        k.dane["system_kanalu"] = system
    else:
        k.dane.pop("system_kanalu", None)
    k.dane["lokalizacje_strony"] = (zw or {}).get("lokalizacje") or odkrycie.get("lokalizacje") or []
    teczka.zapisz(k.kat, "_surowe/kanal.json", {"url": url, "kanal": k.oferta.get("kanal", ""),
                                                "zwiad_api": zw, "strona": wyczysc_surowe(odkrycie)})
    lista = roz.wczytaj(k.kat)
    otwarte = roz.otwarte(lista, "kanal")
    if otwarte:
        for r in otwarte:
            r.update(odpowiedz="zastąpione", zastosowano=True, kto="automat", zastapione_przez="automat")
            if zmiana:
                r["uzasadnienie"] = zmiana
        roz.zapisz(k.kat, lista)
    k.dane["_tryb_kanalu"] = (url, odkrycie, zw)  # odczyt trybu po bloku braku linku: jego wynik nie jest brakiem linku


def _pracuj(k: Kontekst, blad: Zatrzymanie) -> None:
    """Sprawdza ogłoszenie Pracuj.pl z tabeli 624 i wymaga zgody na zastąpienie zapisanego kanału."""
    job = k.oferta.get("url", "").strip()
    if (
        k.oferta.get("tab") != 624
        or not pa.czy_pracuj(job)
        or job == k.dane.get("kanal_url")
        or k.dane.get("wlasny_kanal_url")
        or kanal_zrodla.wybrany_adres(k)
        or (getattr(blad, "strona", None) or {}).get("tytul")
        or (getattr(blad, "strona", None) or {}).get("kandydaci")
        or (getattr(blad, "strona", None) or {}).get("brak_pasujacych")
    ):
        raise blad
    zapisany = str(k.oferta.get("kanal_url") or "").strip()
    wynik = kanal_zrodla.zmiana_zapisanego(_sprawdz(k, job), zapisany, k.oferta)
    kanal_zrodla.zapisz_zwiad(k, wynik)
    url = _wynik_adresu(k, wynik)
    _zapisz_kanal(k, url, wynik)
    k.pytania.dodaj("0.5 kanał", f"Kanał URL z odsiewu odpadł ({blad.powod}); kanałem jest ogłoszenie pracuj.pl.",
                    f"{blad.cytat[:200]} → {job}")


@slad_etapy.kontekst("Kanał: zapis braku linku")
def _bez_linku(k: Kontekst, blad: Zatrzymanie) -> None:
    """Zapisuje powód braku linku do wysyłki i przechodzi dalej z adresem ogłoszenia (pisanie nie czeka na link)."""
    job = str(k.oferta.get("url") or "").strip()
    strona = getattr(blad, "strona", None) if isinstance(getattr(blad, "strona", None), dict) else {}
    info = {
        "powod": blad.powod, "szczegol": blad.cytat, "url": str(getattr(blad, "url", "") or "").strip(),
        "strona_tytul": str(strona.get("tytul") or "").strip(),
        "strona_firma": str(strona.get("firma") or strona.get("tablica") or strona.get("system") or "").strip(),
    }
    k.dane.update(brak_linku_wysylki=info, kanal_url=job, zwiad=None)
    k.dane.pop("system_kanalu", None)
    k.dane.pop("lokalizacje_strony", None)
    if not (k.kat / "_surowe" / "kanal.json").is_file():
        teczka.zapisz(k.kat, "_surowe/kanal.json", {"url": info["url"], "kanal": k.oferta.get("kanal", ""), "brak_linku_wysylki": info})
    k.pytania.dodaj("0.5 kanał", f"Brak linku do wysyłki ({blad.powod}); pisanie idzie z adresem ogłoszenia, wysyłka czeka na link.", blad.cytat or job)


def krok_kanal(k: Kontekst) -> None:
    """Bramka 0.5: adres, firma i tytuł na stronie docelowej, kraj; brak lub niezgodność formularza nie wstrzymuje pisania."""
    mial_brak = bool(k.dane.get("brak_linku_wysylki"))
    poprzedni = str(
        (k.oferta.get("kanal_url") if mial_brak else (k.dane.get("kanal_url") or k.oferta.get("kanal_url"))) or ""
    ).strip()
    for klucz in ("lokalizacje_strony", "zwiad_kanalu", "brak_linku_wysylki", "_tryb_kanalu"):
        k.dane.pop(klucz, None)
    if ref := migracja_kanalu.powtorka_oferty(k.oferta):
        raise Zatrzymanie(f"powtórka oferty {ref}", str(k.oferta.get("ocena") or k.oferta.get("kanal") or ""))
    try:
        url = _adres(k)
        odkrycie = k.dane.get("zwiad_kanalu") or {}
        pewnosc = odkrycie.get("pewnosc_dopasowania")
        niepewny = odkrycie.get("zyje") == "NIEPEWNE" or (isinstance(pewnosc, (int, float)) and pewnosc < polityka_kanalu.prog_pewnosci(k.kon))
        if niepewny and not _czy_potwierdzony_kanal(k, url) and url != str(k.dane.get("wlasny_kanal_url") or "").strip():
            strona = {**odkrycie, "tytul": odkrycie.get("tytul") or odkrycie.get("rola_dopasowana"),
                      "wymaga_potwierdzenia": True}
            raise _NiezgodnoscKanalu("kanał: zwiad znalazł niepewny adres", "Znalazłem tę stronę, sprawdź ją", strona, url)
        _zapisz_kanal(k, url, odkrycie, poprzedni=poprzedni)
    except Zatrzymanie as e:
        if e.powod == "kanał płatny":
            raise
        try:
            _pracuj(k, e)
        except Zatrzymanie as err:
            if err.powod.startswith("kanał: ogłoszenia nie ma w publicznym API"):
                sprawdz_zywotnosc_ogloszenia(k)
                raise
            _bez_linku(k, err)
            kanal_zrodla.zapisz_sprzecznosc(k, err)
    try:
        sprawdz_kraj(k)
    finally:
        tryb_kanalu = k.dane.pop("_tryb_kanalu", None)
    if tryb_kanalu:
        kanal_tryb.sprawdz(k, *tryb_kanalu)
