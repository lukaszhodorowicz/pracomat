"""Testy `bin/instaluj.sh` i polecenia `bin/cv-match` na atrapach: cztery platformy, zła suma, aktualizacja, odinstalowanie.

Tematem jest instalacja, więc skrypt biegnie jako prawdziwy proces bash, ale raz na scenariusz (fixture o zasięgu modułu),
a testy czytają zapisany wynik. Sieć, uv, Python, launchctl i systemctl to atrapy w PATH: zapisują wywołania do dziennika.
Paczkę wydania buduje prawdziwy `bin/zbuduj-wydanie.py` z kilku plików repozytorium.
"""

import importlib.util
import os
import pty
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from pomoc import KORZEN

_spec = importlib.util.spec_from_file_location("zbuduj_wydanie", KORZEN / "bin" / "zbuduj-wydanie.py")
zw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(zw)

PLIKI_PACZKI = ["automat/instaluj.py", "bin/instaluj.sh", "bin/cv-match", "requirements.txt", "config/przyklad/automat.toml", "config/przyklad/modele.toml"]
ADRES = "http://127.0.0.1:8898/zmyslony-token/start"
PLATFORMY = {
    "mac-arm64": ("Darwin", "arm64"),
    "mac-x64": ("Darwin", "x86_64"),
    "linux-x64": ("Linux", "x86_64"),
    "linux-arm64": ("Linux", "aarch64"),
}
ATRAPY = {
    "uname": '#!/bin/bash\ncase "$1" in -s) echo "$ATRAPA_SYSTEM" ;; -m) echo "$ATRAPA_PROCESOR" ;; *) echo "$ATRAPA_SYSTEM" ;; esac\n',
    # „Sieć”: pliki wydania z katalogu ATRAPA_WYDANIE, instalator uv jako skrypt zakładający atrapę uv, panel odpowiada 200.
    "curl": r"""#!/bin/bash
echo "curl $*" >>"$ATRAPA_DZIENNIK"
cel=""; adres=""
while [ $# -gt 0 ]; do
  case "$1" in -o) shift; cel="$1" ;; --retry | --max-time) shift ;; -*) ;; *) adres="$1" ;; esac
  shift
done
case "$adres" in
  http://127.0.0.1*) exit "${ATRAPA_PANEL:-0}" ;;
  */uv-installer.sh) printf '#!/bin/sh\necho "instalator-uv UV_UNMANAGED_INSTALL=$UV_UNMANAGED_INSTALL" >>"$ATRAPA_DZIENNIK"\nmkdir -p "$UV_UNMANAGED_INSTALL"\ncp "$ATRAPA_KATALOG/uv" "$UV_UNMANAGED_INSTALL/uv"\n' >"$cel" ;;
  *) cp "$ATRAPA_WYDANIE/$(basename "$adres")" "$cel" ;;
esac
""",
    "uv": r"""#!/bin/bash
echo "uv $* [python=$UV_PYTHON_INSTALL_DIR preferencja=$UV_PYTHON_PREFERENCE]" >>"$ATRAPA_DZIENNIK"
if [ "$1" = venv ]; then
  for cel in "$@"; do :; done
  mkdir -p "$cel/bin"; cp "$ATRAPA_KATALOG/python" "$cel/bin/python"
fi
""",
    "python": r"""#!/bin/bash
if [ "$1" = -c ]; then exit 0; fi
echo "python $* [pip_bez_pytan=${PIP_NO_INPUT:-} keyring=${PYTHON_KEYRING_BACKEND:-}]" >>"$ATRAPA_DZIENNIK"
if [ "$2" = automat.instaluj ]; then
  config="$4"
  mkdir -p "$config"
  [ -f "$config/automat.toml" ] || echo "# ustawienia z pierwszej instalacji" >"$config/automat.toml"
  echo "Adres kreatora (po uruchomieniu strony): $ATRAPA_ADRES"
fi
""",
    "launchctl": '#!/bin/bash\necho "launchctl $*" >>"$ATRAPA_DZIENNIK"\nexit "${ATRAPA_USLUGA:-0}"\n',
    "systemctl": '#!/bin/bash\necho "systemctl $*" >>"$ATRAPA_DZIENNIK"\nexit "${ATRAPA_USLUGA:-0}"\n',
    "loginctl": '#!/bin/bash\necho "loginctl $*" >>"$ATRAPA_DZIENNIK"\n',
    "pkill": '#!/bin/bash\necho "pkill $*" >>"$ATRAPA_DZIENNIK"\n',
    "open": '#!/bin/bash\necho "open $*" >>"$ATRAPA_DZIENNIK"\n',
    "xdg-open": '#!/bin/bash\necho "xdg-open $*" >>"$ATRAPA_DZIENNIK"\n',
    "sleep": "#!/bin/bash\nexit 0\n",
}


