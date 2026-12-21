---
name: cv-zweryfikuj
description: Twarda bramka jakości CV i listu przed wysłaniem — pięciu niezależnych agentów-krytyków (fakty, język-zgodność, deklaracje, jasność, dopasowanie) odpalanych RÓWNOLEGLE po napisaniu, werdykt zbiorczy + auto-pętla poprawek (max 2 rundy). Use when właściciel mówi "zweryfikuj CV", "sprawdź czy nic nie zmyślone", "cv-weryfikacja", "sprawdź dopasowane CV", albo gdy orkiestrator dopasuj-cv wywołuje krok weryfikacji.
---

# Zweryfikuj dopasowane CV i list (twarda bramka)

> Zmienne w ścieżkach: `${CV_MATCH_DIR}` to katalog repozytorium cv-match, `${CV_MATCH_DANE}` to katalog bazy faktów (domyślnie `${CV_MATCH_DIR}/dane`, wzór w `dane/przyklad/`). Automat podstawia je sam; w Claude Code zamień na swoje ścieżki.


Ostatnia bramka przed pokazaniem pakietu właścicielowi. **Weryfikacja jest wieloagentowa i obowiązkowa** — nie robi jej ten sam wykonawca, co pisał (self-review przepuszcza własne błędy; tak CV po polsku poszło do anglojęzycznej firmy). Odpalasz pięciu niezależnych krytyków i zbierasz werdykty.

## Wejście
- Dopasowane CV (`cv-dopasowane.md` / `-en.md`), list (`list-motywacyjny*.md`), oferta (`oferta.md`), ocena (`ocena.md` z mapą wymagań), baza faktów: katalog `${CV_MATCH_DANE}/baza-nowa/` (źródło). Wszystko z katalogu roboczego.

## Zestaw agentów (w `${CV_MATCH_DIR}/automat/agenci/`, read-only; do użycia jako subagenci Claude Code skopiuj je do katalogu agentów)
| Agent | Co sprawdza | Poprawka wraca do |
|---|---|---|
| `cv-filtr-faktow` | każde twierdzenie CV/listu vs baza faktów: zero zmyśleń, zero rozszerzeń zakresu/rangi | `cv-przepisz-cv` / `cv-napisz-list` |
| `cv-filtr-jezyka` | język dokumentu = język oferty/firmy (EN vs PL), spójność językowa, brak podkręcania poziomu angielskiego | `cv-przepisz-cv` / `cv-napisz-list` |
| `cv-filtr-deklaracji` | relokacja/tryb/dyspozycyjność/finanse tylko gdy właściciel potwierdził; klauzula RODO (dokument PL) | `cv-przepisz-cv` / `cv-napisz-list` |
| `cv-filtr-jasnosci` | język AI, frazesy korpo, puste ogólniki (PL i EN) | `cv-przepisz-cv` / `cv-napisz-list` |
| `cv-krytyk-dopasowania` | realne pokrycie wymagań oferty, mapa ✓/✗/~ vs treść, ekspozycja atutów, uczciwość luk | `cv-przepisz-cv` / `cv-napisz-list` |

Każdy filtr zwraca `WERDYKT: OK BEZ ZMIAN / POPRAW` + uzasadnienie per punkt.

## Procedura

### 1. Odpal pięć filtrów RÓWNOLEGLE (jedno wywołanie, 5 agentów)
Każdemu podaj ścieżki plików katalogu roboczego (nie wklejaj treści — filtr czyta sam):
- `cv-filtr-faktow`: CV + list + baza faktów.
- `cv-filtr-jezyka`: CV + list + oferta + baza faktów.
- `cv-filtr-deklaracji`: CV + list (+ `jak-aplikowac.md` i notatka potwierdzeń właściciela, jeśli są).
- `cv-filtr-jasnosci`: CV + list.
- `cv-krytyk-dopasowania`: CV + list + oferta + ocena.

