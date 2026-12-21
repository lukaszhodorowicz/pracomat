"""Testy uzupełniania kompetencji z tabeli wymogów oferty (cv-match-217, punkty 1–10).

Wszystkie testy logiki działają w procesie testu na zmyślonych danych (bez prawdziwego serwera i modelu):
1. Przycisk „+ Uzupełnij” wyłącznie przy „!” i „✕” (brak przy „✓”, „−”, bez ocen, po wysłaniu).
2. Dane wiersza i podpowiedzi (maks. 3, bez sekcji gdy brak, nazwy koszyków z `koszyki.json`).
3. Kontrakt stylów rozmycia tła (z-index nad menu bocznym, WebKit `-webkit-backdrop-filter`).
4. Zaznaczone podpowiedzi: zero zapisu do bazy, ocena ze wskazanymi zdaniami.
5. Własne zdanie: podgląd etapem `baza_odpowiedz` z kontrolą `blad_tresci`, fallback przy błędzie modelu,
   zapis dopiero po zgodzie (ze źródłem: oferta i data) do bazy I koszyka, podwójny klik = jeden fakt,
   anulowanie nic nie zapisuje.
6. „Nie mam tego”: zapis granicy jak „nie”, notka z „Cofnij”, ukrycie „+ Uzupełnij” w innych ofertach,
   automat o niego nie pyta, „Cofnij” przywraca przycisk.
7. Wyniki oceny: zmiana procentu i komunikatu „Dopasowanie X% → Y%”, brak zmiany znaku
   („Zapisane w bazie, ale to nadal część wymogu” + „+ Dopisz więcej”), błąd modelu (fakt zostaje,
   komunikat o następnym cyklu).
8. Propagacja wyniku na inne oferty z tym samym brzmieniem (numery/liczba, brak wzmianki gdy brak innych).
9. Przekroczenie progu -> wejście do kolejki przez `wybor.wybierz` bez zlecania pisania; przy napisanym CV
   działa pasek nowych faktów i przycisk poprawy CV.
10. Znaku nie da się ustawić ręcznie; zły znacznik żądania i tryb tylko do odczytu dają 403.
"""

from __future__ import annotations

import datetime
import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urlencode

import pytest

import pomoc

from automat import (
    baza_czytaj as bc,
    baza_koszyki as bk,
    baza_koszyki_zdania as bkz,
    ocena_pytania as op,
    oferta_ekran,
    oferta_rozstrzygniecia as oroz,
    oferta_wymogi as ow,
    oferta_wymogi_uzup as owu,
    serwer_wymogi_uzup as swu,
    stan as st,
    strona,
    teczka,
    wybor,
)
from automat.dopasowanie_wymogow import BRAK, CZESCIOWE, MOCNE, NIE_DOTYCZY, policz
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok
from odsiew import dopasowanie_magazyn as dm

TOKEN = "tajny-token-uzupelnij-217"
DZIS = datetime.date(2026, 12, 15)


class _BramaKoszykow:
    """Atrapa bramy modelu przypisująca każde nowe zdanie do pierwszego koszyka tematycznego."""

    class BladModelu(Exception):
        pass

    def __init__(self, *, blad: str = "") -> None:
        self.blad = blad
        self.wywolania = 0

    def zapytaj(self, etap, system, tresc, model, limit, prob=2, **kw):
        self.wywolania += 1
        if self.blad:
            raise self.BladModelu(self.blad)
        import re

        numery = [int(m) for m in re.findall(r"(?:^|\n)\s*\[?(\d+)[.\]:\s]", tresc)]
        nr = numery[-1] if numery else 1
        if "osiągnięc" in system.lower() or "osiagniec" in system.lower() or '"koszyk"' in system:
            return json.dumps({"koszyk": "Analityka produktu", "zdania": []}), {}
        return json.dumps({
            "zdania": [{
                "nr": nr,
                "najlepszy_koszyk": 1,
                "pewnosc": 9,
                "dopisane": True,
                "powod": "Pasuje do koszyka.",
            }]
        }), {}


class _BramaOceny:
    """Atrapa bramy dla `odsiew.ocena_wymogu.ocen_jeden_wymog`."""

    def __init__(self, ocena: str = MOCNE, *, blad: str = "") -> None:
        self.ocena = ocena
        self.blad = blad
        self.wywolania: list[dict] = []

    def zapytaj_model(self, system, tresc, *, model="", wysilek=None, prob=2, rodzaj="", log=None, timeout=600, system_staly=()):
        self.wywolania.append({"system": system, "tresc": tresc, "system_staly": system_staly})
        if self.blad:
            raise RuntimeError(self.blad)
        import re

        m_nr = re.search(r'"nr"\s*:\s*(\d+)', tresc)
        nr_wym = int(m_nr.group(1)) if m_nr else 1
        zdania_nry = [int(x) for x in re.findall(r"^\[(\d+)\b", "\n".join(system_staly), re.M)]
        wybrane = zdania_nry[-1:] if zdania_nry else []
        return json.dumps({"wyniki": [{"nr": nr_wym, "ocena": self.ocena, "zdania": wybrane}]})


class _BramaOdpowiedzi:
    """Atrapa bramy dla etapu `baza_odpowiedz`."""

    class BladModelu(Exception):
        pass

    def __init__(self, tresc: str = "", *, blad: str = "") -> None:
        self.tresc = tresc
        self.blad = blad
        self.wywolania = 0

    def zapytaj(self, etap, system, tresc, model, limit, prob=2, **kw):
        self.wywolania += 1
        if self.blad:
            raise self.BladModelu(self.blad)
        return json.dumps({"tresc": self.tresc, "znacznik": "", "zastepuje": None}), {}