@pytest.fixture(scope="module")
def stanowisko(tmp_path_factory):
    """Atrapy poleceń i dwa wydania testowe (1.0 i 2.0) zbudowane prawdziwym skryptem wydania."""
    baza = tmp_path_factory.mktemp("instaluj-sh")
    atrapy = baza / "atrapy"
    atrapy.mkdir()
    for nazwa, tresc in ATRAPY.items():
        (atrapy / nazwa).write_text(tresc, encoding="utf-8")
        (atrapy / nazwa).chmod(0o755)
    for wersja in ("1.0", "2.0"):
        zw.zbuduj(baza / f"wydanie-{wersja}", wersja, sciezki=PLIKI_PACZKI)
    return SimpleNamespace(baza=baza, atrapy=atrapy, wydanie=baza / "wydanie-1.0", wydanie2=baza / "wydanie-2.0")


def uruchom(st, nazwa, platforma, polecenie=None, wydanie=None, stdin=subprocess.DEVNULL, **zmienne):
    """Jeden bieg skryptu w osobnym katalogu domowym; zwraca wynik procesu, dziennik atrap i ścieżki instalacji."""
    system, procesor = PLATFORMY.get(platforma, platforma)
    dom = st.baza / nazwa / "dom"
    dom.mkdir(parents=True, exist_ok=True)
    (st.baza / nazwa / "system").mkdir(exist_ok=True)
    (st.baza / nazwa / "tmp").mkdir(exist_ok=True)
    dziennik = st.baza / nazwa / "dziennik.txt"
    otoczenie = {
        "PATH": f"{st.atrapy}:/usr/bin:/bin", "HOME": str(dom), "TMPDIR": str(st.baza / nazwa / "tmp"), "LANG": "C.UTF-8",
        "ATRAPA_SYSTEM": system, "ATRAPA_PROCESOR": procesor, "ATRAPA_DZIENNIK": str(dziennik), "ATRAPA_KATALOG": str(st.atrapy),
        "ATRAPA_WYDANIE": str(wydanie or st.wydanie), "ATRAPA_ADRES": ADRES, "CV_MATCH_KORZEN_SYSTEMU": str(st.baza / nazwa / "system"),
        **{k: str(v) for k, v in zmienne.items()},
    }
    start = dziennik.stat().st_size if dziennik.exists() else 0
    proces = subprocess.run(polecenie or ["bash", str(KORZEN / "bin" / "instaluj.sh")], env=otoczenie, stdin=stdin, capture_output=True, text=True, timeout=60, cwd=st.baza)
    kat = dom / "Library" / "Application Support" / "cv-match" if system == "Darwin" else dom / ".local" / "share" / "cv-match"
    usluga = dom / "Library" / "LaunchAgents" / "pl.cv-match.panel.plist" if system == "Darwin" else dom / ".config" / "systemd" / "user" / "cv-match-panel.service"
    wpisy = dziennik.read_text(encoding="utf-8")[start:].splitlines() if dziennik.exists() else []
    return SimpleNamespace(kod=proces.returncode, wyjscie=proces.stdout, bledy=proces.stderr, dziennik=wpisy, dom=dom, kat=kat, usluga=usluga,
                           system=system, polecenie=dom / ".local" / "bin" / "cv-match", tmp=st.baza / nazwa / "tmp")