### 2. Auto-pętla poprawek (max 2 rundy)
1. Zbierz werdykty. Wszystkie `OK BEZ ZMIAN` → krok 3.
2. Rozdziel uwagi: fakty/zakres/deklaracje/dopasowanie/pokrycie → `cv-przepisz-cv` (CV) lub `cv-napisz-list` (list) w trybie POPRAWKI; język-zgodność (zły język dokumentu) → przepisanie odpowiedniego dokumentu w wymaganym języku; jasność/frazesy → `cv-przepisz-cv` / `cv-napisz-list`.
3. Uwagę odrzucasz (niezasadna / sprzeczna z prawdą bazy faktów) = 1 zdanie dlaczego → do protokołu. Uwagi sprzeczne między filtrami rozstrzygasz Ty — rozstrzygnięcie do protokołu.
4. Ponów filtry, które dały POPRAW — ORAZ ZAWSZE `cv-filtr-faktow`, nawet jeśli w R1 dał OK. Poprawka pod inny filtr (jasność, dopasowanie, deklaracje) potrafi wprowadzić NOWE przekłamanie: 21.07 poprawka listu do jednej z firm dopisała nieprawdę „nie prowadziłem kampanii w dedykowanym narzędziu", sprzeczną z bazą. W ponownym wywołaniu przekaż filtrowi listę uwag ODRZUCONYCH z uzasadnieniem — nie zgłasza ich znów.
5. Po 2 rundach filtr dalej daje POPRAW na TEN SAM problem → STOP, eskalacja: pokaż właścicielowi pakiet + nierozwiązany spór.

### 3. Werdykt zbiorczy
Całość `OK` tylko gdy wszystkie pięć filtrów = `OK BEZ ZMIAN` (albo pozostałe POPRAW są świadomie odrzucone z uzasadnieniem). Inaczej `DO POPRAWY`.

## Wyjście
Zapisz `weryfikacja.md`:
- **Protokół** — tabela: filtr | werdykt R1 | werdykt R2 | co poprawiono | co odrzucono + dlaczego.
- Werdykt całościowy `OK` / `DO POPRAWY (eskalacja)` — osobno dla CV i listu.
- Otwarte zastrzeżenia (realne luki merytoryczne, nie błędy dokumentu) — do świadomej decyzji właściciela.

## Narzędzie: szukanie pokrycia w bazie

`bin/szukaj-fakt.py "<twierdzenie>"` sprawdza, czy twierdzenie z CV albo listu ma oparcie w bazie faktów. Wypisuje kandydatów z numerami linii. Werdykt „BRAK POKRYCIA" jest ważny dopiero wtedy, gdy wypiszesz, którego kandydata odrzucasz i dlaczego.

Szuka trzema kanałami: liczby wraz z wariantami zapisu, rdzenie słów odporne na przypadki gramatyczne, rejestr atomów. Rdzeń musi stać na początku słowa. Przy jednym albo dwóch rdzeniach wymagany jest komplet trafień, przy trzech i więcej wystarczy ich część.

Po każdej zmianie w tym skrypcie sprawdź go na prawdziwych i zmyślonych twierdzeniach z własnej bazy faktów i porównaj OBIE liczby. Sama liczba trafień prawdziwych nic nie mówi: fałszywe trafienie jest gorsze od fałszywej luki, bo przepuszcza zmyślenie do dokumentu. Historia zmian: D-2026-09-11-01.

## Zakazy
- NIE pomijaj żadnego z pięciu filtrów (zasada 9); pominięcie = zgłoś wprost.
- NIE rób weryfikacji „z głowy" wykonawcy piszącego — filtry to osobni agenci.
- NIE przepisujesz CV/listu sam — orzekasz i odsyłasz do `cv-przepisz-cv` / `cv-napisz-list`.
- NIE pokazujesz właścicielowi surowych werdyktów poza eskalacją — on widzi protokół + finał.
