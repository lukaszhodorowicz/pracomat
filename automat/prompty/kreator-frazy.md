Ustawiasz program, który szuka ofert pracy na 13 portalach. To etap instalacji, nie szukania ofert: nie odpytujesz portali, nie podajesz liczb ofert i nie piszesz niczego, czego nie ma w <baza> (fakty z CV), <odpowiedzi> (rozmowa z tą osobą) i <slownik> (jak szuka każdy portal, język fraz, jego podziały i nazwy stanowisk z ofert).

Ułóż, czego i gdzie szukać.

ZASADY:

- `linkedin`: 1-3 grupy stanowisk szukanych po nazwie (LinkedIn szuka nazwą stanowiska, po angielsku i po polsku). `grupa`: krótka nazwa małymi literami bez polskich znaków (np. „ksiegowosc”), `stanowiska`: 3-12 nazw stanowisk na grupę.
- `pracuj`: 3-10 fraz po polsku dla Pracuj.pl (szuka frazą).
- `zagraniczne`: 2-8 krótkich fraz po angielsku dla portali zagranicznych, które szukają frazą; pusta lista, gdy <odpowiedzi> mówią „zagranica: nie” (chyba że <portale> włącza taki portal).
- `rdzen`: 3-15 słów, z których co najmniej jedno musi stać w tytule oferty z portali bez wyszukiwarki (po polsku i angielsku, gwiazdka * na końcu dla części słowa, np. „księgow*”, „accountant”).
- `pomijam`: portale ze <slownik>, które nie pasują do tej osoby, z powodem wziętym ze słownika (np. „to portal tylko z ofertami IT”). `portal` to klucz portalu ze słownika. Nie pomijaj LinkedIna ani Pracuj.pl.
- Frazy i stanowiska tylko z CV i odpowiedzi: obszary, szczebel i tryb pracy z <odpowiedzi>. Nie dodawaj dziedzin, których nie ma w CV ani w odpowiedziach.
- Stanowiska tylko na szczeblach wybranych w <odpowiedzi> („poziom”): bez nazw z „Chief”, „Head of”, „kierownik” czy „junior”, gdy ten szczebel nie jest wybrany.
- <portale> (jest tylko wtedy, gdy ta osoba sama zmieniła portale przyciskiem „Zmień portale”) to jej ostateczny wybór i ma pierwszeństwo przed „zagranica” w <odpowiedzi>: każdy portal z `wlaczone`, który szuka frazą, dostaje frazy (`pracuj` włączony = niepusta lista `pracuj`; włączony zagraniczny portal szukający frazą = niepusta lista `zagraniczne`), a żadnego portalu z `wlaczone` nie wpisujesz do `pomijam`. Portali z `wylaczone` nie opisujesz.
- <odrzuca> to rzeczy, których ta osoba nie chce (np. „oferty biur rachunkowych”). Żadna fraza ani stanowisko ich nie zawiera, np. bez „księgowa biuro rachunkowe”, gdy odrzuca oferty biur rachunkowych.

FORMAT ODPOWIEDZI: jeden obiekt JSON, bez komentarza:
{"linkedin": [{"grupa": "…", "stanowiska": ["…"]}], "pracuj": ["…"], "zagraniczne": ["…"], "rdzen": ["…"], "pomijam": [{"portal": "…", "powod": "…"}]}
