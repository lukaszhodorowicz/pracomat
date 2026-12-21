"""Testy ekranu oferty i list dla wyboru adresu w okienku pod pulsującym „Wybierz link” (cv-match-214).

Sprawdza punkty 1–8 zlecenia w procesie testu na danych zmyślonych:
1. Pytanie `rodzaj: kanal` poza „Do rozstrzygnięcia”, alert i przycisk „Wybierz link” w „Decyzja i wysyłka” oraz w nagłówku;
   przy braku kandydatów „Brak linku formularza” i „Dodaj link do formularza”.
2. Pulsowanie `czeka-na-reakcje` i reguła `@media (prefers-reduced-motion: reduce)`; po odpowiedzi znika.
3. Okienko „Gdzie wysłać zgłoszenie?”: maks. 3 wiersze (nazwa dla człowieka, domena, „Otwórz” w nowej karcie),
   pierwszy zaznaczony, „Inny adres” na końcu z polem pojawiającym się po zaznaczeniu, akcje `ta_sama_oferta…` i `wlasny_link`.
4. Samodzielny zapis odpowiedzi o adres przy drugiej otwartej pozycji wstrzymującej; potok rusza dopiero po zamknięciu wszystkich.
5. Karta „Do rozstrzygnięcia” dla pozostałych pozycji i jej brak bez nich; zawijanie długich adresów w CSS.
6. Brak listy 15 kroków `#postep` w DECYZJA, CZEKA i CV_GOTOWE; pole z `czy_pokazac_link_w_postepie` w okienku.
7. Brak bloku „Nierozwiązane uwagi stylu” pod kontrolą przy zachowaniu przycisku „Popraw styl jeszcze raz” i „Pełny protokół kontroli”.
8. Strona główna (`/`) i lista ofert (`/oferty`): przy samym pytaniu o adres „Wybierz, gdzie wysłać zgłoszenie” i „Wybierz link” -> `#wybierz-link`.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

import pomoc
from pomoc_serwer import AtrapaMagazynu
from pomoc_wysylka import gotowa_wysylka

from automat import (
    blokada,
    dzis_ekran,
    oferta_ekran,
    oferta_stan_zywy,
    oferty_ekran,
    rozstrzygniecia as roz,
    rozstrzygniecia_kroki as rk,
    serwer_klik,
    serwer_strony as sv,
    stan as st,
    strona,
    teczka,
    weryfikacja_styl as styl,
)
from automat.magazyn_sqlite import MagazynSqlite
from automat.strona_widok import Widok

TOKEN = "tajny-token-wybor-linku-214"
DZIS = datetime.date(2026, 12, 15)


def _oferta(id_: int, tytul: str = "Senior Product Designer", firma: str = "Terminarznik") -> dict:
    return {
        "tab": 625,
        "id": id_,
        "tytul": tytul,
        "firma": firma,
        "industry": "SaaS",
        "employment_type": "B2B",
        "seniority": "Senior",
        "lokalizacja": "Zdalnie",
        "work_mode": "Zdalnie",
        "salary": "18 000 – 22 000 zł",
        "zrodlo": "czujka:pracuj",
        "pobrano": "2026-12-15T08:00:00+01:00",
        "posted": "2026-12-15",
        "url": f"https://www.pracuj.pl/praca/oferta-{id_}",
        "kanal_url": "",
        "triaz": "KANDYDAT",
        "ocena": "88%",
        "powod_odsiewu": "Dobre dopasowanie do profilu.",
        "opis": "Projektowanie aplikacji webowych i współpraca z zespołem produktu.",
    }


def _kandydaci_trzy() -> list[dict]:
    return [
        {
            "url": "https://jobs.lever.co/terminarznik/oferta-1",
            "nazwa": "Formularz pracodawcy",
            "domena": "jobs.lever.co",
            "opis": "Formularz pasuje do roli i wymaga potwierdzenia.",
            "zrodlo": ["zwiad"],
            "pasuje": True,
        },
        {
            "url": "https://kariera.example.com/oferta-1",
            "nazwa": "Ogłoszenie na stronie pracodawcy",
            "domena": "kariera.example.com",
            "opis": "Ogłoszenie na stronie pracodawcy pasuje do roli.",
            "zrodlo": ["research"],
            "pasuje": True,
        },
        {
            "url": "https://www.pracuj.pl/praca/oferta-1",
            "nazwa": "Ogłoszenie na Pracuj.pl",
            "domena": "www.pracuj.pl",
            "opis": "Ogłoszenie na portalu pasuje do roli i pracodawcy.",
            "zrodlo": ["zapisany kanał"],
            "pasuje": True,
        },
    ]


def _roz_kanal(o: dict, kandydaci: list[dict] | None = None, *, brak_pasujacych: bool = False) -> dict:
    strona_d = {
        "kandydaci": [] if brak_pasujacych else (kandydaci if kandydaci is not None else _kandydaci_trzy()),
        "brak_pasujacych": brak_pasujacych,
        "powod_ekranu": "Żaden ze sprawdzonych adresów nie potwierdził tej oferty — wpisz właściwy link do formularza." if brak_pasujacych else "",
    }
    return rk.rozstrzygniecie_kanalu(
        SimpleNamespace(oferta=o),
        "kanał: zwiad znalazł niepewny adres",
        "Wymaga wyboru adresu.",
        strona_d,
        strona_d["kandydaci"][0]["url"] if strona_d["kandydaci"] else "",
        nr=1,
    )


def _roz_fakt(nr: int = 2, zdanie: str = "Prowadziłem warsztaty produktowe dla zespołu 12 osób.") -> dict:
    return roz.utworz(
        id=f"weryfikacja-{nr}",
        krok="weryfikacja",
        zrodlo="cv-filtr-faktow",
        rodzaj="fakt",
        dokument="CV",
        sporna_rzecz=zdanie,
        z_czym_sie_kloci={"cytat_bazy": "W bazie brak liczby uczestników warsztatów."},
        odpowiedzi=roz.odpowiedzi_dla_faktu(),
        pole_wlasne=True,
    )


def _weryfikacja_md() -> str:
    return "\n".join([
        "# Weryfikacja — Terminarznik, Senior Product Designer",
        "",
        "## Protokół",
        "",
        "| Filtr | R1 | R2 |",
        "| --- | --- | --- |",
        "| `cv-filtr-faktow` | OK | — |",
        "| `cv-filtr-jezyka` | OK | — |",
        "| `cv-filtr-deklaracji` | OK | — |",
        "| `cv-filtr-jasnosci` | POPRAW | POPRAW |",
        "| `cv-krytyk-dopasowania` | OK | — |",
        "",
        "## Nierozwiązane uwagi stylu",
        "",
        "- `cv-filtr-jasnosci`: **Skróć zdanie** o testach z użytkownikami.",
        "",
        "## Werdykt",
        "",
        "- **Całość: OK**",
    ])


class _Swiat:
    def __init__(self, tmp_path: Path) -> None:
        self.kat = tmp_path
        self.kon = pomoc.kon(2)
        self.kon.dane["strona"]["token"] = TOKEN
        self.kon.dane["sciezki"]["stan_db"] = str(tmp_path / "stan.db")
        self.kon.dane["sciezki"]["wyniki"] = str(tmp_path / "wyniki")
        self.kon.dane["sciezki"]["dane"] = str(pomoc.KORZEN / "dane" / "przyklad")
        self.kon.dane["magazyn"] = "sqlite"
        self.kon.dane["sqlite"] = {"plik": str(tmp_path / "oferty.db"), "tabele": [625]}
        (tmp_path / "wyniki").mkdir(exist_ok=True)
        self.zn = strona.znacznik(TOKEN)
        self.s = st.Stan(self.kon["sciezki"]["stan_db"], 2)

    def zamknij(self) -> None:
        self.s.zamknij()

    def dodaj_oferte(self, o: dict, stan_doc: str, powod: str = "", *, z_teczka: bool = True) -> Path | None:
        m = MagazynSqlite(self.kon)
        m.wstaw(o["tab"], [o], zachowaj_id=True)
        m.zamknij()
        sciezka_stanow = {
            st.WYBRANA: (st.WYBRANA,),
            st.ZWIAD: (st.WYBRANA, st.ZWIAD),
            st.CV_W_TOKU: (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU),
            st.DECYZJA: (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.DECYZJA),
            st.CZEKA: (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CZEKA),
            st.CV_GOTOWE: (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU, st.CV_GOTOWE),
            st.ZATRZYMANA: (st.WYBRANA, st.ZWIAD, st.ZATRZYMANA),
        }
        for s_etap in sciezka_stanow[stan_doc]:
            self.s.przejdz(o["tab"], o["id"], s_etap, "automat", powod if s_etap == stan_doc else "test", o)
        if not z_teczka:
            return None
        kat = teczka.zaloz(Path(self.kon["sciezki.wyniki"]), o, "bieg-1", DZIS)
        (kat / "cv-dopasowane.md").write_text("# Anna Nowak\n\n## Podsumowanie\n\nProjektantka produktu.\n", encoding="utf-8")
        (kat / "weryfikacja.md").write_text(_weryfikacja_md(), encoding="utf-8")
        return kat

    def widok(self, *, aktywna: bool = True) -> Widok:
        w = Widok(self.kon, self.s, self.zn, aktywna)
        w.dzis_warszawa = DZIS
        return w


@pytest.fixture
def swiat(tmp_path: Path):
    sw = _Swiat(tmp_path)
    yield sw
    sw.zamknij()


def _wycinek_karty(html: str, znacznik_id: str) -> str:
    m = re.search(rf'<section[^>]*id="{re.escape(znacznik_id)}"[^>]*>.*?</section>', html, re.S)
    assert m is not None, f"brak sekcji #{znacznik_id}"
    return m.group(0)


def _wycinek_modala(html: str, modal_id: str = "wybierz-link") -> str:
    m = re.search(rf'<div[^>]*id="{re.escape(modal_id)}"[^>]*>.*?</form>\s*</div>\s*</div>\s*</div>', html, re.S)
    assert m is not None, f"brak modala #{modal_id}"
    return m.group(0)


def test_pkt_1_2_3_pytanie_kanalu_w_decyzji_naglowku_i_okienku(swiat: _Swiat):
    o = _oferta(101)
    kat = swiat.dodaj_oferte(o, st.DECYZJA, "czeka na decyzję: 1 (kanal)")
    roz.zapisz(kat, [_roz_kanal(o)])

    html = oferta_ekran.strona_oferta(swiat.widok(), 625, 101)
    assert html is not None

    # Pkt 1 i 5: kanal nie stoi w „Do rozstrzygnięcia” i karta znika, gdy brak innych pozycji
    assert 'id="cv-rozstrzygniecia"' not in html
    assert "Do rozstrzygnięcia" not in html

    # Pkt 1 i 2: w karcie „Decyzja i wysyłka” ostrzeżenie i pulsujący przycisk „Wybierz link”
    decyzja = _wycinek_karty(html, "oferta-decyzja")
    assert "Wybierz, gdzie wysłać zgłoszenie" in decyzja
    assert "Wybierz link" in decyzja
    assert "czeka-na-reakcje" in decyzja
    assert 'data-modal-otworz="wybierz-link"' in decyzja
    assert "Odrzuć ofertę" in decyzja

    # Pkt 1: w nagłówku przycisk „Wybierz link” zamiast „Formularz pracodawcy”
    nag = re.search(r'<section[^>]*aria-label="Nagłówek oferty"[^>]*>.*?</section>', html, re.S)
    assert nag is not None
    assert "Wybierz link" in nag.group(0)
    assert "Formularz pracodawcy" not in nag.group(0)

    # Pkt 3: okienko „Gdzie wysłać zgłoszenie?” z maks. 3 wierszami, pierwszy zaznaczony, „Inny adres” na końcu
    modal = _wycinek_modala(html)
    assert "Gdzie wysłać zgłoszenie?" in modal
    wiersze = re.findall(r'<label class="link-wiersz">.*?</label>', modal, re.S)
    assert len(wiersze) == 4  # 3 adresy + Inny adres
    assert "Formularz pracodawcy" in wiersze[0]
    assert "jobs.lever.co" in wiersze[0]
    assert 'value="ta_sama_oferta"' in wiersze[0]
    assert " checked" in wiersze[0]
    assert 'target="_blank"' in wiersze[0] and "Otwórz" in wiersze[0]
    assert "Ogłoszenie na stronie pracodawcy" in wiersze[1]
    assert 'value="ta_sama_oferta_2"' in wiersze[1]
    assert " checked" not in wiersze[1]
    assert "Ogłoszenie na Pracuj.pl" in wiersze[2]
    assert 'value="ta_sama_oferta_3"' in wiersze[2]
    assert "Inny adres" in wiersze[3]
    assert 'value="wlasny_link"' in wiersze[3]
    assert " checked" not in wiersze[3]
    assert "Anuluj" in modal
    assert "Wybierz ten link" in modal
    assert "Odrzuć ofertę" not in modal


def test_pkt_3_stare_pytanie_z_wieloma_kandydatami_ucina_do_3_i_odrzuca_niepasujace(swiat: _Swiat):
    o = _oferta(102)
    kat = swiat.dodaj_oferte(o, st.DECYZJA, "czeka na decyzję: 1 (kanal)")
    # Stary format z produkcji: brak kluczy nazwa/domena, część pasuje=False, łącznie > 3
    stare_kand = [
        {"url": "https://jobs.ashbyhq.com/terminarznik/1", "powod": "sprawdź", "zrodlo": ["zwiad"], "pasuje": True},
        {"url": "https://kariera.example.com/bledna-rola", "powod": "inna rola", "zrodlo": ["research"], "pasuje": False},
        {"url": "https://kariera.example.com/rola-2", "powod": "sprawdź", "zrodlo": ["research"], "pasuje": True},
        {"url": "https://www.pracuj.pl/praca/oferta-102", "powod": "sprawdź", "zrodlo": ["portal"], "pasuje": True},
        {"url": "https://jobs.lever.co/terminarznik/czwarty", "powod": "sprawdź", "zrodlo": ["zwiad"], "pasuje": True},
    ]
    odp = [
        {
            "dzialanie": "ta_sama_oferta" if i == 1 else f"ta_sama_oferta_{i}",
            "etykieta": f"Wybierz {c['url']}",
            "skutek": "Potwierdź",
            "wartosc": c["url"],
        }
        for i, c in enumerate(stare_kand, 1)
    ] + [
        {"dzialanie": "wlasny_link", "etykieta": "Właściwy link", "skutek": "Inny", "wymaga_wlasne": True},
        {"dzialanie": "odrzuc", "etykieta": "Odrzuć ofertę", "skutek": "Odrzuć", "wymaga_powodu": True},
    ]
    roz.zapisz(kat, [roz.utworz(
        id="kanal-1", krok="kanal", zrodlo="kroki_kanal", rodzaj="kanal", dokument="ogłoszenie",
        sporna_rzecz="kanał: zwiad znalazł niepewny adres", z_czym_sie_kloci={},
        odpowiedzi=odp, pole_wlasne=True, dodatkowe={"kandydaci": stare_kand},
    )])

    html = oferta_ekran.strona_oferta(swiat.widok(), 625, 102)
    modal = _wycinek_modala(html)
    wiersze = re.findall(r'<label class="link-wiersz">.*?</label>', modal, re.S)
    assert len(wiersze) == 4  # maks. 3 pasujące + Inny adres
    assert "bledna-rola" not in modal
    assert "czwarty" not in modal
    assert "Formularz pracodawcy" in wiersze[0]
    assert "jobs.ashbyhq.com" in wiersze[0]
    assert 'value="ta_sama_oferta"' in wiersze[0]
    assert 'value="ta_sama_oferta_3"' in wiersze[1]
    assert 'value="ta_sama_oferta_4"' in wiersze[2]


def test_pkt_1_brak_adresow_do_wyboru_pokazuje_brak_linku_i_dodaj_link(swiat: _Swiat):
    o = _oferta(103)
    kat = swiat.dodaj_oferte(o, st.DECYZJA, "czeka na decyzję: 1 (kanal)")
    roz.zapisz(kat, [_roz_kanal(o, brak_pasujacych=True)])

    html = oferta_ekran.strona_oferta(swiat.widok(), 625, 103)
    decyzja = _wycinek_karty(html, "oferta-decyzja")
    assert "Brak linku formularza" in decyzja
    assert "Dodaj link do formularza" in decyzja
    assert "czeka-na-reakcje" in decyzja
    nag = re.search(r'<section[^>]*aria-label="Nagłówek oferty"[^>]*>.*?</section>', html, re.S)
    assert nag is not None and "Dodaj link do formularza" in nag.group(0)
    modal = _wycinek_modala(html)
    wiersze = re.findall(r'<label class="link-wiersz">.*?</label>', modal, re.S)
    assert len(wiersze) == 1  # tylko Inny adres, od razu zaznaczony
    assert "Inny adres" in wiersze[0]
    assert " checked" in wiersze[0]


def test_pkt_2_css_ma_pulsowanie_i_prefers_reduced_motion():
    css = (pomoc.KORZEN / "automat" / "oferta.css").read_text(encoding="utf-8")
    assert "@keyframes czekaNaReakcje" in css
    assert ".czeka-na-reakcje" in css
    assert "prefers-reduced-motion: reduce" in css
    assert "outline:" in css
    # Pkt 5: zawijanie długich adresów w „Do rozstrzygnięcia” i w okienku linku
    rama_css = (pomoc.KORZEN / "automat" / "rama.css").read_text(encoding="utf-8")
    assert "overflow-wrap: anywhere" in rama_css
    assert "overflow-wrap: anywhere" in css


def test_pkt_4_i_5_zapis_samego_adresu_przy_drugiej_otwartej_pozycji(swiat: _Swiat):
    o = _oferta(104)
    kat = swiat.dodaj_oferte(o, st.DECYZJA, "czeka na decyzję: 2 (weryfikacja)")
    roz.zapisz(kat, [_roz_kanal(o), _roz_fakt(2)])

    # Przed odpowiedzią: karta „Do rozstrzygnięcia” ma tylko fakt (bez kanału), a „Decyzja i wysyłka” ma „Wybierz link”
    html_przed = oferta_ekran.strona_oferta(swiat.widok(), 625, 104)
    assert "Do rozstrzygnięcia" in html_przed
    roz_sek = _wycinek_karty(html_przed, "cv-rozstrzygniecia")
    assert "Prowadziłem warsztaty produktowe" in roz_sek
    assert "ta_sama_oferta" not in roz_sek
    assert "Wybierz link" in _wycinek_karty(html_przed, "oferta-decyzja")

    # Zapis samego adresu z okienka (ta_sama_oferta_2) przy otwartym fakcie: zapisuje się, ale potok NIE rusza
    starty = []
    with mock.patch.object(serwer_klik.potok_w_tle, "uruchom", lambda _k, t, w: starty.append((t, w))):
        kod, kom = sv.obsluz_klik(swiat.kon, AtrapaMagazynu(), swiat.s, {
            "akcja": "rozstrzygnij", "tab": "625", "wiersz": "104", "znacznik": swiat.zn,
            "tylko_kanal": "1", "odp_kanal-1": "ta_sama_oferta_2",
        })
    assert kod == 303, kom
    assert starty == []
    assert swiat.s.stan_wiersza(625, 104) == st.DECYZJA
    otw_po = roz.otwarte(kat, wstrzymuje=True)
    assert [r["id"] for r in otw_po] == ["weryfikacja-2"]
    zapisane_k = next(r for r in roz.wczytaj(kat) if r["id"] == "kanal-1")
    assert zapisane_k["odpowiedz"] == "ta_sama_oferta"
    assert zapisane_k["wybrany_kanal_url"] == "https://kariera.example.com/oferta-1"

    # Po wyborze linku: pulsujący „Wybierz link” znika, nagłówek pokazuje „Formularz pracodawcy”, fakt nadal czeka
    html_po = oferta_ekran.strona_oferta(swiat.widok(), 625, 104)
    assert "czeka-na-reakcje" not in html_po
    assert "Wybierz, gdzie wysłać zgłoszenie" not in html_po
    assert "Formularz pracodawcy" in html_po
    assert "https://kariera.example.com/oferta-1" in html_po
    assert "Do rozstrzygnięcia" in html_po

    # Po zamknięciu ostatniej pozycji („Do rozstrzygnięcia”) potok rusza
    with mock.patch.object(serwer_klik.potok_w_tle, "uruchom", lambda _k, t, w: starty.append((t, w))):
        kod2, kom2 = sv.obsluz_klik(swiat.kon, AtrapaMagazynu(), swiat.s, {
            "akcja": "rozstrzygnij", "tab": "625", "wiersz": "104", "znacznik": swiat.zn,
            "bez_kanalu": "1", "odp_weryfikacja-2": "zostaw",
        })
    assert kod2 == 303, kom2
    assert starty == [(625, 104)]
    assert swiat.s.stan_wiersza(625, 104) == st.WYBRANA


def test_pkt_4_zapis_wlasnego_linku_jako_jedynej_pozycji_wznawia_potok(swiat: _Swiat):
    o = _oferta(105)
    kat = swiat.dodaj_oferte(o, st.DECYZJA, "czeka na decyzję: 1 (kanal)")
    roz.zapisz(kat, [_roz_kanal(o)])

    starty = []
    with mock.patch.object(serwer_klik.potok_w_tle, "uruchom", lambda _k, t, w: starty.append((t, w))):
        kod, kom = sv.obsluz_klik(swiat.kon, AtrapaMagazynu(), swiat.s, {
            "akcja": "rozstrzygnij", "tab": "625", "wiersz": "105", "znacznik": swiat.zn,
            "tylko_kanal": "1", "odp_kanal-1": "wlasny_link",
            "wlasne_kanal-1": "https://formularze.example.com/moja-aplikacja",
        })
    assert kod == 303, kom
    assert starty == [(625, 105)]
    assert swiat.s.stan_wiersza(625, 105) == st.WYBRANA
    zapisane_k = next(r for r in roz.wczytaj(kat) if r["id"] == "kanal-1")
    assert zapisane_k["odpowiedz"] == "wlasny_link"
    assert zapisane_k["wlasne_brzmienie"] == "https://formularze.example.com/moja-aplikacja"


def test_pkt_4_zapis_do_rozstrzygniecia_najpierw_nie_wznawia_dopoki_kanal_otwarty(swiat: _Swiat):
    o = _oferta(106)
    kat = swiat.dodaj_oferte(o, st.DECYZJA, "czeka na decyzję: 2 (weryfikacja)")
    roz.zapisz(kat, [_roz_kanal(o), _roz_fakt(2)])

    starty = []
    with mock.patch.object(serwer_klik.potok_w_tle, "uruchom", lambda _k, t, w: starty.append((t, w))):
        kod, kom = sv.obsluz_klik(swiat.kon, AtrapaMagazynu(), swiat.s, {
            "akcja": "rozstrzygnij", "tab": "625", "wiersz": "106", "znacznik": swiat.zn,
            "bez_kanalu": "1", "odp_weryfikacja-2": "zostaw",
        })
    assert kod == 303, kom
    assert starty == []
    assert swiat.s.stan_wiersza(625, 106) == st.DECYZJA
    assert [r["id"] for r in roz.otwarte(kat, wstrzymuje=True)] == ["kanal-1"]

    with mock.patch.object(serwer_klik.potok_w_tle, "uruchom", lambda _k, t, w: starty.append((t, w))):
        kod2, kom2 = sv.obsluz_klik(swiat.kon, AtrapaMagazynu(), swiat.s, {
            "akcja": "rozstrzygnij", "tab": "625", "wiersz": "106", "znacznik": swiat.zn,
            "tylko_kanal": "1", "odp_kanal-1": "ta_sama_oferta",
        })
    assert kod2 == 303, kom2
    assert starty == [(625, 106)]
    assert swiat.s.stan_wiersza(625, 106) == st.WYBRANA


@pytest.mark.parametrize("stan_oferty", [st.DECYZJA, st.CZEKA, st.CV_GOTOWE])
def test_pkt_6_brak_listy_15_krokow_w_decyzja_czeka_cv_gotowe(swiat: _Swiat, stan_oferty: str):
    o = _oferta(110)
    swiat.dodaj_oferte(o, stan_oferty, "test")
    swiat.s.zapisz_krok(625, 110, {
        "bieg": "b1", "krok": "wiersz", "poczatek": st.teraz(), "czas_s": 2, "wynik": "ok", "powod": "",
    })
    html = oferta_ekran.strona_oferta(swiat.widok(), 625, 110)
    assert 'id="postep"' not in html
    assert '<ul class="cv-postep-list">' not in html
    assert "Składam teczkę" not in html


def test_pkt_6_lista_15_krokow_widoczna_gdy_potok_pracuje(swiat: _Swiat):
    o = _oferta(111)
    swiat.dodaj_oferte(o, st.CV_W_TOKU, "pisze")
    with blokada.zajmij(swiat.kat / "potok.lock"):
        html = oferta_ekran.strona_oferta(swiat.widok(), 625, 111)
    assert 'id="postep"' in html
    assert "Sprawdzam ofertę" in html


@pytest.mark.parametrize("powod", [
    "kanał: brak darmowej ścieżki aplikowania: zwiad bez wyniku",
    "kanał płatny",
])
def test_pkt_6_pole_czy_pokazac_link_w_postepie_przechodzi_do_okienka(swiat: _Swiat, powod: str):
    o = _oferta(112)
    kat = swiat.dodaj_oferte(o, st.ZATRZYMANA, powod)
    teczka.zapisz(kat, "_surowe/zwiad-kanalu.json", {"kanal_url": "https://kariera.example.com/apply-112"})
    swiat.s.zapisz_krok(625, 112, {
        "bieg": "b1", "krok": "kanal", "poczatek": st.teraz(), "czas_s": 3, "wynik": "stop", "powod": powod,
    })

    html = oferta_ekran.strona_oferta(swiat.widok(), 625, 112)
    assert 'id="postep"' not in html
    decyzja = _wycinek_karty(html, "oferta-decyzja")
    assert "Brak linku formularza" in decyzja
    assert "Dodaj link do formularza" in decyzja
    assert "czeka-na-reakcje" in decyzja
    modal = _wycinek_modala(html)
    assert 'value="pisz_z_linkiem"' in modal
    assert 'name="kanal_url"' in modal
    assert 'value="https://kariera.example.com/apply-112"' in modal


def test_pkt_7_brak_bloku_nierozwiazane_uwagi_stylu_przycisk_i_protokol_zostaja(swiat: _Swiat):
    o = _oferta(113)
    kat = swiat.dodaj_oferte(o, st.CV_GOTOWE, "CV gotowe")
    teczka.zapisz_stan_biegu(kat, ["weryfikacja"], "", {styl.UWAGI: {"cv-filtr-jasnosci": "**Skróć zdanie** o testach."}})

    html = oferta_ekran.strona_oferta(swiat.widok(), 625, 113)
    assert "Nierozwiązane uwagi stylu" not in html
    assert "Skróć zdanie" not in html
    assert "Pełny protokół kontroli" in html
    assert styl.ETYKIETA in html
    assert f'value="{styl.AKCJA}"' in html
    assert "Skróć zdanie" in (kat / "weryfikacja.md").read_text(encoding="utf-8")


def test_pkt_8_strona_glowna_i_lista_ofert_przy_samym_pytaniu_o_adres(swiat: _Swiat):
    o_samo = _oferta(120, tytul="Product Lead", firma="Nordic Cloud")
    kat_samo = swiat.dodaj_oferte(o_samo, st.DECYZJA, "czeka na decyzję: 1 (kanal)")
    roz.zapisz(kat_samo, [_roz_kanal(o_samo)])

    o_dwa = _oferta(121, tytul="Staff Designer", firma="Kwantum Lab")
    kat_dwa = swiat.dodaj_oferte(o_dwa, st.DECYZJA, "czeka na decyzję: 2 (weryfikacja)")
    roz.zapisz(kat_dwa, [_roz_kanal(o_dwa), _roz_fakt(2)])

    w = swiat.widok()
    html_dzis = dzis_ekran.strona(w)
    # Wyciągamy karty obu ofert
    karty = re.findall(r'<article class="offer-card decision-card"[^>]*>.*?</article>', html_dzis, re.S)
    karta_samo = next(k for k in karty if "Product Lead" in k)
    karta_dwa = next(k for k in karty if "Staff Designer" in k)

    assert "Wybierz, gdzie wysłać zgłoszenie" in karta_samo
    assert "Wybierz link" in karta_samo
    assert "o doświadczenie" not in karta_samo
    assert re.search(r'href="oferta/625/120[^"]*#wybierz-link"', karta_samo)

    # Gdy jest też otwarty fakt, nie udajemy, że chodzi tylko o adres
    assert "Wybierz link" not in karta_dwa
    assert "o doświadczenie" in karta_dwa

    # Lista ofert (/oferty)
    html_oferty = oferty_ekran.strona(w, {})
    wiersze = re.findall(r'<tr class="wiersz-oferty">.*?</tr>', html_oferty, re.S)
    wiersz_samo = next(r for r in wiersze if "Product Lead" in r)
    wiersz_dwa = next(r for r in wiersze if "Staff Designer" in r)

    assert "Wybierz, gdzie wysłać zgłoszenie" in wiersz_samo
    assert "Wybierz link" in wiersz_samo
    assert re.search(r'href="oferta/625/120[^"]*#wybierz-link"', wiersz_samo)
    assert "Wybierz link" not in wiersz_dwa


@pytest.mark.parametrize(
    ("przypadek", "wiersz_id", "oczek_pasek", "oczek_meta_zwiadu", "sprawdz_wiersze_modala"),
    [
        ("tylko_adres", 130, "Czeka na wybór linku", "Zwiad formularza · Wybierz link", True),
        ("adres_i_fakt", 131, "Czeka na wybór linku", "Zwiad formularza · Wybierz link", True),
        ("brak_adresow", 132, "Wstrzymane · brak linku", "Zwiad formularza · Brak linku", False),
        ("cv_gotowe_brak_linku", 133, "Wstrzymane · brak linku", "Zwiad formularza · Brak linku", False),
        ("pisz_z_linkiem", 134, "Wstrzymane · brak linku", "Zwiad formularza · Brak linku", False),
    ],
)
def test_zgodnosc_z_makieta_dla_wszystkich_stanow_wyboru_linku(
    swiat: _Swiat,
    przypadek: str,
    wiersz_id: int,
    oczek_pasek: str,
    oczek_meta_zwiadu: str,
    sprawdz_wiersze_modala: bool,
):
    """Reguła z makiety teczka-oferty-wybor-linku.html: nagłówek, pasek kroków, karta formularza, wiersze okienka i fragmenty na żywo."""
    o = _oferta(wiersz_id)
    if przypadek == "tylko_adres":
        kat = swiat.dodaj_oferte(o, st.DECYZJA, "czeka na decyzję: 1 (kanal)")
        roz.zapisz(kat, [_roz_kanal(o)])
    elif przypadek == "adres_i_fakt":
        kat = swiat.dodaj_oferte(o, st.DECYZJA, "czeka na decyzję: 2 (weryfikacja)")
        roz.zapisz(kat, [_roz_kanal(o), _roz_fakt(2)])
    elif przypadek == "brak_adresow":
        kat = swiat.dodaj_oferte(o, st.DECYZJA, "czeka na decyzję: 1 (kanal)")
        roz.zapisz(kat, [_roz_kanal(o, brak_pasujacych=True)])
    elif przypadek == "cv_gotowe_brak_linku":
        kat = swiat.dodaj_oferte(o, st.CV_GOTOWE, "CV gotowe (brak linku do wysyłki)")
        teczka.zapisz(kat, "do-wysylki.json", {
            "kanal": "brak formularza",
            "kanal_url": "",
            "brak_linku_wysylki": {"powod": "kanał: brak darmowej ścieżki", "url": ""},
        })
    else:
        kat = swiat.dodaj_oferte(o, st.ZATRZYMANA, "kanał płatny")

    w = swiat.widok()
    html = oferta_ekran.strona_oferta(w, 625, wiersz_id)
    assert html is not None

    nag = re.search(r'<section[^>]*aria-label="Nagłówek oferty"[^>]*>.*?</section>', html, re.S)
    assert nag is not None
    nag_html = nag.group(0)
    assert '<span class="static-badge amber cv-state-badge">Wymaga Twojej uwagi</span>' in nag_html
    assert f'<span class="static-badge amber tabular">{oczek_pasek}</span>' in nag_html
    assert f'data-tooltip="{oczek_meta_zwiadu}"' in nag_html

    # Karta „Decyzja i wysyłka”: 4 przyciski poboczne jak w makiecie (Wyślę sam, Próba wysyłki, Popraw CV, Zapytaj agenta)
    decyzja = _wycinek_karty(html, "oferta-decyzja")
    kolejnosc = [decyzja.index(n) for n in ("Wyślę sam", "Próba wysyłki", "Popraw CV", "Zapytaj agenta")]
    assert kolejnosc == sorted(kolejnosc)
    assert 'value="reczna"' not in decyzja
    assert 'value="proba"' not in decyzja
    for etykieta in ("Wyślę sam", "Próba wysyłki"):
        m_btn = re.search(rf'<button\b[^>]*>[^<]*<svg.*?</svg><span>{re.escape(etykieta)}</span></button>', decyzja, re.S)
        assert m_btn is not None, f"brak przycisku {etykieta} w {przypadek}"
        btn_html = m_btn.group(0)
        assert 'type="button"' in btn_html
        assert 'data-modal-otworz="wybierz-link"' in btn_html
        assert 'aria-controls="wybierz-link"' in btn_html
        assert 'data-tooltip="Najpierw wybierz link"' in btn_html

    # Karta „Formularz i próba”: stan jak w makiecie (amber „Brak linku”, Wymaga wklejenia linku, Po dodaniu linku)
    form_sek = re.search(r'<section[^>]*aria-label="Formularz i próba"[^>]*>.*?</section>', html, re.S)
    assert form_sek is not None
    assert '<span class="static-badge amber">Brak linku</span>' in form_sek.group(0)
    assert "Wymaga wklejenia linku" in form_sek.group(0)
    assert "Po dodaniu linku" in form_sek.group(0)

    # Fragmenty odświeżane na żywo renderują ten sam stan co pełna strona
    stan_zywy = oferta_stan_zywy.znaczki_stanu(w, 625, wiersz_id)
    assert '<span class="static-badge amber cv-state-badge">Wymaga Twojej uwagi</span>' in stan_zywy["oferta-plakietka"]
    assert f'<span class="static-badge amber tabular">{oczek_pasek}</span>' in stan_zywy["oferta-kroki"]
    assert f'data-tooltip="{oczek_meta_zwiadu}"' in stan_zywy["oferta-kroki"]

    # Wiersze okienka „Gdzie wysłać zgłoszenie?” mają domenę z krótkim objaśnieniem jak w makiecie
    if sprawdz_wiersze_modala:
        modal = _wycinek_modala(html)
        wiersze = re.findall(r'<label class="link-wiersz">.*?</label>', modal, re.S)
        assert "<span>jobs.lever.co, otwiera się od razu formularz</span>" in wiersze[0]
        assert "<span>kariera.example.com</span>" in wiersze[1]
        assert "<span>www.pracuj.pl, stąd automat wziął ofertę</span>" in wiersze[2]


def test_okienko_nie_dopisuje_stad_wzial_oferte_gdy_portal_z_researchu_inny_niz_zrodlo(swiat: _Swiat):
    o = _oferta(135)
    o["url"] = "https://www.linkedin.com/jobs/view/999001"
    kat = swiat.dodaj_oferte(o, st.DECYZJA, "czeka na decyzję: 1 (kanal)")
    kand = [
        {
            "url": "https://justjoin.it/job-offer/terminarznik-designer",
            "nazwa": "Ogłoszenie na Just Join IT",
            "domena": "justjoin.it",
            "opis": "Ogłoszenie na portalu pasuje.",
            "zrodlo": ["research"],
            "pasuje": True,
        },
        {
            "url": "https://www.linkedin.com/jobs/view/999001",
            "nazwa": "Ogłoszenie na stronie pracodawcy",
            "domena": "www.linkedin.com",
            "opis": "Oryginalny link.",
            "zrodlo": ["zapisany kanał"],
            "pasuje": True,
        },
    ]
    roz.zapisz(kat, [_roz_kanal(o, kandydaci=kand)])
    html = oferta_ekran.strona_oferta(swiat.widok(), 625, 135)
    modal = _wycinek_modala(html)
    wiersze = re.findall(r'<label class="link-wiersz">.*?</label>', modal, re.S)
    assert "<span>justjoin.it</span>" in wiersze[0]
    assert "<span>www.linkedin.com, stąd automat wziął ofertę</span>" in wiersze[1]


def test_po_wyborze_adresu_wysle_sam_i_proba_dzialaja_jak_dzis(swiat: _Swiat):
    from automat import api_wysylki as aw

    # 1. CV_GOTOWE z brakiem linku: bez linku przyciski otwierają okienko i blokada 409 w API zostaje;
    # po zapisaniu linku działają normalne formularze POST reczna/proba.
    o = _oferta(136)
    kat = swiat.dodaj_oferte(o, st.CV_GOTOWE, "CV gotowe (brak linku do wysyłki)")
    teczka.zapisz(kat, "do-wysylki.json", {
        "kanal": "brak formularza",
        "kanal_url": "",
        "brak_linku_wysylki": {"powod": "kanał: brak darmowej ścieżki", "url": ""},
    })
    for akcja in ("reczna", "proba", "wyslij"):
        kod_api, _ = aw.obsluz_klik(swiat.kon, AtrapaMagazynu(), swiat.s, akcja, 625, 136, o)
        assert kod_api == 409

    kod, kom = sv.obsluz_klik(swiat.kon, AtrapaMagazynu(), swiat.s, {
        "akcja": "zapisz_link_wysylki", "tab": "625", "wiersz": "136", "znacznik": swiat.zn,
        "kanal_url": "https://jobs.lever.co/terminarznik/oferta-136",
    })
    assert kod == 303, kom
    assert gotowa_wysylka(swiat.kon, swiat.s, o) == kat

    decyzja_po = _wycinek_karty(oferta_ekran.strona_oferta(swiat.widok(), 625, 136), "oferta-decyzja")
    assert 'data-modal-otworz="wybierz-link"' not in decyzja_po
    assert "Najpierw wybierz link" not in decyzja_po
    assert 'name="akcja" value="reczna"' in decyzja_po
    assert 'name="akcja" value="proba"' in decyzja_po
    assert 'name="akcja" value="wyslij"' in decyzja_po

    # 2. DECYZJA (adres i fakt): po wyborze linku zostaje tylko fakt — w DECYZJA nie ma przycisków wysyłki
    o2 = _oferta(137)
    kat2 = swiat.dodaj_oferte(o2, st.DECYZJA, "czeka na decyzję: 2 (weryfikacja)")
    roz.zapisz(kat2, [_roz_kanal(o2), _roz_fakt(2)])
    with mock.patch.object(serwer_klik.potok_w_tle, "uruchom"):
        kod2, kom2 = sv.obsluz_klik(swiat.kon, AtrapaMagazynu(), swiat.s, {
            "akcja": "rozstrzygnij", "tab": "625", "wiersz": "137", "znacznik": swiat.zn,
            "tylko_kanal": "1", "odp_kanal-1": "ta_sama_oferta",
        })
    assert kod2 == 303, kom2
    decyzja2 = _wycinek_karty(oferta_ekran.strona_oferta(swiat.widok(), 625, 137), "oferta-decyzja")
    assert "Wyślę sam" not in decyzja2
    assert "Próba wysyłki" not in decyzja2


def test_klikniecie_wysle_sam_i_proba_bez_adresu_otwiera_okienko_bez_wysylki(swiat: _Swiat):
    pw_mod = pytest.importorskip("playwright.sync_api")
    o = _oferta(138)
    kat = swiat.dodaj_oferte(o, st.DECYZJA, "czeka na decyzję: 1 (kanal)")
    roz.zapisz(kat, [_roz_kanal(o)])
    html = oferta_ekran.strona_oferta(swiat.widok(), 625, 138)
    assert html is not None
    # Usuwamy zewnętrzne zasoby (CSS/JS przez serwer) i ładujemy panel_odswiez.js z dysku w jednym przeglądarkowym teście.
    html_lok = re.sub(r'<script[^>]+src="panel_odswiez\.js[^"]*"[^>]*></script>', "", html)
    html_lok = re.sub(r'<link[^>]+rel="stylesheet"[^>]*>', "", html_lok)

    zadania_sieciowe: list[tuple[str, str]] = []
    with pomoc.katalog_tmp_chrome("ch-") as kat_tmp, pw_mod.sync_playwright() as pw:
        chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
        if not chromium.is_file():
            for alt in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
                if Path(alt).is_file():
                    chromium = Path(alt)
                    break
        if not chromium.is_file():
            pytest.skip("Brak Chromium dla Playwright")
        browser = pw.chromium.launch(
            executable_path=str(chromium),
            env=pomoc.env_chrome(kat_tmp),
        )
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.route("**/*", lambda route: (
                zadania_sieciowe.append((route.request.method, route.request.url)),
                route.abort(),
            ))
            page.set_content(html_lok, wait_until="domcontentloaded")
            page.add_script_tag(path=str(pomoc.KORZEN / "automat" / "panel_odswiez.js"))

            modal = page.locator("#wybierz-link")
            pw_mod.expect(modal).to_be_hidden()

            for nazwa in ("Wyślę sam", "Próba wysyłki"):
                btn = page.locator("#oferta-decyzja").get_by_role("button", name=nazwa)
                pw_mod.expect(btn).to_have_attribute("data-tooltip", "Najpierw wybierz link")
                btn.click()
                pw_mod.expect(modal).to_be_visible()
                pw_mod.expect(modal).to_have_class(re.compile(r"\bshow\b"))
                assert zadania_sieciowe == [], f"kliknięcie „{nazwa}” wysłało żądanie: {zadania_sieciowe}"
                modal.get_by_role("button", name="Anuluj").click()
                pw_mod.expect(modal).to_be_hidden()
        finally:
            browser.close()
    assert swiat.s.stan_wiersza(625, 138) == st.DECYZJA
