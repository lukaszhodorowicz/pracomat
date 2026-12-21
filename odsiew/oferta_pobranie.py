"""Pobranie danych ogłoszenia w kroku 0 odsiewu: jedna droga na źródło oferty (wzór: prototyp etapu 1, `pobieranie.py`).

`pobierz(wiersz, ...)` zwraca `(metoda, znaków strony, surowe dane, błąd)` jak prototyp. Ze strony brany jest tylko
blok schema.org JobPosting, nigdy cały tekst strony. LinkedIn, Himalayas i RemoteRocketship nie są pobierane ponownie:
rekord powstaje z kolumn zapisanych przez czujkę. Każdy wyjątek albo odmowa źródła daje zapis z bazy z powodem
(„Baza cv-match (pobranie nieudane: …)”), a bieg idzie dalej; brak pobrania nie zmienia statusu ani triażu,
a oferta z takim zapisem i krótkim opisem wraca do pobrania w następnym biegu (`opisy_nowe.do_ponowienia`).
`rekord` przepisuje wynik na 21 pól jednego formatu (`oferta_format.ujednolic`), `wpis` składa zapis do magazynu z wymaganiami
z pól portalu odczytanych z tej samej odpowiedzi (`oferta_wymagania`).
"""

from __future__ import annotations

import json

from automat import slad

from czujka.http import AGENT_CZUJKI, Http
from czujka.posrednik import posrednik_dla_adresu
from czujka.zrodla.workingnomads import URL as WN_API
from odsiew import opisy_bin
from odsiew.oferta_adresy_pola import pola_adresow
from odsiew.oferta_format import czysc_html, ujednolic
from odsiew.oferta_jobposting import jobposting
from odsiew.oferta_rekord import (
    METODA_NIEUDANE, POLE_OFERTA_POLA, kolumny_wiersza, spakuj_pola, surowe_z_kolumn, zapis_z_bazy,
    zapisane_pola, zrodlo_wiersza,
)
from odsiew.oferta_wymagania import KLUCZ_BLEDU, opis_bledu, pola_strony, pola_wymagan

WEZEL = "Oferta: pobranie danych ogłoszenia"
NOFLUFF_API = "https://nofluffjobs.com/api/posting/"
METODA_STRONA = "Strona (tylko blok JobPosting schema.org)"
METODA_LINKEDIN = "LinkedIn: kontener opisu ogłoszenia (show-more-less-html) i kryteria"
METODA_WN = "Working Nomads: API ogłoszenia (pole description i pola oferty)"
METODA_HIMALAYAS = ("Baza cv-match: pole description z API Himalayas zapisane przez czujkę "
                    "(strona nie ma bloku JobPosting)")
METODA_RRS = "Baza cv-match: opis i pola zapisane przez czujkę, bez ponownego pobrania"
METODA_KOLUMNY = "Baza cv-match: opis i pola zapisane przez czujkę (źródło bez pobrania szczegółów)"
METODA_NOFLUFF = "NoFluffJobs: opis z API ogłoszenia (dłuższy, jak dotąd), pola z bloku JobPosting strony"
METODA_REMOTEOK = "RemoteOK: opis z listy zapisany przez czujkę (dłuższy, jak dotąd), pola z bloku JobPosting strony"


def zrodlo(wiersz) -> str:
    """Nazwa źródła bez przedrostka `czujka:`; bez kolumny `zrodlo` nazwa portalu z domeny adresu."""
    return zrodlo_wiersza(wiersz)


def strona_dla_zrodla(zr: str):
    """Transport HTML dla źródła: pracuj.pl przez `opisy.pobierz_strone` (FlareSolverr), inne przez `fetch_txt`."""
    if zr == "pracuj":
        from odsiew import opisy

        return opisy.pobierz_strone
    return opisy_bin.D.fetch_txt


def _api_wn(ladunek: dict):
    """Odpowiedź API Working Nomads na zapytanie (POST JSON) przez pośrednika portalu z czujka.toml."""
    http = Http(odstep_s=0)
    http.ustaw_posrednika(posrednik_dla_adresu(WN_API))
    return http.json(WN_API, dane_json=ladunek, naglowki={"User-Agent": AGENT_CZUJKI})


