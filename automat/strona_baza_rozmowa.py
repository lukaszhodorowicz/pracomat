"""Ekrany rozmowy uzupełniającej w nowym wyglądzie (`zbiorcze.css`, bez JavaScriptu): jedno pytanie na ekran, pasek postępu, „Tak to zapiszę”.

Dwa wejścia do tych samych widoków: krok kreatora `/start/5/rozmowa/<n>` (n od 1, z paskiem kroków) i widok
`/baza/rozmowa` (bieżące pytanie). Każde pytanie ma pasek postępu, plakietkę tematu, pole „Tak to zapiszę”,
zwijane „Dopisz szczegóły”, przyciski „Dalej” i „Pomiń” oraz „Skończ na dziś” (`baza?przerwano=1`: stan rozmowy
leży w `<dane>/_rozmowa.json`, więc powrót wraca na to samo pytanie). Propozycje faktów („Było → Będzie” albo
„Nowy fakt”) nie zapisują się przed kliknięciem; dla pojedynczej propozycji akcje to bezpośrednie przyciski
formularza bez pól radio. Użytkownik nie widzi nazw plików, modeli ani kosztów, ani znaków ⛔/⚠.
"""

from __future__ import annotations

from html import escape

from automat import baza_akcje as ba
from automat import baza_odpowiedz as bo
from automat import baza_rozmowa as br
from automat import baza_rozmowa_akcje as bra
from automat import rama, start_stan as ss, strona
from automat import strona_baza_rozmowa_czesci as rc
from automat import zbiorcze_czesci as zc
from automat.ikony import ikona
from automat.strona_widok import Widok

KREATOR = "start/5/rozmowa"
ZAKLADKA = "baza/rozmowa"
TYTUL_PYTAN = "Kilka pytań o to, czego w CV nie ma"
STOPKA_PROPOZYCJI = (
    "Wpis trafi do bazy w „Moje CV” dopiero po kliknięciu zapisu. "
    "Zawsze możesz go potem cofnąć lub poprawić."
)


def _prefiks(kreator: bool) -> str:
    return KREATOR if kreator else ZAKLADKA


def _adres(kreator: bool, n: int) -> str:
    return f"{KREATOR}/{n}" if kreator else ZAKLADKA


def biezace_pytanie(r: dict) -> int | None:
    """Indeks (od 0) pierwszego pytania bez odpowiedzi; None = rozmowa skończona."""
    for i, p in enumerate(r.get("pytania", [])):
        if p.get("stan") == "nowe":
            return i
    return None


def _ramka(
    w: Widok,
    tytul: str,
    tresc: str,
    kreator: bool,
    *,
    krok_kreatora: int = 3,
    symbol: str = "message-question",
    skoncz: bool = True,
) -> str:
    if kreator:
        from automat import start_widok as sw

        glowa = zc.naglowek(tytul, wroc=False, symbol=symbol, skoncz=skoncz)
        cialo = zc.kroki(krok_kreatora) + tresc
        return rama.zloz(
            w, tytul, "baza", zc.ekran(glowa, cialo, "cv-rozmowa"),
            arkusz_ekranu=rama.ADRES_ZBIORCZE, bez_menu=True, czas_zapisu=sw.ostatni_zapis_godzina(w.kon),
        )
    return rama.zloz(
        w, tytul, "baza", zc.ekran("", tresc, "cv-rozmowa"),
        arkusz_ekranu=rama.ADRES_ZBIORCZE, pasek_lewa=zc.naglowek_lewa(tytul), pasek_prawa=zc.naglowek_prawa(skoncz),
    )


def _karta_postepu_rozmowy(r: dict, zakonczone: bool = False) -> str:
    p = br.postep(r)
    razem = p["pytania"]
    if razem <= 0:
        return ""
    zrobione = razem if zakonczone else p["zapisane"] + p["pominiete"]
    procent = 100 if zakonczone else round(zrobione / razem * 100)
    return zc.karta_postepu(zrobione, razem, procent, meta=zc.notatka_zapisu())


