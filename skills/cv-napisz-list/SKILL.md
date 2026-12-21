---
name: cv-napisz-list
description: Pisze list motywacyjny dopasowany do oferty, głosem persony GEMA (bezpośredni, bez języka AI) i w prostej polszczyźnie. Use when właściciel mówi "napisz list motywacyjny", "list do tej oferty", "cv-list", "list motywacyjny do CV", albo gdy orkiestrator dopasuj-cv wywołuje krok listu.
---

# Napisz list motywacyjny

## Wejście
- Oferta, dopasowane CV (`cv-dopasowane.md`), `research-firmy.md`.

## Procedura
1. Napisz krótki, konkretny list łączący mocne strony kandydata z tym, czego szuka firma — użyj researchu (język i wartości firmy).
2. Głos jak w GEMA: bezpośredni, pewny, partnerski; bez frazesów korporacyjnych i bez języka AI („podsumowując", „starannie przygotowane CV").
3. Trzymaj reguły prostej polszczyzny (skill `plain-language`).
4. Uczciwie zaadresuj luki merytoryczne (np. brak branży) — bez zmyślania doświadczenia.
5. **Nie deklaruj w imieniu kandydata** (relokacja, tryb pracy, dyspozycyjność, oczekiwania finansowe), jeśli użytkownik tego wprost nie potwierdził — lukę lokalizacji zostaw do rozmowy (`jak-aplikowac.md`). Gdy dwa wpisy w bazie faktów sobie przeczą, nie wybieraj po cichu jednego z nich — w trybie automatu zgłoś je w polu JSON `sprzecznosci_bazy: [{"temat", "wpis_a": {"plik", "linia", "tresc"}, "wpis_b": {"plik", "linia", "tresc"}}]`.

6. **Wersja krótka do wklejenia (D-2026-08-05-08).** Obok pełnego listu napisz wariant na 3–5 zdań, gotowy do wklejenia w pole formularza albo w treść e-maila. Struktura: kto jesteś i po co piszesz · jeden najmocniejszy dowód dopasowania do TEJ oferty (z liczbą) · jeden konkret o firmie z `research-firmy.md`, który pokazuje, że wiesz, dokąd piszesz · zdanie zamykające z prośbą o rozmowę. Bez nagłówka, bez zwrotu grzecznościowego na pół akapitu, bez powtarzania CV.
   Powód: część kanałów nie przyjmuje załącznika z listem, a rekruterzy często nie otwierają dodatkowych plików. Wersja krótka jest **dodatkiem**, nie zamiennikiem — pełny list zostaje, bo część ATS-ów go wymaga.

## Wyjście
Zapisz `list-motywacyjny.md` w katalogu roboczym — pełny list, a pod nim sekcja `## Wersja krótka (do wklejenia)`.
Treść wersji krótkiej przenieś także do `jak-aplikowac.md`, do pola odpowiadającego wiadomości do rekrutera.

## Poza zakresem
- Nie modyfikuje CV; opiera się na już przepisanym CV.
