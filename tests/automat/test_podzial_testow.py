"""Kontrola kompletności sześciu części testów uruchamianych w CI."""

from collections import Counter
from pathlib import Path
from runpy import run_path


REPO = Path(__file__).resolve().parents[2]


def test_kazdy_plik_trafia_do_jednej_czesci_takze_bez_pomiaru(tmp_path):
    podziel_testy = run_path(str(REPO / ".github/podziel-testy.py"))["podziel_testy"]
    pliki = {
        str(plik.relative_to(REPO))
        for plik in (REPO / "tests").rglob("test_*.py")
        if plik.is_file()
    }
    nowy = "tests/nowy/test_bez_pomiaru.py"
    pomiary = (REPO / ".github/czasy-testow.tsv").read_text(encoding="utf-8")
    assert nowy not in {wiersz.split("\t")[0] for wiersz in pomiary.splitlines()}
    for nazwa in pliki | {nowy}:
        plik = tmp_path / nazwa
        plik.parent.mkdir(parents=True, exist_ok=True)
        plik.touch()
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github/czasy-testow.tsv").write_text(pomiary, encoding="utf-8")

    czesci = podziel_testy(tmp_path)

    assert len(czesci) == 6
    assert Counter(plik for czesc in czesci for plik in czesc) == Counter(pliki | {nowy})
    assert czesci == podziel_testy(tmp_path)
