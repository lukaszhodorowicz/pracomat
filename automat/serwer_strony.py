"""Serwer panelu i akcji na ofertach. Ścieżki zaczynają się tokenem, a POST sprawdza znacznik formularza."""

from __future__ import annotations

import datetime
import hmac
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from automat import (
    agent_oferty, agent_propozycje, cv_plik, dane as dane_mod, oferty_fts, api_wysylki as aw, dubel_klik,
    odlozone, odrzuc_modal, odswiez_trasy, oferty_ekran, oferty_magazyn, ponow_triaz_panel, poprawa_cv, potok_w_tle, rama,
    serwer_api, serwer_baza, serwer_fragmenty, serwer_kanal, serwer_klik, serwer_ponow_cv, serwer_styl, serwer_trasy, serwer_wymogi_uzup,
    slad_etapy, stan as st, straznik_krokow, strona, strona_start, strona_ustawienia, weryfikacja_styl as styl, wybor_trybu, wyslane_poczta,
)
from automat.magazyn import ZRODLO_STRONA, BladMagazynu, OdmowaZapisu
from automat.serwer_http import ObslugaHTTP, SerwerPanelu
from automat.serwer_pliki import CSP_TECZKI, TYPY  # noqa: F401 — testy i inne moduły czytają je stąd
from automat.strona_widok import Widok

MAKS_CIALO = 8192
MAKS_ODRZUT = 1_000_000  # tyle bajtów za dużego żądania czytamy do kosza przed odpowiedzią 413
# Jedyny skrypt to `panel.js` z tego serwera (odświeża pasek cyklu i postęp CV); zapytania tylko do tego serwera.
# Obrazy tylko stąd (zdjęcia ekranu z wysyłki), token nie wycieka przez odsyłacz ani ramkę.
CSP_STRONY = ("default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; "
              "font-src 'self'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'self'")

