"""Pozycje ekranu Do zrobienia (`/`): karty ofert z tagami, panelem `.score-panel` i kompaktowymi pigułkami akcji."""

from __future__ import annotations

import re
from html import escape

from automat import (
    dubel,
    dubel_teksty,
    dzis_blokady as db,
    dzis_karta as dk,
    dzis_ocena as do,
    dzis_szczegoly as ds,
    odrzuc_modal,
    oferta_wysle_sam as wysle_sam,
    oferta_brak_linku as obl,
    ogloszenie_wygaslo as ogw,
    powrot,
    rama,
    strona_dubel as sd,
    strona_szablon as sz,
    wysylka_obsluga as wo,
)
from automat.strona_teczki import akcje_oferty
from automat.strona_widok import Widok


def licz(n: int, *formy: str) -> str:
    return f"{n} {sz.liczebnik(n, *formy)}"


def _pierwsze_zdanie(tekst: str) -> str:
    t = " ".join(str(tekst or "").split())
    return re.split(r"(?<=[.!?])\s+", t, maxsplit=1)[0] if t else ""


def pozycja(
    o: dict,
    zdanie: str,
    glowny: str,
    poboczny: str,
    *,
    plakietki: list[tuple[str, str]] | None = None,
    etykieta_oceny: str = "",
    sprawdzenia: list[tuple[str, str]] | None = None,
) -> str:
    """Karta oferty z ciemnozielonym panelem `.score-panel` („Do wysłania” i „Nowe oferty”)."""
    adres = powrot.do_oferty(o["tab"], o["id"], "./")
    if o.get("wygaslo"):
        plakietki = [("amber", "Ogłoszenie wygasło")]
    return dk.karta_oferty(
        o, adres, zdanie, glowny, poboczny,
        tagi_karty=plakietki or [], etykieta_oceny=etykieta_oceny, sprawdzenia=sprawdzenia,
    )


def pytanie(o: dict, zdanie: str, glowny: str, poboczny: str) -> str:
    """Wiersz z sekcji „Szybkie pytania tak/nie”."""
    return dk.wiersz_pytania(o, powrot.do_oferty(o["tab"], o["id"], "./"), zdanie, glowny, poboczny)


def _link_glowny(adres: str, etykieta: str, *, tooltip: str = "") -> str:
    tip = rama.atrybuty_podpowiedzi(tooltip, "top") if tooltip else ""
    return dk.guzik_link(adres, etykieta, "btn-primary cv-btn-primary", f" data-glowny{tip}")


def _form_glowny(akcja: str, o: dict, w: Widok, etykieta: str, *, tooltip: str = "") -> str:
    tip = rama.atrybuty_podpowiedzi(tooltip, "top") if tooltip else ""
    return ds.formularz_klik(
        akcja, o, w.zn, w.aktywna, etykieta=etykieta, z_ikona=False,
        klasa="btn-primary cv-btn-primary", klasa_form="cv-dzis-glowny-form", atrybuty=f"data-glowny{tip}",
    )


def _odrzuc_poboczny(w: Widok, o: dict, modale: list[str]) -> str:
    modal_id = odrzuc_modal.id_modala(o) + "-dzis"
    modale.append(odrzuc_modal.modal(o, w.zn, w.aktywna, w.powody, modal_id))
    return odrzuc_modal.przycisk(
        modal_id, w.aktywna, klasa="btn-ghost-danger cv-dzis-pob", z_ikona=False, etykieta="Odrzuć ofertę"
    )


def _zapytaj_asystenta(w: Widok, o: dict) -> str:
    wyl = "" if w.aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    opis_oferty = f"{o.get('tytul') or 'Oferta'} w {o.get('firma') or ''}".strip()
    pola = "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(val), quote=True)}">'
        for n, val in (("akcja", "zapytaj"), ("tab", o["tab"]), ("wiersz", o["id"]), ("znacznik", w.zn))
    )
    return (
        f'<form method="post" action="klik" data-agent-otworz data-dzis-zapytaj="{escape(opis_oferty, quote=True)}" '
        f'class="cv-dzis-pob-form">{pola}'
        f'<button type="submit" class="btn-subtle cv-dzis-pob"{wyl}>✦ Zapytaj asystenta</button></form>'
    )


