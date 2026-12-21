"""Kroki potoku, które piszą dokumenty (Opus): CV (krok 3), list (krok 4), odpowiedzi do formularza, poprawki.

Instrukcja: prompt GEMA `skills/cv-przepisz-cv/references/prompt-przepisz-cv.md` dosłownie z
rozstrzygnięciami z `cv-przepisz-cv/SKILL.md`, `cv-napisz-list/SKILL.md`, krok 6 `dopasuj-cv/SKILL.md`.
CV pisze Opus po przeczytaniu całej bazy faktów (`bin/baza_faktow.py`, baza nowa). Podgląd `.md`
zapisujemy przed `.html`, bo `bin/zrob-pdf.py` odmawia, gdy podgląd jest nowszy (lekcja z próby 04.11).
"""

from __future__ import annotations

import json

from automat.rozstrzygniecia_podobne import RODZAJ as PODOBNE_WPISY
from automat import poprawa_cv
from automat import dane_formularzy
from automat import cv_sklad, cv_tekst, obca_tresc as obca, ocena_pytania as op, rozstrzygniecia as roz, rozstrzygniecia_baza as rb, teczka
from automat.kroki_bramki import Zatrzymanie
from automat.kroki_modelu import _instrukcja, czytaj, katalog_danych, zapytaj_json
from automat.straznik_krokow import etap
from automat.rozstrzygniecia_historia import nastepny_nr

OBCE_PLIKI = ("oferta.md", "research-firmy.md", "ocena.md", "formularz.json", "pytania.md")  # powstały z obcej treści
PROMPT_CV = "skills/cv-przepisz-cv/references/prompt-przepisz-cv.md"
SKILL_CV = "skills/cv-przepisz-cv/SKILL.md"
SKILL_LIST = "skills/cv-napisz-list/SKILL.md"
JEZYK = (
    "Język dokumentu = język oferty i firmy (zasada filtra `cv-filtr-jezyka`): oferta po angielsku daje CV "
    "po angielsku, mimo zdania „Język: Polski” w szablonie promptu."
)
SPRZECZNOSC_BAZY_ZASADA = (
    "Gdy dwa wpisy w bazie faktów sobie przeczą, NIE wybieraj po cichu nowszego ani starszego wpisu — "
    'zgłoś je w opcjonalnym polu JSON `"sprzecznosci_bazy": [{"temat", "wpis_a": {"plik", "linia", "tresc"}, '
    '"wpis_b": {"plik", "linia", "tresc"}}]`.'
)


def _zastosuj_odpowiedzi_bazy(k, krok: str) -> None:
    """Przed pisaniem stosuje zapisane decyzje o bazie, także po starcie nowego biegu."""
    if otw := [r for r in roz.otwarte(k.kat, krok) if r.get("rodzaj") == PODOBNE_WPISY]:
        raise roz.OczekujeNaDecyzje(krok, len(otw))
    decyzje = [
        r for r in roz.rozstrzygniete(k.kat, krok, do_zastosowania=True)
        if r.get("rodzaj") in ("sprzecznosc_bazy", PODOBNE_WPISY)
    ]
    if decyzje:
        _, bledy = rb.zastosuj_sprzecznosci_bazy(k, decyzje)
        if bledy:
            raise Zatrzymanie("nie udało się zastosować rozstrzygnięcia", "; ".join(bledy))
        if otw := roz.otwarte(k.kat, krok, wstrzymuje=True):
            raise roz.OczekujeNaDecyzje(krok, len(otw))


def _zglos_sprzecznosci_bazy(k, krok: str, d: dict) -> None:
    """Gdy piszący zwrócił `sprzecznosci_bazy`, zawsze zapisuje rozstrzygnięcia A/B (DECYZJA, nigdy Zatrzymanie)."""
    lista = d.get("sprzecznosci_bazy")
    if not lista:
        return
    from automat.rozstrzygniecia_baza_zapis import _id_oferty

    istniejace = roz.wczytaj(k.kat)
    analiza = rb.analizuj_sprzecznosci_z_pisania(
        lista, krok=krok, dane=katalog_danych(k), istniejace=istniejace, start_nr=nastepny_nr(istniejace),
        oferta=_id_oferty(k),
    )
    if analiza["nowe"] or any(r.get("powiazane_pary") for r in istniejace):
        roz.zapisz(k.kat, istniejace + analiza["nowe"])
    if analiza["nowe"]:
        raise roz.OczekujeNaDecyzje(krok, len(analiza["nowe"]), f"czeka na decyzję: sprzeczność w bazie ({krok})")


