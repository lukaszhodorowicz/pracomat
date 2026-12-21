"""Spójność rozmowy „Czego szukasz” z ekranem, zapisem i czujką (poprawki po przeglądzie d4938b3).

Zmyślona księgowa i atrapa modelu z `test_kreator_rozmowa`; wywołania funkcji w procesie testu, bez serwera HTTP.

1. Odpowiedź dotyczy konkretnego pytania: przycisk i tekst z ekranu sprzed zmiany rozmowy (inne okno, stary spór)
   są odrzucane i nie zamykają nowego sporu; ta sama odpowiedź z bieżącego ekranu przechodzi.
2. Pisana odpowiedź, która uzupełnia ostatnie brakujące ustawienie, prowadzi do podsumowania (także w wątku).
3. „Zmień portale” uzgadnia frazy, podsumowanie, zgodę na zagranicę i kraje z ostatecznym wyborem: czujka wczytuje
   zapisane ustawienia, a włączony portal bez fraz zatrzymuje zapis.
4. Zaliczenie kroku dotyczy bieżącej zapisanej propozycji: zmiana tekstem albo przyciskami po zapisie je cofa.
5. Podsumowanie zapowiada wszystko, co zapis usunie (preferencje, grupy, frazy, filtry), i nic, czego zapis nie rusza.
6. Preferencje podane w CV wprost (cele, poziom, tryb, miasto, dojazd, stawka z walutą i rozliczeniem, umowa, zagranica)
   są odpowiedziami: asystent pyta tylko o brakujące.
"""

import threading
import tomllib

from test_kreator_rozmowa import FRAZY, OTWARCIE, Podstawa

from automat import rozstrzygniecia as roz
from automat import start_rozmowa as sr
from automat import start_rozmowa_koniec as rk
from automat import start_rozmowa_model as rm
from automat import start_rozmowa_podsumowanie as rpo
from automat import start_rozmowa_stan as rs
from automat import start_rozmowa_zapis as rz
from automat import start_stan as ss
from automat import strona_start
from automat import ustawienia_klucze_szukanie as uks
from czujka import konfiguracja as ck

BEZ_ZAGRANICY = {**FRAZY, "zagraniczne": []}
BEZ_PRACUJ = {**FRAZY, "pracuj": [], "pomijam": [*FRAZY["pomijam"], {"portal": "pracuj", "powod": "prosisz bez Pracuj.pl"}]}


def spor(fraza: str) -> dict:
    return {"propozycja": {**FRAZY, "pracuj": [*FRAZY["pracuj"], fraza]}, "zdanie": f"Dodaję {fraza}.",
            "sprzecznosc": f"W Twoim CV nie ma tematu „{fraza}”. Dodać mimo to?", "dopytaj": ""}


class Wspolne(Podstawa):
    def nr(self) -> str:
        return str(rs.wersja(rs.wczytaj(self.kon)))

    def czujka(self) -> str:
        return (self.config / "czujka.toml").read_text(encoding="utf-8")

    def otwarte(self) -> list:
        return roz.otwarte(rs.wczytaj(self.kon).get("rozstrzygniecia") or [], krok=rk.KROK_ROZ)

    def kroki(self, *, tryb=("zdalna",), zagranica="tak", stop=""):
        strona_start.strona(self.w, 2)
        kroki = [("obszary", dict(odp="gotowe", wyb__obszary=["Księgowość"])), ("cv_0", dict(odp="cv_0=tak")),
                 ("poziom", dict(odp="gotowe", wyb__poziom=["specjalista"])), ("tryb", dict(odp="gotowe", wyb__tryb=list(tryb)))]
        if set(tryb) - {"zdalna"}:
            kroki += [("miasto", dict(odp="miasto=Poznań")), ("dojazd", dict(odp="dojazd=20"))]
        kroki += [("stawka", dict(odp="stawka=0")), ("umowa", dict(odp="umowa="))]
        if "zdalna" in tryb:
            kroki.append(("zagranica", dict(odp=f"zagranica={zagranica}")))
        for slot, pola in kroki:
            if slot == stop:
                return
            self.assertEqual(self.post(**pola).kod, 303, slot)

    def zapisz(self, kod=303):
        odp = self.post(odp="podsumowanie=zapisz")
        self.assertEqual(odp.kod, kod, self.ostatnia()["tekst"])

    def portale(self, wlaczone):
        self.assertEqual(self.post(odp="podsumowanie=portale").kod, 303)
        self.assertEqual(self.post(odp="gotowe", wyb__portale=list(wlaczone)).kod, 303)


