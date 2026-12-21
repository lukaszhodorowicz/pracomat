"""Regresja wznowionego kroku i fragmentów panelu."""
import json
import re
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from automat import blokada, dziennik, stan as st, straznik_krokow as sk, teczka
from automat.serwer_fragmenty import wytnij_element
from pomoc import env_chrome, katalog_tmp_chrome
import test_postep_na_zywo as pomoc


@pytest.fixture
def panel():
    p = pomoc.TestPostepNaZywoIUstawienieOdstepu()
    p.setUp()
    try:
        oferta = {"tab": 625, "id": 79, "firma": "Epsilon", "tytul": "PM", "url": "https://example.test/79"}
        for stan in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU):
            p.s.przejdz(625, 79, stan, "automat", "test", oferta)
        with blokada.zajmij(p.dir / "potok.lock") as p.zamek:
            yield p
    finally:
        p.doCleanups()


def test_wznowienie_pokazuje_biezacy_krok_a_potem_wynik(panel):
    bieg = st.teraz()
    def zapisz(wynik, powod=""):
        panel.s.zapisz_krok(625, 79, dict(bieg=bieg, krok="weryfikacja", poczatek=st.teraz(),
                                          czas_s=1, wynik=wynik, powod=powod))

    zapisz("stop", "poprzednia próba")
    ident = sk.rozpocznij(panel.s, 625, 79, "weryfikacja", st.teraz())
    sk.podkrok(panel.s, ident, "Filtr faktów")
    _, tresc, _ = panel._zadanie("GET", "fragment/postep/625/79")
    d = json.loads(tresc)
    assert 'is-trwa' in d["html"]
    assert 'trwa od' in d["html"]
    assert 'Filtr faktów' in d["html"]
    assert 'Wstrzymane' not in d["stan"]["oferta-kroki"]
    zapisz("stop", "nowy powód")
    sk.zakoncz(panel.s, ident, wynik="stop")
    panel.s.przejdz(625, 79, st.ZATRZYMANA, "automat", "nowy powód")
    _, tresc, _ = panel._zadanie("GET", "fragment/postep/625/79")
    d = json.loads(tresc)
    assert '✗' in d["html"] and 'nowy powód' in d["html"]
    assert 'is-trwa' not in d["html"]


@pytest.mark.parametrize("przez_wybrana", [True, False])
def test_wznowienie_w_tej_samej_sekundzie_odroznia_wyniki(panel, monkeypatch, przez_wybrana):
    chwila = st.teraz()
    monkeypatch.setattr(st, "teraz", lambda: chwila)

    def zapisz(wynik, powod):
        panel.s.zapisz_krok(625, 79, {
            "bieg": chwila, "krok": "weryfikacja", "poczatek": chwila,
            "czas_s": 1, "wynik": wynik, "powod": powod,
        })

    def postep():
        kod, tresc, _ = panel._zadanie("GET", "fragment/postep/625/79")
        assert kod == 200
        return json.loads(tresc)["html"]

    zapisz("stop", "Powód poprzedniej próby")
    panel.s.przejdz(625, 79, st.ZATRZYMANA, "automat", "Powód poprzedniej próby")
    assert "Powód poprzedniej próby" in postep()
    if przez_wybrana:
        panel.s.przejdz(625, 79, st.WYBRANA, "czlowiek", "wznów")
        assert "Powód poprzedniej próby" not in postep()
    panel.s.przejdz(625, 79, st.CV_W_TOKU, "automat", "wznowienie: weryfikacja")
    html = postep()
    assert "Oczekuję na rozpoczęcie kroku" in html
    assert "Powód poprzedniej próby" not in html
    assert "is-blad" not in html

    zapisz("stop", "Powód bieżącej próby")
    html = postep()
    assert "is-blad" in html and "Powód bieżącej próby" in html
    assert "Powód poprzedniej próby" not in html


