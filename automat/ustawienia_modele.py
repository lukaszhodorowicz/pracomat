"""Listy wyboru i walidacja modeli powiązanych z dostawcą w formularzu Agent AI."""

from dataclasses import replace

from automat import agent_ai_test, katalog_modeli, ustawienia_fragmenty as uf, ustawienia_schemat as us
from automat.ustawienia_klucze_modele import DOMYSLNY_MODEL, WYSILEK, czy_model
from automat.konfiguracja import modele_plik

DOSTAWCA = "model.dostawca"
KLUCZ = "model.klucz"
KLUCZ_OPENAI = "model.klucz_openai"
OLLAMA_URL = "model.ollama_url"
POLA_POLACZENIA = (DOSTAWCA, KLUCZ, KLUCZ_OPENAI, OLLAMA_URL)


GRUPY_MODELI = (
    ("Odsiew i wybór ofert", ("odsiew_prosty", "odsiew_agent")),
    ("Ocena dopasowania do wymogów", ("ocena_wymogow",)),
    ("Pisanie i kontrola jakości CV", ("cv", "filtry")),
    ("Asystent i baza faktów", ("agent_oferty", "baza_wyciag", "baza_pytania", "baza_odpowiedz")),
    ("Koszyki umiejętności", ("baza_koszyki",)),
    ("Porządkowanie koszyków umiejętności", ("baza_koszyki_porzadek",)),
)
ZNACZNIK_GRUP = "_grupuj_modele"


def _rozwin_grupy(pola, dane, pole_auto):
    if ZNACZNIK_GRUP not in pola:
        return (), pola
    wynik = dict(pola)
    zmienione = []
    for _, etapy in GRUPY_MODELI:
        nazwa = f"nadpisania.{etapy[0]}"
        if nazwa not in pola or pole_auto not in ("", nazwa):
            continue
        nowe = _wartosc(pola, nazwa, "")
        stare = str(us.pobierz(dane, ("nadpisania", etapy[0])) or "")
        if nowe != stare or pole_auto == nazwa:
            for etap in etapy:
                pole = f"nadpisania.{etap}"
                wynik[pole] = [nowe]
                zmienione.append(pole)
    return tuple(zmienione), wynik


def _wartosc(pola, nazwa, domyslna):
    return str((pola.get(nazwa) or [domyslna])[-1] or "").strip()


def lista(dane, pola=None, odswiez=False, tylko_z_pamieci=False):
    zapisane = dane.get("model")
    zapisane = zapisane if isinstance(zapisane, dict) else {}
    wybrane = pola or {}
    dostawca = _wartosc(wybrane, DOSTAWCA, zapisane.get("dostawca", "claude-cli"))
    pole = KLUCZ_OPENAI if dostawca == "openai" else KLUCZ
    if dostawca == "ollama":
        pole = OLLAMA_URL
    klucz = _wartosc(wybrane, pole, zapisane.get(pole.partition(".")[2], ""))
    return katalog_modeli.KATALOG.pobierz(dostawca, klucz, odswiez=odswiez, tylko_z_pamieci=tylko_z_pamieci)


def _klucze(klucze, dostepne):
    polecany = dostepne.model(DOMYSLNY_MODEL[0])

    def opcje_modeli(k):
        opcje = tuple(
            (w, f"{etykieta} ({polecany.nazwa})" if polecany and w == DOMYSLNY_MODEL[0] else etykieta)
            for w, etykieta in k.opcje
        )
        return replace(k, opcje=opcje + tuple(o for o in dostepne.opcje if o[0] not in dict(opcje)))

    return tuple(opcje_modeli(k) if czy_model(k.nazwa) else k for k in klucze)


def _poziomy(k, model):
    etykiety = dict(k.opcje)
    return replace(k, opcje=tuple((p, etykiety.get(p, p)) for p in model.poziomy))