class _Swiat:
    """Zmyślone środowisko testowe z bazą faktów, ułożonymi koszykami i magazynem SQLite."""

    def __init__(self, tmp_path: Path) -> None:
        self.kat = tmp_path
        self.dane = tmp_path / "dane"
        self._zbuduj_baze_i_koszyki()
        self.kon = pomoc.kon(2)
        self.kon.dane["strona"]["token"] = TOKEN
        self.kon.dane["sciezki"]["stan_db"] = str(tmp_path / "stan.db")
        self.kon.dane["sciezki"]["wyniki"] = str(tmp_path / "wyniki")
        self.kon.dane["sciezki"]["dane"] = str(self.dane)
        self.kon.dane["magazyn"] = "sqlite"
        self.kon.dane["sqlite"] = {"plik": str(tmp_path / "oferty.db"), "tabele": [625]}
        self.kon.dane["progi_kolejki"] = [80, 65]
        self.kon.dane["okno_dni"] = 7
        (tmp_path / "wyniki").mkdir(exist_ok=True)
        self.zn = strona.znacznik(TOKEN)
        self.s = st.Stan(self.kon["sciezki"]["stan_db"], 2)
        self.mag = MagazynSqlite(self.kon)

    def _zbuduj_baze_i_koszyki(self) -> None:
        baza = self.dane / "baza-nowa"
        (baza / "00-rdzen").mkdir(parents=True)
        (baza / "10-umiejetnosci").mkdir(parents=True)
        (baza / "00-rdzen" / "profil.md").write_text(
            "# Profil\n\n## Doświadczenie\n\n"
            "- Prowadził badania użyteczności aplikacji webowych _(potw. 2026-11-01, CV)_.\n",
            encoding="utf-8",
        )
        (baza / "10-umiejetnosci" / "eksperymenty.md").write_text(
            "# Eksperymenty\n\n## Testy\n\n"
            "- **Testy A/B strony sprzedażowej** — dwa warianty nagłówka i ceny _(potw. 2026-11-01, CV)_.\n"
            "- **Eksperymenty z cennikiem** — porównanie trzech układów przez cztery tygodnie _(potw. 2026-11-01, CV)_.\n",
            encoding="utf-8",
        )
        (baza / "00-rdzen" / "swiadome-braki.md").write_text("# Świadome braki\n", encoding="utf-8")
        zdania = bkz.zdania(self.dane)
        koszyki_kat = self.dane / "koszyki"
        koszyki_kat.mkdir(parents=True)
        bk.zapisz(koszyki_kat / "zdania.json", zdania)
        wynik = {
            "koszyki": [
                {"nr": 1, "rodzaj": "tematyczny", "nazwa": "Analityka produktu", "opis": "Testy i metryki", "zdania": [z["nr"] for z in zdania]},
                {"nr": 2, "rodzaj": "doswiadczenie", "nazwa": "Doświadczenie", "opis": "", "zdania": []},
                {"nr": 3, "rodzaj": "wyksztalcenie", "nazwa": "Wykształcenie", "opis": "", "zdania": []},
                {"nr": 4, "rodzaj": "osiagniecia", "nazwa": "Osiągnięcia", "opis": "", "zdania": [], "z_koszykow": {}},
            ],
            "bez_koszyka": [],
            "maks_nr": max(z["nr"] for z in zdania),
        }
        wynik["skrot_zdan"] = bk.odcisk(wynik)
        bk.zapisz(koszyki_kat / "koszyki.json", wynik)
        bk.zapisz(koszyki_kat / "stan.json", {"stan": "gotowe", "krok": "K9"})
        self.zdania_startowe = zdania

    def zamknij(self) -> None:
        self.s.zamknij()
        self.mag.zamknij()

    def dodaj_oferte(
        self,
        nr_id: int,
        *,
        firma: str = "Koszykometr",
        tytul: str = "Senior Product Designer",
        status: str = "",
        triaz: str = "KANDYDAT",
        oceny: dict[int, tuple[str, str, list[dict]]] | None = None,
        wymogi_lista: list[dict] | None = None,
    ) -> dict:
        lista = wymogi_lista or [
            {"typ": "kluczowy", "tekst": "Badania użyteczności z użytkownikami"},
            {"typ": "kluczowy", "tekst": "Testy A/B w e-commerce"},
            {"typ": "mile_widziany", "tekst": "Znajomość SQL i zapytań analitycznych"},
            {"typ": "mile_widziany", "tekst": "Praca w kulturze feedbacku"},
        ]
        if oceny is None:
            podp = [
                {"nr": z["nr"], "klucz": z["klucz"], "tekst": z["tekst"], "koszyk": "Analityka produktu"}
                for z in self.zdania_startowe[:2]
            ]
            oceny = {
                1: (MOCNE, "01-analityka-produktu.json", []),
                2: (CZESCIOWE, "01-analityka-produktu.json", podp),
                3: (BRAK, "01-analityka-produktu.json", []),
                4: (NIE_DOTYCZY, "", []),
            }
        pozycje = [
            {"nr": nr, "ocena": z, "koszyk": k, **({"podpowiedzi": p} if p else {})}
            for nr, (z, k, p) in oceny.items()
        ]
        policzone = policz(lista, pozycje)
        dop = dm.wynik_oceny(lista, {**policzone, "oceny": pozycje}, "w1", "model-test")
        wymogi_json = json.dumps(
            {
                "stan": "ok",
                "kluczowe": [w["tekst"] for w in lista if w["typ"] == "kluczowy"],
                "mile_widziane": [w["tekst"] for w in lista if w["typ"] != "kluczowy"],
            },
            ensure_ascii=False,
        )
        ocena_txt = dm.tekst_oceny(dop)
        wpis = {
            "tab": 625,
            "id": nr_id,
            "tytul": tytul,
            "firma": firma,
            "lokalizacja": "Zdalnie",
            "work_mode": "Zdalnie",
            "salary": "18 000 – 24 000 zł",
            "employment_type": "B2B",
            "pobrano": "2026-12-15T08:00:00+01:00",
            "posted": "2026-12-15",
            "url": f"https://example.test/oferta-{nr_id}",
            "kanal_url": f"https://jobs.lever.co/koszykometr/{nr_id}",
            "triaz": triaz,
            "ocena": ocena_txt,
            "powod_odsiewu": "Dobre dopasowanie.",
            "opis": "Projektowanie produktu i testy A/B.",
            "status": "",
        }
        self.mag.wstaw(625, [wpis], zachowaj_id=True)
        self.mag.zapisz_odsiew(625, [{
            "id": nr_id,
            "Wymogi": wymogi_json,
            "Dopasowanie wymogów": json.dumps(dop, ensure_ascii=False),
            "Ocena wstępna": ocena_txt,
            "Powód odsiewu": "Dobre dopasowanie.",
        }])
        if status:
            self.mag._zapisz_status(625, nr_id, status, "test")
        return self.mag.wiersz(625, nr_id)