class TestOdpowiedzNaBiezacePytanie(Wspolne):
    """Reguła: odpowiedź z ekranu sprzed zmiany rozmowy niczego nie zmienia; bieżąca przechodzi."""

    def do_drugiego_sporu(self):
        self.rozmowa_do_podsumowania()
        self.model.odpowiedzi["zmiana"] = spor("kontroling")
        self.assertEqual(self.post(akcja="napisz", tekst="Dodaj jeszcze kontroling.").kod, 303)
        karta_a = self.nr()  # karta A zostaje przy pytaniu o kontroling
        self.model.odpowiedzi["zmiana"] = spor("audyt")
        self.assertEqual(self.post(akcja="napisz", tekst="Dodaj jeszcze audyt.").kod, 303)  # karta B: nowy spór
        self.assertEqual(len(self.otwarte()), 1)
        self.assertIn("audyt", self.otwarte()[0]["sporna_rzecz"])
        return karta_a

    def test_odpowiedz_ze_starego_ekranu_odrzucona(self):
        przypadki = (
            ("dodaj_mimo_to_przyciskiem", dict(odp="sprzecznosc=tak")),
            ("nie_dodawaj_przyciskiem", dict(odp="sprzecznosc=nie")),
            ("tak_tekstem", dict(akcja="napisz", tekst="tak")),
            ("nie_tekstem", dict(akcja="napisz", tekst="nie")),
            ("nowa_prosba_tekstem", dict(akcja="napisz", tekst="bez Pracuj.pl")),
            ("zapisz_ze_starego_podsumowania", dict(odp="podsumowanie=zapisz")),
        )
        for nazwa, pola in przypadki:
            for nr in ("karta_a", "brak"):
                with self.subTest(nazwa, nr=nr):
                    self.setUp()
                    karta_a = self.do_drugiego_sporu()
                    czujka, r_przed = self.czujka(), rs.wczytaj(self.kon)
                    odp = self.post(**pola, nr=[karta_a] if nr == "karta_a" else [""])
                    self.assertEqual(odp.kod, 409)
                    self.assertIn(sr.NIEAKTUALNE, odp.tresc)
                    r = rs.wczytaj(self.kon)
                    self.assertEqual(r["wiadomosci"], r_przed["wiadomosci"])
                    self.assertEqual(r["oczekuje"], r_przed["oczekuje"])  # sporna zmiana dalej czeka na decyzję
                    self.assertEqual(self.czujka(), czujka)
                    self.assertEqual(len(self.otwarte()), 1)
                    self.assertIn("audyt", self.otwarte()[0]["sporna_rzecz"])
                    self.assertEqual(self.post().kod, 409)  # „Dalej” dalej czeka

    def test_kontrprzyklad_ta_sama_odpowiedz_z_biezacego_ekranu(self):
        for nazwa, pola, dodano in (("dodaj", dict(odp="sprzecznosc=tak"), True), ("nie_dodawaj", dict(odp="sprzecznosc=nie"), False),
                                    ("tak_tekstem", dict(akcja="napisz", tekst="tak"), True)):
            with self.subTest(nazwa):
                self.setUp()
                self.do_drugiego_sporu()
                self.assertEqual(self.post(**pola, nr=[self.nr()]).kod, 303)
                self.assertEqual(self.otwarte(), [])
                if dodano:
                    frazy = tomllib.loads(self.czujka())["portale"]["pracuj"]["frazy"]
                    self.assertIn("audyt", frazy)
                    self.assertNotIn("kontroling", frazy)  # stary spór zastąpiony, nie dodany

    def test_formularz_niesie_wersje_rozmowy(self):
        self.rozmowa_do_podsumowania()
        html = strona_start.strona(self.w, 2)
        self.assertIn(f'<input type="hidden" name="nr" value="{self.nr()}">', html)