def _wejscie(k, *nazwy) -> str:
    czesci = []
    for n in nazwy:
        p = k.kat / n
        if p.is_file():
            tekst = p.read_text(encoding="utf-8")
            czesci.append(f"## Plik {n}\n\n{obca.opakuj(tekst, n) if n in OBCE_PLIKI else tekst}")
    return "\n\n".join(czesci)


def _md(uzasadnienie) -> str:
    """Pole `uzasadnienie_zmian` (tekst albo obiekt sekcji) jako czytelny Markdown."""
    if isinstance(uzasadnienie, str):
        return uzasadnienie
    linie = ["# Uzasadnienie zmian", ""]
    for sekcja, tresc in (uzasadnienie or {}).items():
        linie += [f"## {sekcja}", ""]
        linie += [f"- {x}" for x in tresc] if isinstance(tresc, list) else [str(tresc)]
        linie.append("")
    return "\n".join(linie)


def _czytaj_plik(k, nazwa: str) -> str:
    p = k.kat / nazwa
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def zapisz_cv(k, d: dict) -> str:
    """Składa HTML CV (tytuł z oferty, klauzula RODO wg D-2026-09-21-01), zapisuje HTML, podgląd `.md` i uzasadnienie."""
    html = cv_sklad.zloz_cv(
        d["cv_html"],
        k.oferta,
        _czytaj_plik(k, "oferta.md"),
        _czytaj_plik(k, "research-firmy.md"),
        klauzula_pl=dane_formularzy.wartosc(k.dane.get("kandydat") or {}, "rodo"),
    )
    cv_tekst.zapisz_cv(k.kat, html)
    if d.get("uzasadnienie_zmian"):
        teczka.zapisz(k.kat, "uzasadnienie-zmian.md", _md(d["uzasadnienie_zmian"]))
    return html


def krok_cv(k) -> None:
    """Krok 3: CV (HTML, podgląd Markdown, uzasadnienie) z całej bazy, oferty, researchu i oceny."""
    poprawa_cv.czekaj_na_rozstrzygniecia(k, "cv")
    _zastosuj_odpowiedzi_bazy(k, "cv")
    system = (
        f"{_instrukcja(k)}\n\n# Skill cv-przepisz-cv\n\n{czytaj(k, SKILL_CV)}\n\n# Prompt GEMA (dosłownie)\n\n"
        f'{czytaj(k, PROMPT_CV)}\n\n# Zadanie\n\n{JEZYK} '
        "Profil zawodowy i doświadczenie pisz wyłącznie w pierwszej osobie (EN: „I design…”, „I built…”, "
        "bez he/his/himself; PL: czasowniki w 1. osobie typu „projektuję”, „buduję”, „wdrożyłem”, bez 3. osoby). "
        "Tytuł stanowiska w sekcji Stanowisko/Position wstawia kod z danych oferty — nie zmieniaj go na własny "
        "w `cv_html`. Nie dopisuj klauzuli RODO ani GDPR — kod dokleja gotową klauzulę w języku CV według "
        'reguły D-2026-09-21-01. Odpowiedź: JSON {"cv_html", "uzasadnienie_zmian"}. '
        f"Długość 2-3 strony wg sekcji „DŁUGOŚĆ CV”. {SPRZECZNOSC_BAZY_ZASADA}"
    )
    tresc = _wejscie(k, "oferta.md", "research-firmy.md", "ocena.md")
    tresc += "\n\n## Werdykt kanału\n\n" + str(
        k.dane["formularz"].get("werdykt_kanalu")
    )
    with etap(k, "Redagowanie CV"):
        d = zapytaj_json(k, "cv", system, tresc, "cv", ("cv_html",), z_baza=True)
    _zglos_sprzecznosci_bazy(k, "cv", d)
    html = zapisz_cv(k, d)
    trafienia = cv_sklad.sprawdz_osobe_profilu(html)
    if not trafienia:
        op.oznacz_fakty_uzyte_w_cv(k.kat)
        return
    uwaga = (
        f"Sekcja profilu zawodowego w `cv_html` jest w trzeciej osobie (wykryto: {', '.join(trafienia)}). "
        "Przepisz profil i doświadczenie w pierwszej osobie (EN: I / my, bez he/his/himself; "
        "PL: czasowniki w 1. osobie typu „projektuję”, „buduję”, „wdrożyłem”). "
        "Nie zmieniaj tytułu stanowiska i nie dopisuj klauzuli RODO ani GDPR."
    )
    tresc_poprawki = (
        f"{tresc}\n\n## Poprzednie cv_html\n\n{html}\n\n## Uwaga do poprawki\n\n{uwaga}"
    )
    with etap(k, "Poprawianie profilu zawodowego"):
        d2 = zapytaj_json(k, "cv-poprawka", system, tresc_poprawki, "cv", ("cv_html",), z_baza=True)
    html2 = zapisz_cv(k, d2)
    trafienia2 = cv_sklad.sprawdz_osobe_profilu(html2)
    if trafienia2:
        cytat = ", ".join(trafienia2)
        k.pytania.dodaj(
            "3 cv",
            f"Profil w CV nadal jest w trzeciej osobie po poprawce ({cytat}); wymaga poprawki człowieka.",
            "cv-dopasowane.html",
            "blokuje",
        )
        raise Zatrzymanie("cv: profil w trzeciej osobie — do poprawki człowieka", cytat)
    op.oznacz_fakty_uzyte_w_cv(k.kat)