@pytest.mark.parametrize("stan,wynik,znak", [
    (st.CV_W_TOKU, "ok", "✓"),
    (st.ZATRZYMANA, "stop", "✗"),
])
def test_pasek_uwzglednia_alarm_i_wynik(panel, stan, wynik, znak):
    if stan == st.ZATRZYMANA:
        panel.s.przejdz(625, 79, stan, "automat", "Stara blokada")
    poczatek = (datetime.now(timezone.utc) - timedelta(minutes=sk.prog(panel.kon) + 1)).isoformat()
    ident = sk.rozpocznij(panel.s, 625, 79, "weryfikacja", poczatek)
    _, tresc, _ = panel._zadanie("GET", "fragment/postep/625/79")
    d = json.loads(tresc)
    assert d["dalej"]
    assert "Krok trwa dłużej niż zwykle" in d["html"]
    assert "Wstrzymane" not in d["stan"]["oferta-kroki"]
    sk.zakoncz(panel.s, ident, wynik=wynik, zapis_kroku=(625, 79, {
        "bieg": st.teraz(), "krok": "weryfikacja", "poczatek": st.teraz(),
        "czas_s": 1, "wynik": wynik, "powod": "Powód bieżącej próby" if wynik == "stop" else "",
    }))
    _, tresc, _ = panel._zadanie("GET", "fragment/postep/625/79")
    assert znak in json.loads(tresc)["html"]


@pytest.mark.parametrize("adres,znika,pojawia_sie", [
    ("", "Epsilon", None),
    ("?oferta=625-79", 'id="cv-dzis-podglad"', None),
    ("oferty", 'class="status-text">W trakcie', 'class="status-text">Wysłane'),
    ("oferta/625/79", "Oczekuję na rozpoczęcie kroku", "6 / 6 · Wysłane"),
    ("wyslane", None, "Brak potwierdzenia"),
    ("baza/pytania", None, "Nowe pytanie z teczki"),
    ("dziennik", None, "Błąd kroku"),
])
def test_fragment_na_zywo_reaguje_na_stan(panel, adres, znika, pojawia_sie):
    naglowki = {"X-Fragment": "1", "X-Odswiez-Panel": "1"}
    kod, przed, _ = panel._zadanie("GET", adres, naglowki=naglowki)
    assert kod == 200
    nav_przed = wytnij_element(przed, "cv-nav")
    przed = wytnij_element(przed, "cv-main")
    assert przed

    if adres == "baza/pytania":
        oferta = dict(panel.s.aplikacja(625, 79), id=79)
        kat = teczka.zaloz(panel.dir / "wyniki", oferta, st.teraz(), datetime.now(timezone.utc).date())
        pytania = teczka.Pytania(kat)
        pytania.dodaj("CV", "Nowe pytanie z teczki", rodzaj="blokuje")
        pytania.zapisz()
        panel.s.przejdz(625, 79, st.CZEKA, "automat", "czeka na odpowiedzi: 1")
    elif adres == "dziennik":
        ident = sk.rozpocznij(panel.s, 625, 79, "weryfikacja", st.teraz())
        sk.zakoncz(panel.s, ident, wynik="blad")
        panel.s.przejdz(625, 79, st.ZATRZYMANA, "automat", "Błąd kroku")
    else:
        for stan in (st.CV_GOTOWE, st.DO_WYSYLKI, st.W_WYSYLCE, st.WYSLANA):
            panel.s.przejdz(625, 79, stan, "automat", "test")

    kod, po, _ = panel._zadanie("GET", adres, naglowki=naglowki)
    assert kod == 200
    if adres == "baza/pytania":
        napis = 'title="Otwarte pytania do uzupełnienia">1</span>'
        assert napis not in nav_przed
        assert napis in wytnij_element(po, "cv-nav")
    po = wytnij_element(po, "cv-main")
    assert po
    if znika:
        assert znika in przed and znika not in po
    if pojawia_sie:
        assert pojawia_sie not in przed and pojawia_sie in po


