#!/usr/bin/env python3
"""Konwertuje CV z HTML (wynik skilla cv-przepisz-cv) do PDF gotowego do wysłania.

Silnik: Google Chrome w trybie headless (obecny na macOS bez instalacji zależności).
Domyślnie goły HTML (semantyczne tagi z persony GEMA, bez CSS) jest owijany
w konserwatywny szkielet typograficzny do druku (A4, czytelna czcionka, RODO drobnym).
Flaga --surowy drukuje plik bez opakowania (gdy HTML ma już własne style).

Użycie:
  python3 bin/zrob-pdf.py wyniki/<katalog>/cv-dopasowane.html
  python3 bin/zrob-pdf.py wejscie.html -o /sciezka/cv.pdf --surowy
"""

import argparse
import os
import pathlib
import subprocess
import sys
import tempfile

CHROME_MAC = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHROME_KANDYDACI = [
    CHROME_MAC,
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    # VPS (Ubuntu): ta sama procedura co na Macu
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium",
    # Windows
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]

SZKIELET = """<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="UTF-8">
<title>CV</title>
<style>
  @page {{ size: A4; margin: 14mm 16mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
         font-size: 10.5pt; line-height: 1.35; color: #111; margin: 0; }}
  h1 {{ font-size: 20pt; margin: 0 0 2mm; letter-spacing: .01em; }}
  h2 {{ font-size: 11.5pt; text-transform: uppercase; letter-spacing: .06em;
        border-bottom: 1px solid #999; padding-bottom: 1mm; margin: 4mm 0 2.2mm; }}
  h3 {{ font-size: 10.5pt; margin: 3.5mm 0 1mm; }}
  ul {{ margin: 1mm 0 2mm; padding-left: 5mm; }}
  li {{ margin: .8mm 0; }}
  p  {{ margin: 1.5mm 0; }}
  time {{ color: #555; font-style: italic; }}
  /* Stanowisko dzieli się między stronami tylko między punktami; nagłówki i data trzymają się pierwszego punktu.
     `time` jako blok, bo break-after nie działa na elemencie w linii. */
  h1, h2, h3 {{ break-after: avoid; }}
  h3 + time {{ display: block; }}
  h3 + p, h3 + time {{ break-after: avoid; }}
  li, p {{ break-inside: avoid; orphans: 2; widows: 2; }}
  p:last-of-type em {{ font-size: 8pt; color: #555; }}
</style>
</head>
<body>
{tresc}
</body>
</html>"""


STYLE_UKLADU = {
    "ats": "",
    "nowoczesny": """
      h1 { color: #173c48; font-size: 23pt; }
      h2 { color: #173c48; border-color: #b7c8ce; text-transform: none; }
    """,
    "zwiezly": """
      @page { margin: 11mm 13mm; }
      body { font-size: 9.5pt; line-height: 1.24; }
      h2 { margin: 2.8mm 0 1.4mm; }
      h3 { margin: 2.4mm 0 .7mm; }
      li { margin: .45mm 0; }
    """,
}


def do_druku_html(tresc: str, uklad: str) -> str:
    """Zachowuje tekst i strukturę CV, dodając wybrany styl druku."""
    styl = STYLE_UKLADU[uklad]
    if "<html" not in tresc.lower():
        return SZKIELET.format(tresc=tresc).replace("</style>", f"{styl}</style>", 1)
    if not styl:
        return tresc
    import re
    arkusz = f"<style>{styl}</style>"
    return re.sub(r"</head\s*>", lambda m: arkusz + m.group(), tresc, count=1, flags=re.I) if re.search(
        r"</head\s*>", tresc, re.I,
    ) else arkusz + tresc


LIMIT_TMPDIR_CHROME = 55  # sun_path (Linux 108 / macOS 104) minus /.org.chromium.Chromium.XXXXXX/SingletonSocket (46 B)


def baza_tmp_chrome(baza: str | None = None, limit: int = LIMIT_TMPDIR_CHROME, zapas: int = 16) -> str:
    """Katalog bazowy na katalog tymczasowy Chrome: mieści ścieżkę gniazda SingletonSocket w limicie POSIX."""
    kandydat = os.path.normpath(baza if baza is not None else tempfile.gettempdir())
    if os.name == "posix" and len(kandydat.encode("utf-8")) + zapas > limit and os.path.isdir("/tmp"):
        return "/tmp"
    return kandydat