def krok_list(k) -> None:
    """Krok 4: list z wersją krótką; przy werdykcie TYLKO CV krok jest pomijany (odnotowuje go weryfikacja)."""
    poprawa_cv.czekaj_na_rozstrzygniecia(k, "list")
    _zastosuj_odpowiedzi_bazy(k, "list")
    if k.dane["formularz"].get("werdykt_kanalu") == "TYLKO CV":
        k.dane["list_pominiety"] = (
            f"kanał {k.dane['formularz'].get('system')} przyjmuje wyłącznie CV"
        )
        return
    system = (
        f"{_instrukcja(k)}\n\n# Skill cv-napisz-list\n\n{czytaj(k, SKILL_LIST)}\n\n# Zadanie\n\n{JEZYK} "
        'Odpowiedź: JSON {"list_md": "<pełny list, pod nim sekcja ## Wersja krótka (do wklejenia)>"}. '
        f"{SPRZECZNOSC_BAZY_ZASADA}"
    )
    tresc = (
        _wejscie(k, "oferta.md", "cv-dopasowane.md", "research-firmy.md")
    )
    d = zapytaj_json(k, "list", system, tresc, "cv", ("list_md",), z_baza=True)
    _zglos_sprzecznosci_bazy(k, "list", d)
    teczka.zapisz(k.kat, "list-motywacyjny.md", d["list_md"])


def plik_odpowiedzi(k) -> str:
    return f"odpowiedzi-formularza-{teczka.slug(k.oferta.get('firma'), 30)}.md"


def krok_odpowiedzi(k) -> None:
    """Szkice odpowiedzi na pytania otwarte formularza; pole bez pokrycia w bazie zostaje puste z ⏸."""
    _zastosuj_odpowiedzi_bazy(k, "odpowiedzi")
    pola = [
        p
        for p in k.dane["formularz"].get("pola", [])
        if p.get("kategoria") in ("otwarte", "demografia")
    ]
    if not pola:
        return
    system = (
        f"{_instrukcja(k)}\n\n# Zadanie\n\nNapisz szkice odpowiedzi do formularza wg kroku 6 procedury (fakty "
        f"TYLKO z bazy, limity znaków pilnowane, ludzki ton). {JEZYK} Demografia: „pomiń” / „prefer not to say”. "
        "Pole, na które baza nie zna odpowiedzi, zostaw puste z oznaczeniem ⏸ i dopisz do `braki`. Odpowiedź: "
        'JSON {"odpowiedzi_md": "…", "braki": [{"pole", "powod"}]}. '
        f"{SPRZECZNOSC_BAZY_ZASADA}"
    )
    tresc = (
        _wejscie(k, "oferta.md", "cv-dopasowane.md", "research-firmy.md")
        + "\n\n## Pola formularza\n\n"
        + obca.opakuj(json.dumps(pola, ensure_ascii=False), "pola formularza zgłoszeniowego")
    )
    d = zapytaj_json(k, "odpowiedzi", system, tresc, "cv", ("odpowiedzi_md",), z_baza=True)
    _zglos_sprzecznosci_bazy(k, "odpowiedzi", d)
    teczka.zapisz(k.kat, plik_odpowiedzi(k), d["odpowiedzi_md"])
    wymagane = {p["etykieta"] for p in pola if p["wymagane"]}
    for b in d.get("braki") or []:
        pole = str(b.get("pole", ""))
        k.pytania.dodaj(
            "6 odpowiedzi do formularza",
            f"Pole „{pole}”: {b.get('powod', 'brak w bazie')}",
            plik_odpowiedzi(k),
            "blokuje" if pole in wymagane else "uzupełnij bazę",
        )