def test_fragment_automatu_pokazuje_biezacy_cykl_i_nastepny_termin(panel):
    naglowki = {"X-Fragment": "1", "X-Odswiez-Panel": "1"}

    def fragmenty():
        kod, html, _ = panel._zadanie("GET", "dziennik", naglowki=naglowki)
        assert kod == 200
        return wytnij_element(html, "cv-topbar"), wytnij_element(html, "cv-main")

    bieg = st.teraz()

    with closing(dziennik.otworz(panel.kon["sciezki.stan_db"])) as db:
        with blokada.zajmij(panel.dir / "cykl.lock") as zamek:
            blokada.opisz(zamek, bieg)
            dziennik.zapisz_krok(db, {"cykl": bieg, "czas": bieg, "krok": "czujka", "status": "ok"})
            pasek, main = fragmenty()
            assert "cycle-status-pill running" in pasek
            assert "Następny:" not in pasek
            assert "cycle-row is-running" in main
            dziennik.zapisz_krok(db, {"cykl": bieg, "czas": st.teraz(), "krok": "koniec", "status": "ok"})

    pasek, main = fragmenty()
    assert "cycle-status-pill running" not in pasek
    assert "Ostatni cykl:" in pasek and "Następny:" in pasek
    assert "cycle-row is-running" not in main


@pytest.mark.parametrize("adres", ["", "?oferta=625-79"])
def test_fragment_asystenta_usuwa_gotowy_pakiet_po_odrzuceniu(panel, adres):
    panel.s.przejdz(625, 79, st.CV_GOTOWE, "automat", "CV gotowe")
    naglowki = {"X-Fragment": "1", "X-Odswiez-Panel": "1"}
    kod, przed, _ = panel._zadanie("GET", adres, naglowki=naglowki)
    assert kod == 200
    assert "pakiet jest gotowy do wysyłki" in wytnij_element(przed, "dzis-asystent-kontekst")
    assert "Stan kolejki" in wytnij_element(przed, "dzis-asystent-chipy")

    panel.s.przejdz(625, 79, st.ODRZUCONA, "czlowiek", "Odrzucona")
    kod, po, _ = panel._zadanie("GET", adres, naglowki=naglowki)
    assert kod == 200
    kontekst = wytnij_element(po, "dzis-asystent-kontekst")
    assert kontekst and "pakiet jest gotowy do wysyłki" not in kontekst


def test_przegladarka_odswieza_asystenta_z_otwartym_szkicem(panel):
    import os
    from pathlib import Path

    pw_mod = pytest.importorskip("playwright.sync_api")
    panel.s.przejdz(625, 79, st.CV_GOTOWE, "automat", "CV gotowe")
    with katalog_tmp_chrome() as kat_tmp, pw_mod.sync_playwright() as pw:
        chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
        if not chromium.is_file():
            pytest.skip("Brak Chromium dla Playwright")
        browser = pw.chromium.launch(executable_path=str(chromium), env=env_chrome(kat_tmp))
        dzis = browser.new_page(viewport={"width": 1440, "height": 1050})
        dzis.goto(f"http://127.0.0.1:{panel.port}/{panel._token}/", wait_until="domcontentloaded")
        dzis.evaluate("window.bezNawigacji = true")
        asystent = dzis.locator("#dzis-asystent")
        pakiet = asystent.get_by_text("pakiet jest gotowy do wysyłki", exact=False)
        pakiet.wait_for(timeout=7000)
        szkic = asystent.locator("#chatInput")
        szkic.fill("Pytanie w trakcie pisania")
        dzis.evaluate('history.pushState(null, "", "?oferta=625-79")')
        dzis.locator("#cv-dzis-podglad").wait_for(timeout=7000)

        panel.s.przejdz(625, 79, st.ODRZUCONA, "czlowiek", "Odrzucona")
        pakiet.wait_for(state="detached", timeout=7000)
        assert szkic.input_value() == "Pytanie w trakcie pisania"
        assert szkic.evaluate("el => el === document.activeElement")
        assert dzis.evaluate("window.bezNawigacji")
        browser.close()