class _Droga:
    """Drogi pobrania jednej oferty; `strona(url)` daje HTML albo None (atrapa w testach).

    `pola` zbiera dane pól wymagań z tej samej odpowiedzi (albo `KLUCZ_BLEDU` z powodem ich braku); `pobierz`
    dołącza je do surowych danych także wtedy, gdy dalsza część drogi się nie udała.
    """

    def __init__(self, kol, strona, dociagacz, min_opis):
        self.kol, self.strona = kol, strona
        self.dociagacz, self.min_opis = dociagacz, min_opis
        self.pola = {}

    def _html(self):
        html = self.strona(self.kol["url"])
        if not html:
            raise ValueError("strona nie pobrana")
        return html

    def _blok(self, html=None):
        html = self._html() if html is None else html
        jp = jobposting(html)
        if not jp:
            raise ValueError("na stronie nie ma bloku JobPosting")
        return html, jp

    def strona_z_blokiem(self):
        try:  # blok JobPosting jest tu jedynym polem wymagań: jego brak to pole niedostępne
            html, jp = self._blok()
        except Exception as e:
            self.pola[KLUCZ_BLEDU] = opis_bledu(e)
            raise
        return METODA_STRONA, len(html), {"jobposting": jp}

    def pracuj(self):
        html = self._html()
        try:
            sekcje = opisy_bin.D.ekstr_pracuj(html, wymagaj_sekcji=True)
        except ValueError as e:
            sekcje = ""
            self.pola = {KLUCZ_BLEDU: opis_bledu(e)}
        else:
            self.pola = {"pracuj_sekcje": sekcje}
        html, jp = self._blok(html)
        return METODA_STRONA, len(html), {"jobposting": jp, "pracuj_sekcje": sekcje}

    def justjoin(self):
        html = self._html()
        self.pola = pola_strony(zrodlo(self.kol), html)
        html, jp = self._blok(html)
        return METODA_STRONA, len(html), {"jobposting": jp}

    def nofluffjobs(self):
        slug = self.kol["job_id"].split("_", 1)[1] if "_" in self.kol["job_id"] else ""
        if not slug:
            raise ValueError("brak numeru oferty NoFluffJobs w Job ID")
        api = opisy_bin.D.fetch_json(NOFLUFF_API + slug)
        if not isinstance(api, dict) or not api:
            raise ValueError("API NoFluffJobs nie zwróciło oferty")
        if api.get("error"):
            raise ValueError(f"API NoFluffJobs: {api['error']}")
        wymagania = api.get("requirements") or {}
        if isinstance(wymagania, dict):
            self.pola = {"nofluff_wymagania": {k: wymagania.get(k) or [] for k in ("musts", "nices")}}
        else:
            self.pola = {KLUCZ_BLEDU: "TypeError: pole requirements w API NoFluffJobs musi być obiektem"}
        html, jp = self._blok()
        return METODA_NOFLUFF, len(html), {
            "jobposting": jp, "opis_dluzszy": opisy_bin.D.ekstr_nofluff(api, min_opis=self.min_opis)}

    def remoteok(self):
        _, dl, surowe = self.strona_z_blokiem()
        return METODA_REMOTEOK, dl, {**surowe, "opis_dluzszy": self.kol["opis"]}

    def workingnomads(self):
        numer = self.kol["job_id"].split("_", 1)[1] if "_" in self.kol["job_id"] else ""
        if not numer:
            raise ValueError("brak numeru oferty Working Nomads w Job ID")
        r = _api_wn({"query": {"ids": {"values": [numer]}}})
        trafienia = (r or {}).get("hits", {}).get("hits", [])
        dane = trafienia[0].get("_source") if trafienia else None
        if not isinstance(dane, dict) or not dane:
            raise ValueError("API Working Nomads nie zwróciło oferty")
        return METODA_WN, 0, {"workingnomads": dane}

    def linkedin(self):
        surowe = surowe_z_kolumn(self.kol)
        dl = 0
        if not surowe["linkedin"]["opis"].strip():
            if self.dociagacz is None:
                raise ValueError("brak opisu w bazie, dociąganie z LinkedIna wyłączone")
            opis, info, dl = self.dociagacz.opis_z_dlugoscia({"Job URL": self.kol["url"], "Job ID": self.kol["job_id"]})
            if not opis:
                raise ValueError(info if opis is None else "na stronie LinkedIn nie ma kontenera opisu")
            surowe["linkedin"]["opis"] = opis
        return METODA_LINKEDIN, dl, surowe

    def himalayas(self):
        return METODA_HIMALAYAS, 0, zapis_z_bazy(self.kol)

    def remoterocketship(self):
        if not self.kol["opis"].strip():
            return self.strona_z_blokiem()
        return METODA_RRS, 0, zapis_z_bazy(self.kol)

    def z_kolumn(self):
        return METODA_KOLUMNY, 0, zapis_z_bazy(self.kol)


DROGI = {
    "linkedin": _Droga.linkedin, "pracuj": _Droga.pracuj, "justjoin": _Droga.justjoin, "rocketjobs": _Droga.justjoin,
    "nofluffjobs": _Droga.nofluffjobs, "remoteok": _Droga.remoteok, "jobicy": _Droga.strona_z_blokiem,
    "workingnomads": _Droga.workingnomads, "himalayas": _Droga.himalayas, "remoterocketship": _Droga.remoterocketship,
}  # fmt: skip  pozostałe źródła (weworkremotely, euremotejobs, n8n_zlecenia i nieznane): rekord z kolumn


