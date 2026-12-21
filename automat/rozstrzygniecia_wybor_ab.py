"""Sprawdzenie obu wersji i zastosowanie wyboru wraz z usunięciem kopii."""

from automat import baza_czytaj as bc, baza_dziennik as bd, baza_zapis as bz
from automat import rozstrzygniecia_kopie as kopie
from automat.rozstrzygniecia_baza_cytaty import pelny_cytat_pasuje


def zastosuj(dane, pary, *, nowy_wpis, brak_wpisu, meta, podobne):
    odrzucone, zachowane, do_sprawdzenia = [], [], []
    for odrz, zach in pary:
        cel, zostaje = nowy_wpis(dane, odrz), nowy_wpis(dane, zach)
        if not (zostaje or brak_wpisu(zach)):
            raise bz.BrakWpisu("brak wskazanej linii wybranego wpisu w bazie")
        if not (cel or brak_wpisu(odrz)):
            raise bz.BrakWpisu("brak wskazanej linii odrzuconego wpisu w bazie")
        if cel and cel == zostaje:
            raise bz.BrakWpisu("oba cytaty wskazują ten sam wpis")
        pelny_cel = cel or odrz
        pelny_wybrany = zostaje or zach
        cytat = kopie.rozdziel((odrz.get("cytat_filtra") or odrz.get("tresc") or "").strip())[1]
        # Model może pominąć pogrubienie w cytacie wskazanego wpisu.
        # Porównanie kopii nadal używa pełnego zapisu wpisu z bazy.
        zlozony = bool(cytat) and not pelny_cytat_pasuje(pelny_cel.get("tresc") or "", cytat)
        if zlozony:
            do_sprawdzenia.append(pelny_cel)
            pelny_cel = dict(pelny_cel, tresc=cytat)
        if odrzucone and (not kopie.kopia(pelny_cel, odrzucone[0])
                          or not kopie.kopia(pelny_wybrany, zachowane[0])):
            do_sprawdzenia.append(pelny_cel)
            continue
        odrz.update({k: pelny_cel[k] for k in ("tresc", "znacznik") if k in pelny_cel})
        zach.update({k: pelny_wybrany[k] for k in ("tresc", "znacznik") if k in pelny_wybrany})
        odrzucone.append(pelny_cel)
        zachowane.append(pelny_wybrany)
    komunikaty = kopie.usun(dane, odrzucone, zachowane, meta=meta, podobne=podobne, do_sprawdzenia=do_sprawdzenia)
    if not komunikaty and not podobne:
        raise bz.BrakWpisu("wybrany wpis już jest w bazie, brak odrzuconej linii do zmiany")
    return komunikaty


def _wycofany_cytat(dane, plik, wpis, reg):
    if not plik or not reg.get("decyzja_id"):
        return False
    znak, tekst = kopie.rozdziel(wpis["cytat_filtra"])
    historia = bd.czytaj(dane, plik=plik)
    cofniete = bd.cofniete_ids(dane)
    for wpis_zmiany in historia:
        if (wpis_zmiany.get("akcja") != "usun" or wpis_zmiany["id"] in cofniete
                or any((wpis_zmiany.get(k) or "") != (reg.get(k) or "")
                       for k in ("decyzja_id", "oferta", "grupa_id"))):
            continue
        stary_znak, stary_tekst = kopie.rozdziel(wpis_zmiany["linia_przed"])
        if znak == stary_znak and pelny_cytat_pasuje(stary_tekst, tekst):
            return True
    return False


def _potwierdz_cytaty_raportu(dane, r, reg, decyzja):
    from automat.rozstrzygniecia_baza_zalegle import wpisy_z_pozycji
    from automat.rozstrzygniecia_baza_zapis import _brak_wpisu_w_raporcie, _znajdz_plik, _wskazany_wpis

    try:
        wpisy = wpisy_z_pozycji(r)
    except bz.BrakWpisu:
        return False
    odrzucony = 1 if decyzja == "prawdziwy_a" else 0
    for i, wpis in enumerate(wpisy):
        if wpis["niepewny_cytat"]:
            return False
        if _brak_wpisu_w_raporcie(wpis):
            continue
        if not wpis["linia_filtra"]:
            return False
        if _wskazany_wpis(dane, wpis, po_tresci=True):
            continue
        if i != odrzucony:
            return False
        plik = _znajdz_plik(dane, wpis["plik_filtra"])
        if not _wycofany_cytat(dane, plik, wpis, reg):
            return False
    return True


def sprobuj_zastosowac_z_rejestru(dane, r, reg, decyzja, istniejace, nowe, oferta):
    """Zwraca True po zastosowaniu decyzji lub None, gdy pozycja wymaga pytania."""
    from automat.rozstrzygniecia_baza_zalegle import FILTR_FAKTOW
    from automat.rozstrzygniecia_podobne import zglos

    podobne = []
    try:
        with bz._ZAMEK_TEMATU:
            if r.get("zrodlo") == FILTR_FAKTOW and not _potwierdz_cytaty_raportu(dane, r, reg, decyzja):
                return None
            zastosuj_z_rejestru(dane, r, reg, decyzja, oferta=oferta, podobne=podobne)
    except (bz.KonfliktZapisu, bz.BladZapisu, bc.BladBazy, OSError):
        return None
    zglos(dane, r, reg, podobne, istniejace, nowe)
    return True


def zastosuj_z_rejestru(dane, r, reg, decyzja, *, oferta="", podobne):
    """Używa zapisanej pełnej wersji jako wzorca dla bieżących wpisów bazy."""
    odrzucony = reg.get("wpis_odrzucony") or {}
    wybrany = reg.get("wpis_wybrany") or {}
    did = reg.get("decyzja_id") or ""
    data = reg.get("data") or bz.dzis()
    meta = dict(kto=reg.get("kto") or "", uzasadnienie=f"Automatycznie według rozstrzygnięcia {did} ({data}).",
                decyzja_id=did, oferta=reg.get("oferta") or oferta, grupa_id=reg.get("grupa_id") or "")
    odrzucone, zachowane, do_sprawdzenia = [odrzucony], [wybrany], []
    strona = reg["decyzja"][-1]
    for para in reg.get("powiazane_pary", ()):
        odrz = para.get("wpis_b" if strona == "a" else "wpis_a") or {}
        zach = para.get(f"wpis_{strona}") or {}
        if not kopie.kopia(odrz, odrzucony) or not kopie.kopia(zach, wybrany):
            do_sprawdzenia.append(odrz)
        else:
            odrzucone.append(odrz)
            zachowane.append(zach)
    zgloszony = r["wpis_b" if decyzja == "prawdziwy_a" else "wpis_a"]
    do_sprawdzenia.append(zgloszony)
    with bz._ZAMEK_TEMATU:
        return kopie.usun(dane, odrzucone, zachowane, meta=meta, podobne=podobne, do_sprawdzenia=do_sprawdzenia)
