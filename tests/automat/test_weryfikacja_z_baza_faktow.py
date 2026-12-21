"""Filtr faktów dostaje dostęp do katalogu faktów i dokumentów oferty."""

from vps.model_narzedzia import uprawnienia


def test_filtr_faktow_nie_dostaje_pliku_podgladu(tmp_path):
    dane = tmp_path / "dane"
    teczka = tmp_path / "oferta"
    podglad = dane / "cv-bazowe.md"
    dane.mkdir()
    podglad.write_text("Treść podglądu", encoding="utf-8")
    uprawnienia_filtra = uprawnienia("filtr-cv-filtr-faktow", tmp_path, teczka, dane)
    assert str(dane / "baza-nowa") in str(uprawnienia_filtra)
    assert not any(z.endswith(f"{dane}/**)") for z in uprawnienia_filtra.dozwolone)
    assert str(podglad) not in str(uprawnienia_filtra)


def test_szukaj_fakt_czyta_tylko_pliki_tematow(tmp_path, monkeypatch):
    import runpy
    from pathlib import Path

    bin_skilla = Path(__file__).resolve().parents[2] / "skills/cv-zweryfikuj/bin"
    monkeypatch.syspath_prepend(str(bin_skilla))
    monkeypatch.setenv("CV_MATCH_DANE", str(tmp_path))
    rdzen = tmp_path / "baza-nowa" / "00-rdzen"
    rdzen.mkdir(parents=True)
    (rdzen / "doswiadczenie.md").write_text("# Fakty\n- Przeprowadziłem 170 warsztatów.\n", encoding="utf-8")
    (tmp_path / "cv-bazowe.md").write_text("- Przeprowadziłem 990 warsztatów.\n", encoding="utf-8")

    szukaj = runpy.run_path(str(bin_skilla / "szukaj-fakt.py"))["szukaj"]
    wynik = szukaj(tmp_path, "Przeprowadziłem 170 warsztatów.")
    assert [(t["zrodlo"], t["linia"]) for t in wynik["trafienia_liczby"]] == [("00-rdzen/doswiadczenie.md", 2)]
    assert not szukaj(tmp_path, "990")["trafienia_liczby"]
