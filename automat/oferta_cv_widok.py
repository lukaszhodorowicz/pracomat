"""Skład podglądu arkusza CV (`.cv-sheet`) oraz liczniki pomocnicze podglądu dokumentów (makieta teczka-oferty.html).

Zamienia `cv-dopasowane.md` na układ z makiety: dwukolumnowy nagłówek `.cv-head` z zielonym stanowiskiem
i czarną linią `2 px`, sekcje z doświadczeniem `.cv-exp-item`, tagi umiejętności `.cv-skill-tag`
(dopasowane do ogłoszenia zaznaczone na zielono z `✓`), zwijanie nadmiarowych sekcji (`<details class="cv-more">`)
oraz oddzieloną stopkę `.cv-rodo` w prostej czcionce `10.5 px`. Cały tekst przechodzi przez `escape`.
"""

from __future__ import annotations

import re
from html import escape

from automat import cv_sklad, oferta_md, rama
from automat.strona_szablon import liczebnik

_RX_OKRES = re.compile(r"(?:\d{2}/)?\d{4}\s*[–—-]\s*(?:(?:\d{2}/)?\d{4}|obecnie|present|now)|^(?:obecnie|present)$", re.I)
_RX_KONTAKT = re.compile(
    r"^(?:e-?mail|mail|telefon|tel\.?|phone|lokalizacja|miasto|location|strona|www|website|portfolio|linkedin|github)\s*:\s*",
    re.I,
)
_SEKCJE = {
    "kontakt": ("kontakt", "dane kontaktowe", "contact"),
    "rola": ("stanowisko", "position", "target role", "role", "headline"),
    "profil": ("profil", "podsumowanie", "summary", "professional summary", "professional profile", "o mnie"),
    "kompetencje": ("kompetencje", "umiejętności", "umiejetnosci", "skills", "core skills", "key skills", "technical skills"),
    "doswiadczenie": ("doświadczenie", "doswiadczenie", "wybrane doświadczenie", "experience", "work experience", "professional experience"),
    "rodo": ("rodo", "klauzula rodo", "gdpr", "data processing", "privacy consent"),
}


def policz_odpowiedzi(md: str) -> int:
    """Liczba odpowiedzi w `odpowiedzi-formularza*.md` (nagłówki `##`/`###`, lista numerowana lub punktory)."""
    linie = [l.strip() for l in (md or "").splitlines() if l.strip()]
    for rx in (r"^#{2,4}\s+", r"^\d+\.\s+", r"^[-*]\s+"):
        znal = [l for l in linie if re.match(rx, l)]
        if znal:
            return len(znal)
    return 0


def _typ_sekcji(tytul: str) -> str:
    n = " ".join(re.sub(r"[:*`]", "", tytul).lower().split())
    for typ, wzorce in _SEKCJE.items():
        if n in wzorce or any(n.startswith(w) for w in wzorce):
            return typ
    return ""


def _podziel_md(md: str) -> tuple[str, list[tuple[str, list[str]]], str]:
    """Rozbija CV Markdown na `(naglowek_h1, [(tytul_h2, linie)], klauzula_rodo)`."""
    imie, sekcje, rodo_linie = "", [], []
    tytul, biezace = "", []
    for surowa in oferta_md._wytnij_json(md).splitlines():
        s = surowa.strip()
        if not s:
            continue
        if not imie and (m1 := re.match(r"^#\s+(.+)$", s)):
            imie = m1.group(1).strip().strip("*")
        elif m2 := re.match(r"^##\s+(.+)$", s):
            if tytul or biezace:
                sekcje.append((tytul, biezace))
            tytul, biezace = m2.group(1).strip().strip("*"), []
        elif cv_sklad._RX_RODO_TRESC.search(czysty := s.strip("*_").strip()):
            rodo_linie.append(czysty)
        else:
            biezace.append(s)
    if tytul or biezace:
        sekcje.append((tytul, biezace))
    return imie, sekcje, " ".join(rodo_linie).strip()


def _format_kontakt(linie: list[str]) -> str:
    wart: list[str] = []
    for l in linie:
        s = _RX_KONTAKT.sub("", re.sub(r"^[-*]\s+", "", l)).strip()
        s = re.sub(r"^https?://(?:www\.)?", "", s).rstrip("/")
        if s and s not in wart:
            wart.append(s)
    if not wart:
        return ""
    wiersze = [f"<div>{escape(' · '.join(wart[i : i + 2]))}</div>" for i in (0, 2) if wart[i : i + 2]]
    return f'<div class="cv-contact">{"".join(wiersze)}</div>'