class TestPisanaOdpowiedzKonczyPytania(Wspolne):
    """Reguła: pisana odpowiedź, która uzupełnia ostatnie ustawienie, prowadzi do podsumowania z przyciskami."""

    PRZYPADKI = (
        ("zagranica", dict(), "zagranica", "tak, zagraniczne też", {"zagranica": "tak"}),
        ("umowa_bez_zdalnej", dict(tryb=("hybrydowa",)), "umowa", "tylko B2B i zlecenie", {"umowa": ["B2B", "UZ"]}),
        ("kilka_naraz", dict(), "stawka", "9000 zł brutto, tylko UoP, zagraniczne też",
         {"stawka": 9000, "waluta": "PLN", "rozliczenie": "brutto", "umowa": ["UoP"], "zagranica": "tak"}),
    )

    def sprawdz(self, nazwa, kroki, stop, tekst, ustawienia, *, watek=False):
        self.kroki(**kroki, stop=stop)
        self.assertEqual(self.ostatnia()["pytanie"]["slot"], stop)
        self.model.odpowiedzi["odpowiedz"] = {"ustawienia": ustawienia, "zdanie": "Ustawiam.", "dopytaj": ""}
        if watek:
            rm.W_TLE = True
            self.addCleanup(setattr, rm, "W_TLE", False)
        self.assertEqual(self.post(akcja="napisz", tekst=tekst).kod, 303)
        if watek:  # czekam na sygnał końca wątków (zrozum, potem frazy), limit tylko na zakleszczenie
            while watki := [t for t in threading.enumerate() if t.name == "kreator-rozmowa"]:
                for t in watki:
                    t.join(10)
                    self.assertFalse(t.is_alive(), "wątek modelu się zakleszczył")
        r = rs.wczytaj(self.kon)
        self.assertEqual((r["pisze"], r["blad"]), ("", ""))
        self.assertEqual(self.ostatnia()["pytanie"]["slot"], "podsumowanie", nazwa)
        self.assertEqual([n for n, _ in self.model.zapytania][-2:], ["odpowiedz", "frazy"])
        self.zapisz()
        self.assertTrue(rs.wczytaj(self.kon)["zapisano"])
        self.assertEqual(self.post().kod, 303)

    def test_ostatnia_odpowiedz_pisana(self):
        for przypadek in self.PRZYPADKI:
            for watek in (False, True):
                with self.subTest(przypadek[0], watek=watek):
                    self.setUp()
                    self.sprawdz(*przypadek, watek=watek)


