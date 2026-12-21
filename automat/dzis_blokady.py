"""Karty sekcji „Automat potrzebuje Twojej decyzji” na ekranie Do zrobienia (`/`)."""

from __future__ import annotations

import re

from automat import (
    dzis_karta as dk,
    dzis_szczegoly as ds,
    migracja_kanalu,
    oferta_wybor_linku as owl,
    oferty_filtry as of,
    ogloszenie_wygaslo as ogw,
    powrot,
    rama,
    rozstrzygniecia as roz,
    stan as st,
    strona_slowa as slowa,
    strona_szablon as sz,
)
from automat.kontrole_pominiecia import ocena_ponizej_progu
from automat.stan_oferty_kanal import wyciagnij_porownanie_kanalu
from automat.strona_teczki import akcje_oferty
from automat.strona_widok import Widok


def _licz(n: int, *formy: str) -> str:
    return f"{n} {sz.liczebnik(n, *formy)}"


def _plakietka_cv(kat) -> tuple[str, str]:
    """Plakietka etapu CV: „CV napisane”, gdy w teczce stoi `cv-dopasowane.md`, inaczej „Wstrzymane przed pisaniem CV”."""
    return ("", "CV napisane") if kat and (kat / "cv-dopasowane.md").is_file() else ("", "Wstrzymane przed pisaniem CV")


def _link_glowny(adres: str, etykieta: str, *, tooltip: str = "") -> str:
    tip = rama.atrybuty_podpowiedzi(tooltip, "top") if tooltip else ""
    return dk.guzik_link(adres, etykieta, "btn-primary cv-btn-primary", f" data-glowny{tip}")


def _form_glowny(akcja: str, o: dict, w: Widok, etykieta: str) -> str:
    return ds.formularz_klik(
        akcja, o, w.zn, w.aktywna, etykieta=etykieta, z_ikona=False,
        klasa="btn-primary cv-btn-primary", klasa_form="cv-dzis-glowny-form", atrybuty="data-glowny",
    )


def pozycja_decyzji(
    o: dict,
    zdanie: str,
    glowny: str,
    poboczny: str,
    *,
    plakietki: list[tuple[str, str]],
    etykieta_oceny: str,
) -> str:
    """Karta decyzyjna z jasnym panelem `.score-panel.light-decision`, bez osobnego wiersza metadanych."""
    adres = powrot.do_oferty(o["tab"], o["id"], "./")
    tagi = [("amber", "Ogłoszenie wygasło")] if o.get("wygaslo") else plakietki
    return dk.karta_oferty(
        o, adres, zdanie, glowny, poboczny,
        tagi_karty=tagi, decyzja=True, etykieta_oceny="Wygasło" if o.get("wygaslo") else etykieta_oceny,
    )


