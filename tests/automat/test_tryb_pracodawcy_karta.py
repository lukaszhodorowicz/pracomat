"""Tryb ze strony pracodawcy na karcie oferty: reguła Profilu, spór z rozstrzygnięciem, potok, cykl i panel (D-2026-12-16-09).

Dane zmyślone, atrapy sieci i modelu; prawdziwy model, przeglądarka ani podproces nie startują.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import pomoc  # noqa: F401
from automat import (
    kroki_bramki as kb,
    kroki_kanal as kk,
    kroki_kanal_tryb,
    odswiez_trasy,
    oferta_tryb_karta as otk,
    przelicz_pytania_trybu,
    rozstrzygniecia as roz,
    stan as st,
    teczka,
    tryb_spor,
    tryb_strony,
    wybor_trybu,
)
from odsiew import (
    kanal_uruchom,
    model_krok,
    po_odsiewie,
    przebieg,
    przelicz_tryb,
    skrypt_ocena as so,
    skrypt_tabela,
    skrypt_zapis,
    tryb_pracodawcy,
    tryb_pracy,
    ustawienia as ust,
)
from odsiew.opisy import pakiet
from test_tryb_pracodawcy import BEZ_TRYBU, konto, wiersz_oferty  # noqa: F401  (konto: fiksura)

ADRES = "https://careers.example.test/jobs/1"


def _tp(tryb="hybrydowa", cytat="2 dni zdalnie, 3 z biura", adres=ADRES):
    return {"tryb": tryb, "zrodlo": "strona pracodawcy", "cytat": cytat, "adres": adres}


def _zapis(wpis):
    return json.loads(wpis["odsiew_skryptem"])


# --- 1. Zapis na karcie i ta sama reguła Profilu co odsiew (pkt 3 i 4) ---


def test_hybryda_odrzuca_zwykla_regula_z_cytatem_i_adresem(konto):
    wynik = tryb_pracodawcy.zastosuj_na_wierszu(wiersz_oferty(), 625, _tp(), dzis="2026-12-16")
    wpis = wynik["wpis"]
    assert wynik["odpada"] is True and wynik["spor"] is None
    assert wpis["Triaż"] == "ODRZUC"
    assert wpis["Status aplikacji"].startswith("ODRZUCONE 2026-12-16 (odsiew skryptem: tryb pracy:")
    assert "hybrydowa (strona pracodawcy: „2 dni zdalnie, 3 z biura”)" in wpis["Powód odsiewu"]
    zapis = _zapis(wpis)
    assert zapis["status"] == "odpadła w kroku 2"
    assert (zapis["tryb_oferty"], zapis["tryb_pracodawcy"]) == ("hybrydowa", _tp())


def test_zdalna_przechodzi_i_konczy_czekanie_na_tryb(konto):
    wynik = tryb_pracodawcy.zastosuj_na_wierszu(wiersz_oferty(), 625, _tp("zdalna", "Fully Remote"), dzis="2026-12-16")
    wpis = wynik["wpis"]
    assert wynik["odpada"] is False and wpis["Triaż"] == "KANDYDAT" and "Status aplikacji" not in wpis
    assert skrypt_zapis.ocena_trybu(wpis)["decyzja"] == so.PRZECHODZI
    assert not tryb_pracodawcy.tryb_nieznany({**wiersz_oferty(), **wpis})


def test_profil_konta_podany_jawnie_a_nie_globalny(konto):
    """Potok podaje Profil konta (tu z hybrydą); globalny Profil odsiewu (tylko zdalna) nie może odrzucić oferty."""
    kandydat = {"preferencje": {"tryb_pracy": ["zdalna", "hybrydowa"]}}
    wynik = tryb_pracodawcy.zastosuj_na_wierszu(wiersz_oferty(), 625, _tp(), kandydat=kandydat, dane={}, pelny_wpis=False)
    assert wynik["odpada"] is False
    assert skrypt_zapis.ocena_trybu(wynik["wpis"])["decyzja"] == so.PRZECHODZI
    assert set(wynik["wpis"]) <= {"id", "odsiew_skryptem", tryb_pracy.POLE}


def test_zmiana_profilu_zachowuje_tryb_pracodawcy(konto):
    wiersz = {**wiersz_oferty(), **tryb_pracodawcy.zastosuj_na_wierszu(wiersz_oferty(), 625, _tp(), dzis="2026-12-16")["wpis"]}
    wiersz["Triaż"] = "ODRZUC"
    konto(tryby=("zdalna", "hybrydowa"))
    status, wpis, oceny = skrypt_tabela._wynik(625, wiersz)
    zapis = _zapis(wpis)
    assert zapis["tryb_pracodawcy"] == _tp()
    assert next(o for o in oceny if o["kryterium"] == "tryb pracy")["decyzja"] == so.PRZECHODZI
    assert status == "w grze"


# --- 2. Spór ogłoszenia ze stroną pracodawcy: nie wiem z oboma cytatami, bez modelu (pkt 7) ---


@pytest.mark.parametrize(
    "wiersz, tryb_p, skad",
    [
        pytest.param(wiersz_oferty(work_mode="remote", decyzja_trybu=so.PRZECHODZI, triaz="KANDYDAT"), _tp(), "pole trybu portalu",
                     id="pole-portalu"),
        pytest.param(wiersz_oferty(work_mode="remote", opis=BEZ_TRYBU + " Hybrid work model with office days.",
                                   decyzja_trybu=so.PRZECHODZI, triaz="KANDYDAT"),
                     _tp("zdalna", "remote"), "opis ogłoszenia", id="pole-i-pracodawca-zdalne-opis-hybryda"),
        pytest.param(wiersz_oferty(decyzja_trybu=so.PRZECHODZI, krok_trybu="model", triaz="KANDYDAT",
                                   model_={"work_mode": "zdalna", "work_mode_quote": "work from home"}),
                     _tp("hybrydowa", "Hybrid"), "opis ogłoszenia (odczyt modelu)", id="wczesniejsza-ocena-modelu"),
        pytest.param({**wiersz_oferty(triaz="KANDYDAT"), tryb_pracy.POLE: json.dumps(
            {"werdykt": tryb_pracy.PASUJE, "cytat": "100% remote within Poland", "zrodlo": "https://x.example.test"})},
                     _tp("stacjonarna", "On-site"), "wcześniejsza ocena trybu", id="wczesniejsza-ocena-agenta"),
    ],
)
def test_spor_daje_nie_wiem_z_oboma_cytatami_i_adresami(konto, wiersz, tryb_p, skad):
    wynik = tryb_pracodawcy.zastosuj_na_wierszu(wiersz, 625, tryb_p, dzis="2026-12-16")
    wpis = wynik["wpis"]
    assert wynik["odpada"] is False and "Status aplikacji" not in wpis
    assert wpis["Triaż"] == "DO_POTWIERDZENIA_KRYTERIUM"
    spor = wynik["spor"]
    assert spor["pracodawca"] == {"tryb": tryb_p["tryb"], "cytat": tryb_p["cytat"], "adres": ADRES}
    assert [d["skad"] for d in spor["ogloszenie"]] == [skad]
    assert spor["ogloszenie"][0]["adres"] == wiersz["Job URL"] and spor["ogloszenie"][0]["cytat"]
    assert tryb_p["cytat"] in wpis["Powód odsiewu"] and spor["ogloszenie"][0]["cytat"] in wpis["Powód odsiewu"]
    po = {**wiersz, **wpis}
    assert "tryb pracy" not in model_krok.otwarte(po)  # spór nie trafia do modelu
    # Drugi identyczny odczyt nie zmienia „nie wiem” na „odpada” bez odpowiedzi właściciela.
    drugi = tryb_pracodawcy.zastosuj_na_wierszu(po, 625, tryb_p, dzis="2026-12-16")
    assert drugi["spor"] == spor and drugi["odpada"] is False
    # Przeliczenie trybu nie rozstrzyga sporu zapisanymi wartościami modelu.
    oceny, _, _ = przelicz_tryb.nowe_oceny(625, {**po, **drugi["wpis"]})
    assert [o["decyzja"] for o in oceny if o["kryterium"] == "tryb pracy"] == [so.NIE_WIEM]


def test_przebieg_widzi_opis_z_pakietu(konto, monkeypatch):
    """Odsiew z kanałem w biegu: pakiet ma opis pod innym kluczem, a spór z opisem nadal jest wykrywany."""
    wiersz = wiersz_oferty(work_mode="remote", opis=BEZ_TRYBU + " Hybrid work model with office days.",
                           decyzja_trybu=so.PRZECHODZI, triaz="KANDYDAT")
    o = {**pakiet(wiersz), "odsiew_skryptem": wiersz["odsiew_skryptem"]}
    monkeypatch.setattr(przebieg, "kanal_recon", lambda _o: {"kanal_url": ADRES, "ats": "", "zyje": True, "_html": (
        "<html><body><main><h1>Senior Product Manager</h1><p>This role is fully remote. " + BEZ_TRYBU + "</p></main></body></html>")})
    wpis, info = przebieg.ocen_kandydata(o, ust.KANDYDAT, "KANDYDAT", "ok")
    assert info == "?" and wpis["Kanał URL"] == ADRES
    assert skrypt_zapis.ocena_trybu(wpis)["spor_pracodawcy"]["ogloszenie"][0]["skad"] == "opis ogłoszenia"


def test_odrzut_przez_tryb_nie_jest_liczony_jako_oferta_w_grze(konto):
    b = SimpleNamespace(odrzuty=0, nieocenione=0, kandydaci=[], do_potw=[], kand_oferty={}, wzorce=None)
    o = {"id": 3, "title": "PM", "company": "Studio Gamma", "url": ADRES}
    wpis = po_odsiewie._ocen(625, b, o, "KANDYDAT", "ok", lambda *_a: ({"id": 3}, tryb_pracodawcy.ODRZUT_TRYBU),
                             {"uzyj_oceny_dubla": False})
    assert (wpis, b.odrzuty, b.kandydaci, b.kand_oferty) == ({"id": 3}, 1, [], {})


# --- 3. Krok kanału w cyklu: każdy znaleziony adres, pytanie z dwoma cytatami (pkt 7 i 8) ---


class _Magazyn:
    def __init__(self):
        self.zapisy: list[dict] = []

    def zapisz_odsiew(self, tab, wpisy):
        self.zapisy.extend(wpisy)
        return 0

    def wiersz(self, tab, wiersz):
        return {}


def test_kanal_bez_rozpoznanego_systemu_czyta_tryb(konto):
    mag = _Magazyn()
    zwiad = lambda o: {"kanal_url": ADRES, "ats": None, "zyje": True, "_html": (  # noqa: E731
        "<html><body><main><h1>Senior Product Manager</h1><p>Hybrid: 3 days a week in our Warsaw office. "
        + BEZ_TRYBU + "</p></main></body></html>")}
    metryki: dict = {}
    kat, info = kanal_uruchom.szukaj_kanalu_oferty(mag, 625, wiersz_oferty(), zwiad_fn=zwiad, dzis="2026-12-16", metryki_trybu=metryki)
    assert (kat, info) == ("odrzut", tryb_pracodawcy.ODRZUT_TRYBU)
    assert mag.zapisy[0]["Kanał"] == "nie znaleziono" and mag.zapisy[0]["Kanał URL"] == ADRES
    assert mag.zapisy[0]["Triaż"] == "ODRZUC"
    assert (metryki["znaleziono"], metryki["odpadlo"]) == (1, 1)
    assert "tryb u pracodawcy: 1, odpadło przez tryb: 1, czytanie trybu:" in tryb_pracodawcy.uwagi_kanalu(1, 1, metryki=metryki)


def _kon(tmp_path):
    return {"sciezki.wyniki": str(tmp_path / "wyniki")}


def test_spor_w_cyklu_tworzy_jedno_trwale_rozstrzygniecie(konto, tmp_path):
    mag = _Magazyn()
    stan = st.Stan(tmp_path / "stan.db")
    wiersz = wiersz_oferty(id_=7, work_mode="remote", decyzja_trybu=so.PRZECHODZI, triaz="KANDYDAT")
    zwiad = lambda o: {"kanal_url": ADRES, "ats": "Teamtailor", "zyje": True, "_html": (  # noqa: E731
        "<html><body><main><h1>Senior Product Manager</h1><p>Hybrid, two office days. " + BEZ_TRYBU + "</p></main></body></html>")}
    zgloszone = []

    def po_sporze(tab, w):
        zgloszone.append(tryb_spor.zglos(_kon(tmp_path), stan, {**w, "tab": tab}, kandydat=ust.KANDYDAT))

    kat, _ = kanal_uruchom.szukaj_kanalu_oferty(mag, 625, wiersz, zwiad_fn=zwiad, dzis="2026-12-16", po_sporze=po_sporze)
    assert kat == "ok" and zgloszone == [True]
    assert stan.stan_wiersza(625, 7) == st.DECYZJA
    teczka_oferty = teczka.znajdz(Path(tmp_path / "wyniki"), 625, 7)
    otwarte = roz.otwarte(roz.wczytaj(teczka_oferty), "tryb")
    assert len(otwarte) == 1
    r = otwarte[0]
    assert "remote" in r["z_czym_sie_kloci"]["cytat_strony"] and "Hybrid, two office days" in r["z_czym_sie_kloci"]["cytat_strony"]
    assert (r["linki"]["ogloszenie"]["url"], r["linki"]["strona"]["url"]) == (wiersz["Job URL"], ADRES)
    # Drugie zgłoszenie (kolejny bieg) uzupełnia to samo pytanie zamiast tworzyć drugie.
    assert tryb_spor.zglos(_kon(tmp_path), stan, {**wiersz, **mag.zapisy[-1]}, kandydat=ust.KANDYDAT)
    assert len(roz.otwarte(roz.wczytaj(teczka_oferty), "tryb")) == 1
    # Przeliczenie pytań o tryb (reguły i agent) nie dotyka sporu.
    assert przelicz_pytania_trybu._pytania(teczka_oferty)[1] is None
    stan.zamknij()


def test_wybor_oferty_ze_sporem_pyta_z_dowodami_a_zgodny_tryb_zamyka_stare_pytanie(konto, tmp_path):
    stan = st.Stan(tmp_path / "stan.db")
    wyniki = tmp_path / "wyniki"
    wiersz = wiersz_oferty(id_=8, work_mode="remote", decyzja_trybu=so.PRZECHODZI, triaz="KANDYDAT")
    wpis = tryb_pracodawcy.zastosuj_na_wierszu(wiersz, 625, _tp(), dzis="2026-12-16")["wpis"]
    oferta = {**wiersz, **wpis, "tab": 625, "id": 8, "firma": "Studio Gamma", "tytul": "Senior Product Manager", "url": wiersz["Job URL"]}
    assert wybor_trybu.zatrzymaj(None, None, stan, wyniki, oferta, "panel") == wybor_trybu.PYTANIE
    kat = teczka.znajdz(wyniki, 625, 8)
    r, = roz.otwarte(roz.wczytaj(kat), "tryb")
    assert "2 dni zdalnie, 3 z biura" in r["z_czym_sie_kloci"]["cytat_strony"] and r["linki"]["strona"]["url"] == ADRES
    stan.zamknij()

    # Stara niepewna ocena agenta i otwarte pytanie: zgodny tryb pracodawcy zamyka pytanie i nie tworzy nowego.
    stan2 = st.Stan(tmp_path / "stan2.db")
    wyniki2 = tmp_path / "wyniki2"
    stara = {**wiersz_oferty(id_=9, triaz="KANDYDAT"),
             tryb_pracy.POLE: json.dumps({"werdykt": tryb_pracy.NIEPEWNE, "cytat": "flexible", "agent": True})}
    o_stara = {**stara, "tab": 625, "id": 9, "firma": "Studio Gamma", "tytul": "Senior Product Manager", "url": stara["Job URL"]}
    assert wybor_trybu.zatrzymaj(None, None, stan2, wyniki2, o_stara, "panel") == wybor_trybu.PYTANIE
    wpis_z = tryb_pracodawcy.zastosuj_na_wierszu(stara, 625, _tp("zdalna", "Remote"), dzis="2026-12-16")["wpis"]
    o_po = {**o_stara, **wpis_z}
    assert wybor_trybu.zatrzymaj(None, None, stan2, wyniki2, o_po, "panel") == ""  # pytanie zamknięte, oferta idzie dalej
    lista = roz.wczytaj(teczka.znajdz(wyniki2, 625, 9))
    assert roz.otwarte(lista, "tryb") == []
    assert [r["odpowiedz"] for r in roz.rozstrzygniete(lista, "tryb")] == ["zastąpione"]
    stan2.zamknij()


# --- 4. Krok kanału w potoku: adres właściciela, decyzja właściciela najpierw, odrzut nie jest brakiem linku ---


class _Narzedzia:
    def __init__(self, tekst):
        self.tekst, self.czytania = tekst, 0

    def sprawdz_link_kanalu(self, url, firma, tytul):
        return {"kanal_url": url, "adres": url, "firma": firma, "tytul": tytul, "rola_zgodna": True, "pewnosc_dopasowania": 1.0,
                "zyje": True, "_html": f"<html><body><main><h1>{tytul}</h1><p>{self.tekst} {BEZ_TRYBU}</p></main></body></html>"}

    def zwiad_api(self, url):
        return None

    def czytaj_tryb_strony(self, url, *, html="", zwiad_api_dane=None, tytuly=(), pole_rozstrzyga=None, tekst_ma_tryb=None):
        self.czytania += 1
        return tryb_strony.pobierz_dane_strony(url, html=html, zwiad_api_dane=zwiad_api_dane, tytuly=tytuly,
                                               pole_rozstrzyga=pole_rozstrzyga, tekst_ma_tryb=tekst_ma_tryb,
                                               pobierz_fn=lambda *_a: pytest.fail("drugie pobranie"))


def _kontekst(tmp_path, tekst, *, work_mode="remote", decyzja=so.PRZECHODZI, kandydat=None, monkeypatch=None):
    kat = tmp_path / "teczka"
    kat.mkdir(exist_ok=True)
    monkeypatch.setattr(kroki_kanal_tryb.polityka_oceny, "wczytaj_dane_konta", lambda _kon: {})
    oferta = {
        "tab": 625, "id": 55, "firma": "Studio Gamma", "tytul": "Senior Product Manager",
        "url": "https://justjoin.it/job-offer/studio-gamma-pm", "work_mode": work_mode, "kanal": "", "kanal_url": "",
        "opis": BEZ_TRYBU, "zrodlo": "czujka:justjoin",
        "odsiew_skryptem": json.dumps({"odsiew": [so.ocena("tryb pracy", decyzja, "pole portalu", work_mode, krok=2)],
                                       "status": "w grze", "tryb_oferty": "zdalna" if decyzja == so.PRZECHODZI else None}),
    }
    mag = _Magazyn()
    narz = _Narzedzia(tekst)
    dane = {"wlasny_kanal_url": ADRES, "opis": BEZ_TRYBU,
            "kandydat": kandydat or {"preferencje": {"tryb_pracy": ["zdalna"]}}}
    return kb.Kontekst(kon=SimpleNamespace(dane={}), magazyn=mag, narzedzia=narz, kat=kat, pytania=teczka.Pytania(kat),
                       oferta=oferta, dane=dane), mag, narz


def test_potok_adres_wlasciciela_spor_wstrzymuje_na_kroku_tryb(konto, tmp_path, monkeypatch):
    k, mag, narz = _kontekst(tmp_path, "Work mode: Hybrid in Warsaw.", monkeypatch=monkeypatch)
    with pytest.raises(roz.OczekujeNaDecyzje) as e:
        kk.krok_kanal(k)
    assert e.value.krok == "tryb" and narz.czytania == 1
    r, = roz.otwarte(roz.wczytaj(k.kat), "tryb")
    assert "remote" in r["z_czym_sie_kloci"]["cytat_strony"] and "Hybrid in Warsaw" in r["z_czym_sie_kloci"]["cytat_strony"]
    assert r["linki"]["strona"]["url"] == ADRES
    assert skrypt_zapis.tryb_pracodawcy(mag.zapisy[-1])["tryb"] == "hybrydowa"
    assert "_html" not in (k.kat / "_surowe" / "kanal.json").read_text(encoding="utf-8")

    # Po odpowiedzi właściciela („zdalna”) wznowiony krok nie czyta strony ani nie zapisuje karty.
    lista = roz.wczytaj(k.kat)
    lista[0].update(odpowiedz="zdalna", zastosowano=True)
    roz.zapisz(k.kat, lista)
    k2, mag2, narz2 = _kontekst(tmp_path, "Work mode: Hybrid in Warsaw.", monkeypatch=monkeypatch)
    kk.krok_kanal(k2)
    assert (narz2.czytania, mag2.zapisy) == (0, [])


def test_potok_hybryda_zatrzymuje_a_nie_udaje_braku_linku(konto, tmp_path, monkeypatch):
    k, _mag, _ = _kontekst(tmp_path, "Hybrid work, three office days.", work_mode="", decyzja=so.NIE_WIEM, monkeypatch=monkeypatch)
    with pytest.raises(kb.Zatrzymanie) as e:
        kk.krok_kanal(k)
    assert e.value.powod == "tryb pracy nie pasuje do Profilu"
    assert "brak_linku_wysylki" not in k.dane and k.dane["kanal_url"] == ADRES


def test_potok_uzywa_profilu_konta(konto, tmp_path, monkeypatch):
    kandydat = {"preferencje": {"tryb_pracy": ["zdalna", "hybrydowa"]}}
    k, mag, _ = _kontekst(tmp_path, "Hybrid work, three office days.", work_mode="", decyzja=so.NIE_WIEM,
                          kandydat=kandydat, monkeypatch=monkeypatch)
    kk.krok_kanal(k)
    assert skrypt_zapis.ocena_trybu(mag.zapisy[-1])["decyzja"] == so.PRZECHODZI


# --- 5. Ekran oferty: tryb od pracodawcy w komórce „Tryb i miejsce”, odświeżany bez przeładowania (pkt 3) ---


def _oferta_panelu(wpis: dict, **pola) -> dict:
    return {"tab": 625, "id": 3, "work_mode": "", "lokalizacja": "Warszawa, Polska", "status": "", **pola, **wpis}


def test_karta_pokazuje_tryb_zrodlo_cytat_i_adres(konto):
    wpis = tryb_pracodawcy.zastosuj_na_wierszu(wiersz_oferty(), 625, _tp("zdalna", "Fully Remote"), pelny_wpis=False)["wpis"]
    html = otk.komorka(_oferta_panelu(wpis))
    assert 'class="meta-val">Zdalna · Warszawa, Polska<' in html
    assert f'href="{ADRES}"' in html and ">strona pracodawcy</a>" in html
    assert '<strong class="meta-tryb">Zdalna</strong>' in html and "„Fully Remote”" in html
    assert 'data-stan-rodzaj="oferta-tryb"' in html and "data-odswiez" not in html  # wynik zapisany: koniec odpytywania


def test_karta_przy_sporze_ma_osobna_etykiete_trybu_pracodawcy(konto):
    w = wiersz_oferty(work_mode="remote", decyzja_trybu=so.PRZECHODZI, triaz="KANDYDAT")
    wpis = tryb_pracodawcy.zastosuj_na_wierszu(w, 625, _tp(), pelny_wpis=False)["wpis"]
    html = otk.komorka(_oferta_panelu(wpis, work_mode="remote"))
    assert 'class="meta-val">remote · Warszawa, Polska<' in html
    assert '<strong class="meta-tryb">Hybrydowa</strong> <span class="meta-spor">inny niż w ogłoszeniu</span>' in html


def test_fragment_trybu_odswieza_komorke_tym_samym_kodem(konto, monkeypatch):
    oferta = _oferta_panelu({})
    monkeypatch.setattr(otk.om, "oferta", lambda _kon, _t, _w: oferta)
    w = SimpleNamespace(kon=None, dane_ramy=lambda: {"trwa": True})
    przed = odswiez_trasy.fragment(w, ["tryb", "625", "3"])
    assert przed == {"html": otk.wnetrze(oferta), "dalej": True}
    assert 'data-odswiez="fragment/tryb/625/3"' in otk.komorka(oferta, cykl_trwa=True)
    assert "data-odswiez" not in otk.komorka(oferta)  # poza cyklem strona niczego nie odpytuje
    assert odswiez_trasy.fragment(SimpleNamespace(kon=None, dane_ramy=lambda: {"trwa": False}), ["tryb", "625", "3"])["dalej"] is False
    oferta.update(tryb_pracodawcy.zastosuj_na_wierszu(wiersz_oferty(), 625, _tp("zdalna", "Remote"), pelny_wpis=False)["wpis"])
    po = odswiez_trasy.fragment(w, ["tryb", "625", "3"])
    assert po["dalej"] is False and '<strong class="meta-tryb">Zdalna</strong>' in po["html"]


def test_kopia_kanalu_przenosi_tryb_pracodawcy_i_nie_gubi_go_w_po_odsiewie(konto):
    w1 = wiersz_oferty(id_=11)
    w2 = wiersz_oferty(id_=12)
    w3 = wiersz_oferty(id_=13, work_mode="remote", decyzja_trybu=so.PRZECHODZI, triaz="KANDYDAT")
    wiersze = {11: dict(w1), 12: dict(w2), 13: dict(w3)}

    class _MagKopie(_Magazyn):
        def wiersze_odsiewu(self, tab):
            return list(wiersze.values())

        def wiersze_kopii(self, tab):
            return list(wiersze.values())

        def zapisz_odsiew(self, tab, wpisy):
            for wp in wpisy:
                wiersze[wp["id"]].update(wp)
            return super().zapisz_odsiew(tab, wpisy)

        def wiersz(self, tab, oid):
            w = wiersze[oid]
            return {"powod_odsiewu": w.get("Powód odsiewu", ""), skrypt_zapis.POLE: w.get(skrypt_zapis.POLE, "")}

    mag = _MagKopie()
    wywolania = []

    def zwiad(o):
        wywolania.append(o["id"])
        return {"kanal_url": ADRES, "ats": "Greenhouse", "zyje": True, "_html": (
            "<html><body><main><h1>Senior Product Manager</h1><p>Hybrid: 3 days in office. " + BEZ_TRYBU + "</p></main></body></html>")}

    metryki: dict = {}
    assert kanal_uruchom.szukaj_kanalu_oferty(mag, 625, wiersze[11], zwiad_fn=zwiad, dzis="2026-12-16", metryki_trybu=metryki) == ("odrzut", tryb_pracodawcy.ODRZUT_TRYBU)
    # Druga kopia bierze kanał i tryb pracodawcy bez ponownego zwiadu i odpada regułą Profilu.
    assert kanal_uruchom.szukaj_kanalu_oferty(mag, 625, wiersze[12], zwiad_fn=zwiad, dzis="2026-12-16", metryki_trybu=metryki) == ("odrzut", tryb_pracodawcy.ODRZUT_TRYBU)
    # Trzecia kopia ma sprzeczne pole portalu („remote”): powstaje spór i woła po_sporze.
    spory = []
    assert kanal_uruchom.szukaj_kanalu_oferty(mag, 625, wiersze[13], zwiad_fn=zwiad, dzis="2026-12-16", metryki_trybu=metryki, po_sporze=lambda t, w: spory.append((t, w["id"]))) == ("z_kopii", "625/11")
    assert wywolania == [11] and spory == [(625, 13)]
    assert (metryki["znaleziono"], metryki["odpadlo"], metryki["spor"]) == (3, 2, 1)
    assert skrypt_zapis.tryb_pracodawcy(wiersze[11])["tryb"] == "hybrydowa"
    assert skrypt_zapis.tryb_pracodawcy(wiersze[12])["tryb"] == "hybrydowa"
    assert skrypt_zapis.odczytaj(wiersze[12])["kanal"]["skopiowano_z"] == "625/11"

    # po_odsiewie._ocen zachowuje zapisany tryb_pracodawcy przy dopisywaniu metadanych kanału.
    b = SimpleNamespace(odrzuty=0, nieocenione=0, kandydaci=[], do_potw=[], kand_oferty={}, kopie_kanal={}, z_kopii_kanal=[], dry_run=True)
    w_ok = wiersz_oferty(id_=14)
    o_ok = {**pakiet(w_ok), skrypt_zapis.POLE: w_ok[skrypt_zapis.POLE]}
    wpis_tryb = tryb_pracodawcy.zastosuj_na_wierszu(w_ok, 625, _tp("zdalna", "Fully Remote"), dzis="2026-12-16")["wpis"]
    wpis_po = po_odsiewie._ocen(625, b, o_ok, "KANDYDAT", "ok", lambda *_a: ({"id": 14, "Kanał": "Greenhouse", "Kanał URL": ADRES, **wpis_tryb}, "Greenhouse"), {"uzyj_oceny_dubla": True, "kryteria_mapy": {}})
    assert skrypt_zapis.tryb_pracodawcy(wpis_po)["tryb"] == "zdalna"
    assert skrypt_zapis.odczytaj(wpis_po)["kanal"]["sygnatura"]
