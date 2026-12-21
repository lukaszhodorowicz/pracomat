"""Kandydaci na kanał z lokalnego rekordu i z researchu w teczce."""

import json
import re

from automat import polityka_kanalu, rozstrzygniecia as roz, slad, slad_etapy, teczka, wybor_kanalu
from automat.dopasowanie_kanalu import host, ta_sama_firma, w_domenie
from automat.rozstrzygniecia_kanal import jest_formularzem, portal_dla_adresu

_PRACODAWCA = re.compile(
    r"(?im)^[ \t>*#-]*(?:faktyczny\s+|rzeczywisty\s+|prawdziwy\s+)?pracodawca\s*:\s*([^\n]+)"
    r"|\bhipoteza:\s*([^\n:*]+?)\s+jest\s+(?:faktycznym|rzeczywistym|prawdziwym)\s+pracodawcą\b"
    r"|^[ \t>*#-]*([^\n*:]+?)\s+[–—-]\s+hipoteza\b[^\n*]*"
)
_LINK = re.compile(r'https?://[^\s<>()\]"`]+')
_LIMIT_ODSYLACZY_STRONY = 5


def research(kat):
    """Zwraca firmę i linki z najnowszego researchu teczki."""
    firma, linki, _ = _research(kat)
    return firma, linki


@slad.wezel("Kanał: odczyt researchu")
def _research(kat):
    plik = kat / "research-firmy.md"
    if not plik.is_file():
        plik = max((kat / "_archiwum").glob("*/research-firmy.md"), default=None)
        if plik is None:
            return "", [], ""
    tresc = plik.read_text(encoding="utf-8", errors="replace")
    slad.wejscie({"plik": plik, "treść": tresc})
    pracodawcy = {
        next(g for g in m.groups() if g is not None).strip(" *_.„”"): m.group().strip(" *>#-")
        for m in _PRACODAWCA.finditer(tresc)
    }
    linki = {}
    for link in _LINK.findall(tresc):
        url = link.rstrip(".,;*")
        if host(url) and not w_domenie(host(url), "linkedin.com"):
            linki[url] = None
    firma, powod = next(iter(pracodawcy.items())) if len(pracodawcy) == 1 else ("", "")
    return firma, list(linki), powod


@slad.wezel("Kanał: kandydat")
def _kandydat(wynik, firma, tytul, *, zapisany, pracodawca="", research="", adres_researchu="", otwarte_pytanie=False):
    """Buduje techniczny opis rozbieżności kandydata do śladu i `_surowe/zwiad-kanalu.json`."""
    url = wynik.get("kanal_url") or wynik["adres"]
    firma_strony = wynik.get("firma") or pracodawca
    powody = []
    if host(zapisany) and zapisany != url:
        powody.append(f"Zapisany adres kanału: {zapisany}.")
    if host(zapisany) and adres_researchu and host(adres_researchu) != host(zapisany):
        powody.append(f"Research wskazuje adres w innej domenie: {adres_researchu}.")
    if firma_strony and not ta_sama_firma(firma, firma_strony):
        powody.append(f"Ogłoszenie wskazuje firmę „{firma_strony}”, w ofercie zapisano „{firma}”.")
    if pracodawca and not ta_sama_firma(firma, pracodawca) and ta_sama_firma(firma, firma_strony):
        powody.append(f"Research wskazuje innego pracodawcę: „{pracodawca}”.")
    if wynik.get("powod"):
        powody.append(wynik["powod"])
    if otwarte_pytanie and not powody:
        powody.append("Wybór kanału czeka na decyzję.")
    if not powody:
        return slad_etapy.decyzja(
            {**wynik, **({"z_researchu": True} if research else {})},
            "Brak sprzeczności z firmą i zapisanym adresem",
        )
    if research:
        powody.append(f"Research: {research}")
    return slad_etapy.decyzja({
        **wynik, "kanal_url": None, "adres": url,
        "tytul": wynik.get("tytul") or wynik.get("rola_dopasowana") or tytul,
        "firma": wynik.get("firma") or "", "powod": " ".join(powody),
        "wymaga_potwierdzenia": True, **({"z_researchu": True} if research else {}),
    }, " ".join(powody))


