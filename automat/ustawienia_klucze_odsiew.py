"""Schemat kluczy zakładki „Wzorce odsiewu”: wzorce trybu pracy, bramki mechaniczne, alarm AI i progi odsiewu."""

from __future__ import annotations

from dataclasses import replace

from odsiew.filtry_zrodla import KLUCZE_WZORCOW

from automat.polityka_kanalu import DOMYSLNE_KANALU, ODRZUTY_PO_ZWIADZIE, POLITYKA_ZWIADU
from automat.ustawienia_klucze_praca import KLUCZE as KLUCZE_PRACY
from automat.ustawienia_typy import fabryka
from automat.preferencje_trybu import WZORCE_TRYBU
from automat.ustawienia_klucze_szukanie import PORTALE
from odsiew.wzorce import (
    DOMYSLNA_OFERTA_DO_POTWIERDZENIA, DOMYSLNE_ALARM_AI, DOMYSLNE_OBSZARY_ROLI, DOMYSLNE_PROGI, DOMYSLNE_WZORCE,
)

ods = fabryka("odsiew")

WZORCE = "Wzorce trybu pracy i odsiewu"
ADRESY = "Adresy w ofercie"
ALARM = "Alarm ofert AI"
PROGI = "Progi wstępnego przeglądania"
OBSZAR_ROLI = "Obszar roli dla modelu"
DO_POTWIERDZENIA = "Oferty do potwierdzenia"

POMOC_FRAZY = (
    "Wpisz frazę lub słowo i naciśnij Enter (bez wielkości liter). Gwiazdka * na początku lub końcu frazy znosi granicę słowa "
    "(np. *praca stacjonarna*), * w środku zastępuje końcówkę słowa (np. sztuczn* inteligencj*), "
    "znak # oznacza liczbę (np. # dni z biura), a .. lub ... krótki fragment w tym samym zdaniu."
)

