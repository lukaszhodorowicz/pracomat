"""Reguła krótkiego TMPDIR dla Chrome/Chromium (limit gniazda SingletonSocket na POSIX).

Każde uruchomienie Chrome/Chromium w kodzie (`bin/zrob-pdf.py`, `automat/chrome_start.py`)
i w testach musi dostawać krótki `TMPDIR` (≤ 55 B), żeby `<TMPDIR>/com.google.Chrome.XXXXXX/SingletonSocket`
nie przekroczył limitu `sun_path` (108 B na Linuksie, 104 B na macOS), a katalog tymczasowy był sprzątany.
"""

from __future__ import annotations

import ast
import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

import pytest

import pomoc
from automat import chrome_start as cs

_spec = importlib.util.spec_from_file_location("zrob_pdf_regula", pomoc.KORZEN / "bin/zrob-pdf.py")
zrob_pdf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(zrob_pdf)

DLUGI_TMP = "/dev/shm/testy-cv-match.ABCDEF/powtorka/pt-12345678/pytest-of-root/pytest-0/druk2"
KROTKI_TMP = "/tmp/pt-1234"

PLIKI_PLAYWRIGHT = [
    "tests/automat/test_agent_oferty.py",
    "tests/automat/test_asystent_nowy_wyglad.py",
    "tests/automat/test_asystent_poprawki.py",
    "tests/automat/test_asystent_runda2.py",
    "tests/automat/test_dzis_ekran.py",
    "tests/automat/test_dzis_zaleglosci_i_pierscien.py",
    "tests/automat/test_kreator_wyglad.py",
    "tests/automat/test_makieta_wymogow.py",
    "tests/automat/test_oferta_wybor_linku.py",
    "tests/automat/test_oferta_wymogi_uzup.py",
    "tests/automat/test_oferta_wymogi_uzup_zywe.py",
    "tests/automat/test_oferty_ekran.py",
    "tests/automat/test_oferty_nowy_wyglad.py",
    "tests/automat/test_panel_biezacy_krok.py",
    "tests/automat/test_panel_codex_logowanie.py",
    "tests/automat/test_panel_naglowek.py",
    "tests/automat/test_panel_telefon.py",
    "tests/automat/test_postep_na_zywo.py",
    "tests/automat/test_rama_nowy_wyglad.py",
    "tests/automat/test_strona_baza_fakty.py",
    "tests/automat/test_ustawienia_nowy_wyglad.py",
    "tests/automat/test_wyslane_nowy_wyglad.py",
    "tests/automat/test_wyslane_poczta.py",
    "tests/automat/test_zbiorcze_nowy_wyglad.py",
]

PLIKI_CHROME_BEZPOSREDNIO = [
    "bin/zrob-pdf.py",
    "automat/chrome_start.py",
    "tests/automat/test_cien_chrome.py",
    "tests/automat/test_pracuj_konto.py",
    "tests/automat/test_cv_podzial_stron.py",
]