@pytest.fixture(scope="module")
def instalacje(stanowisko):
    """Pierwsza instalacja na każdej z czterech platform (cztery biegi skryptu na cały plik testów)."""
    return {p: uruchom(stanowisko, p, p) for p in PLATFORMY}


@pytest.mark.parametrize("platforma", sorted(PLATFORMY))
def test_instalacja_konczy_sie_programem_srodowiskiem_i_adresem_kreatora(instalacje, platforma):
    w = instalacje[platforma]
    assert w.kod == 0, w.bledy
    assert (w.kat / "program" / "automat" / "instaluj.py").is_file()
    assert (w.kat / "program" / "WERSJA").read_text() == "1.0\n"
    assert os.readlink(w.kat / "program" / "config") == "../config"
    assert (w.kat / "config" / "przyklad" / "automat.toml").is_file()
    assert (w.kat / "venv" / "bin" / "python").is_file()
    assert f"Gotowe. Kreator cv-match: {ADRES}" in w.wyjscie
    assert os.readlink(w.polecenie) == str(w.kat / "program" / "bin" / "cv-match")
    assert list(w.tmp.iterdir()) == [], "katalog tymczasowy posprzątany"


@pytest.mark.parametrize("platforma", sorted(PLATFORMY))
def test_instalacja_pobiera_wydanie_z_publicznego_repozytorium_i_wlasnego_pythona_przez_uv(instalacje, platforma):
    w = instalacje[platforma]
    baza = f"https://github.com/{zw.REPO_WYDAN}/releases/latest/download"
    pobrane = [d.split()[-1] for d in w.dziennik if d.startswith("curl ") and " -o " in d and "127.0.0.1" not in d]
    assert pobrane == [f"{baza}/cv-match.tar.gz.sha256", f"{baza}/cv-match.tar.gz", "https://github.com/astral-sh/uv/releases/latest/download/uv-installer.sh"]
    assert f"instalator-uv UV_UNMANAGED_INSTALL={w.kat}/uv" in w.dziennik
    uv = [d for d in w.dziennik if d.startswith("uv ")]
    assert uv[0] == f"uv python install --no-bin 3.12 [python={w.kat}/python preferencja=only-managed]"
    assert uv[1].startswith(f"uv venv --seed --python 3.12 {w.kat}/venv ")
    pip = [d for d in w.dziennik if d.startswith("python -m pip ")]
    assert len(pip) == 1
    assert "install --no-input --keyring-provider disabled" in pip[0]
    assert f"-r {w.kat}/program/requirements.txt" in pip[0]
    assert "pip_bez_pytan=1 keyring=keyring.backends.null.Keyring" in pip[0]


@pytest.mark.parametrize("platforma", sorted(PLATFORMY))
def test_instalacja_uruchamia_instalator_z_modelem_lokalnym_po_rejestracji_uslugi(instalacje, platforma):
    w = instalacje[platforma]
    kroki = [d for d in w.dziennik if d.startswith(("python -m automat", "launchctl bootstrap", "systemctl --user restart"))]
    assert kroki[0].startswith(f"python -m automat.instaluj --katalog-config {w.kat}/config --bez-serwera [")
    assert kroki[1].startswith("launchctl bootstrap" if w.system == "Darwin" else "systemctl --user restart cv-match-panel.service")
    # drugi bieg instalatora (bez --bez-modelu) zaczyna instalację modelu lokalnego i uruchamia panel, gdyby usługa nie wstała
    assert kroki[2].startswith(f"python -m automat.instaluj --katalog-config {w.kat}/config --bez-przegladarki [")
    assert any(d.startswith(f"curl -fsS -o /dev/null --max-time 2 {ADRES}") for d in w.dziennik), "czeka na odpowiedź panelu"


