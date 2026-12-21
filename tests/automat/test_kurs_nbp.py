import io
from decimal import Decimal

from automat import kurs_nbp
from automat.stan import Stan


def test_nbp_uzywa_biezacej_tabeli_a_i_odczytuje_date(monkeypatch):
    def urlopen(adres, *, timeout):
        assert adres == "https://api.nbp.pl/api/exchangerates/rates/a/usd/?format=json"
        assert timeout > 0
        return io.BytesIO(b'{"rates":[{"effectiveDate":"2026-12-07","mid":3.9123}]}')

    monkeypatch.setattr(kurs_nbp, "urlopen", urlopen)
    assert kurs_nbp._pobierz() == (Decimal("3.9123"), "2026-12-07")


def test_kurs_przetrwa_restart_i_awarie_a_potem_zostanie_zastapiony(tmp_path, monkeypatch):
    sciezka = tmp_path / "stan.db"
    poprzedni = Decimal("3.9123"), "2026-12-07"
    nowy = Decimal("4.0123"), "2026-12-08"
    stan = Stan(sciezka)
    monkeypatch.setattr(kurs_nbp, "_pobierz", lambda: poprzedni)
    assert kurs_nbp.aktualny(stan) == poprzedni
    stan.zamknij()

    def awaria():
        raise TimeoutError

    monkeypatch.setattr(kurs_nbp, "_pobierz", awaria)
    monkeypatch.setattr(kurs_nbp, "WAZNOSC_S", 0)
    stan = Stan(sciezka)
    try:
        assert kurs_nbp.aktualny(stan) == poprzedni
        monkeypatch.setattr(kurs_nbp, "_pobierz", lambda: nowy)
        assert kurs_nbp.aktualny(stan) == nowy
        assert stan.db.execute("SELECT COUNT(*) FROM kurs_nbp_usd").fetchone()[0] == 1
    finally:
        stan.zamknij()
