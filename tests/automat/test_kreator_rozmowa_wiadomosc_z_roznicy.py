"""Rozmowa „Czego szukasz”: wiadomość po zmianie tekstem składa kod z różnicy stanu (doprecyzowanie kierownika 19.12).

Zmyślona księgowa i atrapa modelu z `test_kreator_rozmowa`; wywołania funkcji w procesie testu, bez serwera HTTP.

Jeden test sparametryzowany po przypadkach z dotychczasowych przeglądów, od razu i po „Dodaj mimo to”, z modelem, który
zmienia i nie zmienia treści portalu. Dla każdego przypadku sprawdza:
(a) żaden fragment pola `zdanie` modelu nie trafia do wiadomości;
(b) wiadomość to dokładnie zdania z różnicy stanu, zgodne z podsumowaniem (po sporze zaczyna się od „Dodane i zapisane.”);
(c) każde zdanie o portalu, frazie i zgodzie opisuje zmianę, która naprawdę zaszła między stanem przed i po.
"""

import re

import pytest
from test_kreator_rozmowa_liczby_zagranica import zmiana
from test_kreator_rozmowa_portale_tekstem import Sprawdzenia
from test_kreator_rozmowa_spojnosc import BEZ_ZAGRANICY, FRAZY

from automat import start_rozmowa_koniec as rk
from automat import start_rozmowa_portale as rpt
from automat import start_rozmowa_stan as rs
from automat import start_rozmowa_odsiew as ro
from automat import start_rozmowa_zapis as rz
from automat import ustawienia_klucze_szukanie as uks

BEZ_KSIEGOWA = {**FRAZY, "pracuj": [f for f in FRAZY["pracuj"] if f != "księgowa"]}
BEZ_KADRY_PLACE = {**FRAZY, "pracuj": [f for f in FRAZY["pracuj"] if f != "kadry i płace"]}
BEZ_GRUPY_PLACE = {**FRAZY, "linkedin": [FRAZY["linkedin"][0]]}
BEZ_PAYROLL = {**FRAZY, "zagraniczne": ["accountant"]}
BEZ_RDZEN_PLAC = {**FRAZY, "rdzen": [s for s in FRAZY["rdzen"] if s != "płac*"]}
Z_KONTROLING = {**FRAZY, "pracuj": [*FRAZY["pracuj"], "kontroling"]}
CONTROLLER = {**FRAZY, "linkedin": [{"grupa": "Księgowość", "stanowiska": ["Controller", "Senior Accountant", "Księgowa"]},
                                    FRAZY["linkedin"][1]]}
BEZ_PRACUJ = {**FRAZY, "pomijam": [*FRAZY["pomijam"], {"portal": "pracuj", "powod": "tak chcesz"}]}
BEZ_LINKEDIN = {**FRAZY, "pomijam": [*FRAZY["pomijam"], {"portal": "linkedin", "powod": "tak chcesz"}]}
BEZ_HIMALAYAS_I_KSIEGOWA = {**BEZ_KSIEGOWA, "pomijam": [*FRAZY["pomijam"], {"portal": "himalayas", "powod": "tak chcesz"}]}
GRUPA_PLACE = "LinkedIn: usuwam „Payroll Specialist”, „Specjalista ds. płac”."