@pytest.mark.parametrize("platforma", sorted(PLATFORMY))
def test_panel_jest_usluga_uzytkownika_wlasciwa_dla_systemu(instalacje, platforma):
    w = instalacje[platforma]
    tresc = w.usluga.read_text(encoding="utf-8")
    assert "automat.uruchom" in tresc and "serwuj" in tresc
    assert str(w.kat / "venv" / "bin" / "python") in tresc and str(w.kat / "config" / "automat.toml") in tresc
    assert "Nie udało się zarejestrować" not in w.bledy
    uid = os.getuid()
    if w.system == "Darwin":
        import plistlib

        plist = plistlib.loads(w.usluga.read_bytes())
        assert plist["Label"] == "pl.cv-match.panel" and plist["RunAtLoad"] is True and plist["KeepAlive"] is True
        assert plist["ProgramArguments"] == [str(w.kat / "venv/bin/python"), "-m", "automat.uruchom", "serwuj", "--config", str(w.kat / "config/automat.toml")]
        assert plist["WorkingDirectory"] == str(w.kat / "program")
        assert f"launchctl bootstrap gui/{uid} {w.usluga}" in w.dziennik
        assert f"open {ADRES}" in w.dziennik
        assert not any(d.startswith("systemctl") for d in w.dziennik)
    else:
        assert "WantedBy=default.target" in tresc and "Restart=on-failure" in tresc
        for polecenie in ("daemon-reload", "enable cv-match-panel.service", "restart cv-match-panel.service"):
            assert f"systemctl --user {polecenie}" in w.dziennik
        assert any(d.startswith("loginctl enable-linger") for d in w.dziennik)
        assert not any(d.startswith(("launchctl", "open ")) for d in w.dziennik)


@pytest.mark.parametrize("platforma", sorted(PLATFORMY))
def test_brak_chrome_daje_wskazowke_dla_systemu(instalacje, platforma):
    w = instalacje[platforma]
    assert "Bez niego działa wszystko oprócz zamiany CV na PDF" in w.bledy
    assert "https://www.google.com/chrome/" in w.bledy
    assert ("przeciągnij go do Programów" in w.bledy) == (w.system == "Darwin")


@pytest.fixture(scope="module")
def odmowy(stanowisko):
    """Biegi, które mają się nie udać albo ostrzec: zła suma, obcy system i procesor, brak usług, Chrome na miejscu."""
    st = stanowisko
    zla = st.baza / "wydanie-zla-suma"
    shutil.copytree(st.wydanie, zla)
    (zla / "cv-match.tar.gz.sha256").write_text("0" * 64 + "  cv-match.tar.gz\n")
    chrome = st.baza / "chrome" / "system" / "usr" / "bin"
    chrome.mkdir(parents=True)
    (chrome / "chromium").write_text("#!/bin/sh\n")
    (chrome / "chromium").chmod(0o755)
    return {
        "zla-suma": uruchom(st, "zla-suma", "linux-x64", wydanie=zla),
        "obcy-system": uruchom(st, "obcy-system", ("FreeBSD", "x86_64")),
        "obcy-procesor": uruchom(st, "obcy-procesor", ("Linux", "riscv64")),
        "bez-uslug": uruchom(st, "bez-uslug", "linux-x64", ATRAPA_USLUGA=1, ATRAPA_PANEL=7),
        "chrome": uruchom(st, "chrome", "linux-arm64", polecenie=["bash", str(KORZEN / "bin" / "instaluj.sh"), "--bez-modelu", "--bez-przegladarki", "--port", "8899"],
                          CV_MATCH_WYDANIE=st.wydanie, DISPLAY=":0"),
    }