# fmt: off
KLUCZE = (
    # Wzorce trybu pracy i bramek mechanicznych
    ods("wzorce.zdalna_nie", "O", "lista", WZORCE, "Frazy wykluczające pełną pracę zdalną",
        f"Służą do rozpoznania braku opcji zdalnej; ocena uwzględnia tryby z Profilu. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["zdalna_nie"]),
    ods("wzorce.zdalna_tak", "O", "lista", WZORCE, "Frazy potwierdzające pełną pracę zdalną",
        f"Cytat o pracy zdalnej jest porównywany z trybami z Profilu. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["zdalna_tak"]),
    ods("wzorce.etykieta_zdalna", "O", "lista", WZORCE, "Etykiety potwierdzające pracę zdalną",
        f"Rozpoznają jawne pole trybu pracy na stronie ogłoszenia. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["etykieta_zdalna"], zwiniete=True),
    ods("wzorce.metadane_zdalne", "O", "lista", WZORCE, "Wartości pól źródła oznaczające pracę zdalną",
        "Dopasowują całą wartość pola trybu lub lokalizacji zapisanej przez źródło.",
        domyslna=DOMYSLNE_WZORCE["metadane_zdalne"], zwiniete=True),
    *(ods(f"wzorce.{klucz}", "O", "lista", WZORCE, opis, POMOC_FRAZY,
          domyslna=DOMYSLNE_WZORCE[klucz], zwiniete=True)
      for klucz, opis in (
          ("etykieta_hybrydowa", "Etykiety potwierdzające pracę hybrydową"),
          ("etykieta_stacjonarna", "Etykiety potwierdzające pracę stacjonarną"),
          ("metadane_hybrydowe", "Wartości pól źródła oznaczające pracę hybrydową"),
          ("metadane_stacjonarne", "Wartości pól źródła oznaczające pracę stacjonarną"),
          ("otoczka_trybu", "Znaczniki reklam i poleceń wokół treści ogłoszenia"),
          ("zdania_otoczki_trybu", "Frazy zdań o danych osobowych pomijanych przy ocenie trybu"),
          ("sekcje_otoczki_trybu", "Nagłówki sekcji adresu i umiejętności"),
          ("naglowki_opisu_trybu", "Nagłówki właściwego opisu stanowiska"),
          ("lacznik_etykiety_trybu", "Łączniki między trybami w polu portalu"),
          ("alternatywa_trybu", "Łączniki między oferowanymi trybami"),
          ("kontekst_techniczny_trybu", "Frazy techniczne pomijane przy ocenie trybu"),
      )),
    ods("wzorce.tryb_hybrydowy", "O", "lista", WZORCE, "Frazy potwierdzające pracę hybrydową",
        f"Cytat o hybrydzie jest porównywany z trybami z Profilu. {POMOC_FRAZY}", domyslna=DOMYSLNE_WZORCE["tryb_hybrydowy"]),
    ods("wzorce.tryb_stacjonarny", "O", "lista", WZORCE, "Frazy potwierdzające pracę stacjonarną",
        f"Cytat o biurze jest porównywany z trybami z Profilu. {POMOC_FRAZY}", domyslna=DOMYSLNE_WZORCE["tryb_stacjonarny"]),
    ods("wzorce.etykieta_miejsca_pracy", "O", "lista", WZORCE, "Etykiety miejsca pracy w cytacie ze strony",
        "Agent potwierdza miasto cytatem z etykietą na początku wiersza, np. „Miejsce pracy: Kraków”.",
        domyslna=DOMYSLNE_WZORCE["etykieta_miejsca_pracy"], zwiniete=True),
    ods("wzorce.adres_biura", "O", "lista", WZORCE, "Frazy wprowadzające adres biura",
        f"Adres po frazie jest porównywany z miejscem pracy i może wykluczyć pełną zdalność. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["adres_biura"], zwiniete=True),
    ods("wzorce.sygnaly_biurowe", "O", "lista", WZORCE, "Sygnały pracy w biurze, obecności i dojazdu",
        f"Rdzenie rozpoznają odmiany słów i wykluczają pewną pełną zdalność. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["sygnaly_biurowe"], zwiniete=True),
    ods("wzorce.sygnaly_hybrydy", "O", "lista", WZORCE, "Sygnały trybu hybrydowego",
        f"Rozpoznają wzmianki o hybrydzie przy sprawdzaniu sprzecznych trybów i przeczeń. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["sygnaly_hybrydy"], zwiniete=True),
    ods("wzorce.wzmianka_zdalnosci", "O", "lista", WZORCE, "Wzmianki o trybie wykrywane przy przeczeniu",
        f"Wzmianka i przeczenie w jednym zdaniu wykluczają wymieniony tryb. Własne wzmianki o zdalności można dodać do listy. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["wzmianka_zdalnosci"], zwiniete=True),
    ods("wzorce.zaprzeczenie_trybu", "O", "lista", WZORCE, "Przeczenia w deklaracji trybu",
        f"Przeczenie sprawdzane w całym zdaniu wyklucza wymieniony w nim tryb. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["zaprzeczenie_trybu"], zwiniete=True),
    ods("wzorce.kontekst_poza_rola", "O", "lista", WZORCE, "Zwroty o rekrutacji lub ogólnej polityce firmy",
        f"Tryb opisany w części zdania o rekrutacji lub polityce firmy nie potwierdza trybu pracy. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["kontekst_poza_rola"], zwiniete=True),
    ods("wzorce.firmy_blokowane", "O", "lista", WZORCE, "Czarna lista pracodawców w odsiewie",
        f"Firmy odrzucane w odsiewie bez pytania modelu. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["firmy_blokowane"]),
    ods("wzorce.formula_pracuj_nie", "O", "lista", WZORCE, "Formuła portalu wykluczająca zdalność",
        f"Sprawdzana przed ogólnymi frazami hybrydowymi, żeby zachować ją jako cytat. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["formula_pracuj_nie"], zwiniete=True),
    ods("wzorce.obecnosc_symboliczna", "O", "lista", WZORCE, "Sporadyczna obecność w biurze",
        f"Np. 1–2 dni w miesiącu obok zapisu wykluczającego pełną zdalność wskazują na hybrydę. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["obecnosc_symboliczna"], zwiniete=True),
    ods("wzorce.zdalna_gdziekolwiek", "O", "lista", WZORCE, "Deklaracja pełnej zdalności w dowolnym miejscu",
        f"Rozpoznaje deklarację zdalności bez ograniczenia miejsca. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["zdalna_gdziekolwiek"], zwiniete=True),
    ods("wzorce.zdalna_gdziekolwiek_wyjatki", "O", "lista", WZORCE, "Zaprzeczenia wyłączone z deklaracji zdalności",
        f"Frazy, które mimo słów o zdalności oznaczają jej brak. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["zdalna_gdziekolwiek_wyjatki"], zwiniete=True),
    ods("wzorce.tryb_pracy", "O", "lista", WZORCE, "Słowa wyłuskujące zdania o trybie pracy",
        f"Zdania z tymi słowami z całego opisu trafiają osobno do modelu. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["tryb_pracy"], zwiniete=True),
    ods("wzorce.geo", "O", "lista", WZORCE, "Słowa wyłuskujące zdania o lokalizacji i prawie do pracy",
        f"Używane przy dociąganiu brakujących informacji o zasięgu geograficznym. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["geo"], zwiniete=True),
    ods("wzorce.blokada_3b", "O", "lista", WZORCE, "Słowa kierujące ofertę do dociągania treści",
        f"Rozpoznają w powodzie starsze oferty czekające na wyjaśnienie trybu albo lokalizacji. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["blokada_3b"], zwiniete=True),
    ods("wzorce.koncowki_firm", "O", "lista", WZORCE, "Końcówki nazw firm pomijane przy wykrywaniu duplikatów",
        "Wpisz formę prawną lub kraj i naciśnij Enter (np. Poland, Sp. z o.o., Ltd).",
        domyslna=DOMYSLNE_WZORCE["koncowki_firm"], zwiniete=True),
    # Adresy w ofercie: strona_firmy i adres_aplikowania z danych ogłoszenia (odsiew/oferta_adresy*.py)
    ods("wzorce.adresy_portale", "O", "lista", ADRESY, "Domeny portali i usług pomijane jako adresy firmy",
        "Fragment domeny (np. linkedin. albo pracuj.pl); adres z takim fragmentem nie zostaje stroną firmy ani adresem aplikowania.",
        domyslna=DOMYSLNE_WZORCE["adresy_portale"], zwiniete=True),
    ods("wzorce.adresy_poczta", "O", "lista", ADRESY, "Dostawcy poczty ogólnej",
        "Nazwa przed pierwszą kropką domeny albo cała domena (np. gmail); e-mail w tej poczcie nie wskazuje strony firmy.",
        domyslna=DOMYSLNE_WZORCE["adresy_poczta"], zwiniete=True),
    ods("wzorce.adresy_ats", "O", "lista", ADRESY, "Systemy rekrutacyjne i ścieżki aplikowania w linku",
        f"Link z opisu z taką frazą zostaje adresem aplikowania, nie stroną firmy. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["adresy_ats"], zwiniete=True),
    ods("wzorce.adresy_link_aplikowania", "O", "lista", ADRESY, "Słowa opisujące link jako adres aplikowania",
        f"Fraza w otoczeniu linku z opisu czyni go adresem aplikowania. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["adresy_link_aplikowania"], zwiniete=True),
    ods("wzorce.adresy_aplikuj", "O", "lista", ADRESY, "Słowa prośby o zgłoszenie obok e-maila",
        f"E-mail rekrutacyjny z takim słowem w otoczeniu zostaje adresem aplikowania. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["adresy_aplikuj"], zwiniete=True),
    ods("wzorce.adresy_mail_rekrutacja", "O", "lista", ADRESY, "Nazwy skrzynek rekrutacyjnych",
        f"Sprawdzane w części e-maila przed @; inne e-maile są pomijane jako nierekrutacyjne. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["adresy_mail_rekrutacja"], zwiniete=True),
    ods("wzorce.adresy_szum_firmy", "O", "lista", ADRESY, "Szum w nazwie firmy przy porównaniu z domeną",
        f"Słowa pomijane w nazwie firmy, zanim reszta zostanie porównana z domeną. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_WZORCE["adresy_szum_firmy"], zwiniete=True),
    ods("odsiew.obszary_pasuja", "O", "lista", OBSZAR_ROLI, "Pasujące obszary roli",
        "Etykiety, które model może przypisać do oferty, aby przepuścić ją według kryterium stanowiska.",
        domyslna=DOMYSLNE_OBSZARY_ROLI["obszary_pasuja"]),
    ods("odsiew.obszary_odpadaja", "O", "lista", OBSZAR_ROLI, "Odpadające obszary roli",
        "Etykiety, które model może przypisać do oferty, aby odrzucić ją według kryterium stanowiska. "
        "Gdy obie listy są puste, model pomija obszar roli.",
        domyslna=DOMYSLNE_OBSZARY_ROLI["obszary_odpadaja"]),
    # Alarm ofert AI
    ods("alarm_ai.prog_tresc", "O", "liczba", ALARM, "Ile wzmianek w treści uruchamia alarm AI",
        "0 wyłącza zliczanie w treści (zostaje sprawdzanie tytułu).",
        min=0, max=100, domyslna=DOMYSLNE_ALARM_AI["prog_tresc"]),
    ods("alarm_ai.tytul", "O", "lista", ALARM, "Słowa alarmu AI w tytule oferty",
        f"Jedno trafienie w tytule kwalifikuje ofertę do osobnego alarmu AI. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_ALARM_AI["tytul"]),
    ods("alarm_ai.tresc", "O", "lista", ALARM, "Słowa alarmu AI w treści oferty",
        f"Liczba trafień w opisie porównywana z progiem powyżej. {POMOC_FRAZY}",
        domyslna=DOMYSLNE_ALARM_AI["tresc"]),
    *(ods(f"progi.{klucz}", "O", "liczba", PROGI, opis, min=minimum,
          domyslna=DOMYSLNE_PROGI[klucz], zwiniete=True)
      for klucz, opis, minimum in (
          ("dociagnij_opis_ponizej", "Dociągaj opis do tej długości włącznie (znaki)", 0),
          ("min_pobrany_opis", "Minimalna długość dociągniętego opisu (znaki)", 1),
          ("limit_opisow_linkedin", "Ile opisów LinkedIna dociągać na bieg", 0),
      )),
    # Sporadyczna obecność
    ods("progi.okno_alternatywy_znakow", "O", "liczba", PROGI, "Zasięg szukania sporadycznej obecności wokół frazy wykluczającej zdalność (znaków)",
        min=0, max=500, domyslna=DOMYSLNE_PROGI["okno_alternatywy_znakow"]),
)
# fmt: on

_ETYKIETY = {k.sciezka[-1]: k.etykieta for k in KLUCZE if k.sciezka[0] == 'wzorce'}
KLUCZE += tuple(
    ods(f'wzorce_portali.{portal}.{n}', 'O', 'lista', WZORCE, _ETYKIETY[n],
        f'{etykieta}: pusta lista używa wzorca wspólnego. {POMOC_FRAZY}', opcjonalny=True, zwiniete=True)
    for portal, etykieta in PORTALE for n in WZORCE_TRYBU
)


KLUCZE += (
    ods("odsiew.oferta_do_potwierdzenia", "O", "wybor", DO_POTWIERDZENIA,
        "Oferta z kryterium do potwierdzenia po odsiewie",
        "Dotyczy ofert, które przeszły odsiew, ale automat nie rozstrzygnął któregoś kryterium "
        "(np. formy umowy albo trybu pracy). Każda taka oferta dostaje wymogi i procent dopasowania. "
        "Wybierz, czy czeka w worku „Do potwierdzenia” na Twoją decyzję, czy od razu trafia do kolejki.",
        domyslna=DOMYSLNA_OFERTA_DO_POTWIERDZENIA, opcje=(
            ("czeka", "Czeka w worku „Do potwierdzenia” na Twoją decyzję (napisz albo odrzuć); "
             "do kolejki CV wchodzi dopiero po niej"),
            ("kolejka", "Wchodzi do kolejki jak pozostałe oferty w grze; o pisaniu CV decyduje sam procent, "
             "a nierozstrzygnięte kryteria zostają zapisane przy ofercie"),
        )),
    ods("odsiew.auto_odrzut_po_zwiadzie", "O", "podzbior", "Zwiad kanału", "Automatyczne odrzuty po zwiadzie",
        "Odrzucenie wymaga dowodu ze strony.", domyslna=list(ODRZUTY_PO_ZWIADZIE),
        opcje=(("wygasla", "Wygasła oferta"), ("blokada_geo", "Twarda blokada geograficzna"))),
    ods("kanal.polityka_zwiadu", "O", "dluga", "Zwiad kanału", "Polityka zwiadu kanału",
        "Zapis {kraj} podstawia kraj z Profilu.", domyslna=POLITYKA_ZWIADU, max_dl=10000),
)

KLUCZE += (
    *(ods(f"wzorce.{pole}", "O", "lista", "Zwiad kanału", etykieta, domyslna=DOMYSLNE_KANALU[pole])
      for pole, etykieta in (
        ("regiony_kanalu_ok", "Dopuszczone regiony kanału"),
        ("ograniczenia_kanalu", "Wzorce ograniczeń terytorialnych"),
        ("platne_kanaly", "Płatne domeny aplikowania"),
        ("opis_platnego_kanalu", "Zwroty o płatnym dostępie"),
      )),
    ods("progi.pewnosc_kanalu", "O", "ulamek", "Zwiad kanału", "Minimalna pewność dopasowania kanału",
        min=0, max=1, domyslna=DOMYSLNE_KANALU["pewnosc_kanalu"]),
    ods("kanal.brak_dowodu_geo", "O", "wybor", "Zwiad kanału", "Brak dowodu zasięgu strony pracodawcy",
        opcje=(("pytanie", "Dodaj pytanie"), ("pomin", "Pomiń adnotację")),
        domyslna=DOMYSLNE_KANALU["brak_dowodu_geo"]),
)

# Puste pole przywraca wartość wspólną, a zero jest jawnie zapisanym progiem.
KLUCZE += tuple(
    replace(k, nazwa=f"{k.sciezka[0]}_portali.{portal}.{k.sciezka[-1]}",
            sciezka=(f"{k.sciezka[0]}_portali", portal, k.sciezka[-1]),
            zakladka="odsiew", domyslna=None, opcjonalny=True, zwiniete=True,
            opis=f"{etykieta}: puste pole przywraca wartość wspólną. {k.opis}")
    for portal, etykieta in PORTALE
    for k in (*KLUCZE, *KLUCZE_PRACY)
    if k.nazwa in {
        "progi.okno_nowych_h",
        "progi.prog_opisu_znakow", "progi.dni_wygaszenia", "progi.dociagnij_opis_ponizej",
        "progi.min_pobrany_opis",
        *(f"wzorce.{n}" for n in KLUCZE_WZORCOW),
    }
    or k.sciezka[0] == "alarm_ai"
)
