"""Fragmenty HTML dla zakładki ustawień (`/ustawienia/<zakładka>` z `X-Fragment: 1`): mtime, komunikaty i błędy pól."""

from __future__ import annotations

from html import escape

from automat import ustawienia_rama as ur
from automat import ustawienia_schemat as us


def mt_html(czasy: dict, podmien: bool = False, id_: str = "ust-mt") -> str:
    """Kontener ukrytych znaczników czasu plików; w odpowiedzi `X-Fragment: 1` podmienia się bez przeładowania."""
    pola = "".join(f'<input type="hidden" name="mt.{l}" value="{c}">' for l, c in czasy.items())
    atryb = ' data-podmien="ust-mt"' if podmien else ""
    return f'<div id="{escape(id_, quote=True)}" data-ust-mt="1"{atryb} hidden>{pola}</div>'


def komunikat(ok: bool, tekst: str, pole: str = "") -> str:
    """Krótki komunikat inline („zapisane” albo treść błędu) przypięty do pola lub przycisku."""
    klasa = "cv-inline-ok ust-ok" if ok else "cv-inline-blad ust-blad"
    tag = "span" if ok else "p"
    rodzaj = "ok" if ok else "blad"
    rola = "status" if ok else "alert"
    atryb = f' data-pole="{escape(pole, quote=True)}"' if pole else ""
    return f'<{tag} class="{klasa}" data-komunikat="{rodzaj}"{atryb} role="{rola}">{escape(tekst)}</{tag}>'


def bledy(bledy_pol: dict, ogolny: str) -> str:
    """Fragment HTML z błędami walidacji przypisanymi do pól (`data-blad-pole`) dla odpowiedzi `X-Fragment: 1`."""
    czesci = ['<div id="ust-baner" data-podmien="ust-baner"></div>']
    czesci += [
        f'<p class="blad ust-blad" data-blad-pole="{escape(n, quote=True)}" role="alert">{escape(msg)}</p>'
        for n, msg in bledy_pol.items()
    ]
    czesci.append(komunikat(False, ogolny))
    return "".join(czesci)


def klucze_do_zapisu(klucze: tuple, pole_auto: str) -> tuple:
    """Zawęża listę kluczy do jednego pola przy autozapisie (`X-Pole`); nieznane pole zostawia pełną zakładkę."""
    if not pole_auto:
        return klucze
    if pole_auto.startswith(us.PREFIKS_GRUP):
        return tuple(k for k in klucze if k.typ == "grupy") or klucze
    if pole_auto.startswith("harmonogram."):
        return tuple(k for k in klucze if k.nazwa.startswith("harmonogram.")) or klucze
    return tuple(k for k in klucze if k.nazwa == pole_auto) or klucze


def po_sprawdzeniu_polaczenia(html: str) -> str:
    """Podmienia listy modeli odświeżone w ramach sprawdzenia połączenia."""
    from automat.serwer_fragmenty import wytnij_wiele  # noqa: PLC0415

    return wytnij_wiele(html, "ust-modele-glowny", "ust-modele-etapy")


def po_zapisie(
    adres: str,
    czasy_po: dict,
    zmiany: dict,
    pole_auto: str,
    baner_html: str,
    tresc_fn,
    odswiez_filtry: bool = False,
    odswiez_modele: bool = False,
    *, kon,
) -> str:
    """Składa fragment odpowiedzi po udanym zapisie ustawień: nowe mtime, jeden komunikat i odświeżone sekcje zależne."""
    from automat.serwer_fragmenty import wytnij_element, wytnij_wiele  # noqa: PLC0415

    if pole_auto:
        czesci = [
            mt_html(czasy_po, podmien=True),
            '<div id="ust-baner" data-podmien="ust-baner"></div>',
            komunikat(True, "Zapisane." if any(zmiany.values()) else "Wszystko jest już zapisane.", pole=pole_auto),
        ]
    else:
        czesci = [
            mt_html(czasy_po, podmien=True),
            f'<div id="ust-baner" data-podmien="ust-baner">{baner_html}</div>',
        ]
    if odswiez_filtry and adres in ("filtry", "odsiew"):
        id_sekcji = "ust-odsiew-sekcja" if adres == "odsiew" else "ust-filtry-sekcja"
        fragment = wytnij_element(tresc_fn(), id_sekcji)
        czesci.append(fragment.replace(f'data-podmien="{id_sekcji}"', 'data-podmien="ust-filtry-sekcja"', 1))
    if adres == "modele" and any(zmiany.values()):
        cele = ["ust-ai-dostawcy"]
        if odswiez_modele:
            cele.extend(("ust-modele-glowny", "ust-modele-etapy"))
        czesci.append(wytnij_wiele(tresc_fn(), *cele))
    if adres == "szukanie" and any(
        sc[:3] == ("portale", "linkedin", "grupy") or sc == ("portale", "linkedin", "kolejnosc")
        for zm in zmiany.values()
        for sc in zm
    ):
        czesci.append(wytnij_element(tresc_fn(), "ust-grupy-linkedin"))
    if adres == "harmonogram" and any(zmiany.values()):
        czesci.append(wytnij_wiele(tresc_fn(), "ust-nastepne-szukanie", "ust-limit-pobierania"))
    if any(zmiany.values()):
        meta, pasek = ur.podsumowania(kon)
        podpisy = "".join(ur.podpis_grupy(gid, tekst) for gid, tekst in meta.items())
        czesci.append(wytnij_wiele(pasek + podpisy, "headerStatusPill", *(f"ust-meta-{gid}" for gid in meta)))
    return "".join(czesci)