# (nazwa, prośba, zdanie modelu, propozycja modelu, zagranica modelu, oczekiwana wiadomość bez wstępu)
PRZYPADKI = [
    ("pracuj_razem_z_frazami_zmienia", "bez Pracuj.pl", "Wyłączam Pracuj.pl razem z jego frazami.", BEZ_KSIEGOWA, "",
     "Pracuj.pl: usuwam „księgowa”."),
    ("pracuj_razem_z_frazami_bez_zmiany", "bez Pracuj.pl", "Wyłączam Pracuj.pl razem z jego frazami.", FRAZY, "", rpt.BEZ_ZMIAN),
    ("pracuj_powtarzajace_frazy", "bez Pracuj.pl", "Wyłączam Pracuj.pl ze względu na powtarzające się frazy.", FRAZY, "",
     rpt.BEZ_ZMIAN),
    ("pracuj_pomijam_z_frazami_inna_tresc", "bez Pracuj.pl", "Pomijam Pracuj.pl razem z jego frazami.", BEZ_PAYROLL, "",
     "Zagraniczne portale z pracą zdalną: usuwam „payroll”."),
    ("linkedin_razem_z_grupami_zmienia", "bez LinkedIna", "Wyłączam LinkedIn razem z grupami.", BEZ_GRUPY_PLACE, "", GRUPA_PLACE),
    ("linkedin_razem_z_grupami_bez_zmiany", "bez LinkedIna", "Wyłączam LinkedIn razem z grupami.", FRAZY, "", rpt.BEZ_ZMIAN),
    ("zagraniczne_z_frazami_zmienia", "bez zagranicznych", "Wyłączam portale zagraniczne z frazami po angielsku.",
     BEZ_PAYROLL, "", "Zagraniczne portale z pracą zdalną: usuwam „payroll”."),
    ("zagraniczne_z_frazami_bez_zmiany", "bez zagranicznych", "Wyłączam portale zagraniczne z frazami po angielsku.",
     BEZ_ZAGRANICY, "", rpt.BEZ_ZMIAN),
    ("himalayas_cytat", "bez Himalayas", "Wyłączam Himalayas „na Twoją prośbę”.", FRAZY, "", rpt.BEZ_ZMIAN),
    ("pracuj_usuwam_fraze", "usuń księgowa z Pracuj.pl", "Usuwam frazę „księgowa” z Pracuj.pl.", BEZ_KSIEGOWA, "",
     "Pracuj.pl: usuwam „księgowa”."),
    ("pracuj_bez_frazy", "bez frazy księgowa", "Bez frazy „księgowa” w Pracuj.pl.", BEZ_KSIEGOWA, "",
     "Pracuj.pl: usuwam „księgowa”."),
    ("pracuj_ze_spojnikiem_i", "usuń kadry i płace", "Usuwam frazę „kadry i płace” z Pracuj.pl.", BEZ_KADRY_PLACE, "",
     "Pracuj.pl: usuwam „kadry i płace”."),
    ("linkedin_usuwam_grupe", "bez grupy płace", "Usuwam grupę płace z LinkedIna.", BEZ_GRUPY_PLACE, "", GRUPA_PLACE),
    ("zagraniczne_usuwam_fraze", "usuń payroll", "Usuwam frazę „payroll” z portali zagranicznych.", BEZ_PAYROLL, "",
     "Zagraniczne portale z pracą zdalną: usuwam „payroll”."),
    ("remoteok_slowo_tytulu", "usuń płace z RemoteOK", "Usuwam słowo „płac*” z RemoteOK.", BEZ_RDZEN_PLAC, "",
     "Słowa tytułu na portalach bez wyszukiwarki: usuwam „płac…”."),
    ("pracuj_dodaje_fraze", "dodaj kontroling", "Dodaję kontroling do fraz.", Z_KONTROLING, "", "Pracuj.pl: dodaję „kontroling”."),
    ("linkedin_dodaje_i_usuwa", "zamiast Accountant Controller", "Zamieniam Accountanta na Controllera.", CONTROLLER, "",
     "LinkedIn: dodaję „Controller”, usuwam „Accountant”."),
    ("pracuj_faktycznie_wylaczony", "bez Pracuj.pl", "Pomijam ten portal na Twoją prośbę.", BEZ_PRACUJ, "", "Wyłączam Pracuj.pl."),
    ("fraza_i_inny_portal", "usuń księgowa i bez Himalayas", "Usuwam frazę „księgowa” z Pracuj.pl i wyłączam Himalayas.",
     BEZ_HIMALAYAS_I_KSIEGOWA, "", "Wyłączam Himalayas. Pracuj.pl: usuwam „księgowa”."),
    ("zagraniczne_faktycznie_wylaczone", "bez zagranicznych", "Rezygnuję z ofert spoza kraju.", BEZ_ZAGRANICY, "nie", None),
    ("linkedin_pole_wylacz_nieustawione", "bez LinkedIna", "Wykluczam LinkedIn.", BEZ_LINKEDIN, "", rpt.NIE_WYLACZE.format("LinkedIn")),
    ("pracuj_pole_zagranica_nieustawione", "dodaj zagraniczne", "Dodaję portale zagraniczne.",
     {**FRAZY, "zagraniczne": [], "pomijam": [*FRAZY["pomijam"], *({"portal": n, "powod": "tak chcesz"} for n in rz.zagraniczne()
                                                                   if n not in ("justjoin", "n8n_zlecenia"))]},
     "tak", rpt.NIE_TEKSTEM),
]
ODESLANIA = {rpt.NIE_TEKSTEM, rpt.NIE_WYLACZE_ZAGR, *(f.format(n) for f in (rpt.NIE_WLACZE, rpt.NIE_WYLACZE)
                                                       for n in uks.NAZWY_PORTALI.values())}
LISTY = {"LinkedIn": "linkedin", "Pracuj.pl": "pracuj", "Zagraniczne portale z pracą zdalną": "zagraniczne",
         "Słowa tytułu na portalach bez wyszukiwarki": "rdzen"}
