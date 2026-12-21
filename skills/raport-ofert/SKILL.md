---
name: raport-ofert
description: Buduje interaktywny raport HTML wszystkich ofert pracy z cv-match — ocenione, do ręcznej oceny, do potwierdzenia i czekające na potok w puli Baserow, z sortowaniem i filtrowaniem po nazwie, ocenie, statusie i dacie. Use when właściciel mówi "zrób mi raport ofert pracy w HTML-u", "raport ofert", "raport ofert pracy", "pokaż raport ofert w HTML", "zestawienie ofert", "tabela ofert cv-match". NIE do oceniania pojedynczej oferty (→ cv-ocena-dopasowania), NIE do pisania CV (→ dopasuj-cv), NIE do stanu puli przed potokiem (→ cv-pula).
---

# Raport ofert pracy — HTML

Jedno polecenie, jeden plik, zawsze ten sam standard.

```bash
python3 ~/Documents/Aplikacje/cv-match/skills/raport-ofert/bin/raport-ofert.py
open ~/Documents/Aplikacje/cv-match/raport-oferty-$(date +%F).html
```

## Standard raportu (nie skracaj)

Raport pokazuje **oferty w grze** — wszystko z `cv-match/wyniki/` plus pula Baserow bez katalogu, minus aplikacje już wysłane:

| element | zasada |
|---|---|
| zakres | wszystkie oferty z katalogów `wyniki/` (ocenione i do ręcznej oceny) **oraz** oferty z puli Baserow bez katalogu (pusty `Status aplikacji`, triaż inny niż `ODRZUC`) — nigdy podzbiór |
| wysłane | **domyślnie ukryte** — właściciel ich nie ocenia drugi raz; pole wyboru „pokaż też wysłane" je przywraca |
| status | z katalogu: `oceniona` (wynik liczbowy w `ocena.md`) albo `do sprawdzenia` (brak `ocena.md` lub ocena bez liczby — powód w podpowiedzi znacznika); z puli Baserow: `do potwierdzenia` (triaż `DO_POTW…`) albo `do uruchomienia potoku` (reszta) — powodem jest wartość triażu |
| sortowanie | klik w nagłówek: nazwa, data, ocena, status, CV, list, wysyłka (drugi klik odwraca kierunek) |
| filtrowanie | szukajka po nazwie · etap (muszę potwierdzić / do uruchomienia potoku / potok ruszył) · status · próg oceny (≥80/≥70/≥60/bez oceny) · zakres dat od-do |
| kolumny dokumentów | CV, list — ✓ gdy plik PDF istnieje w katalogu oferty |
| kolumna „Gotowe do wysyłki" | `✓` plan kanału gotowy (`do-wysylki.json`) · `wysłane` status z Baserow · `⚠` brak identyfikatora, sprawdź ręcznie · `·` nic |
| domyślne sortowanie | ocena malejąco |

Plik jest samodzielny (dane wbudowane w HTML, zero zależności sieciowych), działa w jasnym i ciemnym motywie.

## Skąd biorą się dane

Dwa źródła: katalogi ofert w `wyniki/` i pula Baserow.

Z `wyniki/<katalog-oferty>/` skrypt czyta:

- `ocena.md` → wynik procentowy; rozpoznaje cztery zapisy: pole `"score"` w JSON, `Wynik: N%`, `Score: N%`, `Wynik końcowy … N%`
- nazwa oferty → nagłówek H1 z `ocena.md`, w razie braku nazwa katalogu
- data → sufiks `RRRR-MM-DD` w nazwie katalogu
- `cv-dopasowane*.pdf`, `list-motywacyjny*.pdf`, `do-wysylki.json` → kolumny dokumentów

Nowy zapis wyniku w `ocena.md` → dopisz wzorzec do listy `PATTERNS` w skrypcie, nie licz ręcznie.

Z puli Baserow (tabele 625 i 624, funkcja `pobierz_pule()`) bierze wiersze z pustym `Status aplikacji`, pomija triaż `ODRZUC…` i oferty, które mają już katalog (te same klucze dopasowania co niżej):

