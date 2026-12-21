"""Instalacja modelu lokalnego na atrapach sieci, dysku i launchctl/systemctl: archiwum, sumy, miejsce, wznowienie, usługa."""

import hashlib
import io
import plistlib
import tarfile
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

from automat import instaluj
from automat import model_lokalny as ml
from automat import model_lokalny_pobranie as mp
from automat import model_lokalny_usluga as mu

ADRES = "http://127.0.0.1:18904"


def _plik(nazwa: str, tresc: bytes) -> mp.Plik:
    return mp.Plik(nazwa, f"https://przyklad.invalid/{nazwa}", hashlib.sha256(tresc).hexdigest(), len(tresc))


class Siec:
    """Atrapa `urlopen`: zna treść plików po adresie, obsługuje `Range` i zapisuje żądania."""

    def __init__(self, tresci: dict, bez_range: bool = False, urwij_po: int | None = None):
        self.tresci, self.bez_range, self.urwij_po, self.zadania = tresci, bez_range, urwij_po, []

    def __call__(self, zadanie):
        zakres = zadanie.get_header("Range")
        self.zadania.append((zadanie.full_url, zakres))
        tresc, status = self.tresci[zadanie.full_url], 200
        if zakres and not self.bez_range:
            tresc, status = tresc[int(zakres.removeprefix("bytes=").rstrip("-")):], 206
        if self.urwij_po is not None:
            tresc = tresc[: self.urwij_po]
        odp = io.BytesIO(tresc)
        odp.status = status
        return odp


@pytest.mark.parametrize(
    "system, procesor, nazwa",
    [
        ("Darwin", "arm64", "llama-b13171-bin-macos-arm64.tar.gz"),
        ("Darwin", "x86_64", "llama-b13171-bin-macos-x64.tar.gz"),
        ("Linux", "aarch64", "llama-b13171-bin-ubuntu-arm64.tar.gz"),
        ("Linux", "x86_64", "llama-b13171-bin-ubuntu-x64.tar.gz"),
        ("Linux", "arm64", "llama-b13171-bin-ubuntu-arm64.tar.gz"),
        ("Linux", "AMD64", "llama-b13171-bin-ubuntu-x64.tar.gz"),
    ],
)
def test_archiwum_dla_systemu_i_procesora(system, procesor, nazwa):
    paczka = mp.archiwum(system, procesor)
    assert paczka.nazwa == nazwa
    assert paczka.url == f"https://github.com/ggml-org/llama.cpp/releases/download/b13171/{nazwa}"
    assert len(paczka.suma) == 64 and paczka.rozmiar > 10_000_000


def test_cztery_archiwa_maja_rozne_przypiete_sumy_a_model_swoja():
    sumy = {mp.archiwum(s, p).suma for s in ("Darwin", "Linux") for p in ("arm64", "x86_64")}
    assert len(sumy) == 4
    assert mp.MODEL.suma == "cdd65907b7702d10626a269c009c2b778186608b641f6af87e1bcecee00c5baf"
    assert mp.MODEL.rozmiar == 3_563_027_424


@pytest.mark.parametrize("system, procesor", [("Windows", "AMD64"), ("Linux", "s390x")])
def test_nieobslugiwany_komputer_dostaje_zdanie_zamiast_pobierania(system, procesor):
    with pytest.raises(mp.BladInstalacji, match="na Macu i Linuksie"):
        mp.archiwum(system, procesor)