class _AtrapaHandlera:
    """Minimalna atrapa HTTP handlera do bezpośredniego testowania `serwer_wymogi_uzup.obsluz_post`."""

    def __init__(self, sw: _Swiat) -> None:
        self._sw = sw
        self.kod = 0
        self.tresc = ""
        self.typ = ""

    def _stan(self):
        return st.Stan(self._sw.kon["sciezki.stan_db"], 2)

    def _widok(self, s):
        return Widok(self._sw.kon, s, self._sw.zn, True)

    def _odpowiedz(self, kod, tresc, typ="text/plain; charset=utf-8", naglowki=None):
        self.kod = kod
        self.tresc = tresc
        self.typ = typ


def _wiersz_po_tekscie(html: str, fragment: str) -> str:
    import re

    for tr in re.findall(r'<tr class="wymog[^"]*".*?</tr>', html, re.S):
        if fragment in tr:
            return tr
    raise AssertionError(f"brak wiersza z {fragment!r}")


def test_1_przycisk_uzupelnij_tylko_przy_warn_i_fail_nie_po_wyslaniu(tmp_path: Path):
    sw = _Swiat(tmp_path)
    try:
        sw.dodaj_oferte(101)
        w = Widok(sw.kon, sw.s, sw.zn, True)
        html = oferta_ekran.strona_oferta(w, 625, 101)
        assert html is not None
        # ✓ i − bez przycisku
        assert "+ Uzupełnij" not in _wiersz_po_tekscie(html, "Badania użyteczności")
        assert "+ Uzupełnij" not in _wiersz_po_tekscie(html, "Praca w kulturze feedbacku")
        # ! i ✕ mają przycisk „+ Uzupełnij”
        assert "+ Uzupełnij" in _wiersz_po_tekscie(html, "Testy A/B w e-commerce")
        assert "+ Uzupełnij" in _wiersz_po_tekscie(html, "Znajomość SQL")
        assert html.count("+ Uzupełnij") == 2

        # Po wysłaniu zgłoszenia (status WYSŁANE w magazynie oraz stan WYSLANA w stan.db) nie ma przycisku
        sw.dodaj_oferte(102, status="WYSŁANE 2026-12-15")
        html_wys_mag = oferta_ekran.strona_oferta(w, 625, 102)
        assert "+ Uzupełnij" not in html_wys_mag

        sw.dodaj_oferte(103)
        o103 = {"tab": 625, "id": 103, "firma": "Koszykometr", "tytul": "Designer", "url": "https://example.test/103"}
        for cel in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE, st.DO_WYSYLKI, st.W_WYSYLCE, st.WYSLANA):
            sw.s.przejdz(625, 103, cel, "automat", "test", o103)
        html_wys_stan = oferta_ekran.strona_oferta(w, 625, 103)
        assert "+ Uzupełnij" not in html_wys_stan

        # Oferta bez ocen (tylko wymogi) nie ma przycisku
        sw.mag.wstaw(625, [{
            "tab": 625, "id": 104, "tytul": "Rola bez oceny", "firma": "Firma", "triaz": "KANDYDAT",
            "ocena": "", "status": "", "url": "https://example.test/104",
        }], zachowaj_id=True)
        sw.mag.zapisz_odsiew(625, [{
            "id": 104,
            "Wymogi": json.dumps({"stan": "ok", "kluczowe": ["Testy A/B"], "mile_widziane": []}),
        }])
        html_bez = oferta_ekran.strona_oferta(w, 625, 104)
        assert "+ Uzupełnij" not in html_bez
    finally:
        sw.zamknij()


