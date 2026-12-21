"""Karty ofert panelu w wyglądzie makiety: fakty, „Dlaczego pasuje / Czego może brakować”, przyciski z podpisami.

Przyciski to te same formularze POST co dawniej (`akcja`, `tab`, `wiersz`, `znacznik`); zmienia się tylko wygląd
i podpis „co to robi”. Teksty po ludzku: stany i powody pominięcia tłumaczy tabela, nie dane z magazynu.
"""

from __future__ import annotations

import re
from html import escape
from pathlib import Path
from urllib.parse import urlparse

from automat import oferta_tresc, stan as st, wysylka_puls
from automat.ocena_wyglad import formatuj_dlaczego  # noqa: F401 — część interfejsu kart
from automat.strona_slowa import etykieta_powodu, link_ogloszenia, powod_zatrzymania
from automat.strona_szablon import formatuj_date, ikona, logo_firmy
from automat.ustawienia_klucze_szukanie import NAZWY_PORTALI as NAZWY_PORTALI

# akcja -> (napis, ikona, klasa przycisku, co to robi)
WYGLAD = {
    "zapytaj": (
        "Zapytaj agenta",
        "sparkle",
        "btn-look",
        "Agent przeczyta ogłoszenie i odpowie na polecenie z Ustawień.",
    ),
    "napisz": (
        "Napisz CV",
        "doc",
        "btn-look",
        "Napiszę CV i list pod tę ofertę. Niczego nie wyślę.",
    ),
    "mimo": (
        "Napisz mimo to",
        "doc",
        "btn-look",
        "Napiszę CV, choć wcześniej tę ofertę pominąłem.",
    ),
    "aktualizuj": ("Zaktualizuj CV", "doc", "btn-look", "Napiszę CV dla tego wiersza oferty. Stare CV zostaje w swojej teczce."),
    "wznow": ("Wznów pisanie", "doc", "btn-look", "Wznawia przygotowanie dokumentów od kroku z błędem."),
    "pisz_mimo_to": ("Pisz mimo to", "doc", "btn-look", "Powstanie CV i list mimo tego zatrzymania. Pisanie rusza od następnego kroku, nic nie zostanie wysłane."),
    "odrzuc": (
        "Nie interesuje mnie",
        "ban",
        "btn-no",
        "Ukryję tę ofertę. Nic nie wyślę.",
    ),
    "wyslij": (
        "Wyślij",
        "send",
        "btn-send",
        "Wyślę CV i list przez formularz firmy i zrobię zdjęcie potwierdzenia.",
    ),
    "proba": (
        "Spróbuj bez wysyłania",
        "doc",
        "btn-look",
        "Wypełnię formularz firmy, ale go nie wyślę. Zrobię zdjęcie ekranu.",
    ),
    "reczna": (
        "Wyślę sam",
        "send",
        "btn-look",
        "Wypełnię formularz, a Ty klikniesz „Wyślij” w oknie przeglądarki.",
    ),
    "cofnij": ("Cofnij", "x", "btn-no", "Wycofam ofertę z kolejki wysyłki."),
    "poszlo": (
        "Poszło",
        "check",
        "btn-look",
        "Zapamiętam, że zgłoszenie dotarło do firmy.",
    ),
    "nie_poszlo": (
        "Nie poszło",
        "warn",
        "btn-warn",
        "Zapamiętam, że zgłoszenie nie wyszło.",
    ),
    "zalicz": (
        "Zalicz system",
        "check",
        "btn-look",
        "Zapamiętam, że wysyłka przez ten system działa.",
    ),
    "sam": ("Wyślę sam", "send", "btn-send", "Zamknę zlecenie, którego nikt nie przyjął; formularz wyślesz sam."),
    "sam_formularz": ("Wyślę sam", "send", "btn-send", "Formularz pracodawcy i pliki są w karcie wysyłki oferty."),
}
STAN_ZDANIE = {
    st.WYBRANA: "Wybrana. Za chwilę zaczynam pisać CV.",
    st.ZWIAD: "Sprawdzam, jak wygląda formularz firmy.",
    st.CV_W_TOKU: "Piszę CV i list.",
    st.CV_GOTOWE: "CV i list są gotowe. Czekam na Twoją decyzję.",
    st.ZATRZYMANA: "Zatrzymałem się i czekam na Ciebie.",
    st.CZEKA: "Mam pytania do Ciebie: bez odpowiedzi nie dokończę.",
    st.DO_WYSYLKI: "Czeka na wysyłkę. Zajmie się nią agent na komputerze z przeglądarką.",
    st.W_WYSYLCE: "Wysyłam teraz.",
    st.PROBA: "Próba wypełnienia zrobiona. Niczego nie wysłałem.",
}
POWODY_LUDZKO = (
    ("już w toku", "już się tym zajmuję"),
    ("bramka a", "już ją wcześniej przejrzałem"),
    ("ocena wstępna poniżej", "słabo pasuje do Twojego CV"),
    ("duplikat", "Duplikat ogłoszenia"),
    ("firma dostała już zgłoszenie", "do tej firmy już dziś coś poszło"),
    ("masowy nadawca", "firma wystawia bardzo dużo ofert naraz"),
    ("limit dnia", "na dziś wystarczy zgłoszeń"),
    ("kanał: brak adresu", "nie znalazłem formularza do wysłania"),
    ("kanał:", "nie umiem jeszcze wysyłać przez ten formularz"),
)