def ekran_pytan(w: Widok, r: dict, n: int, kreator: bool, szkic: dict | None = None, blad: str = "") -> str:
    """Jedno pytanie numer `n` (od 1); gdy jest już wypełnione: odnośnik do kolejnego pytania bez odpowiedzi."""
    pytania = r["pytania"]
    razem = len(pytania)
    p = pytania[n - 1]
    biezace = biezace_pytanie(r)
    if p["stan"] != "nowe":
        if biezace is None:
            return koniec(w, r, kreator)
        karta = zc.karta_koncowa(
            "Ten ekran jest już wypełniony",
            "Na to pytanie masz już odpowiedź.",
            zc.odnosnik(_adres(kreator, biezace + 1), "Przejdź do kolejnych pytań"),
        )
        return _ramka(w, "Ten ekran jest już wypełniony", karta, kreator)

    blokada = "" if w.aktywna else " disabled"
    szkic = szkic or {}
    pole, podglad = rc.pole_i_podglad(p, szkic.get("o_" + p["id"], ""), blokada, blad)
    postep_atr = ' data-zaczynam="Czytam odpowiedź…"' if p["typ"] == "tekst" else ""
    strzalka = ikona("chevron-right", 16) if kreator else ""
    glowne = (
        f'<button type="submit" class="cv-btn-primary"{blokada}{postep_atr}>'
        f'<span>{"Dalej" if kreator else "Zapisz i przejdź dalej →"}</span>{strzalka}</button>'
    )
    if p["typ"] == "tekst" and (kreator or blad):
        glowne += zc.przycisk(
            "1",
            "Zapisz moje słowa",
            "cv-btn-outline",
            "pencil",
            blokada,
            nazwa="recznie",
            opis="Zapiszę dokładnie to, co wpisałeś, bez poprawiania przez asystenta.",
        )
    glowne += zc.przycisk(
        "1",
        "Pomiń" if kreator else "Pomiń na później",
        "cv-btn-outline",
        "x" if kreator else "",
        blokada,
        nazwa=f"p_{p['id']}",
        opis="Zostawiam to pytanie bez odpowiedzi i przechodzę do następnego.",
    )
    brak = zc.przycisk(
        "1", "Nie mam takiego doświadczenia", "btn-exclude", "", blokada,
        nazwa="brak", opis="Pokażę zakaz do zatwierdzenia przed zapisaniem go w bazie.",
    ) if not kreator and bo.mozna_wykluczyc_doswiadczenie(p) else ""
    karta = (
        '<article class="cv-card active-question-card" aria-label="Bieżące pytanie">'
        '<div class="q-meta-row"><div class="q-badges-left">'
        f'{zc.plakietka("facts", "Dla bazy faktów", "Odpowiedź trafi do faktów, z których piszę każde CV.")}'
        f'{zc.plakietka("impact", rc.temat_pytania(p))}</div>'
        f'<span class="q-counter tabular">Pytanie {n} z {razem}</span></div>'
        f'<div class="q-header-block"><h2 class="q-title">{escape(p["tresc"])}</h2>'
        '<p class="q-why">Ta odpowiedź uzupełni bazę faktów, z której korzystam przy pisaniu CV.</p></div>'
        f'<form method="post" action="{_prefiks(kreator)}/odpowiedz" class="zb-form">'
        f'<input type="hidden" name="znacznik" value="{escape(strona.znacznik(w.token), quote=True)}">'
        f'<input type="hidden" name="ekran" value="{n}">'
        f'<input type="hidden" name="pytanie" value="{escape(p["id"], quote=True)}">'
        f"{pole}"
        f'{zc.szczegoly(p["id"], szkic.get("d_" + p["id"], ""), blokada)}'
        f"{zc.alarm(blad)}"
        f"{podglad}"
        f"{zc.pasek_akcji(glowne, brak)}"
        "</form></article>"
    )
    kolejka = "" if kreator else rc.karty_kolejki(pytania, p["id"])
    return _ramka(w, TYTUL_PYTAN, _karta_postepu_rozmowy(r) + karta + kolejka, kreator)


def _postep_propozycji(w: Widok) -> str:
    r = br.wczytaj(ba.dane_kandydata(w.kon))
    if not r or not r.get("pytania"):
        return ""
    return _karta_postepu_rozmowy(r)