def test_licznik_kroku_po_godzinie_nadal_pokazuje_sekundy(panel):
    od = datetime.now(timezone.utc) - timedelta(hours=1, minutes=2, seconds=17)
    ident = sk.rozpocznij(panel.s, 625, 79, "weryfikacja", od.isoformat())
    sk.podkrok(panel.s, ident, "Filtr faktów")
    _, tresc, _ = panel._zadanie("GET", "fragment/postep/625/79")
    assert re.search(r"1 godz\. 2 min \d+ s", json.loads(tresc)["html"])


def test_przegladarka_pokazuje_bieg_i_jego_wynik_bez_nawigacji(panel):
    import os
    from pathlib import Path
    from threading import Event, Thread
    from types import SimpleNamespace

    from automat import agent_zdarzenia, kroki_bramki, potok

    pw_mod = pytest.importorskip("playwright.sync_api")
    konfiguracja = panel.plik_kon.read_text(encoding="utf-8")
    panel.plik_kon.write_text(konfiguracja.replace("co_postep_s = 2 ", "co_postep_s = 60 "), encoding="utf-8")
    bieg = st.teraz()
    pomoc.wpisz(panel.s, 625, 79, bieg, pomoc.KLUCZE.index("weryfikacja"))
    panel.s.zapisz_krok(625, 79, dict(bieg=bieg, krok="weryfikacja", poczatek=bieg,
                                     czas_s=1, wynik="stop", powod="Poprzednia próba"))
    p = potok.Potok(panel.kon, None, panel.s, None, None)
    k = SimpleNamespace(oferta={"tab": 625, "id": 79}, stan=panel.s)
    zakoncz = Event()

    def weryfikacja(k):
        with sk.etap(k, "Filtr faktów"):
            if not zakoncz.wait(40):
                raise TimeoutError("test")
        raise kroki_bramki.Zatrzymanie("Nowy powód zatrzymania")

    def uruchom():
        try:
            p._krok(k, bieg, "weryfikacja", weryfikacja)
        except kroki_bramki.Zatrzymanie as e:
            panel.s.przejdz(625, 79, st.ZATRZYMANA, "automat", e.powod)

    with katalog_tmp_chrome() as kat_tmp, pw_mod.sync_playwright() as pw:
        chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
        if not chromium.is_file():
            pytest.skip("Brak Chromium dla Playwright")
        browser = pw.chromium.launch(executable_path=str(chromium), env=env_chrome(kat_tmp))
        baza = f"http://127.0.0.1:{panel.port}/{panel._token}/"
        strony = {}
        for adres in ("oferta/625/79", "?oferta=625-79", "oferty", "baza/pytania"):
            strona = browser.new_page(viewport={"width": 1440, "height": 1050})
            strona.goto(baza + adres, wait_until="domcontentloaded")
            strona.evaluate("window.bezNawigacji = true")
            if adres.startswith("oferta/"):
                assert strona.locator("#postep").get_attribute("data-co") == "60"
            strony[adres] = strona
        # Osobna karta na liście Oferty jest wstawiana przez odpowiedź POST /klik.
        karta = strony["oferta/625/79"].locator("#postep").evaluate(
            """el => {
                const karta = el.cloneNode(true);
                karta.removeAttribute("data-odswiez-init");
                return karta.outerHTML;
            }"""
        )
        strony["oferty"].locator("#cv-oferty-postep").evaluate("(el, html) => el.innerHTML = html", karta)
        watek = Thread(target=uruchom)
        watek.start()
        try:
            strona = strony["oferta/625/79"]
            strona.locator("#postep .is-trwa").get_by_text("Filtr faktów", exact=False).wait_for(timeout=7000)
            for ekran, selektor in (
                (strona, "#postep .is-trwa"),
                (strony["?oferta=625-79"], "#cv-dzis-podglad #postep .is-trwa"),
                (strony["oferty"], "#cv-oferty-postep .is-trwa"),
            ):
                krok = ekran.locator(selektor).filter(has_text="Filtr faktów")
                liczniki = [int(s) for s in re.findall(r"\((\d+) s\)", krok.inner_text(timeout=7000))]
                assert len(liczniki) == 2
                ekran.wait_for_function(
                    r"""({selektor, liczniki}) => {
                        const tekst = document.querySelector(selektor)?.textContent || "";
                        const teraz = Array.from(tekst.matchAll(/\((\d+) s\)/g), m => Number(m[1]));
                        return teraz.length === 2 && teraz.every((s, i) => s > liczniki[i]);
                    }""", arg={"selektor": selektor, "liczniki": liczniki}, timeout=7000,
                )
            od = datetime.now(timezone.utc) - timedelta(hours=1, minutes=2)

            def cofnij_poczatek(db):
                with db:
                    db.execute("UPDATE straznik_krokow SET od_kiedy=? WHERE tab=625 AND wiersz=79",
                               (od.isoformat(),))

            panel.s.w_zamku(cofnij_poczatek)
            selektor = "#postep .is-trwa"
            dlugi = strona.locator(selektor).get_by_text(re.compile(r"1 godz\. 2 min \d+ s"))
            dlugi.wait_for(timeout=7000)
            przed = dlugi.inner_text()
            strona.wait_for_function(
                r"""przed => {
                    const sekundy = tekst => Number(tekst.match(/1 godz\. 2 min (\d+) s/)?.[1]);
                    return sekundy(document.querySelector("#postep .is-trwa").innerText) > sekundy(przed);
                }""", arg=przed, timeout=7000,
            )
            if plik := os.environ.get("CV_MATCH_ZRZUT_POSTEPU"):
                strona.screenshot(path=plik, full_page=True)
            strony["oferty"].locator("#wszystkie").get_by_text("Filtr faktów", exact=False).wait_for(timeout=7000)
        finally:
            zakoncz.set()
            watek.join(timeout=10)
        strona.locator("#postep .is-blad").get_by_text("Nowy powód zatrzymania", exact=False).wait_for(timeout=7000)
        oferta = dict(k.oferta, firma="Epsilon", tytul="PM", url="https://example.test/79")
        kat = teczka.zaloz(panel.dir / "wyniki", oferta, bieg, datetime.now(timezone.utc).date())
        pytania = teczka.Pytania(kat)
        pytania.dodaj("CV", "Nowe pytanie z teczki", rodzaj="blokuje")
        pytania.zapisz()
        panel.s.przejdz(625, 79, st.CV_W_TOKU, "automat")
        panel.s.przejdz(625, 79, st.CZEKA, "automat", "czeka na odpowiedzi: 1")
        strony["baza/pytania"].get_by_text("Nowe pytanie z teczki", exact=True).wait_for(timeout=7000)
        assert all(s.evaluate("window.bezNawigacji") for s in strony.values())
        browser.close()

    zdarzenia = [z for z in agent_zdarzenia.od_id(panel.s, 0) if z["rodzaj"] == "postep_oferty"]
    assert [(z.get("podkrok"), z["stan"]) for z in zdarzenia] == [
        (None, "trwa"), ("Filtr faktów", "trwa"), ("Filtr faktów", "koniec"), (None, "koniec"),
    ]
    assert zdarzenia[-1]["wynik"] == "stop"


