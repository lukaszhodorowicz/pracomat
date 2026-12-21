"""Źródła tekstu wzorcowego dla porównania kroku modelu."""

import base64
import importlib
import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def ostatni_tekst(obserwacje):
    """Tekst najpóźniejszej obserwacji S8 według czasu rozpoczęcia."""
    s8 = [o for o in obserwacje if str(o.get("name") or "").startswith("S8. ")]
    if not s8:
        return None
    ostatnia = max(s8, key=lambda o: o["startTime"])
    wejscie = ostatnia.get("input")
    wejscie = json.loads(wejscie) if isinstance(wejscie, str) else wejscie
    return (wejscie or {}).get("tekst dla modelu")


def czytnik_langfuse(env):
    """Czytnik istniejących śladów bez tworzenia obserwacji."""
    host = env.get("LANGFUSE_HOST") or env.get("LANGFUSE_BASE_URL")
    auth = base64.b64encode(f"{env['LANGFUSE_PUBLIC_KEY']}:{env['LANGFUSE_SECRET_KEY']}".encode()).decode()

    def czytaj(slad):
        parametry = urlencode({"traceId": slad.rstrip("/").rsplit("/", 1)[-1],
                               "limit": 200, "fields": "core,basic,io"})
        req = Request(f"{host.rstrip('/')}/api/public/v2/observations?{parametry}",
                      headers={"Authorization": f"Basic {auth}"})
        for proba in range(4):
            try:
                with urlopen(req, timeout=30) as odp:
                    obserwacje = json.load(odp)["data"]
                time.sleep(1.2)  # odstęp używany przy pobieraniu śladów prototypu
                return ostatni_tekst(obserwacje)
            except HTTPError as e:
                if e.code == 404:
                    return None
                if e.code != 429 or proba == 3:
                    raise
                time.sleep(10)

    return czytaj


def czytnik_prototypu(katalog, proto, rekordy, plik_jinja=None):
    """Uruchamia tylko funkcje składania tekstu użyte w krok8_model.py."""
    poprzednie_bajty = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(katalog))
    try:
        krok = importlib.import_module("krok8_model")
        rozmowa = importlib.import_module("krok_nuextract3")
        poprzedni_szablon = rozmowa.SZABLON_ROZMOWY
        try:
            if plik_jinja is not None:
                rozmowa.SZABLON_ROZMOWY = plik_jinja
            sz = rozmowa.szablon_rozmowy()
        finally:
            rozmowa.SZABLON_ROZMOWY = poprzedni_szablon
        szablon, przyklady = krok.szablon_i_przyklady(proto, rekordy)
    finally:
        sys.path.remove(str(katalog))
        sys.dont_write_bytecode = poprzednie_bajty

    def czytaj(rekord):
        user = {"role": "user", "content": [{"type": "text", "text": krok.M.tekst_dla_modelu(rekord)}]}
        return sz.render(messages=[*przyklady, user], template=szablon, instructions=None,
                         enable_thinking=False, add_generation_prompt=True)

    return czytaj


def porownaj_zapytania(zapytania, wzorce, czytaj_slad, czytaj_prototyp):
    """Dla każdej oferty porównaj cały tekst i wskaż pozycję pierwszego odstępstwa."""
    wynik = []
    blad_sladu = None
    for oferta, tekst in zapytania.items():
        w = wzorce[oferta]
        wzorzec = None
        if czytaj_slad and w.get("langfuse") and not blad_sladu:
            try:
                wzorzec = czytaj_slad(w["langfuse"])
            except (URLError, TimeoutError) as e:
                blad_sladu = str(e)
        zrodlo = "Langfuse" if wzorzec is not None else "krok8_model.py"
        if wzorzec is None:
            wzorzec = czytaj_prototyp(w["rekord"])
        pozycja = next((i for i, (a, b) in enumerate(zip(tekst, wzorzec)) if a != b),
                       min(len(tekst), len(wzorzec)))
        wynik.append({"oferta": oferta, "zrodlo": zrodlo, "zgodne": tekst == wzorzec,
                      "pierwsza_roznica": None if tekst == wzorzec else pozycja})
    return wynik, blad_sladu