def do_widoku(klucze, dane, pola, dostepne):
    """Wybór spoza katalogu ma w panelu wartość domyślną, w tym stare Claude dla ChatGPT."""
    klucze = _klucze(klucze, dostepne)
    wprowadzone = dict(pola or {})
    zapisany = us.pobierz(dane, ("model", "dostawca")) or "claude-cli"
    dostawca = modele_plik.migruj_dostawce(_wartosc(wprowadzone, DOSTAWCA, zapisany))
    for k in klucze:
        if czy_model(k.nazwa):
            wybrany = _wartosc(wprowadzone, k.nazwa, us.obecna(k, dane))
            if dostawca == "chatgpt" and wybrany.startswith("claude-"):
                wprowadzone[k.nazwa] = [DOMYSLNY_MODEL[0]]
            elif wybrany not in dict(k.opcje):
                wprowadzone[k.nazwa] = [k.opcje[0][0]]
    model = dostepne.model(_wartosc(wprowadzone, "model.model", us.pobierz(dane, ("model", "model")) or DOMYSLNY_MODEL[0]))
    wynik = []
    for k in klucze:
        if k.nazwa != WYSILEK:
            wynik.append(k)
        elif model and model.poziomy:
            wynik.append(_poziomy(k, model))
            poziom = _wartosc(wprowadzone, WYSILEK, us.obecna(k, dane))
            wprowadzone[WYSILEK] = [model.wysilek(poziom)]
    return tuple(wynik), wprowadzone


def do_zapisu(klucze, pola, dane, pole_auto):
    """Weryfikuje model względem połączenia i przygotowuje reset przy jego zmianie."""
    polaczenie = {
        n: pola[n] for n in POLA_POLACZENIA if n in pola and (not pole_auto or pole_auto in POLA_POLACZENIA)
    }
    obecne = dane.get("model")
    obecne = obecne if isinstance(obecne, dict) else {}
    stary_dostawca = obecne.get("dostawca", "claude-cli")
    dostawca = _wartosc(polaczenie, DOSTAWCA, stary_dostawca)
    stary_klucz = obecne.get("klucz", "")
    stary_adres = obecne.get("ollama_url", modele_plik.DOMYSLNY_ADRES_OLLAMA)
    adres = _wartosc(polaczenie, OLLAMA_URL, stary_adres)
    zmiana = (
        modele_plik.migruj_dostawce(stary_dostawca) != modele_plik.migruj_dostawce(dostawca)
        or (dostawca == "api" and _wartosc(polaczenie, KLUCZ, stary_klucz) != stary_klucz)
        or (dostawca == "openai" and _wartosc(polaczenie, KLUCZ_OPENAI, obecne.get("klucz_openai", "")) != obecne.get("klucz_openai", ""))
        or (dostawca == "ollama" and adres != stary_adres)
    )
    bledy_klucza = {}
    if OLLAMA_URL in polaczenie:
        try:
            modele_plik.adres_ollama(adres)
        except ValueError as e:
            bledy_klucza[OLLAMA_URL] = str(e)
    if dostawca == "openai" and (zmiana or pole_auto == KLUCZ_OPENAI):
        wskazanie = _wartosc(polaczenie, KLUCZ_OPENAI, obecne.get("klucz_openai", ""))
        if not wskazanie:
            bledy_klucza[KLUCZ_OPENAI] = "Wskaż klucz API OpenAI albo wybierz innego dostawcę."
    dostepne = lista(dane, polaczenie)
    klucze = _klucze(klucze, dostepne)
    pola = dict(pola)
    opcjonalne_legacy = ("agent_oferty.prompt", KLUCZ_OPENAI, OLLAMA_URL, "model.cache_promptow", "model.pula_ofert")
    klucze = tuple(k for k in klucze if k.nazwa not in opcjonalne_legacy or k.nazwa in pola)
    if pole_auto in POLA_POLACZENIA:
        pola.setdefault(DOSTAWCA, [stary_dostawca])
        pola.setdefault(KLUCZ, [stary_klucz])
        pola.setdefault(KLUCZ_OPENAI, [obecne.get("klucz_openai", "")])
        pola.setdefault(OLLAMA_URL, [stary_adres])
    reset, bledy = [], bledy_klucza
    for k in klucze:
        if not czy_model(k.nazwa) or (not zmiana and pole_auto not in ("", k.nazwa)):
            continue
        stary = _wartosc({}, k.nazwa, us.obecna(k, dane))
        wybrany = _wartosc(pola, k.nazwa, stary)
        opcje = dict(k.opcje)
        domyslny = k.opcje[0][0]
        if zmiana and wybrany not in opcje and wybrany == stary:
            pola[k.nazwa] = [domyslny]
            reset.append(k.nazwa)
        elif wybrany not in opcje:
            bledy[k.nazwa] = "Model spoza listy wybranego połączenia."
        elif zmiana and stary not in opcje and wybrany == domyslny:
            reset.append(k.nazwa)
        if zmiana and pole_auto in POLA_POLACZENIA:
            # Zmiana połączenia zachowuje zgodne wartości z pliku.
            pola[k.nazwa] = [stary if stary in opcje else domyslny]
    if pole_auto in ("", WYSILEK):
        stary_model = obecne.get("model", DOMYSLNY_MODEL[0])
        nazwa = _wartosc(pola, "model.model", stary_model) if not pole_auto else stary_model
        model = dostepne.model(nazwa)
        poziom = _wartosc(pola, WYSILEK, "")
        if WYSILEK not in pola or not model or not model.poziomy:
            klucze = tuple(k for k in klucze if k.nazwa != WYSILEK)
            if pole_auto == WYSILEK:
                bledy[WYSILEK] = "Ten model nie udostępnia wyboru poziomu myślenia."
        elif poziom not in model.poziomy:
            if not pole_auto and (zmiana or nazwa != stary_model):
                # Formularz mógł wysłać poziom z listy dla poprzedniego modelu.
                klucze = tuple(k for k in klucze if k.nazwa != WYSILEK)
            else:
                bledy[WYSILEK] = "Wybierz poziom myślenia dostępny dla tego modelu."
        else:
            klucze = tuple(_poziomy(k, model) if k.nazwa == WYSILEK else k for k in klucze)
    return klucze, pola, zmiana, reset, bledy