def _slowa(tekst: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9+#.-]{3,}", tekst or "")}


def _render_kompetencje(tytul: str, linie: list[str], slowa_ogl: set[str]) -> str:
    tagi: list[tuple[str, str]] = []
    for l in linie:
        s = re.sub(r"^[-*]\s+", "", l).strip()
        if m_b := re.match(r"^\*\*([^*]+)\*\*\s*:?\s*(.*)$", s):
            et, reszta = m_b.group(1).strip().rstrip(":"), m_b.group(2).strip()
            tagi.append((et, f"{et}: {reszta}" if reszta else ""))
        elif ":" in s and len(s.split(":", 1)[0].strip()) <= 40:
            tagi.append((s.split(":", 1)[0].strip(), s))
        elif "," in s and len(s) > 48:
            tagi.extend((c.strip(" ."), "") for c in s.split(",") if c.strip(" ."))
        elif s:
            tagi.append((s.strip("."), ""))
    if not tagi:
        return ""
    out = []
    for et, tip_txt in tagi[:16]:
        dop = bool(slowa_ogl) and any(w in slowa_ogl for w in _slowa(et))
        tip = rama.atrybuty_podpowiedzi(tip_txt) if tip_txt else ""
        out.append(f'<span class="cv-skill-tag{" matched" if dop else ""}"{tip}>{"✓ " if dop else ""}{escape(et)}</span>')
    return f'<div class="cv-section"><div class="cv-sec-title">{escape(tytul)}</div><div class="cv-skills-row">{"".join(out)}</div></div>'


def _render_doswiadczenie(tytul: str, linie: list[str]) -> tuple[str, list[str]]:
    pozycje: list[tuple[str, str, list[str]]] = []
    rola = okres = ""
    punkty: list[str] = []
    for s in linie:
        if m3 := re.match(r"^#{3,4}\s+(.+)$", s):
            if rola or punkty:
                pozycje.append((rola, okres, punkty))
            rola, okres, punkty = m3.group(1).strip().strip("*").replace(" | ", " · "), "", []
        elif not okres and not s.startswith(("-", "*")) and _RX_OKRES.search(s) and len(s) <= 45:
            okres = s
        elif m_li := re.match(r"^[-*]\s+(.+)$", s):
            punkty.append(m_li.group(1).strip())
        elif not rola:
            rola = s.strip("*")
        else:
            punkty.append(s)
    if rola or punkty:
        pozycje.append((rola, okres, punkty))
    if not pozycje:
        return "", []
    wid, ukr = [], []
    for idx, (r, okr, pkt) in enumerate(pozycje):
        head = f'<div class="cv-exp-head"><strong>{oferta_md._inline(r)}</strong>{f"<span>{escape(okr)}</span>" if okr else ""}</div>'
        ul_fn = lambda xs: '<ul class="cv-bullets">' + "".join(f"<li>{oferta_md._inline(x)}</li>" for x in xs) + "</ul>" if xs else ""
        if idx < 2:
            wid.append(f'<div class="cv-exp-item">{head}{ul_fn(pkt[:3])}</div>')
            if pkt[3:]:
                ukr.append(f'<div class="cv-exp-item"><div class="cv-exp-head"><strong>{oferta_md._inline(r)} (cd.)</strong></div>{ul_fn(pkt[3:])}</div>')
        else:
            ukr.append(f'<div class="cv-exp-item">{head}{ul_fn(pkt)}</div>')
    return f'<div class="cv-section"><div class="cv-sec-title">{escape(tytul)}</div>{"".join(wid)}</div>', ukr


def _render_sekcja(tytul: str, linie: list[str], *, limit: int = 0) -> tuple[str, str]:
    akapity = [l for l in linie if not l.startswith(("-", "*"))]
    punkty = [re.sub(r"^[-*]\s+", "", l) for l in linie if l.startswith(("-", "*"))]
    cz, reszta = [], ""
    if akapity and not punkty:
        cz.append(f'<p class="cv-summary">{" ".join(oferta_md._inline(a) for a in akapity)}</p>')
    else:
        cz.extend(f'<p class="cv-summary">{oferta_md._inline(a)}</p>' for a in akapity)
        if punkty:
            wid = punkty[:limit] if limit else punkty
            cz.append('<ul class="cv-bullets">' + "".join(f"<li>{oferta_md._inline(p)}</li>" for p in wid) + "</ul>")
            if limit and len(punkty) > limit:
                reszta = (
                    f'<div class="cv-section"><div class="cv-sec-title">{escape(tytul)} (cd.)</div>'
                    '<ul class="cv-bullets">' + "".join(f"<li>{oferta_md._inline(p)}</li>" for p in punkty[limit:]) + "</ul></div>"
                )
    if not cz:
        return "", ""
    nag = f'<div class="cv-sec-title">{escape(tytul)}</div>' if tytul else ""
    return f'<div class="cv-section">{nag}{"".join(cz)}</div>', reszta


def renderuj_cv(md: str, *, tytul_oferty: str = "", opis_oferty: str = "", firma: str = "") -> str:
    """Renderuje `cv-dopasowane.md` jako wnętrze `.cv-sheet` zgodne 1:1 z makietą `teczka-oferty.html`."""
    imie, sekcje, rodo = _podziel_md(md)
    kontakt_html = rola_cv = profil_html = dosw_html = komp_html = ""
    inne, dodatkowe = [], []
    slowa_ogl = _slowa(f"{tytul_oferty} {opis_oferty}")

    for tytul, linie in sekcje:
        typ = _typ_sekcji(tytul)
        if typ == "rodo":
            rodo = " ".join(c for c in (rodo, " ".join(l.strip("*_").strip() for l in linie)) if c)
        elif typ == "kontakt":
            kontakt_html = _format_kontakt(linie)
        elif typ == "rola":
            rola_cv = re.sub(r"^[-*]\s+", "", linie[0]).strip("*")
        elif typ == "profil":
            profil_html, reszta = _render_sekcja(tytul, linie, limit=3)
            if reszta:
                dodatkowe.append(reszta)
        elif typ == "doswiadczenie":
            dosw_html, ukr = _render_doswiadczenie(tytul, linie)
            if ukr:
                dodatkowe.append(f'<div class="cv-section"><div class="cv-sec-title">{escape(tytul)} (cd.)</div>{"".join(ukr)}</div>')
        elif typ == "kompetencje":
            komp_html = _render_kompetencje(tytul, linie, slowa_ogl)
        else:
            blok, _ = _render_sekcja(tytul, linie)
            if blok:
                inne.append(blok)

    rola = rola_cv or tytul_oferty
    czesci: list[str] = []
    if imie or rola or kontakt_html:
        lewa = (
            "<div>"
            + (f'<div class="cv-name">{escape(imie)}</div>' if imie else "")
            + (f'<div class="cv-role">{escape(rola)}</div>' if rola else "")
            + "</div>"
        )
        czesci.append(f'<div class="cv-head">{lewa}{kontakt_html}</div>')
    for blok in (profil_html, dosw_html, komp_html):
        if blok:
            czesci.append(blok)
    if profil_html and (dosw_html or komp_html):
        dodatkowe.extend(inne)
    else:
        czesci.extend(inne)
    if dodatkowe:
        n = len(dodatkowe)
        etyk = f"Pokaż pełne CV (+ {n} {liczebnik(n, 'sekcja', 'sekcje', 'sekcji')})"
        czesci.append(f'<details class="cv-more"><summary>{escape(etyk)}</summary><div class="cv-more-body">{"".join(dodatkowe)}</div></details>')
    if rodo:
        czesci.append(f'<div class="cv-rodo">{escape(rodo)}</div>')
    return "".join(czesci) if czesci else f'<div class="cv-doc-md">{oferta_md.md_na_html(md)}</div>'


def szkielet_html(firma: str = "") -> str:
    """Szkielet ładowania arkusza CV podczas generowania dokumentów (zero skoku układu)."""
    dla = f" dla {escape(firma)}" if firma else ""
    return (
        '<div class="skeleton-banner">'
        f'<span><strong>Automat układa teraz dokumenty{dla}</strong> — dopasowuje fakty z „Moje CV” do wymagań ogłoszenia.</span>'
        "</div>"
        '<div class="skeleton-sheet" aria-busy="true" aria-label="Ładowanie podglądu dokumentu">'
        '<div class="skel-row-between" style="padding-bottom:14px; border-bottom:2px solid #e2e8f0;">'
        '<div class="skel-group" style="width:48%;">'
        '<div class="skel-line h-lg" style="width:76%;"></div>'
        '<div class="skel-line h-sm" style="width:54%;"></div></div>'
        '<div class="skel-group" style="width:30%; align-items:flex-end;">'
        '<div class="skel-line h-sm" style="width:88%;"></div>'
        '<div class="skel-line h-sm" style="width:68%;"></div></div></div>'
        '<div class="skel-group">'
        '<div class="skel-line h-sm" style="width:22%;"></div>'
        '<div class="skel-line" style="width:98%;"></div>'
        '<div class="skel-line" style="width:94%;"></div>'
        '<div class="skel-line" style="width:78%;"></div></div>'
        '<div class="skel-group">'
        '<div class="skel-line h-sm" style="width:28%;"></div>'
        '<div class="skel-row-between">'
        '<div class="skel-line h-md" style="width:52%;"></div>'
        '<div class="skel-line h-sm" style="width:18%;"></div></div>'
        '<div class="skel-line" style="width:95%;"></div>'
        '<div class="skel-line" style="width:89%;"></div></div></div>'
    )
