"""Sprawdza oba warianty makiety wymogów we wszystkich stanach: z pliku, a w przeglądarce tylko przy robieniu zrzutów."""

import os
import re
from pathlib import Path
from shutil import which

import pytest

import pomoc

MAKIETA = Path(__file__).resolve().parents[2] / "docs/wyglad-2026-12/teczka-oferty-wymogi.html"
WARIANTY = ["tabela", "karty"]
STANY = [
    ("ocenione", "79%", 8, "3 pełne, 2 częściowe, 1 brak, 2 nie dotyczy"),
    ("oczekuje", None, 8, "Czeka na ocenę"),
    ("blad-oceny", None, 8, "następnym cyklu"),
    ("puste", None, 0, "W ogłoszeniu nie ma wymogów"),
    ("blad-odczytu", None, 0, "Nie udało się odczytać wymogów"),
    ("za-dlugie", None, 0, "Ogłoszenie jest za długie"),
    ("starsza", "94%", 0, "wcześniejszej oceny"),
    ("blizniak", "79%", 0, "Przepisano z oferty"),
    ("zatrzymana", None, 0, "Czeka na Twoją decyzję"),
]
# Identyfikatory przypadków bez spacji i polskich znaków: da się je podać pytestowi w wierszu poleceń.
NAZWY_STANOW = [stan[0] for stan in STANY]
WARTOSCI = {"ok": 1, "warn": 0.5, "fail": 0}
WAGI = {"Kluczowy": 3, "Mile widziany": 1}


def _blok(html, nazwa, koniec):
    return html.split(f"const {nazwa} = ", 1)[1].split(koniec, 1)[0]


@pytest.fixture(scope="module")
def html():
    return MAKIETA.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def wymogi(html):
    return re.findall(r"rodzaj: '([^']+)', ocena: '(\w+)'(?:, koszyk: '([^']+)')?", _blok(html, "WYMOGI", "];"))


@pytest.fixture(scope="module")
def stany(html):
    wiersze = re.findall(r"^\s+'?([a-z-]+)'?: \{(.*)\},?$", _blok(html, "STANY_WYMOGOW", "};"), re.M)
    return dict(wiersze)


def test_przelaczniki_maja_oba_warianty_i_wszystkie_stany(html, stany):
    assert re.findall(r'data-wariant="([a-z-]+)"', html) == WARIANTY
    assert re.findall(r'data-wymogi-stan="([a-z-]+)"', html) == NAZWY_STANOW
    assert list(stany) == NAZWY_STANOW
    assert "wariantWymogow === 'tabela'" in html
    assert 'class="wymogi-tabela"' in html and 'class="fit-list wymogi-karty"' in html


def test_wymogi_kluczowe_przed_mile_widzianymi_i_procent_z_wag(html, wymogi, stany):
    assert [rodzaj for rodzaj, _, _ in wymogi] == ["Kluczowy"] * 5 + ["Mile widziany"] * 3
    poza = [koszyk for _, ocena, koszyk in wymogi if ocena == "neutral"]
    assert poza == ["", ""]
    assert all(koszyk for _, ocena, koszyk in wymogi if ocena != "neutral")
    liczone = [(WAGI[rodzaj], WARTOSCI[ocena]) for rodzaj, ocena, _ in wymogi if ocena != "neutral"]
    procent = round(sum(waga * wartosc for waga, wartosc in liczone) / sum(waga for waga, _ in liczone) * 100)
    assert f"procent: {procent}," in stany["ocenione"]
    oceny = [ocena for _, ocena, _ in wymogi]
    assert [oceny.count(ocena) for ocena in ("ok", "warn", "fail", "neutral")] == [3, 2, 1, 2]
    assert "pełne, ${licz('warn')} częściowe, ${licz('fail')} brak, ${licz('neutral')} nie dotyczy" in html
    assert "nie liczy się do procentu" in html and "Koszyk „${wymog.koszyk}”" in html


