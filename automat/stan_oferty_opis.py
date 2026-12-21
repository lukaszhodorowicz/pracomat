"""Jedno źródło napisów o stanie oferty dla całego panelu (Dziś, Wszystkie oferty, ekran oferty, postęp, Wysłane).

Dla stanu, powodu, kroków potoku i teczki zwraca `OpisStanu`: krótki napis na znaczek (nazywa przyczynę zatrzymania,
nigdy nie używa słowa „Wstrzymana”), jedno zdanie „co się stało”, jedno zdanie „co możesz zrobić”, listę akcji oraz
informację, czy plik CV naprawdę istnieje w teczce i dane porównania linków dla zatrzymań kroku `kanal`.
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass
from pathlib import Path

from automat import (
    kontrole_pominiecia as kp,
    migracja_kanalu,
    oferta_brak_linku as obl,
    oferty_magazyn as om,
    potok_wznowienie as pw,
    rozstrzygniecia as roz,
    stan as st,
    wysylka_puls as wp,
)
from automat.oferta_podglad import pliki_wysylki_teczki
from automat.stan_oferty_kanal import (
    PorownanieKanalu,
    czy_krok_kanal,
    czy_pokazac_link_w_postepie,
    kontrola_do_pominiecia,
    wyciagnij_porownanie_kanalu,
)
from automat.strona_slowa import (
    ZNACZKI_ZATRZYMAN,
    czy_odwolana_zgoda_chatgpt,
    kiedy_dzien as _kiedy,
    odrzucenie_z_magazynu,
    powod_zatrzymania,
    zdanie_odrzucenia,
)
from automat.strona_szablon import liczebnik

NAZWY_STANOW: dict[str, str] = {
    st.NOWA: "Do decyzji", st.POMINIETA: "Pominięta przez automat",
    st.WYBRANA: "Wybrana, pisanie CV zacznie się wkrótce", st.ZWIAD: "Sprawdzanie formularza",
    st.CV_W_TOKU: "Pisanie CV i listu", st.CV_GOTOWE: "CV gotowe",
    st.ZATRZYMANA: "Zatrzymane", st.CZEKA: "Czeka na Twoje odpowiedzi",
    st.DECYZJA: "Czeka na Twoją decyzję", st.DO_WYSYLKI: "Czeka na wysyłkę",
    st.W_WYSYLCE: "Wysyłanie trwa", st.PROBA: "Po próbie wypełnienia",
    st.WYSLANA: "Wysłane", st.WYSLANA_NIEPOTW: "Wysłane, bez potwierdzenia",
    st.ODRZUCONA: "Odrzucona przez Ciebie",
}
ZAKLADKI: tuple[tuple[str, str], ...] = (
    ("", "Wszystkie"), ("decyzja", NAZWY_STANOW[st.NOWA]), ("pytania", NAZWY_STANOW[st.CZEKA]),
    ("zatrzymane", NAZWY_STANOW[st.ZATRZYMANA]), ("gotowe", NAZWY_STANOW[st.CV_GOTOWE]),
    ("do-wysylki", NAZWY_STANOW[st.DO_WYSYLKI]), ("w-wysylce", NAZWY_STANOW[st.W_WYSYLCE]),
    ("wyslana", NAZWY_STANOW[st.WYSLANA]), ("pominieta", NAZWY_STANOW[st.POMINIETA]),
    ("odrzucona", NAZWY_STANOW[st.ODRZUCONA]),
)
_RX_KROK = re.compile(r"^krok\s+([a-z0-9_-]+|\?)\s*:\s*(.*)$", re.I)


_ETYKIETY_TABELI = {
    st.CV_GOTOWE: "CV gotowe",
    st.ZATRZYMANA: "Zatrzymana",
    st.CZEKA: "Pytanie do Ciebie",
    st.DECYZJA: "Pytanie do Ciebie",
    st.WYBRANA: "W trakcie",
    st.ZWIAD: "W trakcie",
    st.CV_W_TOKU: "W trakcie",
    st.DO_WYSYLKI: "W trakcie",
    st.W_WYSYLCE: "W trakcie",
    st.PROBA: "Po próbie",
    st.WYSLANA_NIEPOTW: "Wysłane",
}
_ETYKIETY_MAGAZYNU = {"pominieta": "Pominięta", "odrzucona": "Odrzucona"}


def etykieta_tabeli(stan: str, klucz: str, opis: str) -> str:
    """Krótki napis w tabeli katalogu. Pełny opis trafia do podpowiedzi."""
    return _ETYKIETY_MAGAZYNU.get(klucz, _ETYKIETY_TABELI.get(stan, opis))


@dataclass(frozen=True)
class OpisStanu:
    stan: str
    znaczek: str
    klasa_znaczka: str
    ikona: str
    co_sie_stalo: str
    co_zrobic: str
    akcje: tuple[str, ...]
    ma_cv: bool = False
    krok_kanal: bool = False
    porownanie_kanalu: PorownanieKanalu | None = None
    klasa_karty: str = ""
    kontrola: str = ""  # kontrola do pominięcia przyciskiem „Pisz mimo to” (poza krokiem `kanal`)
    ocena: kp.OcenaPonizejProgu | None = None
    liczba_decyzji: int = 0
    brak_linku: obl.BrakLinkuWysylki | None = None
    powtorka: str = ""


def ma_cv(kat: Path | None) -> bool:
    """Czy w teczce naprawdę istnieje plik CV (PDF z `do-wysylki.json`/wzorca albo `cv-dopasowane*.md`)."""
    if not kat or not kat.is_dir():
        return False
    if pliki_wysylki_teczki(kat)["cv_pdf"]:
        return True
    return any((kat / n).is_file() for n in ("cv-dopasowane.md", "cv-dopasowane-en.md"))


def _rozdziel_zdanie(zdanie: str) -> tuple[str, str]:
    z = " ".join((zdanie or "").split())
    if "; " not in z:
        return z, ""
    a, b = z.split("; ", 1)
    co_zrobic = b[:1].upper() + b[1:]
    return a.rstrip(".") + ".", co_zrobic if co_zrobic.endswith(".") else co_zrobic + "."


def znaczek_zatrzymania(powod: str) -> str:
    """Krótki napis na znaczek zaczynający się od „Zatrzymane” i nazywający przyczynę; nigdy nie zwraca „Wstrzymana”."""
    p = " ".join((powod or "").split())
    if not p:
        return NAZWY_STANOW[st.ZATRZYMANA]
    if ref := migracja_kanalu.numer_powtorki(p):
        return f"Zatrzymane: Powtórka oferty {ref}"
    low = p.lower()
    if re.match(r"^ocena\s+\d+%", low):
        return "Zatrzymane: Ocena poniżej progu"
    if low.startswith("ocena brak procentu"):
        return "Zatrzymane: Brak procentu dopasowania"
    if low.startswith("bieg przerwany"):
        return "Zatrzymane: Przerwane w trakcie"
    if czy_odwolana_zgoda_chatgpt(p):
        return "Zatrzymane: Wymaga ponownego zalogowania ChatGPT"
    if m := _RX_KROK.match(p):
        s = m.group(2).lower()
        if any(f in s for f in ("przekroczony czas", "timeouterror", "timeoutexpired", "limit czasu")):
            return "Zatrzymane: Przekroczony limit czasu"
        return "Zatrzymane: Model AI nie odpowiedział" if "bladmodelu" in s else "Zatrzymane: Błąd podczas przygotowania"
    if low.startswith("sesja ") and "wygasła" in low:
        return "Zatrzymane: Sesja na portalu wygasła"
    for poczatek, nazwa in ZNACZKI_ZATRZYMAN:
        if low.startswith(poczatek):
            return f"Zatrzymane: {nazwa}"
    ocz = re.sub(r"\bteczka\s*:|\b(?:pytania\.md|BladModelu|krok(?:u)?)\b", "", p, flags=re.I)
    ocz = " ".join(ocz.split()).strip(" ,:;-.")
    return f"Zatrzymane: {ocz[:60]}" if len(ocz) > 2 else NAZWY_STANOW[st.ZATRZYMANA]


def stan_odpowiedzi_wyslanej(
    stan: str, z: dict | None, odpowiedz: dict | None = None
) -> tuple[str, str, str]:
    """(klucz_filtra, opis_zdarzenia, cytat) dla ekranu Wysłane i opisu wysłanej oferty."""
    zd = z or {}
    z_poczty = zd.get("potwierdzenie") or ""
    cytat = z_poczty or ((zd.get("dowod") or {}).get("potwierdzenie") or {}).get("cytat") or ""
    klucz = (odpowiedz or {}).get("stan") or "czeka"
    if klucz not in ("czeka", "rozmowa", "odmowa", "zamkniete"):
        klucz = "czeka"
    if not z_poczty and cytat.startswith("SMTP przyjął wiadomość "):
        return klucz, "Serwer poczty przyjął wiadomość.", ""
    if cytat:
        return klucz, "Firma potwierdziła odbiór.", cytat
    if stan == st.WYSLANA_NIEPOTW:
        return klucz, "Wysłane, ale nie mam potwierdzenia. Sprawdź swoją skrzynkę.", ""
    return klucz, "" if klucz != "czeka" else "Brak odpowiedzi", ""


def opisz(
    stan: str, powod: str = "", kroki: list[dict] | None = None, kat: Path | None = None, *,
    o: dict | None = None, z: dict | None = None, dzis: datetime.date | None = None,
    klucz: str | None = None, zmieniono: str = "",
) -> OpisStanu:
    """Zwraca spójny opis stanu oferty (`OpisStanu`) dla każdego ekranu panelu."""
    jest_cv, dane_o = ma_cv(kat), o or {}
    if stan == st.ZATRZYMANA:
        if ref := migracja_kanalu.powtorka_oferty(dane_o, powod):
            return OpisStanu(
                stan, f"Zatrzymane: Powtórka oferty {ref}", "bg-secondary-lt", "info-circle",
                f"Ta oferta jest powtórką oferty {ref}.", f"Otwórz ofertę {ref} albo odrzuć powtórkę.",
                ("odrzuc",), jest_cv, False, None, "warn", powtorka=ref,
            )
        jest_kanal = czy_krok_kanal(stan, powod, kroki)
        zd = powod_zatrzymania(powod) or "Przygotowanie dokumentów zostało zatrzymane; możesz wznowić pisanie albo odrzucić ofertę."
        cs, cz = _rozdziel_zdanie(zd)
        por = wyciagnij_porownanie_kanalu(dane_o, powod, kat) if jest_kanal else None
        tech = (not jest_kanal) and (not z) and pw.czy_blad_techniczny(powod, kroki, kat)
        kontrola = "" if (jest_kanal or z or tech) else kontrola_do_pominiecia(powod)
        ocena = kp.ocena_ponizej_progu(powod, kat) if kontrola == "ocena" else None
        if kontrola:
            cs, cz = (ocena.co_sie_stalo() if ocena else cs), "Możesz pisać mimo to albo odrzucić ofertę."
        if jest_kanal:
            akcje = ("pisz_mimo_to", "pisz_z_linkiem", "odrzuc")
        elif z:
            akcje = ("wyslij", "proba", "reczna", "odrzuc")
        elif tech:
            akcje = ("wznow", "odrzuc")
        elif kontrola:
            akcje = ("pisz_mimo_to", "odrzuc")
        else:
            akcje = ("odrzuc",)
        if not jest_kanal and not z and czy_odwolana_zgoda_chatgpt(powod):
            akcje = ("zaloguj_ponownie", *akcje)
        return OpisStanu(stan, znaczek_zatrzymania(powod), "bg-yellow-lt", "alert-triangle", cs, cz, akcje, jest_cv, jest_kanal, por, "warn", kontrola, ocena)
    if stan == st.DECYZJA:
        ile = roz.policz_otwarte(kat, wstrzymuje=True)
        if not ile and (m_ile := re.search(r":\s*(\d+)", powod or "")):
            ile = int(m_ile.group(1))
        zn = f"Czeka na Twoją decyzję: {ile}" if ile else "Czeka na Twoją decyzję"
        cs = (
            f"Kontrola wymaga rozstrzygnięcia {ile} {liczebnik(ile, 'pozycji', 'pozycji', 'pozycji')}."
            if ile
            else "Potok czeka na Twoje rozstrzygnięcie."
        )
        cz = "Rozstrzygnij każdą pozycję przyciskiem na stronie oferty, aby dokończyć dokumenty."
        return OpisStanu(stan, zn, "bg-yellow-lt", "alert-circle", cs, cz, ("rozstrzygnij", "odrzuc"), jest_cv, False, None, "warn", liczba_decyzji=ile)
    if stan == st.CZEKA:
        zd = powod_zatrzymania(powod) or "Potrzebne są Twoje odpowiedzi; otwórz pytania i zapisz odpowiedzi, aby dokończyć CV."
        cs, cz = _rozdziel_zdanie(zd)
        return OpisStanu(stan, "Czeka na Twoje odpowiedzi", "bg-yellow-lt", "alert-circle", cs, cz, ("odpowiedz", "odrzuc"), jest_cv, False, None, "warn")
    if stan == st.CV_GOTOWE:
        if bl := obl.odczytaj(kat, powod):
            return OpisStanu(
                stan, obl.ZNACZEK_BRAK_LINKU, "bg-yellow-lt", "alert-triangle",
                f"CV i list gotowe, ale brak linku do wysyłki ({obl.powod_czytelny(bl)}).",
                "Podaj link do formularza, aby wysłać zgłoszenie, albo odrzuć ofertę.",
                ("odrzuc",), jest_cv, False, None, "warn", brak_linku=bl,
            )
        return OpisStanu(stan, "CV gotowe", "bg-green-lt", "check", "CV i list gotowe.", "Przejrzyj dokumenty i wyślij zgłoszenie albo odrzuć ofertę.", ("wyslij", "proba", "reczna", "odrzuc"), jest_cv, False, None, "ok")
    if stan == st.WYSLANA:
        kiedy = _kiedy(zmieniono, dzis)
        potw = bool(z and (z.get("potwierdzenie") or (z.get("dowod") or {}).get("potwierdzenie", {}).get("cytat")))
        cs = (f"Wysłane {kiedy}. " if kiedy else "Wysłane. ") + ("Firma potwierdziła odbiór." if potw else "Czekamy na odpowiedź.")
        return OpisStanu(stan, "Wysłane", "bg-purple-lt", "send", cs, "Zdjęcia ekranu z wysyłki są na stronie oferty.", (), jest_cv, False, None, "ok")
    if stan == st.WYSLANA_NIEPOTW:
        kiedy = _kiedy(zmieniono, dzis)
        cs = f"Wysłane {kiedy}, bez potwierdzenia." if kiedy else "Wysłane, bez potwierdzenia."
        return OpisStanu(stan, "Wysłane, bez potwierdzenia", "bg-yellow-lt", "alert-triangle", cs, "Sprawdź swoją skrzynkę. Zdjęcia ekranu są na stronie oferty.", (), jest_cv, False, None, "warn")
    if stan == st.DO_WYSYLKI and wp.nieprzyjete(z):
        return OpisStanu(stan, wp.NIKT_NIE_PRZYJAL, "bg-yellow-lt", "alert-triangle", wp.ZDANIE_NIEPRZYJETE,
                         "Wyślij zgłoszenie sam albo odrzuć ofertę.", ("sam", "odrzuc"), jest_cv, False, None, "warn")
    proste = {
        st.WYBRANA: ("Wybrana, pisanie CV zacznie się wkrótce", "bg-azure-lt", "clock", "Oferta jest w kolejce do napisania CV.", "Pisanie zacznie się wkrótce.", ()),
        st.ZWIAD: ("Sprawdzanie formularza", "bg-azure-lt", "clock", "Automat sprawdza formularz firmy.", "Poczekaj na zakończenie sprawdzenia.", ()),
        st.CV_W_TOKU: ("Pisanie CV i listu", "bg-azure-lt", "clock", "Powstaje CV i list motywacyjny.", "Poczekaj na zakończenie pisania.", ()),
        st.PROBA: ("Po próbie wypełnienia", "bg-azure-lt", "eye", "Próba wypełnienia formularza jest gotowa; nic nie zostało wysłane.", "Sprawdź zdjęcia ekranu i wyślij zgłoszenie albo odrzuć ofertę.", ("wyslij", "proba", "reczna", "odrzuc")),
        st.DO_WYSYLKI: ("Czeka na wysyłkę", "bg-azure-lt", "send", "Zgłoszenie czeka w kolejce do wysłania.", "Zajmie się nim agent na komputerze z przeglądarką.", ("cofnij", "odrzuc")),
        st.W_WYSYLCE: ("Wysyłanie trwa", "bg-azure-lt", "send", "Agent wysyła teraz zgłoszenie.", "Poczekaj na potwierdzenie wysyłki.", ()),
        st.ODRZUCONA: (NAZWY_STANOW[st.ODRZUCONA], "bg-secondary-lt", "x", zdanie_odrzucenia(powod, zmieniono, dzis), "", ()),
        st.POMINIETA: (NAZWY_STANOW[st.POMINIETA], "bg-secondary-lt", "info-circle", "Oferta została pominięta przez automat.", "Możesz zlecić napisanie CV mimo to.", ("mimo",)),
    }
    if stan in proste:
        zn, kl, ik, cs, cz, ak = proste[stan]
        return OpisStanu(stan, zn, kl, ik, cs, cz, ak, jest_cv)
    if klucz == "pominiete":
        return OpisStanu(st.POMINIETA, NAZWY_STANOW[st.POMINIETA], "bg-secondary-lt", "info-circle", "Oferta została pominięta przez automat.", "Możesz zlecić napisanie CV mimo to.", ("mimo",), jest_cv)
    if dane_o:
        wolna = om.stan_wolnej(dane_o)
        mapa_wolnych = {
            NAZWY_STANOW[st.WYSLANA]: (st.WYSLANA, "bg-purple-lt", "send", "Zgłoszenie zostało wysłane.", "", ()),
            NAZWY_STANOW[st.ODRZUCONA]: (st.ODRZUCONA, "bg-secondary-lt", "x", odrzucenie_z_magazynu(dane_o.get("status", ""), dzis) or "Oferta została odrzucona przez Ciebie.", "", ()),
            NAZWY_STANOW[st.POMINIETA]: (st.POMINIETA, "bg-secondary-lt", "info-circle", "Oferta została pominięta przez automat.", "Możesz zlecić napisanie CV mimo to.", ("mimo",)),
            "Nieoceniona": (st.NOWA, "bg-yellow-lt", "alert-circle", "Model AI nie ocenił tej oferty.", "Przejrzyj ogłoszenie samodzielnie.", ("napisz", "odrzuc")),
        }
        if wolna in mapa_wolnych:
            s_w, kl, ik, cs, cz, ak = mapa_wolnych[wolna]
            return OpisStanu(s_w, wolna, kl, ik, cs, cz, ak, jest_cv)
    if klucz == "do_potwierdzenia":
        return OpisStanu(st.NOWA, "Do potwierdzenia", "bg-yellow-lt", "alert-circle", "Automat nie był pewien, czy ta oferta pasuje.", "Sprawdź ogłoszenie i zdecyduj, czy napisać CV.", ("napisz", "odrzuc"), jest_cv)
    return OpisStanu(st.NOWA, NAZWY_STANOW[st.NOWA], "bg-blue-lt", "info-circle", "Oferta czeka na Twoją decyzję.", "Zleć napisanie CV albo pomiń ofertę.", ("napisz", "odrzuc"), jest_cv)
