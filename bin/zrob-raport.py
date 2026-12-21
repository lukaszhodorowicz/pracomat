#!/usr/bin/env python3
"""Raport HTML aplikacji o pracę — składa pliki katalogu roboczego /dopasuj-cv w jeden
przejrzysty raport z zakładkami (styl Swiss / International). Zero zależności sieciowych.

Użycie: python3 bin/zrob-raport.py wyniki/<firma>-<stanowisko>-<data>/
Wyjście: <katalog>/raport.html
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path

# ── mini konwerter markdown → HTML (nagłówki, listy, tabele, pogrubienia, linki) ──

INLINE_RULES = [
    (re.compile(r"\*\*(.+?)\*\*"), r"<strong>\1</strong>"),
    (re.compile(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)"), r"<em>\1</em>"),
    (re.compile(r"~~(.+?)~~"), r"<del>\1</del>"),
    (re.compile(r"`([^`]+)`"), r"<code>\1</code>"),
    (re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)"), r'<a href="\2">\1</a>'),
    (re.compile(r"(?<![\">=/\w])(https?://[^\s<>\)\],]+)"), r'<a href="\1">\1</a>'),
]


def inline(text: str) -> str:
    out = html.escape(text, quote=False)
    for rx, rep in INLINE_RULES:
        out = rx.sub(rep, out)
    return out


# Emoji statusowe z plików źródłowych → typograficzne etykiety (rygor Swiss, zero emoji)
STATUS_MAP = [
    ("✅", "OK"), ("✔", "OK"), ("✓", "OK"), ("❌", "NIE"), ("✗", "NIE"),
    ("⚠️", "(!)"), ("⚠", "(!)"), ("🔴", "(!)"), ("🟢", "OK"), ("🟡", "(~)"),
    ("⏳", "(w toku)"), ("→", "›"), ("📁", ""), ("📌", ""), ("📐", ""), ("🎯", ""), ("💡", ""),
]


def strip_json_fences(md: str) -> str:
    """KONTRAKT RAPORTU (decyzja właściciela 17.07): surowy JSON NIGDY nie trafia do raportu.
    Wycina bloki ``` w całości, gdy są oznaczone jako json ALBO ich treść zaczyna się od '{'.
    Pozostałe bloki kodu zostają jako zwykłe linie tekstu."""
    blocks = re.split(r"^```.*$", md, flags=re.M)
    out = []
    for i, part in enumerate(blocks):
        inside_fence = i % 2 == 1
        if inside_fence and part.strip().startswith("{"):
            continue  # blok JSON — wypada w całości
        out.append(part)
    return "\n".join(out)


def md2html(md: str) -> str:
    md = strip_json_fences(md)
    for src, dst in STATUS_MAP:
        md = md.replace(src, dst)
    lines = md.splitlines()
    out, i = [], 0
    in_ul = in_ol = in_bq = False

    def close_lists():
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

    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if not s:
            close_lists()
            i += 1
            continue
        if s.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s\-:|]+\|$", lines[i + 1].strip()):
            close_lists()
            heads = [c.strip() for c in s.strip("|").split("|")]
            out.append("<table><thead><tr>" + "".join(f"<th>{inline(h)}</th>" for h in heads) + "</tr></thead><tbody>")
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells) + "</tr>")
                i += 1
            out.append("</tbody></table>")
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        if m:
            close_lists()
            lvl = min(len(m.group(1)) + 1, 5)  # h1 pliku → h2 raportu (h1 = tytuł strony)
            out.append(f"<h{lvl}>{inline(m.group(2))}</h{lvl}>")
            i += 1
            continue
        if re.match(r"^(-{3,}|\*{3,})$", s):
            close_lists()
            out.append("<hr>")
            i += 1
            continue
        if s.startswith(">"):
            if not in_bq:
                close_lists()
                out.append("<blockquote>")
                in_bq = True
            out.append(f"<p>{inline(s.lstrip('> '))}</p>")
            i += 1
            continue
        m = re.match(r"^[-*]\s+(.*)$", s)
        if m:
            if in_bq:
                close_lists()
            if not in_ul:
                close_lists()
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{inline(m.group(1))}</li>")
            i += 1
            continue
        m = re.match(r"^\d+\.\s+(.*)$", s)
        if m:
            if not in_ol:
                close_lists()
                out.append("<ol>")
                in_ol = True
            out.append(f"<li>{inline(m.group(1))}</li>")
            i += 1
            continue
        close_lists()
        out.append(f"<p>{inline(s)}</p>")
        i += 1
    close_lists()
    return "\n".join(out)