def test_katalog_danych_uzytkownika_na_macu_i_linuksie(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert mp.katalog("Darwin", tmp_path) == tmp_path / "Library/Application Support/cv-match/model"
    assert mp.katalog("Linux", tmp_path) == tmp_path / ".local/share/cv-match/model"


def test_zla_suma_to_blad_i_brak_pliku(tmp_path):
    plik = _plik("model.gguf", b"prawdziwa tresc")
    siec = Siec({plik.url: b"uszkodzona tres"})
    with pytest.raises(mp.BladInstalacji, match="Błędna suma SHA-256"):
        mp.pobierz(plik, tmp_path / "model", siec)
    assert siec.zadania == [(plik.url, None)]
    assert list((tmp_path / "model").iterdir()) == []


def test_brak_miejsca_mowi_ile_brakuje_i_nic_nie_pobiera(tmp_path):
    plik = mp.Plik("model.gguf", "https://przyklad.invalid/model.gguf", "0" * 64, 3 * mp.GB)
    with pytest.raises(mp.BladInstalacji) as blad:
        mp.sprawdz_miejsce(tmp_path, [plik], wolne=lambda kat: mp.GB)
    assert "potrzeba 4,0 GB" in str(blad.value)
    assert "wolne 1,0 GB" in str(blad.value)
    assert "brakuje 3,0 GB" in str(blad.value)
    mp.sprawdz_miejsce(tmp_path, [plik], wolne=lambda kat: 4 * mp.GB)


def test_miejsce_liczy_tylko_brakujaca_reszte_pliku(tmp_path):
    plik = mp.Plik("model.gguf", "https://przyklad.invalid/model.gguf", "0" * 64, 1000)
    mp.czesc(tmp_path, plik).write_bytes(b"x" * 600)
    with pytest.raises(mp.BladInstalacji, match="brakuje"):
        mp.sprawdz_miejsce(tmp_path, [plik], wolne=lambda kat: mp.ZAPAS + 399)
    mp.sprawdz_miejsce(tmp_path, [plik], wolne=lambda kat: mp.ZAPAS + 400)


def test_wznowienie_dociaga_reszte_od_miejsca_przerwania(tmp_path):
    tresc = bytes(range(256)) * 40
    plik = _plik("model.gguf", tresc)
    urwana = Siec({plik.url: tresc}, urwij_po=3000)
    with pytest.raises(mp.BladInstalacji, match="ruszy od tego miejsca"):
        mp.pobierz(plik, tmp_path, urwana)
    assert not (tmp_path / plik.nazwa).exists()
    assert mp.czesc(tmp_path, plik).stat().st_size == 3000
    siec = Siec({plik.url: tresc})
    cel = mp.pobierz(plik, tmp_path, siec)
    assert siec.zadania == [(plik.url, "bytes=3000-")]
    assert cel.read_bytes() == tresc
    assert not mp.czesc(tmp_path, plik).exists()


def test_serwer_bez_wznawiania_daje_caly_plik_od_nowa(tmp_path):
    tresc = b"abcdefghij" * 50
    plik = _plik("model.gguf", tresc)
    mp.czesc(tmp_path, plik).write_bytes(tresc[:120])
    assert mp.pobierz(plik, tmp_path, Siec({plik.url: tresc}, bez_range=True)).read_bytes() == tresc


def test_gotowy_plik_o_dobrej_sumie_nie_idzie_do_sieci(tmp_path):
    plik = _plik("model.gguf", b"gotowe")
    (tmp_path / plik.nazwa).write_bytes(b"gotowe")

    def bez_sieci(zadanie):
        raise AssertionError("niepotrzebne pobieranie")

    assert mp.pobierz(plik, tmp_path, bez_sieci) == tmp_path / plik.nazwa


def test_blad_sieci_zostawia_czesc_do_wznowienia(tmp_path):
    plik = _plik("model.gguf", b"cokolwiek")
    mp.czesc(tmp_path, plik).write_bytes(b"coko")

    def brak_sieci(zadanie):
        raise urllib.error.URLError("brak sieci")

    with pytest.raises(mp.BladInstalacji, match="brak sieci"):
        mp.pobierz(plik, tmp_path, brak_sieci)
    assert mp.czesc(tmp_path, plik).read_bytes() == b"coko"


@pytest.mark.parametrize("rdzenie, oczekiwane", [(1, 1), (2, 2), (4, 3), (8, 5), (10, 6), (16, 9)])
def test_watki_z_liczby_rdzeni(rdzenie, oczekiwane):
    assert mu.watki(rdzenie) == oczekiwane


def _zmienne(tmp_path, metal: bool) -> dict:
    program = tmp_path / "model dane" / "llama-b13171" / "llama-server"
    program.parent.mkdir(parents=True)
    program.write_text("#!/bin/sh\n")
    if metal:
        (program.parent / "libggml-metal.1.dylib").write_bytes(b"")
    return mu.srodowisko(program, tmp_path / "model dane" / "NuExtract3-Q6_K.gguf", 18904, rdzenie=10)


def test_plik_launchd_dla_maca(tmp_path):
    zmienne = _zmienne(tmp_path, metal=True)
    skrypt = tmp_path / "model dane" / "model-pol-start.sh"
    dane = plistlib.loads(mu.plist(skrypt, zmienne, tmp_path / "model.log"))
    assert dane["Label"] == "pl.cv-match.model"
    assert dane["ProgramArguments"] == ["/bin/bash", str(skrypt)]
    assert dane["RunAtLoad"] is True and dane["KeepAlive"] is True
    srodowisko = dane["EnvironmentVariables"]
    assert srodowisko["MODEL_POL_PORT"] == "18904"
    assert srodowisko["MODEL_POL_WATKI"] == "6"
    assert srodowisko["MODEL_POL_GPU_WARSTWY"] == "99"
    assert srodowisko["MODEL_POL_PROGRAM"].endswith("llama-b13171/llama-server")
    assert mu.plik_uslugi("Darwin", tmp_path) == tmp_path / "Library/LaunchAgents/pl.cv-match.model.plist"


def test_jednostka_systemd_uzytkownika_dla_linuksa(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    zmienne = _zmienne(tmp_path, metal=False)
    assert "MODEL_POL_GPU_WARSTWY" not in zmienne
    skrypt = tmp_path / "model dane" / "model-pol-start.sh"
    tekst = mu.jednostka(skrypt, zmienne)
    assert "Type=notify\n" in tekst and "NotifyAccess=all\n" in tekst
    assert "Restart=on-failure\n" in tekst
    assert "WantedBy=default.target\n" in tekst
    assert 'Environment="MODEL_POL_PORT=18904"\n' in tekst
    assert f'ExecStart=/bin/bash "{skrypt}"\n' in tekst
    assert mu.plik_uslugi("Linux", tmp_path) == tmp_path / ".config/systemd/user/cv-match-model.service"


def test_skrypt_startu_slucha_tylko_lokalnie_i_przyjmuje_warstwy_karty():
    skrypt = (mu.REPO / "vps" / mu.SKRYPT).read_text()
    assert "--host 127.0.0.1" in skrypt
    assert 'karta=(-ngl "$MODEL_POL_GPU_WARSTWY")' in skrypt
    assert "BASHPID" not in skrypt  # bash 3.2 na Macu go nie zna


class Polecenia:
    """Atrapa `subprocess.run` dla launchctl/systemctl: zapisuje wywołania, błąd dla wskazanych poleceń."""

    def __init__(self, bledy=()):
        self.wywolania, self.bledy = [], list(bledy)

    def __call__(self, argumenty, **_):
        self.wywolania.append(argumenty)
        if any(argumenty[: len(b)] == b for b in self.bledy):
            return SimpleNamespace(returncode=1, stdout="", stderr="Failed to connect to bus")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


@pytest.fixture
def male_pliki(tmp_path, monkeypatch):
    """Podmienia przypięte pliki na małe (ta sama logika sum i rozmiarów) i daje sieć, która je serwuje."""
    bufor = io.BytesIO()
    with tarfile.open(fileobj=bufor, mode="w:gz") as tar:
        for nazwa in ("llama-b13171/llama-server", "llama-b13171/libggml-metal.1.dylib"):
            wpis = tarfile.TarInfo(nazwa)
            wpis.size, wpis.mode = 9, 0o755
            tar.addfile(wpis, io.BytesIO(b"#!/bin/sh\n"[:9]))
    model = _plik(mp.MODEL.nazwa, b"wagi modelu " * 100)
    monkeypatch.setattr(mp, "MODEL", model)
    paczki = {}

    def archiwum(system, procesor):
        pierwotna = archiwum.prawdziwe(system, procesor)
        paczki[pierwotna.nazwa] = _plik(pierwotna.nazwa, bufor.getvalue())
        return paczki[pierwotna.nazwa]

    archiwum.prawdziwe = mp.archiwum
    monkeypatch.setattr(mp, "archiwum", archiwum)
    modele = tmp_path / "modele.toml"
    modele.write_text((mu.REPO / "config/przyklad/modele.toml").read_text().replace(":8904", ":18904"))
    tresci = {model.url: b"wagi modelu " * 100}
    for system, procesor in (("Darwin", "arm64"), ("Linux", "x86_64")):
        tresci[archiwum(system, procesor).url] = bufor.getvalue()
    return SimpleNamespace(modele=modele, siec=Siec(tresci), dom=tmp_path / "dom", model=model)


def _instaluj(male_pliki, system, procesor, polecenia, zdrowie, **dodatkowe):
    return ml.zainstaluj(
        male_pliki.modele, system=system, procesor=procesor, dom=male_pliki.dom, otworz=male_pliki.siec,
        uruchom=polecenia, wolne=lambda kat: 10 * mp.GB, zdrowie_fn=zdrowie, spij=lambda s: None,
        rdzenie=8, pisz=lambda t: None, **dodatkowe,
    )


def test_instalacja_na_macu_pobiera_zaklada_launchd_i_czeka_na_health(male_pliki, monkeypatch):
    monkeypatch.setattr(mu.os, "getuid", lambda: 501)
    polecenia, odpowiedzi = Polecenia(), iter([ml.BRAK, ml.WCZYTUJE, ml.DZIALA])
    wynik = _instaluj(male_pliki, "Darwin", "arm64", polecenia, lambda adres: next(odpowiedzi))
    assert ADRES in wynik
    kat = male_pliki.dom / "Library/Application Support/cv-match/model"
    assert (kat / mp.MODEL.nazwa).read_bytes() == b"wagi modelu " * 100
    assert (kat / "llama-b13171/llama-server").stat().st_mode & 0o111
    assert (kat / "model-pol-start.sh").stat().st_mode & 0o111
    usluga = male_pliki.dom / "Library/LaunchAgents/pl.cv-match.model.plist"
    dane = plistlib.loads(usluga.read_bytes())
    assert dane["EnvironmentVariables"]["MODEL_POL_PORT"] == "18904"
    assert dane["EnvironmentVariables"]["MODEL_POL_GPU_WARSTWY"] == "99"
    assert dane["EnvironmentVariables"]["MODEL_POL_PLIK"] == str(kat / mp.MODEL.nazwa)
    assert polecenia.wywolania == [
        ["launchctl", "bootout", "gui/501/pl.cv-match.model"],
        ["launchctl", "bootstrap", "gui/501", str(usluga)],
    ]
    assert not list(kat.glob("*.part")) and not list(kat.glob("*.tar.gz"))
    stan = ml.stan(male_pliki.modele, system="Darwin", procesor="arm64", dom=male_pliki.dom, zdrowie_fn=lambda a: ml.DZIALA)
    assert (stan.kod, stan.tekst, stan.usluga) == ("dziala", "Model lokalny: działa", True)


def test_instalacja_na_linuksie_zaklada_usluge_systemd_uzytkownika(male_pliki, monkeypatch):
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(mu.getpass, "getuser", lambda: "ola")
    polecenia = Polecenia()
    _instaluj(male_pliki, "Linux", "x86_64", polecenia, lambda adres: ml.DZIALA if polecenia.wywolania else ml.BRAK)
    kat = male_pliki.dom / ".local/share/cv-match/model"
    tekst = (male_pliki.dom / ".config/systemd/user/cv-match-model.service").read_text()
    assert f'Environment="MODEL_POL_PLIK={kat / mp.MODEL.nazwa}"\n' in tekst
    assert 'Environment="MODEL_POL_WATKI=5"\n' in tekst
    assert polecenia.wywolania == [
        ["loginctl", "enable-linger", "ola"],
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "cv-match-model.service"],
        ["systemctl", "--user", "restart", "--no-block", "cv-match-model.service"],
    ]


def test_przerwana_instalacja_po_ponowieniu_dociaga_model(male_pliki, monkeypatch):
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    kat = male_pliki.dom / ".local/share/cv-match/model"
    kat.mkdir(parents=True)
    mp.czesc(kat, male_pliki.model).write_bytes((b"wagi modelu " * 100)[:500])
    _instaluj(male_pliki, "Linux", "x86_64", Polecenia(), lambda adres: ml.DZIALA if (kat / "model-pol-start.sh").exists() else ml.BRAK)
    assert (male_pliki.model.url, "bytes=500-") in male_pliki.siec.zadania
    assert (kat / mp.MODEL.nazwa).read_bytes() == b"wagi modelu " * 100


def test_blad_uslugi_zostaje_w_stanie_dla_panelu(male_pliki, monkeypatch):
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    polecenia = Polecenia(bledy=[["systemctl", "--user", "daemon-reload"]])
    with pytest.raises(ml.BladInstalacji, match="Failed to connect to bus"):
        _instaluj(male_pliki, "Linux", "x86_64", polecenia, lambda adres: ml.BRAK)
    stan = ml.stan(male_pliki.modele, system="Linux", procesor="x86_64", dom=male_pliki.dom, zdrowie_fn=lambda a: ml.BRAK)
    assert stan.kod == "nie_dziala" and "Failed to connect to bus" in stan.opis


def test_brak_miejsca_przerywa_instalacje_przed_pobraniem(male_pliki):
    with pytest.raises(ml.BladInstalacji, match="brakuje"):
        ml.zainstaluj(
            male_pliki.modele, system="Darwin", procesor="arm64", dom=male_pliki.dom, otworz=male_pliki.siec,
            uruchom=Polecenia(), wolne=lambda kat: 1000, zdrowie_fn=lambda a: ml.BRAK, pisz=lambda t: None,
        )
    assert male_pliki.siec.zadania == []


def test_model_dzialajacy_poza_cv_match_nie_jest_instalowany_drugi_raz(male_pliki):
    polecenia = Polecenia()
    wynik = _instaluj(male_pliki, "Darwin", "arm64", polecenia, lambda adres: ml.DZIALA)
    assert "poza cv-match" in wynik
    assert male_pliki.siec.zadania == [] and polecenia.wywolania == []


def test_stan_pobierania_liczy_procent_z_plikow(male_pliki, monkeypatch):
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    kat = male_pliki.dom / ".local/share/cv-match/model"
    kat.mkdir(parents=True)
    paczka = mp.archiwum("Linux", "x86_64")
    calosc = paczka.rozmiar + male_pliki.model.rozmiar
    mp.czesc(kat, male_pliki.model).write_bytes(b"x" * (calosc // 2))
    argumenty = dict(system="Linux", procesor="x86_64", dom=male_pliki.dom, zdrowie_fn=lambda a: ml.BRAK)
    stan = ml.stan(male_pliki.modele, trwa_fn=lambda k: True, **argumenty)
    assert (stan.kod, stan.tekst, stan.trwa) == ("pobieranie", "Model lokalny: pobieranie 50%", True)
    stan = ml.stan(male_pliki.modele, trwa_fn=lambda k: False, **argumenty)
    assert (stan.kod, stan.tekst) == ("nie_dziala", "Model lokalny: nie działa")
    assert stan.opis == "Nie jest zainstalowany na tym komputerze."
    ml._zapisz_etap(kat, "pobieranie")
    assert "Instalacja została przerwana" in ml.stan(male_pliki.modele, trwa_fn=lambda k: False, **argumenty).opis


def test_druga_instalacja_naraz_odmawia(male_pliki, monkeypatch):
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    kat = male_pliki.dom / ".local/share/cv-match/model"
    blokada = ml._zablokuj(kat)
    try:
        assert ml.instalacja_trwa(kat)
        with pytest.raises(ml.BladInstalacji, match="już trwa"):
            _instaluj(male_pliki, "Linux", "x86_64", Polecenia(), lambda adres: ml.BRAK)
    finally:
        blokada.close()
    assert not ml.instalacja_trwa(kat)


def test_uruchom_ponownie_bez_uslugi_kieruje_do_instalacji(tmp_path):
    with pytest.raises(ml.BladInstalacji, match="Zainstaluj"):
        ml.uruchom_ponownie(system="Linux", dom=tmp_path, uruchom=Polecenia())


@pytest.mark.parametrize(
    "system, polecenie",
    [
        ("Linux", ["systemctl", "--user", "restart", "--no-block", "cv-match-model.service"]),
        ("Darwin", ["launchctl", "kickstart", "-k", "gui/501/pl.cv-match.model"]),
    ],
)
def test_uruchom_ponownie_restartuje_usluge(tmp_path, monkeypatch, system, polecenie):
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(mu.os, "getuid", lambda: 501)
    usluga = mu.plik_uslugi(system, tmp_path)
    usluga.parent.mkdir(parents=True)
    usluga.write_text("usluga")
    polecenia = Polecenia()
    ml.uruchom_ponownie(system=system, dom=tmp_path, uruchom=polecenia)
    assert polecenia.wywolania == [polecenie]


def test_instalator_cv_match_startuje_instalacje_modelu_w_tle(tmp_path):
    wywolania = []
    brak = ml.Stan("nie_dziala", "Nie jest zainstalowany na tym komputerze.")
    tekst = instaluj.zacznij_instalacje_modelu(tmp_path, w_tle=lambda *a: wywolania.append(a), stan=lambda plik: brak)
    assert wywolania == [("zainstaluj", tmp_path / "modele.toml")]
    assert "instaluję w tle" in tekst
    dziala = ml.Stan("dziala", usluga=True)
    tekst = instaluj.zacznij_instalacje_modelu(tmp_path, w_tle=lambda *a: wywolania.append(a), stan=lambda plik: dziala)
    assert len(wywolania) == 1 and tekst == "Model lokalny: działa"


def test_polecenie_w_tle_wola_ten_sam_modul_z_plikiem_modeli(tmp_path, monkeypatch):
    monkeypatch.setattr(ml.platform, "system", lambda: "Linux")
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    wywolania = []
    ml.uruchom_w_tle("zainstaluj", tmp_path / "modele.toml", popen=lambda argumenty, **k: wywolania.append((argumenty, k)))
    (argumenty, opcje), = wywolania
    assert argumenty[1:] == ["-m", "automat.model_lokalny", "zainstaluj", "--modele", str(tmp_path / "modele.toml")]
    assert opcje["start_new_session"] is True
    assert (Path.home() / ".local/share/cv-match/model/instalacja.log").is_file()


def test_polecenie_stan_zwraca_kod_1_gdy_model_nie_dziala(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ml.platform, "system", lambda: "Linux")
    monkeypatch.setattr(ml.platform, "machine", lambda: "x86_64")
    assert ml.main(["stan", "--modele", str(tmp_path / "brak.toml")]) == 1
    assert capsys.readouterr().out.strip() == "Model lokalny: nie działa. Nie jest zainstalowany na tym komputerze."


def test_blad_w_innej_czesci_pliku_modeli_nie_trafia_do_stanu(tmp_path):
    modele = tmp_path / "modele.toml"
    modele.write_text('[model]\ndostawca = "api"\nklucz = "sk-ant-zmyslony-klucz-wpisany-wprost"\n[model_pol]\nadres = "http://127.0.0.1:18904"\n')
    assert ml.adres_modelu(modele) == ADRES
    modele.write_text('[model]\nklucz = "sk-ant-zmyslony-klucz-wpisany-wprost\n')
    with pytest.raises(ml.BladInstalacji) as blad:
        ml.adres_modelu(modele)
    assert "sk-ant" not in str(blad.value)
    stan = ml.stan(modele, system="Linux", procesor="x86_64", dom=tmp_path)
    assert stan.kod == "nie_dziala" and "sk-ant" not in stan.opis