def blokada(w: Widok, o: dict, modale: list[str], odrzuc_fn) -> str:
    """Pozycja „Automat potrzebuje Twojej decyzji”: zróżnicowane tagi, jasny panel i dynamiczna liczba pytań."""
    adres = powrot.do_oferty(o["tab"], o["id"], "./")
    a = w.s.aplikacja(o["tab"], o["id"]) or {}
    powod = str(a.get("powod") or "")
    low = powod.lower()
    kat = w.teczki_ofert.get((o["tab"], o["id"]))
    akcje = dict(akcje_oferty(w.s, o, w.poziom, w.milczenie, w.z_panelu, kat=kat))
    poboczny = odrzuc_fn(w, o, modale) if "odrzuc" in akcje else dk.guzik_link(adres, "Zobacz ofertę", "btn-subtle cv-dzis-pob")

    if o.get("wygaslo"):
        return pozycja_decyzji(
            o, ogw.ZDANIE, _link_glowny(adres, "Zobacz ofertę"), poboczny,
            plakietki=[("amber", "Ogłoszenie wygasło")], etykieta_oceny="Wygasło",
        )

    if ref := migracja_kanalu.powtorka_oferty(o, powod):
        czesci = ref.split("/", 1)
        cel_ref = (
            powrot.do_oferty(int(czesci[0]), int(czesci[1]), "./")
            if len(czesci) == 2 and czesci[0].isdigit() and czesci[1].isdigit()
            else adres
        )
        return pozycja_decyzji(
            o,
            "To ogłoszenie jest powtórką. Otwórz pierwotną ofertę albo odrzuć powtórkę.",
            _link_glowny(cel_ref, "Otwórz pierwotną ofertę"),
            poboczny,
            plakietki=[("amber", "Powtórka ogłoszenia")],
            etykieta_oceny="Powtórka",
        )

    if slowa.czy_odwolana_zgoda_chatgpt(powod):
        return pozycja_decyzji(
            o,
            "Automat stanął, bo konto ChatGPT jest wylogowane. Zaloguj się, a pisanie CV wznowi się samo.",
            _link_glowny("ustawienia/modele#chatgpt-codex", "Zaloguj ChatGPT"),
            poboczny,
            plakietki=[("amber", "Konto AI wylogowane")],
            etykieta_oceny="Zaloguj AI",
        )

    otwarte = roz.otwarte(kat)
    if tryb := roz.otwarte(otwarte, "tryb", wstrzymuje=True):
        return pozycja_decyzji(
            o, tryb[0]["sporna_rzecz"],
            _link_glowny(powrot.do_oferty(o["tab"], o["id"], "./", "#cv-rozstrzygniecia"), "Potwierdź tryb pracy"),
            poboczny, plakietki=[("amber", "Tryb pracy")], etykieta_oceny="Decyzja",
        )
    if owl.tylko_pytanie_o_adres(kat):
        return pozycja_decyzji(
            o,
            owl.ZDANIE_WYBIERZ,
            _link_glowny(powrot.do_oferty(o["tab"], o["id"], "./", owl.KOTWICA), owl.ETYKIETA_WYBIERZ),
            poboczny,
            plakietki=[("amber", owl.ETYKIETA_WYBIERZ), _plakietka_cv(kat)],
            etykieta_oceny=owl.ETYKIETA_WYBIERZ,
        )
    otwarte_inne = [r for r in otwarte if r.get("rodzaj") != "kanal"]
    if pytania := len(otwarte_inne):
        n_txt = _licz(pytania, "pytanie", "pytania", "pytań")
        return pozycja_decyzji(
            o,
            f"Automat ma do Ciebie {n_txt} o doświadczenie lub treść CV. Odpowiedz, a dokończy dokumenty.",
            _link_glowny(
                powrot.do_oferty(o["tab"], o["id"], "./", "#cv-rozstrzygniecia"),
                f"Odpowiedz na {n_txt}",
                tooltip="Odpowiedzi zapiszą się w Twojej bazie na przyszłość",
            ),
            poboczny,
            plakietki=[("amber", "Pytania o fakty"), _plakietka_cv(kat)],
            etykieta_oceny=n_txt,
        )

    if o["stan"] == st.CZEKA:
        m = re.match(r"^czeka na odpowiedzi:\s*(\d+)", low)
        n = int(m.group(1)) if m else 0
        if n:
            n_txt = _licz(n, "pytanie", "pytania", "pytań")
            zdanie = f"Automat ma do Ciebie {n_txt} o doświadczenie lub treść CV. Odpowiedz, a dokończy dokumenty."
            etykieta, oc_et = f"Odpowiedz na {n_txt}", n_txt
        else:
            zdanie = "Automat potrzebuje Twoich odpowiedzi o doświadczenie, żeby dokończyć dokumenty."
            etykieta, oc_et = "Odpowiedz na pytania", "Pytania"
        return pozycja_decyzji(
            o, zdanie, _link_glowny("baza/pytania", etykieta, tooltip="Odpowiedzi zapiszą się w Twojej bazie na przyszłość"),
            poboczny, plakietki=[("amber", "Uzupełnienie bazy")], etykieta_oceny=oc_et,
        )

    if o["stan"] == st.DECYZJA:
        return pozycja_decyzji(
            o,
            "Automat potrzebuje Twojej decyzji o treści CV. Odpowiedz, a dokończy dokumenty.",
            _link_glowny(powrot.do_oferty(o["tab"], o["id"], "./", "#cv-rozstrzygniecia"), "Odpowiedz na pytania"),
            poboczny,
            plakietki=[("amber", "Pytania o fakty"), _plakietka_cv(kat)],
            etykieta_oceny="Decyzja",
        )

    if oc := ocena_ponizej_progu(powod):
        zdanie = (
            f"{oc.wynik_i_prog}. Zdecyduj, czy pisać mimo to." if oc.wynik is None
            else f"Ocena dopasowania to tylko {oc.wynik}%, więc automat nie pisze CV. Zdecyduj, czy pisać mimo to."
        )
        glowny = (
            _form_glowny("pisz_mimo_to", o, w, "Pisz CV mimo to")
            if "pisz_mimo_to" in akcje
            else _link_glowny(adres, "Pisz CV mimo to")
        )
        return pozycja_decyzji(
            o, zdanie, glowny, poboczny,
            plakietki=[("amber", "Brak procentu dopasowania" if oc.wynik is None else "Niska ocena dopasowania")],
            etykieta_oceny="Brak oceny" if oc.wynik is None else "Niska ocena",
        )

    if low.startswith(("kanał: brak darmowej ścieżki", "kanał płatny")):
        return pozycja_decyzji(
            o,
            "Automat nie znalazł darmowego formularza zgłoszeniowego. Wklej link do formularza, a zacznie pisać CV.",
            _link_glowny(powrot.do_oferty(o["tab"], o["id"], "./", owl.KOTWICA), "Podaj link do formularza"),
            poboczny,
            plakietki=[("amber", "Brakuje linku do formularza")],
            etykieta_oceny="Podaj link",
        )

    if low.startswith("kanał prowadzi do innej"):
        por = wyciagnij_porownanie_kanalu(o, powod, kat)
        portal_ogloszenia = o.get("portal") or of.portal(o)
        portal_formularza = of.portal({"url": por.strona_url})
        portale = dict.fromkeys(p for p in (portal_ogloszenia, portal_formularza) if p)
        dane = dict(o, portal=" & ".join(of.nazwa_portalu(p) for p in portale))
        zdanie = "Link do aplikowania prowadzi do innej oferty niż ta z ogłoszenia."
        if por.strona_tytul or por.strona_firma:
            oferta_docelowa = " · ".join(p for p in (por.strona_tytul, por.strona_firma) if p)
            zdanie += f" Strona docelowa: {oferta_docelowa}."
        return pozycja_decyzji(
            dane,
            f"{zdanie} Porównaj je i wskaż właściwy.",
            _link_glowny(adres, "Porównaj oba linki"),
            poboczny,
            plakietki=[("amber", "Dwie wersje ogłoszenia")],
            etykieta_oceny="Wybierz link",
        )

    if low.startswith("kanał:"):
        return pozycja_decyzji(
            o,
            slowa.powod_zatrzymania(powod) or "Sprawdź link do formularza zgłoszeniowego.",
            _link_glowny(adres, "Porównaj oba linki"),
            poboczny,
            plakietki=[("amber", "Dwie wersje ogłoszenia")],
            etykieta_oceny="Wybierz link",
        )

    if any(f in low for f in ("spór filtrów", "werdykt:", "cv-filtr-")) or low.startswith("filtr "):
        return pozycja_decyzji(
            o,
            "Kontrola faktów ma uwagi do gotowego CV. Przeczytaj je i zdecyduj, czy wznowić pisanie.",
            _link_glowny(adres, "Przeczytaj uwagi kontroli"),
            poboczny,
            plakietki=[("amber", "Uwagi kontroli faktów")],
            etykieta_oceny="Uwagi CV",
        )

    zdanie = slowa.powod_zatrzymania(powod) or "Automat zatrzymał tę ofertę. Możesz wznowić pisanie albo odrzucić ofertę."
    if "wznow" in akcje:
        glowny = _form_glowny("wznow", o, w, "Wznów pisanie")
    elif "pisz_mimo_to" in akcje:
        glowny = _form_glowny("pisz_mimo_to", o, w, "Pisz CV mimo to")
    else:
        glowny = _link_glowny(adres, "Wznów pisanie")
    return pozycja_decyzji(
        o, zdanie, glowny, poboczny, plakietki=[("amber", "Błąd techniczny")], etykieta_oceny="Wznów"
    )
