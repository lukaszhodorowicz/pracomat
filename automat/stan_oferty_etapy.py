"""Stan 6 etapów przygotowania i wysyłki na ekranie Teczka oferty (makieta teczka-oferty.html)."""

from __future__ import annotations

from pathlib import Path

from automat import oferta_brak_linku as obl, oferty_filtry as of, oferty_magazyn as om, rozstrzygniecia as roz, stan as st
from automat.oferta_podglad import pliki_wysylki_teczki
from odsiew import dopasowanie_magazyn

PO_CV = (st.CV_GOTOWE, st.PROBA, st.DO_WYSYLKI, st.W_WYSYLCE, st.WYSLANA, st.WYSLANA_NIEPOTW)


def etapy_potoku(
    stan: str, powod: str, mapa_krokow: dict, o: dict, kat: Path | None, z: dict | None
) -> list[tuple[str, str]]:
    """6 etapów paska kroków z makiety: Wybór oferty → Zwiad formularza → Ocena i firma → CV i list → Kontrola → Wysyłka."""
    po_cv = stan in PO_CV
    wys = pliki_wysylki_teczki(kat)
    brak_linku = bool(stan == st.CV_GOTOWE and obl.odczytaj(kat, powod))

    def grupa(klucze: tuple[str, ...], gotowe: bool) -> str:
        stany = [mapa_krokow[x]["stan"] for x in klucze if x in mapa_krokow]
        if "blad" in stany:
            return "blad"
        if "decyzja" in stany:
            return "decyzja"
        if "trwa" in stany:
            return "trwa"
        if gotowe or (stany and all(x == "gotowe" for x in stany)):
            return "gotowe"
        return "czeka"

    wybrana_w_potoku = bool(stan and stan not in (st.NOWA, st.POMINIETA)) or om.zajeta(o) == "Wysłane"
    wybor = grupa(("wiersz", "tryb", "zywotnosc", "oferta"), wybrana_w_potoku)

    ma_zwiad = bool(kat and (kat / "formularz.json").is_file()) or (po_cv and not brak_linku)
    if brak_linku:
        zwiad = "blad"
    elif roz.otwarte(kat, "kanal", wstrzymuje=True):
        zwiad = "decyzja"
    else:
        zwiad = grupa(("kanal", "formularz"), ma_zwiad)

    dop = dopasowanie_magazyn.odczytaj(o)
    ma_dopasowanie = bool(dop and dop.get("stan") == "ok" and dop.get("procent") is not None)
    ma_ocene_wstepna = (
        ma_dopasowanie
        or of.ocena_procent(o) >= 0
        or (bool(o.get("triaz")) and om.ocena_slowem(o.get("triaz", ""), o.get("powod_odsiewu", "")) != "Bez oceny")
    )
    ma_ocene = bool(kat and (kat / "ocena.md").is_file()) or po_cv or ma_ocene_wstepna
    ma_firme = bool(kat and (kat / "research-firmy.md").is_file()) or po_cv
    ocena_firma = grupa(("ocena", "research"), ma_ocene and ma_firme)
    if ocena_firma == "czeka" and ma_ocene and not wybrana_w_potoku:
        ocena_firma = "gotowe"

    ma_cv = bool(kat and ((kat / "cv-dopasowane.md").is_file() or wys["cv_pdf"]))
    ma_list = bool(kat and ((kat / "list-motywacyjny.md").is_file() or wys["list_pdf"] or wys["list_pominiety"]))
    cv_list = grupa(("cv", "list"), (ma_cv and ma_list) or po_cv)

    spor = stan == st.ZATRZYMANA and "spór filtrów" in str(powod or "").lower()
    kontrola = (
        "blad"
        if spor
        else grupa(
            ("odpowiedzi", "jak-aplikowac", "weryfikacja", "pdf", "wyjscie"),
            bool(kat and (kat / "weryfikacja.md").is_file()) or po_cv,
        )
    )
    if stan == st.DECYZJA and (
        roz.otwarte(kat, "weryfikacja", wstrzymuje=True) or "decyzja" not in (wybor, zwiad, ocena_firma, cv_list)
    ):
        kontrola = "decyzja"

    if stan in (st.WYSLANA, st.WYSLANA_NIEPOTW) or om.zajeta(o) == "Wysłane":
        wysylka = "gotowe"
    elif stan in (st.DO_WYSYLKI, st.W_WYSYLCE):
        wysylka = "trwa"
    elif stan == st.ZATRZYMANA and z:
        wysylka = "blad"
    else:
        wysylka = "czeka"

    return [
        ("Wybór oferty", wybor),
        ("Zwiad formularza", zwiad),
        ("Ocena i firma", ocena_firma),
        ("CV i list", cv_list),
        ("Kontrola", kontrola),
        ("Wysyłka", wysylka),
    ]