def test_2_dane_panelu_maks_3_podpowiedzi_i_nazwa_koszyka(tmp_path: Path):
    sw = _Swiat(tmp_path)
    try:
        cztery_podp = [
            {"nr": i, "klucz": f"k{i}", "tekst": f"**Fakt {i}** — opis {i}", "koszyk": "Analityka produktu"}
            for i in range(1, 5)
        ]
        sw.dodaj_oferte(110, oceny={
            1: (MOCNE, "01-analityka-produktu.json", []),
            2: (CZESCIOWE, "01-analityka-produktu.json", cztery_podp),
            3: (BRAK, "01-analityka-produktu.json", []),
            4: (NIE_DOTYCZY, "", []),
        })
        w = Widok(sw.kon, sw.s, sw.zn, True)
        html = oferta_ekran.strona_oferta(w, 625, 110)
        # Nazwa koszyka rozwiązana z `01-analityka-produktu.json` na „Analityka produktu”
        assert "Analityka produktu" in html
        assert "01-analityka-produktu.json" not in _wiersz_po_tekscie(html, "Testy A/B w e-commerce")
        # Podpowiedzi ucięte do maks. 3
        import html as html_mod
        import re

        m = re.search(r'data-uzup-wiersz="([^"]+)"', _wiersz_po_tekscie(html, "Testy A/B w e-commerce"))
        assert m is not None
        dane_w = json.loads(html_mod.unescape(m.group(1)))
        assert len(dane_w["podpowiedzi"]) == 3
        assert dane_w["koszyk"] == "Analityka produktu"
        # Wiersz bez podpowiedzi ma pustą listę
        m_brak = re.search(r'data-uzup-wiersz="([^"]+)"', _wiersz_po_tekscie(html, "Znajomość SQL"))
        assert m_brak is not None
        dane_brak = json.loads(html_mod.unescape(m_brak.group(1)))
        assert dane_brak["podpowiedzi"] == []
    finally:
        sw.zamknij()


def test_3_css_rozmycie_nad_menu_i_webkit_oraz_js_w_paczce():
    from automat import odswiez, rama

    css = rama.OFERTA_CSS
    assert ".uzup-tlo" in css
    assert "backdrop-filter:blur(3px)" in css.replace(" ", "")
    assert "-webkit-backdrop-filter:blur(3px)" in css.replace(" ", "")
    assert "z-index:80" in css.replace(" ", "")
    assert "z-index:81" in css.replace(" ", "")
    assert "uzup-skupienie" in css
    assert "panel_wymogi_uzup" in odswiez.SKRYPT or "data-uzup-otworz" in odswiez.SKRYPT


def test_4_zaznaczone_podpowiedzi_bez_zapisu_do_bazy_ocenia_ze_wskazanymi_zdaniami(tmp_path: Path):
    sw = _Swiat(tmp_path)
    try:
        sw.dodaj_oferte(120)
        wpisy_przed = bc.wpisy(sw.dane)
        brama = _BramaOceny(MOCNE)
        klucz_wybrany = sw.zdania_startowe[1]["klucz"]

        wynik = owu.zapisz_i_ocen(
            sw.kon, sw.s, 625, 120, 2,
            klucze_zdan=[klucz_wybrany],
            magazyn=sw.mag,
            brama_oceny=brama,
            dzis=DZIS,
        )
        assert wynik["ok"] is True
        assert wynik["zmieniono"] is True
        assert wynik["zapisano_w_bazie"] is False
        assert wynik["nowy_znak"] == MOCNE
        assert wynik["procent_po"] > wynik["procent_przed"]
        # Nic nie dopisano do bazy faktów
        assert bc.wpisy(sw.dane) == wpisy_przed
        assert len(brama.wywolania) == 1
        assert "Dopasowanie" in wynik["toast"] and "→" in wynik["toast"]
    finally:
        sw.zamknij()