# ── dane z katalogu roboczego ──

def read(dirpath: Path, name: str) -> str:
    p = dirpath / name
    return p.read_text(encoding="utf-8") if p.exists() else ""


REQUIREMENTS_HEADING = re.compile(
    r"^##\s+Wymagania\s+[—–-]\s+dopasowanie\s*$", re.I
)
REQUIREMENT_LINE = re.compile(
    r"^\s*(?:[-*+]\s+)?([✓✗~])\s+(.+?)(?:\s+—\s+(.+?))?\s*$"
)


def extract_requirements_map(ocena: str):
    """Zwraca ocena.md bez sekcji mapy oraz sparsowane wiersze tej sekcji."""
    lines = ocena.splitlines(keepends=True)
    section_start = None
    section_end = len(lines)

    for i, line in enumerate(lines):
        if REQUIREMENTS_HEADING.match(line.strip()):
            section_start = i
            break

    if section_start is None:
        return ocena, []

    for i in range(section_start + 1, len(lines)):
        if re.match(r"^#{1,2}\s+", lines[i].strip()):
            section_end = i
            break

    requirements = []
    for line in lines[section_start + 1:section_end]:
        match = REQUIREMENT_LINE.match(line.rstrip("\r\n"))
        if match:
            requirements.append(match.groups())

    cleaned = "".join(lines[:section_start] + lines[section_end:])
    return cleaned, requirements


def requirements_map_html(requirements) -> str:
    if not requirements:
        return ""

    status_class = {"✓": "match", "✗": "miss", "~": "partial"}
    rows = "".join(
        '<tr class="requirement-row">'
        f'<td class="requirement-status {status_class[status]}">{status}</td>'
        f'<td class="requirement-name">{inline(requirement)}</td>'
        f'<td class="requirement-proof">{inline(proof or "")}</td>'
        "</tr>"
        for status, requirement, proof in requirements
    )
    return (
        '<div class="requirements-map">'
        "<h2>Wymagania oferty — dopasowanie</h2>"
        '<table><thead><tr><th><span class="visually-hidden">Dopasowanie</span></th>'
        "<th>Wymaganie</th><th>Dowód</th></tr></thead>"
        f"<tbody>{rows}</tbody></table></div>"
    )