def zmiana_zapisanego(wynik, zapisany, oferta):
    """Dopisuje powód zgody, gdy wynik wskazuje inny adres niż zapisany."""
    if wynik.get("kanal_url") or wynik.get("wymaga_potwierdzenia"):
        return _kandydat(wynik, oferta.get("firma", ""), oferta.get("tytul", ""), zapisany=zapisany)
    return wynik


def _adresy_pytan(pytania):
    """Odtwarza wszystkie adresy z aktualnych pytań, również ze starego formatu."""
    adresy = {}
    for pytanie in pytania:
        lista = pytanie.get("kandydaci") or [{"url": _url_pytania(pytanie), "zrodlo": ["otwarte pytanie"]}]
        for kandydat in lista:
            if host(kandydat["url"]):
                adresy.setdefault(kandydat["url"], []).extend(kandydat["zrodlo"])
    return adresy


@slad.wezel("Kanał: odkrywanie źródeł", pomin=("k",))
def odkryj(k, zapisany, *, tylko_research=False, wlasny=""):
    """Sprawdza znane adresy i wybiera kanał jedną regułą w `wybor_kanalu.wybierz_kanal`."""
    oferta = k.oferta
    firma, tytul, job = (oferta.get(p, "") for p in ("firma", "tytul", "url"))
    slad.wejscie({"oferta": oferta, "zapisany": zapisany, "tylko_research": tylko_research, "własny": wlasny})
    pracodawca, linki, powod_researchu = _research(k.kat)
    if tylko_research and not (pracodawca or linki):
        return {}
    adresy_pytan = _adresy_pytan(roz.otwarte(roz.wczytaj(k.kat), "kanal"))
    zewnetrzny = host(zapisany) and not w_domenie(host(zapisany), "linkedin.com")
    sprawdzone, proby, zrodla_url, odsylacze = {}, [], {}, []
    zgoda = wlasny or wybrany_adres(k)
    prog = polityka_kanalu.prog_pewnosci(k.kon) if k.kon is not None else polityka_kanalu.DOMYSLNE_KANALU["pewnosc_kanalu"]

    def sprawdz(url, szukana_firma):
        if url not in sprawdzone:
            sprawdzone[url] = k.narzedzia.sprawdz_link_kanalu(url, szukana_firma, tytul) or {}
        return sprawdzone[url]

    @slad.wezel("Kanał: ocena źródła kandydata")
    def dodaj(wynik, zrodla, *, url="", powod="", firma_researchu=""):
        adres = wynik.get("kanal_url") or wynik.get("adres") or url
        if not host(adres):
            proby.append(wynik)
            slad.dane({"powód": wynik.get("powod") or "Źródło nie dostarczyło poprawnego adresu", "decyzja": "odrzucony"})
            return
        w_slad = _kandydat(
            {**wynik, "adres": adres}, firma, tytul,
            zapisany=wlasny if wlasny and url == wlasny else zapisany,
            pracodawca=firma_researchu, research=powod, adres_researchu=url if powod else "",
        )
        proba = {**wynik, "adres": adres, **({"z_researchu": True} if powod else {})}
        if url and url != adres and "adres_wejsciowy" not in proba:
            proba["adres_wejsciowy"] = url
        if firma_researchu and not proba.get("firma") and proba.get("kanal_url") and not ta_sama_firma(firma, firma_researchu):
            proba["firma"] = firma_researchu
        if w_slad.get("powod"):
            proba["powod_techniczny"] = w_slad["powod"]
        if not wybor_kanalu.bramka_pewna(proba, firma, tytul, prog):
            proba["powod"] = w_slad.get("powod") or wynik.get("powod") or "Nie potwierdzono ogłoszenia pod tym adresem."
        proby.append(proba)
        for zrodlo in zrodla:
            if zrodlo not in zrodla_url.setdefault(adres, []):
                zrodla_url[adres].append(zrodlo)
        pewna = wybor_kanalu.bramka_pewna(proba, firma, tytul, prog)
        pasuje = wybor_kanalu.rola_zgodna(proba, firma, tytul, pracodawca)
        slad.dane({
            "adres": adres,
            "powód": w_slad.get("powod") or "Adres przeszedł sprawdzenie kanału",
            "decyzja": "przyjęty" if pewna else ("do potwierdzenia" if pasuje else "odrzucony"),
        })
        if pewna and not portal_dla_adresu(adres) and not jest_formularzem(adres, proba):
            for ods in (proba.get("odsylacze_formularzy") or ())[:_LIMIT_ODSYLACZY_STRONY]:
                if host(ods) and ods not in odsylacze:
                    odsylacze.append(ods)

    if zewnetrzny:
        dodaj(sprawdz(zapisany, firma), ["zapisany kanał"], url=zapisany)
    for url in linki:
        dodaj(sprawdz(url, pracodawca or firma), ["research"], url=url,
              powod=powod_researchu or f"link do ogłoszenia {url}", firma_researchu=pracodawca)
    for url in odsylacze[:_LIMIT_ODSYLACZY_STRONY]:
        if url not in sprawdzone:
            dodaj(sprawdz(url, firma), ["strona pracodawcy"], url=url,
                  powod=powod_researchu or f"odsyłacz ze strony pracodawcy {url}")
    for url, zrodla in adresy_pytan.items():
        w = sprawdz(url, firma)
        adres = w.get("kanal_url") or w.get("adres") or url
        brakujace = [z for z in zrodla if z not in {"research", "zapisany kanał"}]
        if brakujace or adres not in zrodla_url:
            dodaj(w, brakujace or ["otwarte pytanie"], url=url)

    if zgoda and zgoda not in sprawdzone and zgoda not in zrodla_url:
        dodaj(sprawdz(zgoda, firma), ["wybrany adres"], url=zgoda)

    brak_dopasowania = not any(
        wybor_kanalu.bramka_pewna(p, firma, tytul, prog) or wybor_kanalu.rola_zgodna(p, firma, tytul, pracodawca)
        for p in proby
    )
    if brak_dopasowania and zewnetrzny and oferta.get("tab") == 624 and w_domenie(host(job), "pracuj.pl"):
        dodaj(sprawdz(job, firma), ["ogłoszenie Pracuj.pl"], url=job)
    if pracodawca and not zrodla_url:
        dodaj(k.narzedzia.zwiad_kanalu(pracodawca, tytul, job) or {}, ["zwiad"],
              powod=powod_researchu, firma_researchu=pracodawca)
    ponow_zwiad = not linki and brak_dopasowania and (
        w_domenie(host(job), "linkedin.com") or "zwiad padł" in (oferta.get("kanal") or "").lower()
    )
    if not tylko_research and (not zrodla_url or ponow_zwiad and not pracodawca):
        w = k.narzedzia.zwiad_kanalu(firma, tytul, job) or {}
        if w.get("url") and not w.get("kanal_url"):
            w = sprawdz(w["url"], firma)
        dodaj(w, ["zwiad"])

    return _wynik_kandydatow(
        proby, firma=firma, tytul=tytul, zapisany=zapisany, zgoda=zgoda,
        zrodla_url=zrodla_url, pracodawca=pracodawca,
        z_researchu=bool(linki or pracodawca), prog_pewnosci=prog,
    )


