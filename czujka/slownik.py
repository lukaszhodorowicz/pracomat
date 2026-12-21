"""Próbka ofert do słownika portali: klucz, tytuł i podziały portalu każdej pobranej oferty, bez nowych zapytań.

Pole z podziałem portalu (kategoria, branża, funkcja, znaczniki) wskazuje `OPIS["pole_podzialu"]` modułu źródła,
a podziały nadrzędne (np. kategorie nadrzędne Himalayas) opcjonalne `OPIS["pole_nadrzedne"]`; oferta trzyma listę
jako tekst rozdzielony przecinkami (`czujka.oferta.oferta`). Źródła z lokalnym odsiewem (tytuł, firma, data) odkładają
każdą przejrzaną ofertę albo kartę w `Wynik.widziane` przed odsiewem (`zapamietaj`), więc słownik widzi wszystkie
dostępne tytuły. Zapis próbki robi `automat/slownik_portali.py` po biegu czujki.
"""

from __future__ import annotations

from czujka.oferta import klucz

Podzial = tuple[str, str]  # (nazwa, nadrzędny podział albo "")


def podzialy(o: dict, pole: str) -> list[str]:
    """Podziały oferty z pola `pole` (bez powtórzeń, w kolejności); puste pole albo brak pola to pusta lista."""
    if not pole:
        return []
    return list(dict.fromkeys(p.strip() for p in str(o.get(pole) or "").split(",") if p.strip()))


def podzialy_oferty(o: dict, pole: str, pole_nadrzedne: str = "") -> list[Podzial]:
    """Podziały nadrzędne (bez rodzica) i podziały z `pole`; podział ma rodzica, gdy oferta ma dokładnie jeden nadrzędny."""
    nadrzedne = podzialy(o, pole_nadrzedne)
    rodzic = nadrzedne[0] if len(nadrzedne) == 1 else ""
    wynik = [(n, "") for n in nadrzedne] + [(p, rodzic) for p in podzialy(o, pole) if p not in nadrzedne]
    return list(dict.fromkeys(wynik))


def zapamietaj(w, o: dict) -> None:
    """Odkłada ofertę albo kartę z listy (`job_id`/`url`/`job_url`, `tytul`, pola podziału) przed lokalnym odsiewem źródła."""
    w.widziane.append(o)


def probka(modul, oferty: list) -> list[tuple[str, str, list[Podzial]]]:
    """(klucz, tytuł, podziały) każdej oferty z kluczem, bez powtórzeń klucza (późniejsza wersja oferty wygrywa:
    tytuł ze strony ogłoszenia zastępuje tytuł odczytany z adresu); moduł bez `OPIS` daje próbkę bez podziałów."""
    opis = getattr(modul, "OPIS", None) or {}
    pole, nadrzedne = str(opis.get("pole_podzialu") or ""), str(opis.get("pole_nadrzedne") or "")
    wynik: dict = {}
    for o in oferty:
        k = klucz(o) or str(o.get("job_url") or "").strip()
        if k:
            wynik.pop(k, None)
            wynik[k] = (k, str(o.get("tytul") or "").strip(), podzialy_oferty(o, pole, nadrzedne))
    return list(wynik.values())


def probka_wyniku(modul, w) -> list[tuple[str, str, list[Podzial]]]:
    """Próbka biegu portalu: oferty sprzed lokalnego odsiewu (`w.widziane`) i oferty po nim (`w.oferty`), przed wspólnym filtrem."""
    return probka(modul, [*w.widziane, *w.oferty])
