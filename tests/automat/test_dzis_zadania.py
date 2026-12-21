"""Sprawdzenie ekranu Dziś i audyt na kopiach baz."""
import datetime as dt
import re
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pomoc  # noqa: F401
from pomoc_panel import swiat

from automat import konfiguracja, dzis_ekran, oferta_ekran, oferty_ekran, oferty_filtry, oferty_liczniki, stan as st, strona
from automat.magazyn_sqlite import MagazynSqlite
from automat.serwer_strony import obsluz_klik
from automat.strona_widok import Widok

DZIEN = dt.date(2031, 12, 4)


def audyt(w):
    html = dzis_ekran.strona(w)
    sekcje = dict(re.findall(r'data-zadania="([^"]+)" data-liczba="(\d+)"', html))
    suma = sum(map(int, sekcje.values()))
    assert f'data-dzis-razem="{suma}"' in html
    assert w.dane_ramy()["liczniki"]["pulpit"] == suma
    if suma:
        assert re.search(rf'<span class="cv-nav-badge">{suma}</span>.*?<span>Do zrobienia</span>', html, re.S)
    razem, odpadlo, gotowe = re.search(
        r"Od wczoraj automat przejrzał (\d+) ogłosze\w+(?: z \d+ portal\w+)?, "
        r"odrzucił (\d+) i przygotował (\d+) gotow\w+ CV\.", html,
    ).groups()
    lejek = oferty_liczniki.lejek_dzis(w)
    dzis_razem = lejek["odpadlo"] + lejek["potwierdzenia"] + lejek["ocenione"]
    assert int(razem) >= dzis_razem
    assert int(gotowe) == int(sekcje.get("gotowe", 0))
    dzien = w.dzis_warszawa.isoformat()
    zap = parse_qs(urlsplit(oferty_filtry.Filtry(od=dzien, do=dzien, przejrzane=True).adres()).query)
    for strona_nr in range(1, max(1, (dzis_razem + oferty_filtry.NA_STRONE - 1) // oferty_filtry.NA_STRONE) + 1):
        zap["strona"] = [str(strona_nr)]
        wynik = oferty_ekran.strona(w, zap)
        assert f'data-count="{dzis_razem}"' in wynik
        assert wynik.count('class="wiersz-oferty"') == min(
            oferty_filtry.NA_STRONE, dzis_razem - (strona_nr - 1) * oferty_filtry.NA_STRONE
        )
    print(f"Starsze: {len(oferty_liczniki.zadania_dzis(w)['starsze'])}")
    print(f"Dziś {suma}: {sekcje}; od wczoraj {razem} (odpadło {odpadlo}, gotowe {gotowe})")
    return sekcje, html


def test_zadania_lejek_i_odkladanie(tmp_path):
    kon, *_ = swiat(tmp_path)
    kon.dane.update(magazyn="sqlite", sqlite={"plik": str(tmp_path / "oferty.db"), "tabele": [625, 624]})
    zn = strona.znacznik(kon["strona.token"])
    s = st.Stan(kon["sciezki.stan_db"], kon.poziom)
    m = MagazynSqlite(kon)
    try:
        for i, dni, triaz, ocena in [
            (901, 0, "KANDYDAT", "91%"),
            (902, 0, "DO_POTWIERDZENIA_TRYB", ""),
            (903, 0, "DO_POTWIERDZENIA_WYMOG", ""),
            (904, 0, "KANDYDAT", "62%"),
            (905, 0, "ODRZUC", ""),
            (906, 2, "KANDYDAT", "90%"),
            (907, 15, "KANDYDAT", "90%"),
            (908, 14, "KANDYDAT", "90%"),
            (910, 1, "KANDYDAT", "64%"),
            (912, 15, "KANDYDAT", "95%"),
            (913, 15, "KANDYDAT", "92%"),
            (914, 1, "KANDYDAT", "94%"),
        ]:
            m.wstaw(625, [{
                "id": i, "tytul": f"Próba {i}", "firma": f"Firma {i}", "triaz": triaz,
                "ocena": ocena, "pobrano": (DZIEN - dt.timedelta(days=dni)).isoformat(),
                "powod_odsiewu": "Doświadczenie w automatyzacji pasuje do wymagań.",
            }], zachowaj_id=True)
        s.przejdz(625, 904, st.POMINIETA, "automat", "ocena wstępna poniżej progu")
        s.przejdz(625, 909, st.WYBRANA, "test")
        s.przejdz(625, 909, st.CV_W_TOKU, "test")
        s.przejdz(625, 909, st.CZEKA, "test", "Odpowiedz na pytania", {"tytul": "Pytania 909"})
        s.przejdz(625, 911, st.WYBRANA, "test")
        s.przejdz(625, 911, st.ZATRZYMANA, "test", "Przerwana sesja", {"tytul": "Zatrzymana 911"})
        s.przejdz(625, 912, st.WYBRANA, "test")
        s.przejdz(625, 912, st.CV_W_TOKU, "test")
        s.przejdz(625, 912, st.DECYZJA, "test", "Potrzebne rozstrzygnięcie")
        for nr in (913, 914):
            s.przejdz(625, nr, st.POMINIETA, "automat", "limit biegu")
        bieg = s.ostatni_bieg()["wynik"]
        bieg["pominiete"].append({
            "tab": 625, "id": 915, "tytul": "Próba 915", "ocena": "90%",
            "pobrano": (DZIEN - dt.timedelta(days=15)).isoformat(),
        })
        s.zapisz_bieg(bieg)

        def widok(dzien=DZIEN):
            return Widok(kon, s, zn, dzis=dzien, dzis_warszawa=dzien)

        def klik(akcja, wiersz=0):
            return obsluz_klik(kon, m, s, dict(akcja=akcja, tab="625", wiersz=str(wiersz), znacznik=zn), DZIEN)[0]

        sekcje, html = audyt(widok())
        assert [*sekcje] == ["gotowe", "blokady", "nowe", "potwierdzenia"]
        assert sekcje["potwierdzenia"] == "2"
        assert "Pytania 909" in html
        assert "Zatrzymana 911" in html
        assert "Próba 912" in html and "Odpowiedz na pytania" in html and "Rozstrzygnij" not in html
        assert "Próba 914" in html
        zalegle = oferty_ekran.strona(widok(), {"zalegle": ["1"]})
        assert "Próba 913" in zalegle and "Próba 912" not in zalegle
        potw_html = html.split('id="cv-dzis-potwierdzenia"', 1)[1].split("</section>", 1)[0]
        assert potw_html.count("data-pozycja") == 2
        assert ">Tak, pisz CV<" in potw_html and ">Nie, odrzuć<" in potw_html and "Pomiń" not in potw_html
        assert "Od wczoraj automat przejrzał 7 ogłoszeń, odrzucił 1 i przygotował 2 gotowe CV." in html
        for zapytanie in ({"q": ["904"]}, {"ocena": ["ponizej-progu"], "q": ["904"]}):
            tabela = oferty_ekran.strona(widok(), zapytanie)
            assert "Poniżej progu (62%)" in tabela and ">Pasuje</div>" not in tabela
        szczegoly = oferta_ekran.strona_oferta(widok(), 625, 904)
        assert "Poniżej progu (62%)" in szczegoly and ">Pasuje</span>" not in szczegoly
        szczegoly = oferta_ekran.strona_oferta(widok(), 625, 910)
        assert "Poniżej progu (64%)" in szczegoly and ">Pasuje</span>" not in szczegoly
        from automat import odlozone

        assert odlozone.automatycznie(widok()) >= 1
        zakladka = {"zakladka": ["odlozone"]}
        html = oferty_ekran.strona(widok(), zakladka)
        assert "Próba 907" in html and "Próba 908" not in html
        assert "Próba 913" in html and "Próba 912" not in html
        assert "Próba 915" in html
        assert "Cofnij odłożenie" in oferta_ekran.strona_oferta(widok(), 625, 913)
        assert s.db.execute("SELECT COUNT(*) FROM decyzje WHERE akcja='odloz' AND wiersz=907").fetchone()[0] == 1
        assert klik("odloz_starsze") == 303
        assert "Próba 906" in oferty_ekran.strona(widok(), zakladka)

        from automat import migracja_research, strona_dziennik

        s.dziennik(migracja_research.WPIS_POMINIECIA, 625, 901,
                   powod="Pominięto blokadę researchu", zrodlo="automat")
        dziennik = strona_dziennik.archiwum(widok(dt.date.fromisoformat(st.teraz()[:10])))
        assert "Odłożone oferty" in dziennik and "Próba 906" in dziennik
        assert "Sprawdzanie firm" in dziennik and "Pominięto blokadę researchu" in dziennik
        for nr in (906, 907, 913, 915):
            assert klik("przywroc_odlozona", nr) == 303
        assert "Próba 913" in oferty_ekran.strona(widok(), {"zalegle": ["1"]})
        odlozone.automatycznie(widok(DZIEN + dt.timedelta(days=1)))
        html = oferty_ekran.strona(widok(), zakladka)
        assert "Próba 906" not in html and "Próba 907" not in html
    finally:
        m.zamknij()
        s.zamknij()


if __name__ == "__main__":
    import sys

    kon = konfiguracja.wczytaj(sys.argv[1])
    kon.dane["sciezki"]["stan_db"] = sys.argv[2]
    kon.dane["sqlite"]["plik"] = sys.argv[3]
    dzien = dt.date.fromisoformat(sys.argv[4])
    s = st.Stan(sys.argv[2], kon.poziom, tylko_odczyt=True)
    try:
        audyt(Widok(kon, s, "", False, dzis=dzien, dzis_warszawa=dzien))
    finally:
        s.zamknij()
