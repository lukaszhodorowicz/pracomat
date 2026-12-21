"""Tekst zapytania trybu „structured” modelu NuExtract3, złożony w czystym Pythonie (bez jinja2).

Kształt jest znak w znak taki, jaki daje oficjalny szablon rozmowy modelu (karta numind/NuExtract3-GGUF) przy
`enable_thinking=False`, `instructions=None` i `add_generation_prompt=True`, z przykładami w roli „developer”
i ogłoszeniem w roli „user” (D-2026-12-13-08: zapytanie dokładnie jak w prototypie). Serwer llama.cpp zamienia rolę
„developer” na „system”, dlatego tekst składamy sami i wysyłamy do `/completion`.

Dwie osobliwości szablonu są zachowane celowo, bo zmieniają zapytanie, a z nim wynik modelu:
(a) tekst zaczyna się od dwóch znaków nowej linii przed `<|im_start|>user` (puste linie bloków szablonu);
(b) nie ma znacznika `【examples_end】`: szablon wypisuje go tylko wtedy, gdy ostatnią wiadomością jest przykład,
a ostatnią wiadomością jest ogłoszenie. Bez tych dwóch cech zgodność z szablonem spada do zera.

Funkcje przyjmują szablon pól i przykłady jako parametry: korzysta z nich odsiew (sześć pól) i krok wymogów (17 pól).
"""

import json

ZNACZNIK_DOKUMENTU = "【document_start】\n"


def _json(wartosc):
    return json.dumps(wartosc, ensure_ascii=False, indent=4)


def przedrostek(szablon, przyklady=()):
    """Wspólny początek zapytania wszystkich ofert biegu, do `【document_start】\\n` włącznie (wysyła go rozgrzewka).

    `szablon` to słownik pól, `przyklady` to lista par `(wejscie, wyjscie)`: tekst ogłoszenia i oczekiwany słownik.
    """
    czesci = ["\n\n<|im_start|>user\n【task】structured\n【template_start】", _json(szablon), "【template_end】\n"]
    if przyklady:
        czesci.append("【examples_start】\n")
        for wejscie, wyjscie in przyklady:
            czesci += ["【example_input_start】", wejscie.strip(), "【example_input_end】\n",
                       "【example_output_start】", _json(wyjscie).strip(), "【example_output_end】\n"]
    czesci.append(ZNACZNIK_DOKUMENTU)
    return "".join(czesci)


def zapytanie(szablon, przyklady, dokument):
    """Pełny tekst zapytania dla jednego ogłoszenia: przedrostek, dokument i początek odpowiedzi asystenta bez myślenia."""
    return (przedrostek(szablon, przyklady) + dokument.strip()
            + "\n【document_end】<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n")
