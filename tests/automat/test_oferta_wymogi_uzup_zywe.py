"""Testy przeglądarkowe żywego odświeżania i współbieżności panelu „+ Uzupełnij” (cv-match-217).

Każdy test ładuje prawdziwy HTML z `oferta_ekran.strona_oferta` oraz oba skrypty (`panel_odswiez.js`
i `panel_wymogi_uzup.js`) z kontrolowanym `window.fetch` w jednej instancji przeglądarki na moduł:
1. Odświeżanie (co 2 s `podmienStan`, `odpytywaniePanelu`, `pokazWynikPisania` -> `zastosujFragment`)
   zachowuje otwarty panel, wpisany tekst, fokus, przygotowanie podglądu, podgląd zdania, wskaźnik oceny i notki.
2. Zamknięcie panelu (Esc / „Anuluj”) jest ostateczne — spóźniona odpowiedź serwera (`podglad` lub `niemam`,
   sukces lub błąd) nic nie otwiera, nie zamyka innego panelu i nie trafia do innego wymogu.
3. Karta wymogów odświeża się dalej na żywo po każdej notce (`ok`, `nadal`, `niemam`, `blad_modelu`),
   gdy serwer zapisze nową ocenę.
4. W trakcie oceny jednego wymogu można pracować przy innych („+ Uzupełnij”, „+ Dopisz więcej”,
   równoległa druga ocena), wskaźnik trwającej oceny zostaje pod rozmyciem, a wynik oceny trafia do
   swojego wiersza bez zamykania otwartego panelu.
"""

from __future__ import annotations

import ast
import json
import os
import re
import tempfile
from collections.abc import Mapping
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest import mock

import pytest

import pomoc
from automat import blokada, oferta_ekran, oferta_wymogi as ow, stan as st, straznik_krokow as sk
from automat.dopasowanie_wymogow import CZESCIOWE, MOCNE
from automat.strona_widok import Widok
from odsiew import dopasowanie_magazyn as dm
from test_oferta_wymogi_uzup import _Swiat
from test_postep_na_zywo import strony_i_fragment_po_zatrzymaniu

_HARNESS_JS = r"""
(() => {
  window.__testFetch = {
    kolejkaWymog: [],
    odpPostep: null,
    odpOdswiez: "",
    odpWynikPisania: "",
    dodajWymog(akcja) {
      let resolveFn, rejectFn;
      const obietnica = new Promise((res, rej) => { resolveFn = res; rejectFn = rej; });
      const wpis = { akcja, obietnica, resolveFn, rejectFn, uzyty: false };
      this.kolejkaWymog.push(wpis);
      return wpis;
    },
    rozwiaz(idx, status, dane) {
      const wpis = this.kolejkaWymog[idx];
      if (!wpis) throw new Error("Brak wpisu kolejki " + idx);
      wpis.resolveFn(new Response(JSON.stringify(dane), {
        status,
        headers: { "Content-Type": "application/json; charset=utf-8" },
      }));
    },
    odrzuc(idx, tekst) {
      const wpis = this.kolejkaWymog[idx];
      if (!wpis) throw new Error("Brak wpisu kolejki " + idx);
      wpis.rejectFn(new Error(tekst || "Błąd sieci"));
    },
  };

  window.fetch = (input, init) => {
    const url = typeof input === "string" ? input : (input && input.href) || String(input);
    const headers = (init && init.headers) || {};
    if (url.includes("oferta-wymog")) {
      const bodyStr = init && init.body ? String(init.body) : "";
      const params = new URLSearchParams(bodyStr);
      const akcja = params.get("akcja") || "";
      const wpis = window.__testFetch.kolejkaWymog.find((w) => !w.uzyty && (!w.akcja || w.akcja === akcja));
      if (wpis) {
        wpis.uzyty = true;
        return wpis.obietnica;
      }
      return Promise.resolve(new Response(JSON.stringify({ ok: true }), {
        status: 200, headers: { "Content-Type": "application/json" },
      }));
    }
    if (url.includes("fragment/postep/")) {
      const d = window.__testFetch.odpPostep || { html: "<p>trwa</p>", dalej: true };
      return Promise.resolve(new Response(JSON.stringify(d), {
        status: 200, headers: { "Content-Type": "application/json" },
      }));
    }
    if (headers["X-Odswiez-Panel"] === "1") {
      return Promise.resolve(new Response(window.__testFetch.odpOdswiez || "", {
        status: 200, headers: { "Content-Type": "text/html; charset=utf-8" },
      }));
    }
    if (headers["X-Fragment"] === "1") {
      return Promise.resolve(new Response(window.__testFetch.odpWynikPisania || "", {
        status: 200, headers: { "Content-Type": "text/html; charset=utf-8" },
      }));
    }
    return Promise.resolve(new Response("", { status: 200 }));
  };
})();
"""


def _wbuduj_zasoby(html: str, css: str, js: str) -> str:
    html = re.sub(r'<script[^>]+src="[^"]*"[^>]*></script>', "", html)
    html = re.sub(r'<link[^>]+rel="stylesheet"[^>]*>', "", html)
    html = re.sub(r"<base[^>]*>", "", html)
    html = html.replace("</head>", f"<style>{css}</style></head>", 1)
    return html.replace("</body>", f"<script>{js}</script></body>", 1)


