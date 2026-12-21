"""Testy czytania trybu pracy ze strony pracodawcy przy szukaniu kanału (D-2026-12-16-09).

Dane zmyślone, atrapy sieci i modelu, bez uruchamiania podprocesów ani prawdziwej przeglądarki.
Część pierwsza: odczyt pól i treści ze strony (każde pole na zapisanej próbce, izolacja ogłoszenia).
Część druga (`test_tryb_pracodawcy_karta.py`): zapis na karcie, spór, rozstrzygnięcia, potok, cykl i panel.
"""

from __future__ import annotations

import datetime
import json

import pytest

import pomoc  # noqa: F401
from automat import tryb_strony
from odsiew import koszty, prompty, skrypt_ocena as so, skrypt_ustawienia as su, tryb_pracodawcy, ustawienia as ust

BEZ_TRYBU = (
    "Szukamy Senior Product Manager do rozwoju platformy analitycznej B2B. "
    "Wymagamy doświadczenia w pracy z zespołem inżynierskim, układaniu roadmapy, "
    "badaniach użytkowników i współpracy z klientami enterprise. "
    "Oferujemy umowę B2B, 26000-30000 PLN netto miesięcznie, współpracę z Polski i język angielski. "
) * 2
TRESC_BEZ_TRYBU = "Own the product roadmap and deliver business outcomes for B2B clients. " * 6


@pytest.fixture(autouse=True)
def _bez_sieci_nbp(monkeypatch):
    monkeypatch.setattr(koszty, "kurs_nbp", lambda: (4.0, "test"))


@pytest.fixture
def konto(monkeypatch):
    """Profil (domyślnie tylko praca zdalna) i ustawienia odsiewu w pamięci."""
    for nazwa in su.POLA:
        monkeypatch.setattr(ust, nazwa, getattr(ust, nazwa))

    def ustaw(dane=None, tryby=("zdalna",), **preferencje):
        su.zastosuj(dane or {}, {"preferencje": {"tryb_pracy": list(tryby), **preferencje}})
        ust.DZIS = "2026-12-16"

    ustaw()
    return ustaw


def wiersz_oferty(
    id_=1,
    opis=BEZ_TRYBU,
    work_mode="",
    decyzja_trybu=so.NIE_WIEM,
    triaz="DO_POTWIERDZENIA_KRYTERIUM",
    url="https://www.linkedin.com/jobs/view/999001/",
    zrodlo="czujka:linkedin",
    kanal="",
    kanal_url="",
    model_=None,
    krok_trybu=2,
    tytul="Senior Product Manager",
):
    """Wiersz magazynu w nazwach kolumn odsiewu z zapisanym wynikiem odsiewu skryptem."""
    oceny = [
        so.ocena("długość opisu", so.PRZECHODZI, "ok", krok=1),
        so.ocena("tryb pracy", decyzja_trybu, "brak słów o trybie", krok=krok_trybu),
        so.ocena("miasto", so.PRZECHODZI, "kryterium wyłączone", krok=3),
        so.ocena("język", so.PRZECHODZI, "ok", krok=5),
    ]
    zapis = {
        "odsiew": oceny,
        "status": "w grze",
        "tryb_oferty": "zdalna" if decyzja_trybu == so.PRZECHODZI else None,
        "profil": {"tryby": ["zdalna"]},
    }
    if model_:
        zapis["model"] = {"wartosci": model_, "pewnosc": {}}
    return {
        "tab": 625,
        "id": id_,
        "Job Title": tytul,
        "Company": "Studio Gamma",
        "Location": "Warszawa, Polska",
        "Salary": "26000-30000 PLN B2B",
        "Job URL": url,
        "Job Description": opis,
        "Work Mode": work_mode,
        "Triaż": triaz,
        "Powód odsiewu": "do potwierdzenia: tryb pracy: w opisie brak słów o trybie" if triaz.startswith("DO_") else "odsiew: ok",
        "Kanał": kanal,
        "Kanał URL": kanal_url,
        "Status aplikacji": "",
        "Pobrano": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
        "Posted": datetime.date.today().isoformat(),
        "zrodlo": zrodlo,
        "Oferta pola": json.dumps({"tryb_z_portalu": work_mode, "metoda_pobrania": "Strona"}),
        "odsiew_skryptem": json.dumps(zapis, ensure_ascii=False),
    }


