"""Okienko potwierdzenia wysyłki dla ekranu Wysłane: dane z poczty i klikalny link strony potwierdzenia."""

from __future__ import annotations

import re
from html import escape

from automat.ikony import ikona

_RX_URL = re.compile(r"https?://[^\s<>\"']+")
_RX_ADRES_PREF = re.compile(r"^\s*adres:\s*(https?://\S+)\s*$", re.I)


def linkuj_tekst(tekst: str) -> str:
    """Zamienia adresy http(s) w tekście na klikalne linki otwierane w nowej karcie; resztę bezpiecznie ucieka."""
    czesci: list[str] = []
    ostatni = 0
    for m in _RX_URL.finditer(tekst):
        czesci.append(escape(tekst[ostatni : m.start()]))
        surowy = m.group(0)
        url = surowy.rstrip(".,;:!?)]")
        ogon = surowy[len(url) :]
        url_esc = escape(url, quote=True)
        czesci.append(
            f'<a href="{url_esc}" target="_blank" rel="noopener noreferrer" class="wyslane-potw-link">'
            f'{escape(url)}{ikona("external-link", 14)}</a>{escape(ogon)}'
        )
        ostatni = m.end()
    czesci.append(escape(tekst[ostatni:]))
    return "".join(czesci)


def _blok_z_poczty(tekst: str) -> str:
    czesci = [c.strip() for c in tekst.split(" | ")]
    if len(czesci) == 3 and all(czesci):
        data, nadawca, temat = czesci
        return (
            '<div class="wyslane-potw-blok">'
            '<div class="wyslane-potw-blok-tytul">Potwierdzenie z poczty</div>'
            '<dl class="wyslane-potw-meta">'
            f"<dt>Nadawca</dt><dd>{linkuj_tekst(nadawca)}</dd>"
            f"<dt>Data</dt><dd>{escape(data)}</dd>"
            f"<dt>Temat</dt><dd>{linkuj_tekst(temat)}</dd>"
            "</dl></div>"
        )
    return (
        '<div class="wyslane-potw-blok">'
        '<div class="wyslane-potw-blok-tytul">Potwierdzenie z poczty</div>'
        f'<div class="wyslane-potw-tekst">{linkuj_tekst(tekst)}</div></div>'
    )


def _blok_ze_strony(tekst: str) -> str:
    m = _RX_ADRES_PREF.match(tekst)
    if m:
        url = m.group(1).rstrip(".,;:!?)]")
        url_esc = escape(url, quote=True)
        tresc = (
            f'<a href="{url_esc}" target="_blank" rel="noopener noreferrer" class="wyslane-potw-link">'
            f'{escape(url)}{ikona("external-link", 14)}</a>'
        )
    else:
        tresc = f'<div class="wyslane-potw-tekst">{linkuj_tekst(tekst)}</div>'
    return (
        '<div class="wyslane-potw-blok">'
        '<div class="wyslane-potw-blok-tytul">Strona potwierdzenia po wysłaniu</div>'
        f"{tresc}</div>"
    )


def modal_potwierdzenia(o: dict, z: dict, cytat: str) -> tuple[str, str]:
    """Zwraca `(id_modala, html_modala)` albo `("", "")`, gdy brak potwierdzenia."""
    z_poczty = str(z.get("potwierdzenie") or "").strip()
    z_strony = str(((z.get("dowod") or {}).get("potwierdzenie") or {}).get("cytat") or "").strip()
    if z_strony.startswith("SMTP przyjął wiadomość "):
        z_strony = ""
    bloki = []
    if z_poczty:
        bloki.append(_blok_z_poczty(z_poczty))
    if z_strony and z_strony != z_poczty:
        bloki.append(_blok_ze_strony(z_strony))
    if not bloki and cytat:
        bloki.append(_blok_ze_strony(cytat))
    if not bloki:
        return "", ""
    mid = f"cv-modal-potw-{int(o['tab'])}-{int(o['id'])}"
    mid_esc = escape(mid, quote=True)
    podpis = " · ".join(c for c in (str(o.get("tytul") or "").strip(), str(o.get("firma") or "").strip()) if c)
    podpis_html = f'<p class="wyslane-potw-podpis">{escape(podpis)}</p>' if podpis else ""
    modal = (
        f'<div class="modal cv-modal wyslane-potw-modal" id="{mid_esc}" tabindex="-1" role="dialog" '
        f'aria-modal="true" aria-labelledby="{mid_esc}-tytul" data-cv-modal="potwierdzenie" hidden>'
        '<div class="modal-dialog modal-dialog-centered" role="document">'
        '<div class="modal-content wyslane-potw-content">'
        '<div class="wyslane-potw-head">'
        '<div>'
        f'<h3 class="wyslane-potw-tytul" id="{mid_esc}-tytul">Potwierdzenie wysyłki</h3>'
        f"{podpis_html}"
        "</div>"
        f'<button type="button" class="cv-btn-subtle wyslane-potw-close" data-modal-zamknij aria-label="Zamknij">{ikona("x", 15)}</button>'
        "</div>"
        f'<div class="wyslane-potw-body">{"".join(bloki)}</div>'
        '<div class="wyslane-potw-foot">'
        '<button type="button" class="cv-btn-outline" data-modal-zamknij>Zamknij</button>'
        "</div></div></div></div>"
    )
    return mid, modal
