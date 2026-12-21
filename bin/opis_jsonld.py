#!/usr/bin/env python3
"""Wyciąga opis oferty z bloku JSON-LD `JobPosting` w HTML strony (EU Remote Jobs i inne portale na schema.org)."""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from automat.dopasowanie_kanalu import pracodawca_jsonld  # noqa: E402
from odsiew.oferta_jobposting import jobposting  # noqa: E402


def ekstr_jsonld(html_strony, *, sam_opis=False):
    """Tytuł, firma, miejsce i pełny opis z JSON-LD `JobPosting`; pusty napis, gdy bloku brak."""
    oferta = jobposting(html_strony)
    if not oferta:
        return ""
    opis = re.sub(
        r"<[^>]+>", " ", html.unescape(str(oferta.get("description") or ""))
    )
    opis = re.sub(r"\s+", " ", html.unescape(opis)).strip()
    if sam_opis:
        return opis
    fragmenty = []
    if oferta.get("title"):
        fragmenty.append(html.unescape(str(oferta["title"])))
    if firma := pracodawca_jsonld(oferta.get("hiringOrganization")):
        fragmenty.append("Pracodawca: " + html.unescape(firma))
    miejsca = oferta.get("applicantLocationRequirements") or []
    if isinstance(miejsca, dict):
        miejsca = [miejsca]
    nazwy = [
        str(m.get("name")) for m in miejsca if isinstance(m, dict) and m.get("name")
    ]
    if nazwy:
        fragmenty.append("Lokalizacja kandydata: " + ", ".join(nazwy))
    fragmenty.append(opis)
    return " \n".join(f for f in fragmenty if f).strip()