def atrapa_http(odpowiedzi: dict[str, tuple[int, str, str]]):
    """Atrapa pobierania: zapisuje adresy zapytań, nieznany adres to 404."""
    wywolania: list[str] = []

    def pobierz(url: str, naglowki=None):
        wywolania.append(url)
        return odpowiedzi.get(url, (404, "", url))

    return pobierz, wywolania


def _czytaj(url, **kw):
    tryb_p, _ = tryb_pracodawcy.odczytaj_ze_strony(wiersz_oferty(), 625, url, **kw)
    return tryb_p


# --- 1. Każde pole na zapisanej próbce, bez drugiego pobrania (pkt 1 i 2) ---


def test_workday_remote_type(konto):
    url = "https://gamma.wd5.myworkdayjobs.com/en-US/Gamma_Careers/job/Warsaw/Senior-PM_JR101/apply"
    api_url = "https://gamma.wd5.myworkdayjobs.com/wday/cxs/gamma/Gamma_Careers/job/Warsaw/Senior-PM_JR101"
    payload = json.dumps({"jobPostingInfo": {"remoteType": "Partially Remote", "jobDescription": "<p>Build products.</p>"}})
    pobierz, wyw = atrapa_http({api_url: (200, payload, api_url)})

    w = _czytaj(url, pobierz_fn=pobierz)
    assert w == {"tryb": "hybrydowa", "zrodlo": "strona pracodawcy", "cytat": "Partially Remote", "adres": url, "pole": "remoteType"}
    assert wyw == [api_url]


def test_workday_blad_api_czyta_juz_pobrany_html(konto):
    url = "https://gamma.wd5.myworkdayjobs.com/en-US/Gamma_Careers/job/Warsaw/Senior-PM_JR101"
    html = ("<html><body><main><h1>Senior Product Manager</h1><p>Hybrid work: two days a week in the Warsaw office. "
            + TRESC_BEZ_TRYBU + "</p></main></body></html>")
    pobierz, wyw = atrapa_http({})  # API odpowiada błędem

    w = _czytaj(url, html=html, pobierz_fn=pobierz, crawl4ai_fn=lambda _u: pytest.fail("strona ma treść"))
    assert w["tryb"] == "hybrydowa" and "Hybrid" in w["cytat"]
    assert len(wyw) == 1 and "/wday/cxs/" in wyw[0]


def test_workday_json_ld_telecommute_nie_rozstrzyga(konto):
    """Workday wpisuje „TELECOMMUTE” w JSON-LD także dla „Partially Remote”: przy błędzie API liczy się treść, nie to pole."""
    url = "https://gamma.wd5.myworkdayjobs.com/en-US/Gamma_Careers/job/Warsaw/Senior-PM_JR101"
    html = ('<html><head><script type="application/ld+json">{"@type": "JobPosting", "title": "Senior Product Manager", '
            '"jobLocationType": "TELECOMMUTE"}</script></head><body><main><h1>Senior Product Manager</h1><p>'
            + TRESC_BEZ_TRYBU + "</p></main></body></html>")
    pobierz, _ = atrapa_http({})
    assert _czytaj(url, html=html, pobierz_fn=pobierz, crawl4ai_fn=lambda _u: "") is None


