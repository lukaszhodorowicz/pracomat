---
name: cv-przepisz-cv
description: Układa CV z bazy faktów pod konkretną ofertę pracy personą GEMA — dopasowany profil, model CAR, kwantyfikacja, język firmy z researchu, zero zmyśleń. Na sprawdzonym prompcie. Use when właściciel mówi "przepisz CV pod ofertę", "dopasuj CV", "cv-przepisz", "skrój CV pod tę ofertę", albo gdy orkiestrator dopasuj-cv wywołuje krok przepisania.
---

# Przepisz CV (persona GEMA)

Serce procesu. Układa CV pod ofertę na podstawie bazy faktów.

## Wejście
- Oferta (treść).
- Baza faktów (pliki tematów lub wklejona treść).
- `research-firmy.md` z kroku `cv-research-firmy` (jeśli jest).

## Procedura
1. Wczytaj `references/prompt-przepisz-cv.md` (GEMA) i użyj DOSŁOWNIE — struktura, styl, model CAR, ban na język AI, cel = zaproszenie na rozmowę. To moc systemu; nie streszczaj, nie improwizuj.
2. Podstaw ofertę + bazę faktów + research firmy. Sekcję NARZĘDZIA (Perplexity) promptu realizuje `research-firmy.md` — traktuj jego treść jako gotowy wynik tego researchu; sam niczego nie wyszukujesz.
3. Dostosuj kategorie sekcji do zawodu — prompt ma szkielet „programistyczny"; dla nie-IT dobierz właściwe kategorie kompetencji ORAZ pola Kontaktu (GitHub tylko dla IT — u innych zawodów pomiń linię zamiast pisać „Nie podano"; telefon z bazy faktów zawsze dodaj). Reszta metody bez zmian.
4. Niespójność albo sprzeczność w bazie faktów (np. dwa wpisy w `baza-nowa/`, które sobie przeczą — starszy zakaz kontra nowszy wpis) → **nie wybieraj po cichu** jednego wpisu („trzymam się nowszego wpisu”) ani nie wyliczaj własnej wersji; w trybie automatu zgłoś sprzeczność w opcjonalnym polu JSON `sprzecznosci_bazy: [{"temat", "wpis_a": {"plik", "linia", "tresc"}, "wpis_b": {"plik", "linia", "tresc"}}]`, a w sesji z człowiekiem zapytaj i odnotuj w `uzasadnienie-zmian.md`.

## Rozstrzygnięcie wyjścia promptu (D-2026-07-13-01, D-2026-07-13-05)
Prompt zawiera DWIE instrukcje „WYJŚCIE". Obowiązuje wariant **JSON: `{cv_html, uzasadnienie_zmian}`**. Instrukcję końcową „wyłącznie pojedynczy ciąg HTML" ignorujesz.
Szablon HTML promptu NIE przewiduje klauzuli RODO, a `cv-zweryfikuj` wymaga jej twardo → po wygenerowaniu `cv_html` dopisz na końcu klauzulę RODO przepisaną z bazy faktów (dozwolone tagi, np. `<p><em>…</em></p>`).

## Zasada integralności (z promptu GEMA + D-2026-07-13-02)
Nigdy nie wymyślaj pracodawców, dat, wykształcenia, certyfikatów. Możesz przeformułowywać i dodawać konserwatywne metryki spójne z danymi. Prawda przede wszystkim.
**Deklaracji w imieniu kandydata** (gotowość do relokacji, tryb pracy, dyspozycyjność, oczekiwania finansowe) **nie dodawaj**, chyba że użytkownik je wprost potwierdził. Luki (np. lokalizacja) adresuje `jak-aplikowac.md`, nie deklaracja wpisana do CV.

## Wyjście (3 pliki w katalogu roboczym)
- `cv-dopasowane.html` — zawartość pola `cv_html` bez zmian (wejście pod PDF/ATS).
- `uzasadnienie-zmian.md` — pole `uzasadnienie_zmian` przepisane czytelnie po polsku (co zmieniono i dlaczego).
- `cv-dopasowane.md` — wierny podgląd `cv_html` w markdown (dla człowieka; bez zmian treści).

## Poza zakresem
- Nie pisze listu (→ `cv-napisz-list`) ani nie weryfikuje (→ `cv-zweryfikuj`).