def gotowe(w: Widok, o: dict, modale: list[str]) -> str:
    """Karta „Do wysłania”: para tagów, pełny `.score-panel` i 3 pigułki (Odrzuć, Wyślę sam, Wyślij CV)."""
    adres = powrot.do_oferty(o["tab"], o["id"], "./")
    kat = w.teczki_ofert.get((o["tab"], o["id"]))
    akcje = dict(akcje_oferty(w.s, o, w.poziom, w.milczenie, w.z_panelu, kat=kat, kon=w.kon))
    zal_tip = do.zalaczniki_tooltip(kat)
    poboczne = _odrzuc_poboczny(w, o, modale) if "odrzuc" in akcje else ""
    if o.get("wygaslo"):
        return pozycja(
            o, ogw.ZDANIE, _link_glowny(adres, "Zobacz ofertę"), poboczne,
            etykieta_oceny="Ogłoszenie wygasło", sprawdzenia=do.sprawdzenia_gotowe(o, kat, False),
        )
    a = w.s.aplikacja(o["tab"], o["id"]) or {}
    if "reczna" in akcje and wo.AKCJA_FORMULARZ not in akcje:  # główne „Wyślę sam” już jest
        tip = rama.atrybuty_podpowiedzi(zal_tip, "top").lstrip() if zal_tip else ""
        poboczne += ds.formularz_klik(
            "reczna", o, w.zn, w.aktywna, etykieta="Wyślę sam", z_ikona=False,
            klasa="btn-subtle cv-dzis-pob", atrybuty=tip,
        )
    if bl := obl.odczytaj(kat, str(a.get("powod") or "")):
        return pozycja(
            o,
            f"{obl.ZNACZEK_BRAK_LINKU} ({obl.powod_czytelny(bl)}).",
            _link_glowny(powrot.do_oferty(o["tab"], o["id"], "./", "#wybierz-link"), "Podaj link do formularza", tooltip=zal_tip),
            poboczne,
            plakietki=[("mint", "Gotowe CV"), ("amber", "Brakuje linku do formularza")],
            etykieta_oceny="Czeka na link",
            sprawdzenia=do.sprawdzenia_gotowe(o, kat, True),
        )
    zdanie = "CV i list do tej oferty są gotowe. Sprawdź pliki i wyślij zgłoszenie."
    if sam := akcje.get(wo.AKCJA_FORMULARZ):  # program wysyłki nie wyśle: formularz i pliki w karcie wysyłki
        zdanie = f"CV i list są gotowe. {sam}"
        glowny = _link_glowny(powrot.do_oferty(o["tab"], o["id"], "./", wysle_sam.KOTWICA), "Wyślę sam", tooltip=zal_tip)
    else:
        glowny = (
            _form_glowny("wyslij", o, w, "Wyślij CV", tooltip=zal_tip)
            if "wyslij" in akcje
            else _link_glowny(adres, "Wyślij CV", tooltip=zal_tip)
        )
    czas = do.czas_relatywny(str(a.get("zmieniono") or o.get("pobrano") or ""), w.dzis_warszawa)
    tag_status = ("mint", "Gotowe CV i list" if do.ma_list_w_teczce(kat) or not kat else "Gotowe CV")
    tag_czas = ("", f"Sprawdzone {czas}" if czas else "Sprawdzone dziś")
    return pozycja(
        o,
        zdanie,
        glowny,
        poboczne,
        plakietki=[tag_status, tag_czas],
        etykieta_oceny="Gotowe do wysyłki",
        sprawdzenia=do.sprawdzenia_gotowe(o, kat, False),
    )


def blokada(w: Widok, o: dict, modale: list[str]) -> str:
    """Pozycja „Automat potrzebuje Twojej decyzji” (deleguje do `dzis_blokady.blokada`)."""
    return db.blokada(w, o, modale, _odrzuc_poboczny)


def nowa(w: Widok, o: dict, modale: list[str]) -> str:
    """Pozycja „Nowe oferty warte uwagi”: para tagów, `✦ Zapytaj asystenta`, `.score-panel` i „Pisz CV”."""
    adres = powrot.do_oferty(o["tab"], o["id"], "./")
    poboczny = _odrzuc_poboczny(w, o, modale) + _zapytaj_asystenta(w, o)
    sprawdz = do.sprawdzenia_nowa(w, o)
    if o.get("wygaslo"):
        return pozycja(o, ogw.ZDANIE, _link_glowny(adres, "Zobacz ofertę"), poboczny, sprawdzenia=sprawdz)

    czas = do.czas_relatywny(str(o.get("pobrano") or o.get("dzien") or ""), w.dzis_warszawa)
    tag_czas = ("", czas or "Nowa oferta")
    ocena = f"Ocena dopasowania {o['ocena_num']:.0f}%."
    t = sd.trafienie(w, o)
    if t is not None and t.rodzaj == "cv_napisane":
        d = dubel_teksty.data_pl(t.data)
        firma_kr = (str(o.get("firma") or "").split()[:1] or [""])[0]
        if d:
            zdanie = f"{ocena} Masz już CV do tej firmy z {d}; automat może je dopasować do tej oferty."
            etykieta = f"Dopasuj CV z {d}"
            tag_kontekst = ("mint", f"Masz już CV dla {firma_kr} z {d}" if firma_kr else f"Masz już CV z {d}")
        else:
            zdanie = f"{ocena} Masz już starsze CV do tej firmy; automat może je dopasować do tej oferty."
            etykieta = "Dopasuj poprzednie CV"
            tag_kontekst = ("mint", f"Masz już CV dla {firma_kr}" if firma_kr else "Masz już wcześniejsze CV")
        return pozycja(
            o, zdanie,
            _form_glowny("aktualizuj", o, w, etykieta, tooltip="Możesz użyć bazy z poprzedniego CV dla tej firmy"),
            poboczny, plakietki=[tag_czas, tag_kontekst], sprawdzenia=sprawdz,
        )

    if t is not None and t.rodzaj != "podobne":
        prog = w.kon.dane.get("dni_aktualizacji_cv", dubel.DNI_DOMYSLNIE)
        return pozycja(
            o, f"{ocena} {dubel_teksty.opis(t, prog)}", _link_glowny(adres, "Zobacz ofertę"),
            poboczny, plakietki=[tag_czas, ("amber", "Duplikat ogłoszenia")], sprawdzenia=sprawdz,
        )

    tryb_low = str(o.get("work_mode") or "").strip().lower()
    if any(s in tryb_low for s in ("hybryd", "biur", "stacjon")):
        tag_kontekst = ("", str(o.get("work_mode") or "").strip())
    else:
        tag_kontekst = ("mint", "Nowa oferta")
    powod, _ = ds.rozdziel_powod_i_cytat(o.get("powod_odsiewu") or "")
    pierwsze = _pierwsze_zdanie(powod)
    zdanie = f"{ocena} {pierwsze}" if pierwsze else ocena
    return pozycja(
        o, zdanie, _form_glowny("napisz", o, w, "Pisz CV", tooltip="Aktywne ogłoszenie bezpośrednie"),
        poboczny, plakietki=[tag_czas, tag_kontekst], sprawdzenia=sprawdz,
    )