def test_workable_workplace_api_v2_i_zwiad_api_bez_zapytan(konto):
    url = "https://apply.workable.com/studio-gamma/j/ABCD1234/"
    api_url = "https://apply.workable.com/api/v2/accounts/studio-gamma/jobs/ABCD1234"
    payload = json.dumps({"workplace": "hybrid", "description": "<p>Lead product delivery.</p>"})
    pobierz, wyw = atrapa_http({api_url: (200, payload, api_url)})
    w = _czytaj(url, pobierz_fn=pobierz)
    assert (w["tryb"], w["cytat"], wyw) == ("hybrydowa", "hybrid", [api_url])

    pobierz2, wyw2 = atrapa_http({})
    w2 = _czytaj(url, zwiad_api_dane={"system": "workable", "tryb": "remote", "na_liscie": True}, pobierz_fn=pobierz2)
    assert (w2["tryb"], wyw2) == ("zdalna", [])


def test_ashby_pole_z_danych_strony_bez_drugiego_pobrania(konto):
    url = "https://jobs.ashbyhq.com/studiogamma/11111111-2222-3333-4444-555555555555"
    html_ashby = (
        '<html><head><script>window.__appData = {"posting": {"title": "Senior Product Manager", '
        '"workplaceType": "OnSite", "isRemote": false}}; window.__start && window.__start();</script></head><body></body></html>'
    )
    pobierz, wyw = atrapa_http({})
    w = _czytaj(url, html=html_ashby, pobierz_fn=pobierz)
    assert (w["tryb"], w["cytat"], wyw) == ("stacjonarna", "OnSite", [])


def test_ashby_miejsce_ogloszenia_bez_pola_trybu(konto):
    """Ashby bez `workplaceType`: napis miejsca tego ogłoszenia („Europe (remote)”) idzie przez sito jak opis."""
    url = "https://jobs.ashbyhq.com/studiogamma/22222222-2222-3333-4444-555555555555"
    html_ashby = (
        '<html><head><script>window.__appData = {"posting": {"title": "Senior Product Manager", "workplaceType": null, '
        '"locationName": "Europe (remote)", "descriptionHtml": "<p>Own the roadmap.</p>"}, "relatedPostings": '
        '[{"title": "Office Manager", "locationName": "Warsaw (hybrid)"}]}; boot();</script></head><body></body></html>'
    )
    w = _czytaj(url, html=html_ashby, pobierz_fn=atrapa_http({})[0], crawl4ai_fn=lambda _u: pytest.fail("pole miejsca wystarcza"))
    assert (w["tryb"], w["cytat"]) == ("zdalna", "Location: Europe (remote). Own the roadmap.")


def test_lever_workplace_type_i_dane_zwiadu_bez_powtorki(konto):
    url = "https://jobs.lever.co/studiogamma/11111111-2222-3333-4444-555555555555"
    api_url = "https://api.lever.co/v0/postings/studiogamma/11111111-2222-3333-4444-555555555555"
    payload = json.dumps({"text": "Senior Product Manager", "workplaceType": "hybrid", "descriptionPlain": "Own roadmap."})
    pobierz, wyw = atrapa_http({api_url: (200, payload, api_url)})
    w = _czytaj(url, pobierz_fn=pobierz)
    assert (w["tryb"], w["cytat"], wyw) == ("hybrydowa", "hybrid", [api_url])

    # Zwiad już przeczytał ten endpoint: pusty tryb, ale jest treść — bez drugiego zapytania, tryb z krótkiej treści.
    pobierz2, wyw2 = atrapa_http({api_url: (200, payload, api_url)})
    zw = {"system": "lever", "tryb": "", "na_liscie": True, "tresc": "Hybrid, 2 days in office."}
    w2 = _czytaj(url, zwiad_api_dane=zw, pobierz_fn=pobierz2)
    assert (w2["tryb"], wyw2) == ("hybrydowa", [])