def test_5_wlasne_zdanie_podglad_blad_tresci_fallback_zapis_do_bazy_i_koszyka_podwojny_klik(tmp_path: Path):
    sw = _Swiat(tmp_path)
    try:
        sw.dodaj_oferte(130)
        wpisy_przed = bc.wpisy(sw.dane)

        # 5a. Podgląd etapem baza_odpowiedz — poprawia język i niczego nie zapisuje
        brama_ok = _BramaOdpowiedzi("Prowadził testy A/B koszyka w sklepie internetowym.")
        podglad = owu.podglad_zdania(
            sw.kon, sw.s, 625, 130, 2, "prowadziłem testy A/B koszyka w sklepie internetowym",
            magazyn=sw.mag,
            brama_fn=lambda kon, etap: (brama_ok, "model-test", ""),
        )
        assert podglad["ok"] is True
        assert podglad["tresc"] == "Prowadził testy A/B koszyka w sklepie internetowym."
        assert podglad["z_modelu"] is True
        assert bc.wpisy(sw.dane) == wpisy_przed  # podgląd / anulowanie niczego nie zapisuje

        # 5b. Kontrola baza_model.blad_tresci: model dopisuje liczbę spoza odpowiedzi -> zostają słowa właściciela
        brama_halucynacja = _BramaOdpowiedzi("Prowadził 15 testów A/B w sklepie.")
        podglad_hal = owu.podglad_zdania(
            sw.kon, sw.s, 625, 130, 2, "robiłem testy A/B w sklepie",
            magazyn=sw.mag,
            brama_fn=lambda kon, etap: (brama_halucynacja, "model-test", ""),
        )
        assert podglad_hal["ok"] is True
        assert "15" not in podglad_hal["tresc"]
        assert "robiłem testy A/B w sklepie" in podglad_hal["tresc"]

        # 5c. Gdy model nie działa -> zdanie właściciela bez zmian
        brama_padla = _BramaOdpowiedzi(blad="timeout")
        podglad_pad = owu.podglad_zdania(
            sw.kon, sw.s, 625, 130, 2, "robiłem testy A/B dla kart produktów",
            magazyn=sw.mag,
            brama_fn=lambda kon, etap: (brama_padla, "model-test", ""),
        )
        assert podglad_pad["ok"] is True
        assert podglad_pad["z_modelu"] is False
        assert podglad_pad["tresc"] == "robiłem testy A/B dla kart produktów"
        assert bc.wpisy(sw.dane) == wpisy_przed

        # 5d. Dopiero po zgodzie: zapis do bazy ze źródłem (oferta, data) + do koszyka + ocena wymogu
        zdanie_nowe = "Prowadził testy A/B koszyka w sklepie internetowym."
        brama_kosz = _BramaKoszykow()
        brama_oc = _BramaOceny(MOCNE)
        w1 = owu.zapisz_i_ocen(
            sw.kon, sw.s, 625, 130, 2,
            tresc=zdanie_nowe,
            proba_id="proba-abc-1",
            magazyn=sw.mag,
            brama_oceny=brama_oc,
            brama_koszykow=brama_kosz,
            dzis=DZIS,
        )
        assert w1["ok"] is True
        assert w1["zapisano_w_bazie"] is True
        assert w1["zmieniono"] is True
        assert w1["nowy_znak"] == MOCNE

        # Sprawdź, że fakt jest w BAZIE ze źródłem (oferta + data)
        plik_faktow = sw.dane / "baza-nowa" / op.PLIK_FAKTOW
        assert plik_faktow.is_file()
        zawartosc = plik_faktow.read_text(encoding="utf-8")
        assert zdanie_nowe in zawartosc
        assert "2026-12-15" in zawartosc
        assert "625/130" in zawartosc

        # Sprawdź, że fakt jest TAKŻE w KOSZYKU (zdania.json + koszyki.json), a nie tylko w jednym miejscu
        zdania_po, koszyki_po = bk.migawka(sw.dane / "koszyki")
        klucz_nowego = bkz.klucz(op.PLIK_FAKTOW, zdanie_nowe)
        nowe_z = [z for z in zdania_po if z["klucz"] == klucz_nowego]
        assert len(nowe_z) == 1
        assert nowe_z[0]["nr"] in koszyki_po["koszyki"][0]["zdania"]

        # 5e. Podwójne kliknięcie zapisuje JEDEN fakt (zarówno z tym samym proba_id, jak i bez)
        w2 = owu.zapisz_i_ocen(
            sw.kon, sw.s, 625, 130, 2,
            tresc=zdanie_nowe,
            proba_id="proba-abc-1",
            magazyn=sw.mag,
            brama_oceny=brama_oc,
            brama_koszykow=brama_kosz,
            dzis=DZIS,
        )
        assert w2["ok"] is True
        linie_z_faktem = [l for l in plik_faktow.read_text(encoding="utf-8").splitlines() if zdanie_nowe in l]
        assert len(linie_z_faktem) == 1
    finally:
        sw.zamknij()


def test_6_nie_mam_tego_zapis_granicy_ukrycie_w_innych_ofertach_i_cofnij(tmp_path: Path):
    sw = _Swiat(tmp_path)
    try:
        sw.dodaj_oferte(140)
        sw.dodaj_oferte(141, firma="InnaFirma")

        # Zapis „Nie mam tego” dla wymogu nr 3 (Znajomość SQL i zapytań analitycznych)
        wynik = owu.zapisz_nie_mam(sw.kon, sw.s, 625, 140, 3, magazyn=sw.mag, dzis=DZIS)
        assert wynik["ok"] is True
        assert wynik["stan"] == "niemam"
        assert wynik["zmiana_id"]

        # Granica zapisana jak dzisiejsze „nie” w 00-rdzen/swiadome-braki.md
        braki_txt = (sw.dane / "baza-nowa" / op.PLIK_BRAKOW).read_text(encoding="utf-8")
        assert "⛔ **Znajomość SQL i zapytań analitycznych**" in braki_txt
        assert "2026-12-15" in braki_txt

        # Podwójne kliknięcie nie dubluje linii
        wynik2 = owu.zapisz_nie_mam(sw.kon, sw.s, 625, 140, 3, magazyn=sw.mag, dzis=DZIS)
        assert wynik2["ok"] is True
        assert braki_txt == (sw.dane / "baza-nowa" / op.PLIK_BRAKOW).read_text(encoding="utf-8")

        # Automat o ten wymóg już nie pyta
        assert op.czy_juz_rozstrzygniete("Znajomość SQL i zapytań analitycznych", dane=sw.dane) is True

        # Inna oferta z tym samym brzmieniem nie pokazuje „+ Uzupełnij”; ta oferta pokazuje notkę z „Cofnij”
        w = Widok(sw.kon, sw.s, sw.zn, True)
        html_inna = oferta_ekran.strona_oferta(w, 625, 141)
        assert "+ Uzupełnij" not in _wiersz_po_tekscie(html_inna, "Znajomość SQL")
        assert "+ Uzupełnij" in _wiersz_po_tekscie(html_inna, "Testy A/B w e-commerce")

        html_ta = oferta_ekran.strona_oferta(w, 625, 140)
        wiersz_sql = _wiersz_po_tekscie(html_ta, "Znajomość SQL")
        assert "Zapisane: nie masz tego." in wiersz_sql
        assert "Cofnij" in wiersz_sql

        # Cofnij usuwa granicę i przywraca „+ Uzupełnij” na obu ofertach
        cof = owu.cofnij_nie_mam(sw.kon, wynik["zmiana_id"])
        assert cof["ok"] is True
        assert "Znajomość SQL" not in (sw.dane / "baza-nowa" / op.PLIK_BRAKOW).read_text(encoding="utf-8")
        html_inna_po = oferta_ekran.strona_oferta(w, 625, 141)
        assert "+ Uzupełnij" in _wiersz_po_tekscie(html_inna_po, "Znajomość SQL")
    finally:
        sw.zamknij()