def test_klik_napisz_zachowuje_podglad_dzis_podczas_odswiezania():
    import os
    from pathlib import Path

    pw_mod = pytest.importorskip("playwright.sync_api")
    p = pomoc.TestKlikNapiszBezPrzeladowania()
    p.setUp()
    try:
        pomoc.pomoc_oferty.zasiej(p.kon, p.kat, pomoc.warszawa())
        with katalog_tmp_chrome() as kat_tmp, pw_mod.sync_playwright() as pw:
            chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
            if not chromium.is_file():
                pytest.skip("Brak Chromium dla Playwright")
            browser = pw.chromium.launch(executable_path=str(chromium), env=env_chrome(kat_tmp))
            dzis = browser.new_page(viewport={"width": 1440, "height": 1050})
            dzis.goto(f"http://127.0.0.1:{p.port}/{p._token}/", wait_until="domcontentloaded")
            dzis.evaluate("window.bezNawigacji = true")
            dzis.get_by_role("button", name="Pisz CV", exact=True).first.click(timeout=7000)
            karta = dzis.locator("#cv-dzis-podglad #postep")
            karta.wait_for(timeout=7000)
            tab, oferta = map(int, karta.get_attribute("data-odswiez").split("/")[-2:])
            with blokada.zajmij(p.kat / "potok.lock"):
                ident = sk.rozpocznij(p.s, tab, oferta, "cv", st.teraz())
                sk.podkrok(p.s, ident, "Krytyk dopasowania")
                krok = karta.locator(".is-trwa")
                krok.get_by_text("Krytyk dopasowania", exact=False).wait_for(timeout=7000)
                poprzedni = krok.inner_text()
                dzis.wait_for_function(
                    """tekst => {
                        const krok = document.querySelector("#cv-dzis-podglad #postep .is-trwa");
                        return krok && krok.textContent.includes("Krytyk dopasowania") && krok.innerText !== tekst;
                    }""", arg=poprzedni, timeout=7000,
                )
            assert dzis.evaluate("window.bezNawigacji")
            browser.close()
    finally:
        p.doCleanups()


