"""rocketjobs.pl: ten sam silnik co justjoin.it (API kandydata pod rocketjobs.pl), mniej stron."""

from __future__ import annotations

from czujka.zrodla.justjoin import silnik

# Jak szuka portal (słownik portali, `automat/slownik_portali.py`): jedno miejsce opisu przy module źródła.
OPIS = {
    "sposob": "bez_wyszukiwania",
    "jezyk": "pl",
    "zdalna": False,
    "pole_podzialu": "job_function",
    "lista_podzialow": "lista kategorii ze strony głównej (rocketjobs.pl)",
    "opis": "Ten sam silnik co justjoin.it: najnowsze oferty bez frazy, odsiew wspólnym filtrem agregatorów. Oferta niesie kategorię portalu.",
}


def zbierz(k):
    return silnik(k, "rocketjobs", "rocketjobs.pl", "https://rocketjobs.pl/oferta-pracy/{slug}", int(k.ust["max_stron"]), k.ust["okno_h"])
