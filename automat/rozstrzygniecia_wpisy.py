"""Porównywanie wpisów bazy między rundami i zapis treści linii starego CV."""

from automat import baza_czytaj as bc
from automat.fakty_dopasowanie import sprzeczne_cechy


def skrot_tresci(tresc: str) -> str:
    """Odcisk znormalizowanej treści używany do porównania decyzji."""
    from automat.rozstrzygniecia_baza_cytaty import _oczyszc_tresc, _RX_WIELOKROPEK_BRZEG

    bez = str(tresc or "").strip()
    tekst = _RX_WIELOKROPEK_BRZEG.sub("", _oczyszc_tresc(bez)).strip()
    return bc.skrot_linii(tekst) if tekst else ""


def ten_sam_wpis(a: dict | None, b: dict | None) -> bool:
    """Porównuje zapisane treści, również dla decyzji sprzed wprowadzenia odcisku."""
    if not a or not b:
        return False

    def odcisk(wpis: dict) -> str:
        return wpis.get("skrot_tresci") or wpis.get("skrot_starej_bazy") or skrot_tresci(wpis.get("tresc", ""))

    skrot = odcisk(a)
    return bool(skrot and skrot == odcisk(b) and not sprzeczne_cechy(a.get("tresc", ""), b.get("tresc", "")))
