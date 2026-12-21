"""Adres tablicy z adresu stanowiska i odczyt wykazu nowych systemów na zapisanych próbkach odpowiedzi.

Próbki mają format prawdziwych odpowiedzi tych systemów (pola, znaczniki), ale firmy i stanowiska są zmyślone.
"""

import json

import pytest

import pomoc  # noqa: F401
from automat import tablice_ats as ta

BREEZY = json.dumps([
    {"id": "a1", "friendly_id": "a1-qa-analyst", "name": "B-CPT-101 QA Analyst",
     "url": "https://kestrel.breezy.hr/p/a1-b-cpt-101-qa-analyst", "type": {"id": "fullTime"},
     "location": {"name": "Worldwide", "is_remote": True}, "company": {"name": "Kestrel Freight"}},
    {"id": "b2", "name": "Data Engineer", "url": "https://kestrel.breezy.hr/p/b2-data-engineer",
     "company": {"name": "Kestrel Freight"}},
])
BAMBOO = json.dumps({"meta": {"totalCount": 2}, "result": [
    {"id": "348", "jobOpeningName": "Senior SAP Consultant", "departmentLabel": "Delivery",
     "location": {"city": "Kraków", "state": None}, "isRemote": None, "locationType": "1"},
    {"id": "457", "jobOpeningName": "QA Analyst", "location": {"city": None}},
]})
TEAMTAILOR = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:tt="https://teamtailor.com/locations">
  <channel>
    <title>Orla Systems</title>
    <description>Current job openings</description>
    <link>https://careers.orla.test/jobs</link>
    <item>
      <title>QA Analyst</title>
      <description>&lt;p&gt;Opis&lt;/p&gt;</description>
      <link>https://careers.orla.test/jobs/7299398-qa-analyst</link>
      <remoteStatus>fully</remoteStatus>
      <guid>ac20644b-f1c9-4d3e-b6d8-feee6aea3e84</guid>
    </item>
    <item>
      <title>Product GTM Lead, Fraud &amp; Risk</title>
      <link>https://careers.orla.test/jobs/8889470-product-gtm-lead</link>
    </item>
  </channel>