@slad_etapy.klik
def obsluz_klik(
    kon, magazyn, stan: st.Stan, pola: dict, dzis: datetime.date | None = None,
    *, kto: str = ZRODLO_STRONA, uzasadnienie: str = "", sprawdz_znacznik: bool = True, szczegoly_roz: dict | None = None,
) -> tuple:
    """Wykonuje kliknięcie lub decyzję agenta; zwraca (kod HTTP, komunikat). Bez HTTP, żeby dało się to testować."""
    if sprawdz_znacznik and not hmac.compare_digest(pola.get("znacznik", ""), strona.znacznik(kon["strona.token"])):
        return 403, "zły znacznik formularza"
    akcja = pola.get("akcja", "")
    if akcja in serwer_klik.AKCJE_PROPOZYCJI:
        return agent_propozycje.obsluz_klik(kon, magazyn, stan, akcja, pola, dzis=dzis)
    if akcja == serwer_klik.AKCJA_SZUKAJ_TERAZ:
        return serwer_klik.obsluz_szukaj_teraz(kon, stan, kto)
    try:
        tab, wiersz = int(pola.get("tab", "")), int(pola.get("wiersz", ""))
    except ValueError:
        return 400, "zły numer tabeli albo wiersza"
    if tab not in kon.tabele:
        return 400, "tabela spoza konfiguracji"
    if akcja == odlozone.ODLOZ_STARSZE:
        w = Widok(kon, stan, pola["znacznik"])
        if dzis is not None:
            w.dzis_warszawa = dzis
        odlozone.wszystkie_starsze(w)
        return 303, "ok"
    if akcja == odlozone.PRZYWROC:
        if odlozone.Rejestr(stan).zmien(tab, wiersz, False, kto, "Cofnięto odłożenie"):
            return 303, "ok"
        return 409, "oferta nie jest odłożona"
    if odlozone.wpisy(stan).get((tab, wiersz)) and akcja in (*wybor_trybu.AKCJE_PISANIA, *serwer_kanal.AKCJE_PISANIA, serwer_ponow_cv.AKCJA, serwer_klik.AKCJA_WZNOW):
        return 409, "najpierw cofnij odłożenie"
    if akcja == serwer_ponow_cv.AKCJA:
        return serwer_ponow_cv.obsluz(kon, magazyn, stan, tab, wiersz, kto, dzis)
    if akcja == "zapytaj":
        return agent_oferty.klik(kon, stan, tab, wiersz)
    oferta = serwer_klik.znajdz(stan.ostatni_bieg(), tab, wiersz) or stan.aplikacja(tab, wiersz)
    if oferta is None:  # oferta spoza ostatniego biegu: z magazynu, chyba że już wysłana albo odrzucona przez właściciela
        oferta = oferty_magazyn.oferta(kon, tab, wiersz)
        if oferta is not None and oferty_magazyn.zajeta(oferta):
            return 409, f"tej oferty nie można wybrać: {oferty_magazyn.zajeta(oferta).lower()} (status w magazynie)"
    if oferta is None:
        oferta = odlozone.migawki(stan).get((tab, wiersz))
    if oferta is None:
        return 404, "tej oferty nie ma w ostatnim biegu, w stanie automatu ani w magazynie"
    if akcja not in ("napisz", "mimo", "odrzuc", "aktualizuj", styl.AKCJA, serwer_klik.AKCJA_WZNOW, serwer_klik.AKCJA_COFNIJ_ODRZUCENIE, *serwer_klik.AKCJE_ROZSTRZYGNIEC, *serwer_klik.AKCJE_KANALU, *aw.AKCJE):
        return 400, "nieznana akcja"
    if akcja == serwer_klik.AKCJA_ROZSTRZYGNIJ_PYTANIA:
        return serwer_klik.obsluz_rozstrzygnij_pytania(kon, stan, tab, wiersz, pola, oferta, kto=kto, uzasadnienie=uzasadnienie)
    teraz_stan = stan.stan_wiersza(tab, wiersz)
    if teraz_stan in (st.ZWIAD, st.CV_W_TOKU):
        return 409, "oferta jest właśnie w potoku: poczekaj na koniec biegu"
    if akcja == serwer_klik.AKCJA_COFNIJ_ODRZUCENIE:
        return serwer_klik.obsluz_cofnij_odrzucenie(kon, magazyn, stan, tab, wiersz)
    if akcja == serwer_klik.AKCJA_ROZSTRZYGNIJ:
        return wybor_trybu.zapisz_odpowiedz(kon, stan, tab, wiersz, pola, oferta, magazyn=magazyn, dzis=dzis, kto=kto, uzasadnienie=uzasadnienie, szczegoly_roz=szczegoly_roz)
    if akcja == serwer_klik.AKCJA_WZNOW:
        return serwer_klik.obsluz_wznow(kon, stan, tab, wiersz, oferta, magazyn=magazyn, dzis=dzis, kto=kto, uzasadnienie=uzasadnienie)
    if akcja == styl.AKCJA or akcja == poprawa_cv.AKCJA or (akcja == "aktualizuj" and teraz_stan in poprawa_cv.STANY):
        obsluz = serwer_styl.obsluz if akcja == styl.AKCJA else poprawa_cv.obsluz
        return obsluz(kon, stan, tab, wiersz, oferta, kto=kto, uzasadnienie=uzasadnienie)
    if akcja in serwer_klik.AKCJE_KANALU:
        return serwer_klik.obsluz_kanal(kon, stan, akcja, tab, wiersz, pola, oferta, magazyn=magazyn, dzis=dzis, kto=kto, uzasadnienie=uzasadnienie)
    if akcja in aw.AKCJE:  # faza 3: próba, wysyłka, zaliczenie systemu, decyzje przy milczącym agencie
        return aw.obsluz_klik(kon, magazyn, stan, akcja, tab, wiersz, oferta)
    odmowa, powod_dubla = dubel_klik.sprawdz(kon, stan, akcja, tab, wiersz, oferta)  # faza 5: reguła dubli
    if odmowa:
        return odmowa
    do = {"odrzuc": st.ODRZUCONA}.get(akcja, st.WYBRANA)
    if not stan.mozna(tab, wiersz, do):
        return 409, f"przejście ze stanu {stan.stan_wiersza(tab, wiersz)} do {do} jest zabronione"
    if akcja == "odrzuc":
        powod, blad_powodu = (
            ("Nie potwierdzono warunku oferty", "") if pola.get("seria") == "1"
            else odrzuc_modal.wybierz_powod(pola, kon.dane.get("powody_odrzutu"))
        )
        if blad_powodu:
            return 400, blad_powodu
        data = (dzis or datetime.date.today()).isoformat()
        opis_kto = "decyzja właściciela: strona" if kto == ZRODLO_STRONA else f"decyzja {kto}"
        try:
            magazyn.ustaw_status(tab, wiersz, f"ODRZUCONE {data} ({opis_kto}, {powod})", kto)
        except OdmowaZapisu as e:
            return 409, str(e)
        except (BladMagazynu, OSError, ValueError) as e:  # sieć, HTTP, zły JSON
            return 502, f"magazyn nie odpowiada: {e}"
    else:
        if wstrzymanie := wybor_trybu.przy_kliku(kon, magazyn, stan, oferta, tab, wiersz, kto, dzis, uzasadnienie):
            return wstrzymanie
        powod = powod_dubla or ("napisz CV" if akcja == "napisz" else f"mimo to: {oferta.get('powod', '')}")
    if akcja == "odrzuc" and teraz_stan == st.DO_WYSYLKI:
        aw.Wysylki(stan).anuluj_niezaczete(tab, wiersz, "oferta odrzucona na stronie")
    try:
        stan.przejdz(tab, wiersz, do, kto, powod, oferta, uzasadnienie=uzasadnienie)
    except st.PrzejscieZabronione as e:  # drugi klik tej samej oferty między sprawdzeniem a zapisem
        return 409, str(e)
    if do == st.WYBRANA:
        potok_w_tle.uruchom(kon, tab, wiersz)  # pisanie rusza od razu; wynik nie zmienia odpowiedzi
    return 303, "ok"