def test_greenhouse_metadata_i_dane_zwiadu_z_pytaniami(konto):
    url = "https://job-boards.eu.greenhouse.io/studiogamma/jobs/5074113"
    api_url = "https://boards-api.greenhouse.io/v1/boards/studiogamma/jobs/5074113"
    job = {"title": "Senior Product Manager", "metadata": [{"name": "Workplace Type", "value": "Hybrid"}],
           "content": "&lt;p&gt;Join our product team.&lt;/p&gt;"}
    pobierz, wyw = atrapa_http({api_url: (200, json.dumps(job), api_url)})
    w = _czytaj(url, pobierz_fn=pobierz)
    assert (w["tryb"], w["cytat"], wyw) == ("hybrydowa", "Hybrid", [api_url])

    # Odpowiedź `?questions=true` ze zwiadu niesie te same pola: zero zapytań.
    from automat import zwiad_api

    zw = zwiad_api.z_greenhouse({**job, "questions": []}, url)
    assert (zw["tryb"], "Join our product team" in zw["tresc"]) == ("Hybrid", True)
    pobierz2, wyw2 = atrapa_http({})
    assert (_czytaj(url, zwiad_api_dane=zw, pobierz_fn=pobierz2)["tryb"], wyw2) == ("hybrydowa", [])


def test_smartrecruiters_location_hybrid(konto):
    url = "https://jobs.smartrecruiters.com/StudioGamma/744000012345-senior-product-manager"
    api_url = "https://api.smartrecruiters.com/v1/companies/StudioGamma/postings/744000012345"
    payload = json.dumps({
        "name": "Senior Product Manager", "location": {"city": "Warsaw", "hybrid": True, "remote": False},
        "jobAd": {"sections": {"jobDescription": {"text": "<p>Lead B2B products.</p>"}}},
    })
    pobierz, wyw = atrapa_http({api_url: (200, payload, api_url)})
    assert (_czytaj(url, pobierz_fn=pobierz)["tryb"], wyw) == ("hybrydowa", [api_url])


def test_jsonld_job_location_type_bez_drugiego_pobrania(konto):
    html = (
        '<html><head><script type="application/ld+json">'
        '{"@type":"JobPosting","title":"Senior Product Manager","jobLocationType":"TELECOMMUTE"}'
        "</script></head><body><main><h1>Senior Product Manager</h1><p>Product strategy.</p></main></body></html>"
    )
    pobierz, wyw = atrapa_http({})
    w = _czytaj("https://careers.example.test/jobs/senior-pm", html=html, pobierz_fn=pobierz)
    assert (w["tryb"], w["cytat"], wyw) == ("zdalna", "TELECOMMUTE", [])


def test_adres_od_chatgpt_otwiera_jedna_strone(konto):
    url = "https://careers.example.test/jobs/pm-42"
    html = ("<html><body><main><h1>Senior Product Manager</h1><p>Praca w modelu hybrydowym, 2 dni w biurze w Warszawie. "
            + TRESC_BEZ_TRYBU + "</p></main></body></html>")
    pobierz, wyw = atrapa_http({url: (200, html, url)})
    w = _czytaj(url, pobierz_fn=pobierz)
    assert w["tryb"] == "hybrydowa" and "hybrydowym" in w["cytat"]
    assert wyw == [url]


def test_nieznane_pole_nie_odcina_tresci(konto):
    """Pole „OTHER” nie rozstrzyga, więc decyduje jednoznaczna treść ogłoszenia z tej samej odpowiedzi."""
    url = "https://jobs.lever.co/studiogamma/11111111-2222-3333-4444-555555555555"
    zw = {"system": "lever", "tryb": "OTHER", "na_liscie": True, "tresc": "This is a Hybrid role based in Warsaw."}
    pobierz, wyw = atrapa_http({})
    w = _czytaj(url, zwiad_api_dane=zw, pobierz_fn=pobierz)
    assert (w["tryb"], wyw) == ("hybrydowa", [])
    assert "Hybrid" in w["cytat"]


def test_pusta_strona_spa_uzywa_crawl4ai_najwyzej_raz(konto):
    url = "https://careers.example.test/spa/job/99"
    pobierz, wyw_http = atrapa_http({url: (200, "<html><body><div id='root'></div><script>/* app */</script></body></html>", url)})
    wyw_crawl: list[str] = []

    def crawl(u: str) -> str:
        wyw_crawl.append(u)
        return ("<html><body><nav>Remote jobs</nav><main><h1>Senior Product Manager</h1><p>Work model: Hybrid in Warsaw. "
                + TRESC_BEZ_TRYBU + "</p></main><footer>We hire remote and on-site.</footer></body></html>")

    w = _czytaj(url, pobierz_fn=pobierz, crawl4ai_fn=crawl)
    assert w["tryb"] == "hybrydowa"
    assert (wyw_http, wyw_crawl) == ([url], [url])


