---
name: cv-pula
description: Pokazuje stan puli ofert cv-match — kandydatów gotowych do potoku, worki czekające na decyzję albo dociągnięcie faktu, oraz rozkład odrzutów z uzasadnieniami. Use when właściciel mówi "pokaż kandydatów", "najlepsi kandydaci", "kandydaci do aplikacji", "co mam do aplikowania", "które oferty muszę potwierdzić", "co czeka na moją decyzję", "pokaż worki", "stan puli ofert", "co jest w bazie ofert", "dlaczego odrzucone", "co zebraliśmy", "jakie ogłoszenia zebraliśmy", "oferty z ostatnich dni", "pokaż oferty", "tabela ofert", "posortuj oferty po ocenie i dacie", "najlepsze ogłoszenia". NIE do oceniania pojedynczej oferty (→ cv-ocena-dopasowania) ani pisania CV (→ dopasuj-cv).
---

# Pula ofert cv-match

Ten skill służy wyłącznie do oglądania puli ofert. Wszystkie polecenia uruchamiaj z katalogu projektu:

```bash
cd ~/Documents/Aplikacje/cv-match
```

## 1. Mapa intencji → polecenie

| Co właściciel mówi | Co uruchamiasz |
|---|---|
| „pokaż kandydatów”, „najlepsi kandydaci”, „co mam do aplikowania” | `python3 bin/pula.py --kolejka` |
| „które oferty muszę potwierdzić”, „co czeka na moją decyzję”, „pokaż worki” | `python3 bin/pula.py --worki` |
| „pokaż worek wymogów”, „zablokowane narzędziem” | `python3 bin/pula.py --worki --worek WYMOG` |
| „dlaczego tyle odrzuconych”, „z czego wynikają odrzuty” | `python3 bin/pula.py --odrzuty` |
| „pokaż mi pełne uzasadnienia odrzutów” | `python3 bin/pula.py --odrzuty --odrzuty-pelne 10` |
| „stan puli”, „co w bazie” | `python3 bin/pula.py` — skrót obu tabel |
| „co zebraliśmy przez ostatnie dwa dni”, „oferty z ostatnich N dni” | `python3 bin/pula.py --kolejka --dni N` |

Nie zgaduj, o który worek chodzi. Jeśli prośba jest niejasna, pokaż `--worki`.

## 1a. Źródło prawdy o statusie — wyłącznie Baserow

Status aplikacji żyje w kolumnie `Status aplikacji` w Baserow (tab 625 i 624). Czyta go `pula.py`.

Katalogi w `wyniki/` NIE są dowodem na nic. Katalog powstaje w chwili obróbki oferty i zostaje
tam na zawsze — także po wysłaniu zgłoszenia i po odrzuceniu oferty. Lista zbudowana z nazw
katalogów zmiesza wysłane, odrzucone i czekające.

Nigdy nie buduj listy ofert przez `ls wyniki/` ani przez `find` po dacie w nazwie katalogu.
Zawsze odczyt przez `pula.py`. Błąd zmierzony 19.08.2026: tabela z katalogów pokazała jako
„do zrobienia” trzy oferty już wysłane (numery wierszy z Baserow).

Statusy wysłanych i odrzuconych pokazuje `python3 bin/pula.py --statusy`.

## 2. Trzy worki i sposób ich odblokowania

To rozróżnienie jest ważne: decyzja właściciela, dociągnięcie faktu i uruchomienie potoku to trzy różne działania.

| Worek | Co znaczy | Co go odblokowuje |
|---|---|---|
| `KANDYDAT` | Nic nie blokuje oferty, więc może wejść prosto do potoku. | Uruchomienie `dopasuj-cv`. |
| `DO_POTWIERDZENIA_WYMOG` | Narzędzie lub platforma w rdzeniu roli jest spoza bazy CV. | Decyzja właściciela: wchodzi w to czy nie. |
| `DO_POTWIERDZENIA_TRYB` | Ogłoszenie milczy o trybie pracy. | Dociągnięcie faktu: pytanie do rekrutera. To nie jest decyzja właściciela. |
| `DO_POTWIERDZENIA` | W bazie brakuje treści ogłoszenia albo jest jej za mało. | Dociągnięcie treści ogłoszenia z adresu. |

## 3. Progi i kolejność

Do wybierania następnej oferty użyj kolejki w panelu. Progi, wyjątki od progu i kolejność pochodzą z bieżących ustawień konta. W podsumowaniu oddziel oferty w kolejce od ofert poniżej obowiązującego progu.

## 4. Jak pokazywać wynik

- Pisz krótko i po polsku. Dane pokazuj w tabeli.
- Podaj, jakie polecenie uruchomiłeś oraz aktualne liczby w workach i progach.
- Przy worku `DO_POTWIERDZENIA_WYMOG` zawsze podaj: id, tytuł, firmę, dokładny cytat wymogu i konkretne pytanie do rozstrzygnięcia. właściciel decyduje na podstawie cytatu, nie streszczenia.
- Przy worku `DO_POTWIERDZENIA_WYMOG` nigdy nie skracaj pola `Powód odsiewu`. To materiał do decyzji właściciela.
- Przy odrzutach pokaż powody wprost. Gdy właściciel prosi o pełne uzasadnienia, użyj `--odrzuty-pelne 10` i nie zastępuj ich własnym streszczeniem.

## 5. Granice skilla

Ten skill wyłącznie patrzy na pulę. Nie:

- zmienia statusów w Baserow;
- odrzuca ani nie oznacza ofert;
- podejmuje decyzji za właściciela o losie oferty.

O losie oferty decyduje wyłącznie właściciel. To zasada świętości 2 ze skilla `dopasuj-cv`, egzekwowana przez hook `cv-match-status-gate.sh`. Nie oceniaj dopasowania pojedynczej oferty — do tego służy `cv-ocena-dopasowania`. Nie pisz CV ani listu — do tego służy `dopasuj-cv`.

## 6. Znany wzorzec: blokada niezgodna z konfiguracją

Worek `DO_POTWIERDZENIA_WYMOG` może zawierać oferty, które reguła potoku już przepuszcza. Narzędzie z zadania może być na liście `narzedzia_bez_odrzutu` w `vps/odsiew.json`.

Przy przeglądzie tego worka sprawdź listę z katalogu projektu, na przykład:

```bash
grep -n -C 3 'narzedzia_bez_odrzutu' vps/odsiew.json
```

Porównaj narzędzie z cytatem wymogu. Jeśli jest na tej liście, zgłoś wiersz właścicielowi jako **„blokada niezgodna z konfiguracją”**. Nie zmieniaj jej samodzielnie. Znane precedensy: oferta 6423 z ComfyUI (`D-2026-08-07-15`) oraz oferta 6888 z HubSpot (`D-2026-08-07-18`).