@slad.wezel("Kanał: zestawienie kandydatów")
def _wynik_kandydatow(
    proby, *, firma, tytul, zapisany, zgoda="", zrodla_url=None, pracodawca="", z_researchu=False, prog_pewnosci=None
):
    return wybor_kanalu.wybierz_kanal(
        proby, firma=firma, tytul=tytul, zapisany=zapisany, zgoda=zgoda,
        zrodla_url=zrodla_url, pracodawca_researchu=pracodawca,
        z_researchu=z_researchu, prog_pewnosci=prog_pewnosci,
    )


def wybrany_adres(k):
    """Odczytuje ostatnią zgodę w dzienniku, również z wcześniejszych wersji potoku."""
    if k.stan is None:
        return ""
    tab, wiersz = k.oferta.get("tab"), k.oferta.get("id")
    for w in reversed(k.stan.decyzje_akcji(roz.AKCJA_DZIENNIKA)):
        if (w.get("tab"), w.get("wiersz")) != (tab, wiersz):
            continue
        try:
            dane = json.loads(w.get("powod") or "{}")
        except ValueError:
            continue
        if isinstance(dane, dict) and dane.get("dzialanie") == "ta_sama_oferta":
            return dane.get("url") or ""
    return ""


def zapisz_zwiad(k, wynik):
    from automat.tryb_strony_html import wyczysc_surowe
    k.dane["zwiad_kanalu"] = wynik
    teczka.zapisz(k.kat, "_surowe/zwiad-kanalu.json", wyczysc_surowe(wynik))


