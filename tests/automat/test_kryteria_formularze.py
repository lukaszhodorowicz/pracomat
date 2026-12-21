"""Przejście od kontrolek kryteriów w obu formularzach do plików konta."""

from collections import defaultdict

import pomoc_ustawienia as pu

from automat import konfiguracja, start_zapis, ustawienia_schemat as us
from automat.ustawienia_typy import do_pola, parsuj
from test_strona_ustawienia import Podstawa


def alternatywy(k, obecna):
    if k.nazwa == "agregatory.kolejnosc_zrodel":
        return ("jobicy\nhimalayas", "himalayas\njobicy")
    if k.typ == "lista":
        if k.liczby:
            return ("3", "4")
        return ("Próba kryterium\nDruga wartość", "Nowe kryterium")
    if k.typ == "podzbior":
        return ([str(o[0]) for o in k.opcje[:1]], [""])
    if k.typ == "wybor":
        return tuple(str(o[0]) for o in k.opcje)
    if k.typ == "tak_nie":
        return ("0" if obecna else "1",)
    if k.typ == "para":
        return (["83", "71"], ["82", "70"])
    if k.typ == "godzina":
        return ("17:05", "17:15")
    if k.typ in ("liczba", "ulamek", "godziny"):
        minimum = k.min or 0
        if k.nazwa.endswith("okno_sufit_s"):
            return ("72", "73")
        if k.nazwa.endswith("okno_zasiew_s"):
            return ("1", "2")
        krok = 0.1 if k.typ == "ulamek" else 1
        return tuple(str(round(minimum + offset * krok, 4)) for offset in range(3))
    return ("Nowa polityka konta", "Treść kryterium próby")


def zmiana(k, obecna):
    for wartosc in alternatywy(k, obecna):
        pola = wartosc if isinstance(wartosc, list) else [wartosc]
        wynik = parsuj(k, pola, obecna)
        if wynik != obecna:
            return pola, wynik
    raise AssertionError((k.nazwa, do_pola(k, obecna)))


class TestKryteriaFormularze(Podstawa):
    serwer_http = False  # zapis i renderowanie formularzy wołane w procesie testu, bez portu HTTP
    def zestaw(self, klucze, pola):
        sciezki = us.sciezki_plikow(self.kon)
        dane = {p: us.wczytaj(sciezki[p])[0] for p in {k.plik for k in klucze}}
        oczekiwane = []
        for k in klucze:
            self.assertIn(k.nazwa, pola)
            pola[k.nazwa], wartosc = zmiana(k, us.obecna(k, dane[k.plik]))
            oczekiwane.append((k, wartosc))
        return oczekiwane

    def sprawdz(self, oczekiwane):
        sciezki = us.sciezki_plikow(self.kon)
        dane = {p: us.wczytaj(sciezki[p])[0] for p in {k.plik for k, _ in oczekiwane}}
        for k, wartosc in oczekiwane:
            self.assertEqual(us.pobierz(dane[k.plik], k.sciezka), wartosc, k.nazwa)

    def test_kreator_zapisuje_pola_kryteriow(self):
        kod, html, _ = self.get("start/4?kryteria=1")  # kryteria ładują się na żądanie, sam krok 4 jest lekki
        self.assertEqual(kod, 200)
        pola = pu.pola_formularza(html, "start/4")
        oczekiwane = self.zestaw(start_zapis.klucze(4), pola)
        kod, html, _ = self.post("start/4", pola)
        self.assertEqual(kod, 303, html[-250:])
        self.sprawdz(oczekiwane)
        self.assertEqual(konfiguracja.DOMYSLNE["kolejka"], {
            "odloz_po_wysylce_do_firmy": True,
            "limit_dzienny_masowego": 1,
        })

    def test_ustawienia_zapisuja_te_same_pola(self):
        zakladki = defaultdict(list)
        for k in start_zapis.klucze(4):
            zakladki[k.zakladka].append(k)
        for zakladka, klucze in zakladki.items():
            with self.subTest(zakladka=zakladka):
                pola = self.formularz(zakladka)
                oczekiwane = self.zestaw(klucze, pola)
                kod, html, _ = self.post(f"ustawienia/{zakladka}", pola)
                self.assertEqual(kod, 303, html[-250:])
                self.sprawdz(oczekiwane)

    def test_import_list_firm_zachowuje_zakres_i_oryginalny_wzorzec(self):
        import json

        from automat import firmy_konta, ustawienia_zapis as uz
        from czujka import konfiguracja as ck
        from czujka.tytuly import firmy_z_listy, firma_zablokowana

        lista = self.dir / "stare-firmy.json"
        lista.write_text(json.dumps({"firmy": [
            {"nazwa": "Wynik testu", "wzorzec": r"^Stara Firma(?: SA)?$", "powod": "Powód z listy"}
        ]}))
        uz.zapisz(self.plik("czujka.toml"), {("firmy_blokowane", "plik"): str(lista)}, litera="C")
        uz.zapisz(self.plik("odsiew.toml"), {("sciezki", "firmy_blokowane"): str(lista)}, litera="O")
        for zakladka, plik, litera in (("filtry", "czujka.toml", "C"), ("odsiew", "odsiew.toml", "O")):
            kod, tresc, _ = self.get(f"ustawienia/{zakladka}")
            self.assertEqual(kod, 200)
            self.assertIn("Przenieś starszą listę firm", tresc)
            znacznik = self.formularz(zakladka)["znacznik"]
            kod, _, _ = self.post(f"ustawienia/{zakladka}", {
                "znacznik": znacznik, "importuj_firmy": ["1"], f"mt.{litera}": [str(self.plik(plik).stat().st_mtime_ns)]
            })
            self.assertEqual(kod, 303)
            self.assertNotIn(f'<form method="post" action="ustawienia/{zakladka}" class="cv-card ust-card">',
                             self.get(f"ustawienia/{zakladka}")[1])
        lista.unlink()
        czujka = ck.wczytaj(str(self.plik("czujka.toml")))
        for nazwa in firmy_konta.ZRODLA_CZUJKI:
            firmy = firmy_z_listy(czujka.portale[nazwa]["filtry"]["firmy_blokowane"])
            self.assertEqual(firma_zablokowana("Stara Firma SA", firmy), "Wynik testu")
        firmy_jobicy = firmy_z_listy(czujka.portale["jobicy"]["filtry"]["firmy_blokowane"])
        self.assertIsNone(firma_zablokowana("Stara Firma SA", firmy_jobicy))
        dane = us.wczytaj(self.plik("odsiew.toml"))[0]
        self.assertEqual(dane["sciezki"]["firmy_blokowane"], "")
        rx, nazwa, powod = firmy_konta.kompiluj(dane["wzorce"]["firmy_blokowane"][-1])
        self.assertTrue(rx.search("Stara Firma SA"))
        self.assertEqual((nazwa, powod), ("Wynik testu", "Powód z listy"))
