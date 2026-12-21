"""Przycisk migracji starszych list firm do edytowalnych filtrów konta."""

from html import escape

from automat import firmy_konta, ustawienia_schemat as us, ustawienia_zapis as uz

AKCJA = "importuj_firmy"
ZAKLADKI = {"filtry": "C", "odsiew": "O"}


def formularz(w, adres, dane, czasy):
    litera = ZAKLADKI.get(adres)
    if litera not in dane:
        return ""
    konfiguracja = dane[litera]
    if litera == "C":
        jest_lista = (konfiguracja.get("firmy_blokowane") or {}).get("plik")
    else:
        jest_lista = (konfiguracja.get("sciezki") or {}).get("firmy_blokowane")
    if not jest_lista:
        return ""
    return (
        f'<form method="post" action="ustawienia/{adres}" class="cv-card ust-card">'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        f'<input type="hidden" name="mt.{litera}" value="{czasy[litera]}">'
        f'<button type="submit" class="btn" name="{AKCJA}" value="1">'
        'Przenieś starszą listę firm do filtrów konta</button></form>'
    )


def obsluz(w, adres, pola, odpowiedz):
    litera = ZAKLADKI.get(adres)
    if litera is None:
        return odpowiedz(400, "Import listy firm jest dostępny w filtrach.")
    sciezka = us.sciezki_plikow(w.kon)[litera]
    try:
        czas = int(pola[f"mt.{litera}"][-1])
        dane, _ = us.wczytaj(sciezka)
        zmiany = firmy_konta.importuj(dane, litera)
        if zmiany:
            uz.zapisz_wiele({litera: sciezka}, {litera: zmiany}, {litera: czas})
    except uz.KonfliktCzasu:
        return odpowiedz(409, "Ustawienia zmieniły się podczas importu. Odśwież formularz.")
    except (OSError, ValueError, KeyError, TypeError, us.BladPliku, uz.BladZapisu):
        return odpowiedz(400, "Nie udało się odczytać i przenieść starszej listy firm.")
    return odpowiedz(303, location=f"/{w.token}/ustawienia/{adres}?zapisano=1")