def meta_from(oferta: str, ocena: str, dirname: str):
    def field(*labels):
        # Odporny na format: "**Label:** X", "- Label: X", "Label: X"
        # oraz na etykiety inline oddzielone " | " (np. "- Lokalizacja: Poland | Tryb: remote").
        for label in labels:
            m = re.search(rf"(?:\*\*|-\s*)?{re.escape(label)}:\*{{0,2}}\s*([^\n|]+)", oferta)
            if m:
                return m.group(1).strip()
        return ""

    # Fallback tytuł/firma z pierwszego nagłówka "# Tytuł — Firma" (— lub -).
    hdr_title, hdr_company = "", ""
    hm = re.search(r"#\s+([^\n]+)", oferta)  # pierwszy nagłówek; odporny na wiodące śmieci przed '#'
    if hm:
        parts = re.split(r"\s+[—–-]\s+", hm.group(1).strip(), maxsplit=1)
        hdr_title = parts[0].strip()
        hdr_company = parts[1].strip() if len(parts) > 1 else ""

    score = None
    m = re.search(r'"score"\s*:\s*"?(\d{1,3})\s*%"?', ocena)
    if m:
        score = int(m.group(1))
    relevancy = None
    m = re.search(r'"relevancy"\s*:\s*(true|false)', ocena)
    if m:
        relevancy = m.group(1) == "true"
    date = ""
    m = re.search(r"(\d{4}-\d{2}-\d{2})$", dirname)
    if m:
        date = m.group(1)
    return {
        "stanowisko": field("Job Title", "Stanowisko") or hdr_title or "(brak tytułu)",
        "firma": field("Company", "Firma", "Pracodawca") or hdr_company or "(brak firmy)",
        "lokalizacja": field("Location", "Lokalizacja"),
        "url": field("Job URL", "URL"),
        "score": score,
        "relevancy": relevancy,
        "data": date,
        # KONTRAKT (17.07): warunki pracy widoczne OD RAZU w nagłówku raportu.
        # Pola pisze wykonawca kroku zapisu oferty (SKILL.md); brak pola → „—" w raporcie.
        "pracodawca": field("Pracodawca faktyczny"),
        "tryb": field("Tryb pracy", "Tryb"),
        "wymiar": field("Wymiar", "Employment Type", "Typ"),
        "umowa": field("Umowa", "Norm Contract"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("katalog", help="katalog roboczy wyniki/<firma>-<stanowisko>-<data>/")
    args = ap.parse_args()
    d = Path(args.katalog).resolve()
    if not d.is_dir():
        sys.exit(f"BŁĄD: {d} nie jest katalogiem")

    oferta = read(d, "oferta.md")
    ocena = read(d, "ocena.md")
    research = read(d, "research-firmy.md")
    cv_md = read(d, "cv-dopasowane.md")
    list_md = read(d, "list-motywacyjny.md")
    jak = read(d, "jak-aplikowac.md")
    weryf = read(d, "weryfikacja.md")
    uzasadnienie = read(d, "uzasadnienie-zmian.md")
    meta = meta_from(oferta, ocena, d.name)
    ocena_without_requirements, requirements = extract_requirements_map(ocena)
    requirements_html = requirements_map_html(requirements)

    score_txt = f"{meta['score']}%" if meta["score"] is not None else "—"
    if meta["score"] is None:
        werdykt, wclass = "BRAK OCENY", "neutral"
    elif meta["score"] >= 50:
        werdykt, wclass = "APLIKUJ", "pass"
    else:
        werdykt, wclass = "SŁABE DOPASOWANIE", "fail"

    # KONTRAKT: raport mówi JEDNOZNACZNIE, co i którędy wysłać (decyzje właściciela 17.07).
    # Źródło 1 (priorytet): do-wysylki.json pisany przez krok `jak-aplikowac` —
    #   {"kanal": "...", "kanal_url": "...", "cv": "plik.pdf", "list": "plik.md"}.
    # Źródło 2 (heurystyka, gdy pliku brak): jest wariant EN → wysyłamy EN.
    kanal, kanal_url = "", ""
    dw = d / "do-wysylki.json"
    if dw.exists():
        cfg = json.loads(dw.read_text(encoding="utf-8"))
        # Wersja EN ma pierwszeństwo do wysyłki (pracodawca anglojęzyczny) — pola cv_en/list_en.
        # PL (cv/list) to zapas; NIE wysyłać jej, gdy istnieje wariant EN.
        cv_send = cfg.get("cv_en") or cfg["cv"]
        list_send = cfg.get("list_en") or cfg.get("list")
        kanal, kanal_url = cfg.get("kanal", ""), cfg.get("kanal_url", "")
    else:
        cv_send = "cv-dopasowane-en.pdf" if (d / "cv-dopasowane-en.pdf").exists() else "cv-dopasowane.pdf"
        list_send = "list-motywacyjny-en.md" if (d / "list-motywacyjny-en.md").exists() else "list-motywacyjny.md"
        if not (d / list_send).exists():
            list_send = None
    # "list": null w do-wysylki.json = paczka tylko z CV; wtedy w pasie nie ma pozycji listu.
    do_wysylki = [(cv_send, "załącznik CV")]
    if list_send:
        do_wysylki.append((list_send, "treść do pola listu w formularzu"))
    kanal_html = ""
    if kanal:
        link = f' — <a href="{html.escape(kanal_url)}">formularz ↗</a>' if kanal_url else ""
        kanal_html = f'<span class="kanal">{html.escape(kanal)}{link}</span><br>'

    pliki = []
    for name, label in [
        ("cv-dopasowane.pdf", "CV — PDF do wysyłki"),
        ("cv-dopasowane-en.pdf", "CV (EN) — PDF do wysyłki"),
        ("cv-dopasowane.html", "CV — HTML (źródło PDF)"),
        ("cv-dopasowane-en.html", "CV (EN) — HTML (źródło PDF)"),
        ("cv-dopasowane.md", "CV — podgląd markdown"),
        ("cv-dopasowane-en.md", "CV (EN) — podgląd markdown"),
        ("list-motywacyjny.md", "List motywacyjny"),
        ("list-motywacyjny-en.md", "List motywacyjny (EN)"),
        ("jak-aplikowac.md", "Jak aplikować"),
        ("ocena.md", "Ocena dopasowania"),
        ("research-firmy.md", "Research firmy"),
        ("weryfikacja.md", "Protokół weryfikacji"),
        ("uzasadnienie-zmian.md", "Uzasadnienie zmian"),
        ("oferta.md", "Oferta (migawka)"),
    ]:
        p = d / name
        if p.exists():
            kb = max(1, p.stat().st_size // 1024)
            pliki.append((name, label, kb))

    # pliki spoza znanej listy (np. listy personalizowane pod pracodawcę) — też do tabeli
    known = {n for n, _, _ in pliki} | {"raport.html", "do-wysylki.json"}
    for p in sorted(d.iterdir()):
        if p.name not in known and p.suffix in (".md", ".pdf", ".html"):
            pliki.append((p.name, p.stem.replace("-", " "), max(1, p.stat().st_size // 1024)))

    send_names = {n for n, _ in do_wysylki}

    def _wiersz_pliku(n, l, kb):
        tr_cls = ' class="send"' if n in send_names else ""
        tag = ' <span class="send-tag">wyślij to</span>' if n in send_names else ""
        return (f'<tr{tr_cls}><td><a href="{n}" download>{html.escape(l)}</a>{tag}</td>'
                f'<td class="num">{kb} KB</td><td class="mono">{n}</td></tr>')

    pliki_html = "\n".join(_wiersz_pliku(n, l, kb) for n, l, kb in pliki)

    # Ocena: JSON to dane wewnętrzne — w raporcie wyłącznie wersja sformatowana.
    ocena_fmt = ""
    m = re.search(r"\{.*\}", ocena, re.S)
    if m:
        try:
            oc = json.loads(m.group(0))
            just = oc.get("justification") or []
            ocena_fmt = (
                "<h2>Uzasadnienie oceny</h2><ol>"
                + "".join(f"<li>{html.escape(str(j))}</li>" for j in just)
                + "</ol>"
            )
        except (json.JSONDecodeError, TypeError):
            ocena_fmt = ""

    tabs = [
        (
            "podsumowanie",
            "Podsumowanie",
            requirements_html + ocena_fmt
            + (md2html(ocena_without_requirements) or "<p>Brak pliku ocena.md.</p>"),
        ),
        ("firma", "Firma", md2html(research) or "<p>Brak pliku research-firmy.md.</p>"),
        (
            "oferta",
            "Oferta",
            requirements_html + (md2html(oferta) or "<p>Brak pliku oferta.md.</p>"),
        ),
        (
            "dokumenty",
            "Dokumenty",
            "<h2>Pliki do pobrania</h2><table><thead><tr><th>Dokument</th><th>Rozmiar</th><th>Plik</th></tr></thead>"
            f"<tbody>{pliki_html}</tbody></table>"
            "<h2>List motywacyjny — podgląd</h2>" + (md2html(list_md) or "<p>Brak listu.</p>")
            + "<h2>CV — podgląd</h2>" + (md2html(cv_md) or "<p>Brak podglądu CV.</p>"),
        ),
        ("aplikowanie", "Jak aplikować", md2html(jak) or "<p>Brak pliku jak-aplikowac.md.</p>"),
        (
            "kuchnia",
            "Kuchnia",
            "<h2>Protokół weryfikacji</h2>" + (md2html(weryf) or "<p>Brak weryfikacji.</p>")
            + "<h2>Uzasadnienie zmian</h2>" + (md2html(uzasadnienie) or "<p>Brak uzasadnienia.</p>"),
        ),
    ]

    nav = "\n".join(
        f'<button role="tab" id="tab-{tid}" aria-controls="panel-{tid}" '
        f'aria-selected="{"true" if i == 0 else "false"}">{lbl}</button>'
        for i, (tid, lbl, _) in enumerate(tabs)
    )
    panels = "\n".join(
        f'<section role="tabpanel" id="panel-{tid}" aria-labelledby="tab-{tid}"{"" if i == 0 else " hidden"}>{body}</section>'
        for i, (tid, _, body) in enumerate(tabs)
    )

    title = f"{meta['stanowisko']} — {meta['firma']}"
    doc = f"""<!doctype html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>cv-match — {html.escape(title)}</title>
<style>
:root{{
  --surface-canvas:#FFFEFB; --surface-panel:#FFFFFF;
  --text-primary:#111111; --text-muted:rgba(17,17,17,.70); --text-subtle:rgba(17,17,17,.40);
  --border-subtle:rgba(17,17,17,.12); --color-brand:#DC0018; --color-ok:#1A7F37;
  --color-no:#C62828; --color-warn:#A15C00;
  --dur:150ms;
}}
@media (prefers-color-scheme: dark){{
  :root{{ --surface-canvas:#141312; --surface-panel:#0C0B0A;
    --text-primary:#FFFFFF; --text-muted:rgba(255,255,255,.70); --text-subtle:rgba(255,255,255,.40);
    --border-subtle:rgba(255,255,255,.16); --color-brand:#F7001D; --color-ok:#3FB950;
    --color-no:#FF6B6B; --color-warn:#E3A008; }}
}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:var(--surface-canvas);color:var(--text-primary);
  font-family:"Helvetica Neue",Helvetica,"Liberation Sans",sans-serif;
  font-size:16px;line-height:1.5;-webkit-font-smoothing:antialiased}}
.wrap{{max-width:76rem;margin-inline:auto;padding-inline:24px}}
header{{border-bottom:2px solid var(--color-brand);padding:24px 0 16px}}
.brand{{font-size:.75rem;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--text-subtle)}}
h1{{font-weight:300;font-size:clamp(1.75rem,3.4vw,2.5rem);line-height:1.15;letter-spacing:-.03em;
  text-wrap:balance;margin-top:8px}}
.meta-row{{display:flex;flex-wrap:wrap;gap:0 48px;margin:24px 0 8px}}
.meta{{padding:0 0 8px}}
.meta b{{display:block;font-size:.6875rem;font-weight:600;letter-spacing:.08em;
  text-transform:uppercase;color:var(--text-subtle);margin-bottom:2px}}
.meta span{{font-size:1.5rem;font-weight:300;letter-spacing:-.02em;font-variant-numeric:tabular-nums}}
.meta .pass{{color:var(--color-ok)}} .meta .fail{{color:var(--color-brand)}} .meta .neutral{{color:var(--text-muted)}}
.meta-row-2{{margin-top:0;padding-top:8px;border-top:1px solid var(--border-subtle)}}
.meta span.s{{font-size:1.0625rem;font-weight:400}}
.send-box{{border-left:4px solid var(--color-brand);padding:8px 0 8px 16px;margin:8px 0 16px;font-size:.9375rem}}
.send-box b{{display:block;font-size:.6875rem;font-weight:600;letter-spacing:.08em;
  text-transform:uppercase;color:var(--color-brand);margin-bottom:2px}}
.send-box span{{color:var(--text-muted)}}
tr.send td{{border-bottom-color:var(--text-primary)}}
.send-tag{{font-size:.6875rem;font-weight:600;letter-spacing:.08em;text-transform:uppercase;
  color:var(--color-brand);margin-left:8px}}
nav[role=tablist]{{display:flex;flex-wrap:wrap;border-bottom:1px solid var(--border-subtle)}}
nav button{{appearance:none;background:none;border:0;border-bottom:2px solid transparent;
  padding:12px 0;margin-right:32px;cursor:pointer;color:var(--text-muted);
  font:600 .75rem/1 "Helvetica Neue",Helvetica,"Liberation Sans",sans-serif;letter-spacing:.05em;text-transform:uppercase;
  transition:color var(--dur) linear}}
nav button:hover{{color:var(--text-primary)}}
nav button[aria-selected=true]{{color:var(--text-primary);border-bottom-color:var(--color-brand)}}
nav button:focus-visible{{outline:2px solid var(--color-brand);outline-offset:2px}}
main{{padding:32px 0 96px}}
section[role=tabpanel]>*+*{{margin-top:16px}}
h2{{font-weight:400;font-size:1.375rem;letter-spacing:-.02em;margin-top:48px;
  padding-top:24px;border-top:1px solid var(--border-subtle)}}
section[role=tabpanel]>h2:first-child{{margin-top:0;padding-top:0;border-top:0}}
h3{{font-weight:500;font-size:1.0625rem;margin-top:32px}}
h4,h5{{font-weight:600;font-size:.875rem;margin-top:24px}}
p{{max-width:70ch;text-wrap:pretty}}
ul,ol{{padding-left:1.25rem;max-width:70ch}}
li{{margin:4px 0}}
li::marker{{color:var(--text-subtle)}}
a{{color:inherit;text-decoration:underline;text-decoration-color:var(--text-subtle);text-underline-offset:2px}}
a:hover{{text-decoration-color:var(--color-brand);color:var(--color-brand)}}
code{{font-family:"SF Mono",Menlo,Consolas,monospace;font-size:.875em;
  border:1px solid var(--border-subtle);padding:0 4px}}
.mono{{font-family:"SF Mono",Menlo,Consolas,monospace;font-size:.8125rem;color:var(--text-muted)}}
blockquote{{border-left:2px solid var(--color-brand);padding-left:16px;color:var(--text-muted)}}
hr{{border:0;border-top:1px solid var(--border-subtle);margin:32px 0}}
table{{border-collapse:collapse;width:100%;margin:16px 0}}
th{{text-align:left;font-size:.6875rem;font-weight:600;letter-spacing:.08em;text-transform:uppercase;
  color:var(--text-muted);border-bottom:1px solid var(--text-primary);padding:8px 24px 8px 0}}
td{{border-bottom:1px solid var(--border-subtle);padding:8px 24px 8px 0;vertical-align:top}}
td.num{{font-variant-numeric:tabular-nums;text-align:right;padding-right:24px}}
.requirements-map h2{{margin-top:0;padding-top:0;border-top:0}}
.requirements-map table{{margin-bottom:32px}}
.requirement-status{{width:2rem;font-size:1.125rem;font-weight:700;line-height:1.35}}
.requirement-status.match{{color:var(--color-ok)}}
.requirement-status.miss{{color:var(--color-no)}}
.requirement-status.partial{{color:var(--color-warn)}}
.requirement-name{{width:38%;font-weight:500}}
.requirement-proof{{color:var(--text-muted)}}
.visually-hidden{{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;
  clip:rect(0,0,0,0);white-space:nowrap;border:0}}
footer{{border-top:1px solid var(--border-subtle);padding:16px 0 48px;
  font-size:.75rem;color:var(--text-subtle)}}
@media print{{ nav[role=tablist]{{display:none}} section[hidden]{{display:block !important}} }}
@media (prefers-reduced-motion:reduce){{ *{{transition:none !important}} }}
</style>
</head>
<body>
<header><div class="wrap">
  <div class="brand">cv-match · raport aplikacji · {html.escape(meta["data"])}</div>
  <h1>{html.escape(title)}</h1>
  <div class="meta-row">
    <div class="meta"><b>Score</b><span class="{wclass}">{score_txt}</span></div>
    <div class="meta"><b>Werdykt bramki</b><span class="{wclass}">{werdykt}</span></div>
    <div class="meta"><b>Lokalizacja</b><span>{html.escape(meta["lokalizacja"] or "—")}</span></div>
    <div class="meta"><b>Oferta</b><span>{f'<a href="{html.escape(meta["url"])}">ogłoszenie ↗</a>' if meta["url"] else "—"}</span></div>
  </div>
  <div class="meta-row meta-row-2">
    <div class="meta"><b>Pracodawca faktyczny</b><span class="s">{html.escape((meta["pracodawca"] or "—").split("(")[0].strip())}</span></div>
    <div class="meta"><b>Tryb pracy</b><span class="s">{html.escape((meta["tryb"] or "—").split("(")[0].strip())}</span></div>
    <div class="meta"><b>Wymiar</b><span class="s">{html.escape((meta["wymiar"] or "—").split("(")[0].strip())}</span></div>
    <div class="meta"><b>Umowa</b><span class="s">{html.escape((meta["umowa"] or "—").split(";")[0].strip())}</span></div>
  </div>
  <div class="send-box"><b>Do wysyłki</b>
    {kanal_html}
    {" · ".join(f'<a href="{n}" download>{n}</a> <span>({opis})</span>' for n, opis in do_wysylki)}
  </div>
</div></header>
<div class="wrap">
<nav role="tablist" aria-label="Sekcje raportu">
{nav}
</nav>
<main>
{panels}
</main>
</div>
<footer><div class="wrap">Wygenerowane przez plugin cv-match (bin/zrob-raport.py). Raport lokalny — niczego nie wysyła.</div></footer>
<script>
const tabs=[...document.querySelectorAll('nav [role=tab]')];
const panels=[...document.querySelectorAll('[role=tabpanel]')];
function pick(t){{tabs.forEach(x=>x.setAttribute('aria-selected',x===t));
  panels.forEach(p=>p.hidden=(p.id!=='panel-'+t.id.slice(4)));
  history.replaceState(null,'','#'+t.id.slice(4));}}
tabs.forEach(t=>t.addEventListener('click',()=>pick(t)));
tabs.forEach((t,i)=>t.addEventListener('keydown',e=>{{
  if(e.key==='ArrowRight')pick(tabs[(i+1)%tabs.length]);
  if(e.key==='ArrowLeft')pick(tabs[(i-1+tabs.length)%tabs.length]);
}}));
const h=location.hash.slice(1);const start=tabs.find(t=>t.id==='tab-'+h);if(start)pick(start);
</script>
</body>
</html>
"""
    out = d / "raport.html"
    out.write_text(doc, encoding="utf-8")
    print(f"OK: {out} ({max(1, out.stat().st_size // 1024)} KB, zakładek: {len(tabs)}, plików do pobrania: {len(pliki)})")


if __name__ == "__main__":
    main()
