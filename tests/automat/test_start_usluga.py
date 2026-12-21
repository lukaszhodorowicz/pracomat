"""„Włącz szukanie co godzinę” (`automat/start_usluga.py`): rejestracja usługi na atrapie launchctl i systemctl."""

import plistlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from automat import start_usluga as usluga


class Kon(dict):
    """Najmniejsza konfiguracja, jakiej używa generator plików harmonogramu."""

    plik = Path("config/automat.toml")


@pytest.fixture
def kon(tmp_path):
    return Kon({"sciezki.stan_db": str(tmp_path / "stan" / "stan.db")})


class System:
    """Atrapa poleceń systemu: zapamiętuje wywołania, wybrane kończy błędem."""

    def __init__(self, bledne: tuple = (), ile_bledow: int = 99):
        self.wywolania, self.bledne, self.ile_bledow = [], bledne, ile_bledow

    def __call__(self, argumenty, **opcje):
        self.wywolania.append(argumenty)
        if any(slowo in argumenty for slowo in self.bledne) and self.ile_bledow > 0:
            self.ile_bledow -= 1
            return SimpleNamespace(returncode=1, stderr="Failed to connect to bus", stdout="")
        return SimpleNamespace(returncode=0, stderr="", stdout="")


def test_linux_zapisuje_jednostki_i_wlacza_timer(kon, tmp_path):
    system = System()
    pliki = usluga.zarejestruj(kon, system="linux", dom=tmp_path, uruchom=system)
    assert [p.relative_to(tmp_path).as_posix() for p in pliki] == [
        ".config/systemd/user/cv-match-cykl.service", ".config/systemd/user/cv-match-cykl.timer",
    ]
    assert "-m automat.cykl --config" in pliki[0].read_text(encoding="utf-8")
    assert "OnCalendar=*-*-* *:00/15:00" in pliki[1].read_text(encoding="utf-8")
    assert system.wywolania[-2:] == [
        ["systemctl", "--user", "daemon-reload"], ["systemctl", "--user", "enable", "--now", "cv-match-cykl.timer"],
    ]
    assert usluga.wlaczona("linux", tmp_path)


def test_mac_zapisuje_plist_i_laduje_go_w_launchd(kon, tmp_path):
    system = System()
    (plik,) = usluga.zarejestruj(kon, system="mac", dom=tmp_path, uruchom=system)
    assert plik == tmp_path / "Library" / "LaunchAgents" / "pl.cv-match.cykl.plist"
    dane = plistlib.loads(plik.read_bytes())
    assert dane["Label"] == "pl.cv-match.cykl" and dane["StartInterval"] == 900
    assert [w[:2] for w in system.wywolania] == [["launchctl", "bootout"], ["launchctl", "bootstrap"]]
    assert system.wywolania[1][-1] == str(plik)
    assert usluga.wlaczona("mac", tmp_path)


def test_mac_ponawia_bootstrap_gdy_poprzednia_usluga_jeszcze_sie_wyladowuje(kon, tmp_path):
    system, drzemki = System(bledne=("bootstrap",), ile_bledow=2), []
    usluga.zarejestruj(kon, system="mac", dom=tmp_path, uruchom=system, spij=drzemki.append)
    assert [w[1] for w in system.wywolania] == ["bootout", "bootstrap", "bootstrap", "bootstrap"]
    assert drzemki == [1, 1] and usluga.wlaczona("mac", tmp_path)


@pytest.mark.parametrize(("system_nazwa", "bledne"), [("linux", ("enable",)), ("linux", ("daemon-reload",)), ("mac", ("bootstrap",))])
def test_odmowa_systemu_to_zdanie_i_zadnych_plikow(kon, tmp_path, system_nazwa, bledne):
    with pytest.raises(usluga.BladUslugi, match="Failed to connect to bus"):
        usluga.zarejestruj(kon, system=system_nazwa, dom=tmp_path, uruchom=System(bledne=bledne), spij=lambda s: None)
    assert not usluga.wlaczona(system_nazwa, tmp_path)
    assert not any(p.exists() for p in usluga.pliki_uslugi(system_nazwa, tmp_path))


def test_brak_polecenia_systemu_to_zdanie_a_nie_wyjatek_systemu(kon, tmp_path):
    def brak(argumenty, **opcje):
        raise FileNotFoundError(argumenty[0])

    with pytest.raises(usluga.BladUslugi, match="systemctl"):
        usluga.zarejestruj(kon, system="linux", dom=tmp_path, uruchom=brak)
    assert not usluga.wlaczona("linux", tmp_path)


@pytest.mark.parametrize(("system_nazwa", "polecenie"), [("linux", ["systemctl", "--user", "disable", "--now", "cv-match-cykl.timer"]), ("mac", ["launchctl", "bootout"])])
def test_wylaczenie_zatrzymuje_usluge_i_usuwa_pliki(kon, tmp_path, system_nazwa, polecenie):
    usluga.zarejestruj(kon, system=system_nazwa, dom=tmp_path, uruchom=System())
    system = System()
    usluga.wylacz(system=system_nazwa, dom=tmp_path, uruchom=system)
    assert system.wywolania[0][: len(polecenie)] == polecenie
    assert not usluga.wlaczona(system_nazwa, tmp_path)


def test_windows_nie_ma_rejestracji_z_panelu(kon, tmp_path):
    with pytest.raises(usluga.BladUslugi):
        usluga.zarejestruj(kon, system="windows", dom=tmp_path, uruchom=System())
    assert not usluga.wlaczona("windows", tmp_path)


def test_ponowna_rejestracja_nadpisuje_pliki_aktualna_sciezka(kon, tmp_path):
    usluga.zarejestruj(kon, system="linux", dom=tmp_path, uruchom=System())
    kon.plik = Path("inny/automat.toml")
    (serwis, _) = usluga.zarejestruj(kon, system="linux", dom=tmp_path, uruchom=System())
    assert "inny/automat.toml" in serwis.read_text(encoding="utf-8")
