"""Wyciąg faktów z wklejonego tekstu CV: model proponuje fakty z cytatami, kod sprawdza każdy cytat w tekście.

Fakt trafia do „pewnych” tylko wtedy, gdy jego cytat stoi w tekście CV (porównanie bez ogonków, wielkości liter
i różnic w odstępach), każda liczba z treści stoi w cytacie, a treść nie ma słowa mocniejszego niż cytat
(„zarządzała”, „zespołem”…). Reszta idzie do „niepewnych” z powodem do pokazania użytkownikowi; do bazy nic
nie trafia bez jego zatwierdzenia. Wywołanie idzie przez `automat.brama` (etap `baza_wyciag` w modele.toml),
zużycie trafia do `stan.db` (tabela `kroki`, bieg „baza”).

Użycie: python3 -m automat.baza_wyciag <tekst.txt> [--modele modele.toml] [--stan stan.db] [--dane DIR] [--wynik plik.json]
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

from automat import konfiguracja, teczka
from automat import obca_tresc as obca
from automat import stan as st
from automat.brama import BladOdpowiedzi, Brama, wyciag_json
from model_prompt import polacz, prefiks
KORZEN = Path(__file__).resolve().parents[1]
PROMPT = Path(__file__).resolve().parent / "prompty" / "baza-wyciag.md"
ETAP = "baza_wyciag"
BIEG = "baza"
LIMIT_S = 600
MIN_CYTAT = 3  # znaków po normalizacji: krótszy „cytat” pasuje wszędzie
PLIKI_TEMATOW = {
    "profil": "00-rdzen/profil.md",
    "doswiadczenie": "00-rdzen/doswiadczenie.md",
    "edukacja": "00-rdzen/edukacja-certyfikaty.md",
    "jezyki": "00-rdzen/jezyki.md",
    "publikacje": "00-rdzen/publikacje-media.md",
    "kontakt": "00-rdzen/profil.md",  # dane-kontaktowe.md składa kod z kandydat.toml i nadpisuje
}
TEMATY = (*PLIKI_TEMATOW, "umiejetnosci")
ZNACZNIKI = ("", "⚠")
# Rdzenie słów, które podnoszą rangę: w treści faktu tylko wtedy, gdy stoją też w cytacie.
RANGA = (
    "zarzadz",
    "kierow",
    "zespol",
    "lider",
    "nadzor",
    "manag",
    "head of",
    "dyrektor",
    "szef",
)
RX_LICZBA = re.compile(r"\d+(?:[.,]\d+)?")
POWODY = {
    "cytat": "Nie znaleziono tego fragmentu w Twoim CV.",
    "format": "Ten fakt wymaga osobnego sprawdzenia.",
    "liczba": "Liczba w tym fakcie nie występuje w cytowanym fragmencie CV.",
    "ranga": "Ten fakt brzmi mocniej niż fragment CV, z którego pochodzi.",
    "temat": "Nie wiadomo, do której części bazy pasuje ten fakt.",
    "znacznik": "Ten fakt wymaga osobnego sprawdzenia.",
    "pusty": "Fakt bez treści.",
}


def normalizuj(tekst: str) -> str:
    """Bez ogonków, małe litery, pojedyncze odstępy (żeby cytat z PDF-u też pasował)."""
    t = unicodedata.normalize("NFKD", str(tekst or "").casefold()).replace("ł", "l")
    t = "".join(z for z in t if not unicodedata.combining(z))
    t = re.sub(r"[‐-―−]", "-", t).replace("„", '"').replace("”", '"').replace("’", "'")
    return re.sub(r"\s+", " ", t).strip()


def plik_tematu(temat: str, sekcja: str) -> str:
    """Plik bazy dla tematu; umiejętności idą do `10-umiejetnosci/<obszar>.md`."""
    if temat == "umiejetnosci":
        return f"10-umiejetnosci/{teczka.slug(sekcja or 'umiejetnosci')}.md"
    return PLIKI_TEMATOW[temat]


def sprawdz_fakt(f: dict, zrodlo_norm: str) -> str:
    """Pusty napis = fakt pewny; inaczej klucz powodu z POWODY."""
    tresc, cytat = f["tresc"], f["cytat"]
    if not tresc:
        return "pusty"
    c = normalizuj(cytat)
    if len(c) < MIN_CYTAT or c not in zrodlo_norm:
        return "cytat"
    if f["temat"] not in TEMATY:
        return "temat"
    if f["znacznik"] not in ZNACZNIKI:
        return "znacznik"
    if tresc[:1] in ("⛔", "⚠") or "_(potw." in tresc:
        return "format"
    t = normalizuj(tresc)
    c_liczby = {x.replace(",", ".") for x in RX_LICZBA.findall(c)}
    if any(x.replace(",", ".") not in c_liczby for x in RX_LICZBA.findall(t)):
        return "liczba"
    if any(r in t and r not in c for r in RANGA):
        return "ranga"
    return ""


def _oczysc(surowy: dict) -> dict:
    jeden = lambda x: " ".join(str(x or "").split())
    return {
        "temat": jeden(surowy.get("temat")).lower(),
        "sekcja": jeden(surowy.get("sekcja")),
        "tresc": jeden(surowy.get("tresc")),
        "cytat": jeden(surowy.get("cytat")),
        "znacznik": jeden(surowy.get("znacznik")),
        "liczba_model": bool(surowy.get("liczba")),
    }


def rozdziel(odpowiedz: dict, tekst_cv: str) -> dict:
    """{pewne, niepewne} z odpowiedzi modelu; fakt w „niepewnych” ma `powod` (zdanie dla użytkownika)."""
    fakty = odpowiedz.get("fakty")
    if not isinstance(fakty, list):
        raise BladOdpowiedzi("odpowiedź bez listy „fakty”")
    zrodlo = normalizuj(tekst_cv)
    pewne, niepewne, widziane = [], [], set()
    for surowy in fakty:
        if not isinstance(surowy, dict):
            continue
        f = _oczysc(surowy)
        klucz = (f["temat"], f["sekcja"], normalizuj(f["tresc"]))
        if klucz in widziane:
            continue
        widziane.add(klucz)
        f["liczba"] = (
            f.pop("liczba_model")
            or bool(RX_LICZBA.search(f["tresc"]))
            or f["tresc"].startswith("**Stanowisko**")
        )
        powod = sprawdz_fakt(f, zrodlo)
        if powod:
            niepewne.append({**f, "powod": POWODY[powod], "powod_klucz": powod})
        else:
            pewne.append({**f, "plik": plik_tematu(f["temat"], f["sekcja"])})
    return {"pewne": pewne, "niepewne": niepewne}


def wyciagnij(tekst_cv: str, brama, model: str, stan=None, wysilek: str = "") -> dict:
    """Jedno wywołanie modelu i bramka cytatu; zużycie do `stan` (kroki, bieg „baza”). BladModelu idzie dalej."""
    if not tekst_cv.strip():
        raise ValueError("pusty tekst CV")
    poczatek, start = st.teraz(), time.time()
    wpis = {
        "bieg": BIEG,
        "krok": ETAP,
        "poczatek": poczatek,
        "model": model,
        "wysilek": wysilek,
    }
    try:
        tekst, uzycie = brama.zapytaj(
            ETAP,
            polacz(prefiks(), PROMPT.read_text(encoding="utf-8")),
            f"<cv>\n{obca.opakuj(tekst_cv, 'tekst CV')}\n</cv>",
            model,
            LIMIT_S,
            prob=2,
        )
        wynik = rozdziel(wyciag_json(tekst), tekst_cv)
    except brama.BladModelu as e:
        if stan is not None:
            stan.zapisz_krok(
                0,
                0,
                {
                    **wpis,
                    "czas_s": time.time() - start,
                    "wynik": "blad",
                    "powod": str(e)[:200],
                    "uzycie": getattr(e, "uzycie", {}),
                },
            )
        raise
    except BladOdpowiedzi as e:
        if stan is not None:
            stan.zapisz_krok(
                0,
                0,
                {
                    **wpis,
                    "czas_s": time.time() - start,
                    "wynik": "blad",
                    "powod": str(e)[:200],
                    "uzycie": uzycie,
                },
            )
        raise
    if stan is not None:
        powod = f"pewne={len(wynik['pewne'])} niepewne={len(wynik['niepewne'])}"
        stan.zapisz_krok(
            0,
            0,
            {
                **wpis,
                "czas_s": time.time() - start,
                "wynik": "ok",
                "powod": powod,
                "uzycie": uzycie,
            },
        )
    return {**wynik, "uzycie": uzycie}


def zapisz_zrodlo(dane: str | Path, tekst_cv: str, data: str | None = None) -> Path:
    """Tekst źródłowy do `<dane>/zrodla/cv-<data>.txt` (kolejny tego dnia: `-2`, `-3`…), żeby cytaty dało się sprawdzić."""
    kat = Path(dane).expanduser() / "zrodla"
    kat.mkdir(parents=True, exist_ok=True)
    data = data or datetime.datetime.now().astimezone().date().isoformat()
    cel, n = kat / f"cv-{data}.txt", 2
    while cel.exists():
        cel, n = kat / f"cv-{data}-{n}.txt", n + 1
    cel.write_text(tekst_cv, encoding="utf-8")
    return cel


class _Ustawienia(dict):
    """Minimum, którego `Brama` potrzebuje od konfiguracji: `sciezki.repo`, `modele` i ścieżka stanu."""

    def __init__(self, *a, katalog=None, **kw):
        super().__init__(*a, **kw)
        self.katalog = katalog

    def __getitem__(self, klucz):
        if klucz == "sciezki.repo":
            return str(KORZEN)
        if klucz == "sciezki.stan_db" and "stan_db" in self:
            return self["stan_db"]
        return super().__getitem__(klucz)


def brama_z_pliku(
    sciezka_modeli: str | None, *, kon=None, stan_db: str | None = None
) -> tuple:
    """(Brama, model etapu, wysiłek) z modele.toml (jawna ścieżka albo CV_MATCH_MODELE)."""
    from automat import baza_model as bm  # noqa: PLC0415

    return bm.brama_z_pliku(sciezka_modeli, ETAP, kon=kon, stan_db=stan_db)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description="Wyciąg faktów z tekstu CV z bramką cytatu."
    )
    p.add_argument("tekst", help="plik z tekstem CV (UTF-8)")
    p.add_argument("--modele", help="modele.toml (domyślnie CV_MATCH_MODELE)")
    p.add_argument(
        "--stan", default=konfiguracja.STAN_DB_DOMYSLNY, help="stan.db na zapis zużycia"
    )
    p.add_argument(
        "--dane", help="katalog danych: zapisz tekst źródłowy do <dane>/zrodla/"
    )
    p.add_argument("--wynik", help="zapisz wynik jako JSON")
    a = p.parse_args(argv)
    tekst = Path(a.tekst).expanduser().read_text(encoding="utf-8")
    stan_arg = None if a.stan == konfiguracja.STAN_DB_DOMYSLNY else a.stan
    brama, model, wysilek = brama_z_pliku(a.modele, stan_db=stan_arg)
    stan = st.Stan(a.stan)
    try:
        wynik = wyciagnij(tekst, brama, model, stan, wysilek)
    except (brama.BladModelu, BladOdpowiedzi) as e:
        print(f"błąd: {e}", file=sys.stderr)
        return 1
    finally:
        stan.zamknij()
    if a.dane:
        wynik["zrodlo"] = str(zapisz_zrodlo(a.dane, tekst))
    if a.wynik:
        Path(a.wynik).write_text(
            json.dumps(wynik, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    for nazwa in ("pewne", "niepewne"):
        print(f"## {nazwa} ({len(wynik[nazwa])})")
        for f in wynik[nazwa]:
            print(
                f"- [{f['temat']}{' / ' + f['sekcja'] if f['sekcja'] else ''}] {f['znacznik'] + ' ' if f['znacznik'] else ''}{f['tresc']}  «{f['cytat']}»{'  — ' + f['powod'] if f.get('powod') else ''}"
            )
    print(f"model={model} usd={wynik['uzycie'].get('usd', 0):.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