def zapisz_sprzecznosc(k, blad):
    """Sprzeczny link czeka na decyzję, równolegle z przygotowaniem CV."""
    from automat.rozstrzygniecia_kroki import rozstrzygniecie_kanalu

    strona = getattr(blad, "strona", None) or {}
    if not strona.get("kandydaci") and not strona.get("brak_pasujacych") and (
        not strona.get("tytul") or not ("innej" in blad.powod or strona.get("wymaga_potwierdzenia"))
    ):
        return
    lista = roz.wczytaj(k.kat)
    url = blad.url
    otwarte = roz.otwarte(lista, "kanal")
    numery = (m[1] for r in lista if (m := re.fullmatch(r"kanal-(\d+)", r["id"])))
    numer = max(map(int, numery), default=0) + 1
    wpis = rozstrzygniecie_kanalu(k, blad.powod, blad.cytat, strona, url, numer)
    poprzedni = next((r.get("wartosc_wlasne") for r in otwarte if r.get("wartosc_wlasne")), "")
    stare = [r for r in otwarte if _url_pytania(r) != url]
    poprzedni = next((_url_pytania(r) for r in reversed(stare) if _url_pytania(r)), poprzedni)
    if poprzedni and poprzedni != url and strona.get("kandydaci") and not wpis.get("wartosc_wlasne"):
        wpis["wartosc_wlasne"] = poprzedni
        next(o for o in wpis["odpowiedzi"] if o["dzialanie"] == "wlasny_link")["etykieta"] = (
            "Użyj poprzedniego adresu lub wpisz inny"
        )
    pola = ("sporna_rzecz", "z_czym_sie_kloci", "linki", "kandydaci", "wartosc_wlasne")
    if len(otwarte) == 1 and all(otwarte[0].get(p) == wpis.get(p) for p in pola):
        return
    for r in otwarte:
        r.update(odpowiedz="zastąpione", zastosowano=True, zastapione_przez=wpis["id"])
    roz.zapisz(k.kat, lista + [wpis])


def _url_pytania(wpis):
    return (wpis.get("linki") or {}).get("strona", {}).get("url") or ""


@slad_etapy.kontekst("Kanał: ponowienie po researchu")
def ponow_po_researchu(k):
    """Sprawdza kandydatów z nowego researchu i aktualizuje formularz tylko gdy wynik zmienia kanał."""
    brak_linku, biezacy = k.dane.get("brak_linku_wysylki"), k.dane.get("kanal_url", "")
    otwarte_kanal = bool(roz.otwarte(k.kat, "kanal"))
    if not (brak_linku or biezacy or otwarte_kanal):
        return
    zapisany = str(k.oferta.get("kanal_url") or "").strip()
    if not brak_linku:
        zapisany = zapisany or biezacy
    wynik = odkryj(k, zapisany, tylko_research=True, wlasny=k.dane.get("wlasny_kanal_url") or "")
    wybrany = wynik.get("kanal_url") or ""
    if (
        not wynik or (wybrany and wybrany == biezacy and not brak_linku and not otwarte_kanal)
        or (not wybrany and (not wynik.get("z_researchu") or (not brak_linku and not otwarte_kanal)))
    ):
        if wynik.get("proby"):
            teczka.zapisz(k.kat, "_surowe/zwiad-kanalu-po-researchu.json", wynik)
        return
    from automat.kroki_formularz import krok_formularz
    from automat.kroki_kanal import krok_kanal

    k.dane["ponowiony_zwiad"] = wynik
    try:
        krok_kanal(k)
        if not k.dane.get("brak_linku_wysylki") and isinstance(getattr(k.pytania, "lista", None), list):
            k.pytania.lista[:] = [p for p in k.pytania.lista if not p["pytanie"].startswith("Brak linku do wysyłki (")]
        if not k.dane.get("brak_linku_wysylki") or not brak_linku:
            krok_formularz(k)
    finally:
        k.dane.pop("ponowiony_zwiad", None)