@pytest.mark.parametrize("tresc", [TRESC_BEZ_TRYBU, "Senior Product Manager. Apply by sending your CV to our team today."])
def test_strona_z_trescia_nie_wola_crawl4ai(konto, tresc):
    html = f"<html><body><main><h1>Senior Product Manager</h1><p>{tresc}</p></main></body></html>"
    wyw_crawl: list[str] = []
    w = _czytaj("https://careers.example.test/jobs/no-mode", html=html, crawl4ai_fn=lambda u: wyw_crawl.append(u) or "")
    assert w is None
    assert wyw_crawl == []


def test_strona_z_samym_tytulem_idzie_przez_crawl4ai_raz(konto):
    """Pusta aplikacja JS (sam tytuł strony) nie blokuje jedynego odczytu przez Crawl4AI."""
    url = "https://studiogamma.example-hr.test/careers/482"
    wyw: list[str] = []
    wyrenderowany = "<html><body><main><h1>Senior Product Manager</h1><p>Location: Poland (Remote). " + TRESC_BEZ_TRYBU + "</p></main></body></html>"
    html = "<html><head><title>Studio Gamma HR</title></head><body><noscript>You need to enable JavaScript to run this app.</noscript><div id='root'></div></body></html>"
    w = _czytaj(url, html=html, crawl4ai_fn=lambda u: wyw.append(u) or wyrenderowany)
    assert (w["tryb"], wyw) == ("zdalna", [url])


NAKLADKA = (
    "<h2>You are using an unsupported browser.</h2><div>To use this site, please use a supported browser.</div>"
    "<div class='browser-list'><a href='https://browser.example.test/a'>Download Firefox</a>"
    "<a href='https://browser.example.test/b'>Download Chrome</a><a href='https://browser.example.test/c'>Download Edge</a></div>"
)
WYRENDEROWANA_HYBRYDA = (
    "<html><body><main><h1>Senior Product Manager</h1><p>Requisition #: ABC000123 Hybrid</p><p>"
    + TRESC_BEZ_TRYBU + "</p></main></body></html>"
)


@pytest.mark.parametrize("html", [
    # nakładka poza treścią ogłoszenia: po izolacji zostają same znaki („#:”)
    f"<html><head><title>Careers</title></head><body><main><div><span>#:</span></div></main><div id='unsupported-browsers'>{NAKLADKA}</div></body></html>",
    # ukryta nakładka w środku treści strony
    f"<html><body><main><div><span>#:</span></div><div id='unsupported-browsers' style='display: none'>{NAKLADKA}</div></main></body></html>",
    # widoczna nakładka w treści strony: komunikat o przeglądarce to nie ogłoszenie
    f"<html><body><main>{NAKLADKA}<p>Please enable JavaScript to view this page.</p></main></body></html>",
    # sam tytuł oferty w nagłówku dokumentu, bez żadnej treści
    "<html><head><title>Senior Product Manager | Studio Gamma</title></head><body><div id='app'></div></body></html>",
    # aplikacja JS: opis bez słów trybu tylko w danych strony, widoczna treść pusta (pole miejsca pokaże przeglądarka)
    "<html><head><title>Senior Product Manager @ Studio Gamma</title><script type='application/ld+json'>" + json.dumps({
        "@type": "JobPosting", "title": "Senior Product Manager", "description": "<p>" + TRESC_BEZ_TRYBU + "</p>"})
    + f"</script></head><body><div id='root'></div><div hidden>{NAKLADKA}</div></body></html>",
], ids=["nakladka-poza-main", "nakladka-ukryta", "nakladka-w-main", "sam-tytul-dokumentu", "opis-tylko-w-danych-strony"])
@pytest.mark.parametrize("zrodlo", ["html", "pobranie"])
def test_strona_bez_tresci_ogloszenia_idzie_przez_crawl4ai_raz(konto, html, zrodlo):
    """Pustość ocenia się po treści ogłoszenia zostałej po izolacji, a nie po wszystkich słowach strony."""
    url = "https://recruiting.example.test/board/77/?q=ABC000123"
    pobierz, wyw_http = atrapa_http({url: (200, html, url)})
    wyw: list[str] = []
    kw = {"html": html} if zrodlo == "html" else {}
    w = _czytaj(url, pobierz_fn=pobierz, crawl4ai_fn=lambda u: wyw.append(u) or WYRENDEROWANA_HYBRYDA, **kw)
    assert (w["tryb"], wyw) == ("hybrydowa", [url])
    assert "ABC000123 Hybrid" in w["cytat"]
    assert wyw_http == ([] if zrodlo == "html" else [url])