def znajdz_chrome() -> str:
    for sciezka in CHROME_KANDYDACI:
        if pathlib.Path(sciezka).exists():
            return sciezka
    sys.exit("BŁĄD: nie znaleziono Chrome/Chromium/Brave/Edge w /Applications — "
             "zainstaluj Chrome albo drukuj HTML do PDF ręcznie (Cmd+P).")


def main() -> None:
    ap = argparse.ArgumentParser(description="CV: HTML → PDF (Chrome headless)")
    ap.add_argument("html", help="ścieżka do pliku HTML z CV (np. cv-dopasowane.html)")
    ap.add_argument("-o", "--wyjscie", help="ścieżka PDF (domyślnie obok wejścia, .pdf)")
    ap.add_argument("--surowy", action="store_true",
                    help="nie owijaj w szkielet typograficzny (HTML ma własne style)")
    ap.add_argument("--uklad", choices=STYLE_UKLADU, default="ats", help="układ typograficzny CV")
    ap.add_argument("--force", action="store_true",
                    help="drukuj mimo że HTML jest starszy niż odpowiadający MD (świadomie)")
    args = ap.parse_args()

    zrodlo = pathlib.Path(args.html).expanduser().resolve()
    if not zrodlo.is_file():
        sys.exit(f"BŁĄD: nie ma pliku {zrodlo}")

    # GUARD anty-rozjazd (D-2026-07-17-18): PDF idzie z HTML, ale poprawki często
    # nanoszone są tylko na .md — wtedy PDF wychodziłby CICHO ze starej treści.
    # Jeśli obok HTML jest .md nowszy niż HTML → przerwij głośno (chyba że --force).
    md = zrodlo.with_suffix(".md")
    if md.is_file() and md.stat().st_mtime > zrodlo.stat().st_mtime + 1 and not args.force:
        sys.exit(
            f"STOP: {md.name} jest NOWSZY niż {zrodlo.name} — HTML nie zawiera "
            f"najnowszych poprawek, a PDF czyta HTML.\n"
            f"Zregeneruj {zrodlo.name} z {md.name} (nanieś te same zmiany na HTML), "
            f"potem powtórz. Świadomie mimo to → dodaj --force."
        )

    pdf = pathlib.Path(args.wyjscie).expanduser().resolve() if args.wyjscie \
        else zrodlo.with_suffix(".pdf")
    chrome = znajdz_chrome()

    tresc = zrodlo.read_text(encoding="utf-8")
    tmp_path = None
    if not args.surowy and ("<html" not in tresc.lower() or args.uklad != "ats"):
        fd, tmp = tempfile.mkstemp(suffix=".html", prefix="cv-druk-")
        tmp_path = pathlib.Path(tmp)
        with os.fdopen(fd, "w", encoding="utf-8") as plik:
            plik.write(do_druku_html(tresc, args.uklad))
        do_druku = tmp_path
    else:
        do_druku = zrodlo

    # Chrome odmawia startu jako root bez --no-sandbox (VPS chodzi na root).
    # Osobny, krótki TMPDIR i profil: gniazdo SingletonSocket mieści się w limicie POSIX, a resztki Chrome znikają po druku.
    piaskownica = ["--no-sandbox"] if getattr(os, "geteuid", lambda: 1)() == 0 else []
    try:
        with tempfile.TemporaryDirectory(prefix="c-", dir=baza_tmp_chrome()) as chrome_tmp:
            env = {**os.environ, "TMPDIR": chrome_tmp, "TMP": chrome_tmp, "TEMP": chrome_tmp}
            wynik = subprocess.run(
                [chrome, "--headless", "--disable-gpu", *piaskownica,
                 f"--user-data-dir={chrome_tmp}/p",
                 f"--print-to-pdf={pdf}", "--no-pdf-header-footer",
                 do_druku.as_uri()],
                capture_output=True, text=True, timeout=60, env=env,
            )
        if wynik.returncode != 0 or not pdf.is_file() or pdf.stat().st_size < 1024:
            sys.exit(f"BŁĄD druku (kod {wynik.returncode}): {wynik.stderr.strip()[:500]}")
    finally:
        if tmp_path:
            tmp_path.unlink(missing_ok=True)

    print(f"OK: {pdf} ({pdf.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