def test_7_brak_zmiany_znaku_i_blad_modelu(tmp_path: Path):
    sw = _Swiat(tmp_path)
    try:
        sw.dodaj_oferte(150)
        brama_kosz = _BramaKoszykow()

        # 7a. Znak się nie zmienił -> „Zapisane w bazie, ale to nadal część wymogu” i „+ Dopisz więcej”
        wynik_nadal = owu.zapisz_i_ocen(
            sw.kon, sw.s, 625, 150, 2,
            tresc="Pomagał raz przy teście A/B banera.",
            magazyn=sw.mag,
            brama_oceny=_BramaOceny(CZESCIOWE),
            brama_koszykow=brama_kosz,
            dzis=DZIS,
        )
        assert wynik_nadal["ok"] is True
        assert wynik_nadal["stan"] == "nadal"
        assert wynik_nadal["zmieniono"] is False
        assert "Zapisane w bazie, ale to nadal część wymogu" in wynik_nadal["notka"]

        # 7b. Błąd modelu przy ocenie: fakt zostaje zapisany, komunikat mówi o następnym cyklu
        zdanie_b = "Prowadził analizy konwersji z testów A/B na stronie koszyka."
        wynik_blad = owu.zapisz_i_ocen(
            sw.kon, sw.s, 625, 150, 2,
            tresc=zdanie_b,
            magazyn=sw.mag,
            brama_oceny=_BramaOceny(blad="503 model przeciążony"),
            brama_koszykow=brama_kosz,
            dzis=DZIS,
        )
        assert wynik_blad["ok"] is True
        assert wynik_blad["stan"] == "blad_modelu"
        assert wynik_blad["zapisano_w_bazie"] is True
        assert "ocena wróci w następnym cyklu" in wynik_blad["notka"].lower()
        assert zdanie_b in (sw.dane / "baza-nowa" / op.PLIK_FAKTOW).read_text(encoding="utf-8")

        # 7c. Błąd modelu już na etapie koszyka: fakt nadal zostaje w bazie, komunikat o następnym cyklu
        zdanie_c = "Prowadził zapytania SQL w Hurtowni Danych."
        wynik_blad_k = owu.zapisz_i_ocen(
            sw.kon, sw.s, 625, 150, 3,
            tresc=zdanie_c,
            magazyn=sw.mag,
            brama_oceny=_BramaOceny(MOCNE),
            brama_koszykow=_BramaKoszykow(blad="błąd koszyków"),
            dzis=DZIS,
        )
        assert wynik_blad_k["ok"] is True
        assert wynik_blad_k["stan"] == "blad_modelu"
        assert wynik_blad_k["zapisano_w_bazie"] is True
        assert "ocena wróci w następnym cyklu" in wynik_blad_k["notka"].lower()
        assert zdanie_c in (sw.dane / "baza-nowa" / op.PLIK_FAKTOW).read_text(encoding="utf-8")
    finally:
        sw.zamknij()


def test_8_propagacja_na_inne_oferty_z_tym_samym_brzmieniem_i_brak_wzmianki_gdy_brak(tmp_path: Path):
    sw = _Swiat(tmp_path)
    try:
        # Najpierw jedna oferta bez innych z tym wymogiem -> notka nie wspomina o innych
        sw.dodaj_oferte(160)
        klucz_z = sw.zdania_startowe[1]["klucz"]
        w_sama = owu.zapisz_i_ocen(
            sw.kon, sw.s, 625, 160, 2,
            klucze_zdan=[klucz_z],
            magazyn=sw.mag,
            brama_oceny=_BramaOceny(MOCNE),
            dzis=DZIS,
        )
        assert w_sama["inne_oferty"] == []
        assert "Poprawiło też" not in w_sama["notka"]

        # Teraz główna oferta + 2 inne z tym samym brzmieniem + 1 już wysłana (nie ruszana)
        sw.dodaj_oferte(161)
        sw.dodaj_oferte(162, firma="Firma B")
        sw.dodaj_oferte(163, firma="Firma C")
        sw.dodaj_oferte(164, firma="Firma Wysłana", status="WYSŁANE 2026-12-14")
        w_wiele = owu.zapisz_i_ocen(
            sw.kon, sw.s, 625, 161, 2,
            klucze_zdan=[klucz_z],
            magazyn=sw.mag,
            brama_oceny=_BramaOceny(MOCNE),
            dzis=DZIS,
        )
        assert sorted(w_wiele["inne_oferty"]) == [162, 163]
        assert "#162" in w_wiele["notka"] and "#163" in w_wiele["notka"]
        # Inne oferty mają zaktualizowany wynik i wyższy procent od razu w magazynie
        for nr_innej in (162, 163):
            dop_innej = dm.odczytaj(sw.mag.wiersz(625, nr_innej))
            poz2 = next(p for p in dop_innej["pozycje"] if p["nr"] == 2)
            assert poz2["znak"] == MOCNE
        # Wysłana nie została ruszona
        dop_wys = dm.odczytaj(sw.mag.wiersz(625, 164))
        assert next(p for p in dop_wys["pozycje"] if p["nr"] == 2)["znak"] == CZESCIOWE
    finally:
        sw.zamknij()