def poprawka(k, krok: str, uwagi: list, odrzucone: list, *, wymus_decyzje: bool = False, tylko_styl: bool = False, popraw_jezyk: bool = False) -> dict:
    """Poprawka dokumentów po uwagach filtrów (tryb POPRAWKI skilli); zwraca poprawiono i odrzucono."""
    dokumenty = ["cv-dopasowane.html", "list-motywacyjny.md", plik_odpowiedzi(k), "jak-aplikowac.md"]
    regula_trybu = (
        "Tryb POPRAWKI PO DECYZJI UŻYTKOWNIKA. Użytkownik nakazał obowiązkowo wprowadzić poniższe uwagi filtrów "
        "do dokumentów — wprowadź każdą wskazaną zmianę i nie odrzucaj uwag z listy."
        if wymus_decyzje
        else (
            "Tryb POPRAWKI. Popraw wyłącznie styl, język i dopasowanie według uwag filtrów — nie zmieniaj faktów, "
            "liczb, dat, nazw ani ról; uwagę niezasadną albo sprzeczną z bazą odrzuć z jednym zdaniem powodu."
        )
    )
    if tylko_styl:
        regula_trybu += (
            " Tekst obecnych dokumentów zawiera już decyzje właściciela. Nie przywracaj usuniętej treści z uwag, "
            "nie dodawaj ani nie usuwaj twierdzeń i deklaracji."
        )
    if tylko_styl and not popraw_jezyk:
        regula_trybu += " Zachowaj główny język każdego dokumentu."
    system = (
        f"{_instrukcja(k)}\n\n# Skill cv-przepisz-cv\n\n{czytaj(k, SKILL_CV)}\n\n# Zadanie\n\n{regula_trybu} "
        "Profil i doświadczenie zachowaj w pierwszej osobie; nie zmieniaj tytułu stanowiska i nie dopisuj klauzuli RODO/GDPR. "
        'Nie dodajesz faktów spoza bazy. Zwróć tylko zmienione dokumenty. Odpowiedź: JSON {"cv_html", '
        '"list_md", "odpowiedzi_md", "jak_aplikowac_md" (te, które się zmieniły; CV tylko jako HTML), "poprawiono": ["…"], "odrzucono": '
        '[{"filtr", "uwaga", "powod"}]}. '
        f"{SPRZECZNOSC_BAZY_ZASADA}"
    )
    tresc = (
        _wejscie(k, *dokumenty, "oferta.md")
        + "\n\n## Uwagi filtrów\n\n"
        + json.dumps(uwagi, ensure_ascii=False)
        + "\n\n## Uwagi odrzucone wcześniej\n\n"
        + json.dumps(odrzucone, ensure_ascii=False)
    )
    d = zapytaj_json(k, krok, system, tresc, "cv", ("poprawiono",), z_baza=True)
    if d.get("cv_html"):
        zapisz_cv(k, d)
    if d.get("jak_aplikowac_md"):
        teczka.zapisz(k.kat, "jak-aplikowac.md", d["jak_aplikowac_md"])
    if d.get("list_md"):
        teczka.zapisz(k.kat, "list-motywacyjny.md", d["list_md"])
    if d.get("odpowiedzi_md"):
        teczka.zapisz(k.kat, plik_odpowiedzi(k), d["odpowiedzi_md"])
    return {
        "poprawiono": d.get("poprawiono") or [],
        "odrzucono": d.get("odrzucono") or [],
        "sprzecznosci_bazy": d.get("sprzecznosci_bazy") or [],
    }