def test_nakladka_po_crawl4ai_bez_trybu_niczego_nie_odrzuca(konto):
    """Wyrenderowana strona bez słów trybu zostawia tryb nieznany, a Crawl4AI nie rusza drugi raz."""
    url = "https://recruiting.example.test/board/77/?q=ABC000124"
    html = f"<html><body><main><span>#:</span></main><div>{NAKLADKA}</div></body></html>"
    wyw: list[str] = []
    wyrenderowany = f"<html><body><main><h1>Senior Product Manager</h1><p>{TRESC_BEZ_TRYBU}</p></main></body></html>"
    assert _czytaj(url, html=html, crawl4ai_fn=lambda u: wyw.append(u) or wyrenderowany) is None
    assert wyw == [url]


def test_pole_bez_rozstrzygniecia_i_nakladka_ida_przez_crawl4ai(konto):
    """Pole o nieznanej wartości nie rozstrzyga, więc strona z samą nakładką nadal dostaje jeden odczyt."""
    url = "https://recruiting.example.test/board/77/?q=ABC000125"
    ld = json.dumps({"@type": "JobPosting", "title": "Senior Product Manager", "jobLocationType": "OTHER"})
    html = f"<html><head><script type='application/ld+json'>{ld}</script></head><body><main>#:</main><div>{NAKLADKA}</div></body></html>"
    wyw: list[str] = []
    w = _czytaj(url, html=html, crawl4ai_fn=lambda u: wyw.append(u) or WYRENDEROWANA_HYBRYDA)
    assert (w["tryb"], wyw) == ("hybrydowa", [url])


@pytest.mark.parametrize("html", [
    # krótkie, prawdziwe ogłoszenie: tytuł i jedno zdanie
    "<html><body><main><h1>Senior Product Manager</h1><p>Apply by sending your CV.</p></main></body></html>",
    # krótkie ogłoszenie obok nakładki przeglądarki
    f"<html><body><main><h1>Senior Product Manager</h1><p>Join our team in Warsaw.</p></main><div>{NAKLADKA}</div></body></html>",
], ids=["tytul-i-zdanie", "ogloszenie-obok-nakladki"])
def test_krotkie_prawdziwe_ogloszenie_nie_wola_crawl4ai(konto, html):
    assert _czytaj("https://careers.example.test/jobs/short2", html=html, crawl4ai_fn=lambda _u: pytest.fail("strona ma treść ogłoszenia")) is None


def test_workable_wykaz_bez_trybu_czyta_pole_z_api_v2_bez_crawl4ai(konto):
    """Wykaz ofert Workable ze zwiadu bez pola trybu: jedno zapytanie o to ogłoszenie daje pole `workplace`."""
    url = "https://apply.workable.com/studiogamma/j/ABC123DEF4"
    api = "https://apply.workable.com/api/v2/accounts/studiogamma/jobs/ABC123DEF4"
    zw = {"system": "workable", "tryb": "", "na_liscie": True, "tresc": TRESC_BEZ_TRYBU}
    pobierz, wyw = atrapa_http({api: (200, json.dumps({"title": "Senior Product Manager", "workplace": "hybrid"}), api)})
    w = _czytaj(url, zwiad_api_dane=zw, pobierz_fn=pobierz, crawl4ai_fn=lambda _u: pytest.fail("pole jest w API"))
    assert (w["tryb"], wyw) == ("hybrydowa", [api])