PO_NAZWIE = {v: k for k, v in uks.NAZWY_PORTALI.items()}
RX_ZDANIE = re.compile(r"(?<=\.) (?=[A-ZĄĆĘŁŃÓŚŹŻ])")


def _wszystkie_zagraniczne() -> str:
    """Oczekiwana wiadomość po faktycznym zdjęciu portali zagranicznych przy zgodzie „tak” (tylko włączone wcześniej)."""
    nazwy = [uks.NAZWY_PORTALI[n] for n in uks.NAZWY_PORTALI if n in rz.zagraniczne() and n not in ("justjoin", "n8n_zlecenia")]
    return f"Wyłączam {rpt._i(nazwy)}. Szukam tylko polskich ofert."


def _lista(p: dict, klucz: str) -> list:
    if klucz == "linkedin":
        return [s for g in p.get("linkedin") or [] for s in g.get("stanowiska") or []]
    return list(p.get(klucz) or [])


def _portale_ze_zdania(tekst: str) -> list[str]:
    nazwy = re.split(r", | i (?=[A-Z])", tekst)
    assert all(n in PO_NAZWIE for n in nazwy), tekst  # samo wyliczenie nazw portali, bez dopisków
    return [PO_NAZWIE[n] for n in nazwy]


class Pomoc(Sprawdzenia):
    def napisz(self, w: dict, tekst: str, *, sporem: bool) -> str:
        """Prośba od razu albo jako spór z CV rozstrzygnięty „Dodaj mimo to”; zwraca wiadomość bez wstępu i podsumowania."""
        if sporem:
            self.spor({**w, "sprzecznosc": "To kłóci się z wcześniejszą odpowiedzią. Dodać mimo to?"}, tekst)
            self.assertEqual(self.post(odp="sprzecznosc=tak").kod, 303)
        else:
            self.model.odpowiedzi["zmiana"] = w
            self.assertEqual(self.post(akcja="napisz", tekst=tekst).kod, 303)
        return self.ostatnia()["tekst"]


@pytest.fixture
def t():
    p = Pomoc()
    p.setUp()
    try:
        yield p
    finally:
        p.doCleanups()


def _sprawdz_zdanie(zdanie: str, przed: dict, po: dict, podsumowanie: str) -> None:
    """(c) zdanie opisuje zmianę, która zaszła, i (b) zgadza się z podsumowaniem po zmianie."""
    wl_przed, wl_po = rz.wlaczone(przed), rz.wlaczone(po)
    if m := re.fullmatch(r"(Włączam|Wyłączam) (.+)\.", zdanie):
        tak = m.group(1) == "Włączam"
        for n in _portale_ze_zdania(m.group(2)):
            assert (wl_przed[n], wl_po[n]) == (not tak, tak), (zdanie, n)
            if not tak and n in ("linkedin", "pracuj"):
                assert f"- {uks.NAZWY_PORTALI[n]}:" not in podsumowanie
        return
    if m := re.fullmatch(r"(.+?): (dodaję .+?)?(?:, )?(usuwam .+)?\.", zdanie):
        klucz = LISTY[m.group(1)]
        stara, nowa = _lista(przed["propozycja"], klucz), _lista(po["propozycja"], klucz)
        dodane = re.findall(r"„([^”]*)”", m.group(2) or "")
        usuniete = re.findall(r"„([^”]*)”", m.group(3) or "")
        assert dodane == [ro.tekstem(x) for x in nowa if x not in stara], zdanie  # wzorce zwykłymi słowami
        assert usuniete == [ro.tekstem(x) for x in stara if x not in nowa], zdanie
        if klucz != "rdzen":  # słów tytułu podsumowanie nie wypisuje
            linia = next(x for x in podsumowanie.splitlines() if x.startswith(f"- {m.group(1)}:"))
            pozycje = linia.removeprefix(f"- {m.group(1)}: ").removesuffix(".").split(", ")
            assert set(dodane) <= set(pozycje) and not set(usuniete) & set(pozycje), linia
        return
    if zdanie == "Szukam tylko polskich ofert.":
        assert (przed["odpowiedzi"].get("zagranica"), po["odpowiedzi"].get("zagranica")) == ("tak", "nie")
        assert "Pomijam portale zagraniczne" in podsumowanie
        return
    if zdanie == "Szukam też ofert zagranicznych z pracą zdalną z Polski.":
        assert (przed["odpowiedzi"].get("zagranica") or "nie", po["odpowiedzi"].get("zagranica")) == ("nie", "tak")
        return
    if zdanie == rpt.BEZ_ZMIAN or zdanie in ODESLANIA:
        assert (po["propozycja"], po["odpowiedzi"], wl_po) == (przed["propozycja"], przed["odpowiedzi"], wl_przed), zdanie
        return
    raise AssertionError(f"zdanie spoza różnicy stanu: {zdanie}")


