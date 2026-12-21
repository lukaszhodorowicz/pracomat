#!/usr/bin/env python3
"""Buduje paczkę wydania cv-match do publicznego repozytorium wydań: archiwum programu, sumę SHA-256 i `instaluj.sh`.

Użycie: python3 bin/zbuduj-wydanie.py --wersja 2026.12.17.1 --wyjscie KATALOG
        python3 bin/zbuduj-wydanie.py --lista        (sama lista zawartości, do przeglądu)

Do archiwum trafiają wyłącznie pliki śledzone przez gita, które pasują do listy dozwolonych ścieżek (DOZWOLONE).
Przed spakowaniem każdy plik przechodzi skan danych prywatnych: reguły testu przenośności
(`tests/automat/reguly_prywatnosci.py`) oraz ścieżki katalogu domowego administratora, adresy IP i tokeny.
Jedno trafienie przerywa budowanie kodem 1 i paczka nie powstaje. Skrypt sam nie wchodzi do paczki.
"""

from __future__ import annotations

import argparse
import datetime
import gzip
import hashlib
import importlib.util
import io
import re
import subprocess
import sys
import tarfile
from fnmatch import fnmatchcase
from pathlib import Path

KORZEN = Path(__file__).resolve().parents[1]
ARCHIWUM, SUMA, INSTALATOR, LISTA, PLIK_WERSJI = "cv-match.tar.gz", "cv-match.tar.gz.sha256", "instaluj.sh", "zawartosc.txt", "WERSJA"
# Publiczne repozytorium wydań (decyzja właściciela 17.12.2026). Jego adres jest jedynym dozwolonym wystąpieniem
# nazwy konta autora w paczce; złożony z kawałków, żeby ten plik sam nie zawierał znacznika prywatnego.
REPO_WYDAN = "lu" + "kasz" + "hodoro" + "wicz/cv-match-wydania"

# Lista dozwolona: wzorce `fnmatch` na ścieżkach względem repozytorium (`*` obejmuje też podkatalogi).
DOZWOLONE = (
    "automat/*",
    "czujka/*",
    "odsiew/*",
    "potok/*",
    "config/przyklad/*",
    "requirements.txt",
    "README-instalacja.md",
    # bin/: polecenia instalacji i programy, które woła kod rozwiązania (jednorazowe skrypty autora zostają w repozytorium)
    "bin/cv-match",
    "bin/instaluj.sh",
    "bin/baza_faktow.py",
    "bin/dociagnij_opisy.py",
    "bin/dociagnij-opisy.py",
    "bin/opis_jsonld.py",
    "bin/sprawdz-zywotnosc.py",
    "bin/zwiad-kanal-bez-ai.py",
    "bin/zrob-pdf.py",
    "bin/zrob-raport.py",
    "bin/list-md2html.py",
    "bin/filtry_agregatorow.py",
    "bin/import-z-baserow.py",
    "bin/linkedin-api.py",
    "bin/sprawdz-potwierdzenia.py",
    "bin/utworz-magazyn.py",
    # vps/: wyłącznie brama modelu, którą importuje kod, i skrypt startu modelu lokalnego (bez jednostek i adresów serwera)
    "vps/model*.py",
    "vps/modele_plik.py",
    "vps/codex_narzedzia_mcp.py",
    "vps/model-pol-start.sh",
    # skills/: wyłącznie instrukcje kroków potoku, które czyta kod (kroki_modelu, kroki_pisanie, kroki_formularz),
    # i narzędzie pokrycia faktów filtra faktów z modułami, które importuje (bez testów i plików tylko dla Claude Code)
    "skills/dopasuj-cv/SKILL.md",
    "skills/dopasuj-cv/references/tryb-samodzielny.md",
    "skills/dopasuj-cv/references/co-przyjmuje-kanal.md",
    "skills/cv-research-firmy/SKILL.md",
    "skills/cv-przepisz-cv/SKILL.md",
    "skills/cv-przepisz-cv/references/prompt-przepisz-cv.md",
    "skills/cv-napisz-list/SKILL.md",
    "skills/cv-zweryfikuj/bin/szukaj-fakt.py",
    "skills/cv-zweryfikuj/bin/szukaj_fakt_baza.py",
    "skills/cv-zweryfikuj/bin/szukaj_fakt_slownik.py",
    # dokumenty, do których odsyła README-instalacja.md
    "docs/harmonogram.md",
    "docs/logowanie-chatgpt-panel.md",
    "docs/logowanie-chatgpt-kod.png",
)
# Zakazane nawet wtedy, gdy ktoś poszerzy listę dozwoloną (części ścieżki albo jej początek).
ZAKAZANE_CZESCI = {"tests", "dane", "wyniki", ".agent", ".claude", ".git", "__pycache__", "archiwum"}