class TestZmienPortale(Wspolne):
    """Reguła: ostateczny wybór portali ma frazy, podsumowanie, zgodę na zagranicę i kraje zgodne z sobą i z czujką."""

    def sprawdz_zapis(self, wlaczone):
        c = tomllib.loads(self.czujka())
        for n in uks.NAZWY_PORTALI:
            self.assertEqual(c["portale"][n]["wlaczony"], n in wlaczone, n)
        self.assertTrue(ck.wczytaj(str(self.config / "czujka.toml")))  # bez „brak fraz”
        self.assertIn(2, ss.zrobione(self.kon))

    def test_wlaczony_portal_dostaje_frazy(self):
        wszystkie = list(uks.NAZWY_PORTALI)
        przypadki = (
            ("polskie_potem_himalayas", dict(zagranica="nie"), BEZ_ZAGRANICY, "", ["linkedin", "pracuj", "himalayas"]),
            ("bez_pracuj_potem_pracuj", dict(), FRAZY, "bez Pracuj.pl", [n for n in wszystkie if n not in ("justjoin", "n8n_zlecenia")]),
            ("hybryda_potem_jobicy_i_eu", dict(tryb=("hybrydowa",)), BEZ_ZAGRANICY, "", ["linkedin", "pracuj", "jobicy", "euremotejobs"]),
            ("reczne_justjoin", dict(), FRAZY, "", [n for n in wszystkie if n != "n8n_zlecenia"]),
        )
        for nazwa, kroki, frazy, prosba, wlaczone in przypadki:
            with self.subTest(nazwa):
                self.setUp()
                self.model.odpowiedzi["frazy"] = frazy
                self.kroki(**kroki)
                if prosba:
                    self.model.odpowiedzi["zmiana"] = {"propozycja": BEZ_PRACUJ, "zdanie": "Pomijam Pracuj.pl.", "sprzecznosc": "", "dopytaj": ""}
                    self.post(akcja="napisz", tekst=prosba)
                self.model.odpowiedzi["frazy"] = FRAZY  # przy wyborze portali asystent układa brakujące frazy
                ile_fraz = [n for n, _ in self.model.zapytania].count("frazy")
                self.portale(wlaczone)
                pod = self.ostatnia()["tekst"]
                brakowalo = frazy is BEZ_ZAGRANICY or prosba
                self.assertEqual([n for n, _ in self.model.zapytania].count("frazy"), ile_fraz + bool(brakowalo))
                if brakowalo:
                    self.assertIn("<portale>", self.model.zapytania[-1][1])
                for n in wlaczone:
                    self.assertNotIn(f"Pomijam {uks.NAZWY_PORTALI[n]}", pod)
                    self.assertNotIn(f"Pomijam też {uks.NAZWY_PORTALI[n]}", pod)
                self.assertNotIn("Pomijam portale zagraniczne", pod)
                self.assertNotIn("Brak fraz", pod)
                zagr = bool(set(rz.zagraniczne()) & set(wlaczone))
                self.assertEqual(rs.wczytaj(self.kon)["odpowiedzi"].get("zagranica"), "tak" if zagr else "nie")
                self.zapisz()
                self.sprawdz_zapis(wlaczone)
                kraje = tomllib.loads(self.czujka())["filtry"]["kraje_ok"]
                self.assertEqual(kraje, list(rz.KRAJE_ZAGRANICA if zagr else rz.KRAJE_POLSKA))

    def test_wylaczenie_zagranicy_przyciskami_uzgadnia_kraje(self):
        self.kroki(zagranica="tak")
        self.portale(["linkedin", "pracuj"])
        self.assertEqual(rs.wczytaj(self.kon)["odpowiedzi"]["zagranica"], "nie")
        self.zapisz()
        self.assertEqual(tomllib.loads(self.czujka())["filtry"]["kraje_ok"], list(rz.KRAJE_POLSKA))
        self.sprawdz_zapis(["linkedin", "pracuj"])

    def test_kontrprzyklad_bez_fraz_zapis_wstrzymany(self):
        self.model.odpowiedzi["frazy"] = BEZ_ZAGRANICY
        self.kroki(zagranica="nie")
        czujka = self.czujka()
        self.portale(["linkedin", "pracuj", "himalayas"])  # asystent znów nie dał fraz zagranicznych
        self.assertIn("Brak fraz dla: Himalayas", self.ostatnia()["tekst"])
        self.zapisz()
        self.assertIn("nie mają fraz (Himalayas)", self.ostatnia()["tekst"])
        self.assertFalse(rs.wczytaj(self.kon)["zapisano"])
        self.assertEqual(self.czujka(), czujka)
        self.assertEqual(self.post().kod, 409)


