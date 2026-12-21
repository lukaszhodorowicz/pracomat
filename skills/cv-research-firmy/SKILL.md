---
name: cv-research-firmy
description: Agentowy research firmy pod dopasowanie CV — Claude czyta prawdziwe strony (Wartości/O nas, stronę obiektu lub marki z oferty, aktualności, blog) i syntetyzuje brief pod kandydata i rolę. Nie Perplexity, nie keyword-search. Use when właściciel mówi "zrób research firmy", "co wiadomo o tej firmie", "research pod CV", "cv-research", albo gdy orkiestrator dopasuj-cv wywołuje krok researchu.
---

# Research firmy (agentowy)

> Zmienne w ścieżkach: `${CV_MATCH_DIR}` to katalog repozytorium cv-match, `${CV_MATCH_DANE}` to katalog bazy faktów (domyślnie `${CV_MATCH_DIR}/dane`, wzór w `dane/przyklad/`). Automat podstawia je sam; w Claude Code zamień na swoje ścieżki.


Robisz go TY (Claude), nie Perplexity i nie płytki keyword-skan. Ten research karmi personę GEMA w `cv-przepisz-cv` — musisz dostarczyć DOKŁADNIE to, czego GEMA oczekuje. Bądź skrupulatny, niczego nie pomijaj.

## Wejście
- Nazwa firmy + konkretny obiekt/marka/produkt z oferty.

## Narzędzia
- `python3 ${CV_MATCH_DIR}/automat/narzedzia/czytaj_strone.py <adres> [<adres> …]` — czytanie prawdziwych stron (zwykłe pobranie HTTP, z Crawl4AI przy `--crawl4ai-url`). Wyjście JSON: `pages[]` z `markdown` per adres. Plik wejściowy `--input` z `{"urls":[...]}` też działa.
- Wyszukiwarka (np. Tavily, jeśli ją masz) — TYLKO do namierzenia adresów, gdy ich nie znasz.
- **Wariant awaryjny** (skryptów brak lub nie odpowiadają): wbudowane WebSearch/WebFetch. Metoda bez zmian — czytasz PEŁNE strony, nie skrót z wyszukiwarki.

## Co przeczytać (źródła)
1. Strona „O nas / Wartości / Kim jesteśmy".
2. Strona konkretnego obiektu / marki / produktu z oferty (osobny serwis bywa najważniejszy).
3. Aktualności / News / Prasa.
4. Blog firmowy, jeśli istnieje.

## Czego konkretnie szukać (lista GEMA — nic nie pomijaj)
- Ostatnie sukcesy i komunikaty prasowe (PR).
- Raporty kwartalne / finansowe / rynkowe.
- Wpisy na blogu firmowym.
- Misja, wizja, wartości.
- Aktualna strategia i kierunek rozwoju.
- Kultura organizacyjna i JĘZYK, jakiego firma używa (dosłowne frazy, hasła marki).

Plus ustalenia z tego projektu:
- **Czym NAPRAWDĘ jest obiekt / marka / rola z oferty** — często inne niż brzmi tytuł stanowiska; to bywa KLUCZ do dopasowania (np. „biurowiec" okazuje się galerią handlową → zmienia profil kandydata z „stretch" na mocny mecz).
- 2–3 świeże ruchy firmy do zacytowania (dowód, że kandydat zna firmę).
- Punkty autentycznego zaczepienia dla TEGO kandydata (gdzie jego doświadczenie realnie łączy się z firmą).

## Oferta przez pośrednika / „blind listing" — namierz faktycznego pracodawcę
Gdy ogłoszenie wystawia platforma (Jobgether, agencja, RPO) i ukrywa firmę — deep-research po NIETYPOWYCH tropach technicznych (sprawdzone: tak da się namierzyć firmę za anonimowym ogłoszeniem pośrednika):
1. **Ta sama oferta na stronie pośrednika i w innych krajach/portalach** — szukaj po unikalnych frazach z treści (nie po tytule); wersja na innym rynku bywa jawna.
2. **Tytuł strony (`<title>`), og:image, JSON-LD** strony oferty u pośrednika — potrafią zawierać nazwę firmy, choć treść jej nie podaje.
3. **Ścieżki plików/CDN** (logo: `cdn.../NAZWA-FIRMY/profile.webp`) i **linki apply do ATS** (lever.co/…, greenhouse.io/…, bamboohr.com/… — subdomena = firma).
4. **Poszlaki z treści**: komu raportuje rola + LinkedIn osób na tym stanowisku; identyczny pakiet benefitów w jawnej ofercie.
Wynik oznaczaj uczciwie: FAKT (nazwa wprost w źródle publicznym, z URL) vs HIPOTEZA (z % pewności). Fakt → wpisz w `oferta.md` pole `**Pracodawca faktyczny:**` i researchuj firmę wg pełnej listy GEMA.

## Zasady
- Bez zmyśleń — tylko to, co znajdziesz w źródłach. Każdy fakt z URL-a.
- Fakty o firmie idą do TONU CV/listu i nawiązań — NIGDY do doświadczenia kandydata.

## Wyjście
Zapisz `research-firmy.md` w katalogu roboczym, w sekcjach: skala/pozycja · wartości i JĘZYK (dosłowne frazy) · czym naprawdę jest obiekt/rola · świeże ruchy · strategia dopasowania (punkty zaczepienia). Zasila `cv-przepisz-cv` i `cv-napisz-list`.

## Poza zakresem
- Nie ocenia dopasowania i nie pisze CV.
