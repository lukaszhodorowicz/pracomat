"""Odsiew uruchamia się także z wycofanymi wpisami konta."""

import pytest

from odsiew import ustawienia


@pytest.mark.parametrize("sekcja, wpis", [
    ("sciezki", 'cv = "nieistniejacy.md"'),
    ("sciezki", 'prompt_triaz = "nieistniejacy.md"'),
    ("progi", "proby_triazu = 0"),
    ("progi", "prog_cytatu = 2"),
    ("progi_portali.pracuj", "prog_cytatu = 2"),
    ("wzorce", 'formulki_cytatu = ["brak cytatu"]'),
    ("wzorce_portali.pracuj", 'formulki_cytatu = ["brak cytatu"]'),
])
def test_wczytanie_wycofanego_wpisu(tmp_path, monkeypatch, sekcja, wpis):
    rdzen = tmp_path / "baza-nowa" / "00-rdzen"
    rdzen.mkdir(parents=True)
    (rdzen / "profil.md").write_text("Prowadzę analizy.", encoding="utf-8")
    config = tmp_path / "odsiew.toml"
    sciezki = f'dane = "{tmp_path}"\nkatalog = "{tmp_path / "stan"}"\n'
    naglowek = f"[sciezki]\n{sciezki}" if sekcja != "sciezki" else ""
    wartosci = sciezki if sekcja == "sciezki" else ""
    config.write_text(
        f'narzedzia_bez_odrzutu = ["SQL"]\n{naglowek}[{sekcja}]\n{wartosci}{wpis}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(ustawienia.brama_modelu, "skonfiguruj_z_plikow", lambda *a, **k: None)

    ustawienia.wczytaj(str(config))

    assert ustawienia.KATALOG == tmp_path / "stan"
    assert "Prowadzę analizy." in ustawienia.TEKST_BAZY_FAKTOW
