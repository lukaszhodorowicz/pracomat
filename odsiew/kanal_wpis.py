"""Wpis magazynu z wyniku zwiadu kanału (adres, system, auto-odrzut albo spór do potwierdzenia) i świeży odczyt pól oferty."""

from __future__ import annotations

from odsiew import skrypt_zapis


def _swiezy_wiersz_pola(magazyn, tab: int, row_id: int, wiersz: dict) -> tuple[str, dict]:
    """Czyta bieżący `Powód odsiewu` i `odsiew_skryptem` z magazynu, bez nadpisywania równoległej oceny."""
    try:
        w = magazyn.wiersz(tab, row_id)
        return str(w.get("powod_odsiewu") or wiersz.get("Powód odsiewu") or ""), {
            "id": row_id,
            skrypt_zapis.POLE: w.get(skrypt_zapis.POLE) or wiersz.get(skrypt_zapis.POLE) or "",
        }
    except Exception:  # noqa: BLE001 — awaryjnie zachowaj dane z odczytanego wiersza
        return str(wiersz.get("Powód odsiewu") or ""), wiersz


def zloz_wpis_kanalu(o: dict, k: dict | None, *, powod: str, dzis: str, auto_odrzut) -> tuple[dict, str]:
    """Składa wpis magazynu dla wyniku zwiadu kanału oraz etykietę (`WYGASŁA`, `geo BLOKADA`, ATS lub `?`)."""
    wpis: dict = {"id": o["id"]}
    if k is None:
        wpis["Kanał"] = "zwiad padł — sprawdź w sesji"
        return wpis, "?"
    if k.get("zyje") is False and k.get("dowody") and "wygasla" in auto_odrzut:
        wpis["Status aplikacji"] = f"ODRZUCONE {dzis} (auto-kanał: rola wygasła)"
        wpis["Kanał"] = "WYGASŁA"
        wpis["Powód odsiewu"] = (powod or "") + "\n\nKanał: " + "; ".join((k.get("dowody") or [])[:3])
        return wpis, "WYGASŁA"
    if k.get("geo") == "BLOKADA" and k.get("dowody") and "blokada_geo" in auto_odrzut:
        wpis["Status aplikacji"] = f"ODRZUCONE {dzis} (auto-kanał: geo poza PL)"
        wpis["Kanał"] = f'geo BLOKADA ({k.get("ats") or "?"})'
        wpis["Powód odsiewu"] = (powod or "") + "\n\nGeo: " + "; ".join((k.get("dowody") or [])[:3])
        return wpis, "geo BLOKADA"
    if spor := k.get("spor_kanalu"):  # sprzeczna strona: bez adresu, pytanie z przyciskami zakłada krok (zasada 3)
        wpis["Kanał"], wpis["Kanał URL"] = f'do potwierdzenia | {str(spor.get("powod") or "")[:80]}', ""
        return wpis, "do potwierdzenia"
    wpis["Kanał"] = (k.get("ats") or "nie znaleziono") + (
        " | " + k["uwagi"][:80] if "pośrednika" in (k.get("uwagi") or "") else ""
    )
    wpis["Kanał URL"] = k.get("kanal_url") or ""
    return wpis, k.get("ats") or "?"
