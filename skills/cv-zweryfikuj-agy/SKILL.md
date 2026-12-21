---
name: cv-zweryfikuj-agy
description: Twarda bramka jakości CV i listu przed wysłaniem dla środowiska Antigravity CLI (AGY) — pięciu niezależnych podagentów-krytyków (fakty, język-zgodność, deklaracje, jasność, dopasowanie) uruchamianych RÓWNOLEGLE przez invoke_subagent, werdykt zbiorczy + auto-pętla poprawek (max 2 rundy).
---

# Zweryfikuj dopasowane CV i list dla AGY (twarda bramka wieloagentowa)

> Zmienne w ścieżkach: `${CV_MATCH_DIR}` to katalog repozytorium cv-match, `${CV_MATCH_DANE}` to katalog bazy faktów (domyślnie `${CV_MATCH_DIR}/dane`, wzór w `dane/przyklad/`). Automat podstawia je sam; w Claude Code zamień na swoje ścieżki.


Ostatnia bramka przed pokazaniem pakietu właścicielowi. **Weryfikacja jest wieloagentowa i obowiązkowa** — nie robi jej ten sam wykonawca, co pisał (self-review przepuszcza własne błędy). W środowisku Antigravity CLI (AGY) odpalasz pięciu niezależnych podagentów przez narzędzie `invoke_subagent` w jednym równoległym wywołaniu i zbierasz werdykty.

## 0. Sprawdź, w jakim środowisku pracujesz
- Jeśli masz dostępne narzędzie `invoke_subagent` lub zmienną `ANTIGRAVITY_AGENTAPI_EXE` (środowisko AGY / Antigravity) → wykonaj poniższą procedurę opartą o `invoke_subagent`.
- Jeśli pracujesz w Claude Code (brak `invoke_subagent`) → przełącz się na standardowy skill `cv-zweryfikuj` korzystający z agentów Claude'a.

## Wejście
- Dopasowane CV (`cv-dopasowane.md` / `-en.md`), list (`list-motywacyjny*.md`), oferta (`oferta.md`), ocena (`ocena.md` z mapą wymagań), baza faktów (`${CV_MATCH_DANE}/baza-nowa/`). Wszystko z katalogu roboczego.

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

### 1. Odpal pięć podagentów RÓWNOLEGLE przez narzędzie `invoke_subagent`
W jednym wywołaniu narzędzia `invoke_subagent` przekaż tablicę `Subagents` z 5 podagentami (wszystkie współbieżnie):
- `cv-filtr-faktow` (Role: "Filtr faktow", TypeName: "self", Model: "inherit", Prompt: "Działasz jako cv-filtr-faktow. Przeczytaj instrukcję z ${CV_MATCH_DIR}/automat/agenci/cv-filtr-faktow.md. Zweryfikuj KAŻDE twierdzenie z CV i listu względem ${CV_MATCH_DANE}/baza-nowa/. Zwróć WERDYKT: OK BEZ ZMIAN lub POPRAW z tabelą dowodów.")
- `cv-filtr-jezyka` (Role: "Filtr jezyka", TypeName: "self", Model: "inherit", Prompt: "Działasz jako cv-filtr-jezyka. Przeczytaj instrukcję z ${CV_MATCH_DIR}/automat/agenci/cv-filtr-jezyka.md. Sprawdź zgodność języka CV i listu z językiem oferty. Zwróć WERDYKT: OK BEZ ZMIAN lub POPRAW.")
- `cv-filtr-deklaracji` (Role: "Filtr deklaracji", TypeName: "self", Model: "inherit", Prompt: "Działasz jako cv-filtr-deklaracji. Przeczytaj instrukcję z ${CV_MATCH_DIR}/automat/agenci/cv-filtr-deklaracji.md. Sprawdź deklaracje i klauzulę RODO. Zwróć WERDYKT: OK BEZ ZMIAN lub POPRAW.")
- `cv-filtr-jasnosci` (Role: "Filtr jasnosci", TypeName: "self", Model: "inherit", Prompt: "Działasz jako cv-filtr-jasnosci. Przeczytaj instrukcję z ${CV_MATCH_DIR}/automat/agenci/cv-filtr-jasnosci.md. Wyłap żargon AI i korpomowę. Zwróć WERDYKT: OK BEZ ZMIAN lub POPRAW.")
- `cv-krytyk-dopasowania` (Role: "Krytyk dopasowania", TypeName: "self", Model: "inherit", Prompt: "Działasz jako cv-krytyk-dopasowania. Przeczytaj instrukcję z ${CV_MATCH_DIR}/automat/agenci/cv-krytyk-dopasowania.md. Sprawdź pokrycie wymagań z oferta.md i ocena.md. Zwróć WERDYKT: OK BEZ ZMIAN lub POPRAW.")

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

## Zakazy
- NIE pomijaj żadnego z pięciu filtrów (zasada 9); pominięcie = zgłoś wprost.
- NIE rób weryfikacji „z głowy" wykonawcy piszącego — filtry to osobni agenci.
- NIE przepisujesz CV/listu sam — orzekasz i odsyłasz do `cv-przepisz-cv` / `cv-napisz-list`.
- NIE pokazujesz właścicielowi surowych werdyktów poza eskalacją — on widzi protokół + finał.
