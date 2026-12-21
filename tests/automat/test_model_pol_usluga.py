"""Kontrakt instalacji i uruchamiania lokalnej usługi modelu."""

from pathlib import Path
import re

import pytest

VPS = Path(__file__).resolve().parents[2] / "vps"


def test_systemd_czeka_na_gotowosc_modelu():
    jednostka = (VPS / "cv-model-pol.service").read_text()
    assert "Type=notify\n" in jednostka
    assert "NotifyAccess=all\n" in jednostka
    assert "EnvironmentFile=/etc/cv-match/model-pol.env\n" in jednostka
    assert "OOMScoreAdjust=1000\n" in jednostka
    assert "WantedBy=multi-user.target\n" in jednostka


def test_start_ogranicza_siec_i_sygnaly_do_wlasnego_procesu():
    skrypt = (VPS / "model-pol-start.sh").read_text()
    assert "pkill" not in skrypt
    assert "killall" not in skrypt
    sygnaly = re.findall(r"^.*\bkill\s+.*$", skrypt, re.MULTILINE)
    assert [linia.strip() for linia in sygnaly] == [
        'kill -TERM -- "$pid_modelu" 2>/dev/null || true',
    ]
    assert "pid_modelu=$!" in skrypt
    assert "--host 127.0.0.1" in skrypt
    assert "/health" in skrypt
    assert "systemd-notify --ready" in skrypt


@pytest.mark.parametrize("plik", ["model-pol-start.sh", "model-pol-pobierz.sh"])
def test_skrypty_sa_wykonywalne_i_przenosne(plik):
    sciezka = VPS / plik
    assert sciezka.stat().st_mode & 0o111
    assert "/root/" not in sciezka.read_text()


def test_pobieranie_sprawdza_przypieta_sume_modelu():
    skrypt = (VPS / "model-pol-pobierz.sh").read_text()
    assert "NuExtract3-Q6_K.gguf" in skrypt
    assert "cdd65907b7702d10626a269c009c2b778186608b641f6af87e1bcecee00c5baf" in skrypt
    assert skrypt.index('if ! sprawdz "$tymczasowy"') < skrypt.index("mv -f --")


@pytest.mark.parametrize("plik", ["model-pol-start.sh", "model-pol-pobierz.sh"])
def test_skrypty_nie_uzywaja_opcji_gnu_ani_nowego_basha(plik):
    """macOS ma `mv` i `mktemp` z BSD, bash 3.2 i `shasum` zamiast `sha256sum`."""
    skrypt = (VPS / plik).read_text()
    assert not re.search(r"\bmv\s+-\w*T", skrypt)
    assert "sha256sum --check" not in skrypt
    assert "BASHPID" not in skrypt
    assert not re.search(r"\b(readarray|mapfile|declare -A)\b|\$\{\w+,,\}|\$\{\w+\^\^\}", skrypt)
    assert "/proc/" not in skrypt or "if [[ -e /proc/self/oom_score_adj ]]" in skrypt


@pytest.fixture(scope="module")
def pobranie_uszkodzonego_pliku(tmp_path_factory):
    """Jedno wywołanie CLI z atrapą transferu i prawdziwym sha256sum."""
    import os
    import subprocess

    katalog = tmp_path_factory.mktemp("pobranie-modelu")
    curl = katalog / "curl"
    curl.write_text(
        '#!/bin/bash\n'
        'while [[ "$1" != --output ]]; do shift; done\n'
        'printf "uszkodzone dane" > "$2"\n'
    )
    curl.chmod(0o755)
    cel = katalog / "model"
    wynik = subprocess.run(
        [VPS / "model-pol-pobierz.sh", cel],
        env=dict(os.environ, PATH=f"{katalog}:{os.environ['PATH']}"),
        capture_output=True,
        text=True,
        timeout=5,
    )
    return wynik, cel


def test_pobieranie_odrzuca_plik_o_blednej_sumie(pobranie_uszkodzonego_pliku):
    wynik, cel = pobranie_uszkodzonego_pliku
    assert wynik.returncode == 1
    assert "Błędna suma SHA-256" in wynik.stderr
    assert list(cel.iterdir()) == []


@pytest.fixture(scope="module")
def pobranie_narzedziami_maca(tmp_path_factory):
    """Jedno wywołanie CLI w otoczeniu jak na Macu: `mv` odrzuca opcję GNU -T, jest `shasum`, nie ma `sha256sum`."""
    import os
    import shutil
    import subprocess

    katalog = tmp_path_factory.mktemp("pobranie-mac")
    narzedzia = katalog / "bin"
    narzedzia.mkdir()
    for nazwa in ("bash", "env", "mkdir", "mktemp", "rm", "cut"):
        (narzedzia / nazwa).symlink_to(shutil.which(nazwa))
    suma = "cdd65907b7702d10626a269c009c2b778186608b641f6af87e1bcecee00c5baf"
    atrapy = {
        "curl": 'while [[ "$1" != --output ]]; do shift; done\nprintf "model" > "$2"\n',
        "shasum": f'[[ "$1" == -a && "$2" == 256 ]] || exit 64\nprintf "{suma}  %s\\n" "$4"\n',
        "mv": f'case "$1" in -*T*) echo "mv: illegal option -- T" >&2; exit 64;; esac\nexec {shutil.which("mv")} "$@"\n',
    }
    for nazwa, tresc in atrapy.items():
        (narzedzia / nazwa).write_text("#!/bin/bash\n" + tresc)
        (narzedzia / nazwa).chmod(0o755)
    cel = katalog / "model"
    wynik = subprocess.run(
        [VPS / "model-pol-pobierz.sh", cel],
        env=dict(os.environ, PATH=str(narzedzia)),
        capture_output=True,
        text=True,
        timeout=5,
    )
    return wynik, cel


def test_pobieranie_dziala_narzedziami_maca(pobranie_narzedziami_maca):
    wynik, cel = pobranie_narzedziami_maca
    assert wynik.returncode == 0, wynik.stderr
    assert "Pobrano i zweryfikowano NuExtract3-Q6_K.gguf" in wynik.stdout
    assert [p.name for p in cel.iterdir()] == ["NuExtract3-Q6_K.gguf"]