class TestZaliczenieBiezacejPropozycji(Wspolne):
    """Reguła: po zapisie każda zmiana propozycji cofa zaliczenie kroku do nowego „Zapisz”."""

    def test_zmiana_po_zapisie_cofa_zaliczenie(self):
        bez_pracuj = {"propozycja": BEZ_PRACUJ, "zdanie": "Pomijam Pracuj.pl.", "sprzecznosc": "", "dopytaj": ""}
        bez_zmian = {"propozycja": FRAZY, "zdanie": "Zostawiam.", "sprzecznosc": "", "dopytaj": ""}
        bez_pracuj_przyciskami = [n for n in uks.NAZWY_PORTALI if n not in ("pracuj", "justjoin", "n8n_zlecenia")]

        def przyciskami(wlaczone):
            self.post(akcja="napisz", tekst="pokaż jeszcze raz")  # nowe podsumowanie z przyciskami, propozycja ta sama
            self.assertTrue(rs.wczytaj(self.kon)["zapisano"])
            self.portale(wlaczone() if callable(wlaczone) else wlaczone)

        przypadki = (
            ("prosba_tekstem", bez_pracuj, lambda: self.post(akcja="napisz", tekst="bez Pracuj.pl"), True),
            ("zmien_portale", bez_zmian, lambda: przyciskami(bez_pracuj_przyciskami), True),
            ("ta_sama_propozycja", bez_zmian, lambda: self.post(akcja="napisz", tekst="zostaw jak jest"), False),
            ("te_same_portale", bez_zmian,
             lambda: przyciskami(lambda: [n for n, tak in rz.wlaczone(rs.wczytaj(self.kon)).items() if tak]), False),
        )
        for nazwa, odp_modelu, zmiana, cofa in przypadki:
            with self.subTest(nazwa):
                self.setUp()
                self.model.odpowiedzi["zmiana"] = odp_modelu
                self.kroki()
                self.zapisz()
                self.assertIn(2, ss.zrobione(self.kon))
                zmiana()
                self.assertEqual(rs.wczytaj(self.kon)["zapisano"], not cofa)
                self.assertEqual(2 in ss.zrobione(self.kon), not cofa)
                self.assertEqual(self.post().kod, 409 if cofa else 303)
                if cofa:
                    for n in (1, 3, 5, 4, 6):
                        ss.oznacz(self.kon, n)
                    self.assertEqual(strona_start.obsluz_post(self.w, ["7", "mini"], {"znacznik": [self.w.zn]}).kod, 409)
                    self.zapisz()
                    self.assertFalse(tomllib.loads(self.czujka())["portale"]["pracuj"]["wlaczony"])
                    self.assertEqual(self.post().kod, 303)


class TestPodsumowanieUsuwanych(Wspolne):
    """Reguła: każda wartość, którą zapis usuwa z plików, stoi w podsumowaniu; tego, co zostaje, podsumowanie nie zapowiada."""

    STARE_K = ('\n[preferencje]\nstanowiska = ["Starsza referentka"]\ntryb_pracy = ["stacjonarna"]\n'
               'miasto_pracy = "Gniezno"\nprog_stawki = 8700\nforma_umowy = ["UZ"]\n')

    def przygotuj(self):
        with open(self.config / "kandydat.toml", "a", encoding="utf-8") as f:
            f.write(self.STARE_K)
        from automat import start_zapis as sz
        from automat import ustawienia_zapis as uz

        _, czasy, pliki = sz.wczytaj(self.kon, "C")
        uz.zapisz_wiele(pliki, {"C": {("filtry", "poziomy_ok"): ["intern"], ("filtry", "kraje_ok"): ["*kraina przykładowa*"],
                                      ("portale", "pracuj", "frazy"): ["stara fraza"],
                                      ("portale", "linkedin", "grupy", "stara"): ["Stara Nazwa"],
                                      ("portale", "linkedin", "kolejnosc"): ["stara"]}}, czasy)

    def test_kazda_usuwana_wartosc_w_podsumowaniu(self):
        for nazwa, frazy in (("z_pracuj", FRAZY), ("pusta_propozycja_pracuj", BEZ_PRACUJ)):
            with self.subTest(nazwa):
                self.setUp()
                self.przygotuj()
                self.model.odpowiedzi["frazy"] = frazy
                self.kroki(tryb=("hybrydowa", "zdalna"))
                r = rs.wczytaj(self.kon)
                pod = self.ostatnia()["tekst"]
                for slowo in ("Starsza referentka", "Gniezno", "8700", "intern", "kraina przykładowa", "Stara Nazwa", "Umowa zlecenie"):
                    self.assertIn(slowo, pod, slowo)
                self.assertEqual("stara fraza" in pod, frazy is FRAZY)  # pusta propozycja zostawia stare frazy
                zm, _, _, _ = rz.zmiany(self.kon, r)
                self.assertEqual(("portale", "pracuj", "frazy") in zm["C"], frazy is FRAZY)
                self.zapisz()
                k = tomllib.loads((self.config / "kandydat.toml").read_text(encoding="utf-8"))["preferencje"]
                self.assertEqual((k.get("stanowiska", []), k["miasto_pracy"]), ([], "Poznań"))

    def test_bez_starych_ustawien_nic_nie_znika(self):
        self.kroki()
        zdania, _ = rpo.usuwane(self.kon, rs.wczytaj(self.kon))
        self.assertFalse([z for z in zdania if "Gniezno" in z or "8700" in z])


