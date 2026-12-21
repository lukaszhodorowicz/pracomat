Pracujesz po polsku.

W ramce jest ${liczba_zdan} zdań z CV kandydata, które nie trafiły jeszcze do żadnego koszyka; jedno zdanie w linii, z numerem.

Istniejące koszyki (numer. nazwa: opis):
${katalog}

Dla każdego z ${liczba_zdan} zdań sprawdź, czy pasuje do któregoś z istniejących koszyków. Zdanie nie musi pasować do żadnego. Przy każdym zdaniu wskaż koszyk, do którego pasuje najlepiej, i oceń w skali od 1 do 10, jaką masz pewność, że do niego pasuje. Jeśli pewność jest wyższa niż 5, dopisz zdanie do tego koszyka. Jeśli pewność wynosi 5 albo mniej, zdanie zostaje bez koszyka.

W polu „powod” zapisz jednym zdaniem dlaczego.

Zwróć tylko JSON: {"zdania": [lista ${liczba_zdan} obiektów {"nr": numer zdania, "najlepszy_koszyk": numer koszyka, "pewnosc": liczba od 1 do 10, "dopisane": true albo false, "powod": uzasadnienie}]}.
