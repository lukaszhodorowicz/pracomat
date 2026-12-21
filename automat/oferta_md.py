"""Bezpieczny konwerter Markdown -> HTML dla podglądu dokumentów z teczki oferty.

Każdy znak tekstu wejściowego przechodzi przez `html.escape`, a surowe bloki JSON są wycinane.
"""

from __future__ import annotations

import re
from html import escape

_INLINE = (
    (re.compile(r"\*\*(.+?)\*\*"), r"<strong>\1</strong>"),
    (re.compile(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)"), r"<em>\1</em>"),
    (re.compile(r"`([^`]+)`"), r"<code>\1</code>"),
    (
        re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)"),
        r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>',
    ),
)


def _inline(tekst: str) -> str:
    out = escape(tekst, quote=True)
    for rx, rep in _INLINE:
        out = rx.sub(rep, out)
    return out


def _wytnij_json(md: str) -> str:
    """Wycina bloki kodu JSON (kontrakt raportu: surowy JSON nie trafia do podglądu)."""
    bloki = re.split(r"^```.*$", md, flags=re.M)
    return "\n".join(
        czesc for i, czesc in enumerate(bloki) if not (i % 2 == 1 and czesc.strip().startswith("{"))
    )


def md_na_html(md: str) -> str:
    """Bezpieczny konwerter Markdown -> HTML dla podglądu dokumentów z teczki (każdy znak najpierw escapowany)."""
    if not md or not md.strip():
        return ""
    linie = _wytnij_json(md).splitlines()
    out: list[str] = []
    i = 0
    in_ul = in_ol = in_bq = False

    def zamknij():
        nonlocal in_ul, in_ol, in_bq
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False
        if in_bq:
            out.append("</blockquote>")
            in_bq = False

    while i < len(linie):
        s = linie[i].strip()
        if not s:
            zamknij()
            i += 1
            continue
        if s.startswith("|") and i + 1 < len(linie) and re.match(r"^\|[\s\-:|]+\|$", linie[i + 1].strip()):
            zamknij()
            glowy = [c.strip() for c in s.strip("|").split("|")]
            out.append(
                '<div class="table-responsive"><table class="table table-sm cv-doc-table"><thead><tr>'
                + "".join(f"<th>{_inline(h)}</th>" for h in glowy)
                + "</tr></thead><tbody>"
            )
            i += 2
            while i < len(linie) and linie[i].strip().startswith("|"):
                kom = [c.strip() for c in linie[i].strip().strip("|").split("|")]
                out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in kom) + "</tr>")
                i += 1
            out.append("</tbody></table></div>")
            continue
        if m := re.match(r"^(#{1,6})\s+(.*)$", s):
            zamknij()
            poziom = min(len(m.group(1)) + 2, 6)
            out.append(f"<h{poziom}>{_inline(m.group(2))}</h{poziom}>")
            i += 1
            continue
        if re.match(r"^(-{3,}|\*{3,})$", s):
            zamknij()
            out.append("<hr>")
            i += 1
            continue
        if s.startswith(">"):
            if not in_bq:
                zamknij()
                out.append("<blockquote>")
                in_bq = True
            out.append(f"<p>{_inline(s.lstrip('> '))}</p>")
            i += 1
            continue
        if m := re.match(r"^[-*]\s+(.*)$", s):
            if in_bq or in_ol:
                zamknij()
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{_inline(m.group(1))}</li>")
            i += 1
            continue
        if m := re.match(r"^\d+\.\s+(.*)$", s):
            if in_bq or in_ul:
                zamknij()
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            out.append(f"<li>{_inline(m.group(1))}</li>")
            i += 1
            continue
        zamknij()
        out.append(f"<p>{_inline(s)}</p>")
        i += 1
    zamknij()
    return "\n".join(out)