def test_9_przekroczenie_progu_wchodzi_przez_wybor_a_przy_cv_dziala_pasek_nowych_faktow(tmp_path: Path):
    sw = _Swiat(tmp_path)
    try:
        # 9a. Oferta poniżej progu (50%), po uzupełnieniu 100% -> panel NIE zleca pisania, wybor.wybierz ją bierze
        sw.dodaj_oferte(170, wymogi_lista=[
            {"typ": "kluczowy", "tekst": "Badania użyteczności"},
            {"typ": "kluczowy", "tekst": "Testy A/B"},
        ], oceny={
            1: (MOCNE, "01-analityka-produktu.json", []),
            2: (BRAK, "01-analityka-produktu.json", []),
        })
        oferty_przed = sw.mag.kandydaci()
        res_przed = wybor.wybierz(oferty_przed, [], [], sw.kon, dzis=DZIS)
        assert not any(o["id"] == 170 for o in res_przed["kolejka"])

        with mock.patch("automat.potok_w_tle.uruchom") as m_potok:
            w = owu.zapisz_i_ocen(
                sw.kon, sw.s, 625, 170, 2,
                tresc="Prowadził testy A/B lejka sprzedażowego.",
                magazyn=sw.mag,
                brama_oceny=_BramaOceny(MOCNE),
                brama_koszykow=_BramaKoszykow(),
                dzis=DZIS,
            )
            assert w["procent_po"] == 100
            m_potok.assert_not_called()
        assert sw.s.aplikacja(625, 170) is None

        oferty_po = sw.mag.kandydaci()
        res_po = wybor.wybierz(oferty_po, [], [], sw.kon, dzis=DZIS)
        assert any(o["id"] == 170 for o in res_po["kolejka"])

        # 9b. Oferta z napisanym CV (CV_GOTOWE) -> po dopisaniu faktu działa pasek nowych faktów i Popraw CV
        sw.dodaj_oferte(171)
        o171 = {"tab": 625, "id": 171, "firma": "Koszykometr", "tytul": "Senior Product Designer", "url": "https://example.test/171"}
        for cel in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE):
            sw.s.przejdz(625, 171, cel, "automat", "test", o171)
        kat = teczka.zaloz(Path(sw.kon["sciezki.wyniki"]), o171, "bieg-test", DZIS)
        (kat / "cv-dopasowane.md").write_text("# CV\n", encoding="utf-8")

        with mock.patch("automat.potok_w_tle.uruchom") as m_potok:
            owu.zapisz_i_ocen(
                sw.kon, sw.s, 625, 171, 2,
                tresc="Prowadził eksperymenty A/B w płatnościach.",
                magazyn=sw.mag,
                brama_oceny=_BramaOceny(MOCNE),
                brama_koszykow=_BramaKoszykow(),
                dzis=DZIS,
            )
            m_potok.assert_not_called()

        assert op.ma_nowe_fakty_do_cv(kat) is True
        karta_roz = oroz.karta_rozstrzygniec(kat, 625, 171, sw.zn, True, stan_oferty=st.CV_GOTOWE)
        assert "Popraw CV o nowe fakty" in karta_roz
        assert sw.s.stan_wiersza(625, 171) == st.CV_GOTOWE
    finally:
        sw.zamknij()


def test_10_brak_recznego_ustawiania_znaku_i_403_dla_zlego_znacznika(tmp_path: Path):
    sw = _Swiat(tmp_path)
    try:
        sw.dodaj_oferte(180)
        handler = _AtrapaHandlera(sw)

        # Zły znacznik daje 403
        cialo_zle = urlencode({"akcja": "niemam", "tab": 625, "wiersz": 180, "nr": 2, "znacznik": "zly"}).encode()
        swu.obsluz_post(handler, sw.kon, sw.mag, TOKEN, cialo_zle, False)
        assert handler.kod == 403

        # Tryb tylko do odczytu daje 403
        cialo_ok = urlencode({"akcja": "niemam", "tab": 625, "wiersz": 180, "nr": 2, "znacznik": sw.zn}).encode()
        swu.obsluz_post(handler, sw.kon, sw.mag, TOKEN, cialo_ok, True)
        assert handler.kod == 403

        # Próba ręcznego ustawienia znaku / procentu przez POST jest ignorowana (ocena pochodzi wyłącznie z modelu)
        cialo_reczne = urlencode({
            "akcja": "ocen",
            "tab": 625,
            "wiersz": 180,
            "nr": 2,
            "znacznik": sw.zn,
            "klucz": sw.zdania_startowe[1]["klucz"],
            "znak": MOCNE,
            "ocena": "ok",
            "procent": "100",
        }).encode()
        with mock.patch("odsiew.ocena_wymogu.sprawdz_wymogi", return_value={2: {"ocena": CZESCIOWE, "zdania": []}}):
            swu.obsluz_post(handler, sw.kon, sw.mag, TOKEN, cialo_reczne, False)
        assert handler.kod == 200
        odp = json.loads(handler.tresc)
        assert odp["nowy_znak"] == CZESCIOWE
        dop_po = dm.odczytaj(sw.mag.wiersz(625, 180))
        assert next(p for p in dop_po["pozycje"] if p["nr"] == 2)["znak"] == CZESCIOWE

        # Nieznana akcja (np. próba ręcznego ustawienia znaku) daje 400
        cialo_ustaw = urlencode({
            "akcja": "ustaw_znak", "tab": 625, "wiersz": 180, "nr": 2, "znacznik": sw.zn, "znak": MOCNE,
        }).encode()
        swu.obsluz_post(handler, sw.kon, sw.mag, TOKEN, cialo_ustaw, False)
        assert handler.kod == 400
    finally:
        sw.zamknij()