def zrob_handler(kon, magazyn, tylko_odczyt: bool = False):
    """Klasa obsługi żądań związana z konfiguracją i magazynem."""
    token = kon["strona.token"]
    class Handler(ObslugaHTTP):
        def _stan(self) -> st.Stan:
            return st.Stan(kon["sciezki.stan_db"], kon.poziom, tylko_odczyt=tylko_odczyt, wyniki=kon["sciezki.wyniki"], dane=dane_mod.katalog(kon["sciezki"], kon["sciezki.repo"]))
        def _widok(self, s: st.Stan, aktywna: bool | None = None) -> Widok:
            return Widok(kon, s, strona.znacznik(token), (not tylko_odczyt) if aktywna is None else aktywna)
        def _chce_fragment(self) -> bool:
            return (self.headers.get(serwer_fragmenty.NAGLOWEK) or "").strip() == "1"
        def _adres_ekranu(self) -> str:
            return "__brak__" if (w := self.headers.get(serwer_fragmenty.NAGLOWEK_ADRES)) is None else w
        def _odp_fragment(self, kod: int, html: str, dodatkowe: dict | None = None) -> None:
            self._odpowiedz(kod, html, "text/html; charset=utf-8", {"Content-Security-Policy": CSP_STRONY, **(dodatkowe or {})})
        def _odp_blad(self, kod: int, tresc: str) -> None:
            self._odp_fragment(kod, serwer_fragmenty.komunikat_blad(tresc)) if self._chce_fragment() else self._odpowiedz(kod, tresc)

        def _segmenty(self) -> list | None:
            """Segmenty ścieżki po tokenie albo None, gdy token zły (wtedy 404)."""
            czesci = [c for c in self.path.split("?")[0].split("/") if c]
            return czesci[1:] if czesci and hmac.compare_digest(czesci[0].encode(), token.encode()) else None

        def do_GET(self):
            sciezka = urlsplit(self.path)
            if hmac.compare_digest(sciezka.path.encode(), f"/{token}".encode()):
                return self._odpowiedz(303, "", naglowki={"Location": f"/{token}/"})
            seg = self._segmenty()
            if seg is None:
                return self._odpowiedz(404, "nie ma takiej strony")
            if seg and seg[0] == "teczka":
                return self._plik_teczki(seg[1:], parse_qs(sciezka.query))
            if seg and seg[0] == "api":
                if len(seg) >= 2 and seg[1] == "agent":
                    return serwer_api.agent_api(self, kon, magazyn, "GET", seg, b"", parse_qs(sciezka.query), tylko_odczyt)
                return serwer_api.wysylka(self, kon, magazyn, "GET", seg, b"")
            if zasob := rama.zasob_statyczny(seg):
                return self._odpowiedz(200, zasob[0], zasob[1])
            if seg and seg[0] in odswiez_trasy.SEGMENTY:  # `panel.js` i `fragment/...`: odświeżanie bez przeładowania strony
                s = self._stan()
                try:
                    return self._odpowiedz(*odswiez_trasy.obsluz(Widok(kon, s, strona.znacznik(token), not tylko_odczyt), seg))
                finally:
                    s.zamknij()
            if len(seg) == 4 and seg[:3] == ["start", "6", "plik"]:
                return self._odpowiedz(*serwer_trasy.odpowiedz_harmonogramu(kon, seg[3]))
            s = self._stan()
            try:
                widok = self._widok(s)
                zapytanie = parse_qs(sciezka.query)
                szukanie_na_zywo = self._chce_fragment() and self.headers.get("X-Szukanie-Ofert") == "1"
                if seg == ["oferty"] and not szukanie_na_zywo and (cel := oferty_ekran.cel_szukania(widok, zapytanie)):
                    return self._odpowiedz(303, "", naglowki={"Location": f"/{token}/{cel}"})
                html = serwer_trasy.strona(widok, seg, zapytanie)
            finally:
                s.zamknij()
            if html is None:
                return self._odpowiedz(404, "nie ma takiej strony")
            if self._chce_fragment():
                return self._odp_fragment(200, serwer_fragmenty.fragment_get(seg, html, na_zywo=self.headers.get("X-Odswiez-Panel") == "1"))
            self._odpowiedz(200, html, "text/html; charset=utf-8", {"Content-Security-Policy": CSP_STRONY})
        def _plik_teczki(self, seg: list, zapytanie: dict) -> None:
            if len(seg) == 3:
                seg[2] = unquote(seg[2])
            self._odpowiedz(*serwer_trasy.odpowiedz_teczki(kon["sciezki.wyniki"], seg, zapytanie, self._stan, self._widok, CSP_STRONY))
        def _tresc(self, maks: int = MAKS_CIALO) -> bytes | None:
            return serwer_trasy.czytaj_cialo(self, maks, MAKS_ODRZUT)

        def do_POST(self):
            seg = self._segmenty()
            cialo = self._tresc(serwer_baza.limit_tresci(seg, MAKS_CIALO))
            if cialo is None:
                return self._odpowiedz(413, "za duże albo błędne żądanie")
            if seg and seg[0] == "api":
                if len(seg) >= 2 and seg[1] == "agent":
                    return serwer_api.agent_api(self, kon, magazyn, "POST", seg, cialo, parse_qs(urlsplit(self.path).query), tylko_odczyt)
                if not tylko_odczyt:
                    return serwer_api.wysylka(self, kon, magazyn, "POST", seg, cialo)
            if seg and seg[0] == "ustawienia":
                return self._ustawienia_post(seg[1:], cialo)
            if seg and seg[0] == "start" and not serwer_baza.czy_baza(seg):
                return self._ustawienia_post(seg[1:], cialo, strona_start)
            if seg in (["agent-oferty"], ["agent-katalogu"]):
                return serwer_api.rozmowa_o_ofercie(
                    self, kon, token, cialo, tylko_odczyt, katalog=seg == ["agent-katalogu"]
                )
            if seg == ["ponow-triaz"]:
                return ponow_triaz_panel.obsluz_post(self, kon, token, cialo, tylko_odczyt)
            if seg == [serwer_wymogi_uzup.TRASA]:
                return serwer_wymogi_uzup.obsluz_post(self, kon, magazyn, token, cialo, tylko_odczyt)
            wyslane_trasy = (["wyslane", "stan"], ["wyslane", "sprawdz-poczte"])
            if seg not in (["klik"], *wyslane_trasy) and not serwer_baza.czy_baza(seg):
                return self._odpowiedz(404, "nie ma takiej strony")
            if tylko_odczyt:
                return self._odp_blad(403, "tryb --na-sucho: zapis wyłączony")
            parametry = parse_qs(cialo.decode("utf-8", "replace"), keep_blank_values=seg == ["baza", "formularze"])
            pola = {k: v[0] for k, v in parametry.items()}
            if seg not in (["klik"], *wyslane_trasy):
                return self._baza(seg, pola)
            frag, s, wyslane = self._chce_fragment(), self._stan(), seg in wyslane_trasy
            try:
                kod, komunikat, cel = wyslane_poczta.obsluz_wyslane_post(kon, s, seg, pola) if wyslane else (*obsluz_klik(kon, magazyn, s, pola), "")
                cel = serwer_klik.adres_po_kliku(pola) if (kod == 303 and not wyslane) else cel
                adres_f = cel if (wyslane and self._adres_ekranu() == "__brak__") else self._adres_ekranu()
                if kod == 303 and komunikat == wybor_trybu.PYTANIE:
                    if frag:
                        return self._odp_fragment(*serwer_fragmenty.fragment_pytania_o_tryb(self._widok(s), pola))
                    cel = serwer_klik.adres_po_kliku({**pola, "akcja": "napisz", "seria": ""})
                html_frag = wyslane_poczta.fragment_po_akcji(self._widok(s), seg, pola, adres_f) if frag and kod == 303 else ""
            except Exception as e:  # noqa: BLE001  # każde żądanie dostaje odpowiedź, nie zerwane połączenie
                kod, komunikat, html_frag = 500, f"błąd serwera: {type(e).__name__}", ""
            finally:
                s.zamknij()
            if frag:
                return self._odp_fragment(200, html_frag, {} if wyslane else serwer_klik.naglowki_po_kliku(pola, adres_f)) if kod == 303 else self._odp_blad(kod, komunikat)
            self._odpowiedz(303, "", naglowki={"Location": f"/{token}/{cel}"}) if kod == 303 else self._odpowiedz(kod, komunikat)

        def _ustawienia_post(self, seg: list, cialo: bytes, modul=strona_ustawienia) -> None:
            """Zapis zakładki ustawień albo kroku kreatora (`obsluz_post` modułu): 303 po zapisie, 400 i 409 z formularzem."""
            if tylko_odczyt:
                return self._odp_blad(403, "tryb --na-sucho: zapis wyłączony")
            frag = self._chce_fragment()
            pole_auto = (self.headers.get(serwer_fragmenty.NAGLOWEK_POLE) or "").strip()
            if modul is strona_ustawienia and seg == ["modele"] and self.headers.get_content_type() == "multipart/form-data":
                return self._odp_blad(400, "Logowanie do ChatGPT odbywa się kodem w Ustawienia → Modele.")
            pola = cv_plik.pola_formularza(self.headers.get("Content-Type", ""), cialo)  # także plik CV z kroku 5 (multipart)
            s = self._stan()
            try:
                w = self._widok(s, True)
                if modul is strona_ustawienia:
                    o = modul.obsluz_post(w, seg, pola, fragment=frag, pole_auto=pole_auto)
                else:
                    o = modul.obsluz_post(w, seg, pola)
                if frag and modul is strona_start:
                    return self._odp_fragment(*serwer_fragmenty.fragment_po_starcie(w, seg, o))
            except Exception as e:  # noqa: BLE001  # każde żądanie dostaje odpowiedź
                return self._odp_blad(500, f"błąd serwera: {type(e).__name__}")
            finally:
                s.zamknij()
            if o.location:
                return self._odpowiedz(303, "", naglowki={"Location": o.location})
            if o.html:
                return self._odp_fragment(o.kod, o.tresc)
            self._odpowiedz(o.kod, o.tresc)

        def _baza(self, seg: list, pola: dict) -> None:
            """POST bazy faktów (wyciąg z CV, zapis, popraw, usuń, dodaj); logika w `serwer_baza.py`."""
            frag, s = self._chce_fragment(), self._stan()
            try:
                w = self._widok(s)
                kod, tresc, adres = serwer_baza.obsluz(kon, s, seg, pola, w=w)
                if frag:
                    return self._odp_fragment(*serwer_fragmenty.fragment_po_bazie(w, seg, pola, kod, tresc, adres, self._adres_ekranu()))
                if seg == ["start", "5"] and kod == 400 and not pola.get("tekst", "").strip():
                    return self._odp_fragment(kod, serwer_baza.formularz_z_bledem_cv(w, tresc))
            except Exception as e:  # noqa: BLE001  # każde żądanie dostaje odpowiedź
                return self._odp_blad(500, f"błąd serwera: {type(e).__name__}")
            finally:
                s.zamknij()
            if kod == 303:
                return self._odpowiedz(303, "", naglowki={"Location": f"/{token}/{adres}"})
            if kod == 200 or (kod == 409 and tresc.lstrip().startswith("<!DOCTYPE html>")):
                return self._odp_fragment(kod, tresc)
            self._odpowiedz(kod, tresc)

    return Handler

def zrob_serwer(kon, magazyn, tylko_odczyt: bool = False) -> ThreadingHTTPServer:
    """Serwer na adresie i porcie z konfiguracji (`tylko_odczyt`: --na-sucho, bez zapisu)."""
    if not tylko_odczyt:
        oferty_fts.przygotuj_plik(kon)
    adres = kon["strona.bind"], int(kon["strona.port"])
    return SerwerPanelu(adres, zrob_handler(kon, magazyn, tylko_odczyt), nadzor_krokow=None if tylko_odczyt else lambda: straznik_krokow.sprawdz_plik(kon))