def test_zla_suma_przerywa_instalacje_zanim_cokolwiek_powstanie(odmowy):
    w = odmowy["zla-suma"]
    assert w.kod == 1
    assert "Suma SHA-256 pobranego wydania nie zgadza się" in w.bledy
    assert not (w.kat / "program").exists() and not (w.kat / "venv").exists() and not w.usluga.exists()
    assert not any(d.startswith(("uv ", "python ", "systemctl", "instalator-uv")) for d in w.dziennik)
    assert list(w.tmp.iterdir()) == []


@pytest.mark.parametrize("przypadek, zdanie", [("obcy-system", "ten system to FreeBSD"), ("obcy-procesor", "ten komputer zgłasza riscv64")])
def test_nieobslugiwany_system_i_procesor_przerywaja_instalacje(odmowy, przypadek, zdanie):
    w = odmowy[przypadek]
    assert w.kod == 1 and zdanie in w.bledy
    assert w.dziennik == [] and not w.kat.exists()


def test_bez_uslug_uzytkownika_panel_startuje_bez_uslugi_i_skrypt_mowi_co_dalej(odmowy):
    w = odmowy["bez-uslug"]
    assert w.kod == 0, w.bledy
    assert "Nie udało się zarejestrować usługi użytkownika" in w.bledy and "cv-match uruchom" in w.bledy
    assert not w.usluga.exists()
    assert any(d.startswith("python -m automat.instaluj") and "--bez-przegladarki" in d for d in w.dziennik)


def test_opcje_i_wydanie_z_katalogu_lokalnego(odmowy, stanowisko):
    w = odmowy["chrome"]
    assert w.kod == 0, w.bledy
    assert "Chrome do zamiany CV na PDF: /usr/bin/chromium" in w.wyjscie and "Nie znalazłem Chrome" not in w.bledy
    assert any(d.endswith(f"file://{stanowisko.wydanie}/cv-match.tar.gz") for d in w.dziennik)
    assert any("--bez-serwera --port 8899" in d for d in w.dziennik)
    assert any("--bez-przegladarki --bez-modelu" in d for d in w.dziennik)
    assert not any(d.startswith("xdg-open") for d in w.dziennik)


@pytest.fixture(scope="module")
def aktualizacja(stanowisko, instalacje):
    """Po pierwszej instalacji na Linuksie x64: własne ustawienia i dane, potem `cv-match zaktualizuj` z wydaniem 2.0."""
    w = instalacje["linux-x64"]
    (w.kat / "config" / "automat.toml").write_text("# moje ustawienia\n")
    (w.kat / "dane" / "moje").mkdir(parents=True)
    (w.kat / "dane" / "moje" / "cv-bazowe.md").write_text("moje CV\n")
    return uruchom(stanowisko, "linux-x64", "linux-x64", polecenie=[str(w.polecenie), "zaktualizuj"], wydanie=stanowisko.wydanie2, DISPLAY=":0")


def test_aktualizacja_podmienia_program_a_ustawienia_i_dane_zostaja(aktualizacja):
    w = aktualizacja
    assert w.kod == 0, w.bledy
    assert (w.kat / "program" / "WERSJA").read_text() == "2.0\n"
    assert (w.kat / "config" / "automat.toml").read_text() == "# moje ustawienia\n"
    assert (w.kat / "dane" / "moje" / "cv-bazowe.md").read_text() == "moje CV\n"
    assert "Aktualizacja zakończona. Ustawienia i dane zostały bez zmian." in w.wyjscie
    assert any(d.startswith("curl ") and d.endswith("/releases/latest/download/instaluj.sh") for d in w.dziennik)
    assert "systemctl --user stop cv-match-panel.service" in w.dziennik and "systemctl --user restart cv-match-panel.service" in w.dziennik
    assert not any(d.startswith(("xdg-open", "instalator-uv", "uv venv")) for d in w.dziennik), "bez przeglądarki, uv i środowisko już są"
    assert not (w.kat / "program.stary").exists() and list(w.tmp.iterdir()) == []