def nazwa_portalu(url: str) -> str:
    """Nazwa portalu z adresu oferty (po fragmencie hosta), a gdy nieznany: sam host bez `www.`."""
    host = urlparse(str(url or "")).netloc.lower().removeprefix("www.")
    for klucz, nazwa in NAZWY_PORTALI.items():
        if klucz in host.replace("-", "").replace(".", ""):
            return nazwa
    return host or "internet"


def powod_po_ludzku(powod: str) -> str:
    """Powód pominięcia po polsku bez słów technicznych; nieznany powód zostaje, bez nawiasów z liczbami."""
    p = (powod or "").strip()
    for poczatek, tekst in POWODY_LUDZKO:
        if p.lower().startswith(poczatek):
            return tekst
    return re.sub(r"\s*\(.*", "", p) or "inny powód"


def dzien_po_ludzku(data: str, dzis: str) -> str:
    """„dziś” dla dzisiejszej daty, inaczej data w jednolitym formacie D.M.RRRR."""
    d = (data or "")[:10]
    return "dziś" if d == dzis else (formatuj_date(d) or d)


def ocena_z_teczki(kat: Path | None) -> tuple:
    """(dlaczego pasuje, czego może brakować) z `ocena.md` teczki; puste teksty, gdy pliku nie ma."""
    plik = kat / "ocena.md" if kat else None
    if not plik or not plik.is_file():
        return "", ""
    tekst = plik.read_text(encoding="utf-8")
    uzasadnienie = re.search(r"## Uzasadnienie\s+(.*?)(?=\n## |\Z)", tekst, re.S)
    punkty = [
        l[2:].strip()
        for l in (uzasadnienie.group(1).splitlines() if uzasadnienie else [])
        if l.startswith("- ")
    ]
    luki = [
        re.split(r"\s+[—-]\s+", l[1:].strip(), maxsplit=1)[0]
        for l in tekst.splitlines()
        if l[:1] in ("✗", "~")
    ]
    luki.sort(
        key=lambda x: 0
    )  # kolejność z pliku: najpierw ✗ i ~ tak, jak model je ułożył
    return "\n".join(punkty[:2]), "; ".join(luki[:2])


def fakty(o: dict, dzis: str) -> str:
    """Lista „gdzie, ile, skąd” z pól oferty; brak wynagrodzenia mówi to wprost."""
    gdzie = escape(str(o.get("lokalizacja") or "").strip())
    pensja = (escape(str(o.get("salary") or "").strip()) or "Firma nie podała wynagrodzenia") if "salary" in o else ""
    portal = escape(nazwa_portalu(o.get("url") or o.get("kanal_url", "")))
    kiedy = dzien_po_ludzku(str(o.get("pobrano") or o.get("zmieniono") or ""), dzis)
    skad = f"znalezione na {portal}" + (f", {kiedy}" if kiedy else "")
    punkty = [f"<li>{ikona('pin')}{gdzie}</li>" if gdzie else "", f"<li>{ikona('money')}{pensja}</li>" if pensja else "",
              f'<li class="src-fact">{ikona("globe")}{skad}</li>']
    return '<ul class="facts">' + "".join(punkty) + "</ul>"


def przycisk(
    akcja: str, o: dict, zn: str, aktywna: bool, napis: str = "", powody=None
) -> str:
    """Jeden formularz z przyciskiem i podpisem „co to robi”; `napis` z pary akcji dopisuje nazwę (np. systemu)."""
    etykieta, ik, klasa, opis = WYGLAD[akcja]
    if akcja in ("zalicz", "pisz_mimo_to") and napis:
        etykieta = napis[:1].upper() + napis[1:]
    pola = "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(w), quote=True)}">'
        for n, w in (
            ("akcja", akcja),
            ("tab", o["tab"]),
            ("wiersz", o["id"]),
            ("znacznik", zn),
        )
    )
    lista = ""
    if powody:
        opcje = "".join(
            f'<option value="{escape(p, quote=True)}">{escape(etykieta_powodu(p))}</option>'
            for p in powody
        )
        lista = f'<label class="powod"><span>Dlaczego?</span><select name="powod">{opcje}</select></label>'
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    wyroznij = " act-send" if akcja == "wyslij" else ""
    return (
        f'<div class="act{wyroznij}"><form method="post" action="klik">{pola}{lista}'
        f'<button type="submit" class="btn {klasa}"{wyl}>{ikona(ik, "")}{escape(etykieta)}</button></form>'
        f"<small>{escape(opis)}</small></div>"
    )


