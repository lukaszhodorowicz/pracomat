"""Schemat kluczy zakładek „Ocena i kolejka”, „Samodzielność” i „Harmonogram i powiadomienia” (pliki automatu, odsiewu i czujki)."""

from automat.kolejka_kryteria import BRAMKI_KANALU, DOMYSLNE as KRYTERIA_KOLEJKI, DOMYSLNE_BRAMKI
from automat.konfiguracja import BEZ_LIMITU_CV, DOMYSLNE, POTOK_DOMYSLNE
from automat.straznik_krokow import DOMYSLNY_PROG_MIN
from automat.ustawienia_typy import fabryka

ocena = fabryka("ocena")
sam = fabryka("samodzielnosc")
harm = fabryka("harmonogram")
KOL = "Które oferty trafiają do kolejki"
ODS = "Wstępne przeglądanie ofert"
POWIADOM = "Powiadomienia"

# fmt: off
KLUCZE = (
    ocena("okno_dni", "A", "liczba", KOL, "Biorę oferty nie starsze niż (dni)", min=1, max=30, domyslna=7),
    ocena("progi_kolejki", "A", "para", KOL, "Progi oceny wstępnej: górny i dolny", "Poniżej dolnego progu oferta nigdy nie trafia do kolejki.",
          min=0, max=100, malejaco=True, domyslna=[85, 75]),
    ocena("prog_masowy", "A", "liczba", KOL, "Firma, która ma w oknie więcej ofert niż", "Dla takiej firmy stosuję ustawienie limitu masowego nadawcy.",
          min=1, max=1000, domyslna=20),
    ocena("dni_aktualizacji_cv", "A", "liczba", KOL, "Po ilu dniach oznaczać wiek CV przy duplikacie", "Przy starszym CV etykieta duplikatu zawiera dopisek „ponad tyle dni temu”.", min=1, max=365, domyslna=30),
    ocena("kolejka.priorytety_triazu", "A", "lista", KOL, "Kolejność werdyktów w kolejce",
          domyslna=KRYTERIA_KOLEJKI["priorytety_triazu"]),
    ocena("kolejka.werdykty_bez_progu", "A", "lista", KOL, "Werdykty przyjmowane bez progu oceny",
          domyslna=KRYTERIA_KOLEJKI["werdykty_bez_progu"]),
    ocena("kolejka.sortowanie", "A", "wybor", KOL, "Sortowanie w pasmach oceny",
          domyslna=KRYTERIA_KOLEJKI["sortowanie"],
          opcje=(("publikacja", "Najnowsza publikacja"), ("pobranie", "Najnowsze pobranie"), ("ocena", "Najwyższa ocena"))),
    ocena("kolejka.bez_daty", "A", "wybor", KOL, "Oferty bez daty publikacji i pobrania",
          domyslna=KRYTERIA_KOLEJKI["bez_daty"], opcje=(("dopusc", "Dopuść"), ("pomin", "Pomiń"))),
    ocena("kolejka.odloz_po_wysylce_do_firmy", "A", "tak_nie", KOL, "Odłóż inne oferty firmy po dzisiejszym zgłoszeniu",
          domyslna=DOMYSLNE["kolejka"]["odloz_po_wysylce_do_firmy"]),
    ocena("kolejka.limit_dzienny_masowego", "A", "liczba", KOL, "Limit ofert masowego nadawcy na dzień",
          min=1, domyslna=DOMYSLNE["kolejka"]["limit_dzienny_masowego"]),
    *(ocena(f"kolejka.reguly_kanalu.{klucz}", "A", "podzbior", KOL, f"Pomiń w kolejce z powodu kanału: poziom {n}",
            "Weryfikacja systemu i zgoda obowiązują przed wysyłką.", domyslna=wartosc, opcje=BRAMKI_KANALU)
      for n, (klucz, wartosc) in enumerate(DOMYSLNE_BRAMKI.items(), 1)),
    ocena("potok.min_dlugosc_opisu", "A", "liczba", ODS, "Dociągaj opis Pracuj.pl poniżej tylu znaków",
          min=0, domyslna=POTOK_DOMYSLNE["min_dlugosc_opisu"]),
    ocena("potok.min_opis_potoku", "A", "liczba", ODS, "Najkrótszy opis dla potoku CV (znaki)",
          min=0, domyslna=POTOK_DOMYSLNE["min_opis_potoku"]),
    ocena("potok.auto_odrzut_zapis", "A", "tak_nie", ODS, "Zapisuj automatyczny odrzut",
          domyslna=POTOK_DOMYSLNE["auto_odrzut_zapis"]),
    ocena("potok.prog_oceny", "A", "liczba", KOL, "Najniższa ocena, przy której piszę CV (procent dopasowania do wymogów)",
          "Procent pochodzi z ocen wymogów ogłoszenia. Oferta z niższym procentem albo bez procentu zatrzymuje się i czeka na Twoją decyzję: „Pisz mimo to” albo „Odrzuć ofertę”. 0 wyłącza zatrzymywanie.",
          min=0, max=100, domyslna=40, opcje=tuple((n, f"{n}%") for n in (30, 40, 50, 60, 70))),
    ocena("przelom_dnia", "A", "godzina", KOL, "Od której godziny układam kolejkę na następny dzień", "Godzina i minuta, np. 18:00.", domyslna="18:00"),
    ocena("powody_odrzutu", "A", "lista", KOL, "Powody do listy „odrzuć” na stronie", "Wpisz powód i naciśnij Enter. Puste = lista standardowa.", opcjonalny=True, domyslna=[]),
    ocena("narzedzia_bez_odrzutu", "O", "lista", ODS, "Narzędzia, których brak u Ciebie nie jest powodem odrzucenia",
          "Wpisz narzędzie i naciśnij Enter. Pusta lista: brak każdego narzędzia może być powodem odrzucenia."),
    ocena("progi.okno_nowych_h", "O", "liczba", ODS, "Przeglądam oferty pobrane w ostatnich godzinach", min=1, max=168, domyslna=24),
    ocena("limit_ponowien_triazu", "A", "liczba", ODS, "Ile nieocenionych ofert oceniam ponownie w jednym cyklu",
          "Gdy model AI nie odpowie, oferta czeka w sekcji „Nieocenione”. 0 (domyślnie) wyłącza ponawianie.", min=0, max=500, domyslna=0),
    ocena("progi.dni_wygaszenia", "O", "liczba", ODS, "Oferta czekająca na potwierdzenie wygasa po (dniach)", min=1, max=90, domyslna=21),
    ocena("progi.prog_opisu_znakow", "O", "liczba", ODS, "Najkrótszy opis oferty, który warto oceniać (znaków)", min=100, max=2000, domyslna=400),
    ocena("model.limit_agentow_3b", "O", "liczba", ODS, "Ile niejasnych trybów pracy sprawdza agent na bieg", "Po wyczerpaniu limitu oferty czekają na kolejny bieg. 0 wyłącza sprawdzanie przez agenta.", min=0, max=20, domyslna=5),
    sam("poziom", "A", "wybor", "Co robię sam", "Poziom samodzielności", "1: szukam i pokazuję oferty. 2: do tego piszę CV. Poziom 3 (wysyłka) włącza się wyłącznie na piśmie, poza tym ekranem.",
        opcje=((1, "1: szukam i pokazuję"), (2, "2: szukam i piszę CV")), domyslna=1),
    sam("wysylka.z_panelu", "A", "tak_nie", "Co robię sam", "Przyciski wysyłki w panelu na każdym poziomie", "Włączone: „Wyślij” i „Wyślę sam” są w panelu także na poziomie 1. Poziom steruje tylko wyborem ofert i pisaniem CV.", domyslna=False),
    sam("limit_cv_dziennie", "A", "liczba", "Co robię sam", "Ile CV dziennie piszę", min=1, max=BEZ_LIMITU_CV, domyslna=3),
    sam("auto_odrzut_powody", "A", "podzbior", "Co robię sam", "Kiedy sam odrzucam ofertę", "Odrzucam tylko z powodów, które zaznaczysz.",
        opcje=(("rola wygasła", "Ogłoszenie przestało być aktualne"),), domyslna=["rola wygasła"]),
    sam("potok.rundy_poprawek", "A", "liczba", "Jak piszę CV", "Ile rund poprawek stylu CV", "0 do 3. Dotyczy tylko stylu, języka i dopasowania; fakty i deklaracje zawsze rozstrzygasz w panelu.", min=0, max=3, domyslna=2),
    sam("potok.max_stron_cv", "A", "liczba", "Jak piszę CV", "Najwięcej stron CV", min=1, max=5, domyslna=3),
    sam("potok.uklad_pdf", "A", "wybor", "Jak piszę CV", "Układ graficzny PDF",
        "Styl typograficzny stosowany przy następnym tworzeniu PDF z CV.",
        opcje=(("ats", "Klasyczny ATS"), ("nowoczesny", "Nowoczesny czysty"), ("zwiezly", "Zwięzły")), domyslna="ats"),
    sam("potok.alarm_kroku_min", "A", "liczba", "Jak piszę CV", "Alarm po tylu minutach pracy kroku",
        "Po przekroczeniu progu zgłaszam utknięcie w panelu i API agenta.", min=1, max=1440, domyslna=DOMYSLNY_PROG_MIN),
    sam("strona.co_postep_s", "A", "liczba", "Jak piszę CV", "Odświeżanie postępu pisania CV (w sekundach)", "Co ile sekund odświeżam kroki pisania CV na żywo (1–60 s).", min=1, max=60, domyslna=2),
    sam("agent.tryb", "A", "wybor", "Zewnętrzny agent", "Agent: decyduje sam albo tylko proponuje",
        "Tylko proponuje: odpowiedź agenta widać w panelu jako podpowiedź z uzasadnieniem do zastosowania jednym kliknięciem. Decyduje sam: decyzje agenta działają od razu.",
        opcje=(("tylko_proponuje", "Tylko proponuje (podpowiedź w panelu)"), ("decyduje_sam", "Decyduje sam (działa od razu)")),
        domyslna="tylko_proponuje"),
    sam("agent.cykle_dziennie", "A", "liczba", "Zewnętrzny agent", "Ile cykli lub ponownych ocen dziennie może uruchomić agent",
        "Każdy cykl i każda partia ponownej oceny uruchomiona przez API agenta zużywa jedno uruchomienie. 0 wyłącza uruchamianie przez API.",
        min=0, max=50, domyslna=3),
    harm("harmonogram.tryb", "A", "wybor", "Rytm", "Kiedy szukam nowych ofert",
         "Zmiana działa od następnego budzenia cyklu (co 15 minut), bez zmian w plikach systemu.",
         opcje=(("co", "Co określony czas"), ("godziny", "O wybranych godzinach")), domyslna="co"),
    harm("harmonogram.co", "A", "liczba", "Rytm", "Co ile szukam",
         "Od 15 minut do 24 godzin.", min=1, max=1440, domyslna=60),
    harm("harmonogram.jednostka", "A", "wybor", "Rytm", "Jednostka czasu",
         opcje=(("minut", "minuty"), ("godzin", "godziny")), domyslna="minut"),
    harm("harmonogram.godziny", "A", "lista_godzin", "Rytm", "Godziny szukania (czas polski)",
         "Jedna lub kilka godzin GG:MM, np. 12:00 albo 08:00, 18:00.", domyslna=["12:00"]),
    harm("powiadomienie.plik", "C", "tekst", POWIADOM, "Zapisuj raport szukania do pliku", "Ścieżka pliku. Puste = nie zapisuję.", opcjonalny=True, max_dl=300, domyslna=""),
    harm("powiadomienie.webhook_url", "C", "tekst", POWIADOM, "Wysyłaj raport na adres", "Adres od http:// albo https://. Puste = nie wysyłam.", wzor="http", max_dl=500, domyslna=""),
    harm("powiadomienie.max_ofert", "C", "liczba", POWIADOM, "Ile nowych ofert wypisać w raporcie", min=1, max=200, domyslna=25),
    harm("powiadomienie.polecenie", "O", "tekst", POWIADOM, "Program, który dostaje alarmy z przeglądania ofert", "Puste = alarmy tylko w dzienniku.", max_dl=300, domyslna=""),
)
# fmt: on
