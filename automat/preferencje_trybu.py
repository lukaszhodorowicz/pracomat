"""Wspólny format preferencji trybu pracy i odczyt starszego zapisu Profilu."""

TRYBY = ('zdalna', 'hybrydowa', 'stacjonarna')
WZORCE_TRYBU = ('tryb_hybrydowy', 'tryb_stacjonarny', 'zdalna_nie', 'zdalna_tak', 'formula_pracuj_nie',
                'obecnosc_symboliczna', 'zdalna_gdziekolwiek', 'zdalna_gdziekolwiek_wyjatki',
                'etykieta_miejsca_pracy', 'adres_biura', 'zaprzeczenie_trybu', 'kontekst_poza_rola',
                'sygnaly_biurowe', 'sygnaly_hybrydy', 'wzmianka_zdalnosci', 'etykieta_zdalna', 'metadane_zdalne',
                'etykieta_hybrydowa', 'etykieta_stacjonarna', 'metadane_hybrydowe', 'metadane_stacjonarne',
                'otoczka_trybu', 'zdania_otoczki_trybu', 'sekcje_otoczki_trybu', 'naglowki_opisu_trybu',
                'alternatywa_trybu', 'lacznik_etykiety_trybu', 'kontekst_techniczny_trybu')
STARE = {
    'tylko zdalny': TRYBY[:1], 'tylko zdalna': TRYBY[:1],
    'hybryda dopuszczalna': TRYBY[:2], 'dowolny': TRYBY,
}


def tryby(wartosc) -> tuple:
    if isinstance(wartosc, str):
        wartosc = STARE.get(wartosc.strip().lower(), (wartosc.strip().lower(),))
    return tuple(t for t in TRYBY if t in (wartosc or ())) or TRYBY[:1]


def profil(kandydat: dict) -> dict:
    p = kandydat.get('preferencje') or {}
    t = tryby(p.get('tryb_pracy'))
    wynik = {'tryby': list(t)}
    if any(x != 'zdalna' for x in t):
        wynik['miasto'] = str(p.get('miasto_pracy') or '').strip()
        wynik['maks_dojazd_km'] = max(0, int(p.get('maks_dojazd_km') or 0))
    return wynik