</rss>"""
WORKDAY = json.dumps({"total": 2, "jobPostings": [
    {"title": "QA Analyst", "externalPath": "/job/Krakow/QA-Analyst_R-1001", "timeType": "Full time",
     "locationsText": "Kraków", "postedOn": "Posted Today", "bulletFields": ["R-1001"]},
    {"title": "Field Engineer", "externalPath": "/job/Gdansk/Field-Engineer_R-1002"},
]})
SUCCESSFACTORS = """<html><body><table id="searchresults"><tr class="data-row"><td>
<a href="/job/Gdansk-QA-Analyst-80-309/1466427033/" class="jobTitle-link">QA Analyst</a>
<a href="/job/Gdansk-QA-Analyst-80-309/1466427033/">QA Analyst</a></td></tr>
<tr><td><a href="/job/Vancouver-Software-Architect/1443510133/" class="jobTitle-link">Software Architect</a></td></tr>
<tr><td><a href="/content/Benefits/">Benefits</a></td></tr></table></body></html>"""
ERECRUITER = """<html><head><meta property="og:site_name" content="Sowa Data Kariera"></head><body>
<a href="/oferty-pracy">Oferty pracy</a></body></html>"""
ERECRUITER_LISTA = """<html><body>
<a href="/pracuj-w-centrali/22567,qa-analyst-m-k">QA Analyst (m/k)</a>
<a href="https://system.erecruiter.pl/FormTemplates/RecruitmentForm.aspx?webid=ABC">Aplikuj</a>
<a href="/kontakt">Kontakt</a></body></html>"""


class Siec:
    def __init__(self, strony):
        self.strony, self.wyslane = strony, []

    def __call__(self, url, timeout=None):
        kod, tresc = self.strony.get(url, (404, ""))
        return kod, tresc, url

    def wyslij(self, url, dane):
        self.wyslane.append((url, dane))
        return self.strony.get(url, (404, ""))


@pytest.mark.parametrize("url, system, tablica", [
    ("https://kestrel.breezy.hr/p/a1-qa-analyst", "Breezy HR", "https://kestrel.breezy.hr/"),
    ("https://kestrel.bamboohr.com/careers/457", "BambooHR", "https://kestrel.bamboohr.com/careers"),
    ("https://careers.orla.test/jobs/7299398-qa-analyst", "Teamtailor", "https://careers.orla.test/jobs"),
    ("https://orla.teamtailor.com/jobs/7299398-qa-analyst", "Teamtailor", "https://orla.teamtailor.com/jobs"),
    ("https://sowa.wd3.myworkdayjobs.com/en-US/sowa-ext/job/Krakow/QA-Analyst_R-1001", "Workday",
     "https://sowa.wd3.myworkdayjobs.com/en-US/sowa-ext"),
    ("https://sowa.wd3.myworkdayjobs.com/sowa-ext/job/Krakow/QA-Analyst_R-1001", "Workday",
     "https://sowa.wd3.myworkdayjobs.com/sowa-ext"),
    ("https://careers.wilga.test/job/Gdansk-QA-Analyst-80-309/1466427033/", "SuccessFactors", "https://careers.wilga.test"),
    ("https://jobs.wilga.test/job/QA-Analyst/13273-en_US", "SuccessFactors", "https://jobs.wilga.test"),
    ("https://system.erecruiter.pl/FormTemplates/JobsList.aspx?cfg=1234", "eRecruiter",
     "https://system.erecruiter.pl/FormTemplates/JobsList.aspx?cfg=1234"),
    ("https://apply.workable.com/kestrel/j/ABC123/", "Workable", "https://apply.workable.com/kestrel/"),
    ("https://job-boards.greenhouse.io/kestrel/jobs/4001", "Greenhouse", "https://job-boards.greenhouse.io/kestrel"),
    ("https://jobs.lever.co/kestrel/0a1b", "Lever", "https://jobs.lever.co/kestrel"),
    ("https://jobs.ashbyhq.com/kestrel/59399a48", "Ashby", "https://jobs.ashbyhq.com/kestrel"),
])
def test_tablica_z_adresu_stanowiska(url, system, tablica):
    assert ta.rozpoznaj(url) == (system, tablica)
    assert ta.ogolna_strona(tablica)
    assert ta.ogolna_strona(url) is (url == tablica)


@pytest.mark.parametrize("url", [
    "https://justjoin.it/job-offer/kestrel-qa", "https://www.linkedin.com/jobs/view/1",
    "https://system.erecruiter.pl/FormTemplates/RecruitmentForm.aspx?webid=ABC", "https://kestrel.test/kariera/qa",
    "https://apply.workable.com/j/0A1B2C3D4E",
])
def test_bez_tablicy_dla_portali_i_nieznanych_adresow(url):
    assert ta.rozpoznaj(url) is None


@pytest.mark.parametrize("url, ogolna", [
    ("https://kestrel.test/", True), ("https://kestrel.test/kariera", True), ("https://kestrel.test/en/careers/", True),
    ("https://kestrel.test/kariera/qa-analyst", False), ("https://apply.workable.com/kestrel", True),
    ("https://system.erecruiter.pl/FormTemplates/RecruitmentForm.aspx?webid=ABC", False),
    ("https://sowa.wd3.myworkdayjobs.com/sowa-ext", True),
])
def test_strona_ogolna_a_stanowisko(url, ogolna):
    assert ta.ogolna_strona(url) is ogolna


def _czytaj(system, tablica, tytul, strony):
    siec = Siec(strony)
    return ta.czytaj(system, tablica, tytul, pobierz=siec, wyslij=siec.wyslij), siec


def test_breezy_hr():
    w, _ = _czytaj("Breezy HR", "https://kestrel.breezy.hr/", "QA Analyst",
                   {"https://kestrel.breezy.hr/json": (200, BREEZY)})
    assert w.firma == "Kestrel Freight"
    assert [o["url"] for o in ta.kandydaci(w, "QA Analyst")] == ["https://kestrel.breezy.hr/p/a1-b-cpt-101-qa-analyst"]


def test_bamboohr():
    w, _ = _czytaj("BambooHR", "https://kestrel.bamboohr.com/careers", "QA Analyst",
                   {"https://kestrel.bamboohr.com/careers/list": (200, BAMBOO)})
    assert [o["url"] for o in ta.kandydaci(w, "QA Analyst")] == ["https://kestrel.bamboohr.com/careers/457"]


def test_teamtailor():
    w, _ = _czytaj("Teamtailor", "https://careers.orla.test/jobs", "Product GTM Lead, Fraud & Risk",
                   {"https://careers.orla.test/jobs.rss": (200, TEAMTAILOR)})
    assert w.firma == "Orla Systems" and len(w.oferty) == 2
    assert [o["url"] for o in ta.kandydaci(w, "Product GTM Lead, Fraud & Risk")] == [
        "https://careers.orla.test/jobs/8889470-product-gtm-lead"]


def test_workday_szuka_po_tytule():
    api = "https://sowa.wd3.myworkdayjobs.com/wday/cxs/sowa/sowa-ext/jobs"
    w, siec = _czytaj("Workday", "https://sowa.wd3.myworkdayjobs.com/en-US/sowa-ext", "QA Analyst", {api: (200, WORKDAY)})
    assert siec.wyslane[0] == (api, {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "QA Analyst"})
    assert [o["url"] for o in ta.kandydaci(w, "QA Analyst")] == [
        "https://sowa.wd3.myworkdayjobs.com/en-US/sowa-ext/job/Krakow/QA-Analyst_R-1001"]


def test_successfactors_wyszukiwarka_strony():
    w, _ = _czytaj("SuccessFactors", "https://careers.wilga.test", "QA Analyst",
                   {"https://careers.wilga.test/search/?q=QA%20Analyst": (200, SUCCESSFACTORS)})
    assert len(w.oferty) == 2
    assert [o["url"] for o in ta.kandydaci(w, "QA Analyst")] == [
        "https://careers.wilga.test/job/Gdansk-QA-Analyst-80-309/1466427033/"]


def test_erecruiter_strona_tablicy_z_podstrona_listy():
    w, _ = _czytaj("eRecruiter", "https://kariera.sowa.test/", "QA Analyst", {
        "https://kariera.sowa.test/": (200, ERECRUITER),
        "https://kariera.sowa.test/oferty-pracy": (200, ERECRUITER_LISTA),
    })
    assert w.firma == "Sowa Data Kariera"
    assert [o["url"] for o in ta.kandydaci(w, "QA Analyst")] == [
        "https://kariera.sowa.test/pracuj-w-centrali/22567,qa-analyst-m-k"]


def test_pusta_strona_czytana_przez_crawl4ai():
    siec = Siec({"https://kariera.sowa.test/oferty": (200, "<div id='app'></div>")})
    w = ta.czytaj("strona", "https://kariera.sowa.test/oferty", "QA Analyst", pobierz=siec,
                  crawl=lambda u: ERECRUITER_LISTA)
    assert [o["url"] for o in ta.kandydaci(w, "QA Analyst")] == [
        "https://kariera.sowa.test/pracuj-w-centrali/22567,qa-analyst-m-k"]


@pytest.mark.parametrize("kod", [404, 410])
def test_brak_tablicy_to_znikla(kod):
    w, _ = _czytaj("Breezy HR", "https://kestrel.breezy.hr/", "QA Analyst", {"https://kestrel.breezy.hr/json": (kod, "")})
    assert w.znikla and w.oferty is None


def test_blad_sieci_to_nie_znikla():
    w, _ = _czytaj("Breezy HR", "https://kestrel.breezy.hr/", "QA Analyst", {"https://kestrel.breezy.hr/json": (0, "")})
    assert not w.znikla and w.oferty is None


def test_workday_bez_wysylki_to_blad_a_nie_brak():
    w = ta.czytaj("Workday", "https://sowa.wd3.myworkdayjobs.com/sowa-ext", "QA", pobierz=Siec({}))
    assert w.kod == 0 and w.oferty is None


WORKABLE_V3 = json.dumps({"results": [
    {"id": 101, "shortcode": "7A1B2C3D4E", "title": "QA Analyst", "remote": False,
     "location": {"city": "Kraków", "country": "Poland", "countryCode": "PL"}, "workplace": "hybrid"},
    {"id": 102, "shortcode": "8F9E0D1C2B", "title": "QA Analyst (Gdańsk)", "remote": False},
], "total": 2})


@pytest.mark.parametrize("kod_widzetu, wyszukiwarka", [(429, True), (503, True), (404, False)])
def test_workable_przy_odmowie_widzetu_pyta_wyszukiwarke_tablicy(kod_widzetu, wyszukiwarka):
    widzet = "https://apply.workable.com/api/v1/widget/accounts/kestrel?details=true"
    api = "https://apply.workable.com/api/v3/accounts/kestrel/jobs"
    w, siec = _czytaj("Workable", "https://apply.workable.com/kestrel/", "QA Analyst",
                      {widzet: (kod_widzetu, ""), api: (200, WORKABLE_V3)})
    assert bool(siec.wyslane) is wyszukiwarka
    if not wyszukiwarka:
        assert w.znikla and w.oferty is None
        return
    assert siec.wyslane[0] == (api, {"query": "QA Analyst", "remote": []})
    assert w.po_tytule and [o["url"] for o in ta.kandydaci(w, "QA Analyst")] == [
        "https://apply.workable.com/kestrel/j/7A1B2C3D4E/", "https://apply.workable.com/kestrel/j/8F9E0D1C2B/"]