class TestZnanePreferencjeZCv(Wspolne):
    """Reguła: preferencja podana w CV wprost jest odpowiedzią; asystent pyta tylko o brakujące."""

    def pytane(self) -> list[str]:
        return [m["pytanie"]["slot"] for m in rs.wczytaj(self.kon)["wiadomosci"] if m.get("pytanie")]

    def test_pyta_tylko_o_brakujace(self):
        wszystko = {"obszary": ["Księgowość"], "poziom": ["starszy"], "tryb": ["hybrydowa"], "miasto": "Gniezno",
                    "miasto_dopelniacz": "Gniezna", "dojazd": 30, "stawka": 9000, "waluta": "PLN", "rozliczenie": "brutto",
                    "umowa": ["UoP"], "zagranica": "nie"}
        przypadki = (
            ("wszystko", wszystko, ["cv_0"], "podsumowanie"),
            ("stawka_i_waluta", {"stawka": 9000, "waluta": "EUR"}, [], "obszary"),
            ("bledne_wartosci_pomijane", {"tryb": ["kosmiczna"], "stawka": -5, "zagranica": "może"}, [], "obszary"),
        )
        for nazwa, znane, odpowiedzi_cv, pierwsze in przypadki:
            with self.subTest(nazwa):
                self.setUp()
                self.model.odpowiedzi["otwarcie"] = {**OTWARCIE, "znane": znane}
                strona_start.strona(self.w, 2)
                r = rs.wczytaj(self.kon)
                for slot, w in znane.items():
                    if nazwa == "bledne_wartosci_pomijane":
                        self.assertNotIn(slot, r["odpowiedzi"])
                    else:
                        self.assertEqual(r["odpowiedzi"][slot], w, slot)
                self.assertEqual(self.ostatnia()["pytanie"]["slot"], "cv_0" if odpowiedzi_cv else pierwsze)
                for slot in odpowiedzi_cv:
                    self.post(odp=f"{slot}=tak")
                self.assertEqual(self.ostatnia()["pytanie"]["slot"], pierwsze)
                if nazwa == "wszystko":
                    self.assertEqual(self.pytane(), ["cv_0", "podsumowanie"])
                    self.zapisz()
                    k = tomllib.loads((self.config / "kandydat.toml").read_text(encoding="utf-8"))["preferencje"]
                    self.assertEqual((k["miasto_pracy"], k["maks_dojazd_km"], k["prog_stawki"], k["rozliczenie_stawki"]),
                                     ("Gniezno", 30, 9000, "brutto"))
                if nazwa == "stawka_i_waluta":
                    with rs.zmien(self.kon) as r:
                        r["odpowiedzi"].update(obszary=["Księgowość"], cv_0="tak", poziom=["specjalista"], tryb=["zdalna"])
                        r["wiadomosci"][-1]["wybrane"] = []
                        sr._dalej(r)
                    self.assertEqual([w["pole"] for w in self.ostatnia()["pytanie"]["wiersze"]], ["rozliczenie"])

    def test_instrukcja_otwarcia_zna_wszystkie_preferencje(self):
        from pathlib import Path

        tekst = (Path(rm.__file__).parent / "prompty" / "kreator-otwarcie.md").read_text(encoding="utf-8")
        for klucz in ("obszary", "poziom", "tryb", "miasto", "miasto_dopelniacz", "dojazd", "stawka", "waluta", "rozliczenie",
                      "umowa", "zagranica"):
            self.assertIn(f"`{klucz}`", tekst.split("`znane`", 1)[1], klucz)
        self.assertIn("historii zatrudnienia", tekst)
