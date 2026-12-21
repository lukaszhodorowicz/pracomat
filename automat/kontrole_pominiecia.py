"""Jedna lista kontroli potoku, które właściciel może pominąć przyciskiem „Pisz mimo to”, oraz szczegóły oceny poniżej progu.

Zatrzymanie, które jest decyzją (a nie błędem technicznym), ma tu wpis: początek surowego powodu, nazwę kontroli zapisywaną
w `decyzje` (akcja `pomin-kontrole`) i krok, od którego potok rusza dalej w tej samej teczce. Pusty krok oznacza nowy bieg,
w którym krok kontroli idzie jeszcze raz, już bez tej jednej kontroli (kontrole kroku `kanal`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from automat import potok_wznowienie as pw

# (początek powodu małymi literami, nazwa kontroli, krok wznowienia w tej samej teczce albo "")
KONTROLE: tuple[tuple[str, str, str], ...] = (
    ("kanał prowadzi do innej oferty", "kanal:inna_oferta", ""),
    ("kanał prowadzi do innej firmy", "kanal:inna_firma", ""),
    ("kanał: firma i tytuł niepotwierdzone", "kanal:niepotwierdzone", ""),
    ("kanał: firma niepotwierdzona", "kanal:firma_niepotwierdzona", ""),
    ("kanał: ogłoszenia nie ma w publicznym api", "kanal:brak_w_api", ""),
    ("kanał płatny", "kanal:platny", ""),
    ("kanał: brak darmowej ścieżki aplikowania", "kanal:brak_sciezki", ""),
    ("kraj:", "kanal:kraj", ""),
    ("tryb: praca w biurze albo hybryda", "tryb", "kanal"),
    ("tryb pracy nie pasuje do profilu", "tryb", "kanal"),
    ("ocena ", "ocena", "research"),
    ("research:", "research", "cv"),
)
_RX_OCENA = re.compile(r"^ocena\s+(?:(\d+)%|brak procentu\b)", re.I)
_RX_POWOD_BRAKU = re.compile(r"\*\*Score: brak\*\* \((.+?)\)\.")
_RX_PROG = re.compile(r"Próg bramki:\s*(\d+)%")
_RX_MYSLNIK = re.compile(r"\s+[—–-]\s+")


def kontrola_do_pominiecia(powod: str) -> str:
    """Nazwa kontroli z surowego powodu zatrzymania albo pusty tekst (błąd techniczny i powód spoza listy)."""
    p = " ".join((powod or "").split())
    low = p.lower()
    if not p or pw.czy_blad_techniczny(p):
        return ""
    if low.startswith("ocena") and not _RX_OCENA.match(low):
        return ""
    return next((nazwa for pocz, nazwa, _ in KONTROLE if low.startswith(pocz)), "")


def etykieta_pominiecia(kontrola: str) -> str:
    return "Pisz wyjątkowo" if kontrola == "tryb" else "Pisz mimo to"


def krok_wznowienia(kontrola: str) -> str:
    """Krok, od którego potok rusza po pominięciu kontroli w tej samej teczce; pusty = nowy bieg."""
    return next((krok for _, nazwa, krok in KONTROLE if nazwa == kontrola), "")


def krok_kontroli(kontrola: str) -> str:
    """Krok potoku, do którego należy kontrola (`kanal:platny` → `kanal`, `ocena` → `ocena`)."""
    return str(kontrola or "").split(":")[0]


def czy_kanalu(kontrola: str) -> bool:
    return krok_kontroli(kontrola) == "kanal"


@dataclass(frozen=True)
class OcenaPonizejProgu:
    """Wynik oceny (None = oferta bez procentu, `powod` mówi dlaczego), próg z biegu, braki (✗) i mocne strony (✓) z `ocena.md`."""

    wynik: int | None
    prog: int | None = None
    braki: tuple[str, ...] = ()
    mocne: tuple[str, ...] = ()
    powod: str = ""

    def _bez_procentu(self) -> str:
        return "Oferta nie ma procentu dopasowania" + (f": {self.powod}" if self.powod else "")

    @property
    def wynik_i_prog(self) -> str:
        if self.wynik is None:
            return self._bez_procentu()
        return f"{self.wynik}% przy progu {self.prog}%" if self.prog is not None else f"{self.wynik}%, poniżej progu"

    def co_sie_stalo(self) -> str:
        if self.wynik is None:
            return f"{self._bez_procentu()}."
        prog = f" {self.prog}%" if self.prog is not None else " pisania CV"
        brak = f" Największy brak: {self.braki[0]}" if self.braki else ""
        return f"Ocena dopasowania {self.wynik}% jest poniżej progu{prog}.{brak}"


def ocena_ponizej_progu(powod: str, kat: Path | None = None) -> OcenaPonizejProgu | None:
    """Szczegóły zatrzymania „ocena N%: …” albo „ocena brak procentu: …” z powodu i pliku `ocena.md` teczki; None, gdy to inne zatrzymanie."""
    p = " ".join((powod or "").split())
    m = _RX_OCENA.match(p)
    if not m:
        return None
    plik = kat / "ocena.md" if kat else None
    try:
        tekst = plik.read_text(encoding="utf-8") if plik and plik.is_file() else ""
    except OSError:
        tekst = ""
    prog = _RX_PROG.search(tekst)
    braki, mocne = [], []
    for linia in tekst.splitlines():
        znak, reszta = linia[:1], " ".join(linia[1:].split())
        if znak == "✗" and reszta:
            wymaganie, *dowod = _RX_MYSLNIK.split(reszta, maxsplit=1)
            brak = (dowod[0] if dowod else wymaganie).rstrip(" —–-")
            braki.append(brak if brak.endswith((".", "!", "?")) else f"{brak}.")
        elif znak == "✓" and reszta:
            mocne.append(_RX_MYSLNIK.split(reszta, maxsplit=1)[0])
    wynik, powod_braku = int(m.group(1)) if m.group(1) else None, ""
    if wynik is None:
        z_pliku = _RX_POWOD_BRAKU.search(tekst)
        powod_braku = p[m.end():].strip(" :.") or (z_pliku.group(1) if z_pliku else "")
    return OcenaPonizejProgu(wynik, int(prog.group(1)) if prog else None, tuple(braki), tuple(mocne), powod_braku)