def test_11_przegladarka_panel_rozmycie_fokus_i_bounding_box(tmp_path: Path):
    """Sprawdza zachowanie JS/CSS w przeglądarce: 1 panel, rozmycie, klik w tło z tekstem, pułapka fokusu, Esc, bounding_box."""
    import os
    import re
    import tempfile

    pw_mod = pytest.importorskip("playwright.sync_api")
    sw = _Swiat(tmp_path)
    try:
        sw.dodaj_oferte(190)
        w = Widok(sw.kon, sw.s, sw.zn, True)
        html = oferta_ekran.strona_oferta(w, 625, 190)
        assert html is not None
        html_lok = re.sub(r'<script[^>]+src="[^"]*"[^>]*></script>', "", html)
        html_lok = re.sub(r'<link[^>]+rel="stylesheet"[^>]*>', "", html_lok)
        html_lok = re.sub(r"<base[^>]*>", "", html_lok)

        with pomoc.katalog_tmp_chrome("ch-") as kat_tmp, pw_mod.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                for alt in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
                    if Path(alt).is_file():
                        chromium = Path(alt)
                        break
            if not chromium.is_file():
                pytest.skip("Brak Chromium dla Playwright")
            browser = pw.chromium.launch(executable_path=str(chromium), env=pomoc.env_chrome(kat_tmp))
            try:
                for szer in (1440, 390):
                    page = browser.new_page(viewport={"width": szer, "height": 900})
                    page.set_content(html_lok, wait_until="domcontentloaded")
                    page.add_style_tag(path=str(pomoc.KORZEN / "automat" / "wyglad.css"))
                    page.add_style_tag(path=str(pomoc.KORZEN / "automat" / "oferta.css"))
                    page.add_script_tag(path=str(pomoc.KORZEN / "automat" / "panel_wymogi_uzup.js"))

                    # Otwarcie panelu na wierszu nr 2 -> przycisk „Zapisz i oceń ponownie” nieaktywny
                    page.locator('button[data-uzup-otworz="2"]').click()
                    page.wait_for_selector(".uzup-panel")
                    assert page.locator(".uzup-panel").count() == 1
                    assert page.locator('[data-uzup-akcja="dalej"]').is_disabled()

                    # Sprawdzenie bounding_box (pod wierszem, szerokość tabeli, w oknie 900 px, nad tłem, brak przepełnienia)
                    row = page.locator("tr.wymog.uzup-aktywny").bounding_box()
                    panel = page.locator(".uzup-panel").bounding_box()
                    table = page.locator(".wymogi-tabela").bounding_box()
                    assert row and panel and table
                    assert abs(panel["y"] - (row["y"] + row["height"])) <= 2.5
                    assert abs(panel["x"] - table["x"]) <= 2.5
                    assert abs(panel["width"] - table["width"]) <= 2.5
                    assert row["y"] >= -1 and panel["y"] + panel["height"] <= 901
                    assert page.evaluate("() => !!document.elementFromPoint(15, 200)?.classList.contains('uzup-tlo')")

                    # Klik w tło przy pustym polu zamyka panel i zwraca fokus na przycisk
                    page.mouse.click(15, 200)
                    assert page.locator(".uzup-panel").count() == 0
                    assert page.evaluate("() => document.activeElement?.getAttribute('data-uzup-otworz')") == "2"

                    # Wpisany tekst: klik w tło NIE zamyka, pułapka Tab zostaje w panelu, Esc zamyka i wraca fokus
                    page.locator('button[data-uzup-otworz="2"]').click()
                    page.fill(".uzup-panel textarea", "prowadziłem testy A/B")
                    assert not page.locator('[data-uzup-akcja="dalej"]').is_disabled()
                    page.mouse.click(15, 200)
                    assert page.locator(".uzup-panel").count() == 1
                    for _ in range(8):
                        page.keyboard.press("Tab")
                        assert page.evaluate("() => !!document.activeElement?.closest('.uzup-panel')")
                    page.keyboard.press("Escape")
                    assert page.locator(".uzup-panel").count() == 0
                    assert page.evaluate("() => document.activeElement?.getAttribute('data-uzup-otworz')") == "2"

                    # Otwarcie drugiego panelu (wiersz nr 3 bez podpowiedzi -> brak sekcji „Może chodzi o to?”)
                    page.locator('button[data-uzup-otworz="3"]').click()
                    assert page.locator(".uzup-panel").count() == 1
                    assert "Może chodzi o to?" not in page.locator(".uzup-panel").inner_text()
                    page.click('[data-uzup-akcja="anuluj"]')
                    assert page.locator(".uzup-panel").count() == 0
                    page.close()
            finally:
                browser.close()
    finally:
        sw.zamknij()
