# Szablon bazy faktów (zmyślony kandydat)

Wszystko tu jest zmyślone: Anna Wzorcowa nie istnieje, firmy i adresy też. Pliki pokazują kształt bazy faktów, którą czyta cv-match.

- `baza-nowa/00-rdzen/`, `10-umiejetnosci/`, `20-bank/` — fakty o kandydacie, jedna linia to jeden fakt z adnotacją źródła. Filtr faktów sprawdza każde zdanie CV i listu przeciw tym plikom.
- `cv-bazowe.md` — bazowe CV, z którego odsiew czyta profil kandydata (`[sciezki] cv` w `odsiew.toml`).

Własną bazę zrób tak: skopiuj ten katalog obok (np. `dane/moja-baza/`), zastąp treść swoimi faktami i wskaż go w `config/automat.toml` jako `[sciezki] dane`. Katalog `dane/` poza `dane/przyklad/` jest poza gitem, żeby dane osobowe nie trafiły do repozytorium.

W `00-rdzen/doswiadczenie.md` każdy nagłówek `## ` to jedna rola w postaci „<firma> · <od> – <do>” (trwająca: „<firma> · obecnie”); rola bez okresu zamyka poziom 2, dopóki nie dopiszesz dat. Fakty wspólne dla wielu ról (np. liczba pracodawców) trzymaj pod nagłówkiem `## Przekrojowe`: ta sekcja nie wymaga dat.

Znaczenie znaczników: zwykła linia to potwierdzony fakt, linia z ⛔ to zakaz (czego nie wolno napisać), linia z ⚠ to granica (co wolno tylko w opisanym zakresie).