@pytest.fixture(scope="module")
def odinstalowania(stanowisko, instalacje, aktualizacja):
    """Trzy odinstalowania: z opcją zostawienia danych, z odpowiedzią „t” na pytanie w terminalu i bez terminala."""
    st, wyniki = stanowisko, {}
    for nazwa in instalacje:
        w = instalacje[nazwa]
        (w.kat / "model").mkdir()
        (w.dom / ".local" / "state" / "cv-automat").mkdir(parents=True)
        (w.dom / ".local" / "state" / "cv-automat" / "stan.db").write_text("x")
        (w.kat / "wyniki").mkdir()
    wyniki["zostaw"] = uruchom(st, "linux-x64", "linux-x64", polecenie=[str(instalacje["linux-x64"].polecenie), "odinstaluj", "--zostaw-dane"])
    wyniki["bez-terminala"] = uruchom(st, "linux-arm64", "linux-arm64", polecenie=[str(instalacje["linux-arm64"].polecenie), "odinstaluj"])
    pan, niewolnik = pty.openpty()
    try:
        os.write(pan, b"t\n")
        wyniki["pytanie"] = uruchom(st, "mac-arm64", "mac-arm64", polecenie=[str(instalacje["mac-arm64"].polecenie), "odinstaluj"], stdin=niewolnik)
    finally:
        os.close(pan)
        os.close(niewolnik)
    return wyniki


@pytest.mark.parametrize("przypadek", ["zostaw", "bez-terminala"])
def test_odinstalowanie_usuwa_program_i_uslugi_a_dane_zostawia(odinstalowania, przypadek):
    w = odinstalowania[przypadek]
    assert w.kod == 0, w.bledy
    for nazwa in ("program", "venv", "uv", "model"):
        assert not (w.kat / nazwa).exists(), nazwa
    assert not w.usluga.exists() and not os.path.lexists(w.polecenie)
    assert "systemctl --user stop cv-match-panel.service" in w.dziennik
    assert "systemctl --user disable --now cv-match-model.service" in w.dziennik
    assert f"pkill -f {w.kat}/venv/bin/python -m automat" in w.dziennik, "instalacja modelu w tle nie zostaje po odinstalowaniu"
    assert (w.kat / "config" / "automat.toml").is_file() and (w.kat / "wyniki").is_dir()
    assert (w.dom / ".local" / "state" / "cv-automat" / "stan.db").is_file()
    assert "Ustawienia i dane zostały" in w.wyjscie


def test_odinstalowanie_pyta_o_dane_i_po_zgodzie_usuwa_wszystko(odinstalowania):
    w = odinstalowania["pytanie"]
    assert w.kod == 0, w.bledy
    assert "Usunąć też ustawienia i dane" in w.wyjscie and "Usunąłem też ustawienia i dane." in w.wyjscie
    assert not w.kat.exists() and not (w.dom / ".local" / "state" / "cv-automat").exists()
    assert not w.usluga.exists() and not os.path.lexists(w.polecenie)
    uid = os.getuid()
    assert f"launchctl bootout gui/{uid}/pl.cv-match.panel" in w.dziennik and f"launchctl bootout gui/{uid}/pl.cv-match.model" in w.dziennik


def test_polecenie_wersja_i_pomoc(stanowisko, instalacje):
    w = uruchom(stanowisko, "mac-x64", "mac-x64", polecenie=[str(instalacje["mac-x64"].polecenie), "wersja"])
    assert (w.kod, w.wyjscie) == (0, "1.0\n")
    w = uruchom(stanowisko, "mac-x64", "mac-x64", polecenie=[str(instalacje["mac-x64"].polecenie), "nieznane"])
    assert w.kod == 2 and "cv-match zaktualizuj" in w.bledy and "cv-match odinstaluj" in w.bledy