def pasek(
    akcje: list, o: dict, zn: str, aktywna: bool, powody: list, z_linkiem: bool = False
) -> str:
    """Pasek przycisków karty; `z_linkiem` dokłada „Zobacz CV i list” (strona oferty z plikami)."""
    ten = ""
    if z_linkiem:
        ten = (
            f'<div class="act"><a class="btn btn-look" href="oferta/{o["tab"]}/{o["id"]}">{ikona("doc", "")}Zobacz CV i list</a>'
            "<small>Przeczytasz, co przygotowałem, zanim cokolwiek wyślę.</small></div>"
        )
    ten += "".join(
        przycisk(a, o, zn, aktywna, n, powody if a == "odrzuc" else None)
        for a, n in akcje
    )
    return f'<div class="actionbar">{ten}</div>' if ten else ""


def ocena(dlaczego: str, braki: str) -> str:
    """Strefa „Moja ocena”; brak oceny z teczki to jedno zdanie zamiast pustych ramek."""
    if not dlaczego and not braki:
        return '<div class="zone"><p class="zone-label">Moja ocena</p><p class="state-sub">Szczegółową ocenę napiszę razem z CV.</p></div>'
    luki = (
        f'<div class="note gap"><p class="label">{ikona("info", "i-xs")}Czego może brakować</p><p>{escape(braki)}</p></div>'
        if braki
        else ""
    )
    return (
        '<div class="zone"><p class="zone-label">Moja ocena</p><div class="notes">'
        f'<div class="note why"><p class="label">{ikona("check", "i-xs")}Dlaczego pasuje</p>{oferta_tresc.tresc_oceny(dlaczego or "Pasuje do Twojego CV.", "tresc")}</div>'
        f"{luki}</div></div>"
    )


def karta(o: dict, srodek: str, nowa: bool = False) -> str:
    """Karta oferty: nagłówek z literą firmy i linkiem do strony oferty, potem `srodek` (strefy i pasek)."""
    znacznik = '<span class="new">Nowa dziś</span>' if nowa else ""
    tytul = f'<a href="oferta/{o["tab"]}/{o["id"]}">{escape(o.get("tytul") or "(bez tytułu)")}</a>'
    glowa = (
        f'<div class="card-head">{logo_firmy(o.get("firma", ""))}<div><p class="company">{escape(o.get("firma", "").upper())}</p>'
        f"<h3>{tytul}</h3></div>{znacznik}</div>"
    )
    return f'<article class="card"><div class="zone">{glowa}{o.get("fakty", "")}{link_ogloszenia(o)}</div>{srodek}</article>'


def zdanie_stanu(a: dict, z: dict | None, dzis: str) -> tuple:
    """(klasa zdania, ikona, tekst, podpis) opisu stanu oferty: wysłana, niepotwierdzona, w pracy albo zatrzymana."""
    kiedy = dzien_po_ludzku(a["zmieniono"], dzis)
    if a["stan"] == st.WYSLANA:
        potw = bool(
            z
            and (
                z.get("potwierdzenie")
                or (z.get("dowod") or {}).get("potwierdzenie", {}).get("cytat")
            )
        )
        return (
            "ok",
            "check",
            f"Wysłane {kiedy}."
            + (" Firma potwierdziła odbiór." if potw else " Czekamy na odpowiedź."),
            "Zdjęcia ekranu z wysyłki zobaczysz na stronie oferty.",
        )
    if a["stan"] == st.WYSLANA_NIEPOTW:
        return (
            "wait",
            "clock",
            f"Wysłane {kiedy}, ale nie mam potwierdzenia.",
            "Sprawdź swoją skrzynkę. Zdjęcia ekranu są na stronie oferty.",
        )
    if a["stan"] == st.DO_WYSYLKI and wysylka_puls.nieprzyjete(z):
        return ("wait", "warn", f"{wysylka_puls.NIKT_NIE_PRZYJAL}. {wysylka_puls.ZDANIE_NIEPRZYJETE}", "Wyślij zgłoszenie sam albo odrzuć ofertę.")
    zdanie = STAN_ZDANIE.get(a["stan"], a["stan"])
    powod = a.get("powod", "")
    if a["stan"] in (st.ZATRZYMANA, st.CZEKA) and powod:
        powod = powod_zatrzymania(powod)
    return ("wait", "clock", zdanie, powod)
