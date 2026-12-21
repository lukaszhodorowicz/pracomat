"""Regresje dociągania ofert zapisanych na dawnych granicach opisu."""

import json
import shutil
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pomoc_odsiew import konfiguracja, osobna_pula, wiersz
from test_cykl import TOML
from automat import cykl, przelicz_pytania_trybu
from automat.magazyn_sqlite import MagazynSqlite
from odsiew import opisy, uruchom, ustawienia as ust
from odsiew.oferta_rekord import POLE_OFERTA_POLA, ZNACZNIK_STARY


@pytest.mark.parametrize(
    "host,atrybuty,jsonld,rezerwacja,wylogowany,triaz_w_cyklu,dlugosc",
    [
        ("linkedin.com", 'class="show-more-less-html__markup"', None, False, True, False, 8314),
        ("linkedin.com", 'class="show-more-less-html__markup"', None, False, True, True, 8314),
        ("linkedin.com", 'class="show-more-less-html__markup"', None, False, False, False, 8314),
        ("justjoin.it", "", "pelny", True, False, True, 13000),  # opis z bloku JobPosting, nie z całej strony
        ("community.n8n.io", "", None, True, True, False, 13000),
        ("workingnomads.com", 'class="jd-description"', "", False, False, False, 8341),
        ("weworkremotely.com", 'class="lis-container__job__content__description"', None, False, False, False, 9265),
        ("jobicy.com", 'id="jv-full-description"', "fragment", False, False, False, 10901),
        ("remoteok.com", 'itemprop="description"', "fragment", False, False, False, 6493),
        ("remoteok.com", "", "fragment", False, False, False, 0),
    ],
)
def test_naprawa_opisu_w_cyklu(
    tmp_path, monkeypatch, host, atrybuty, jsonld, rezerwacja, wylogowany, triaz_w_cyklu, dlugosc
):
    opis = "a" * (dlugosc - 8) + " Koniec."
    stary_opis = "b" * (12000 if rezerwacja else 8000)
    url = f"https://{host}/jobs/view/123449"
    job_id = {"justjoin.it": "justjoin_test", "community.n8n.io": "n8njobs_123449"}.get(host, "test")
    stary_triaz = "DO_POTWIERDZENIA" if rezerwacja else ""
    powod = "brak danych o trybie w opisie" if rezerwacja else ""
    konfiguracja([wiersz(1, opis=stary_opis, url=url, job_id=job_id)],
                 katalog=tmp_path)
    automat_toml = tmp_path / "automat.toml"
    automat_toml.write_text(TOML.format(kat=tmp_path), encoding="utf-8")
    shutil.copy(cykl.KORZEN / "config/przyklad/systemy.toml", tmp_path / "systemy.toml")
    kon = cykl.konfiguracja.wczytaj(str(automat_toml))
    with osobna_pula():
        mag = MagazynSqlite(kon)
        try:
            mag.zapisz_odsiew(625, [{"id": 1, "Triaż": stary_triaz, "Powód odsiewu": powod,
                                     POLE_OFERTA_POLA: ZNACZNIK_STARY}])
            blok = ""
            if jsonld is not None:
                dane = {"@type": "JobPosting", "title": "Oferta"}
                if jsonld == "pelny":
                    dane["description"] = opis
                elif jsonld:
                    dane["description"] = (opis if dlugosc else stary_opis)[:1000]
                blok = f'<script type="application/ld+json">{json.dumps(dane)}</script>'
            html = f'{blok}<div {atrybuty}><p>{opis.split()[0]}</p><div>Koniec.</div></div>'
            if atrybuty:
                html = '<header>Nawigacja</header>' + html + '<footer>Stopka</footer>'
            http = Mock(return_value=html)
            monkeypatch.setattr(opisy, "fetch_txt", http)
            monkeypatch.setattr(opisy._d, "fetch_txt", http)
            monkeypatch.setattr(uruchom.koszty, "kurs_nbp", lambda: (4.0, "test"))
            monkeypatch.setattr(opisy.opisy_linkedin.Http, "tekst", http)
            monkeypatch.setattr(opisy._d, "fetch_json", Mock(side_effect=lambda url: {
                "post_stream": {"posts": [{"cooked": http(url)}]}
            }))
            monkeypatch.setattr(cykl.logowanie_chatgpt, "wylogowany", lambda *_: wylogowany)
            monkeypatch.setattr(cykl, "pula_do_triazu", lambda *_: {625: {1}} if triaz_w_cyklu else {})
            monkeypatch.setattr(cykl, "pula_ponowien", lambda *_: {})
            monkeypatch.setattr(przelicz_pytania_trybu, "zarezerwowane_dla_pytan",
                                lambda _: {(625, 1)} if rezerwacja else set())
            model = Mock(side_effect=AssertionError("Ta oferta nie powinna trafić do modelu"))
            monkeypatch.setattr(ust.brama_modelu, "zapytaj_model", model)
            monkeypatch.setattr(ust.brama_modelu, "uruchom_agenta", model)
            monkeypatch.setattr(cykl, "podproces", lambda arg: uruchom.main(arg[1:]))
            bieg = cykl.Cykl(SimpleNamespace(config=automat_toml, czujka=None, odsiew=None, na_sucho=False),
                             kon, tmp_path / "cykl.jsonl")
            bieg.tmp = tmp_path
            try:
                assert bieg.odsiew()[:2] == ("ok", 0)
            finally:
                bieg.baza.zamknij()

            zapisany, = mag.wiersze_odsiewu(625)
            assert zapisany[POLE_OFERTA_POLA] == ZNACZNIK_STARY
            assert zapisany["Job Description"] == (opis if dlugosc else stary_opis)
            assert zapisany["Triaż"] == stary_triaz
            assert zapisany["Powód odsiewu"] == powod
            http.assert_called_once()
            model.assert_not_called()
        finally:
            mag.zamknij()
