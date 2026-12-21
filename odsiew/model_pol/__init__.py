"""Lokalny model odczytu pól ofert (NuExtract3 na serwerze llama.cpp): skład zapytania, klient HTTP i odczyt odpowiedzi.

`zapytanie` składa tekst trybu „structured” tak jak oficjalny szablon rozmowy modelu, `klient` wysyła go do `/completion`
pod adres z `[model_pol]` w modele.toml, `odczyt` wyciąga JSON, zakresy wartości pól i pewność pól z prawdopodobieństw tokenów.
Model lokalny jest obowiązkową częścią systemu (D-2026-12-13-05): nie ma wariantu bez modelu ani drogi zastępczej.
"""
