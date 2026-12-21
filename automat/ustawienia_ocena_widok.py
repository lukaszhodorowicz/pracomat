"""Karty Poziom samodzielności oraz Limity i jakość CV."""

from html import escape

from automat import rama
from automat import ustawienia_kontrolki as ctl
from automat import ustawienia_podpowiedzi as upod
from automat import ustawienia_schemat as us
from automat.ustawienia_widok_cz2 import _grupa_inline

PROG = "potok.prog_oceny"
POLA_JAKOSCI = (
    (PROG, "Próg oceny dopasowania", ()),
    ("potok.max_stron_cv", "Liczba stron CV", tuple(enumerate(("1 strona", "2 strony", "3 strony", "4 strony", "5 stron"), 1))),
    ("potok.rundy_poprawek", "Rundy poprawek po kontroli", tuple(enumerate(("0 (bez poprawek)", "1 runda", "2 rundy", "3 rundy")))),
    ("potok.uklad_pdf", "Układ graficzny PDF", ()),
)


def karta(tytul, wnetrze, opis):
    tip = rama.atrybuty_podpowiedzi(opis, kotwica=".ust-sec-h2")
    return (
        f'<section class="cv-card ust-card ust-ocena-card"><h3 class="ust-sec-h2"{tip}>'
        f'{escape(tytul)}{rama.ikona_podpowiedzi()}</h3>{wnetrze}</section>'
    )


def karty(wez, dane, wprowadzone, bledy):
    html = ""
    tytuly_poziomow = {
        "Szukam i pokazuję": "Tylko propozycje ofert",
        "Piszę CV sam": "Szkice CV do akceptacji",
        "Wysyłam sam": "Wysyłka bez udziału człowieka",
    }
    if k := wez("poziom"):
        pole = ctl.poziom_kafle(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""))
        kafle = upod.poziom_kafle(pole, k.opis)
        for stary, nowy in tytuly_poziomow.items():
            kafle = kafle.replace(f"<span>{stary}</span>", f"<span>{nowy}</span>")
        html += karta("Poziom samodzielności", kafle, k.opis)
    wiersze = []
    if k := wez("limit_cv_dziennie"):
        wiersze.append(ctl.stepper_liczba(
            k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""),
            etykieta="Dzienny limit CV", jednostka="CV / dzień",
            podpowiedz="Maksymalna liczba nowych CV przygotowywanych przez automat w ciągu dnia.",
        ))
    if k := wez("potok.alarm_kroku_min"):
        wiersze.append(ctl.stepper_liczba(
            k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""),
            etykieta=k.etykieta, jednostka="min", podpowiedz=k.opis,
        ))
    for nazwa, tytul, opcje in POLA_JAKOSCI:
        if not (k := wez(nazwa)):
            continue
        wartosc = us.obecna(k, dane[k.plik])
        # Starsze konfiguracje mogą zawierać dowolny próg z zakresu 0–100.
        if nazwa == PROG:
            opcje = k.opcje
        wybrany = (ctl.teksty(k, wartosc, wprowadzone) or [""])[-1]
        if opcje and wybrany.isdigit() and int(wybrany) not in dict(opcje):
            opcje += ((int(wybrany), f"{wybrany}%"),)
        tagi = {k.domyslna: "Domyślny"} if nazwa == PROG else {"ats": "Zalecany"} if nazwa == "potok.uklad_pdf" else None
        opis = "Docelowa objętość pliku PDF w formacie A4 (1–5 stron)." if nazwa == "potok.max_stron_cv" else k.opis
        tip = rama.atrybuty_podpowiedzi(opis, kotwica=".control-label")
        wiersze.append(
            f'<div class="control-row"{tip}><span class="control-label">{escape(tytul)}'
            f'{rama.ikona_podpowiedzi() if opis else ""}</span>'
            + _grupa_inline(k, wartosc, wprowadzone, bledy.get(nazwa, ""), tytul, opcje_dozwolone=opcje or None, bez_pustej=True, tagi=tagi)
            + "</div>"
        )
    if wiersze:
        html += karta("Limity i jakość CV", f'<div class="control-rows">{"".join(wiersze)}</div>',
                      "Kontroluj liczbę przygotowywanych dokumentów i sposób tworzenia CV.")
    return html