@pytest.mark.parametrize("html", [
    "<html><body><main><h1>Senior Product Manager</h1><p>Fully remote role.</p></main></body></html>",
    "<html><body><article><h2>Senior Product Manager</h2><p>Hybrid, Warsaw.</p></article></body></html>",
])
def test_krotka_tresc_ogloszenia_tez_sie_liczy(konto, html):
    """Krótki wpis nie jest porzucany ani nie woła przeglądarki: liczy się każda treść tego ogłoszenia."""
    w = _czytaj("https://careers.example.test/jobs/short", html=html, crawl4ai_fn=lambda _u: pytest.fail("strona ma treść"))
    assert w["tryb"] in ("zdalna", "hybrydowa") and w["cytat"]


def test_blad_sieci_niczego_nie_odrzuca(konto):
    def pad(url: str, naglowki=None):
        raise OSError("network timeout")

    assert _czytaj("https://careers.example.test/jobs/err", pobierz_fn=pad, crawl4ai_fn=lambda _u: "") is None
    wpis, metryki = tryb_pracodawcy.sprawdz_dla_kanalu(
        wiersz_oferty(), 625, {"kanal_url": "https://careers.example.test/jobs/err"}, pobierz_fn=pad, crawl4ai_fn=lambda _u: "",
    )
    assert wpis == {} and metryki["znaleziono"] == 0 and metryki["odpadlo"] == 0


def test_prompt_chatgpt_bez_pytania_o_tryb():
    tekst = prompty.PROMPT_KANAL.lower()
    assert "tryb pracy" not in tekst
    assert "work_mode" not in tekst
    assert "remote_type" not in tekst


# --- 2. Liczy się tylko treść tego ogłoszenia (pkt 6) ---