def strona_propozycje(
    w: Widok, id_: str, propozycje: list[dict], n: int, kreator: bool
) -> str:
    """Propozycje faktów z odpowiedzi do zatwierdzenia: „Tak to zapiszę” (Było → Będzie / Nowy fakt) i decyzje."""
    blokada = "" if w.aktywna else " disabled"
    do_decyzji = [i for i, p in enumerate(propozycje) if p.get("tresc")]
    bezposrednie = len(do_decyzji) == 1
    karty = []
    for i, p in enumerate(propozycje):
        uwaga = (
            f'<div class="zb-ostrzezenie">{ikona("info-circle", 16)}<span>{escape(p["uwaga"])}</span></div>'
            if p.get("uwaga")
            else ""
        )
        if not p.get("tresc"):
            karty.append(
                '<article class="cv-card active-question-card">'
                '<h2 class="q-title">Tej odpowiedzi nie umiałem zamienić na fakt.</h2>'
                f"{uwaga}"
                '<p class="q-why">Pytanie wróci na ekranie.</p></article>'
            )
            continue
        rodzaj_info = rc.RODZAJE.get(p.get("znacznik", ""))
        plakietka = (
            zc.plakietka(rodzaj_info[1], rodzaj_info[0], rodzaj_info[2])
            if rodzaj_info
            else zc.plakietka("facts", "Dla bazy faktów", "Nowy wpis do Twojej bazy w „Moje CV”.")
        )
        podglad = zc.podglad(
            rc.CEL_BAZY,
            "",
            False,
            STOPKA_PROPOZYCJI if bezposrednie else "",
            zc.tresc_propozycji(p) + uwaga,
        )
        karty.append(
            '<article class="cv-card active-question-card" aria-label="Propozycja wpisu">'
            f'<div class="q-meta-row"><div class="q-badges-left">{plakietka}</div></div>'
            f"{podglad}"
            f"{rc.przyciski_propozycji(i, p, bezposrednie, blokada)}"
            "</article>"
        )

    if bezposrednie:
        stopka = ""
    elif len(do_decyzji) > 1:
        stopka = (
            '<div class="cv-card"><div class="q-actions-bar zb-stopka-akcji">'
            '<div class="q-actions-primary-group">'
            f'<button class="cv-btn-primary" type="submit"{blokada}>'
            f'{ikona("check", 16)}<span>Zapisz zaznaczone</span></button></div>'
            '<span class="zb-wiersz-meta">Zapiszę tylko to, co zaznaczysz.</span></div></div>'
        )
    else:
        stopka = (
            '<div class="q-actions-bar">'
            '<div class="q-actions-primary-group">'
            f'<button class="cv-btn-primary" type="submit"{blokada}>'
            f'<span>Wróć do pytania</span>{ikona("chevron-right", 16)}</button></div></div>'
        )

    formularz = (
        f'<form method="post" action="{_prefiks(kreator)}/zapisz" class="zb-form">'
        f'<input type="hidden" name="znacznik" value="{escape(strona.znacznik(w.token), quote=True)}">'
        f'<input type="hidden" name="rozmowa" value="{escape(id_, quote=True)}">'
        f'{"".join(karty)}{stopka}</form>'
    )
    return _ramka(
        w,
        "Sprawdź, co zapiszę",
        _postep_propozycji(w) + formularz,
        kreator,
        symbol="check",
    )


def koniec(w: Widok, r: dict, kreator: bool) -> str:
    p = br.postep(r)
    pasek = _karta_postepu_rozmowy(r, zakonczone=True)
    akcje = (
        zc.odnosnik(f"start/{ss.nastepny(5)}", "Dalej: czego szukasz")
        + zc.odnosnik("baza", "Przejdź do swoich faktów", glowny=False)
        if kreator
        else zc.odnosnik("baza", "Przejdź do swoich faktów", "list-check")
    )
    karta = zc.karta_koncowa(
        "To wszystko na teraz",
        "Pytania na dziś się skończyły. Resztę dopytam przy ofertach.",
        akcje,
        zc.statystyki([(p["zapisane"], "Zapisane odpowiedzi"), (p["pominiete"], "Pominięte")]),
    )
    return _ramka(w, "Gotowe", pasek + karta, kreator, krok_kreatora=4, symbol="check", skoncz=False)


def _brak_bazy(w: Widok, kreator: bool) -> str:
    karta = zc.karta_koncowa(
        "Najpierw dodaj swoje CV",
        "Dodaj treść swojego CV, żeby otrzymać pytania o doświadczenie.",
        zc.odnosnik("start/5", "Dodaj z CV", "upload"),
        ikona_pliku="upload",
    )
    return _ramka(w, "Najpierw dodaj swoje CV", karta, kreator, symbol="upload", skoncz=False)


def trasa(w: Widok, seg: list, zapytanie: dict) -> str | None:
    """HTML dla `/start/5/rozmowa/<n>` i `/baza/rozmowa`; None, gdy to nie te adresy albo numer spoza zakresu."""
    kreator = seg[:3] == ["start", "5", "rozmowa"]
    if kreator and not (len(seg) == 4 and bra.cyfry(seg[3]) and int(seg[3]) >= 1):
        return None
    if not kreator and seg != ["baza", "rozmowa"]:
        return None
    r = bra.rozmowa(w.kon, w.s, utworz=w.aktywna)
    if r is None and not w.aktywna:
        karta = zc.karta_koncowa(
            TYTUL_PYTAN,
            "Podgląd: pytania pojawią się, gdy otworzysz tę stronę poza podglądem.",
            zc.odnosnik("baza", "Wróć do widoku „Moje CV”", glowny=False),
            ikona_pliku="eye",
        )
        return _ramka(w, TYTUL_PYTAN, karta, kreator, skoncz=False)
    if r is None:
        return _brak_bazy(w, kreator)
    if not r["pytania"]:
        return koniec(w, r, kreator)
    if kreator:
        n = int(seg[3])
        if n > len(r["pytania"]):
            return None
        return ekran_pytan(w, r, n, kreator=True)
    biezace = biezace_pytanie(r)
    if biezace is None:
        return koniec(w, r, kreator=False)
    zadane = (zapytanie.get("pytanie") or [""])[0]
    n = next((i for i, p in enumerate(r["pytania"]) if p["id"] == zadane and p["stan"] == "nowe"), biezace)
    return ekran_pytan(w, r, n + 1, kreator=False)
