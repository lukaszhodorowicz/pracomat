"""Brak linku do wysyłki przy gotowym CV oraz powtórki: odczyt, karty panelu i zapis podanego linku."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from html import escape
from pathlib import Path
from urllib.parse import urlparse

from automat import powrot, pracuj_aplikacja as pa, stan as st, teczka
from automat.ikony import ikona
from automat.konfiguracja import system_dla_adresu
from automat.magazyn import ZRODLO_STRONA

ZNACZEK_BRAK_LINKU = "Brak linku do wysyłki: podaj link do formularza"
PREFIKS_POWODU = "brak linku do wysyłki:"
AKCJA_ZAPISZ_LINK = "zapisz_link_wysylki"
_RX_TECZKA = re.compile(r"\s*\(teczka:[^)]*\)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class BrakLinkuWysylki:
    """Powód braku linku do wysyłki przeniesiony z kroku kanału do gotowego CV."""

    powod: str
    szczegol: str = ""
    url: str = ""
    strona_tytul: str = ""
    strona_firma: str = ""


def _z_slownika(d: dict) -> BrakLinkuWysylki | None:
    powod = str(d.get("powod") or "").strip()
    if not powod:
        return None
    return BrakLinkuWysylki(
        powod=powod,
        szczegol=str(d.get("szczegol") or "").strip(),
        url=str(d.get("url") or "").strip(),
        strona_tytul=str(d.get("strona_tytul") or "").strip(),
        strona_firma=str(d.get("strona_firma") or "").strip(),
    )


def odczytaj(kat: Path | None, powod: str = "") -> BrakLinkuWysylki | None:
    """Zwraca `BrakLinkuWysylki`, gdy gotowe CV czeka na link do formularza; None, gdy link jest ustawiony."""
    if kat and (kat / "do-wysylki.json").is_file():
        try:
            dw = json.loads((kat / "do-wysylki.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            dw = {}
        if isinstance(dw, dict):
            url = str(dw.get("kanal_url") or "").strip()
            if url.startswith(("http://", "https://", "mailto:")) and not dw.get("brak_linku_wysylki"):
                return None
            if isinstance(dw.get("brak_linku_wysylki"), dict):
                if bl := _z_slownika(dw["brak_linku_wysylki"]):
                    return bl
    p = " ".join(str(powod or "").split())
    if p.lower().startswith(PREFIKS_POWODU):
        reszta = _RX_TECZKA.sub("", p[len(PREFIKS_POWODU) :]).strip()
        return BrakLinkuWysylki(powod=reszta or "brak formularza")
    return None


def powod_czytelny(b: BrakLinkuWysylki) -> str:
    """Zwięzły opis przyczyny braku linku z kroku kanału."""
    if b.szczegol and b.szczegol not in b.powod:
        return f"{b.powod}: {b.szczegol}"
    return b.powod


def _link_zew(url: str, napis: str) -> str:
    if not url.startswith(("http://", "https://")):
        return ""
    return (
        f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer" class="cv-kanal-url">'
        f'{escape(napis)}{ikona("external-link", 14)}</a>'
    )


def karta_braku_linku(
    b: BrakLinkuWysylki,
    tab: int,
    wiersz: int,
    zn: str,
    aktywna: bool,
    *,
    o: dict | None = None,
    id_prefiks: str = "brak-linku",
) -> str:
    """Karta przy gotowym CV: znak braku linku, powód z kroku kanału i pole na zapis linku do wysyłki."""
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    pole_id = f"{id_prefiks}-url-{int(tab)}-{int(wiersz)}"
    propozycja = b.url if b.powod.startswith("kanał: zwiad znalazł niepewny adres") else ""
    ukryte = "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(v), quote=True)}">'
        for n, v in (("akcja", AKCJA_ZAPISZ_LINK), ("tab", tab), ("wiersz", wiersz), ("znacznik", zn))
    )
    ogl_url = str((o or {}).get("url") or "").strip()
    linki = []
    if ogl_url.startswith(("http://", "https://")):
        linki.append(f"<span>Ogłoszenie: {_link_zew(ogl_url, ogl_url)}</span>")
    if b.url.startswith(("http://", "https://")) and b.url != ogl_url:
        etyk = f"{b.strona_tytul} ({b.strona_firma})" if b.strona_tytul and b.strona_firma else b.url
        linki.append(f"<span>Sprawdzona strona: {_link_zew(b.url, etyk)}</span>")
    linki_html = f'<div class="d-flex flex-column gap-1 mb-2">{"".join(linki)}</div>' if linki else ""
    return (
        '<section class="card cv-kanal-card"><div class="card-body cv-kanal-body">'
        f'<p class="cv-kanal-head">{ikona("alert-triangle", 20)}<span>{escape(ZNACZEK_BRAK_LINKU)}</span></p>'
        f'<p class="cv-kanal-what">CV i list są gotowe, ale wysyłka czeka na link do formularza. '
        f'Powód z kroku kanału: {escape(powod_czytelny(b))}.</p>'
        f"{linki_html}"
        f'<form method="post" action="klik" class="cv-kanal-link-form">{ukryte}'
        f'<label class="form-label cv-kanal-link-lbl" for="{escape(pole_id, quote=True)}">'
        "Link do formularza wysyłki</label>"
        '<div class="input-group">'
        f'<input id="{escape(pole_id, quote=True)}" type="url" name="kanal_url" class="form-control" '
        f'placeholder="https://..." value="{escape(propozycja, quote=True)}" required{wyl}>'
        f'<button type="submit" class="btn btn-primary"{wyl}>{ikona("send", 16)}Zapisz link do wysyłki</button>'
        "</div></form></div></section>"
    )


def karta_powtorki(ref: str, *, wroc: str = "") -> str:
    """Karta dla oferty będącej powtórką innego wiersza z odnośnikiem do pierwowzoru."""
    czesci = ref.split("/", 1)
    if len(czesci) == 2 and czesci[0].isdigit() and czesci[1].isdigit():
        cel = powrot.do_oferty(int(czesci[0]), int(czesci[1]), wroc)
        przycisk = f'<a class="btn btn-primary" href="{escape(cel, quote=True)}">Otwórz ofertę {escape(ref)}</a>'
    else:
        przycisk = ""
    return (
        '<section class="card cv-kanal-card"><div class="card-body cv-kanal-body">'
        f'<p class="cv-kanal-head">{ikona("info-circle", 20)}<span>Powtórka oferty {escape(ref)}</span></p>'
        f'<p class="cv-kanal-what">Ta oferta jest powtórką oferty {escape(ref)}, więc nie została wznowiona do pisania CV.</p>'
        f'{f"<div class=cv-kanal-acts>{przycisk}</div>" if przycisk else ""}'
        "</div></section>"
    )


def karta_ekranu_oferty(opis_st, tab: int, wiersz: int, zn: str, aktywna: bool, *, o: dict | None = None, wroc: str = "") -> str:
    """Zwraca kartę braku linku albo kartę powtórki dla ekranu oferty (albo pusty napis)."""
    if not opis_st:
        return ""
    if opis_st.brak_linku:
        return karta_braku_linku(opis_st.brak_linku, tab, wiersz, zn, aktywna, o=o, id_prefiks="oferta-brak-linku")
    if opis_st.powtorka:
        return karta_powtorki(opis_st.powtorka, wroc=wroc)
    return ""


def zapisz_link(
    kon, stan: st.Stan, tab: int, wiersz: int, kanal_url: str, oferta: dict | None = None,
    *, kto: str = ZRODLO_STRONA, uzasadnienie: str = "",
) -> tuple[int, str]:
    """Zapisuje podany link formularza w `do-wysylki.json` i odblokowuje wysyłkę bez ponownego pisania CV."""
    url = str(kanal_url or "").strip()
    if not url.startswith(("http://", "https://", "mailto:")) or len(url) > 2000 or any(ch.isspace() for ch in url):
        return 400, "podaj poprawny adres http(s) albo mailto: formularza"
    teraz = stan.stan_wiersza(tab, wiersz)
    if teraz not in (st.CV_GOTOWE, st.PROBA):
        return 409, f"zapis linku do wysyłki działa przy gotowym CV (stan: {teraz})"
    kat = teczka.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz)
    if kat is None or not (kat / "do-wysylki.json").is_file():
        return 404, "nie znaleziono pliku do-wysylki.json tej oferty"
    dw = json.loads((kat / "do-wysylki.json").read_text(encoding="utf-8"))
    system = system_dla_adresu(kon.systemy, url)
    nazwa_sys = pa.nazwa_systemu(system.nazwa if system else ((urlparse(url).hostname or "").removeprefix("www.") or "formularz"))
    firma = str((oferta or {}).get("firma") or (stan.aplikacja(tab, wiersz) or {}).get("firma") or "").strip()
    dw["kanal_url"] = url
    dw["kanal"] = f"{nazwa_sys} ({firma})" if firma else nazwa_sys
    dw.pop("brak_linku_wysylki", None)
    teczka.zapisz(kat, "do-wysylki.json", dw)
    if (kat / "formularz.json").is_file():
        try:
            form = json.loads((kat / "formularz.json").read_text(encoding="utf-8"))
            if isinstance(form, dict):
                form["adres"] = url
                form["system"] = nazwa_sys
                form.pop("brak_linku_wysylki", None)
                teczka.zapisz(kat, "formularz.json", form)
        except (OSError, ValueError):
            pass
    stan.oznacz_powod(tab, wiersz, f"teczka: {kat.name}")
    stan.dziennik("kanal-url", tab, wiersz, teraz, teraz, url, kto, uzasadnienie=uzasadnienie)
    from automat import agent_propozycje, rozstrzygniecia as roz  # noqa: PLC0415

    if otw_k := roz.otwarte(kat, "kanal", wstrzymuje=True):
        lista_r = roz.wczytaj(kat)
        ids_k = {r["id"] for r in otw_k}
        czas = st.teraz()
        for r in lista_r:
            if r.get("id") in ids_k:
                r.update(odpowiedz="wlasny_link", wlasne_brzmienie=url, kto=kto, kiedy=czas, zastosowano=True)
        roz.zapisz(kat, lista_r)
    agent_propozycje.zamknij_dla_oferty(stan, tab, wiersz, rodzaje=(AKCJA_ZAPISZ_LINK,))
    return 303, "ok"
