"""Druk CV (`bin/zrob-pdf.py`): długie stanowisko dzieli się między punktami, a nagłówki i data nie zostają same na dole strony.

Podział na strony liczy tylko przeglądarka, więc każdy układ drukuje się raz na plik: w jednym dokumencie jest CV z długim
pierwszym stanowiskiem i seria sekcji zaczynających się coraz niżej na stronie (wszystkie położenia względem jej końca).
"""

import importlib.util
import os
import re
import shutil
import subprocess
import sys

import pytest

from pomoc import KORZEN

_spec = importlib.util.spec_from_file_location("zrob_pdf", KORZEN / "bin/zrob-pdf.py")
druk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(druk)

POLOZENIA = range(150, 262, 4)  # mm od góry strony do nagłówka sekcji
DATY = ("<time>Okres {n}</time>", "<p>Okres {n}</p>", "<p><time>Okres {n}</time></p>")


def _punkty(znak, ile):
    return "".join(f"<li>Punkt {znak}x{i}x początek {'zmyślony opis pracy ' * 12} koniec {znak}x{i}x</li>" for i in range(1, ile + 1))


def _dokument():
    cv = ("<h1>Anna Wzorcowa</h1><p>Profil.</p>" + "<p>Zdanie profilu zmyślonego.</p>" * 12
          + "<section><h2>Professional Experience</h2><article><h3>Pierwsze stanowisko</h3>\n<time>2020 – 2026</time>\n"
          + f"<ul>{_punkty('cv', 26)}</ul></article></section>")
    sekcje = [
        f'<div style="break-before: page"><div style="height: {n}mm"></div><h2>Sekcja {n}</h2><article><h3>Rola {n}</h3>\n'
        f"{DATY[i % len(DATY)].format(n=n)}\n<ul>{_punkty(n, 9)}</ul></article></div>"
        for i, n in enumerate(POLOZENIA)]
    return cv + "".join(sekcje)


@pytest.fixture(scope="module", params=sorted(druk.STYLE_UKLADU))
def strony(request, tmp_path_factory):
    if not shutil.which("pdftotext"):
        pytest.skip("Brak pdftotext")
    if not any(druk.pathlib.Path(p).exists() for p in druk.CHROME_KANDYDACI):
        pytest.skip("Brak Chrome/Chromium")
    kat = tmp_path_factory.mktemp("druk")
    (kat / "cv.html").write_text(_dokument(), encoding="utf-8")
    w = subprocess.run([sys.executable, str(KORZEN / "bin/zrob-pdf.py"), str(kat / "cv.html"), "--uklad", request.param],
                       capture_output=True, text=True)
    assert w.returncode == 0, w.stderr
    tekst = subprocess.run(["pdftotext", "-layout", str(kat / "cv.pdf"), "-"], capture_output=True, text=True, check=True).stdout
    return [" ".join(s.split()).lower() for s in tekst.split("\f")]


def _strona(strony, tekst):
    trafienia = [i for i, s in enumerate(strony) if re.search(re.escape(tekst.lower()) + r"(?!\w)", s)]
    assert len(trafienia) == 1, (tekst, trafienia)
    return trafienia[0]


def test_dlugie_pierwsze_stanowisko_zaczyna_sie_pod_naglowkiem_i_dzieli_sie(strony):
    assert _strona(strony, "Professional Experience") == _strona(strony, "Pierwsze stanowisko") \
        == _strona(strony, "2020 – 2026") == _strona(strony, "Punkt cvx1x") == 0
    assert _strona(strony, "Punkt cvx26x") > 0


def test_naglowki_i_data_sa_zawsze_na_stronie_pierwszego_punktu(strony):
    zle = [n for n in POLOZENIA
           if len({_strona(strony, t) for t in (f"Sekcja {n}", f"Rola {n}", f"Okres {n}", f"Punkt {n}x1x")}) > 1]
    assert zle == []


def test_punkt_nie_dzieli_sie_miedzy_strony(strony):
    punkty = [f"cvx{i}x" for i in range(1, 27)] + [f"{n}x{i}x" for n in POLOZENIA for i in range(1, 10)]
    assert [p for p in punkty if _strona(strony, f"Punkt {p}") != _strona(strony, f"koniec {p}")] == []