- nazwa → `Job Title, Company`; data → `Pobrano`; ocena → pierwsza liczba z `%` w `Ocena wstępna`
- stawka → `Salary`, `Stawka od`, `Stawka do`; powód statusu → wartość `Triaż`
- katalog w tabeli → `[baza <tabela>/<wiersz>]`, kolumny CV, list i wysyłka puste

Pula niedostępna → w nagłówku stoi `pula NIEDOSTĘPNA`, a raport pokazuje tylko katalogi.

## Status wysłania — jedyne źródło prawdy to Baserow

`do-wysylki.json` mówi tylko, że **przygotowano kanał**. O tym, czy aplikacja poszła, decyduje kolumna `Status aplikacji` w Baserow (tabele 625 i 624), wartość zaczynająca się od `WYSŁANE`. Nigdy nie wnioskuj z obecności plików w katalogu.

Ofertę z katalogu wiążemy z wierszem Baserow trzema kluczami, w tej kolejności: `Job ID` → adres oferty bez `https://`, `www` i parametrów → firma + tytuł znormalizowane. Gdy żaden nie zadziała (katalog bez `ocena.md`, bo oferta padła przed etapem oceny), wchodzi **dopasowanie zapasowe po nazwie katalogu**: nazwa `Firma-Tytul-RRRR-MM-DD` rozbita na słowa musi pokryć co najmniej połowę słów firmy (w tym jedno dłuższe niż trzy znaki) i 60% słów tytułu. Próg jest celowo ostry — fałszywe domknięcie oferty będącej w grze kosztuje więcej niż zostawiony znak zapytania. Takie wiersze mają w statusie dopisek `[dopasowane po nazwie katalogu]`. Katalog, w którym `ocena.md` nie ma bloku JSON z tymi danymi, nie ma czym się dopasować — dostaje `⚠` w kolumnie wysyłki i wymaga ręcznego sprawdzenia, a licznik u góry podaje ich liczbę.

> **Nie udostępniaj pliku raportu:** zawiera token Baserow (przyciski „odrzuć” wysyłają z niego zmiany do bazy).

### Domknięcia ręczne — `domkniete.json`

Baserow nie obejmuje wszystkiego: zgłoszenia wysyłane ręcznie poza bazą (np. formularz na stronie pracodawcy albo ciepły follow-up w wątku mailowym) i duplikaty tego samego etatu w drugim kanale. Takie przypadki zamyka plik `skills/raport-ofert/domkniete.json` (lokalny, poza gitem; wzór: `domkniete.przyklad.json`) — mapa `nazwa katalogu → powód`. Wpisana oferta znika z raportu jak wysłana, a powód siedzi w podpowiedzi kolumny.

Dopisując wpis, podaj **dowód** (data i kanał wysyłki albo numer wiersza duplikatu), nie samo słowo „wysłane".

Baserow niedostępny (brak sieci, brak tokenu w sekret Baserow (plik, zmienna albo Keychain; zmienne `CV_MATCH_BASEROW_URL` i `CV_MATCH_BASEROW_TOKEN` w `raport-ofert.py`)) → raport i tak powstaje, ale w nagłówku stoi `status wysyłki: NIEDOSTĘPNE` i wysłane mogą być widoczne. Nie przemilczaj tego przed właścicielem.

## Opcje

```bash
--out ŚCIEŻKA    # inna ścieżka pliku HTML
--json ŚCIEŻKA   # dodatkowo surowe dane do JSON
--base ŚCIEŻKA   # inny katalog projektu (domyślnie ~/Documents/Aplikacje/cv-match)
--bez-baserow    # bez Baserow: brak statusu wysłania z bazy i brak puli; wyslano.json i domkniete.json działają dalej
```

## Po wygenerowaniu

Otwórz plik przez `open` i podaj właścicielowi ścieżkę oraz liczby z nagłówka raportu: ile ofert w grze, ile w potoku (statusy `oceniona` i `do sprawdzenia`), ile do potwierdzenia, ile do uruchomienia potoku. Bez rekapitulacji reszty.
