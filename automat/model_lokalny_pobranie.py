"""Pliki modelu lokalnego: wybór archiwum llama.cpp dla systemu i procesora, pobieranie ze wznowieniem, sumy SHA-256, miejsce na dysku.

Sumy i rozmiary są przypięte w kodzie (wydanie llama.cpp b13171 i model NuExtract3-Q6_K.gguf). Plik trafia pod
docelową nazwę dopiero po zgodnej sumie; do tego czasu leży obok jako `<nazwa>.part` i kolejne uruchomienie dociąga
brakującą resztę (nagłówek `Range`). Zła suma usuwa pobrane dane i kończy się błędem.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import ssl
import tarfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

WERSJA = "b13171"
GB = 10**9  # jak w opisie plików modelu i w Finderze: 1 GB to miliard bajtów
ZAPAS = GB  # wolne miejsce ponad pobierane pliki
PORCJA = 1024 * 1024
LIMIT_SIECI_S = 60
_WYDANIE = f"https://github.com/ggml-org/llama.cpp/releases/download/{WERSJA}/"


class BladInstalacji(Exception):
    """Błąd z gotowym zdaniem dla użytkownika (terminal i panel)."""


@dataclass(frozen=True)
class Plik:
    nazwa: str
    url: str
    suma: str
    rozmiar: int


MODEL = Plik(
    "NuExtract3-Q6_K.gguf",
    "https://huggingface.co/numind/NuExtract3-GGUF/resolve/main/NuExtract3-Q6_K.gguf",
    "cdd65907b7702d10626a269c009c2b778186608b641f6af87e1bcecee00c5baf",
    3_563_027_424,
)
_ARCHIWA = {
    ("Darwin", "arm64"): ("macos-arm64", "2aabc6be47f7287c30c734c6af2118a765b8e1db17bde84af3a34c134561d84b", 17_281_988),
    ("Darwin", "x64"): ("macos-x64", "bae9cd399cb4d676a85c736edbc7c0ef4e186a5be615efd0b8d17bdaaff04b86", 12_864_698),
    ("Linux", "arm64"): ("ubuntu-arm64", "3e4742f96a224d3e28f5eddb9e35dbe69927e63f9abde50fd42231038c4e237d", 19_460_825),
    ("Linux", "x64"): ("ubuntu-x64", "9dfd06783e12d2d03db426fa77497f380acea847b8b3ce1c24b9d6b11b401e9b", 23_947_989),
}
_PROCESORY = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x64", "amd64": "x64"}


def archiwum(system: str, procesor: str) -> Plik:
    """Archiwum llama.cpp dla systemu (`platform.system()`) i procesora (`platform.machine()`)."""
    wpis = _ARCHIWA.get((system, _PROCESORY.get(procesor.lower(), "")))
    if wpis is None:
        raise BladInstalacji(
            f"Model lokalny instaluje się sam na Macu i Linuksie (procesor arm64 albo x64); ten komputer to {system} {procesor}."
        )
    nazwa = f"llama-{WERSJA}-bin-{wpis[0]}.tar.gz"
    return Plik(nazwa, _WYDANIE + nazwa, wpis[1], wpis[2])


def katalog(system: str, dom: Path | None = None) -> Path:
    """Katalog plików modelu w danych użytkownika (Mac: Application Support, Linux: XDG_DATA_HOME albo ~/.local/share)."""
    dom = dom or Path.home()
    if system == "Darwin":
        return dom / "Library" / "Application Support" / "cv-match" / "model"
    baza = os.environ.get("XDG_DATA_HOME") or ""
    return (Path(baza) if baza else dom / ".local" / "share") / "cv-match" / "model"


def gb(bajty: int) -> str:
    return f"{bajty / GB:.1f}".replace(".", ",") + " GB"


def czesc(kat: Path, plik: Plik) -> Path:
    return kat / (plik.nazwa + ".part")


def pobrane(kat: Path, plik: Plik) -> int:
    """Ile bajtów pliku jest już na dysku (cały plik albo część czekająca na wznowienie)."""
    if (kat / plik.nazwa).is_file():
        return plik.rozmiar
    try:
        return min(czesc(kat, plik).stat().st_size, plik.rozmiar)
    except OSError:
        return 0


def sprawdz_miejsce(kat: Path, pliki, wolne=None) -> None:
    """Odmawia przed pobraniem, gdy na dysku nie zmieści się brakująca reszta plików i 1 GB zapasu."""
    do_pobrania = sum(p.rozmiar - pobrane(kat, p) for p in pliki)
    if not do_pobrania:
        return
    wolne = (wolne or (lambda k: shutil.disk_usage(k).free))(kat)
    potrzeba = do_pobrania + ZAPAS
    if wolne < potrzeba:
        raise BladInstalacji(
            f"Za mało miejsca na dysku: potrzeba {gb(potrzeba)} (pliki modelu i 1 GB zapasu), "
            f"wolne {gb(wolne)}, brakuje {gb(potrzeba - wolne)}. Zwolnij miejsce i uruchom instalację jeszcze raz."
        )


def suma_pliku(sciezka: Path) -> str:
    h = hashlib.sha256()
    with open(sciezka, "rb") as f:
        while blok := f.read(PORCJA):
            h.update(blok)
    return h.hexdigest()


def _otworz(zadanie):
    """Połączenie HTTPS; gdy jest `certifi`, używa jego urzędów (Python z python.org na Macu nie ma systemowych)."""
    try:
        import certifi  # noqa: PLC0415

        kontekst = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        kontekst = ssl.create_default_context()
    return urllib.request.urlopen(zadanie, timeout=LIMIT_SIECI_S, context=kontekst)  # noqa: S310 — adresy przypięte w kodzie


def pobierz(plik: Plik, kat: Path, otworz=None, postep=None) -> Path:
    """Pobiera `plik` do `kat` (dociąga istniejącą część), sprawdza sumę i dopiero wtedy nadaje docelową nazwę."""
    cel, tymczasowy = kat / plik.nazwa, czesc(kat, plik)
    if cel.is_file():
        if suma_pliku(cel) == plik.suma:
            return cel
        cel.unlink()
    kat.mkdir(parents=True, exist_ok=True)
    jest = tymczasowy.stat().st_size if tymczasowy.is_file() else 0
    if jest > plik.rozmiar:
        tymczasowy.unlink()
        jest = 0
    if jest < plik.rozmiar:
        naglowki = {"User-Agent": "cv-match", **({"Range": f"bytes={jest}-"} if jest else {})}
        try:
            with (otworz or _otworz)(urllib.request.Request(plik.url, headers=naglowki)) as odp:
                dopisz = bool(jest) and getattr(odp, "status", 200) == 206
                jest = jest if dopisz else 0
                with open(tymczasowy, "ab" if dopisz else "wb") as f:
                    while blok := odp.read(PORCJA):
                        f.write(blok)
                        jest += len(blok)
                        if postep:
                            postep(plik, jest)
        except (urllib.error.URLError, OSError) as e:
            powod = getattr(e, "reason", None) or e
            raise BladInstalacji(
                f"Pobieranie {plik.nazwa} przerwane ({powod}). Pobrana część zostaje na dysku: "
                "uruchom instalację jeszcze raz, a pobieranie ruszy od tego miejsca."
            ) from None
    if jest < plik.rozmiar:
        raise BladInstalacji(
            f"Pobieranie {plik.nazwa} urwało się na {gb(jest)} z {gb(plik.rozmiar)}. "
            "Uruchom instalację jeszcze raz, a pobieranie ruszy od tego miejsca."
        )
    if suma_pliku(tymczasowy) != plik.suma:
        tymczasowy.unlink()
        raise BladInstalacji(
            f"Błędna suma SHA-256 pobranego pliku {plik.nazwa}: usunąłem go. Uruchom instalację jeszcze raz."
        )
    os.replace(tymczasowy, cel)
    return cel


def program(kat: Path) -> Path:
    """Ścieżka `llama-server` z rozpakowanego archiwum (biblioteki i akceleracja Metal leżą obok niego)."""
    return kat / f"llama-{WERSJA}" / "llama-server"


def rozpakuj(paczka: Path, kat: Path) -> Path:
    """Rozpakowuje sprawdzone archiwum do `kat/llama-<wersja>`; katalog pojawia się dopiero w całości."""
    cel = program(kat)
    if cel.is_file():
        return cel
    robocze = kat / f".llama-{WERSJA}.rozpakowanie"
    shutil.rmtree(robocze, ignore_errors=True)
    shutil.rmtree(cel.parent, ignore_errors=True)
    try:
        with tarfile.open(paczka) as tar:
            tar.extractall(robocze, filter="data")
        znalezione = sorted(robocze.rglob("llama-server"))
        if not znalezione:
            raise BladInstalacji(f"W archiwum {paczka.name} nie ma programu llama-server.")
        os.replace(znalezione[0].parent, cel.parent)
    except (tarfile.TarError, OSError) as e:
        raise BladInstalacji(f"Nie udało się rozpakować {paczka.name}: {e}") from None
    finally:
        shutil.rmtree(robocze, ignore_errors=True)
    cel.chmod(cel.stat().st_mode | 0o755)
    return cel