@pytest.mark.parametrize(
    "html_strony",
    [
        pytest.param(
            "<html><body><main><h1>Senior Product Manager</h1><p>Build analytics tools for B2B teams across Europe.</p>"
            "<section class='similar-jobs'><h2>Similar jobs</h2><a href='/jobs/2'>Data Analyst — Hybrid</a></section>"
            "</main></body></html>", id="sekcja-podobnych-ofert"),
        pytest.param(
            "<html><body><main>"
            "<article><h1>Senior Product Manager</h1><p>Own roadmap and backlog for our SaaS suite. " + TRESC_BEZ_TRYBU + "</p></article>"
            "<article><h2>Frontend Developer</h2><p>Hybrid work in Gdansk office.</p></article>"
            "</main></body></html>", id="druga-oferta-w-article"),
        pytest.param(
            "<html><body><main><h1>Senior Product Manager</h1><p>" + TRESC_BEZ_TRYBU + "</p>"
            "<article><h2>Data Engineer</h2><p>Hybrid work, 3 days in the Gdansk office, great team.</p></article>"
            "</main></body></html>", id="jeden-obcy-article-w-main"),
        pytest.param(
            "<html><body><header><nav><a href='/hybrid'>Hybrid roles</a></nav></header>"
            "<main><h1>Senior Product Manager</h1><select><option>Hybrid</option><option>Remote</option></select>"
            "<p>Lead cross-functional teams delivering enterprise software.</p>"
            "<h2>Podobne oferty</h2><p>QA Engineer (Hybrid, Warsaw)</p></main>"
            "<footer>We support hybrid and on-site teams worldwide.</footer></body></html>", id="menu-stopka-filtr"),
        pytest.param(
            "<html><body><main><h1>Senior Product Manager</h1>"
            "<p>About Remote Craft Studio: At Remote Craft Studio we build payroll tools for companies.</p>"
            "</main></body></html>", id="nazwa-firmy"),
        pytest.param(
            "<html><body><main><h1>Senior Product Manager</h1>"
            "<p>Praca w modelu hybrydowym: 2 dni pracy zdalnej, 3 dni z biura.</p></main></body></html>", id="dwa-tryby"),
        pytest.param(
            '<html><head><script id="__NEXT_DATA__" type="application/json">{"props":{"job":{"title":"Senior Product Manager"},'
            '"relatedJobs":[{"title":"Office Manager","workplaceType":"ON_SITE"}]}}</script></head>'
            "<body><main><h1>Senior Product Manager</h1><p>" + TRESC_BEZ_TRYBU + "</p></main></body></html>", id="relatedJobs"),
        pytest.param(
            '<html><head><script type="application/ld+json">[{"@type":"JobPosting","title":"Warehouse Lead","jobLocationType":"ONSITE"},'
            '{"@type":"JobPosting","title":"Data Analyst","jobLocationType":"TELECOMMUTE"}]</script></head>'
            "<body><main><h1>Senior Product Manager</h1><p>" + TRESC_BEZ_TRYBU + "</p></main></body></html>", id="obce-JobPosting"),
        pytest.param(
            '<html><head><script type="application/ld+json">{"@type":"JobPosting","title":"Warehouse Lead","jobLocationType":"ONSITE"}'
            "</script></head><body><main><h1>Senior Product Manager</h1><p>" + TRESC_BEZ_TRYBU + "</p></main></body></html>",
            id="pojedynczy-obcy-JobPosting"),
        pytest.param(
            '<html><head><script type="application/json">{"jobs":[{"id":1,"remoteType":"Hybrid"}]}</script></head>'
            "<body><main><h1>Senior Product Manager</h1><p>" + TRESC_BEZ_TRYBU + "</p></main></body></html>", id="remoteType-bez-tytulu"),
        pytest.param(
            '<html><body><script>var cfg = {"workplaceType":"hybrid"};</script><main><h1>Senior Product Manager</h1><p>'
            + TRESC_BEZ_TRYBU + "</p></main></body></html>", id="globalne-pole-w-skrypcie"),
    ],
)
def test_obce_elementy_i_wieloznacznosc_nie_daja_trybu(konto, html_strony):
    wiersz = wiersz_oferty()
    wiersz["Company"] = "Remote Craft Studio"
    w, _ = tryb_pracodawcy.odczytaj_ze_strony(
        wiersz, 625, "https://careers.example.test/jobs/1", html=html_strony, crawl4ai_fn=lambda _: ""
    )
    assert w is None


def test_wiele_wpisow_bez_jednoznacznego_nie_bierze_pierwszego():
    html = ("<html><body><main>"
            "<article><h2>Senior Product Manager</h2><p>Hybrid, Gdansk office. " + TRESC_BEZ_TRYBU + "</p></article>"
            "<article><h2>Senior Product Manager</h2><p>Fully remote from Poland. " + TRESC_BEZ_TRYBU + "</p></article>"
            "</main></body></html>")
    assert tryb_strony.wyizoluj_tekst_html(html, ("Senior Product Manager",)) == ""


def test_crawl4ai_tekst_izolowany_bez_menu_stopki_i_rekomendacji(konto):
    url = "https://careers.example.test/spa/job/7"
    pobierz, _ = atrapa_http({url: (200, "<html><body><div id='app'></div></body></html>", url)})
    wyrenderowany = ("<html><body><header class='site-header'>Hybrid jobs</header><main><h1>Senior Product Manager</h1><p>"
                     + TRESC_BEZ_TRYBU + "</p><div class='recommended-jobs'>Data Analyst (Hybrid)</div></main>"
                     "<footer>Remote-first and on-site teams</footer></body></html>")
    assert _czytaj(url, pobierz_fn=pobierz, crawl4ai_fn=lambda _u: wyrenderowany) is None