@pytest.mark.parametrize("sporem", [False, True], ids=["od_razu", "po_sporze"])
@pytest.mark.parametrize("nazwa,prosba,zdanie_modelu,nowa,zagranica,oczekiwana", PRZYPADKI, ids=[p[0] for p in PRZYPADKI])
def test_wiadomosc_tylko_z_roznicy_stanu(t, nazwa, prosba, zdanie_modelu, nowa, zagranica, oczekiwana, sporem):
    t.kroki(zagranica="tak")
    t.zapisz()
    przed = rs.wczytaj(t.kon)
    oczekiwana = oczekiwana or _wszystkie_zagraniczne()

    tekst = t.napisz(zmiana(nowa, zdanie_modelu, zagranica), prosba, sporem=sporem)

    po = rs.wczytaj(t.kon)
    odeslanie = oczekiwana in ODESLANIA
    if sporem and not odeslanie:
        assert tekst.startswith("Dodane i zapisane. "), tekst
        wiadomosc = tekst.removeprefix("Dodane i zapisane. ").removesuffix(" " + rk.ZAPISANE)
        assert po["zapisano"] is True and t.otwarte() == []
    else:
        wiadomosc = tekst.split("\n\n", 1)[0]
        assert t.ostatnia()["pytanie"]["slot"] == "podsumowanie"
    # (a) nic ze zdania modelu
    assert zdanie_modelu not in tekst
    for czlon in re.split(r"[.,;:]\s*| i ", zdanie_modelu):
        if len(czlon.split()) >= 3:
            assert czlon not in tekst, czlon
    # (b) dokładnie zdania z różnicy stanu
    assert wiadomosc == oczekiwana
    # (c) każde zdanie opisuje zmianę, która zaszła, zgodnie z podsumowaniem
    podsumowanie = rz.podsumowanie(t.kon, po)
    for zdanie in RX_ZDANIE.split(wiadomosc):
        _sprawdz_zdanie(zdanie, przed, po, podsumowanie)


def test_kontrprzyklad_zdanie_falszywe_odrzucone():
    """Sprawdzenie (c) odrzuca zdanie o zmianie, której nie ma, i przepuszcza to samo zdanie przy faktycznej zmianie."""
    przed = {"propozycja": FRAZY, "odpowiedzi": {"zagranica": "tak"}}
    po = {"propozycja": BEZ_KSIEGOWA, "odpowiedzi": {"zagranica": "tak"}}
    pod = "- Pracuj.pl: specjalista ds. księgowości, kadry i płace."
    _sprawdz_zdanie("Pracuj.pl: usuwam „księgowa”.", przed, po, pod)
    for zle in ("Pracuj.pl: usuwam „kadry i płace”.", "Wyłączam Pracuj.pl.", "Szukam tylko polskich ofert.", rpt.BEZ_ZMIAN,
                "Wyłączam Pracuj.pl razem z jego frazami."):
        with pytest.raises(AssertionError):
            _sprawdz_zdanie(zle, przed, po, pod)


def test_bez_zmian_kontra_zmiana_niewidoczna_w_podsumowaniu():
    """Zmiana bez zdania w podsumowaniu (np. nazwa grupy) to „Zmieniam propozycję.”, brak różnicy to „bez zmian”."""
    wl = {n: True for n in uks.NAZWY_PORTALI}
    r = {"propozycja": FRAZY, "odpowiedzi": {"zagranica": "tak"}}
    assert rpt.opis_zmiany((FRAZY, rz.wlaczone(r), "tak"), r) == rpt.BEZ_ZMIAN
    inna = {**FRAZY, "linkedin": [{**FRAZY["linkedin"][0], "grupa": "Finanse"}, FRAZY["linkedin"][1]]}
    r2 = {"propozycja": inna, "odpowiedzi": {"zagranica": "tak"}}
    assert rpt.opis_zmiany((FRAZY, rz.wlaczone(r), "tak"), r2) == rpt.ZMIENIAM
    assert rpt.portale(wl, {**wl, "pracuj": False}) == ["Wyłączam Pracuj.pl."]
    assert rpt.zgoda(None, "nie") == [] and rpt.zgoda("tak", "nie") == ["Szukam tylko polskich ofert."]
