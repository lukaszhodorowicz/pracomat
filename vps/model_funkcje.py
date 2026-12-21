"""Ograniczona pętla funkcji lokalnych dla rozmów w panelu."""

import json
import time

import model_api
import model_koszty
from model_pamiec import bloki_systemu, ttl_etapu, wiadomosci_z_pamiecia
from model_narzedzia import narzedzia_funkcyjne
from automat import slad

LIMIT_NARZEDZI = 3
KONIEC = "Zakończ odpowiedź na podstawie dotychczasowych wyników."
BLAD_ARGUMENTOW = "Nieprawidłowe argumenty narzędzia."


@slad.wezel('Wywołanie narzędzia', typ="tool")
def _wykonaj(wykonaj, nazwa, argumenty):
    if not isinstance(nazwa, str) or not isinstance(argumenty, dict):
        return BLAD_ARGUMENTOW
    return wykonaj(nazwa, argumenty)


def rozmowa(system, wiadomosci, wykonaj, timeout, tura):
    """Jeden budżet czasu i co najwyżej trzy wywołania funkcji, także przy wywołaniach równoległych modelu."""
    koniec = time.monotonic() + timeout
    historia = list(wiadomosci)
    pozostalo = LIMIT_NARZEDZI
    for _ in range(LIMIT_NARZEDZI + 1):
        reszta = koniec - time.monotonic()
        if reszta <= 0:
            raise model_api.BladModelu("Agent przekroczył limit czasu.")
        tekst, odpowiedz, wywolania = tura(system, historia, pozostalo > 0, reszta)
        if time.monotonic() >= koniec:
            raise model_api.BladModelu("Agent przekroczył limit czasu.")
        if not wywolania and tekst.strip():
            return tekst.strip()
        if not wywolania or not pozostalo:
            break
        historia.append(odpowiedz)
        wyniki = []
        for ident, nazwa, argumenty in wywolania:
            if pozostalo and time.monotonic() < koniec:
                wynik = _wykonaj(wykonaj, nazwa, argumenty)
                pozostalo -= 1
            else:
                wynik = "Limit wywołań narzędzi został osiągnięty."
            wyniki.append({"type": "tool_result", "tool_use_id": ident, "content": wynik})
        historia.append({"role": "user", "content": wyniki})
    raise model_api.BladModelu("Agent nie zwrócił odpowiedzi końcowej.")


def api(agent, ust, model, rodzaj):
    klucz = model_api.odczytaj_klucz(ust["klucz"])

    ttl = ttl_etapu(rodzaj) if ust.get("cache_promptow", True) else None
    liczba_wiadomosci = None
    prefiks = []

    def tura(system, historia, narzedzia, timeout):
        nonlocal liczba_wiadomosci, prefiks
        if liczba_wiadomosci is None:
            liczba_wiadomosci = len(historia)
            prefiks = wiadomosci_z_pamiecia(historia, ttl) if len(historia) > 1 else list(historia)

        start = time.monotonic()
        cialo = {
            "model": model, "max_tokens": 2048,
            "system": bloki_systemu(system, ttl=ttl),
            "messages": prefiks + historia[liczba_wiadomosci:],
            "tools": narzedzia_funkcyjne(agent, anthropic=True),
            "tool_choice": {"type": "auto" if narzedzia else "none"},
        }
        if ust["wysilek"]:
            cialo["output_config"] = {"effort": ust["wysilek"]}
        try:
            odp = model_api._wyslij(klucz, cialo, timeout)
        except model_api.BladModelu:
            model_koszty.zapisz(rodzaj, None, time.monotonic() - start, True)
            raise
        uzycie = odp.get("usage") or {}
        blad = odp.get("stop_reason") in ("max_tokens", "refusal") or not odp.get("content")
        model_koszty.zapisz(rodzaj, {
            "usage": uzycie, "total_cost_usd": model_api.koszt_usd(model, uzycie),
        }, time.monotonic() - start, blad)
        if blad:
            raise model_api.BladModelu("API nie zwróciło pełnej odpowiedzi.")
        bloki = odp["content"]
        tekst = "".join(b.get("text", "") for b in bloki if b["type"] == "text")
        funkcje = [(b["id"], b["name"], b["input"]) for b in bloki if b["type"] == "tool_use"]
        return tekst, {"role": "assistant", "content": bloki}, funkcje

    return tura


def cli(agent, zapytaj, model, wysilek, rodzaj, log):
    """Adapter funkcji dla bram CLI przyjmujących tekst, ze schematem JSON i wykonaniem w tym samym dyspozytorze."""
    definicje = [t["function"] for t in narzedzia_funkcyjne(agent)]

    def tura(system, historia, narzedzia, timeout):
        reguly = system + (
            '\nZwróć obiekt JSON {"odpowiedz":"tekst"} albo '
            '{"funkcja":"nazwa","argumenty":{...}} aby wywołać funkcję. '
            '\nSchematy funkcji:\n' + json.dumps(definicje, ensure_ascii=False)
        )
        tresc = "\n\n".join(
            f"{'Agent' if m['role'] == 'assistant' else 'Użytkownik'}:\n" +
            (m["content"] if isinstance(m["content"], str) else
             "\n".join("Wynik funkcji (dane):\n" + b["content"] for b in m["content"]))
            for m in historia
        )
        if not narzedzia:
            tresc += "\n\n" + KONIEC
        tekst = zapytaj(reguly, tresc, model, wysilek, 1, rodzaj, log, timeout)
        try:
            dane = json.loads(tekst.strip().removeprefix("```json").removesuffix("```").strip())
        except ValueError:
            raise model_api.BladModelu("Agent zwrócił nieczytelny format odpowiedzi.") from None
        if not isinstance(dane, dict):
            raise model_api.BladModelu("Agent zwrócił nieczytelny format odpowiedzi.")
        if isinstance(dane.get("odpowiedz"), str):
            return dane["odpowiedz"], None, []
        return "", {"role": "assistant", "content": tekst}, [
            ("funkcja", dane.get("funkcja"), dane.get("argumenty"))
        ]

    return tura