@pytest.mark.parametrize(
    "przypadek",
    [
        "zrob_pdf_baza_dlugi",
        "zrob_pdf_baza_krotki",
        "zrob_pdf_main_dlugi",
        "chrome_start_baza_dlugi",
        "chrome_start_baza_krotki",
        "chrome_start_env_dlugi",
        "chrome_start_env_krotki",
        "chrome_start_uruchom_dlugi",
        "pomoc_katalog_dlugi",
        "pomoc_katalog_krotki",
        "test_cien_chrome_bez_okna_dlugi",
    ],
)
def test_krotki_tmpdir_dla_kazdego_uruchamiacza_chrome(przypadek: str, tmp_path: Path, monkeypatch):
    """Każdy mechanizm startu Chrome skraca za długi TMPDIR do limitu gniazda POSIX i sprząta po sobie."""
    if os.name != "posix":
        pytest.skip("Limit sun_path dotyczy POSIX")

    if przypadek == "zrob_pdf_baza_dlugi":
        assert zrob_pdf.baza_tmp_chrome(DLUGI_TMP) == "/tmp"
    elif przypadek == "zrob_pdf_baza_krotki":
        assert zrob_pdf.baza_tmp_chrome(KROTKI_TMP) == KROTKI_TMP
    elif przypadek == "chrome_start_baza_dlugi":
        assert cs.baza_tmp_chrome(DLUGI_TMP) == "/tmp"
    elif przypadek == "chrome_start_baza_krotki":
        assert cs.baza_tmp_chrome(KROTKI_TMP) == KROTKI_TMP
    elif przypadek == "chrome_start_env_dlugi":
        env = cs.bezpieczne_env_chrome({"TMPDIR": DLUGI_TMP, "TMP": DLUGI_TMP, "TEMP": DLUGI_TMP, "PATH": "/usr/bin"})
        assert env["TMPDIR"] == env["TMP"] == env["TEMP"] == "/tmp"
        assert env["PATH"] == "/usr/bin"
    elif przypadek == "chrome_start_env_krotki":
        env = cs.bezpieczne_env_chrome({"TMPDIR": KROTKI_TMP, "PATH": "/usr/bin"})
        assert env == {"TMPDIR": KROTKI_TMP, "PATH": "/usr/bin"}
    elif przypadek == "zrob_pdf_main_dlugi":
        dlugi = tmp_path / ("d" * 60)
        dlugi.mkdir(parents=True)
        html = dlugi / "cv.html"
        pdf = dlugi / "cv.pdf"
        html.write_text("<h1>Anna Wzorcowa</h1>", encoding="utf-8")
        monkeypatch.setenv("TMPDIR", str(dlugi))
        monkeypatch.setattr(tempfile, "tempdir", None)
        uchwycone: dict = {}

        def atrapa_run(cmd, **kw):
            uchwycone["cmd"] = cmd
            uchwycone["env"] = kw["env"]
            uchwycone["tmp_istnial"] = Path(kw["env"]["TMPDIR"]).is_dir()
            pdf.write_bytes(b"%PDF-1.4\n" + b"0" * 1200)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(zrob_pdf, "znajdz_chrome", lambda: "/usr/bin/google-chrome-stable")
        monkeypatch.setattr(zrob_pdf.subprocess, "run", atrapa_run)
        monkeypatch.setattr(sys, "argv", ["zrob-pdf.py", str(html), "-o", str(pdf)])
        zrob_pdf.main()

        chrome_tmp = uchwycone["env"]["TMPDIR"]
        assert uchwycone["tmp_istnial"]
        assert len(chrome_tmp.encode("utf-8")) <= zrob_pdf.LIMIT_TMPDIR_CHROME
        assert uchwycone["env"]["TMP"] == uchwycone["env"]["TEMP"] == chrome_tmp
        assert any(a == f"--user-data-dir={chrome_tmp}/p" for a in uchwycone["cmd"])
        assert not Path(chrome_tmp).exists()
    elif przypadek == "chrome_start_uruchom_dlugi":
        profil = tmp_path / "profil"
        uchwycone = {}

        def start(polecenie, env=None, stdout=None, stderr=None):
            uchwycone["env"] = env
            return mock.Mock()

        cs.uruchom_proces(
            {"program": "/opt/chrome/chrome", "profil": str(profil)},
            start=start,
            srodowisko={"PATH": "/usr/bin", "TMPDIR": DLUGI_TMP},
            pamiec=None,
        )
        assert len(uchwycone["env"]["TMPDIR"].encode("utf-8")) <= cs.LIMIT_TMPDIR_CHROME
    elif przypadek == "pomoc_katalog_dlugi":
        dlugi = tmp_path / ("x" * 60)
        dlugi.mkdir(parents=True)
        monkeypatch.setenv("TMPDIR", str(dlugi))
        monkeypatch.setattr(tempfile, "tempdir", None)
        with pomoc.katalog_tmp_chrome() as kat_tmp:
            assert Path(kat_tmp).is_dir()
            assert len(kat_tmp.encode("utf-8")) <= cs.LIMIT_TMPDIR_CHROME
            env = pomoc.env_chrome(kat_tmp)
            assert env["TMPDIR"] == env["TMP"] == env["TEMP"] == kat_tmp
        assert not Path(kat_tmp).exists()
    elif przypadek == "pomoc_katalog_krotki":
        monkeypatch.setenv("TMPDIR", "/tmp")
        monkeypatch.setattr(tempfile, "tempdir", None)
        with pomoc.katalog_tmp_chrome("ch-") as kat_tmp:
            assert Path(kat_tmp).parent == Path("/tmp")
            assert len(kat_tmp.encode("utf-8")) <= cs.LIMIT_TMPDIR_CHROME
        assert not Path(kat_tmp).exists()
    elif przypadek == "test_cien_chrome_bez_okna_dlugi":
        import test_cien_chrome as tcc

        profil = tmp_path / ("p" * 60)
        profil.mkdir(parents=True)
        uchwycone = {}

        def atrapa_popen(cmd, **kw):
            uchwycone["env"] = kw["env"]
            return mock.Mock()

        monkeypatch.setattr(tcc.subprocess, "Popen", atrapa_popen)
        tcc.bez_okna(["/usr/bin/google-chrome", f"--user-data-dir={profil}", "about:blank"], env={"PATH": "/usr/bin"})
        assert len(uchwycone["env"]["TMPDIR"].encode("utf-8")) <= cs.LIMIT_TMPDIR_CHROME


