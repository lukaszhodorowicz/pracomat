"""Odczyt treści i weryfikacja obecności cytatu w dowodzie trybu pracy."""
from urllib.parse import urlsplit

from automat import slad
from odsiew.tryb_tresc import pole_oferty
from odsiew.wzorce import czysc


@slad.wezel('Czy cytat agenta jest w pobranej stronie')
def _zawiera(cytat, tekst):
    cytat = czysc(cytat).casefold()
    return bool(cytat and cytat in czysc(tekst).casefold())


def _opis(oferta):
    return pole_oferty(oferta, '_pelny', 'Job Description', 'opis', 'desc')


@slad.wezel('Pobranie strony do sprawdzenia cytatu')
def _tresc(url, pobierz):
    try:
        u = urlsplit(url)
        if u.scheme in ('http', 'https') and u.hostname:
            tresc = pobierz(url) or ''
            slad.dane({'adres': url, 'długość': len(tresc), 'treść': tresc})
            return tresc
    except (OSError, ValueError):
        pass
    return ''
