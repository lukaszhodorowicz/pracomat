"""Zapis decyzji o sprzeczności, gdy w pliku bazy brakuje linii do zmiany."""

from automat import baza_dziennik as bd


def zapisz_bez_zmiany_pliku(k, dane, r: dict, powod: str, *, kto: str, oferta: str) -> None:
    """Utrwala decyzję w dzienniku i dodaje nieblokującą flagę w pytaniach teczki."""
    decyzja = {klucz: wartosc for klucz, wartosc in r.items() if klucz not in ("zastosowano", "do_recznej_poprawki")}
    decyzja_id = r["id"]
    komunikat = f"Zapisano decyzję {decyzja_id} w dzienniku bazy bez zmiany spornej linii ({powod})."
    with bd._ZAMEK:
        if not any(w.get("oferta") == oferta and w.get("rozstrzygniecie") == decyzja for w in bd.czytaj(dane)):
            bd.dopisz(
                dane, akcja="rozstrzygniecie", plik="", kto=kto, oferta=oferta,
                decyzja_id=decyzja_id, uzasadnienie=r.get("uzasadnienie") or komunikat,
                rozstrzygniecie=decyzja,
            )
    if pozycja := r.get("surowa_pozycja_filtra"):
        k.pytania.dodaj(r["krok"], f"{komunikat} wpis do ręcznej poprawki: {pozycja}", "", "flaga")
        return
    for strona in ("wpis_a", "wpis_b"):
        wpis = r.get(strona) or {}
        plik = wpis.get("plik_filtra") or wpis.get("plik") or "nie podano pliku"
        if linia := wpis.get("linia_filtra"):
            plik = f"{plik}:{linia}"
        cytat = wpis.get("cytat_filtra") or wpis.get("tresc") or "nie podano cytatu"
        fragment = wpis.get("surowy_fragment_filtra") or f"„{cytat}”"
        komunikat += f" wpis do ręcznej poprawki: {plik}, {fragment}."
    k.pytania.dodaj(r["krok"], komunikat, r["sporna_rzecz"], "flaga")