def test_teczka_zachowuje_wynik_kroku_po_cv_gotowe(panel):
    import os
    from pathlib import Path

    pw_mod = pytest.importorskip("playwright.sync_api")
    bieg = st.teraz()
    ident = sk.rozpocznij(panel.s, 625, 79, "wyjscie", bieg)
    with katalog_tmp_chrome() as kat_tmp, pw_mod.sync_playwright() as pw:
        chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
        if not chromium.is_file():
            pytest.skip("Brak Chromium dla Playwright")
        browser = pw.chromium.launch(executable_path=str(chromium), env=env_chrome(kat_tmp))
        strona = browser.new_page()
        strona.goto(f"http://127.0.0.1:{panel.port}/{panel._token}/oferta/625/79", wait_until="domcontentloaded")
        strona.evaluate("window.bezNawigacji = true")
        strona.locator("#postep .is-trwa").wait_for(timeout=7000)
        with strona.expect_response(lambda r: r.request.headers.get("x-odswiez-panel") == "1"):
            sk.zakoncz(panel.s, ident, wynik="ok", zapis_kroku=(625, 79, {
                "bieg": bieg, "krok": "wyjscie", "poczatek": bieg, "czas_s": 17, "wynik": "ok", "powod": "",
            }))
            panel.s.przejdz(625, 79, st.CV_GOTOWE, "automat", "CV gotowe")
        strona.locator("#postep").wait_for(state="detached", timeout=7000)
        strona.get_by_text("CV gotowe do wysyłki").wait_for(timeout=7000)
        # Po końcowym renderze i kolejnym szybkim odświeżeniu lista 15 kroków nie wraca, a wynik kroku zostaje w historii.
        with strona.expect_response(lambda r: r.request.headers.get("x-odswiez-panel") == "1") as odp:
            pass
        odp.value.finished()
        assert not strona.locator("#postep").count()
        assert "17 s" in strona.locator(".cost-disclosure").inner_text()
        assert strona.evaluate("window.bezNawigacji")
        browser.close()