def sprawdz_polaczenie(w, pola, dane):
    """Odświeża katalog i sprawdza wybory z bieżącego formularza."""
    dostepne = lista(dane, pola, odswiez=True)
    nadpisz = {
        k: _wartosc(pola, f"model.{k}", "")
        for k in ("dostawca", "model", "wysilek", "klucz", "klucz_openai", "ollama_url")
        if f"model.{k}" in pola
    }
    wynik = agent_ai_test.sprawdz_polaczenie(w.kon, na_sucho=not w.aktywna, nadpisz=nadpisz)
    return wynik, dostepne


def zbierz_zmiany(klucze, pola, dane, pole_auto):
    """Przy zmianie połączenia zapisuje wybory modeli w tym samym żądaniu."""
    grupowe, pola = _rozwin_grupy(pola, dane["M"], pole_auto)
    odswiez, reset, bledy_modeli = False, [], {}
    if not pole_auto or pole_auto in POLA_POLACZENIA or pole_auto == WYSILEK or czy_model(pole_auto):
        klucze, pola, odswiez, reset, bledy_modeli = do_zapisu(klucze, pola, dane["M"], pole_auto)
    if pole_auto in POLA_POLACZENIA:
        klucze_zapisu = tuple(
            k for k in klucze if k.nazwa in POLA_POLACZENIA or (odswiez and czy_model(k.nazwa))
        )
    elif grupowe and pole_auto:
        klucze_zapisu = tuple(k for k in klucze if k.nazwa in grupowe)
    elif pole_auto == WYSILEK:
        klucze_zapisu = tuple(k for k in klucze if k.nazwa == WYSILEK)
    else:
        klucze_zapisu = uf.klucze_do_zapisu(klucze, pole_auto)
    zmiany, bledy = us.zbierz_zmiany(klucze_zapisu, pola, dane)
    odswiez = odswiez or bool(grupowe) or ("model", "model") in zmiany.get("M", {})
    return zmiany, {**bledy, **bledy_modeli}, odswiez, reset


def komunikat_reset(klucze, reset):
    czesci = []
    if "model.model" in reset:
        czesci.append("Przestawiono model główny na „Polecany przez dostawcę”.")
    etapy = [k.etykieta for k in klucze if k.nazwa in reset and k.nazwa.startswith("nadpisania.")]
    if etapy:
        czesci.append("Opcję „Jak model główny” ustawiono dla etapów " + ", ".join(etapy) + ".")
    return " ".join(czesci)