def _wytnij_fragment_cv_main(html: str) -> str:
    m = re.search(r'(<main\b[^>]*id="cv-main"[^>]*>.*?</main>)', html, re.S)
    assert m, "Brak #cv-main w stronie oferty"
    return m.group(1).replace('id="cv-main"', 'id="cv-main" data-podmien="cv-main"', 1)


_USUWANE_ENV = (
    "ODSIEW_CLAUDE_TOKEN_PLIK",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_STATE_HOME",
    "XDG_CACHE_HOME",
)


def _srodowisko_przegladarki(kat_tmp: str, baza_env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Buduje izolowane środowisko przeglądarki zgodne z `izoluj_katalogi_logowania` w `tests/conftest.py`."""
    dom = Path(kat_tmp) / "h"
    dom.mkdir(exist_ok=True)
    zrodlo = os.environ if baza_env is None else baza_env
    env = {k: v for k, v in zrodlo.items() if k not in _USUWANE_ENV}
    env.update({"HOME": str(dom), "TMPDIR": kat_tmp, "TMP": kat_tmp, "TEMP": kat_tmp})
    return env


@contextmanager
def _otworz_strone_pw(pw_mod, *, alternatywy=("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser")):
    """Otwiera stronę Chromium w czystym środowisku i zawsze zamyka przeglądarkę, Playwright oraz katalog tymczasowy."""
    with ExitStack() as stack:
        kat_tmp = stack.enter_context(pomoc.katalog_tmp_chrome("ch-"))
        env = _srodowisko_przegladarki(kat_tmp)
        with mock.patch.dict(os.environ, env, clear=True):
            pw = stack.enter_context(pw_mod.sync_playwright())
        chromium = Path(env.get("CV_MATCH_CHROMIUM") or pw.chromium.executable_path)
        if not chromium.is_file():
            for alt in alternatywy:
                if Path(alt).is_file():
                    chromium = Path(alt)
                    break
        if not chromium.is_file():
            pytest.skip("Brak Chromium dla Playwright")
        browser = pw.chromium.launch(executable_path=str(chromium), env=env)
        stack.callback(browser.close)
        page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        stack.callback(page.close)
        yield page


@pytest.fixture(scope="module")
def strona_pw():
    pw_mod = pytest.importorskip("playwright.sync_api")
    with _otworz_strone_pw(pw_mod) as page:
        yield page


@pytest.fixture(scope="module")
def zestaw_stron(tmp_path_factory):
    """Buduje raz na moduł HTML oferty w CV_W_TOKU (z #postep[data-odswiez]), fragment CV_GOTOWE i kartę 100%."""
    kat = tmp_path_factory.mktemp("uzup-zywe")
    sw = _Swiat(kat)
    try:
        sw.dodaj_oferte(191)
        o191 = {"tab": 625, "id": 191, "firma": "Koszykometr", "tytul": "Senior Product Designer", "url": "https://example.test/191"}
        for cel in (st.WYBRANA, st.ZWIAD, st.CV_W_TOKU):
            sw.s.przejdz(625, 191, cel, "automat", "test", o191)
        zamek = blokada.zajmij(Path(sw.kon["sciezki.stan_db"]).with_name("potok.lock"))
        try:
            znacznik = sk.rozpocznij(sw.s, 625, 191, "cv", st.teraz())
            w_w_toku = Widok(sw.kon, sw.s, sw.zn, True)
            strona_w_toku = oferta_ekran.strona_oferta(w_w_toku, 625, 191)
            assert strona_w_toku and 'id="postep"' in strona_w_toku and "data-odswiez=" in strona_w_toku
            rekord = sw.mag.wiersz(625, 191)
            a_w_toku = sw.s.aplikacja(625, 191)
            karta_w_toku = ow.karta_wymogow({**rekord, "tab": 625, "id": 191}, a_w_toku, zn=sw.zn, aktywna=True, dane=sw.dane)
            frag_w_toku = _wytnij_fragment_cv_main(strona_w_toku)
            sk.zakoncz(sw.s, znacznik)
        finally:
            zamek.close()
        sw.s.przejdz(625, 191, st.CV_GOTOWE, "automat", "gotowe", o191)
        w_gotowe = Widok(sw.kon, sw.s, sw.zn, True)
        strona_gotowe = oferta_ekran.strona_oferta(w_gotowe, 625, 191)
        assert strona_gotowe
        frag_gotowe = _wytnij_fragment_cv_main(strona_gotowe)

        dop = dm.odczytaj(rekord)
        for p in dop["pozycje"]:
            if p["nr"] in (2, 3):
                p["znak"] = MOCNE
        dop["procent"] = 100.0
        dop["liczby"] = {"mocne": 3, "czesciowe": 0, "braki": 0, "nie_dotyczy": 1}
        sw.mag.zapisz_odsiew(625, [{
            "id": 191,
            "Dopasowanie wymogów": json.dumps(dop, ensure_ascii=False),
            "Ocena wstępna": "100% — pełne dopasowanie",
        }])
        w_100 = Widok(sw.kon, sw.s, sw.zn, True)
        strona_100 = oferta_ekran.strona_oferta(w_100, 625, 191)
        assert strona_100
        rekord_100 = sw.mag.wiersz(625, 191)
        karta_100 = ow.karta_wymogow({**rekord_100, "tab": 625, "id": 191}, sw.s.aplikacja(625, 191), zn=sw.zn, aktywna=True, dane=sw.dane)
        frag_100 = _wytnij_fragment_cv_main(strona_100)

        css = (pomoc.KORZEN / "automat" / "wyglad.css").read_text(encoding="utf-8") + "\n" + (
            pomoc.KORZEN / "automat" / "oferta.css"
        ).read_text(encoding="utf-8")
        js = "\n".join((
            _HARNESS_JS,
            (pomoc.KORZEN / "automat" / "panel_odswiez.js").read_text(encoding="utf-8"),
            (pomoc.KORZEN / "automat" / "panel_wymogi_uzup.js").read_text(encoding="utf-8"),
        ))

        return {
            "html_start": _wbuduj_zasoby(strona_w_toku, css, js),
            "karta_w_toku": karta_w_toku,
            "frag_w_toku": frag_w_toku,
            "frag_gotowe": frag_gotowe,
            "karta_100": karta_100,
            "frag_100": frag_100,
        }
    finally:
        sw.zamknij()


def _zaladuj_strone(page, zestaw: dict):
    page.goto("about:blank", wait_until="domcontentloaded")
    page.set_content(zestaw["html_start"], wait_until="domcontentloaded")
    page.evaluate(
        "([k, f, g]) => { window.__testFetch.odpOdswiez = f; window.__testFetch.odpWynikPisania = g; "
        "window.__testFetch.odpPostep = { html: '<p>Krok CV w toku</p>', dalej: true, oferta: '625/191', stan: { 'oferta-wymogi': k } }; }",
        [zestaw["karta_w_toku"], zestaw["frag_w_toku"], zestaw["frag_gotowe"]],
    )
    return page


def _wyzwol_odswiezenie(page, droga: str) -> None:
    if droga == "podmien_stan":
        page.evaluate("() => { document.getElementById('postep').dispatchEvent(new Event('cv-stan-postepu')); }")
    elif droga == "odpytywanie_panelu":
        page.evaluate("() => { document.dispatchEvent(new Event('cv-odswiez-panel')); }")
    elif droga == "wynik_pisania":
        page.evaluate(
            "() => { window.__testFetch.odpPostep = Object.assign({}, window.__testFetch.odpPostep, { dalej: false }); "
            "document.getElementById('postep').dispatchEvent(new Event('cv-stan-postepu')); }"
        )
    else:
        raise AssertionError(droga)
    page.evaluate("() => new Promise(r => setTimeout(r, 15))")


@pytest.mark.parametrize("droga", ["podmien_stan", "odpytywanie_panelu", "wynik_pisania"])
@pytest.mark.parametrize(
    "stan_uzup",
    ["otwarty", "przygotowanie_podgladu", "podglad", "ocena", "notka_oceny", "notka_niemam"],
)
def test_1_odswiezanie_zachowuje_stan_uzupelniania(strona_pw, zestaw_stron, stan_uzup, droga):
    """Reguła 1: żadna droga odświeżania nie kasuje panelu, tekstu, fokusu, podglądu, wskaźnika oceny ani notek."""
    page = _zaladuj_strone(strona_pw, zestaw_stron)
    if stan_uzup == "otwarty":
        page.locator('button[data-uzup-otworz="2"]').click()
        page.locator('.uzup-panel input[type="checkbox"]').first.check()
        page.fill(".uzup-panel textarea", "Prowadziłem testy A/B strony koszyka.")
        page.locator(".uzup-panel textarea").focus()
        _wyzwol_odswiezenie(page, droga)
        assert page.locator(".uzup-aktywny-panel .uzup-panel").count() == 1
        assert page.locator(".uzup-panel textarea").input_value() == "Prowadziłem testy A/B strony koszyka."
        assert page.locator('.uzup-panel input[type="checkbox"]').first.is_checked()
        assert page.evaluate("() => document.activeElement?.tagName === 'TEXTAREA'")
        assert page.evaluate("() => document.body.classList.contains('uzup-skupienie')")
        assert page.locator(".uzup-tlo").count() == 1

    elif stan_uzup == "przygotowanie_podgladu":
        page.evaluate("() => { window.__testFetch.dodajWymog('podglad'); }")
        page.locator('button[data-uzup-otworz="2"]').click()
        page.fill(".uzup-panel textarea", "Własne zdanie do wygładzenia.")
        page.click('[data-uzup-akcja="dalej"]')
        assert "Przygotowuję podgląd" in page.locator('[data-uzup-akcja="dalej"]').inner_text()
        _wyzwol_odswiezenie(page, droga)
        assert page.locator(".uzup-aktywny-panel .uzup-panel").count() == 1
        assert "Przygotowuję podgląd" in page.locator('[data-uzup-akcja="dalej"]').inner_text()
        assert page.evaluate("() => document.body.classList.contains('uzup-skupienie')")
        page.evaluate("() => window.__testFetch.rozwiaz(0, 200, { ok: true, tresc: 'Wygładzone zdanie testowe.' })")
        page.wait_for_selector(".uzup-cytat")
        assert "Wygładzone zdanie testowe." in page.locator(".uzup-cytat").inner_text()

    elif stan_uzup == "podglad":
        page.evaluate("() => { window.__testFetch.dodajWymog('podglad'); }")
        page.locator('button[data-uzup-otworz="2"]').click()
        page.fill(".uzup-panel textarea", "Moje zdanie o eksperymentach.")
        page.click('[data-uzup-akcja="dalej"]')
        page.evaluate("() => window.__testFetch.rozwiaz(0, 200, { ok: true, tresc: 'Wygładzone zdanie o testach A/B.' })")
        page.wait_for_selector(".uzup-cytat")
        _wyzwol_odswiezenie(page, droga)
        assert page.locator(".uzup-cytat").count() == 1
        assert "Wygładzone zdanie o testach A/B." in page.locator(".uzup-cytat").inner_text()
        assert page.locator('[data-uzup-akcja="potwierdz"]').count() == 1
        assert page.evaluate("() => document.body.classList.contains('uzup-skupienie')")

    elif stan_uzup == "ocena":
        page.evaluate("() => { window.__testFetch.dodajWymog('ocen'); }")
        page.locator('button[data-uzup-otworz="2"]').click()
        page.locator('.uzup-panel input[type="checkbox"]').first.check()
        page.click('[data-uzup-akcja="dalej"]')
        page.wait_for_selector(".uzup-trwa")
        _wyzwol_odswiezenie(page, droga)
        assert page.locator(".uzup-trwa").count() == 1
        assert "Oceniam ponownie ten jeden wymóg" in page.locator(".uzup-trwa").inner_text()
        page.evaluate(
            "() => window.__testFetch.rozwiaz(0, 200, { ok: true, stan: 'ok', nowy_znak: '✅', "
            "procent_tekst: '75%', podsumowanie_wymogow: '2 pełne, 0 częściowe, 1 brak, 1 nie dotyczy', "
            "notka: 'Uzupełnione przed chwilą.' })"
        )
        page.wait_for_selector('tr.wymog[data-wymog-nr="2"] .uzup-nota')
        assert "Uzupełnione przed chwilą." in page.locator('tr.wymog[data-wymog-nr="2"] .uzup-nota').inner_text()

    elif stan_uzup == "notka_oceny":
        page.evaluate("() => { window.__testFetch.dodajWymog('ocen'); }")
        page.locator('button[data-uzup-otworz="2"]').click()
        page.locator('.uzup-panel input[type="checkbox"]').first.check()
        page.click('[data-uzup-akcja="dalej"]')
        page.evaluate(
            "() => window.__testFetch.rozwiaz(0, 200, { ok: true, stan: 'nadal', nowy_znak: '⚠️', "
            "notka: 'Zapisane w bazie, ale to nadal część wymogu.' })"
        )
        page.wait_for_selector('tr.wymog[data-wymog-nr="2"] .uzup-nota')
        _wyzwol_odswiezenie(page, droga)
        nota = page.locator('tr.wymog[data-wymog-nr="2"] .uzup-nota')
        assert nota.count() == 1
        assert "nadal część wymogu" in nota.inner_text()
        assert "+ Dopisz więcej" in page.locator('tr.wymog[data-wymog-nr="2"] .uzup-otworz').inner_text()

    elif stan_uzup == "notka_niemam":
        page.evaluate("() => { window.__testFetch.dodajWymog('niemam'); }")
        page.locator('button[data-uzup-otworz="2"]').click()
        page.click('[data-uzup-akcja="niemam"]')
        page.evaluate("() => window.__testFetch.rozwiaz(0, 200, { ok: true, stan: 'niemam', zmiana_id: 'zm-99' })")
        page.wait_for_selector('tr.wymog[data-wymog-nr="2"] [data-uzup-cofnij="zm-99"]')
        stary_btn = '<button type="button" class="uzup-otworz" data-uzup-otworz="2">+ Uzupełnij</button>'
        nowa_nota = '<span class="uzup-nota">Zapisane: nie masz tego.<button type="button" data-uzup-cofnij="zm-99">Cofnij</button></span>'
        page.evaluate(
            "([k, f, g]) => { window.__testFetch.odpOdswiez = f; window.__testFetch.odpWynikPisania = g; "
            "window.__testFetch.odpPostep.stan['oferta-wymogi'] = k; }",
            [
                zestaw_stron["karta_w_toku"].replace(stary_btn, nowa_nota),
                zestaw_stron["frag_w_toku"].replace(stary_btn, nowa_nota),
                zestaw_stron["frag_gotowe"].replace(stary_btn, nowa_nota),
            ],
        )
        _wyzwol_odswiezenie(page, droga)
        assert page.locator('tr.wymog[data-wymog-nr="2"] [data-uzup-cofnij="zm-99"]').count() == 1


@pytest.mark.parametrize(
    ("akcja", "zamkniecie", "otworz_inny", "wynik_odp"),
    [
        ("podglad", "esc", False, "ok"),
        ("podglad", "esc", False, "blad"),
        ("podglad", "anuluj", False, "ok"),
        ("podglad", "anuluj", False, "blad"),
        ("podglad", "esc", True, "ok"),
        ("podglad", "anuluj", True, "ok"),
        ("podglad", "anuluj", True, "blad"),
        ("niemam", "esc", True, "ok"),
        ("niemam", "anuluj", True, "blad"),
    ],
)
def test_2_zamkniecie_panelu_odrzuca_spozniona_odpowiedz(
    strona_pw, zestaw_stron, akcja, zamkniecie, otworz_inny, wynik_odp
):
    """Reguła 2: spóźniona odpowiedź z zamkniętego panelu nic nie otwiera, nie zamyka innego panelu i nie przecieka."""
    page = _zaladuj_strone(strona_pw, zestaw_stron)
    page.evaluate("(a) => { window.__testFetch.dodajWymog(a); }", akcja)
    page.locator('button[data-uzup-otworz="2"]').click()
    if akcja == "podglad":
        page.fill(".uzup-panel textarea", "Zdanie z pierwszego wymogu.")
        page.click('[data-uzup-akcja="dalej"]')
    else:
        page.click('[data-uzup-akcja="niemam"]')

    if zamkniecie == "esc":
        page.keyboard.press("Escape")
    else:
        page.click('[data-uzup-akcja="anuluj"]')

    assert page.locator(".uzup-aktywny-panel").count() == 0
    assert not page.evaluate("() => document.body.classList.contains('uzup-skupienie')")

    if otworz_inny:
        page.locator('button[data-uzup-otworz="3"]').click()
        assert page.locator(".uzup-aktywny-panel .uzup-panel").count() == 1
        page.fill(".uzup-panel textarea", "Szkic dla wymogu nr 3.")

    if wynik_odp == "ok":
        dane = (
            {"ok": True, "tresc": "Zdanie z pierwszego wymogu — nie wolno go pokazać."}
            if akcja == "podglad"
            else {"ok": True, "stan": "niemam", "zmiana_id": "zm-77"}
        )
        page.evaluate("(d) => window.__testFetch.rozwiaz(0, 200, d)", dane)
    else:
        page.evaluate("() => window.__testFetch.odrzuc(0, 'Błąd serwera z zamkniętego panelu')")

    page.evaluate("() => new Promise(r => setTimeout(r, 15))")

    if otworz_inny:
        assert page.locator(".uzup-aktywny-panel .uzup-panel").count() == 1
        assert page.locator('tr.wymog[data-wymog-nr="3"].uzup-aktywny').count() == 1
        assert page.locator(".uzup-cytat").count() == 0
        assert page.locator(".uzup-blad").count() == 0
        assert page.locator(".uzup-panel textarea").input_value() == "Szkic dla wymogu nr 3."
        assert page.evaluate("() => document.body.classList.contains('uzup-skupienie')")
    else:
        assert page.locator(".uzup-aktywny-panel").count() == 0
        assert page.locator(".uzup-cytat").count() == 0
        assert not page.evaluate("() => document.body.classList.contains('uzup-skupienie')")
        assert page.locator(".uzup-tlo").count() == 0


@pytest.mark.parametrize("typ_notki", ["ok", "nadal", "niemam", "blad_modelu"])
def test_3_karta_odswieza_sie_na_zywo_po_kazdej_notce(strona_pw, zestaw_stron, typ_notki):
    """Reguła 3: po każdej notce nowa ocena zapisana na serwerze pojawia się na karcie bez przeładowania."""
    page = _zaladuj_strone(strona_pw, zestaw_stron)
    if typ_notki == "niemam":
        page.evaluate("() => { window.__testFetch.dodajWymog('niemam'); }")
        page.locator('button[data-uzup-otworz="2"]').click()
        page.click('[data-uzup-akcja="niemam"]')
        page.evaluate("() => window.__testFetch.rozwiaz(0, 200, { ok: true, stan: 'niemam', zmiana_id: 'zm-55' })")
        page.wait_for_selector('tr.wymog[data-wymog-nr="2"] [data-uzup-cofnij="zm-55"]')
    else:
        page.evaluate("() => { window.__testFetch.dodajWymog('ocen'); }")
        page.locator('button[data-uzup-otworz="2"]').click()
        page.locator('.uzup-panel input[type="checkbox"]').first.check()
        page.click('[data-uzup-akcja="dalej"]')
        odp_mapa = {
            "ok": {"ok": True, "stan": "ok", "nowy_znak": MOCNE, "procent_tekst": "75%", "notka": "Uzupełnione przed chwilą."},
            "nadal": {"ok": True, "stan": "nadal", "nowy_znak": CZESCIOWE, "notka": "Zapisane w bazie, ale to nadal część wymogu."},
            "blad_modelu": {
                "ok": True,
                "stan": "blad_modelu",
                "nowy_znak": CZESCIOWE,
                "zapisano_w_bazie": True,
                "notka": "Zapisane w bazie. Ocena tego wymogu wróci w następnym cyklu.",
            },
        }
        page.evaluate("(d) => window.__testFetch.rozwiaz(0, 200, d)", odp_mapa[typ_notki])
        page.wait_for_selector('tr.wymog[data-wymog-nr="2"] .uzup-nota')

    page.evaluate(
        "([f100, k100]) => { window.__testFetch.odpOdswiez = f100; window.__testFetch.odpPostep.stan['oferta-wymogi'] = k100; }",
        [zestaw_stron["frag_100"], zestaw_stron["karta_100"]],
    )
    _wyzwol_odswiezenie(page, "odpytywanie_panelu")

    assert page.locator("#wymogi-ogloszenia .wymogi-procent").inner_text().strip() == "100%"
    assert page.locator('tr.wymog[data-wymog-nr="2"] .status-icon-circle.ok').count() == 1
    assert page.locator('tr.wymog[data-wymog-nr="3"] .status-icon-circle.ok').count() == 1
    if typ_notki != "ok":
        assert page.locator('tr.wymog[data-wymog-nr="2"] .uzup-nota').count() == 0


@pytest.mark.parametrize(
    "scenariusz",
    ["otworz_uzupelnij_podczas_oceny", "otworz_dopisz_wiecej_podczas_oceny", "dwie_oceny_rownolegle"],
)
def test_4_praca_przy_innych_wymogach_podczas_oceny(strona_pw, zestaw_stron, scenariusz):
    """Reguła 4: podczas oceny jednego wymogu można otwierać i oceniać inne; wynik nie zamyka otwartego panelu."""
    page = _zaladuj_strone(strona_pw, zestaw_stron)
    if scenariusz == "otworz_dopisz_wiecej_podczas_oceny":
        page.evaluate("() => { window.__testFetch.dodajWymog('ocen'); }")
        page.locator('button[data-uzup-otworz="3"]').click()
        page.fill(".uzup-panel textarea", "SQL w raportach.")
        page.click('[data-uzup-akcja="dalej"]')
        page.wait_for_selector('[data-uzup-akcja="potwierdz"]')
        page.click('[data-uzup-akcja="potwierdz"]')
        page.evaluate(
            "() => window.__testFetch.rozwiaz(0, 200, { ok: true, stan: 'nadal', nowy_znak: '❌', "
            "notka: 'Zapisane w bazie, ale to nadal część wymogu.' })"
        )
        page.wait_for_selector('tr.wymog[data-wymog-nr="3"] .uzup-nota')
        assert "+ Dopisz więcej" in page.locator('tr.wymog[data-wymog-nr="3"] .uzup-otworz').inner_text()

    idx_oceny_2 = page.evaluate("() => { const i = window.__testFetch.kolejkaWymog.length; window.__testFetch.dodajWymog('ocen'); return i; }")
    page.locator('button[data-uzup-otworz="2"]').click()
    page.locator('.uzup-panel input[type="checkbox"]').first.check()
    page.click('[data-uzup-akcja="dalej"]')
    page.wait_for_selector('tr.uzup-wiersz-oceny[data-uzup-ocena-nr="2"] .uzup-trwa')
    assert not page.evaluate("() => document.body.classList.contains('uzup-skupienie')")

    page.locator('button[data-uzup-otworz="3"]').click()
    assert page.locator(".uzup-aktywny-panel .uzup-panel").count() == 1
    assert page.locator('tr.wymog[data-wymog-nr="3"].uzup-aktywny').count() == 1
    assert page.evaluate("() => document.body.classList.contains('uzup-skupienie')")
    # Wskaźnik oceny innego wiersza (nr 2) pozostaje pod rozmyciem, a panel nr 3 jest nad tłem
    ocena_box = page.locator('tr.uzup-wiersz-oceny[data-uzup-ocena-nr="2"] .uzup-panel').bounding_box()
    assert ocena_box
    assert page.evaluate(
        "([x, y]) => !!document.elementFromPoint(x, y)?.classList.contains('uzup-tlo')",
        [ocena_box["x"] + ocena_box["width"] / 2, ocena_box["y"] + ocena_box["height"] / 2],
    )
    page.fill(".uzup-aktywny-panel textarea", "Zapytania SQL w BigQuery.")

    if scenariusz == "dwie_oceny_rownolegle":
        idx_podglad_3 = page.evaluate("() => { const i = window.__testFetch.kolejkaWymog.length; window.__testFetch.dodajWymog('podglad'); return i; }")
        idx_oceny_3 = page.evaluate("() => { const i = window.__testFetch.kolejkaWymog.length; window.__testFetch.dodajWymog('ocen'); return i; }")
        page.click('[data-uzup-akcja="dalej"]')
        page.evaluate("(i) => window.__testFetch.rozwiaz(i, 200, { ok: true, tresc: 'Pisał zapytania SQL w BigQuery.' })", idx_podglad_3)
        page.wait_for_selector('[data-uzup-akcja="potwierdz"]')
        page.click('[data-uzup-akcja="potwierdz"]')
        page.wait_for_selector('tr.uzup-wiersz-oceny[data-uzup-ocena-nr="3"] .uzup-trwa')
        assert page.locator("tr.uzup-wiersz-oceny").count() == 2

        page.evaluate(
            "(i) => window.__testFetch.rozwiaz(i, 200, { ok: true, stan: 'ok', nowy_znak: '✅', "
            "procent_tekst: '75%', notka: 'Uzupełnione przed chwilą.' })",
            idx_oceny_2,
        )
        page.wait_for_selector('tr.wymog[data-wymog-nr="2"] .status-icon-circle.ok')
        assert page.locator('tr.uzup-wiersz-oceny[data-uzup-ocena-nr="3"]').count() == 1

        page.evaluate(
            "(i) => window.__testFetch.rozwiaz(i, 200, { ok: true, stan: 'ok', nowy_znak: '✅', "
            "procent_tekst: '100%', notka: 'Uzupełnione przed chwilą.' })",
            idx_oceny_3,
        )
        page.wait_for_selector('tr.wymog[data-wymog-nr="3"] .status-icon-circle.ok')
        assert page.locator("tr.uzup-wiersz-oceny").count() == 0
        assert page.locator("#wymogi-ogloszenia .wymogi-procent").inner_text().strip() == "100%"
    else:
        page.evaluate(
            "(i) => window.__testFetch.rozwiaz(i, 200, { ok: true, stan: 'ok', nowy_znak: '✅', "
            "procent_tekst: '75%', notka: 'Uzupełnione przed chwilą.' })",
            idx_oceny_2,
        )
        page.wait_for_selector('tr.wymog[data-wymog-nr="2"] .status-icon-circle.ok')
        assert "Uzupełnione przed chwilą." in page.locator('tr.wymog[data-wymog-nr="2"] .uzup-nota').inner_text()
        assert page.locator('tr.uzup-wiersz-oceny[data-uzup-ocena-nr="2"]').count() == 0
        assert page.locator(".uzup-aktywny-panel .uzup-panel").count() == 1
        assert page.locator('tr.wymog[data-wymog-nr="3"].uzup-aktywny').count() == 1
        assert page.locator(".uzup-aktywny-panel textarea").input_value() == "Zapytania SQL w BigQuery."
        assert page.evaluate("() => document.body.classList.contains('uzup-skupienie')")


@pytest.mark.parametrize("przypadek", ["ok", "blad_launch", "blad_new_page", "brak_binarki", "brudne_env"])
def test_5_fixtura_przegladarki_izoluje_env_i_sprzata_zasoby(tmp_path: Path, monkeypatch, przypadek):
    """Reguła higieny fixtury Playwright: izoluje HOME/XDG przed startem i zawsze zamyka pętlę oraz TMPDIR."""
    katalog_tmp = tmp_path / "tmp_straznik"
    katalog_tmp.mkdir()
    monkeypatch.setenv("TMPDIR", str(katalog_tmp))
    monkeypatch.setattr(tempfile, "tempdir", None)
    if przypadek == "brudne_env":
        plik_zly = tmp_path / "zly_xdg"
        plik_zly.write_text("x", encoding="utf-8")
        monkeypatch.setenv("XDG_CONFIG_HOME", str(plik_zly))
        monkeypatch.setenv("XDG_CACHE_HOME", str(plik_zly))
        monkeypatch.setenv("XDG_DATA_HOME", str(plik_zly))
        monkeypatch.setenv("XDG_STATE_HOME", str(plik_zly))
        monkeypatch.setenv("ODSIEW_CLAUDE_TOKEN_PLIK", str(plik_zly))
        monkeypatch.setenv("HOME", str(tmp_path / "brudny_home"))
    binarka = tmp_path / "fake-chrome"
    if przypadek != "brak_binarki":
        binarka.write_text("", encoding="utf-8")
        monkeypatch.setenv("CV_MATCH_CHROMIUM", str(binarka))
    else:
        monkeypatch.delenv("CV_MATCH_CHROMIUM", raising=False)

    zdarzenia: list[str] = []
    env_przy_starcie: dict[str, str] = {}
    env_launch: dict[str, str] = {}

    class _FakePage:
        def close(self):
            zdarzenia.append("page.close")

    class _FakeBrowser:
        def new_page(self, **kw):
            zdarzenia.append("new_page")
            if przypadek == "blad_new_page":
                raise RuntimeError("błąd new_page")
            return _FakePage()

        def close(self):
            zdarzenia.append("browser.close")

    class _FakeChromium:
        executable_path = str(tmp_path / "brak-ms-playwright-chrome")

        def launch(self, *, executable_path, env):
            zdarzenia.append("launch")
            env_launch.update(env)
            if przypadek == "blad_launch":
                raise RuntimeError("błąd launch")
            return _FakeBrowser()

    class _FakePWCM:
        def __enter__(self):
            zdarzenia.append("pw.enter")
            env_przy_starcie.update(os.environ)
            return type("_PW", (), {"chromium": _FakeChromium()})()

        def __exit__(self, exc_type, exc, tb):
            zdarzenia.append("pw.exit")
            return False

    fake_mod = type("_Mod", (), {"sync_playwright": staticmethod(lambda: _FakePWCM())})()
    env_przed = dict(os.environ)

    if przypadek == "brak_binarki":
        with pytest.raises(pytest.skip.Exception):
            with _otworz_strone_pw(fake_mod, alternatywy=()):
                pass
    elif przypadek in ("blad_launch", "blad_new_page"):
        with pytest.raises(RuntimeError):
            with _otworz_strone_pw(fake_mod, alternatywy=()):
                pass
    else:
        with _otworz_strone_pw(fake_mod, alternatywy=()) as page:
            assert isinstance(page, _FakePage)
            # Podczas działania testu os.environ musi być już przywrócone (bez konfliktu z izoluj_katalogi_logowania)
            assert os.environ == env_przed

    assert "pw.exit" in zdarzenia
    assert list(katalog_tmp.iterdir()) == [], f"Zostały katalogi tymczasowe: {list(katalog_tmp.iterdir())}"
    assert os.environ == env_przed
    if przypadek == "blad_new_page":
        assert "browser.close" in zdarzenia
    if przypadek in ("ok", "brudne_env"):
        assert zdarzenia == ["pw.enter", "launch", "new_page", "page.close", "browser.close", "pw.exit"]
        for zb in (env_przy_starcie, env_launch):
            for z in _USUWANE_ENV:
                assert z not in zb
            assert zb["TMPDIR"] == zb["TMP"] == zb["TEMP"]
            assert Path(zb["HOME"]).parent == Path(zb["TMPDIR"])


@pytest.mark.parametrize(
    "sciezka",
    [
        "tests/automat/test_oferta_wymogi_uzup_zywe.py",
        "tests/automat/test_makieta_wymogow.py",
    ],
)
def test_6_fixtury_modulowe_playwright_bez_golego_start_i_z_izolacja(sciezka: str):
    """Każda fixtura o zasięgu > function z Playwright używa menedżera kontekstu i izoluje środowisko przeglądarki."""
    zrodlo = (pomoc.KORZEN / sciezka).read_text(encoding="utf-8")
    drzewo = ast.parse(zrodlo, sciezka)
    for wezel in ast.walk(drzewo):
        if isinstance(wezel, ast.Call) and isinstance(wezel.func, ast.Attribute) and wezel.func.attr == "start":
            assert "sync_playwright" not in ast.unparse(wezel), f"{sciezka}:{wezel.lineno} wywołuje sync_playwright().start()"
    assert "XDG_CONFIG_HOME" in zrodlo and '"HOME"' in zrodlo
    assert "finally:" in zrodlo or "ExitStack" in zrodlo


_PODMIANA_JS = r"""
([kod, d]) => {
  const obce = document.createElement("div");
  obce.innerHTML = '<b data-stan-oferty="625/9" data-stan-rodzaj="dzis-plakietka">Inna</b>'
    + '<b data-stan-oferty="625/11501" data-stan-rodzaj="nieznany">Bez zmian</b>';
  document.body.appendChild(obce);
  const przed = obce.innerHTML;
  new Function("oferta", "stan", kod + "\npodmienStan(oferta, stan);")(d.oferta, d.stan);
  const znaczniki = [...document.querySelectorAll('[data-stan-oferty="625/11501"]')].filter((e) => !obce.contains(e));
  return {
    obceBezZmian: obce.innerHTML === przed,
    rodzaje: znaczniki.map((e) => e.dataset.stanRodzaj),
    niepodmienione: znaczniki.filter((e) => {
      const wzor = e.cloneNode(false);
      wzor.innerHTML = d.stan[e.dataset.stanRodzaj];
      return e.innerHTML !== wzor.innerHTML;
    }).map((e) => e.dataset.stanRodzaj),
  };
}
"""


def test_podmien_stan_z_panelu_po_zatrzymaniu_zmienia_oba_ekrany_i_pomija_obce(strona_pw, tmp_path):
    """`podmienStan` z `panel_odswiez.js` podmienia znaczniki oferty 625/11501, a obcej oferty i nieznanego rodzaju nie rusza."""
    js = (pomoc.KORZEN / "automat" / "panel_odswiez.js").read_text(encoding="utf-8")
    funkcja = re.search(r"function podmienStan\(oferta, stan\) \{[\s\S]*?\n  \}\n", js)
    assert funkcja, "brak podmienStan w panel_odswiez.js"
    strony, d = strony_i_fragment_po_zatrzymaniu(tmp_path)
    oczekiwane = {"oferta": {"oferta-plakietka", "oferta-tryb"}, "dzis": {"dzis-plakietka"}}
    for nazwa, html in strony.items():
        strona_pw.goto("about:blank", wait_until="domcontentloaded")
        strona_pw.set_content(_wbuduj_zasoby(html, "", ""), wait_until="domcontentloaded")
        wynik = strona_pw.evaluate(_PODMIANA_JS, [funkcja[0], d])
        assert oczekiwane[nazwa] <= set(wynik["rodzaje"]), nazwa
        assert wynik["niepodmienione"] == [], nazwa
        assert wynik["obceBezZmian"], nazwa