def _wywolania_chromium_launch(drzewo: ast.AST) -> list[ast.Call]:
    return [
        w for w in ast.walk(drzewo)
        if isinstance(w, ast.Call)
        and isinstance(w.func, ast.Attribute)
        and w.func.attr == "launch"
        and isinstance(w.func.value, ast.Attribute)
        and w.func.value.attr == "chromium"
    ]


@pytest.mark.parametrize("sciezka", PLIKI_PLAYWRIGHT + PLIKI_CHROME_BEZPOSREDNIO)
def test_wszystkie_miejsca_startu_chrome_chronia_dlugosc_tmpdir(sciezka: str):
    """Każdy plik uruchamiający Chrome/Chromium używa krótkiego TMPDIR (bez gołego launch i bez tmp_path w TMPDIR)."""
    zrodlo = (pomoc.KORZEN / sciezka).read_text(encoding="utf-8")
    drzewo = ast.parse(zrodlo, sciezka)

    if sciezka in PLIKI_PLAYWRIGHT:
        wywolania = _wywolania_chromium_launch(drzewo)
        assert wywolania, f"{sciezka} nie zawiera wywołania chromium.launch"
        for w in wywolania:
            klucze = {kw.arg: ast.unparse(kw.value) for kw in w.keywords if kw.arg}
            assert "env" in klucze, f"{sciezka}:{w.lineno} wywołuje chromium.launch bez krótkiego env"
            assert "self.kat" not in klucze["env"] and "self.dom" not in klucze["env"] and "self.tmp" not in klucze["env"]
        assert "katalog_tmp_chrome" in zrodlo, f"{sciezka} musi tworzyć krótki katalog tymczasowy przez katalog_tmp_chrome"
    elif sciezka == "tests/automat/test_cv_podzial_stron.py":
        assert "TMPDIR" not in zrodlo, "test_cv_podzial_stron.py nie nadpisuje TMPDIR długą ścieżką z tmp_path_factory"
    elif sciezka in ("bin/zrob-pdf.py", "automat/chrome_start.py", "tests/automat/test_cien_chrome.py", "tests/automat/test_pracuj_konto.py"):
        assert "baza_tmp_chrome" in zrodlo, f"{sciezka} musi ograniczać bazę TMPDIR przez baza_tmp_chrome"


def test_lista_miejsc_playwright_obejmuje_wszystkie_testy_w_repozytorium():
    """Nowy test z chromium.launch musi zostać objęty tą samą regułą krótkiego TMPDIR."""
    znalezione = []
    for p in sorted((pomoc.KORZEN / "tests" / "automat").glob("test_*.py")):
        tekst = p.read_text(encoding="utf-8")
        if "chromium" in tekst and _wywolania_chromium_launch(ast.parse(tekst, str(p))):
            znalezione.append(str(p.relative_to(pomoc.KORZEN)))
    assert znalezione == sorted(PLIKI_PLAYWRIGHT)