def test_karta_na_ofertach_pokazuje_krok_wznowionej_proby(panel):
    import os
    from pathlib import Path

    pw_mod = pytest.importorskip("playwright.sync_api")
    konfiguracja = panel.plik_kon.read_text(encoding="utf-8")
    panel.plik_kon.write_text(konfiguracja.replace("co_postep_s = 2 ", "co_postep_s = 60 "), encoding="utf-8")
    bieg = st.teraz()
    ident = sk.rozpocznij(panel.s, 625, 79, "weryfikacja", bieg)
    sk.podkrok(panel.s, ident, "Filtr faktów")
    with katalog_tmp_chrome() as kat_tmp, pw_mod.sync_playwright() as pw:
        chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
        if not chromium.is_file():
            pytest.skip("Brak Chromium dla Playwright")
        browser = pw.chromium.launch(executable_path=str(chromium), env=env_chrome(kat_tmp))
        strona = browser.new_page(viewport={"width": 1440, "height": 1050})
        strona.goto(f"http://127.0.0.1:{panel.port}/{panel._token}/oferty", wait_until="domcontentloaded")
        strona.evaluate("window.bezNawigacji = true")
        # Kartę na liście Oferty wstawia odpowiedź POST /klik; tu ten sam blok trafia do tego samego miejsca.
        strona.locator("#cv-oferty-postep").evaluate(
            "(el, html) => el.innerHTML = html",
            '<div id="postep" data-odswiez="fragment/postep/625/79" data-co="60"></div>',
        )
        karta = strona.locator("#cv-oferty-postep #postep")
        karta.locator(".is-trwa").get_by_text("Filtr faktów", exact=False).wait_for(timeout=7000)
        sk.zakoncz(panel.s, ident, wynik="stop", zapis_kroku=(625, 79, {
            "bieg": bieg, "krok": "weryfikacja", "poczatek": bieg, "czas_s": 1, "wynik": "stop",
            "powod": "Powód pierwszej próby",
        }))
        panel.s.przejdz(625, 79, st.ZATRZYMANA, "automat", "Powód pierwszej próby")
        zatrzymanie = karta.locator(".is-blad").get_by_text("Powód pierwszej próby", exact=False)
        zatrzymanie.first.wait_for(timeout=7000)
        # Niezmieniony wynik nie jest renderowany ponownie, więc otwarte pola karty zostają na miejscu.
        karta.evaluate("el => el.firstElementChild.dataset.tenSam = '1'")
        for _ in range(2):
            with strona.expect_response(lambda r: r.url.endswith("fragment/postep/625/79")) as odp:
                pass
            odp.value.finished()
        assert karta.evaluate("el => el.firstElementChild.dataset.tenSam") == "1"

        panel.s.przejdz(625, 79, st.CV_W_TOKU, "panel", "wznowienie")
        drugi = sk.rozpocznij(panel.s, 625, 79, "weryfikacja", st.teraz())
        sk.podkrok(panel.s, drugi, "Filtr jasności")
        strona.locator("#wszystkie").get_by_text("Filtr jasności", exact=False).wait_for(timeout=7000)
        karta.locator(".is-trwa").get_by_text("Filtr jasności", exact=False).wait_for(timeout=7000)
        assert not karta.get_by_text("Powód pierwszej próby", exact=False).count()
        sk.zakoncz(panel.s, drugi, wynik="ok", zapis_kroku=(625, 79, {
            "bieg": bieg, "krok": "weryfikacja", "poczatek": bieg, "czas_s": 3, "wynik": "ok", "powod": "",
        }))
        karta.locator(".is-gotowe").filter(has_text="✓").first.wait_for(timeout=7000)
        assert strona.evaluate("window.bezNawigacji")
        browser.close()


