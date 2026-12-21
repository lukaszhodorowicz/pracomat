"""Sprawdzanie odpowiedzi na pytania o kanał oraz opisy adresów do ekranu i historii."""

from __future__ import annotations

from automat import linki_kanalu, zwiad_api
from automat.dopasowanie_kanalu import host, konkretna_sciezka, ta_sama_firma, w_domenie

PORTALE_Z_FORMULARZEM = (
    ("pracuj.pl", "Pracuj.pl"),
    ("justjoin.it", "Just Join IT"),
    ("rocketjobs.pl", "RocketJobs"),
    ("nofluffjobs.com", "No Fluff Jobs"),
    ("theprotocol.it", "the:protocol"),
)


def portal_dla_adresu(url: str) -> str:
    """Nazwa portalu z formularzem dla adresu albo pusty napis."""
    domena = host(url)
    for wzor, nazwa in PORTALE_Z_FORMULARZEM:
        if domena and w_domenie(domena, wzor):
            return nazwa
    return ""


def jest_formularzem(url: str, proba: dict | None = None) -> bool:
    """Czy adres jest formularzem aplikacyjnym u pracodawcy (ATS lub formularz HTML, nie portal)."""
    domena = host(url)
    if not domena or w_domenie(domena, "linkedin.com") or portal_dla_adresu(url):
        return False
    p = proba or {}
    if p.get("ma_formularz") or linki_kanalu.adres_ats(url):
        return True
    return bool((p.get("zwiad_api") or {}).get("system") and konkretna_sciezka(url))


def nazwa_dla_czlowieka(url: str, proba: dict | None = None) -> str:
    """Etykieta adresu na ekran pytania: formularz pracodawcy, strona pracodawcy albo portal."""
    if portal := portal_dla_adresu(url):
        return f"Ogłoszenie na {portal}"
    if jest_formularzem(url, proba):
        return "Formularz pracodawcy"
    return "Ogłoszenie na stronie pracodawcy"


def opis_kandydata(url: str, proba: dict, *, firma: str, dwa_formularze: bool = False) -> str:
    """Jedno krótkie zdanie do ekranu pytania, bez pełnych adresów i powodów technicznych."""
    if (proba.get("zwiad_api") or {}).get("na_liscie") is False:
        return "Rola pasuje na stronie, ale ogłoszenie nie widnieje już na liście w systemie."
    firma_strony = str(proba.get("firma") or "").strip()
    if firma_strony and firma and not ta_sama_firma(firma, firma_strony):
        return f"Rola pasuje, ale strona wskazuje firmę {firma_strony} zamiast {firma}."
    if not firma_strony:
        return "Rola pasuje, ale strona nie podaje nazwy pracodawcy."
    if dwa_formularze and jest_formularzem(url, proba):
        return "Rola i pracodawca pasują — wybierz właściwy formularz."
    if portal_dla_adresu(url):
        return "Ogłoszenie na portalu pasuje do roli i pracodawcy."
    if jest_formularzem(url, proba):
        return "Formularz pasuje do roli i wymaga potwierdzenia."
    return "Ogłoszenie na stronie pracodawcy pasuje do roli."


def powod_braku_dopasowania(proby: list[dict]) -> str:
    """Jedno krótkie zdanie do pytania, gdy żaden ze sprawdzonych adresów nie pasuje."""
    z_adresem = [p for p in proby if host(p.get("adres") or p.get("kanal_url") or "")]
    if any(p.get("sprzeczny_formularz") or p.get("tytul") for p in z_adresem):
        return "Sprawdzone adresy prowadzą do innych ofert — wpisz właściwy link do formularza."
    if z_adresem and all("niedostępna" in str(p.get("powod") or "").lower() for p in z_adresem):
        return "Sprawdzona strona ogłoszenia jest niedostępna — wpisz właściwy link do formularza."
    return "Żaden ze sprawdzonych adresów nie potwierdził tej oferty — wpisz właściwy link do formularza."


