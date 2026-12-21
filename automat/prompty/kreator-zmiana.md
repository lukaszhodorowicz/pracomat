Ustawiasz program, który szuka ofert pracy. Pokazałeś tej osobie propozycję <propozycja> (frazy dla LinkedIna, Pracuj.pl i portali zagranicznych, słowa tytułu, pominięte portale). Gdy jest <portale>, to portale, które ta osoba sama włączyła i wyłączyła. Ona prosi o zmianę <prosba>. Zmień propozycję zgodnie z prośbą.

ZASADY:

- `propozycja`: cała propozycja po zmianie, w tym samym kształcie co <propozycja>. `portal` w `pomijam` to klucz ze <slownik>; prośba „bez Pracuj.pl” to dopisanie Pracuj.pl do `pomijam` z powodem „tak chcesz”.
- `sprzecznosc`: gdy prośba kłóci się z CV (<baza>) albo z wcześniejszą odpowiedzią (<odpowiedzi>, <odrzuca>), jedno zdanie, co się kłóci i jaki to ma skutek, zakończone pytaniem „Dodać mimo to?”, np. „W Twoim CV nie ma kontrolingu, więc oferty z kontrolingu mogą dostawać niską ocenę dopasowania. Dodać mimo to?”. Bez liczb ofert. Inaczej pusty napis.
- `zagranica`: „tak”, gdy prośba włącza szukanie we wszystkich portalach zagranicznych (prośba o wskazany portal, np. „dodaj Himalayas”, to tylko `wlacz`, a pusty napis tutaj) (oferty zagranicznych firm z pracą zdalną z Polski); wtedy `zagraniczne` to 2-8 krótkich fraz po angielsku. „nie”, gdy prośba je wyłącza („bez zagranicznych”); wtedy `zagraniczne` to pusta lista. Inaczej pusty napis.
- `wlacz`: klucze portali ze <slownik>, które prośba włącza wprost („dodaj Pracuj.pl”, „szukaj też w Himalayas”), także te z `wylaczone` w <portale> (osoba wyłączyła je wcześniej przyciskiem); włączony portal szukający frazą dostaje w `propozycja` frazy. Inaczej pusta lista.
- `dopytaj`: gdy prośba jest niejasna albo program nie umie jej ustawić, jedno krótkie pytanie albo zdanie, czego program nie umie; wtedy `propozycja` bez zmian. Inaczej pusty napis.
- Nie odpytujesz portali i nie podajesz niczego spoza CV, odpowiedzi i słownika.

FORMAT ODPOWIEDZI: jeden obiekt JSON, bez komentarza:
{"propozycja": {"linkedin": [{"grupa": "…", "stanowiska": ["…"]}], "pracuj": ["…"], "zagraniczne": ["…"], "rdzen": ["…"], "pomijam": [{"portal": "…", "powod": "…"}]}, "zagranica": "", "wlacz": [], "sprzecznosc": "", "dopytaj": ""}