RX_IP = re.compile(r"(?<![\w.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\w.]*\d)")
RX_TOKENY = (
    ("klucz API", re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{24,}")),
    ("token GitHuba", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("token komunikatora", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}|\b\d{8,10}:[A-Za-z0-9_-]{35}\b")),
    ("klucz chmury", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("klucz prywatny", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("token JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.")),
    ("sekret wpisany wprost", re.compile(r"(?i)(?:token|secret|sekret|has[lł]o|password|api[_-]?key|klucz)\w*\s*[=:]\s*[\"'](?=[^\"']*\d)[A-Za-z0-9_+=-]{24,}[\"']")),  # z cyfrą: opisowe nazwy to nie sekrety
)


class BladWydania(Exception):
    """Paczka nie powstaje: plik spoza listy, trafienie skanu albo brak wymaganego pliku."""


def reguly(korzen: Path = KORZEN):
    """Reguły testu przenośności wczytane z pliku testów (jedno źródło prawdy, bez zależności testów)."""
    plik = korzen / "tests" / "automat" / "reguly_prywatnosci.py"
    spec = importlib.util.spec_from_file_location("reguly_prywatnosci", plik)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def sledzone(korzen: Path = KORZEN) -> list[str]:
    """Ścieżki plików śledzonych przez gita: plik spoza gita (konfiguracja, dane, notatki) nie ma jak trafić do paczki."""
    wynik = subprocess.run(["git", "ls-files", "-z"], cwd=korzen, capture_output=True, check=True)
    return sorted(n for n in wynik.stdout.decode("utf-8").split("\0") if n)


def dozwolony(sciezka: str) -> bool:
    czesci = sciezka.split("/")
    if ZAKAZANE_CZESCI & set(czesci) or (czesci[0] == "config" and czesci[1:2] != ["przyklad"]):
        return False
    return any(fnmatchcase(sciezka, wzorzec) for wzorzec in DOZWOLONE)


def _w_paczce(s: str, korzen: Path) -> bool:
    p = korzen / s
    if not dozwolony(s) or not p.is_file():
        return False
    if not p.is_symlink():
        return True
    # Dowiązanie (np. druga nazwa programu w bin/) wchodzi jako zwykły plik z treścią celu, o ile cel też jest dozwolony.
    cel, baza = p.resolve(), korzen.resolve()
    return cel.is_relative_to(baza) and dozwolony(cel.relative_to(baza).as_posix())


def wybierz(sciezki: list[str], korzen: Path = KORZEN) -> list[str]:
    """Pliki do paczki: z listy dozwolonej, posortowane; dowiązanie tylko do innego dozwolonego pliku repozytorium."""
    return sorted(s for s in sciezki if _w_paczce(s, korzen))


def _ip_prywatne(oktety) -> bool:
    a = [int(o) for o in oktety]
    if any(o > 255 for o in a):
        return False  # to nie adres (np. numer wersji)
    return not (a[0] in (0, 127) or a == [255, 255, 255, 255])


def skanuj_tekst(nazwa: str, tekst: str, r) -> list[str]:
    """Trafienia skanu w jednym pliku jako zdania „plik: co znaleziono”."""
    tekst = tekst.replace(REPO_WYDAN, "WYDANIA")  # adres publicznego repozytorium wydań jest jawny
    male, trafienia = tekst.lower(), []
    for z in r.ZNACZNIKI + r.NAZWISKA + r.FIRMY:
        if z.lower() in male:
            trafienia.append(f"{nazwa}: znacznik prywatny {z!r}")
    for domena in r.RX_EMAIL.findall(tekst):
        if domena.lower() not in r.DOZWOLONE_DOMENY:
            trafienia.append(f"{nazwa}: adres e-mail z domeną {domena}")
    for trojki in r.RX_TELEFON.findall(tekst):
        if set("".join(trojki)) != {"0"}:
            trafienia.append(f"{nazwa}: numer telefonu")
    for m in RX_IP.finditer(tekst):
        if _ip_prywatne(m.groups()):
            trafienia.append(f"{nazwa}: adres IP {m.group(0)}")
    for opis, rx in RX_TOKENY:
        if rx.search(tekst):
            trafienia.append(f"{nazwa}: {opis}")
    return trafienia


def skanuj(sciezki: list[str], korzen: Path = KORZEN, r=None) -> list[str]:
    r = r or reguly()
    trafienia = []
    for s in sciezki:
        dane = (korzen / s).read_bytes()
        try:
            tekst = dane.decode("utf-8")
        except UnicodeDecodeError:
            if b"\0" in dane[:4096]:
                continue  # plik binarny (czcionka, obraz): nie ma w nim czytelnych reguł
            tekst = dane.decode("utf-8", errors="replace")
        trafienia += skanuj_tekst(s, tekst, r)
    return trafienia


def wersja_domyslna(korzen: Path = KORZEN) -> str:
    """Numer wersji z daty i skrótu commita (proces wydania podaje własny przez `--wersja`)."""
    w = subprocess.run(["git", "log", "-1", "--format=%cd.%h", "--date=format:%Y.%m.%d"], cwd=korzen, capture_output=True, text=True, check=False)
    return w.stdout.strip() or datetime.date.today().strftime("%Y.%m.%d")


def spakuj(sciezki: list[str], wersja: str, korzen: Path = KORZEN) -> bytes:
    """Archiwum tar.gz z jednym katalogiem `cv-match-<wersja>/`; te same pliki dają ten sam bajt w bajt wynik."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,40}", wersja):
        raise BladWydania(f"Numer wersji ma niedozwolone znaki: {wersja!r}")
    przedrostek, bufor = f"cv-match-{wersja}/", io.BytesIO()

    def dodaj(tar, nazwa: str, dane: bytes, wykonywalny: bool) -> None:
        info = tarfile.TarInfo(przedrostek + nazwa)
        info.size, info.mode, info.mtime = len(dane), 0o755 if wykonywalny else 0o644, 0
        info.uname = info.gname = ""
        tar.addfile(info, io.BytesIO(dane))

    with gzip.GzipFile(fileobj=bufor, mode="wb", mtime=0) as gz, tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
        dodaj(tar, PLIK_WERSJI, (wersja + "\n").encode(), False)
        for s in sciezki:
            p = korzen / s
            dodaj(tar, s, p.read_bytes(), bool(p.stat().st_mode & 0o111) or s.startswith("bin/"))
    return bufor.getvalue()


def zbuduj(wyjscie: Path, wersja: str, korzen: Path = KORZEN, sciezki: list[str] | None = None, r=None) -> list[str]:
    """Skan, archiwum, suma i instalator w `wyjscie`; zwraca listę plików paczki. Trafienie skanu = wyjątek, zero plików."""
    wybrane = wybierz(sledzone(korzen) if sciezki is None else sciezki, korzen)
    for wymagany in ("bin/instaluj.sh", "bin/cv-match", "requirements.txt", "automat/instaluj.py"):
        if wymagany not in wybrane:
            raise BladWydania(f"W paczce brakuje wymaganego pliku {wymagany}")
    trafienia = skanuj(wybrane, korzen, r)
    if trafienia:
        raise BladWydania("Skan danych prywatnych zatrzymał wydanie:\n  " + "\n  ".join(trafienia))
    archiwum = spakuj(wybrane, wersja, korzen)
    wyjscie.mkdir(parents=True, exist_ok=True)
    (wyjscie / ARCHIWUM).write_bytes(archiwum)
    (wyjscie / SUMA).write_text(f"{hashlib.sha256(archiwum).hexdigest()}  {ARCHIWUM}\n", encoding="utf-8")
    (wyjscie / INSTALATOR).write_bytes((korzen / "bin" / "instaluj.sh").read_bytes())
    (wyjscie / LISTA).write_text("\n".join([PLIK_WERSJI, *wybrane]) + "\n", encoding="utf-8")
    return wybrane


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wersja", help="numer wersji (domyślnie data i skrót commita)")
    ap.add_argument("--wyjscie", help="katalog na archiwum, sumę, instaluj.sh i listę zawartości")
    ap.add_argument("--lista", action="store_true", help="wypisz listę zawartości i wynik skanu, niczego nie buduj")
    a = ap.parse_args(argv)
    if not a.lista and not a.wyjscie:
        ap.error("podaj --wyjscie KATALOG albo --lista")
    try:
        if a.lista:
            wybrane = wybierz(sledzone())
            trafienia = skanuj(wybrane)
            print("\n".join([PLIK_WERSJI, *wybrane]))
            if trafienia:
                raise BladWydania("Skan danych prywatnych:\n  " + "\n  ".join(trafienia))
            return 0
        wersja = a.wersja or wersja_domyslna()
        wybrane = zbuduj(Path(a.wyjscie), wersja)
    except (BladWydania, OSError, subprocess.CalledProcessError) as e:
        print(f"BŁĄD WYDANIA: {e}", file=sys.stderr)
        return 1
    print(f"wydanie {wersja}: {len(wybrane) + 1} plików w {Path(a.wyjscie) / ARCHIWUM}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