def powod_wybranego_adresu(zgoda: str, proba: dict | None, *, sa_kandydaci: bool = False) -> str:
    """Jedno zdanie do pytania, gdy adres wybrany wcześniej przez właściciela nie przeszedł bramki."""
    domena = host(zgoda)
    cel = f" ({domena})" if domena else ""
    koniec = " — wybierz inny adres lub popraw link." if sa_kandydaci else " — wpisz właściwy link do formularza."
    powod = str((proba or {}).get("powod") or "").lower()
    if "niedostępna" in powod:
        return f"Wybrany wcześniej adres{cel} nie został potwierdzony, bo strona jest niedostępna{koniec}"
    if (proba or {}).get("tytul"):
        return f"Wybrany wcześniej adres{cel} nie został potwierdzony, bo strona prowadzi do innej oferty{koniec}"
    return f"Wybrany wcześniej adres{cel} nie został potwierdzony dla tej oferty{koniec}"


def opis_zmiany_adresu(skad: str, dokad: str, dlaczego: str) -> str:
    """Jedno zdanie do historii oferty o zmianie adresu przez automat."""
    return f"Automat zmienił adres wysyłki z {skad} na {dokad} — {dlaczego}."


def odpowiedzi_kandydatow(kandydaci: list[dict], bazowe: list[dict], *, brak_pasujacych: bool = False) -> list[dict]:
    """Buduje opcje pytania kanału bez pełnych adresów i bez powodów technicznych w etykiecie i skutku."""
    if brak_pasujacych:
        return list(bazowe[1:])
    if not kandydaci:
        return list(bazowe)
    potwierdz = bazowe[0]
    opcje = []
    for nr_k, c in enumerate(kandydaci, 1):
        nazwa = str(c.get("nazwa") or nazwa_dla_czlowieka(c["url"])).strip()
        domena = str(c.get("domena") or host(c["url"])).strip()
        opis = str(c.get("opis") or "Rola pasuje, wymaga potwierdzenia adresu.").strip()
        opcje.append({
            **potwierdz,
            "dzialanie": "ta_sama_oferta" if nr_k == 1 else f"ta_sama_oferta_{nr_k}",
            "wartosc": c["url"],
            "etykieta": f"{nazwa} ({domena})" if domena else nazwa,
            "skutek": opis,
        })
    return opcje + list(bazowe[1:])


def pobierz_do_odpowiedzi(po_id: dict[str, dict], rid: str) -> dict:
    """Zwraca pytanie, jeśli nadal można zapisać odpowiedź pod jego identyfikatorem."""
    from automat.rozstrzygniecia import BladRozstrzygniecia

    if rid not in po_id:
        raise BladRozstrzygniecia(f"nieznane rozstrzygnięcie: {rid}")
    pytanie = po_id[rid]
    if zastapione_przez := pytanie.get("zastapione_przez"):
        raise BladRozstrzygniecia(f"pytanie {rid} zostało zastąpione przez {zastapione_przez}")
    return pytanie


def potwierdz_wybor_kanalu(pytanie, opcja):
    """Zapisuje wybrany adres, a potok otrzymuje zwykłą akcję ta_sama_oferta."""
    dzialanie = opcja["dzialanie"]
    if pytanie.get("rodzaj") == "kanal" and dzialanie.startswith("ta_sama_oferta") and opcja.get("wartosc"):
        pytanie["wybrany_kanal_url"] = opcja["wartosc"]
        return "ta_sama_oferta"
    return dzialanie


def sa_nowe_adresy(pytania, wybrany, adresy):
    """Sprawdza, czy od ostatniego wyboru doszedł adres, którego użytkownik jeszcze nie widział."""
    for wpis in reversed(pytania):
        adres = wpis.get("wybrany_kanal_url")
        if wpis.get("odpowiedz") == "wlasny_link":
            adres = wpis.get("wlasne_brzmienie")
        if adres == wybrany:
            return bool(adresy - {k["url"] for k in wpis.get("kandydaci", [])})
    return bool(adresy)