@pytest.mark.parametrize("stan,procent,wiersze,opis", STANY, ids=NAZWY_STANOW)
def test_stan_w_pliku(stany, stan, procent, wiersze, opis):
    dane = stany[stan]
    assert ("lista: true" in dane) == bool(wiersze)
    assert (re.search(r"procent: (\d+)", dane) or [None, None])[1] == (procent.rstrip("%") if procent else None)
    assert ("akcja: true" in dane) == (stan == "zatrzymana")
    if stan != "ocenione":
        assert opis in dane


def test_makieta_bez_starych_znakow_i_nazw_plikow(html):
    dodane = html.split("const WYMOGI = ", 1)[1].split("function ofertaDoPodgladu", 1)[0]
    assert not re.search(r"[⛔⚠]|\.(md|json|py)\b", dodane)
    assert "Pisz mimo to" in dodane


@pytest.fixture(scope="module")
def strona():
    # Przeglądarka służy do zrzutów i oglądu wyglądu; treść stanów sprawdzają testy z pliku powyżej.
    if not os.getenv("WYMOGI_ZRZUTY"):
        pytest.skip("Przeglądarka tylko przy robieniu zrzutów (WYMOGI_ZRZUTY=katalog)")
    playwright = pytest.importorskip("playwright.sync_api")
    if not which("google-chrome"):
        pytest.skip("Zrzuty makiety robimy w Google Chrome")
    with pomoc.katalog_tmp_chrome("cm-") as kat_str:
        katalog = Path(kat_str)
        dom = katalog / "h"
        dom.mkdir(exist_ok=True)
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("ODSIEW_CLAUDE_TOKEN_PLIK", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME")
        }
        env.update({"HOME": str(dom), "TMPDIR": str(katalog), "TMP": str(katalog), "TEMP": str(katalog)})
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", env=env)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1030})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.route("https://**/*", lambda route: route.abort())
                page.goto(MAKIETA.as_uri())
                yield page
            finally:
                browser.close()
            assert not errors

@pytest.mark.parametrize("wariant", WARIANTY)
@pytest.mark.parametrize("stan,procent,wiersze,opis", STANY, ids=NAZWY_STANOW)
def test_stan_w_przegladarce(strona, wariant, stan, procent, wiersze, opis):
    strona.locator(f'[data-wariant="{wariant}"]').click()
    strona.locator(f'[data-wymogi-stan="{stan}"]').click()
    karta = strona.locator("#wymogi-ogloszenia")
    assert strona.locator(f'[data-wariant="{wariant}"]').get_attribute("aria-pressed") == "true"
    assert strona.locator(f'[data-wymogi-stan="{stan}"]').get_attribute("aria-pressed") == "true"
    assert opis in karta.inner_text()
    assert karta.locator(".wymogi-procent").inner_text() == (procent or "Brak")
    assert strona.locator(".offer-header-card .score-card-val").inner_text() == (procent or "Brak")
    assert karta.locator(".wymog").count() == wiersze
    assert karta.get_by_role("table").count() == int(wiersze > 0 and wariant == "tabela")
    if wiersze:
        assert karta.locator(".wymog-rodzaj").all_text_contents() == ["Kluczowy"] * 5 + ["Mile widziany"] * 3
    if stan == "ocenione":
        poza_ocena = karta.locator(".wymog.poza-ocena")
        assert poza_ocena.count() == 2
        poza_ocena.first.focus()
        assert "nie liczy się do procentu" in strona.locator("#cvTooltip").inner_text()
        karta.locator(".wymog").first.focus()
        assert "Koszyk" in strona.locator("#cvTooltip").inner_text()
        strona.locator(f'[data-wymogi-stan="{stan}"]').focus()
    akcja = karta.get_by_role("button", name="Pisz mimo to")
    assert akcja.count() == int(stan == "zatrzymana")
    if katalog := os.getenv("WYMOGI_ZRZUTY"):
        strona.evaluate("window.scrollTo(0, 0)")
        strona.mouse.move(1438, 1028)
        strona.screenshot(path=f"{katalog}/{wariant}-{stan}.png", animations="disabled")
    if stan == "zatrzymana":
        akcja.click()
        assert strona.get_by_text("Zlecono pisanie CV.", exact=True).is_visible()
