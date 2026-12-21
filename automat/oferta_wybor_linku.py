"""Wybór adresu wysyłki na ekranie oferty: stan pytania, przyciski „Wybierz link” / „Dodaj link do formularza” i okienko.

Jedno źródło dla ekranu oferty (`oferta_ekran`, `oferta_naglowek`, `oferta_akcje`), ekranu Dziś (`dzis_blokady`)
oraz listy ofert (`oferty_tabela`). Obsługuje otwarte rozstrzygnięcia `rodzaj: kanal` (maks. 3 pasujące adresy),
braki linku przy gotowym CV (`zapisz_link_wysylki`) oraz zatrzymania `czy_pokazac_link_w_postepie` (`pisz_z_linkiem`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from html import escape
from pathlib import Path

from automat import oferta_brak_linku as obl, rama, rozstrzygniecia as roz, stan_oferty_opis as opis_stanu
from automat.dopasowanie_kanalu import host
from automat.ikony import ikona
from automat.rozstrzygniecia_kanal import jest_formularzem, nazwa_dla_czlowieka, portal_dla_adresu

MODAL_ID = "wybierz-link"
KOTWICA = f"#{MODAL_ID}"
MAKS_WIERSZY = 3
ZDANIE_WYBIERZ = "Wybierz, gdzie wysłać zgłoszenie"
ZDANIE_BRAK = "Brak linku formularza"
ETYKIETA_WYBIERZ = "Wybierz link"
ETYKIETA_DODAJ = "Dodaj link do formularza"


@dataclass(frozen=True)
class KandydatLinku:
    """Pojedynczy wiersz wyboru adresu w okienku „Gdzie wysłać zgłoszenie?”."""

    url: str
    dzialanie: str
    nazwa: str
    domena: str
    zrodlo: tuple[str, ...] = ()


@dataclass(frozen=True)
class StanWyboruLinku:
    """Opis otwartego pytania o adres wysyłki na ekranie oferty."""

    tryb: str  # "rozstrzygniecie" | "pisz_z_linkiem" | "brak_linku"
    kandydaci: tuple[KandydatLinku, ...]
    rid: str = ""
    wartosc_wlasne: str = ""
    powod_notatka: str = ""
    sprawdzona_url: str = ""
    sprawdzona_opis: str = ""

    @property
    def ma_kandydatow(self) -> bool: return bool(self.kandydaci)
    @property
    def ostrzezenie(self) -> str: return ZDANIE_WYBIERZ if self.ma_kandydatow else ZDANIE_BRAK
    @property
    def etykieta_przycisku(self) -> str: return ETYKIETA_WYBIERZ if self.ma_kandydatow else ETYKIETA_DODAJ
    @property
    def plakietka_naglowka(self) -> str: return "Wymaga Twojej uwagi"
    @property
    def podsumowanie_krokow(self) -> tuple[str, str]:
        return ("Czeka na wybór linku" if self.ma_kandydatow else "Wstrzymane · brak linku", "amber")
    @property
    def meta_zwiadu(self) -> str: return "Wybierz link" if self.ma_kandydatow else "Brak linku"


def _podpis_kandydata(k: KandydatLinku, oferta_url: str) -> str:
    """Domena z krótkim objaśnieniem jak w makiecie (formularz albo źródło oferty)."""
    dom, norm_k, norm_o = k.domena, k.url.split("#", 1)[0].rstrip("/").lower(), oferta_url.split("#", 1)[0].rstrip("/").lower()
    if k.nazwa == "Formularz pracodawcy" or jest_formularzem(k.url):
        dopisek = "otwiera się od razu formularz"
    elif (norm_o and norm_k == norm_o) or (
        (portal := portal_dla_adresu(k.url))
        and (portal == portal_dla_adresu(oferta_url) or any(z in ("zapisany kanał", "portal", "ogłoszenie") for z in k.zrodlo))
    ):
        dopisek = "stąd automat wziął ofertę"
    else:
        dopisek = ""
    return f"{dom}, {dopisek}" if (dom and dopisek) else (dom or dopisek)


def _poprawny_url(url: str) -> str:
    u = str(url or "").strip()
    return u if u.startswith(("http://", "https://")) else ""


def _adres_ze_zwiadu(kat: Path | None) -> str:
    try:
        zwiad = json.loads((kat / "_surowe" / "zwiad-kanalu.json").read_text(encoding="utf-8")) if kat else None
    except (OSError, ValueError):
        return ""
    return _poprawny_url(zwiad.get("kanal_url") or zwiad.get("url") or "") if isinstance(zwiad, dict) else ""


def _kandydaci_z_rozstrzygniecia(r: dict) -> tuple[KandydatLinku, ...]:
    opcje = r.get("odpowiedzi") or []
    odp_po_url = {
        str(o.get("wartosc") or "").strip(): str(o.get("dzialanie") or "")
        for o in opcje
        if str(o.get("dzialanie") or "").startswith("ta_sama_oferta") and o.get("wartosc")
    }
    wynik: list[KandydatLinku] = []
    widziane: set[str] = set()
    surowi = r.get("kandydaci")
    if isinstance(surowi, list) and surowi:
        for c in (x for x in surowi if isinstance(x, dict) and x.get("pasuje", True)):
            url = _poprawny_url(c.get("url") or "")
            dz = odp_po_url.get(url)
            if not url or url in widziane or not dz:
                continue
            widziane.add(url)
            wynik.append(KandydatLinku(
                url=url, dzialanie=dz,
                nazwa=str(c.get("nazwa") or "").strip() or nazwa_dla_czlowieka(url),
                domena=str(c.get("domena") or "").strip() or host(url),
                zrodlo=tuple(str(z) for z in (c.get("zrodlo") or ()) if z),
            ))
            if len(wynik) >= MAKS_WIERSZY:
                break
        return tuple(wynik)

    for o in opcje:
        dz = str(o.get("dzialanie") or "")
        if not dz.startswith("ta_sama_oferta"):
            continue
        url = _poprawny_url(o.get("wartosc") or "")
        if not url and dz == "ta_sama_oferta":
            url = _poprawny_url(((r.get("linki") or {}).get("strona") or {}).get("url") or "")
        if not url or url in widziane:
            continue
        widziane.add(url)
        wynik.append(KandydatLinku(url=url, dzialanie=dz, nazwa=nazwa_dla_czlowieka(url), domena=host(url)))
        if len(wynik) >= MAKS_WIERSZY:
            break
    return tuple(wynik)


def stan_wyboru(zrodlo_roz: Path | list[dict] | None, a: dict | None, opis_st, kat: Path | None) -> StanWyboruLinku | None:
    """Zwraca `StanWyboruLinku`, gdy oferta czeka na wybór lub podanie adresu wysyłki; inaczej None."""
    if opis_st and opis_st.brak_linku:
        bl = opis_st.brak_linku
        prop = _poprawny_url(bl.url) if bl.powod.startswith("kanał: zwiad znalazł niepewny adres") else ""
        etyk = f"{bl.strona_tytul} ({bl.strona_firma})" if bl.strona_tytul and bl.strona_firma else (bl.strona_tytul or bl.url)
        return StanWyboruLinku(
            "brak_linku", (), wartosc_wlasne=prop, powod_notatka=obl.powod_czytelny(bl),
            sprawdzona_url=_poprawny_url(bl.url), sprawdzona_opis=etyk,
        )
    if otw_kanal := [r for r in roz.otwarte(zrodlo_roz, wstrzymuje=True) if r.get("rodzaj") == "kanal"]:
        r = otw_kanal[-1]
        return StanWyboruLinku(
            "rozstrzygniecie", _kandydaci_z_rozstrzygniecia(r),
            rid=str(r["id"]), wartosc_wlasne=_poprawny_url(r.get("wartosc_wlasne") or ""),
        )
    if a and opis_stanu.czy_pokazac_link_w_postepie(a["stan"], str(a.get("powod") or "")):
        return StanWyboruLinku("pisz_z_linkiem", (), wartosc_wlasne=_adres_ze_zwiadu(kat))
    return None


def tylko_pytanie_o_adres(kat: Path | None) -> bool:
    """Czy jedyną otwartą pozycją wstrzymującą oferty jest pytanie o adres wysyłki (`rodzaj: kanal`)."""
    blokujace = roz.otwarte(kat, wstrzymuje=True)
    return bool(blokujace) and all(r.get("rodzaj") == "kanal" for r in blokujace)


def wybrany_adres_z_rozstrzygniec(kat: Path | None) -> str:
    """Ostatni adres zapisany przez użytkownika lub automat w zamkniętym pytaniu `rodzaj: kanal`."""
    for r in reversed(roz.rozstrzygniete(kat, "kanal")):
        if r.get("odpowiedz") == "wlasny_link":
            if u := _poprawny_url(r.get("wlasne_brzmienie") or ""):
                return u
        elif r.get("odpowiedz") == "ta_sama_oferta":
            u = _poprawny_url(r.get("wybrany_kanal_url") or ((r.get("linki") or {}).get("strona") or {}).get("url") or "")
            if u:
                return u
    return ""


def przycisk_naglowka(wybor: StanWyboruLinku) -> str:
    """Przycisk „Wybierz link” albo „Dodaj link do formularza” w nagłówku oferty w miejscu „Formularz pracodawcy”."""
    tip = rama.atrybuty_podpowiedzi(
        "Automat znalazł kilka adresów — kliknij, aby wybrać właściwy link." if wybor.ma_kandydatow
        else "Brak bezpośredniego linku — kliknij, aby wkleić adres formularza."
    )
    return (
        f'<button type="button" class="ext-link-btn missing" data-modal-otworz="{MODAL_ID}" '
        f'aria-haspopup="dialog" aria-controls="{MODAL_ID}"{tip}>'
        f'{ikona("plus", 13)}{escape(wybor.etykieta_przycisku)}</button>'
    )


def przycisk_decyzji(wybor: StanWyboruLinku) -> str:
    """Pulsujący główny przycisk w karcie „Decyzja i wysyłka” otwierający okienko wyboru adresu."""
    ik = "link" if wybor.ma_kandydatow else "plus"
    tip = rama.atrybuty_podpowiedzi(
        "Po wyborze automat sprawdzi formularz i odblokuje wysyłkę." if wybor.ma_kandydatow
        else "Wklej adres formularza, aby odblokować pisanie albo wysyłkę."
    )
    return (
        f'<button type="button" class="cv-btn-primary hero cv-act-main czeka-na-reakcje" '
        f'data-modal-otworz="{MODAL_ID}" aria-haspopup="dialog" aria-controls="{MODAL_ID}"{tip}>'
        f'{ikona(ik, 15)}<span>{escape(wybor.etykieta_przycisku)}</span></button>'
    )


def alert_decyzji(wybor: StanWyboruLinku) -> str:
    """Ostrzeżenie nad głównym przyciskiem w karcie „Decyzja i wysyłka”."""
    tip = rama.atrybuty_podpowiedzi(
        "Automat znalazł kilka adresów tej oferty i nie wie, którym wysłać zgłoszenie." if wybor.ma_kandydatow
        else (wybor.powod_notatka or "Dodaj adres formularza, aby automat sprawdził zgłoszenie i odblokował wysyłkę.")
    )
    return (
        f'<div class="inline-alert-box amber" tabindex="0"{tip}>'
        '<span class="status-icon-circle warn sm" aria-hidden="true">!</span>'
        f'<span><strong>{escape(wybor.ostrzezenie)}</strong></span></div>'
    )


def modal(wybor: StanWyboruLinku | None, o: dict, tab: int, wiersz: int, zn: str, aktywna: bool) -> str:
    """Okienko „Gdzie wysłać zgłoszenie?” z maks. 3 wierszami, opcją „Inny adres” i zapisem istniejącymi akcjami."""
    if wybor is None:
        return ""
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    wyl_pole = "" if aktywna else " disabled"
    tytul = str(o.get("tytul") or "").strip()
    firma = str(o.get("firma") or "").strip()
    podpis = ", ".join(c for c in (tytul, firma) if c)
    podpis_html = f'<p class="cv-link-modal-sub">{escape(podpis)}</p>' if podpis else ""
    sprawdzona_html = ""
    if wybor.sprawdzona_url and wybor.sprawdzona_url != str(o.get("url") or "").strip():
        sprawdzona_html = (
            '<br>Sprawdzona strona: '
            f'<a href="{escape(wybor.sprawdzona_url, quote=True)}" target="_blank" rel="noopener noreferrer">'
            f'{escape(wybor.sprawdzona_opis or wybor.sprawdzona_url)}</a>'
        )
    notatka_html = (
        f'<p class="cv-link-modal-note">{escape(wybor.powod_notatka)}{sprawdzona_html}</p>'
        if (wybor.powod_notatka or sprawdzona_html)
        else ""
    )

    if wybor.tryb == "rozstrzygniecie":
        akcja, ukryte_extra = "rozstrzygnij", '<input type="hidden" name="tylko_kanal" value="1">'
        nazwa_radia, nazwa_url = f"odp_{wybor.rid}", f"wlasne_{wybor.rid}"
    else:
        akcja, ukryte_extra = ("pisz_z_linkiem" if wybor.tryb == "pisz_z_linkiem" else obl.AKCJA_ZAPISZ_LINK), ""
        nazwa_radia, nazwa_url = "wybor_linku_tryb", "kanal_url"
    wartosc_inny = "wlasny_link"

    ukryte = "".join(
        f'<input type="hidden" name="{n}" value="{escape(str(v), quote=True)}">'
        for n, v in (("akcja", akcja), ("tab", tab), ("wiersz", wiersz), ("znacznik", zn))
    ) + ukryte_extra

    oferta_url = str(o.get("url") or "").strip()
    wiersze: list[str] = []
    for nr, k in enumerate(wybor.kandydaci):
        zazn = " checked" if nr == 0 else ""
        podpis_k = _podpis_kandydata(k, oferta_url)
        domena_html = f"<span>{escape(podpis_k)}</span>" if podpis_k else ""
        wiersze.append(
            '<label class="link-wiersz">'
            f'<input type="radio" name="{escape(nazwa_radia, quote=True)}" '
            f'value="{escape(k.dzialanie, quote=True)}"{zazn}{wyl_pole}>'
            f'<span class="link-opis"><strong>{escape(k.nazwa)}</strong>{domena_html}</span>'
            f'<a class="link-otworz" href="{escape(k.url, quote=True)}" target="_blank" rel="noopener noreferrer">'
            f'Otwórz {ikona("external-link", 13)}</a>'
            "</label>"
        )
    inny_zazn = " checked" if not wybor.kandydaci else ""
    req_url = " required" if not wybor.kandydaci else ""
    wiersze.append(
        '<label class="link-wiersz">'
        f'<input type="radio" name="{escape(nazwa_radia, quote=True)}" '
        f'value="{escape(wartosc_inny, quote=True)}" data-link-inny="1"{inny_zazn}{wyl_pole}>'
        '<span class="link-opis"><strong>Inny adres</strong></span>'
        "</label>"
    )

    return (
        f'<div class="modal cv-modal cv-modal-link" id="{MODAL_ID}" tabindex="-1" role="dialog" '
        f'aria-modal="true" aria-labelledby="{MODAL_ID}-tytul" data-cv-modal="wybor-linku" hidden>'
        '<div class="modal-dialog modal-dialog-centered" role="document">'
        '<div class="modal-content cv-link-modal">'
        '<div class="modal-head">'
        f'<div><h3 id="{MODAL_ID}-tytul">Gdzie wysłać zgłoszenie?</h3>{podpis_html}</div>'
        '<button type="button" class="cv-btn-subtle cv-link-close" data-modal-zamknij aria-label="Zamknij">✕</button>'
        "</div>"
        f"{notatka_html}"
        f'<form method="post" action="klik" class="cv-link-form" data-link-form="1">{ukryte}'
        f'<div class="linki">{"".join(wiersze)}</div>'
        f'<input class="link-wlasny" id="formLinkField" type="url" name="{escape(nazwa_url, quote=True)}" '
        f'placeholder="https://..." value="{escape(wybor.wartosc_wlasne, quote=True)}"{req_url}{wyl_pole}>'
        '<div class="cv-link-blad" data-modal-blad></div>'
        '<div class="modal-actions">'
        '<button type="button" class="cv-btn-outline" data-modal-zamknij>Anuluj</button>'
        f'<button type="submit" class="cv-btn-primary"{wyl}>Wybierz ten link</button>'
        "</div></form>"
        "</div></div></div>"
    )