@pytest.mark.parametrize("adres", ["oferta/625/79", "?oferta=625-79"])
def test_widac_wynik_kroku_zakonczonego_miedzy_odpytywaniami(panel, adres):
    import os
    from pathlib import Path

    pw_mod = pytest.importorskip("playwright.sync_api")
    konfiguracja = panel.plik_kon.read_text(encoding="utf-8")
    panel.plik_kon.write_text(konfiguracja.replace("co_postep_s = 2 ", "co_postep_s = 60 "), encoding="utf-8")
    with katalog_tmp_chrome() as kat_tmp, pw_mod.sync_playwright() as pw:
        chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
        if not chromium.is_file():
            pytest.skip("Brak Chromium dla Playwright")
        browser = pw.chromium.launch(executable_path=str(chromium), env=env_chrome(kat_tmp))
        strona = browser.new_page()
        with strona.expect_response(lambda r: r.request.headers.get("x-odswiez-panel") == "1") as odp:
            strona.goto(f"http://127.0.0.1:{panel.port}/{panel._token}/{adres}", wait_until="domcontentloaded")
        odp.value.finished()
        karta = strona.locator("#postep")
        assert karta.get_attribute("data-co") == "60"
        assert not karta.locator(".is-trwa").count()
        strona.evaluate("window.bezNawigacji = true")

        bieg = st.teraz()
        ident = sk.rozpocznij(panel.s, 625, 79, "wyjscie", bieg)
        sk.zakoncz(panel.s, ident, wynik="ok", zapis_kroku=(625, 79, {
            "bieg": bieg, "krok": "wyjscie", "poczatek": bieg, "czas_s": 1, "wynik": "ok", "powod": "",
        }))
        assert panel.s.aplikacja(625, 79)["stan"] == st.CV_W_TOKU

        wynik = karta.locator(".is-gotowe").filter(has_text="Składam teczkę")
        wynik.wait_for(timeout=7000)
        assert "✓" in wynik.inner_text()
        assert strona.evaluate("window.bezNawigacji")
        browser.close()

def test_przerwany_bieg_odswieza_wynik_w_otwartej_teczce(panel):
    import os
    from pathlib import Path

    pw_mod = pytest.importorskip("playwright.sync_api")
    bieg = st.teraz()
    panel.s.zapisz_krok(625, 79, {
        "bieg": bieg, "krok": "weryfikacja", "poczatek": bieg,
        "czas_s": 1, "wynik": "stop", "powod": "Powód pierwszej próby",
    })
    panel.s.przejdz(625, 79, st.ZATRZYMANA, "automat", "Powód pierwszej próby")
    panel.s.przejdz(625, 79, st.WYBRANA, "czlowiek", "wznów")
    panel.s.przejdz(625, 79, st.CV_W_TOKU, "automat", "wznowienie: weryfikacja")
    ident = sk.rozpocznij(panel.s, 625, 79, "weryfikacja", st.teraz())
    sk.podkrok(panel.s, ident, "Filtr faktów")

    with katalog_tmp_chrome() as kat_tmp, pw_mod.sync_playwright() as pw:
        chromium = Path(os.environ.get("CV_MATCH_CHROMIUM", pw.chromium.executable_path))
        if not chromium.is_file():
            pytest.skip("Brak Chromium dla Playwright")
        browser = pw.chromium.launch(executable_path=str(chromium), env=env_chrome(kat_tmp))
        strona = browser.new_page()
        strona.goto(
            f"http://127.0.0.1:{panel.port}/{panel._token}/oferta/625/79",
            wait_until="domcontentloaded",
        )
        strona.evaluate("window.bezNawigacji = true")
        karta = strona.locator("#postep")
        karta.locator(".is-trwa").filter(has_text="Filtr faktów").wait_for(timeout=7000)

        panel.zamek.close()
        sk.sprawdz_plik(panel.kon)
        assert panel.s.stan_wiersza(625, 79) == st.ZATRZYMANA
        _, tresc, _ = panel._zadanie("GET", "fragment/postep/625/79")
        html = json.loads(tresc)["html"]
        assert "Powód pierwszej próby" not in html
        assert "Proces potoku został przerwany" in html
        karta.locator(".is-blad").filter(has_text="Proces potoku został przerwany").wait_for(timeout=7000)
        assert not karta.locator(".is-trwa").count()
        assert strona.evaluate("window.bezNawigacji")
        browser.close()