def pobierz(wiersz, *, strona=None, dociagacz=None, min_opis: int = 0):
    """(metoda, znaków strony, surowe dane, błąd) dla oferty z wiersza magazynu albo odsiewu; bez wyjątków.

    `strona(url)` pobiera HTML (domyślnie `strona_dla_zrodla`: pracuj.pl przez `opisy.pobierz_strone`/FlareSolverr,
    pozostałe źródła stron przez zwykłe HTTP z pośrednikiem portalu), `dociagacz` (opisy_linkedin.Dociagacz)
    dociąga pusty opis LinkedIna, `min_opis` to próg zapasowej ekstrakcji NoFluffJobs.
    """
    wynik, _ = pobierz_i_zloz_wpis(wiersz, strona=strona, dociagacz=dociagacz, min_opis=min_opis)
    return wynik


def pobierz_i_zloz_wpis(wiersz, *, strona=None, dociagacz=None, min_opis: int = 0, uzupelnij_z_kolumn=None):
    """Zwraca wynik pobrania i gotowy wpis, stosując zapis z bazy również przy błędzie składania.

    W kroku 0 źródła oparte wyłącznie na kolumnach mogą skorzystać z uzupełnienia opisu przed zapisem.
    """
    kol = kolumny_wiersza(wiersz)
    zr = zrodlo(kol)
    with slad.obserwacja(WEZEL, {"adres": kol["url"], "źródło": zr}) as w:
        dl = 0
        droga = _Droga(kol, strona if strona is not None else strona_dla_zrodla(zr), dociagacz, min_opis)
        zachowaj = None
        try:
            metoda, dl, surowe = DROGI.get(zr, _Droga.z_kolumn)(droga)
            if metoda == METODA_KOLUMNY and uzupelnij_z_kolumn is not None:
                zachowaj = zapisane_pola(wiersz)
                surowe.update(uzupelnij_z_kolumn())
            wynik = (metoda, dl, {**surowe, **droga.pola}, None)
            patch = wpis(kol, wynik, zachowaj=zachowaj)
        except Exception as e:  # noqa: BLE001 — każda odmowa źródła idzie do zapisu z bazy, bieg trwa (prototyp)
            blad = f"{type(e).__name__}: {str(e)[:200]}"
            wynik = (f"{METODA_NIEUDANE} {blad})", dl, {**zapis_z_bazy(kol), **droga.pola}, blad)
            patch = wpis(kol, wynik, zachowaj=zachowaj)
        if w is not None:
            w.wyjscie = slad.migawka(dict(zip(("metoda", "znaków strony", "surowe dane", "błąd"), wynik)))
            if wynik[3]:
                slad.ostrzezenie()
    return wynik, patch


def rekord(wiersz, wynik) -> dict:
    """Rekord 21 pól jednego formatu z wyniku `pobierz`; `opis_dluzszy` (NoFluffJobs, RemoteOK) zastępuje opis źródła."""
    metoda, _, surowe, _ = wynik
    kol = kolumny_wiersza(wiersz)
    kol["zrodlo"] = zrodlo(kol)
    if "opis_dociagniety" in surowe:
        # Z tej drogi aktualizujemy opis i dowody adresowe. Inne pola pochodzą z bazy.
        return ujednolic(kol, metoda, {"baza": {**surowe["baza"], "opis": surowe["opis_dociagniety"]}})[1]
    return ujednolic(kol, metoda, surowe, surowe.get("opis_dluzszy"))[1]


def wpis(wiersz, wynik, *, zachowaj=None) -> dict:
    """Zapis do magazynu: czysty opis i pola etapu 1, wraz z adresami i wymaganiami."""
    r = rekord(wiersz, wynik)
    surowe = wynik[2]
    rekord_adresow = r
    if surowe.get("opis_dluzszy") is not None and "jobposting" in surowe:
        # NoFluffJobs i RemoteOK zachowują dłuższy opis w bazie. Kontekst adresu pochodzi z bloku ogłoszenia.
        rekord_adresow = {**r, "opis": czysc_html(surowe["jobposting"].get("description"))}
    adresy, _ = pola_adresow(rekord_adresow, surowe)
    if zachowaj is not None:
        pola = json.dumps({**zachowaj, **adresy, "metoda_pobrania": wynik[0]}, ensure_ascii=False)
    else:
        r.update(adresy)
        r.update(pola_wymagan(r, surowe, wynik[3]))
        pola = spakuj_pola(r)
    return {"id": wiersz["id"], "Job Description": r["opis"], POLE_OFERTA_POLA: pola}
