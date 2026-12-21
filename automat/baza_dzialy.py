"""Stałe działy widoku Moje CV i przypisanie istniejących plików bazy."""

from pathlib import Path

from automat import baza_czytaj as bc
from automat import dane_formularzy as df

GRUPY = (
    ("Rdzeń profilu", (
        ("doswiadczenie", "Doświadczenie"),
        ("profil", "Podsumowanie i cel"),
        ("edukacja-certyfikaty", "Wykształcenie i certyfikaty"),
        ("jezyki", "Języki obce"),
    )),
    ("Umiejętności", (
        ("kompetencje-metody", "Kompetencje i metody"),
        ("narzedzia-technologie", "Narzędzia i technologie"),
        ("branze-produkty", "Branże i produkty"),
        ("publikacje-media", "Publikacje i wystąpienia"),
    )),
    ("Granice i zasady", (
        ("granice-zakresu", "Granice zakresu"),
        ("zakazy", "Zakazy (nie wpisuj)"),
        ("zasady-pisania", "Zasady stylu CV"),
    )),
)
NAZWY = dict(dzial for _, dzialy in GRUPY for dzial in dzialy)
KONTAKT = "dane-kontaktowe"
NARZEDZIA = {"automatyzacje-ai", "technologie-dev"}
BRANZE = {"branze", "produkty", "branze-produkty"}


def dzial(wpis: dict) -> str:
    slug = Path(wpis["plik"]).stem
    if slug == "swiadome-braki":
        return "zakazy" if wpis["znacznik"] == bc.ZAKAZ else "granice-zakresu"
    if slug in RODZAJE:
        return {bc.ZAKAZ: "zakazy", bc.GRANICA: "granice-zakresu"}.get(wpis["znacznik"], "kompetencje-metody")
    if slug == KONTAKT:
        if wpis["znacznik"]:
            return "zakazy" if wpis["znacznik"] == bc.ZAKAZ else "granice-zakresu"
        return KONTAKT if df.pole_kontaktu(wpis) else "profil"
    if slug in NAZWY:
        return slug
    if slug in NARZEDZIA:
        return "narzedzia-technologie"
    if slug in BRANZE:
        return "branze-produkty"
    if slug == "deklaracje-ogolne":
        if wpis["znacznik"]:
            return "zakazy" if wpis["znacznik"] == bc.ZAKAZ else "granice-zakresu"
        return "profil"
    return "kompetencje-metody"


def wpisy(pliki: list[dict]) -> list[dict]:
    return [x for p in pliki for x in p["wpisy"] if dzial(x) != KONTAKT]

def plik_nowego_dzialu(slug: str) -> str:
    """Ścieżka stałego działu, jeśli nie ma jeszcze własnego pliku."""
    if slug not in NAZWY:
        return ""
    if slug in dict(GRUPY[0][1]) or slug == "publikacje-media":
        katalog = bc.KATALOGI[0]
    elif slug == "zasady-pisania":
        katalog = bc.KATALOGI[2]
    else:
        katalog = bc.KATALOGI[1]
    return f"{katalog}/{slug}.md"


RODZAJE = {"granice-zakresu": bc.GRANICA, "zakazy": bc.ZAKAZ}
