"""Nadpisania filtrów odsiewu według źródła zapisanego przy ofercie."""

WYCOFANA_ALTERNATYWA = "alternatywa_zdalna"
KLUCZE_WZORCOW = ("firmy_blokowane", "koncowki_firm", "geo", "blokada_3b",
                  "adresy_portale", "adresy_poczta", "adresy_ats", "adresy_link_aplikowania", "adresy_aplikuj",
                  "adresy_mail_rekrutacja", "adresy_szum_firmy")


def portal(oferta):
    return str(oferta.get("zrodlo") or oferta.get("_zrodlo") or "").removeprefix("czujka:")


def wzorce(oferta):
    from odsiew import ustawienia as ust

    return ust.WZORCE_PORTALI.get(portal(oferta), {})


def alarm(oferta):
    from odsiew import ustawienia as ust

    return (ust.DANE.get("alarm_ai_portali") or {}).get(portal(oferta), {})


def prog(oferta, klucz, wspolny, *, dane=None, z_url=False):
    if dane is None:
        from odsiew import ustawienia as ust

        portale = ust.DANE.get("progi_portali")
    else:
        portale = dane.get("progi_portali")

    zrodlo = portal(oferta)
    if z_url and not zrodlo:
        from czujka.posrednik import portal_dla_adresu

        zrodlo = portal_dla_adresu(oferta.get("Job URL") or "")
    return (portale or {}).get(zrodlo, {}).get(klucz, wspolny)


def prog_opisu(oferta, klucz, *, dane):
    """Próg pobierania opisu z jawnie przekazanych ustawień konta."""
    from odsiew.wzorce import DOMYSLNE_PROGI

    wspolny = (dane.get("progi") or {}).get(klucz, DOMYSLNE_PROGI[klucz])
    return prog(oferta, klucz, wspolny, dane=dane, z_url=True)


def wczytaj_wzorce_portali(dane, sprawdz, blad):
    from automat.preferencje_trybu import WZORCE_TRYBU

    wynik = {}
    for portal, wpis in (dane or {}).items():
        if not isinstance(wpis, dict) or not (set(wpis) - {WYCOFANA_ALTERNATYWA, "formulki_cytatu"}).issubset((*WZORCE_TRYBU, *KLUCZE_WZORCOW)):
            blad(f"[wzorce_portali.{portal}]: nieznany klucz wzorca")
        wynik[portal] = {k: v for k, v in sprawdz(wpis).items()
                         if k in wpis and (v or k in KLUCZE_WZORCOW)}
    return wynik
